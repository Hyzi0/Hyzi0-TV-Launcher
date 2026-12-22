#!/usr/bin/env python3
"""Plex TV — własna aplikacja w stylu Plex HTPC dla Surface'a (pilot/pad).

Przegląda bibliotekę Plexa i uruchamia odtwarzanie przez Plex MPV Shim
(lokalny "cast"), dzięki czemu działa mapowanie DV w mpv, auto-HDR,
TrueHD na soundbar i synchronizacja wznowienia/obejrzanych z serwerem.
Dodatkowo obsługuje OSD w mpv (scripts/plex-osd.lua): dane o tym, co leci,
miniatury przewijania (BIF), zmiana ścieżek, stop/następny.
"""
import json
import os
import ssl
import struct
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from platforma import CONF_DIR, THUMB_DIR
import rdzen
from rdzen import *      # wspólna część z drugim urządzeniem (plex/wspolne/python)

BASE = os.path.dirname(os.path.abspath(__file__))
STATIC = os.path.join(BASE, "static")
SHIM = "http://127.0.0.1:3000"
PORT = int(os.environ.get("PLEX_TV_PORT", "8765"))
THUMB_W, THUMB_H = 384, 216

# ---------- odtwarzanie przez shim ----------
cmd_id = [int(time.time()) % 100000]


def shim(path, **params):
    cmd_id[0] += 1
    params["commandID"] = cmd_id[0]
    req = urllib.request.Request(SHIM + path + "?" + urllib.parse.urlencode(params),
                                 headers={"X-Plex-Client-Identifier": cfg["client_id"],
                                          "X-Plex-Device-Name": "Projektor UI"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


SHIM_UNIT = "app-plex\\x2dmpv\\x2dshim@autostart.service"
shim_lock = threading.Lock()


def shim_mpv_alive():
    """mpv shima ma w linii poleceń jego skrypt mouse.lua - po tym go poznajemy."""
    return subprocess.run(["pgrep", "-f", "plex_mpv_shim/mouse.lua"], stdout=subprocess.DEVNULL).returncode == 0


def shim_restart(why):
    """mpv shima padł (np. crash sterownika VA-API) - shim sam go nie podnosi,
    a każde playMedia wisi do timeoutu. Restart usługi uruchamia shim + mpv od nowa."""
    with shim_lock:
        if shim_mpv_alive() and not why.startswith("force"):
            return
        print("shim restart:", why, flush=True)
        subprocess.run(["systemctl", "--user", "restart", SHIM_UNIT], timeout=30)
        for _ in range(60):
            time.sleep(0.5)
            if shim_mpv_alive():
                try:
                    urllib.request.urlopen(SHIM + "/resources", timeout=2).read()
                    time.sleep(1)
                    return
                except OSError:
                    pass


def shim_watchdog():
    dead = 0
    while True:
        time.sleep(10)
        try:
            active = subprocess.run(["systemctl", "--user", "is-active", "--quiet", SHIM_UNIT]).returncode == 0
            dead = dead + 1 if active and not shim_mpv_alive() else 0
            if dead >= 2:
                shim_restart("watchdog: mpv nie żyje")
                dead = 0
        except Exception as e:
            print("watchdog:", e, flush=True)


def play(key, offset=0, shuffle=False, extra=False):
    if not shim_mpv_alive():
        shim_restart("play: brak mpv")
    uri = "server://%s/com.plexapp.plugins.library/library/metadata/%s" % (cfg["server_id"], key)
    pq = {"type": "video", "continuous": 0 if extra else 1, "own": 1, "uri": uri}
    if shuffle:
        pq["shuffle"] = 1
    pq = http(srv_url("/playQueues", **pq), method="POST", token=cfg["server_token"]).get("MediaContainer", {})
    first = pq.get("playQueueSelectedItemID")
    sel = next((x for x in pq.get("Metadata", []) if x.get("playQueueItemID") == first), None)
    if sel:
        key = sel.get("ratingKey", key)
    u = urllib.parse.urlparse(cfg["server_uri"])
    args = dict(key="/library/metadata/%s" % key, offset=int(offset or 0),
                machineIdentifier=cfg["server_id"], address=u.hostname,
                port=u.port or (443 if u.scheme == "https" else 32400), protocol=u.scheme,
                token=cfg["server_token"], containerKey="/playQueues/%s?own=1&window=200" % pq.get("playQueueID"))
    try:
        shim("/player/playback/playMedia", **args)
    except OSError as e:  # timeout / odmowa połączenia: shim lub jego mpv zawieszony
        shim_restart("force: %s" % e)
        shim("/player/playback/playMedia", **args)


def mpv_playing():
    """Czy mpv shima właśnie coś odtwarza (wtedy nakładka ignoruje pada)."""
    import glob
    import socket
    socks = sorted(glob.glob("/tmp/mpv[0-9]*"), key=os.path.getmtime, reverse=True)
    if offline_playing():
        return True
    for s in socks[:2]:
        try:
            c = socket.socket(socket.AF_UNIX)
            c.settimeout(1)
            c.connect(s)
            c.sendall(b'{"command":["get_property","idle-active"]}\n')
            buf = b""
            while b"\n" not in buf:
                buf += c.recv(4096)
            c.close()
            for line in buf.splitlines():
                d = json.loads(line)
                if "data" in d:
                    return d["data"] is False
        except (OSError, ValueError):
            continue
    return False


def quit_kiosk():
    threading.Thread(target=music.stop, daemon=True).start()   # bez aplikacji nie ma czym muzyki zatrzymać
    subprocess.Popen(["pkill", "-f", "plex-tv/firefox-profile"])


# ---------- OSD w mpv ----------
def shim_timeline():
    xml = shim("/player/timeline/poll", wait=0)
    root = ET.fromstring(xml)
    for t in root.iter("Timeline"):
        if t.get("type") == "video":
            return dict(t.attrib)
    return {}


def view_now(test_key=None):
    """Co teraz gra shim: tytuły, znaczniki (czołówka/napisy), ścieżki, miniatury, następny."""
    tl = {"ratingKey": test_key, "controllable": "skipNext"} if test_key else shim_timeline()
    key = tl.get("ratingKey")
    if not key:
        return {"ok": False}
    m = meta1(key, includeMarkers=1, includeChapters=1)
    c = card(m)
    info = stream_info(m)
    media = (m.get("Media") or [{}])[0]
    part = (media.get("Part") or [{}])[0]
    out = {"ok": True, "id": key, "type": m.get("type"), "title": c["title"],
           "sub": c.get("epTitle") or (str(m.get("year")) if m.get("year") else ""),
           "se": ("Sezon %d · Odcinek %d" % (m.get("parentIndex", 0) or 0, m.get("index", 0) or 0))
           if m.get("type") == "episode" else "",
           "duration": m.get("duration", 0), "part": part.get("id"),
           "bif": part.get("indexes") == "sd",
           "markers": [{"type": x.get("type"), "start": x.get("startTimeOffset", 0) / 1000,
                        "end": x.get("endTimeOffset", 0) / 1000, "final": bool(x.get("final"))}
                       for x in m.get("Marker") or []],
           "chapters": [x.get("startTimeOffset", 0) / 1000 for x in m.get("Chapter") or []],
           "badges": info["badges"],
           "audio": [], "subs": [],
           "hasNext": "skipNext" in tl.get("controllable", ""),
           "hasPrev": "skipPrevious" in tl.get("controllable", "")}
    for s in part.get("Stream", []):
        if s.get("streamType") == 2:
            out["audio"].append({"id": s["id"], "index": s.get("index"), "title": s.get("displayTitle", ""),
                                 "detail": s.get("title") or ""})
        elif s.get("streamType") == 3:
            out["subs"].append({"id": s["id"], "index": s.get("index"), "title": s.get("displayTitle", ""),
                                "detail": s.get("title") or "", "external": "key" in s})
    # następny odcinek w kolejce (karta „Następny")
    try:
        pqid = tl.get("playQueueID")
        if pqid and m.get("type") == "episode":
            pq = pms("/playQueues/%s" % pqid, window=2)
            lst = pq.get("Metadata", [])
            ids = [x.get("ratingKey") for x in lst]
            if key in ids and ids.index(key) + 1 < len(lst):
                n = lst[ids.index(key) + 1]
                out["next"] = {"title": n.get("title", ""),
                               "se": "S%d · O%d" % (n.get("parentIndex", 0) or 0, n.get("index", 0) or 0)}
    except Exception:
        pass
    return out


bif_cache = {}  # part -> (timestamps_ms, [(off, size)], bytes)
bif_lock = threading.Lock()


def bif_load(part):
    with bif_lock:
        if part in bif_cache:
            return bif_cache[part]
        if str(part).startswith("off"):
            with open(os.path.join(dl_dir(str(part)[3:]), "index.bif"), "rb") as f:
                data = f.read()
        else:
            data, _ = http(srv_url("/library/parts/%s/indexes/sd" % part), token=cfg["server_token"], raw=True, timeout=60)
        if data[:8] != b"\x89BIF\r\n\x1a\n":
            raise RuntimeError("zły plik BIF")
        n, mult = struct.unpack_from("<II", data, 12)
        mult = mult or 1000
        idx = [struct.unpack_from("<II", data, 64 + 8 * i) for i in range(n + 1)]
        ts = [idx[i][0] * mult for i in range(n)]
        frames = [(idx[i][1], idx[i + 1][1] - idx[i][1]) for i in range(n)]
        if len(bif_cache) > 3:
            bif_cache.clear()
            for f in os.listdir(THUMB_DIR) if os.path.isdir(THUMB_DIR) else []:
                os.unlink(os.path.join(THUMB_DIR, f))
        bif_cache[part] = (ts, frames, data)
        return bif_cache[part]


def bif_thumb(part, t_ms):
    """Zwraca ścieżkę surowej klatki BGRA (dla overlay-add w mpv)."""
    import bisect
    ts, frames, data = bif_load(part)
    i = max(0, min(len(ts) - 1, bisect.bisect_right(ts, t_ms) - 1))
    os.makedirs(THUMB_DIR, exist_ok=True)
    path = os.path.join(THUMB_DIR, "%s-%d.bgra" % (part, i))
    if not os.path.exists(path):
        off, size = frames[i]
        tmp = path + ".tmp"
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "image2pipe", "-c:v", "mjpeg", "-i", "-",
                        "-vf", "scale=%d:%d:force_original_aspect_ratio=decrease,pad=%d:%d:-1:-1:black"
                        % (THUMB_W, THUMB_H, THUMB_W, THUMB_H),
                        "-frames:v", "1", "-pix_fmt", "bgra", "-f", "rawvideo", tmp],
                       input=data[off:off + size], check=True, timeout=10)
        os.replace(tmp, path)
    return {"path": path, "w": THUMB_W, "h": THUMB_H, "i": i}


def ctl(d):
    c = d.get("cmd")
    if c == "stop":
        shim("/player/playback/stop")
    elif c == "next":
        shim("/player/playback/skipNext")
    elif c == "prev":
        shim("/player/playback/skipPrevious")
    elif c == "subs":
        shim("/player/playback/setStreams", subtitleStreamID=d["id"])
        if d.get("part"):
            set_streams(d["part"], sub=d["id"])
    elif c == "audio":  # mpv przełącza sam (passthrough), tu tylko zapamiętanie wyboru na serwerze
        if d.get("part"):
            set_streams(d["part"], audio=d["id"])
    else:
        raise RuntimeError("nieznana komenda")


# ---------- pobieranie do oglądania offline ----------
DL_DIR = os.path.expanduser(cfg.get("download_dir") or "~/Pobrane-Plex")
DL_MARGIN = 3 * 1024 ** 3      # zostaw zawsze 3 GB wolnego
OFF_SOCK = "/tmp/mpv0-offline"
dl = {}
dl_lock = threading.Lock()
dl_wake = threading.Event()
dl_cancel = set()
dl_rt = {}  # id -> {"speed": B/s}


def dl_dir(k):
    return os.path.join(DL_DIR, str(k))


def dl_save(e):
    os.makedirs(dl_dir(e["id"]), exist_ok=True)
    p = os.path.join(dl_dir(e["id"]), "meta.json")
    with open(p + ".tmp", "w") as f:
        json.dump(e, f, ensure_ascii=False)
    os.replace(p + ".tmp", p)


def dl_scan():
    if not os.path.isdir(DL_DIR):
        return
    for d in os.listdir(DL_DIR):
        p = os.path.join(DL_DIR, d, "meta.json")
        try:
            with open(p) as f:
                e = json.load(f)
        except (OSError, ValueError):
            continue
        if e.get("status") == "downloading":
            e["status"] = "queued"
        dl[e["id"]] = e


def dl_free():
    import shutil
    os.makedirs(DL_DIR, exist_ok=True)
    return shutil.disk_usage(DL_DIR).free


def dl_enqueue(key):
    if key in dl and dl[key]["status"] in ("queued", "downloading", "done"):
        return dl[key]
    m = meta1(key, includeMarkers=1, includeChapters=1)
    if m.get("type") not in ("movie", "episode"):
        raise RuntimeError("można pobrać tylko film albo odcinek")
    part = ((m.get("Media") or [{}])[0].get("Part") or [{}])[0]
    size = int(part.get("size") or 0)
    with dl_lock:
        pending = sum(e["size"] - e.get("got", 0) for e in dl.values() if e["status"] in ("queued", "downloading"))
    free = dl_free()
    if size + pending > free - DL_MARGIN:
        raise RuntimeError("za mało miejsca: potrzeba %.1f GB, wolne %.1f GB"
                           % ((size + pending) / 1e9, max(0, free - DL_MARGIN) / 1e9))
    c = card(m)
    c.update(stream_info(m))
    if m.get("type") == "episode":
        show = meta1(m.get("grandparentRatingKey"))
        c["logo"] = img_of(show, "clearLogo") or c.get("logo")
        c["blur"] = c.get("blur") or blur(show)
        c["genres"] = [g["tag"] for g in (show.get("Genre") or [])[:3]]
    streams = []
    for s in part.get("Stream", []):
        if s.get("streamType") in (2, 3):
            streams.append({"id": s["id"], "type": s["streamType"], "index": s.get("index"),
                            "title": s.get("displayTitle", ""), "detail": s.get("title") or "",
                            "key": s.get("key"), "codec": s.get("codec"), "selected": bool(s.get("selected"))})
    e = {"id": key, "type": m.get("type"), "title": c["title"], "epTitle": c.get("epTitle", ""),
         "sub": c.get("sub", ""), "show": c.get("show"), "showTitle": m.get("grandparentTitle"),
         "index": m.get("index"), "parentIndex": m.get("parentIndex"), "year": m.get("year"),
         "summary": m.get("summary", ""), "duration": m.get("duration", 0), "cr": c.get("cr"),
         "rating": c.get("rating"), "genres": c.get("genres", []), "blur": c.get("blur"),
         "badges": c.get("badges", []), "streams": streams,
         "markers": [{"type": x.get("type"), "start": x.get("startTimeOffset", 0) / 1000,
                      "end": x.get("endTimeOffset", 0) / 1000, "final": bool(x.get("final"))} for x in m.get("Marker") or []],
         "chapters": [x.get("startTimeOffset", 0) / 1000 for x in m.get("Chapter") or []],
         "src": {"part": part.get("key"), "poster": c.get("poster"), "art": c.get("art"), "logo": c.get("logo"),
                 "thumb": c.get("thumb") if m.get("type") == "episode" else None,
                 "bif": part.get("id") if part.get("indexes") == "sd" else None},
         "ext": os.path.splitext(part.get("file") or part.get("key") or ".mkv")[1] or ".mkv",
         "size": size, "got": 0, "status": "queued", "added": time.time(),
         "offset": m.get("viewOffset", 0) or 0, "watched": bool(m.get("viewCount")) and not m.get("viewOffset"),
         "sync": False}
    with dl_lock:
        dl[key] = e
        dl_save(e)
    dl_wake.set()
    return e


def dl_enqueue_season(season, unwatched_only):
    eps = pms("/library/metadata/%s/children" % season).get("Metadata", [])
    n = 0
    for ep in eps:
        if unwatched_only and ep.get("viewCount") and not ep.get("viewOffset"):
            continue
        dl_enqueue(ep["ratingKey"])
        n += 1
    return {"count": n}


def _fetch(url, path):
    body, _ = http(url, token=cfg["server_token"], raw=True, timeout=60)
    with open(path, "wb") as f:
        f.write(body)


def dl_assets(e):
    d, s = dl_dir(e["id"]), e["src"]
    jobs = [("poster", s.get("poster"), 400, 600, False), ("art", s.get("art"), 1920, 1080, False),
            ("logo", s.get("logo"), 720, 280, True), ("thumb", s.get("thumb"), 400, 225, False)]
    for name, src, w, h, png in jobs:
        path = os.path.join(d, name + (".png" if png else ".jpg"))
        if src and not os.path.exists(path):
            try:
                params = {"width": w, "height": h, "minSize": 1, "upscale": 1, "url": src}
                if png:
                    params["format"] = "png"
                _fetch(srv_url("/photo/:/transcode", **params), path)
            except Exception:
                pass
    if s.get("bif") and not os.path.exists(os.path.join(d, "index.bif")):
        try:
            _fetch(srv_url("/library/parts/%s/indexes/sd" % s["bif"]), os.path.join(d, "index.bif"))
        except Exception:
            pass
    for st in e["streams"]:   # napisy zewnętrzne (też te pobrane z OpenSubtitles)
        if st["type"] == 3 and st.get("key"):
            path = os.path.join(d, "sub-%s.%s" % (st["id"], st.get("codec") or "srt"))
            st["file"] = path
            if not os.path.exists(path):
                try:
                    _fetch(srv_url(st["key"]), path)
                except Exception:
                    st.pop("file", None)


def dl_one(e):
    key = e["id"]
    dl_assets(e)
    path = os.path.join(dl_dir(key), "video" + e["ext"])
    tmp = path + ".part"
    got = os.path.getsize(tmp) if os.path.exists(tmp) else 0
    h = dict(HDR)
    h["X-Plex-Token"] = cfg["server_token"]
    if got:
        h["Range"] = "bytes=%d-" % got
    req = urllib.request.Request(srv_url(e["src"]["part"], download=1), headers=h)
    with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
        if got and r.status != 206:
            got = 0
        with open(tmp, "ab" if got else "wb") as f:
            t0, b0, last_save = time.time(), got, 0
            while True:
                if key in dl_cancel:
                    raise InterruptedError
                chunk = r.read(1 << 20)
                if not chunk:
                    break
                f.write(chunk)
                got += len(chunk)
                e["got"] = got
                now = time.time()
                if now - t0 >= 2:
                    dl_rt[key] = {"speed": (got - b0) / (now - t0)}
                    t0, b0 = now, got
                if now - last_save > 10:
                    last_save = now
                    dl_save(e)
    if e["size"] and got < e["size"]:
        raise RuntimeError("przerwane pobieranie (%d z %d B)" % (got, e["size"]))
    os.replace(tmp, path)
    e["file"] = path
    e["status"] = "done"
    e["done"] = time.time()


def dl_sync():
    """Wyślij na serwer postęp z oglądania offline."""
    for e in list(dl.values()):
        if not e.get("sync"):
            continue
        try:
            if e.get("watched"):
                http(srv_url("/:/scrobble", key=e["id"], identifier="com.plexapp.plugins.library"), token=cfg["server_token"], timeout=5)
            else:
                http(srv_url("/:/progress", key=e["id"], identifier="com.plexapp.plugins.library",
                             time=int(e.get("offset", 0)), state="stopped"), token=cfg["server_token"], timeout=5)
            e["sync"] = False
            dl_save(e)
        except Exception:
            return


def dl_worker():
    while True:
        dl_wake.wait(300)
        dl_wake.clear()
        try:
            dl_sync()
        except Exception:
            pass
        while True:
            with dl_lock:
                q = sorted((e for e in dl.values() if e["status"] == "queued"), key=lambda e: e["added"])
                e = q[0] if q else None
                if e:
                    e["status"] = "downloading"
            if not e:
                break
            try:
                dl_one(e)
            except InterruptedError:
                dl_cancel.discard(e["id"])
                continue
            except Exception as ex:
                e["status"] = "error"
                e["error"] = str(ex)
                dl_save(e)
                time.sleep(5)
                # brak sieci: spróbuj ponownie za jakiś czas
                e["status"] = "queued" if "za mało" not in str(ex) else "error"
                if e["status"] == "queued":
                    dl_save(e)
                    dl_wake.wait(60)
                continue
            dl_rt.pop(e["id"], None)
            dl_save(e)


def dl_delete(key):
    import shutil
    dl_cancel.add(key)
    with dl_lock:
        dl.pop(key, None)
    time.sleep(0.3)
    shutil.rmtree(dl_dir(key), ignore_errors=True)
    dl_cancel.discard(key)


def dl_file_url(e, name):
    for ext in (".jpg", ".png"):
        if os.path.exists(os.path.join(dl_dir(e["id"]), name + ext)):
            return "/dl/%s/%s%s" % (e["id"], name, ext)
    return None


def dl_public(e):
    out = {k: e.get(k) for k in ("id", "type", "title", "epTitle", "sub", "show", "showTitle", "index", "parentIndex",
                                 "year", "summary", "duration", "cr", "rating", "genres", "blur", "badges", "size",
                                 "got", "status", "error", "offset", "watched", "added")}
    out["poster"] = dl_file_url(e, "poster")
    out["art"] = dl_file_url(e, "art")
    out["logo"] = dl_file_url(e, "logo")
    out["thumb"] = dl_file_url(e, "thumb") or out["art"]
    out["speed"] = dl_rt.get(e["id"], {}).get("speed", 0)
    out["offline"] = True
    return out


def view_downloads():
    with dl_lock:
        items = [dl_public(e) for e in sorted(dl.values(), key=lambda e: e["added"])]
    return {"items": items, "free": dl_free(), "dir": DL_DIR}


def dl_state(key):
    e = dl.get(str(key))
    if not e:
        return None
    return {"status": e["status"], "got": e.get("got", 0), "size": e["size"]}


rdzen.dl_state = dl_state      # używane przez widoki w rdzeniu


def offline_play(key, offset=None):
    e = dl.get(key)
    if not e or e["status"] != "done":
        raise RuntimeError("pozycja nie jest pobrana")
    off = (e.get("offset", 0) if offset is None else offset) / 1000
    args = ["mpv", "--fs", "--force-window=immediate", "--input-ipc-server=" + OFF_SOCK,
            "--script-opts=plexosd-offline=" + key, "--force-media-title=" + e["title"],
            "--start=%d" % max(0, off - 2 if off else 0)]
    for st in e["streams"]:
        if st["type"] == 3 and st.get("file") and os.path.exists(st["file"]):
            args.append("--sub-file=" + st["file"])
    args.append(e["file"])
    subprocess.Popen(args, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                     start_new_session=True)


def offline_progress(key, t_ms, dur_ms=None):
    e = dl.get(key)
    if not e:
        return
    d = dur_ms or e.get("duration") or 0
    if d and t_ms > 0.92 * d:
        e["watched"], e["offset"] = True, 0
    else:
        e["offset"] = int(t_ms)
        e["watched"] = False
    e["sync"] = True
    dl_save(e)
    threading.Thread(target=lambda: (dl_sync()), daemon=True).start()


def view_now_offline(key):
    e = dl.get(key)
    if not e:
        return {"ok": False}
    out = {"ok": True, "offline": True, "id": key, "type": e["type"], "title": e["title"],
           "sub": e.get("epTitle") or (str(e.get("year")) if e.get("year") else ""),
           "se": ("Sezon %d · Odcinek %d" % (e.get("parentIndex") or 0, e.get("index") or 0)) if e["type"] == "episode" else "",
           "duration": e["duration"], "part": "off" + key,
           "bif": os.path.exists(os.path.join(dl_dir(key), "index.bif")),
           "markers": e.get("markers", []), "chapters": e.get("chapters", []), "badges": e.get("badges", []),
           "audio": [], "subs": [], "hasNext": False, "hasPrev": False}
    for s in e["streams"]:
        if s["type"] == 2:
            out["audio"].append({"id": s["id"], "index": s["index"], "title": s["title"], "detail": s["detail"]})
        elif s["type"] == 3 and (not s.get("key") or s.get("file")):
            out["subs"].append({"id": s["id"], "index": s["index"], "title": s["title"], "detail": s["detail"],
                                "external": bool(s.get("key")), "file": s.get("file")})
    return out


def offline_playing():
    import socket
    try:
        c = socket.socket(socket.AF_UNIX)
        c.settimeout(1)
        c.connect(OFF_SOCK)
        c.close()
        return True
    except OSError:
        return False


def server_online():
    if not cfg.get("server_uri"):
        return False
    try:
        http(cfg["server_uri"] + "/identity", token=cfg.get("server_token"), timeout=3)
        return True
    except Exception:
        try:
            pick_server()
            return True
        except Exception:
            return False


# ---------- muzyka ----------
# Odtwarzanie: osobny mpv bez obrazu (sterowany przez IPC), interfejs „Teraz gra” w aplikacji.
# Dźwięk bezstratnie jako stereo PCM: na czas muzyki karta HDMI w profilu stereo (hub gubi
# wielokanałowe PCM co kilka sekund – jak w youtube-tv), po muzyce z powrotem 7.1 (filmy: TrueHD/AC-3).
MUSIC_SOCK = "/tmp/mpv-muzyka"
CARD = "alsa_card.pci-0000_00_1f.3"
SINK_STEREO = "alsa_output.pci-0000_00_1f.3.hdmi-stereo"
SINK_71 = "alsa_output.pci-0000_00_1f.3.hdmi-surround71"
def track_info(m):
    part = ((m.get("Media") or [{}])[0].get("Part") or [{}])[0]
    media = (m.get("Media") or [{}])[0]
    return {"id": m.get("ratingKey"), "title": m.get("title", ""),
            "artist": m.get("originalTitle") or m.get("grandparentTitle", ""),
            "album": m.get("parentTitle", ""), "year": m.get("parentYear") or m.get("year"),
            "albumId": m.get("parentRatingKey"), "artistId": m.get("grandparentRatingKey"),
            "thumb": m.get("parentThumb") or m.get("thumb"), "art": m.get("grandparentArt") or m.get("art"),
            "duration": m.get("duration", 0), "index": m.get("index"), "disc": m.get("parentIndex"),
            "part": part.get("key"),
            "fmt": " ".join(x for x in ((media.get("audioCodec") or "").upper(),
                                        "%d kbps" % media["bitrate"] if media.get("bitrate") else "") if x)}


def view_artist(key):
    m = meta1(key, includeRelated=1)
    c = music_card(m)
    albums = [music_card(a) for a in big("/library/metadata/%s/children" % key).get("Metadata", [])]
    albums.sort(key=lambda a: -(a.get("year") or 0))
    c["albums"] = albums
    c["genres"] = [g["tag"] for g in (m.get("Genre") or [])[:4]]
    c["country"] = ", ".join(g["tag"] for g in (m.get("Country") or [])[:2])
    c["related"] = []
    for h in (m.get("Related") or {}).get("Hub", []):
        it = [music_card(x) for x in h.get("Metadata", []) or [] if x.get("type") in ("artist", "album")]
        if it:
            c["related"].append({"title": h.get("title", ""), "items": it[:30]})
    c["related"] = c["related"][:2]
    return c


def view_album(key):
    m = meta1(key)
    c = music_card(m)
    tracks = [track_info(t) for t in big("/library/metadata/%s/children" % key).get("Metadata", [])]
    c["tracks"] = tracks
    c["discs"] = len({t["disc"] for t in tracks})
    c["genres"] = [g["tag"] for g in (m.get("Genre") or [])[:3]]
    c["studio"] = m.get("studio", "")
    c["total"] = sum(t["duration"] or 0 for t in tracks)
    return c


PLAYLIST_SHOW = 400   # długie playlisty: lista pokazuje początek, „Odtwórz” gra całość


def view_playlist(key):
    m = meta1(key)
    c = music_card(m)
    tracks = [track_info(t) for t in big("/playlists/%s/items" % key).get("Metadata", []) if t.get("type") == "track"]
    c["count"] = len(tracks)
    c["total"] = sum(t["duration"] or 0 for t in tracks)
    c["tracks"] = tracks[:PLAYLIST_SHOW]
    return c


def tracks_for(kind, key):
    if kind == "album":
        return [track_info(t) for t in big("/library/metadata/%s/children" % key).get("Metadata", [])]
    if kind == "artist":
        return [track_info(t) for t in big("/library/metadata/%s/allLeaves" % key).get("Metadata", [])]
    if kind == "playlist":
        return [track_info(t) for t in big("/playlists/%s/items" % key).get("Metadata", []) if t.get("type") == "track"]
    if kind == "track":
        return [track_info(meta1(key))]
    raise RuntimeError("nieznany rodzaj: %s" % kind)


def vacuumtube_running():
    r = subprocess.run(["flatpak", "ps", "--columns=application"], capture_output=True, text=True)
    return "rocks.shy.VacuumTube" in r.stdout


TEST_AO = os.environ.get("PLEX_TV_TEST_AO")   # testy na desktopie: np. "null", bez ruszania karty dźwiękowej


def audio_profile(stereo):
    if TEST_AO:
        return
    if stereo:
        prof, sink = "output:hdmi-stereo", SINK_STEREO
    else:
        if vacuumtube_running():   # YouTube też gra w stereo; przywróci 7.1 sam po wyjściu
            return
        prof, sink = "output:hdmi-surround71", SINK_71
    subprocess.run(["pactl", "set-card-profile", CARD, prof], capture_output=True, timeout=10)
    for _ in range(20):
        if subprocess.run(["pactl", "set-default-sink", sink], capture_output=True, timeout=5).returncode == 0:
            break
        time.sleep(0.1)


class Music:
    def __init__(self):
        self.proc = None
        self.lock = threading.RLock()
        self.by_url = {}        # URL w playliście mpv -> utwór
        self.shuffle = False
        self.seen = {"id": None, "t": 0, "dur": 0, "done": False}
        self.last_tl = 0
        self.idle_since = None

    def running(self):
        return self.proc is not None and self.proc.poll() is None

    def ipc(self, *cmds):
        """Wysyła polecenia do mpv, zwraca listę wyników (None przy błędzie)."""
        import socket
        c = socket.socket(socket.AF_UNIX)
        c.settimeout(3)
        c.connect(MUSIC_SOCK)
        out = {}
        try:
            c.sendall(b"".join(json.dumps({"command": list(x), "request_id": i + 1}).encode() + b"\n"
                               for i, x in enumerate(cmds)))
            buf = b""
            while len(out) < len(cmds):
                ch = c.recv(65536)
                if not ch:
                    break
                buf += ch
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    try:
                        d = json.loads(line)
                    except ValueError:
                        continue
                    if "request_id" in d and d.get("request_id"):
                        out[d["request_id"]] = d.get("data") if d.get("error") == "success" else None
        finally:
            c.close()
        return [out.get(i + 1) for i in range(len(cmds))]

    def url(self, t):
        return srv_url(t["part"], **{"X-Plex-Token": cfg["server_token"]})

    def ensure(self):
        if self.running():
            return
        audio_profile(True)
        try:
            os.unlink(MUSIC_SOCK)
        except OSError:
            pass
        self.proc = subprocess.Popen(
            ["mpv", "--no-config", "--idle=yes", "--no-video", "--audio-display=no"] +
            (["--ao=" + TEST_AO] if TEST_AO else ["--ao=pipewire", "--audio-device=pipewire/" + SINK_STEREO]) +
            ["--audio-channels=stereo", "--audio-buffer=0.5",
             "--gapless-audio=weak", "--prefetch-playlist=yes", "--cache=yes", "--demuxer-max-bytes=64MiB",
             "--network-timeout=20", "--ytdl=no", "--input-ipc-server=" + MUSIC_SOCK, "--msg-level=all=warn"],
            stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, start_new_session=True)
        for _ in range(50):
            time.sleep(0.1)
            if os.path.exists(MUSIC_SOCK):
                try:
                    self.ipc(["get_property", "idle-active"])
                    return
                except OSError:
                    pass
        raise RuntimeError("odtwarzacz muzyki nie wystartował")

    def play(self, tracks, start=0, shuffle=False):
        import random
        tracks = [t for t in tracks if t.get("part")]
        if not tracks:
            raise RuntimeError("brak utworów")
        start = max(0, min(int(start or 0), len(tracks) - 1))
        if shuffle:
            first = tracks[start] if start else None
            rest = [t for t in tracks if t is not first]
            random.shuffle(rest)
            tracks, start = ([first] if first else []) + rest, 0
        stop_shim()
        with self.lock:
            self.ensure()
            self.report_end()
            self.by_url = {}
            lines = ["#EXTM3U"]
            for t in tracks:
                u = self.url(t)
                self.by_url[u] = t
                lines.append(u)
            path = "/dev/shm/plex-muzyka.m3u"
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
            with os.fdopen(fd, "w") as f:
                f.write("\n".join(lines) + "\n")
            self.ipc(["set_property", "playlist-start", start], ["loadlist", path, "replace"],
                     ["set_property", "pause", False])
            self.shuffle = shuffle
            self.idle_since = None

    def enqueue(self, tracks, nxt=False):
        tracks = [t for t in tracks if t.get("part")]
        with self.lock:
            if not self.running() or self.state().get("idle"):
                return self.play(tracks)
            cmds = []
            for t in (reversed(tracks) if nxt else tracks):
                u = self.url(t)
                self.by_url[u] = t
                cmds.append(["loadfile", u, "insert-next" if nxt else "append"])
            self.ipc(*cmds)

    def stop(self):
        with self.lock:
            if not self.proc:
                return
            self.report_end()
            try:
                self.ipc(["quit"])
                self.proc.wait(3)
            except Exception:
                self.proc.kill()
            self.proc = None
            self.by_url = {}
            self.seen = {"id": None, "t": 0, "dur": 0, "done": False}
            audio_profile(False)

    def ctl(self, cmd, arg=None):
        if cmd == "stop":
            return self.stop()
        if not self.running():
            raise RuntimeError("muzyka nie gra")
        if cmd == "pause":
            self.ipc(["cycle", "pause"])
        elif cmd == "next":
            self.ipc(["playlist-next", "force"])
        elif cmd == "prev":
            t, pos = self.ipc(["get_property", "time-pos"], ["get_property", "playlist-pos"])
            if (t or 0) > 4 or not pos:
                self.ipc(["seek", 0, "absolute"])
            else:
                self.ipc(["playlist-prev", "force"])
        elif cmd == "seek":
            self.ipc(["seek", float(arg), "relative"])
        elif cmd == "jump":
            self.ipc(["playlist-play-index", int(arg)], ["set_property", "pause", False])
        elif cmd == "shuffle":
            self.ipc(["playlist-unshuffle"] if self.shuffle else ["playlist-shuffle"])
            self.shuffle = not self.shuffle
            # bieżący utwór na początek kolejki nie jest potrzebny: mpv gra dalej ten sam
        elif cmd == "repeat":
            lp, lf = self.ipc(["get_property", "loop-playlist"], ["get_property", "loop-file"])
            if lf not in (False, "no", None):
                self.ipc(["set_property", "loop-file", "no"], ["set_property", "loop-playlist", "no"])
            elif lp not in (False, "no", None):
                self.ipc(["set_property", "loop-playlist", "no"], ["set_property", "loop-file", "inf"])
            else:
                self.ipc(["set_property", "loop-playlist", "inf"])
        else:
            raise RuntimeError("nieznana komenda")

    def state(self, queue=0):
        if not self.running():
            return {"active": False}
        try:
            pos, t, dur, paused, idle, lp, lf, cnt = self.ipc(
                ["get_property", "playlist-pos"], ["get_property", "time-pos"], ["get_property", "duration"],
                ["get_property", "pause"], ["get_property", "idle-active"], ["get_property", "loop-playlist"],
                ["get_property", "loop-file"], ["get_property", "playlist-count"])
        except OSError:
            return {"active": False}
        rep = "one" if lf not in (False, "no", None) else "all" if lp not in (False, "no", None) else "off"
        out = {"active": True, "pos": pos if pos is not None else -1, "time": t or 0, "paused": bool(paused),
               "idle": bool(idle), "shuffle": self.shuffle, "repeat": rep, "count": cnt or 0}
        if pos is not None and pos >= 0:
            fn = self.ipc(["get_property", "playlist/%d/filename" % pos])[0]
            cur = self.by_url.get(fn)
            if cur:
                out["cur"] = dict(cur, duration=int((dur or 0) * 1000) or cur.get("duration", 0))
        if queue:
            n = min(cnt or 0, (pos if pos and pos > 0 else 0) + queue)
            lo = max(0, pos or 0)
            fns = self.ipc(*[["get_property", "playlist/%d/filename" % i] for i in range(lo, n)]) if n > lo else []
            out["queue"] = [dict(self.by_url.get(f) or {"title": "?"}, qi=lo + k) for k, f in enumerate(fns)]
        return out

    # ----- raportowanie do Plexa (ostatnio słuchane, liczba odtworzeń) -----
    def report_end(self):
        s = self.seen
        if s["id"] and not s["done"] and s["dur"] and (s["t"] >= 0.5 * s["dur"] or s["t"] >= 240):
            s["done"] = True
            try:
                http(srv_url("/:/scrobble", key=s["id"], identifier="com.plexapp.plugins.library"),
                     token=cfg["server_token"], timeout=5)
            except Exception:
                pass

    def tick(self):
        if not self.running():
            if self.proc is not None:      # mpv padł
                self.proc = None
                audio_profile(False)
            return
        st = self.state()
        if not st.get("active"):
            return
        now = time.time()
        if st["idle"]:
            self.report_end()
            self.idle_since = self.idle_since or now
            if now - self.idle_since > 120:     # kolejka skończona dawno temu: zwolnij dźwięk
                self.stop()
            return
        self.idle_since = None
        cur = st.get("cur")
        if not cur:
            return
        if cur["id"] != self.seen["id"]:
            self.report_end()
            self.seen = {"id": cur["id"], "t": 0, "dur": (cur.get("duration") or 0) / 1000, "done": False}
            self.last_tl = 0
        self.seen["t"] = max(self.seen["t"], st["time"])
        if now - self.last_tl > 10:
            self.last_tl = now
            try:
                http(srv_url("/:/timeline", ratingKey=cur["id"], key="/library/metadata/%s" % cur["id"],
                             state="paused" if st["paused"] else "playing", time=int(st["time"] * 1000),
                             duration=cur.get("duration") or 0), token=cfg["server_token"], timeout=5)
            except Exception:
                pass


music = Music()
# serwer zrestartowany w trakcie muzyki: osierocony mpv gra dalej bez kontroli -> zatrzymaj, oddaj 7.1
if os.path.exists(MUSIC_SOCK):
    if subprocess.run(["pkill", "-f", "input-ipc-server=" + MUSIC_SOCK]).returncode == 0:
        audio_profile(False)
    try:
        os.unlink(MUSIC_SOCK)
    except OSError:
        pass


def stop_shim():
    """Muzyka startuje: film w shimie (jeśli coś gra) zatrzymaj, dwa źródła naraz psują dźwięk."""
    try:
        if mpv_playing():
            shim("/player/playback/stop")
            time.sleep(0.5)
    except Exception:
        pass


def music_worker():
    while True:
        time.sleep(2)
        try:
            with music.lock:
                music.tick()
        except Exception as e:
            print("muzyka:", e, flush=True)


def music_play(d):
    kind, key = d.get("kind"), d.get("id")
    if d.get("ids"):
        tracks = [track_info(meta1(k)) for k in d["ids"]]
    else:
        tracks = tracks_for(kind, key)
    start = d.get("start", 0)
    if d.get("startId"):
        start = next((i for i, t in enumerate(tracks) if t["id"] == str(d["startId"])), 0)
    mode = d.get("mode", "play")
    if mode in ("append", "next"):
        music.enqueue(tracks, nxt=mode == "next")
        return {"ok": True, "added": len(tracks)}
    music.play(tracks, start, d.get("shuffle", False))
    return {"ok": True, "count": len(tracks)}


dl_scan()
threading.Thread(target=dl_worker, daemon=True).start()
threading.Thread(target=music_worker, daemon=True).start()
threading.Thread(target=shim_watchdog, daemon=True).start()
if any(e["status"] == "queued" for e in dl.values()) or any(e.get("sync") for e in dl.values()):
    dl_wake.set()


# ---------- HTTP ----------
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg", ".svg": "image/svg+xml",
        ".woff2": "font/woff2"}


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def send(self, code, body, ctype="application/json; charset=utf-8", cache=False):
        if isinstance(body, (dict, list)):
            body = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "max-age=604800" if cache else "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0] for k, v in urllib.parse.parse_qs(u.query).items()}
        p = u.path
        try:
            if p == "/" or p.startswith("/static/"):
                f = os.path.join(STATIC, "index.html" if p == "/" else os.path.basename(p))
                with open(f, "rb") as fh:
                    return self.send(200, fh.read(), MIME.get(os.path.splitext(f)[1], "application/octet-stream"))
            if p == "/api/playing":
                return self.send(200, {"playing": mpv_playing()})
            if p == "/api/status":
                return self.send(200, {"authed": bool(cfg.get("server_uri")), "server": cfg.get("server_name"),
                                       "online": server_online()})
            if p.startswith("/dl/"):
                _, _, k, name = p.split("/", 3)
                f = os.path.join(dl_dir(os.path.basename(k)), os.path.basename(name))
                with open(f, "rb") as fh:
                    return self.send(200, fh.read(), MIME.get(os.path.splitext(f)[1], "image/jpeg"), cache=True)
            if p == "/api/pin":
                with lock:
                    ok = pin_poll()
                return self.send(200, {"ok": bool(ok), "expired": ok is None})
            if p == "/img":
                src = q["u"]
                params = {"width": q.get("w", "300"), "height": q.get("h", "450"), "minSize": 1, "upscale": 1,
                          "url": src}
                if q.get("png"):
                    params["format"] = "png"
                if q.get("blur"):
                    params["blur"] = q["blur"]
                body, ct = http(srv_url("/photo/:/transcode", **params), token=cfg["server_token"], raw=True)
                return self.send(200, body, ct or "image/jpeg", cache=True)
            routes = {
                "/api/nav": lambda: view_nav(),
                "/api/home": lambda: view_home(),
                "/api/hub": lambda: view_hub(q["key"]),
                "/api/section": lambda: view_section(q["id"], q.get("sort", "titleSort"), q.get("unwatched", "0")),
                "/api/recommended": lambda: view_recommended(q["id"]),
                "/api/collections": lambda: view_collections(q["id"]),
                "/api/collection": lambda: view_collection(q["id"]),
                "/api/show": lambda: view_show(q["id"]),
                "/api/season": lambda: view_season(q["id"]),
                "/api/item": lambda: view_item(q["id"]),
                "/api/search": lambda: view_search(q.get("q", "")),
                "/api/now": lambda: view_now_offline(q["offline"]) if q.get("offline") else view_now(q.get("key")),
                "/api/downloads": lambda: view_downloads(),
                "/api/subsearch": lambda: sub_search(q["id"], q.get("lang", "pl")),
                "/api/langs": lambda: {"langs": LANGS},
                "/api/thumb": lambda: bif_thumb(q["part"], int(float(q["t"]))),
                "/api/person": lambda: view_person(q.get("id", ""), q.get("name", ""), q.get("key", "")),
                "/api/remote": lambda: view_remote(q["id"]),
                "/api/music/home": lambda: view_music_home(q["id"]),
                "/api/music/grid": lambda: view_music_grid(q["id"], q["kind"], q.get("sort", "titleSort")),
                "/api/music/artist": lambda: view_artist(q["id"]),
                "/api/music/album": lambda: view_album(q["id"]),
                "/api/music/playlist": lambda: view_playlist(q["id"]),
                "/api/music/state": lambda: music.state(int(q.get("queue", 0))),
            }
            if p in routes:
                return self.send(200, routes[p]())
            return self.send(404, {"error": "not found"})
        except Exception as e:  # pokaż błąd w UI zamiast wisieć
            return self.send(500, {"error": "%s: %s" % (type(e).__name__, e)})

    def do_POST(self):
        u = urllib.parse.urlparse(self.path)
        n = int(self.headers.get("Content-Length") or 0)
        data = json.loads(self.rfile.read(n) or b"{}")
        try:
            if u.path == "/api/pin":
                with lock:
                    return self.send(200, {"code": pin_start()})
            if u.path == "/api/quit":
                quit_kiosk()
                return self.send(200, {"ok": True})
            if u.path == "/api/play":
                play(data["id"], data.get("offset", 0), data.get("shuffle", False), data.get("extra", False))
                return self.send(200, {"ok": True})
            if u.path == "/api/watched":
                set_watched(data["id"], data.get("watched", True))
                return self.send(200, {"ok": True})
            if u.path == "/api/streams":
                set_streams(data["part"], data.get("audio"), data.get("sub"))
                return self.send(200, {"ok": True})
            if u.path == "/api/subdownload":
                return self.send(200, sub_download(data["id"], data["key"], data.get("fetch", False)))
            if u.path == "/api/download":
                if data.get("season"):
                    return self.send(200, dl_enqueue_season(data["season"], data.get("unwatched", False)))
                return self.send(200, dl_public(dl_enqueue(str(data["id"]))))
            if u.path == "/api/download/delete":
                dl_delete(str(data["id"]))
                return self.send(200, {"ok": True})
            if u.path == "/api/offline/play":
                offline_play(str(data["id"]), data.get("offset"))
                return self.send(200, {"ok": True})
            if u.path == "/api/offline/progress":
                offline_progress(str(data["id"]), float(data["t"]), data.get("dur"))
                return self.send(200, {"ok": True})
            if u.path == "/api/music/play":
                return self.send(200, music_play(data))
            if u.path == "/api/music/ctl":
                music.ctl(data["cmd"], data.get("arg"))
                return self.send(200, {"ok": True})
            if u.path == "/api/ctl":
                ctl(data)
                return self.send(200, {"ok": True})
            return self.send(404, {"error": "not found"})
        except Exception as e:
            return self.send(500, {"error": "%s: %s" % (type(e).__name__, e)})


if __name__ == "__main__":
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    srv.daemon_threads = True
    print("Plex TV: http://127.0.0.1:%d" % PORT, flush=True)
    srv.serve_forever()
