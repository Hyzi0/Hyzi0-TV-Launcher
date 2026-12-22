#!/usr/bin/env python3
"""Hyzi0 Plex — lokalny serwer aplikacji (tylko 127.0.0.1): przegląda bibliotekę Plexa, loguje kodem
z plex.tv/link i podaje dane interfejsowi (WebView). Wideo odtwarza PlayerActivity (Media3), muzykę MusicService.
Most do Javy: klasa pl.hyzi.plextv.Bridge. Konto i serwer zapisywane są tylko w prywatnych plikach aplikacji.
"""
import json
import os
import ssl
import struct
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
import xml.etree.ElementTree as ET
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

STATIC = os.environ["PLEXTV_STATIC"]
CONF_DIR = os.environ["PLEXTV_CONF"]
CONF = os.path.join(CONF_DIR, "config.json")
PORT = int(os.environ.get("PLEX_TV_PORT", "8765"))
THUMB_DIR = os.environ["PLEXTV_TMP"]


def bridge():
    from java import jclass
    return jclass("pl.hyzi.plextv.Bridge")
THUMB_W, THUMB_H = 384, 216

os.makedirs(CONF_DIR, exist_ok=True)
lock = threading.Lock()


def load_cfg():
    try:
        with open(CONF) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


cfg = load_cfg()
cfg.setdefault("client_id", str(uuid.uuid4()))


def save_cfg():
    tmp = CONF + ".tmp"
    with open(tmp, "w") as f:
        json.dump(cfg, f, indent=2)
    os.chmod(tmp, 0o600)
    os.replace(tmp, CONF)


save_cfg()

HDR = {
    "Accept": "application/json",
    "X-Plex-Product": "Hyzi0 Plex",
    "X-Plex-Version": "2.0",
    "X-Plex-Client-Identifier": cfg["client_id"],
    "X-Plex-Device-Name": os.environ.get("PLEXTV_NAME", "Android TV"),
    "X-Plex-Platform": "Android",
    "X-Plex-Language": "pl",
}
CTX = ssl.create_default_context()


def http(url, method="GET", token=None, data=None, timeout=15, raw=False):
    h = dict(HDR)
    if token:
        h["X-Plex-Token"] = token
    req = urllib.request.Request(url, method=method, headers=h, data=data)
    with urllib.request.urlopen(req, timeout=timeout, context=CTX) as r:
        body = r.read()
        return (body, r.headers.get("Content-Type")) if raw else (json.loads(body) if body else {})


# ---------- logowanie (PIN plex.tv/link) i wybór serwera ----------
pin_state = {}


def pin_start():
    d = http("https://plex.tv/api/v2/pins?strong=false", method="POST")
    pin_state.clear()
    pin_state.update(id=d["id"], code=d["code"])
    return d["code"]


def pin_poll():
    if not pin_state:
        return False
    try:
        d = http("https://plex.tv/api/v2/pins/%s" % pin_state["id"])
    except urllib.error.HTTPError as e:
        if e.code == 404:      # kod wygasł (po 15 min): interfejs poprosi o nowy
            pin_state.clear()
            return None
        raise
    tok = d.get("authToken")
    if not tok:
        return False
    cfg["user_token"] = tok
    pick_server()
    return True


def pick_server():
    res = http("https://plex.tv/api/v2/resources?includeHttps=1&includeRelay=1",
               token=cfg["user_token"])
    servers = [r for r in res if "server" in (r.get("provides") or "")]
    if not servers:
        raise RuntimeError("Brak serwera Plex na koncie")
    servers.sort(key=lambda r: not r.get("owned"))
    for s in servers:
        conns = sorted(s.get("connections", []), key=lambda c: (c.get("relay", False), not c.get("local")))
        for c in conns:
            try:
                http(c["uri"] + "/identity", token=s.get("accessToken"), timeout=4)
            except Exception:
                continue
            cfg.update(server_uri=c["uri"], server_token=s.get("accessToken") or cfg["user_token"],
                       server_id=s["clientIdentifier"], server_name=s.get("name", "Plex"))
            save_cfg()
            return
    raise RuntimeError("Serwer Plex nieosiągalny")


def srv_url(path, **params):
    q = ("&" if "?" in path else "?") + urllib.parse.urlencode(params) if params else ""
    return cfg["server_uri"] + path + q


def pms(path, method="GET", **params):
    try:
        return http(srv_url(path, **params), method=method, token=cfg["server_token"]).get("MediaContainer", {})
    except urllib.error.HTTPError:
        raise
    except (urllib.error.URLError, OSError):
        pick_server()  # adres mógł się zmienić
        return http(srv_url(path, **params), method=method, token=cfg["server_token"]).get("MediaContainer", {})


def meta1(key, **params):
    return (pms("/library/metadata/%s" % key, **params).get("Metadata") or [{}])[0]


# ---------- normalizacja ----------
def img_of(m, kind):
    for i in m.get("Image") or []:
        if i.get("type") == kind:
            return i.get("url")
    return None


def mins(ms):
    m = round((ms or 0) / 60000)
    if m >= 60:
        return "%d godz. %d min" % (m // 60, m % 60) if m % 60 else "%d godz." % (m // 60)
    return "%d min" % m


def blur(m):
    b = m.get("UltraBlurColors")
    return [b.get("topLeft"), b.get("topRight"), b.get("bottomRight"), b.get("bottomLeft")] if b else None


def card(m):
    """Element listy/rzędu (minimum potrzebne do kafelka i nagłówka hero)."""
    t = m.get("type")
    c = {"id": m.get("ratingKey"), "type": t, "title": m.get("title", ""), "sub": "",
         "thumb": m.get("thumb"), "art": m.get("art"), "logo": img_of(m, "clearLogo"),
         "blur": blur(m), "summary": m.get("summary", ""), "year": m.get("year"),
         "duration": m.get("duration", 0), "offset": m.get("viewOffset", 0),
         "watched": bool(m.get("viewCount")) and not m.get("viewOffset"),
         "rating": m.get("audienceRating"), "cr": m.get("contentRating"),
         "genres": [g["tag"] for g in (m.get("Genre") or [])[:3]]}
    if t == "episode":
        c["show"] = m.get("grandparentRatingKey")
        c["season"] = m.get("parentRatingKey")
        c["title"] = m.get("grandparentTitle", "")
        c["epTitle"] = m.get("title", "")
        c["sub"] = "S%d · O%d — %s" % (m.get("parentIndex", 0) or 0, m.get("index", 0) or 0, m.get("title", ""))
        c["poster"] = m.get("grandparentThumb") or m.get("parentThumb")
        c["thumb"] = m.get("thumb")
        c["art"] = m.get("grandparentArt") or m.get("art")
        c["index"] = m.get("index")
        c["parentIndex"] = m.get("parentIndex")
    elif t == "season":
        c["show"] = m.get("parentRatingKey")
        c["title"] = m.get("parentTitle", "")
        c["sub"] = m.get("title", "")
        c["seasonTitle"] = m.get("title", "")
        c["art"] = m.get("parentArt") or m.get("art")
        c["poster"] = m.get("thumb") or m.get("parentThumb")
        n = m.get("leafCount", 0) - m.get("viewedLeafCount", 0)
        c["unwatched"] = n
        c["watched"] = m.get("leafCount", 0) > 0 and n == 0
    elif t == "show":
        n = m.get("leafCount", 0) - m.get("viewedLeafCount", 0)
        c["unwatched"] = n
        c["seasons"] = m.get("childCount")
        c["sub"] = str(m.get("year", "") or "")
        c["watched"] = m.get("leafCount", 0) > 0 and n == 0
        c["poster"] = m.get("thumb")
    elif t in ("movie", "clip"):
        c["sub"] = str(m.get("year", "") or "")
        c["poster"] = m.get("thumb")
        if m.get("subtype"):
            c["extra"] = m.get("subtype")
    elif t == "collection":
        c["sub"] = "%s elem." % m.get("childCount", "")
        c["poster"] = m.get("thumb")
    return c


def items(mc):
    return [card(m) for m in mc.get("Metadata", [])]


def grid_item(m):
    """Lżejsza wersja do siatki biblioteki."""
    c = {"id": m.get("ratingKey"), "type": m.get("type"), "title": m.get("title", ""),
         "sub": str(m.get("year", "") or ""), "poster": m.get("thumb"),
         "offset": m.get("viewOffset", 0), "duration": m.get("duration", 0),
         "watched": bool(m.get("viewCount")) and not m.get("viewOffset")}
    if m.get("type") == "show":
        n = m.get("leafCount", 0) - m.get("viewedLeafCount", 0)
        c["unwatched"] = n
        c["watched"] = m.get("leafCount", 0) > 0 and n == 0
    return c


# ---------- strona główna ----------
SKIP_HUB = ("music", "photo", "videos", "playlists", "popular")
OK_TYPES = ("movie", "show", "episode", "season", "mixed", "clip")


def hub_rows(hubs, home=False):
    rows = []
    seen_cw = False
    for h in hubs:
        hid = h.get("hubIdentifier", "")
        if any(s in hid for s in SKIP_HUB) or h.get("type") not in OK_TYPES:
            continue
        it = items(h)
        if not it:
            continue
        cw = "continue" in hid or "inprogress" in hid or "ondeck" in hid
        if cw and seen_cw and home:
            continue
        seen_cw = seen_cw or cw
        rows.append({"title": h.get("title", ""), "items": it, "wide": cw, "key": h.get("key"),
                     "more": bool(h.get("more"))})
    return rows


def sections():
    return [s for s in pms("/library/sections").get("Directory", []) if s.get("type") in ("movie", "show", "artist")]


def view_nav():
    return {"server": cfg.get("server_name", "Plex"),
            "sections": [{"id": s["key"], "title": s["title"], "type": s["type"]} for s in sections()]}


def view_home():
    hubs = pms("/hubs", count=20, includeImages=1).get("Hub", [])
    return {"rows": hub_rows(hubs, home=True)}


def view_hub(key):
    mc = pms(key, **{"X-Plex-Container-Size": 200})
    return {"title": mc.get("title2") or mc.get("title1") or "", "items": items(mc)}


# ---------- biblioteka ----------
SORTS = [("titleSort", "Tytuł"), ("addedAt:desc", "Data dodania"), ("originallyAvailableAt:desc", "Data wydania"),
         ("audienceRating:desc", "Ocena"), ("lastViewedAt:desc", "Ostatnio oglądane"), ("random", "Losowo")]


def view_section(key, sort="titleSort", unwatched="0"):
    params = {"sort": sort}
    if unwatched == "1":
        params["unwatched"] = 1
    mc = pms("/library/sections/%s/all" % key, **params)
    grid = [grid_item(m) for m in mc.get("Metadata", [])]
    return {"title": mc.get("title1", ""), "grid": grid, "sorts": SORTS}


def view_recommended(key):
    hubs = pms("/hubs/sections/%s" % key, count=20, includeImages=1).get("Hub", [])
    return {"rows": hub_rows(hubs)}


def view_collections(key):
    mc = pms("/library/sections/%s/collections" % key)
    return {"grid": [grid_item(m) | {"type": "collection", "sub": "%s elem." % m.get("childCount", "")}
                     for m in mc.get("Metadata", [])]}


def view_collection(key):
    m = meta1(key)
    mc = pms("/library/collections/%s/children" % key)
    return {"title": m.get("title", ""), "art": m.get("art"), "summary": m.get("summary", ""),
            "grid": [grid_item(x) for x in mc.get("Metadata", [])]}


# ---------- szczegóły ----------
def stream_info(m):
    """Plakietki jakości + listy ścieżek (do wyboru przed odtwarzaniem)."""
    media = (m.get("Media") or [{}])[0]
    part = (media.get("Part") or [{}])[0]
    streams = part.get("Stream", [])
    badges = []
    r = media.get("videoResolution")
    if r:
        badges.append({"4k": "4K", "sd": "SD"}.get(r, r.upper() + "p" if r.isdigit() else r.upper()))
    vs = [s for s in streams if s.get("streamType") == 1]
    if vs:
        v = vs[0]
        if v.get("DOVIPresent"):
            badges.append("Dolby Vision")
        if v.get("colorTrc") == "smpte2084" or "HDR10" in (v.get("displayTitle") or ""):
            badges.append("HDR10")
        elif v.get("colorTrc") == "arib-std-b67":
            badges.append("HLG")
    audio, subs = [], [{"id": 0, "title": "Brak", "selected": True}]
    for s in streams:
        if s.get("streamType") == 2:
            audio.append({"id": s["id"], "title": s.get("displayTitle", ""),
                          "detail": s.get("title") or "", "selected": bool(s.get("selected"))})
        elif s.get("streamType") == 3:
            subs.append({"id": s["id"], "title": s.get("displayTitle", ""),
                         "detail": s.get("title") or "", "selected": bool(s.get("selected")),
                         "forced": bool(s.get("forced"))})
    if any(s["selected"] for s in subs[1:]):
        subs[0]["selected"] = False
    if audio and not any(a["selected"] for a in audio):
        audio[0]["selected"] = True
    sel = next((a for a in audio if a["selected"]), None)
    if sel:
        t = sel["title"]
        if "Atmos" in t:
            badges.append("Dolby Atmos")
        for codec, name in (("TRUEHD", "TrueHD"), ("DTS-HD MA", "DTS-HD MA"), ("DTS", "DTS"),
                            ("EAC3", "Dolby Digital+"), ("AC3", "Dolby Digital"), ("AAC", "AAC")):
            if codec in t.upper():
                ch = t.split(codec)[-1] if codec in t else ""
                chs = next((w for w in t.replace(")", " ").split() if w in ("7.1", "5.1", "2.0", "Stereo", "Mono")), "")
                badges.append((name + " " + chs.replace("Stereo", "2.0")).strip())
                break
    return {"badges": badges, "audio": audio, "subs": subs, "part": part.get("id"),
            "file": os.path.basename(part.get("file") or "")}


def people(m):
    out = []
    for kind, label in (("Director", "Reżyseria"), ("Role", None)):
        for p in (m.get(kind) or [])[:20]:
            out.append({"id": p.get("id"), "key": p.get("tagKey"), "type": "person", "name": p.get("tag"),
                        "role": label or p.get("role") or "", "photo": p.get("thumb")})
    return out


def ratings(m):
    out = []
    for r in m.get("Rating") or []:
        img = r.get("image", "")
        if img.startswith("imdb"):
            out.append({"src": "IMDb", "v": "%.1f" % r["value"]})
        elif img.startswith("rottentomatoes") and r.get("type") == "critic":
            out.append({"src": "RT", "v": "%d%%" % round(r["value"] * 10)})
        elif img.startswith("themoviedb") and not any(o["src"] == "IMDb" for o in out):
            out.append({"src": "TMDB", "v": "%.1f" % r["value"]})
    if not out and m.get("audienceRating"):
        out.append({"src": "★", "v": "%.1f" % m["audienceRating"]})
    return out[:3]


def related_rows(m):
    rows = []
    for h in (m.get("Related") or {}).get("Hub", []):
        it = items(h)
        if it:
            rows.append({"title": h.get("title", ""), "items": it})
    return rows[:3]


def extras(m):
    out = []
    for x in (m.get("Extras") or {}).get("Metadata", [])[:15]:
        c = card(x)
        c["sub"] = {"trailer": "Zwiastun", "behindTheScenes": "Za kulisami", "featurette": "Materiał",
                    "deletedScene": "Usunięta scena", "interview": "Wywiad"}.get(x.get("subtype"), "Dodatek")
        c["type"] = "extra"
        out.append(c)
    return out


def view_item(key):
    m = meta1(key, includeExtras=1, includeRelated=1, includeMarkers=1)
    c = card(m)
    c.update(stream_info(m))
    c["ratings"] = ratings(m)
    c["people"] = people(m)
    c["related"] = related_rows(m)
    c["extras"] = extras(m)
    c["tagline"] = m.get("tagline", "")
    c["studio"] = m.get("studio", "")
    c["date"] = m.get("originallyAvailableAt", "")
    c["writers"] = [w["tag"] for w in (m.get("Writer") or [])[:3]]
    c["directors"] = [w["tag"] for w in (m.get("Director") or [])[:3]]
    c["genres"] = [g["tag"] for g in (m.get("Genre") or [])[:4]]
    if m.get("type") == "episode":
        show = meta1(m.get("grandparentRatingKey"))
        c["logo"] = img_of(show, "clearLogo") or img_of(m, "clearLogo")
        c["blur"] = c["blur"] or blur(show)
        c["genres"] = [g["tag"] for g in (show.get("Genre") or [])[:4]]
        c["cr"] = c["cr"] or show.get("contentRating")
        # pozostałe odcinki tego sezonu
        eps = pms("/library/metadata/%s/children" % m.get("parentRatingKey")).get("Metadata", [])
        c["episodes"] = [ep_card(e) for e in eps]
        c["seasonTitle"] = m.get("parentTitle", "")
    trailer = next((x for x in c["extras"] if x["sub"] == "Zwiastun"), None)
    c["trailer"] = trailer["id"] if trailer else None
    c["dl"] = dl_state(key)
    return c


def ep_card(e):
    c = card(e)
    c["title"] = e.get("title", "")
    c["sub"] = "Odcinek %d · %s" % (e.get("index", 0) or 0, mins(e.get("duration")))
    c["epNo"] = e.get("index", 0) or 0
    c["dl"] = dl_state(e.get("ratingKey"))
    c["thumb"] = e.get("thumb")
    return c


def view_show(key):
    m = meta1(key, includeRelated=1, includeOnDeck=1, includeExtras=1)
    c = card(m)
    c["ratings"] = ratings(m)
    c["people"] = people(m)
    c["related"] = related_rows(m)
    c["extras"] = extras(m)
    c["studio"] = m.get("studio", "")
    c["tagline"] = m.get("tagline", "")
    c["genres"] = [g["tag"] for g in (m.get("Genre") or [])[:4]]
    seasons = pms("/library/metadata/%s/children" % key).get("Metadata", [])
    c["seasonList"] = [{"id": s.get("ratingKey"), "title": s.get("title", ""), "index": s.get("index", 0),
                        "poster": s.get("thumb") or m.get("thumb"),
                        "count": s.get("leafCount", 0),
                        "unwatched": s.get("leafCount", 0) - s.get("viewedLeafCount", 0)} for s in seasons]
    od = (m.get("OnDeck") or {}).get("Metadata")
    if isinstance(od, list):
        od = od[0] if od else None
    if od:
        c["next"] = {"id": od.get("ratingKey"), "offset": od.get("viewOffset", 0), "duration": od.get("duration", 0),
                     "label": "S%d · O%d" % (od.get("parentIndex", 0) or 0, od.get("index", 0) or 0),
                     "season": od.get("parentRatingKey")}
    elif seasons:
        # wszystko obejrzane albo nic nie zaczęte: pierwszy odcinek
        first = (pms("/library/metadata/%s/children" % seasons[0]["ratingKey"]).get("Metadata") or [None])[0]
        if first:
            c["next"] = {"id": first.get("ratingKey"), "offset": 0, "duration": first.get("duration", 0),
                         "label": "S%d · O%d" % (first.get("parentIndex", 0) or 0, first.get("index", 0) or 0),
                         "season": first.get("parentRatingKey"), "fresh": True}
    c["unwatched"] = m.get("leafCount", 0) - m.get("viewedLeafCount", 0)
    c["leafCount"] = m.get("leafCount", 0)
    c["seasons"] = len(seasons)
    trailer = next((x for x in c["extras"] if x["sub"] == "Zwiastun"), None)
    c["trailer"] = trailer["id"] if trailer else None
    return c


def view_season(key):
    eps = pms("/library/metadata/%s/children" % key).get("Metadata", [])
    return {"items": [ep_card(e) for e in eps]}


def view_search(q):
    if not q.strip():
        return {"rows": []}
    mc = pms("/hubs/search", query=q, limit=30, includeCollections=1)
    rows = []
    names = {"movie": "Filmy", "show": "Seriale", "episode": "Odcinki", "collection": "Kolekcje", "actor": "Aktorzy",
             "artist": "Wykonawcy", "album": "Albumy", "track": "Utwory"}
    for hub in mc.get("Hub", []):
        t = hub.get("type")
        if t in ("movie", "show", "episode", "collection") and hub.get("Metadata"):
            rows.append({"title": names.get(t, hub.get("title", "")), "items": items(hub), "wide": t == "episode"})
        elif t in ("artist", "album", "track") and hub.get("Metadata"):
            rows.append({"title": names[t], "items": [music_card(m) for m in hub["Metadata"]], "music": t})
    return {"rows": rows}


# ---------- osoba (aktor / reżyser) ----------
wiki_cache = {}
FILM_WORDS = ("aktor", "reżyser", "scenarzyst", "producent", "komik", "artyst", "piosenkar", "muzyk", "model",
              "actor", "actress", "director", "screenwriter", "producer", "comedian", "singer", "musician", "film")


def wiki_bio(name):
    """Biografia z Wikipedii (pl, potem en). Do Wikipedii idzie tylko imię i nazwisko osoby."""
    if name in wiki_cache:
        return wiki_cache[name]
    out = None
    tries = [("pl", name), ("pl", name + " (aktor)"), ("pl", name + " (aktorka)"), ("en", name), ("en", name + " (actor)"),
             ("en", name + " (actress)")]
    for lang, t in tries:
        q = urllib.parse.urlencode({"action": "query", "prop": "extracts|description|pageprops", "exintro": 1,
                                    "explaintext": 1, "redirects": 1, "titles": t, "format": "json", "formatversion": 2})
        try:
            req = urllib.request.Request("https://%s.wikipedia.org/w/api.php?%s" % (lang, q),
                                         headers={"User-Agent": "Hyzi0-Plex/1.1 (home media app)"})
            with urllib.request.urlopen(req, timeout=8, context=CTX) as r:
                p = json.loads(r.read())["query"]["pages"][0]
        except Exception:
            continue
        desc = (p.get("description") or "").lower()
        if p.get("missing") or "disambiguation" in (p.get("pageprops") or {}) or not p.get("extract"):
            continue
        if not any(w in desc + p["extract"][:300].lower() for w in FILM_WORDS):
            continue   # inna osoba o tym samym nazwisku
        out = {"desc": p.get("description") or "", "bio": p["extract"].strip(), "lang": lang, "title": p.get("title")}
        break
    wiki_cache[name] = out
    return out


# ---------- Plex Discover (filmografia spoza biblioteki, jak w oficjalnej aplikacji) ----------
def discover(path, **params):
    url = "https://discover.provider.plex.tv" + path + ("?" + urllib.parse.urlencode(params) if params else "")
    req = urllib.request.Request(url, headers={"X-Plex-Token": cfg["user_token"], "Accept": "application/json",
                                               "X-Plex-Client-Identifier": cfg["client_id"], "X-Plex-Product": "Hyzi0 Plex",
                                               "X-Plex-Language": "pl"})
    with urllib.request.urlopen(req, timeout=15, context=CTX) as r:
        return json.loads(r.read()).get("MediaContainer", {})


local_guids = {"t": 0, "map": {}}
local_guids_lock = threading.Lock()


def local_by_guid():
    """plex://movie/<id> -> pozycja z biblioteki (do oznaczenia 'masz to' i otwierania lokalnie)."""
    with local_guids_lock:
        if time.time() - local_guids["t"] < 600:
            return local_guids["map"]
        mp = {}
        for sec in sections():
            if sec.get("type") not in ("movie", "show"):
                continue
            try:
                for m in pms("/library/sections/%s/all" % sec["key"]).get("Metadata", []):
                    if m.get("guid"):
                        mp[m["guid"]] = grid_item(m)
            except Exception:
                pass
        local_guids.update(t=time.time(), map=mp)
        return mp


def disc_card(m, role=None):
    loc = local_by_guid().get("plex://%s/%s" % (m.get("type"), m.get("ratingKey")))
    sub = " · ".join(x for x in (str(m.get("year") or ""), role or "") if x)
    if loc:
        c = dict(loc); c["sub"] = sub; c["inLib"] = True
        return c
    return {"id": m.get("ratingKey"), "type": "remote", "kind": m.get("type"), "title": m.get("title", ""),
            "sub": sub, "poster": m.get("thumb"), "art": m.get("art")}


SELF_ROLES = ("self", "himself", "herself", "themselves", "narrator (archive")


def discover_rows(key):
    rows = []
    try:
        kf = discover("/library/people/%s/person_known_for" % key).get("Metadata", [])
    except Exception:
        kf = []
    pl_title = {m.get("ratingKey"): m.get("title") for m in kf}
    if kf:
        rows.append({"title": "Najbardziej znane", "items": [disc_card(m, m.get("parentTitle")) for m in kf]})
    try:
        groups = discover("/library/people/%s/credits" % key).get("CreditGroup", [])
    except Exception:
        groups = []
    labels = {"actor": "Filmografia", "director": "Reżyseria", "writer": "Scenariusz"}
    for g in groups:
        if g.get("type") not in labels:
            continue
        seen, its = set(), []
        for cr in g.get("Credit", []):
            m = cr.get("Metadata") or {}
            rk = m.get("ratingKey")
            role = cr.get("role") or ""
            if not rk or rk in seen or not m.get("thumb") or role.lower().startswith(SELF_ROLES):
                continue
            seen.add(rk)
            if rk in pl_title:
                m = dict(m, title=pl_title[rk])
            its.append((m.get("year") or 0, disc_card(m, role if g["type"] == "actor" else None)))
        its.sort(key=lambda x: -x[0])
        if its:
            rows.append({"title": "%s (%d)" % (labels[g["type"]], len(its)), "items": [c for _, c in its]})
    return rows


def view_remote(rk):
    """Tytuł spoza biblioteki: opis z Plex Discover."""
    m = (discover("/library/metadata/%s" % rk, includeRoles=1).get("Metadata") or [{}])[0]
    loc = local_by_guid().get(m.get("guid"))
    cast = []
    for kind, label in (("Director", "Reżyseria"), ("Role", None)):
        for p in (m.get(kind) or [])[:20]:
            cast.append({"key": p.get("id"), "type": "person", "name": p.get("tag"), "role": label or p.get("role") or "",
                         "photo": p.get("thumb")})
    return {"id": rk, "title": m.get("title", ""), "orig": m.get("originalTitle") if m.get("originalTitle") != m.get("title") else "",
            "year": m.get("year"), "kind": m.get("type"), "summary": m.get("summary", ""), "tagline": m.get("tagline", ""),
            "duration": m.get("duration", 0), "rating": m.get("audienceRating") or m.get("rating"),
            "content": m.get("contentRating", ""), "genres": [g.get("tag") for g in (m.get("Genre") or [])][:3],
            "poster": m.get("thumb"), "art": m.get("art"), "people": cast, "local": loc}


def view_person(pid, name="", key=""):
    d = {}
    if pid:
        try:
            d = (pms("/library/people/%s" % pid).get("Directory") or [{}])[0]
        except Exception:
            d = {}
    key = key or d.get("tagKey") or ""
    info = {}
    if key:
        try:
            info = (discover("/library/people/%s" % key).get("Metadata") or [{}])[0]
        except Exception:
            info = {}
    name = d.get("tag") or info.get("title") or name
    born = info.get("bornAt") or ""
    out = {"id": pid, "name": name, "photo": d.get("thumb") or info.get("thumb"), "rows": [],
           "born": ".".join(reversed(born.split("-"))) if born else "", "place": info.get("birthPlace") or "",
           "died": ".".join(reversed((info.get("diedAt") or "").split("-"))) if info.get("diedAt") else ""}
    secs = [s for s in sections() if s.get("type") in ("movie", "show")] if pid else []
    # Plex trzyma osobę jako jeden tag: filtr actor=id zwraca też tytuły, które ta osoba reżyserowała
    for s in secs:
        try:
            mc = pms("/library/sections/%s/all" % s["key"], actor=pid)
        except Exception:
            continue
        it = [grid_item(m) for m in mc.get("Metadata", [])]
        if it:
            it.sort(key=lambda x: -(int(x["sub"]) if str(x.get("sub", "")).isdigit() else 0))
            out["rows"].append({"title": "W Twojej bibliotece: %s (%d)" % (s["title"].lower(), len(it)), "items": it})
    out["wiki"] = wiki_bio(name) if name else None
    if not out["wiki"] and info.get("summary"):
        out["wiki"] = {"desc": "", "bio": info["summary"], "lang": "plex"}
    if key:
        out["rows"] += discover_rows(key)
    return out


# ---------- akcje ----------
def set_watched(key, watched):
    path = "/:/scrobble" if watched else "/:/unscrobble"
    http(srv_url(path, key=key, identifier="com.plexapp.plugins.library"), token=cfg["server_token"])


def set_streams(part, audio=None, sub=None):
    params = {"allParts": 1}
    if audio is not None:
        params["audioStreamID"] = audio
    if sub is not None:
        params["subtitleStreamID"] = sub
    http(srv_url("/library/parts/%s" % part, **params), method="PUT", token=cfg["server_token"])


# ---------- odtwarzanie: natywny odtwarzacz (PlayerActivity) ----------
def tok_url(path):
    return srv_url(path, **{"X-Plex-Token": cfg["server_token"]})


# ---------- automatyczny wybór polskich napisów ----------
SUB_CHOICE = os.path.join(CONF_DIR, "napisy-wybor.json")   # pozycje, w których napisy wybrano ręcznie
TEXT_SUBS = ("srt", "subrip", "ass", "ssa", "vtt", "webvtt", "mov_text", "tx3g")


def sub_choice():
    try:
        with open(SUB_CHOICE) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def sub_choice_set(key):
    c = sub_choice()
    c[str(key)] = time.time()
    with open(SUB_CHOICE + ".tmp", "w") as f:
        json.dump(c, f)
    os.replace(SUB_CHOICE + ".tmp", SUB_CHOICE)


def is_pl(s):
    if (s.get("lang") or "").lower() in ("pol", "pl", "pl-pl"):
        return True
    return "pol" in ((s.get("title") or "") + " " + (s.get("detail") or "")).lower()


def auto_subs(d):
    """Obcy dźwięk -> polskie napisy (tekstowe przed obrazkowymi). Polski dźwięk -> bez zmian.
    Ręczny wybór w odtwarzaczu (zapamiętany) zawsze wygrywa."""
    subs = d.get("subs") or []
    if not subs or str(d["id"]) in sub_choice():
        return
    aud = next((a for a in d.get("audio") or [] if a.get("selected")), (d.get("audio") or [None])[0])
    if aud and is_pl(aud):
        return
    cur = next((x for x in subs if x.get("selected")), None)
    if cur and is_pl(cur) and not cur.get("forced"):
        return
    ok = [x for x in subs if is_pl(x) and not x.get("forced")
          and not (x.get("url") and (x.get("codec") or "").lower() in ("pgs", "vobsub", "dvd_subtitle"))]
    if not ok:
        return
    ok.sort(key=lambda x: ((x.get("codec") or "").lower() not in TEXT_SUBS, not x.get("url")))
    for x in subs:
        x["selected"] = x is ok[0]


def play_desc(key, offset=0, pqid=None):
    """Wszystko, czego potrzebuje odtwarzacz: adres pliku, ścieżki, znaczniki, kolejka."""
    m = meta1(key, includeMarkers=1, includeChapters=1)
    c = card(m)
    info = stream_info(m)
    media = (m.get("Media") or [{}])[0]
    part = (media.get("Part") or [{}])[0]
    d = {"id": str(key), "type": m.get("type"), "title": c["title"],
         "sub": c.get("epTitle") or (str(m.get("year")) if m.get("year") else ""),
         "se": ("Sezon %d · Odcinek %d" % (m.get("parentIndex", 0) or 0, m.get("index", 0) or 0)) if m.get("type") == "episode" else "",
         "url": tok_url(part.get("key")), "offset": int(offset or 0), "duration": m.get("duration", 0) or part.get("duration", 0),
         "part": part.get("id"), "badges": info["badges"], "offline": False, "pq": pqid,
         "bif": "/api/bifjpg?part=%s" % part.get("id") if part.get("indexes") == "sd" else None,
         "markers": [{"type": x.get("type"), "start": x.get("startTimeOffset", 0), "end": x.get("endTimeOffset", 0),
                      "final": bool(x.get("final"))} for x in m.get("Marker") or []],
         "chapters": [x.get("startTimeOffset", 0) for x in m.get("Chapter") or []],
         "audio": [], "subs": []}
    for s in part.get("Stream", []):
        if s.get("streamType") == 2:
            d["audio"].append({"id": s["id"], "title": s.get("displayTitle", ""), "detail": s.get("title") or "",
                               "selected": bool(s.get("selected")), "lang": s.get("languageCode")})
        elif s.get("streamType") == 3:
            d["subs"].append({"id": s["id"], "title": s.get("displayTitle", ""), "detail": s.get("title") or "",
                              "selected": bool(s.get("selected")), "forced": bool(s.get("forced")),
                              "codec": s.get("codec"), "lang": s.get("languageCode"),
                              "url": tok_url(s["key"]) if s.get("key") else None})
    auto_subs(d)
    return d


def pq_neighbour(pqid, key, step):
    if not pqid:
        return None
    lst = pms("/playQueues/%s" % pqid, window=200).get("Metadata", [])
    ids = [x.get("ratingKey") for x in lst]
    if str(key) not in ids:
        return None
    i = ids.index(str(key)) + step
    if 0 <= i < len(lst):
        return lst[i]
    return None


def player_next(pqid, key, step=1):
    n = pq_neighbour(pqid, key, step)
    if not n:
        return {}
    off = n.get("viewOffset", 0) if step > 0 and not n.get("viewCount") else 0
    return play_desc(n["ratingKey"], off, pqid)


def play(key, offset=0, shuffle=False, extra=False):
    music.stop()
    uri = "server://%s/com.plexapp.plugins.library/library/metadata/%s" % (cfg["server_id"], key)
    pq = {"type": "video", "continuous": 0 if extra else 1, "own": 1, "uri": uri}
    if shuffle:
        pq["shuffle"] = 1
    pq = http(srv_url("/playQueues", **pq), method="POST", token=cfg["server_token"]).get("MediaContainer", {})
    first = pq.get("playQueueSelectedItemID")
    sel = next((x for x in pq.get("Metadata", []) if x.get("playQueueItemID") == first), None)
    if sel:
        key = sel.get("ratingKey", key)
    bridge().play(json.dumps(play_desc(key, offset, pq.get("playQueueID"))))


def player_progress(d):
    """Postęp z odtwarzacza: online -> /:/timeline (serwer sam oznacza obejrzane przy końcu), offline -> zapis lokalny."""
    key, t, dur, state = str(d["id"]), int(d.get("t", 0)), int(d.get("dur") or 0), d.get("state", "playing")
    if d.get("offline"):
        if state in ("stopped", "paused") or d.get("periodic"):
            offline_progress(key, t, dur)
        return
    params = dict(ratingKey=key, key="/library/metadata/%s" % key, state=state, time=t, duration=dur)
    if d.get("pq"):
        params["containerKey"] = "/playQueues/%s" % d["pq"]
    http(srv_url("/:/timeline", **params), token=cfg["server_token"], timeout=8)
    if state == "stopped" and dur and t > 0.92 * dur:
        set_watched(key, True)


def mpv_playing():
    try:
        return bool(bridge().isVideoPlaying())
    except Exception:
        return False


def quit_kiosk():
    bridge().quit()


# ---------- miniatury przewijania (BIF) ----------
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
        bif_cache[part] = (ts, frames, data)
        return bif_cache[part]


def bif_jpeg(part, t_ms):
    import bisect
    ts, frames, data = bif_load(part)
    i = max(0, min(len(ts) - 1, bisect.bisect_right(ts, t_ms) - 1))
    off, size = frames[i]
    return data[off:off + size]


# ---------- wyszukiwanie napisów (OpenSubtitles przez serwer Plex) ----------
LANGS = [("pl", "Polski"), ("en", "Angielski"), ("de", "Niemiecki"), ("fr", "Francuski"), ("es", "Hiszpański"),
         ("it", "Włoski"), ("cs", "Czeski"), ("uk", "Ukraiński"), ("ru", "Rosyjski"), ("pt", "Portugalski")]


def _tokens(s):
    import re
    return {t for t in re.split(r"[^a-z0-9]+", (s or "").lower()) if len(t) > 1 and not t.isdigit() or t in ("2160p", "1080p", "720p")}


def sub_search(key, lang="pl"):
    m = meta1(key)
    part = ((m.get("Media") or [{}])[0].get("Part") or [{}])[0]
    fname = os.path.basename(part.get("file") or "")
    ft = _tokens(fname)
    mc = pms("/library/metadata/%s/subtitles" % key, language=lang, hearingImpaired=0, forced=0)
    out = []
    for s in mc.get("Stream", []):
        st = _tokens(s.get("title"))
        match = len(st & ft) / max(1, len(st | ft)) if st and ft else 0
        out.append({"key": s.get("key"), "title": s.get("title") or s.get("displayTitle", ""),
                    "provider": s.get("providerTitle", ""), "score": int(float(s.get("score") or 0)),
                    "hi": bool(s.get("hearingImpaired")), "match": round(match, 2)})
    out.sort(key=lambda x: (-x["match"], -x["score"]))
    for o in out[:3]:
        o["good"] = o["match"] >= 0.35
    return {"results": out, "file": fname}


def sub_download(key, skey, fetch=False):
    """Pobiera wybrane napisy na serwer, wybiera je jako domyślne; opcjonalnie zapisuje plik lokalnie (dla mpv)."""
    def subs_of(m):
        p = ((m.get("Media") or [{}])[0].get("Part") or [{}])[0]
        return p, {s["id"]: s for s in p.get("Stream", []) if s.get("streamType") == 3}
    part, before = subs_of(meta1(key))
    http(srv_url("/library/metadata/%s/subtitles" % key, key=skey), method="PUT", token=cfg["server_token"])
    new = None
    for _ in range(40):
        time.sleep(0.5)
        part, after = subs_of(meta1(key))
        added = [s for i, s in after.items() if i not in before]
        if added:
            new = added[0]
            break
    if not new:
        raise RuntimeError("serwer nie pobrał napisów (spróbuj innych)")
    set_streams(part["id"], sub=new["id"])
    out = {"id": new["id"], "title": new.get("displayTitle", ""), "detail": new.get("title") or ""}
    if fetch and new.get("key"):
        body, _ = http(srv_url(new["key"]), token=cfg["server_token"], raw=True)
        os.makedirs(THUMB_DIR, exist_ok=True)
        path = os.path.join(THUMB_DIR, "sub-%s.%s" % (new["id"], new.get("codec") or "srt"))
        with open(path, "wb") as f:
            f.write(body)
        out["path"] = path
    return out


# ---------- pobieranie do oglądania offline ----------
DL_DIR = os.environ["PLEXTV_DL"]
DL_MARGIN = 3 * 1024 ** 3      # zostaw zawsze 3 GB wolnego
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


LITE_KBPS = 8000      # wersja lekka: 1080p HEVC ~8 Mb/s + AAC 5.1
LITE_PROFILE = ("add-transcode-target(type=videoProfile&context=static&protocol=http&container=mkv"
                "&videoCodec=hevc&audioCodec=aac,ac3,eac3&subtitleCodec=srt,ass)")


def lite_size(m):
    src = ((m.get("Media") or [{}])[0].get("bitrate") or LITE_KBPS)
    return int((m.get("duration") or 0) / 1000 * (min(LITE_KBPS, src) + 450) * 1000 / 8)


def dl_options(key):
    m = meta1(key)
    if m.get("type") in ("season", "show"):
        kids = pms("/library/metadata/%s/%s" % (key, "children" if m["type"] == "season" else "allLeaves"),
                   **{"X-Plex-Container-Start": 0, "X-Plex-Container-Size": 1}).get("Metadata") or [{}]
        m = meta1(kids[0].get("ratingKey"))
    media = (m.get("Media") or [{}])[0]
    part = (media.get("Part") or [{}])[0]
    v = next((x for x in part.get("Stream", []) if x.get("streamType") == 1), {})
    hdr = "Dolby Vision" if v.get("DOVIPresent") else "HDR" if (v.get("colorTrc") in ("smpte2084", "arib-std-b67")) else ""
    big = (media.get("height") or 0) > 1100 or (media.get("bitrate") or 0) > LITE_KBPS * 1.6
    return {"orig": int(part.get("size") or 0), "lite": lite_size(m), "liteOk": big,
            "res": media.get("videoResolution"), "hdr": hdr}


def dlq_id():
    q = pms("/downloadQueue", method="POST").get("DownloadQueue") or [{}]
    return q[0].get("id")


def dl_enqueue(key, lite=False):
    if key in dl and dl[key]["status"] in ("queued", "downloading", "done"):
        return dl[key]
    m = meta1(key, includeMarkers=1, includeChapters=1)
    if m.get("type") not in ("movie", "episode"):
        raise RuntimeError("można pobrać tylko film albo odcinek")
    part = ((m.get("Media") or [{}])[0].get("Part") or [{}])[0]
    size = lite_size(m) if lite else int(part.get("size") or 0)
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
                            "key": s.get("key"), "codec": s.get("codec"), "selected": bool(s.get("selected")),
                            "lang": s.get("languageCode"), "forced": bool(s.get("forced"))})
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
    if lite:
        dl_make_lite(e, m)
    with dl_lock:
        dl[key] = e
        dl_save(e)
    try:
        auto_follow(e)
    except Exception:
        pass
    dl_wake.set()
    return e


def dl_make_lite(e, m):
    """Zleć serwerowi konwersję (kolejka pobierania Plexa) i dopasuj opis ścieżek do pliku wynikowego."""
    d = {"id": e["id"], "audio": [], "subs": []}
    for st in e["streams"]:
        x = {"id": st["id"], "title": st["title"], "detail": st["detail"], "selected": st["selected"], "lang": st.get("lang"),
             "forced": st.get("forced"), "codec": st.get("codec"), "url": st.get("key")}
        (d["audio"] if st["type"] == 2 else d["subs"]).append(x)
    auto_subs(d)
    aud = next((a for a in d["audio"] if a["selected"]), (d["audio"] or [None])[0])
    sub = next((x for x in d["subs"] if x["selected"] and not x["url"]
                and (x.get("codec") or "").lower() in TEXT_SUBS), None)
    params = {"keys": "/library/metadata/%s" % e["id"], "videoResolution": "1920x1080", "maxVideoBitrate": LITE_KBPS,
              "videoQuality": 100, "audioChannelCount": 6, "subtitles": "auto",
              "X-Plex-Client-Profile-Name": "Generic", "X-Plex-Client-Profile-Extra": LITE_PROFILE}
    if aud:
        params["audioStreamID"] = aud["id"]
    if sub:
        params["subtitleStreamID"] = sub["id"]
    q = dlq_id()
    r = pms("/downloadQueue/%s/add" % q, method="POST", **params)
    item = (r.get("AddedQueueItems") or [{}])[0].get("id")
    if not item:
        raise RuntimeError("serwer nie przyjął konwersji")
    # w pliku wynikowym: jedna ścieżka dźwięku, wybrane napisy wbudowane + zewnętrzne pliki napisów
    e["streams"] = [dict(st, selected=True) for st in e["streams"] if aud and st["id"] == aud["id"]] + \
        [dict(st, selected=bool(sub and st["id"] == sub["id"])) for st in e["streams"]
         if st["type"] == 3 and (st.get("key") or (sub and st["id"] == sub["id"]))]
    e["lite"] = {"queue": q, "item": item}
    e["ext"] = ".mkv"
    e["badges"] = ["1080p", "HEVC", "wersja lekka"] + [b for b in e.get("badges", []) if "napisy" in b.lower()]


def dl_lite_wait(e):
    """Czekaj, aż serwer skończy konwersję; postęp w e["conv"]."""
    q, item = e["lite"]["queue"], e["lite"]["item"]
    while True:
        if e["id"] in dl_cancel:
            raise InterruptedError
        its = pms("/downloadQueue/%s/items" % q).get("DownloadQueueItem") or []
        x = next((i for i in its if i.get("id") == item), None)
        if x is None:
            raise RuntimeError("konwersja zniknęła z kolejki serwera")
        if x.get("status") == "available":
            e.pop("conv", None)
            return
        if x.get("status") in ("error", "expired"):
            raise RuntimeError("konwersja nieudana: " + str((x.get("DecisionResult") or {}).get("generalDecisionText", "")))
        e["conv"] = (x.get("TranscodeSession") or {}).get("progress", 0) or 0
        time.sleep(5)


def dl_lite_drop(e):
    if e.get("lite"):
        try:
            pms("/downloadQueue/%s/items/%s" % (e["lite"]["queue"], e["lite"]["item"]), method="DELETE")
        except Exception:
            pass


def dl_enqueue_season(season, unwatched_only, lite=False):
    eps = pms("/library/metadata/%s/children" % season).get("Metadata", [])
    n = 0
    for ep in eps:
        if unwatched_only and ep.get("viewCount") and not ep.get("viewOffset"):
            continue
        dl_enqueue(ep["ratingKey"], lite)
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
    if e.get("lite"):
        dl_lite_wait(e)
        src = srv_url("/downloadQueue/%s/item/%s/media" % (e["lite"]["queue"], e["lite"]["item"]))
    else:
        src = srv_url(e["src"]["part"], download=1)
    if got:
        h["Range"] = "bytes=%d-" % got
    req = urllib.request.Request(src, headers=h)
    with urllib.request.urlopen(req, timeout=60, context=CTX) as r:
        if got and r.status != 206:
            got = 0
        if e.get("lite"):
            cr = r.headers.get("Content-Range") or ""
            total = int(cr.rsplit("/", 1)[1]) if "/" in cr and cr.rsplit("/", 1)[1].isdigit() else got + int(r.headers.get("Content-Length") or 0)
            if total:
                e["size"] = total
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
    dl_lite_drop(e)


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
        try:
            auto_check(force=auto_due[0])
            auto_due[0] = False
        except Exception as ex:
            log("na bieżąco: błąd %s" % ex)
        try:
            if not any(x["status"] in ("queued", "downloading") for x in dl.values()):
                keep_update()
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
                bridge().downloading(True)   # usługa pierwszoplanowa: Android nie zabije pobierania w tle
            except Exception:
                pass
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
                e["status"] = "queued" if "za mało" not in str(ex) and "konwersja" not in str(ex) else "error"
                if e["status"] == "queued":
                    dl_save(e)
                    dl_wake.wait(60)
                continue
            dl_rt.pop(e["id"], None)
            dl_save(e)
        try:
            keep_update()
        except Exception:
            pass


def dl_delete(key):
    import shutil
    dl_cancel.add(key)
    with dl_lock:
        e = dl.pop(key, None)
    if e and e.get("status") != "done":
        dl_lite_drop(e)
    time.sleep(0.3)
    shutil.rmtree(dl_dir(key), ignore_errors=True)
    dl_cancel.discard(key)


# ----- seriale "na bieżąco": dociągaj kolejne odcinki, usuwaj obejrzane -----
AUTO_FILE = os.path.join(CONF_DIR, "seriale-auto.json")
AUTO_KEEP = 2            # tyle nieobejrzanych odcinków ma czekać pobranych
auto_last = [0]


def log(msg):
    print(msg, flush=True)


def auto_conf():
    try:
        with open(AUTO_FILE) as f:
            c = json.load(f)
    except Exception:
        c = {}
    if "shows" not in c:     # pierwszy raz: śledź seriale, z których coś już jest pobrane
        c["shows"] = {str(e["show"]): {"lite": bool(e.get("lite")), "title": e.get("showTitle")}
                      for e in list(dl.values()) if e.get("type") == "episode" and e.get("show")}
        c.setdefault("on", True)
        auto_save(c)
    c.setdefault("on", True)
    return c


def auto_save(c):
    tmp = AUTO_FILE + ".tmp"
    with open(tmp, "w") as f:
        json.dump(c, f)
    os.replace(tmp, AUTO_FILE)


def auto_follow(e):
    """Pobrano odcinek: śledź serial (jakość jak w tym pobraniu)."""
    if e.get("type") != "episode" or not e.get("show"):
        return
    c = auto_conf()
    c["shows"][str(e["show"])] = {"lite": bool(e.get("lite")), "title": e.get("showTitle") or e.get("title")}
    auto_save(c)


def auto_unfollow_if_empty(show):
    if not show:
        return
    if any(str(x.get("show")) == str(show) for x in dl.values()):
        return
    c = auto_conf()
    if c["shows"].pop(str(show), None) is not None:
        auto_save(c)


def auto_check(force=False):
    """Co ~10 min (gdy serwer dostępny): dla śledzonych seriali usuń obejrzane pobrane odcinki
    i dobierz kolejne, żeby czekało AUTO_KEEP nieobejrzanych."""
    if not force and time.time() - auto_last[0] < 600:
        return
    c = auto_conf()
    if not c["on"] or not c["shows"]:
        return
    if not server_online():
        return
    auto_last[0] = time.time()
    for show, info in list(c["shows"].items()):
        try:
            eps = pms("/library/metadata/%s/allLeaves" % show).get("Metadata", [])
        except Exception:
            continue
        eps = [x for x in eps if (x.get("parentIndex") or 0) > 0]
        eps.sort(key=lambda x: (x.get("parentIndex") or 0, x.get("index") or 0))
        seen = lambda x: bool(x.get("viewCount")) and not x.get("viewOffset")
        # obejrzane (na serwerze) i już zsynchronizowane pobrania: usuń
        for x in eps:
            e = dl.get(str(x["ratingKey"]))
            if e and e.get("status") == "done" and seen(x) and not e.get("sync"):
                log("na bieżąco: usuwam obejrzany %s" % e.get("title"))
                dl_delete(e["id"])
        # od ostatniego obejrzanego: kolejne nieobejrzane, aż AUTO_KEEP czeka pobranych
        last = max([i for i, x in enumerate(eps) if seen(x)], default=-1)
        have = 0
        for x in eps[last + 1:]:
            if have >= AUTO_KEEP:
                break
            if seen(x):
                continue
            k = str(x["ratingKey"])
            if k not in dl or dl[k]["status"] == "error":
                try:
                    if k in dl:
                        dl_delete(k)
                    dl_enqueue(k, info.get("lite", False))
                    log("na bieżąco: pobieram %s" % x.get("title"))
                except Exception as ex:
                    log("na bieżąco: %s" % ex)
                    break
            have += 1


def dl_file_url(e, name):
    for ext in (".jpg", ".png"):
        if os.path.exists(os.path.join(dl_dir(e["id"]), name + ext)):
            return "/dl/%s/%s%s" % (e["id"], name, ext)
    return None


def dl_public(e):
    out = {k: e.get(k) for k in ("id", "type", "title", "epTitle", "sub", "show", "showTitle", "index", "parentIndex",
                                 "year", "summary", "duration", "cr", "rating", "genres", "blur", "badges", "size",
                                 "got", "status", "error", "offset", "watched", "added", "conv")}
    out["lite"] = bool(e.get("lite"))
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
    return {"items": items, "free": dl_free(), "dir": DL_DIR, "music": mdl_public(), "auto": auto_conf()["on"]}


def dl_state(key):
    e = dl.get(str(key))
    if not e:
        return None
    return {"status": e["status"], "got": e.get("got", 0), "size": e["size"]}


def offline_desc(key, offset=None):
    e = dl.get(key)
    if not e or e["status"] != "done":
        raise RuntimeError("pozycja nie jest pobrana")
    d = {"id": key, "type": e["type"], "title": e["title"],
         "sub": e.get("epTitle") or (str(e.get("year")) if e.get("year") else ""),
         "se": ("Sezon %d · Odcinek %d" % (e.get("parentIndex") or 0, e.get("index") or 0)) if e["type"] == "episode" else "",
         "url": "file://" + e["file"], "offset": int(e.get("offset", 0) if offset is None else offset),
         "duration": e["duration"], "part": "off" + key, "badges": e.get("badges", []), "offline": True, "pq": None,
         "bif": "/api/bifjpg?part=off%s" % key if os.path.exists(os.path.join(dl_dir(key), "index.bif")) else None,
         "markers": [dict(x, start=int(x["start"] * 1000), end=int(x["end"] * 1000)) for x in e.get("markers", [])],
         "chapters": [int(x * 1000) for x in e.get("chapters", [])], "audio": [], "subs": []}
    for s in e["streams"]:
        if s["type"] == 2:
            d["audio"].append({"id": s["id"], "title": s["title"], "detail": s["detail"], "selected": s.get("selected"), "lang": s.get("lang")})
        elif s["type"] == 3 and (not s.get("key") or s.get("file")):
            d["subs"].append({"id": s["id"], "title": s["title"], "detail": s["detail"], "selected": s.get("selected"),
                              "codec": s.get("codec"), "lang": s.get("lang"), "forced": s.get("forced", False),
                              "url": "file://" + s["file"] if s.get("file") else None})
    auto_subs(d)
    return d


def offline_play(key, offset=None):
    music.stop()
    bridge().play(json.dumps(offline_desc(key, offset)))


auto_due = [True]      # przy starcie i po obejrzeniu odcinka sprawdź od razu


def offline_progress(key, t_ms, dur_ms=None):
    e = dl.get(key)
    if not e:
        return
    d = dur_ms or e.get("duration") or 0
    if d and t_ms > 0.92 * d:
        if not e.get("watched"):
            auto_due[0] = True
        e["watched"], e["offset"] = True, 0
    else:
        e["offset"] = int(t_ms)
        e["watched"] = False
    e["sync"] = True
    dl_save(e)
    threading.Thread(target=lambda: (dl_sync()), daemon=True).start()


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
MUSIC_SORTS = [("titleSort", "Tytuł"), ("artist.titleSort,album.titleSort", "Wykonawca"),
               ("addedAt:desc", "Data dodania"), ("year:desc", "Rok wydania"),
               ("lastViewedAt:desc", "Ostatnio słuchane"), ("viewCount:desc", "Najczęściej słuchane"),
               ("random", "Losowo")]


def music_card(m):
    t = m.get("type")
    c = {"id": m.get("ratingKey"), "type": t, "title": m.get("title", ""), "sub": "",
         "poster": m.get("thumb"), "art": m.get("art"), "summary": m.get("summary", "")}
    if t == "album":
        c["sub"] = " · ".join(x for x in (m.get("parentTitle", ""), str(m.get("year") or "")) if x)
        c["artist"] = m.get("parentRatingKey")
        c["artistTitle"] = m.get("parentTitle", "")
        c["year"] = m.get("year")
    elif t == "track":
        c["sub"] = " · ".join(x for x in (m.get("originalTitle") or m.get("grandparentTitle", ""), m.get("parentTitle", "")) if x)
        c["poster"] = m.get("parentThumb") or m.get("thumb")
        c["art"] = m.get("grandparentArt") or m.get("art")
        c["album"] = m.get("parentRatingKey")
        c["artist"] = m.get("grandparentRatingKey")
        c["duration"] = m.get("duration", 0)
    elif t == "playlist":
        n = m.get("leafCount", 0)
        c["sub"] = "%d utw. · %s" % (n, mins(m.get("duration"))) if n else "pusta"
        c["poster"] = m.get("composite") or m.get("thumb")
        c["smart"] = bool(m.get("smart"))
    elif t == "artist":
        c["genres"] = [g["tag"] for g in (m.get("Genre") or [])[:3]]
    return c


def track_info(m):
    part = ((m.get("Media") or [{}])[0].get("Part") or [{}])[0]
    media = (m.get("Media") or [{}])[0]
    return {"id": m.get("ratingKey"), "title": m.get("title", ""),
            "artist": m.get("originalTitle") or m.get("grandparentTitle", ""),
            "album": m.get("parentTitle", ""), "year": m.get("parentYear") or m.get("year"),
            "albumId": m.get("parentRatingKey"), "artistId": m.get("grandparentRatingKey"),
            "thumb": m.get("parentThumb") or m.get("thumb"), "art": m.get("grandparentArt") or m.get("art"),
            "duration": m.get("duration", 0), "index": m.get("index"), "disc": m.get("parentIndex"),
            "part": part.get("key"), "size": int(part.get("size") or 0),
            "ext": os.path.splitext(part.get("file") or part.get("key") or ".mp3")[1] or ".mp3",
            "fmt": " ".join(x for x in ((media.get("audioCodec") or "").upper(),
                                        "%d kbps" % media["bitrate"] if media.get("bitrate") else "") if x)}


def big(path, **params):
    params["X-Plex-Container-Start"] = 0
    params.setdefault("X-Plex-Container-Size", 5000)
    return pms(path, **params)


def view_music_home(sec):
    hubs = pms("/hubs/sections/%s" % sec, count=20, includeImages=1).get("Hub", [])
    rows = []
    for h in hubs:
        it = [music_card(m) for m in h.get("Metadata", []) or [] if m.get("type") in ("album", "artist", "track", "playlist")]
        if it:
            rows.append({"title": h.get("title", ""), "items": it})
    return {"rows": rows}


def view_music_grid(sec, kind, sort="titleSort"):
    if kind == "playlists":
        mc = pms("/playlists", playlistType="audio")
        return {"grid": [music_card(m) for m in mc.get("Metadata", []) if m.get("leafCount")]}
    typ = 8 if kind == "artists" else 9
    mc = big("/library/sections/%s/all" % sec, type=typ, sort=sort)
    return {"grid": [music_card(m) for m in mc.get("Metadata", [])], "sorts": MUSIC_SORTS}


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
    c["mdl"] = mdl_status("artist", key)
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
    c["mdl"] = mdl_status("album", key)
    return c


PLAYLIST_SHOW = 400   # długie playlisty: lista pokazuje początek, „Odtwórz” gra całość


def view_playlist(key):
    m = meta1(key)
    c = music_card(m)
    tracks = [track_info(t) for t in big("/playlists/%s/items" % key).get("Metadata", []) if t.get("type") == "track"]
    c["count"] = len(tracks)
    c["total"] = sum(t["duration"] or 0 for t in tracks)
    c["tracks"] = tracks[:PLAYLIST_SHOW]
    c["mdl"] = mdl_status("playlist", key)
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


_bg_busy = set()


def bg_http(url, drop=False):
    """Zgłoszenie do Plexa w tle: bez sieci nic nie blokuje odtwarzacza. drop=True: pomiń, jeśli poprzednie jeszcze wisi."""
    kind = url.split("?")[0]
    if drop and kind in _bg_busy:
        return

    def run():
        _bg_busy.add(kind)
        try:
            http(url, token=cfg["server_token"], timeout=5)
        except Exception:
            pass
        finally:
            _bg_busy.discard(kind)
    threading.Thread(target=run, daemon=True).start()


class Music:
    """Kolejka gra w MusicService (ExoPlayer); tu mapowanie utworów i raportowanie do Plexa."""
    def __init__(self):
        self.lock = threading.RLock()
        self.by_id = {}
        self.shuffle = False
        self.seen = {"id": None, "t": 0, "dur": 0, "done": False}
        self.last_tl = 0
        self.idle_since = None

    def running(self):
        try:
            return bool(bridge().musicActive())
        except Exception:
            return False

    def items(self, tracks):
        out = []
        for t in tracks:
            loc = mdl_local(t["id"])
            if loc:
                t = loc
            self.by_id[t["id"]] = t
            if loc:
                art = "http://127.0.0.1:8765" + t["thumb"] if t.get("thumb") else None
                url = "file://" + loc["file"]
            else:
                art = srv_url("/photo/:/transcode", width=512, height=512, minSize=1, upscale=1, url=t["thumb"],
                              **{"X-Plex-Token": cfg["server_token"]}) if t.get("thumb") else None
                url = tok_url(t["part"])
            out.append({"id": t["id"], "url": url, "title": t["title"], "artist": t["artist"],
                        "album": t["album"], "art": art})
        return json.dumps(out)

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
        with self.lock:
            self.report_end()
            self.by_id = {}
            bridge().stopVideo()
            bridge().musicPlay(self.items(tracks), start)
            self.shuffle = shuffle
            self.idle_since = None

    def enqueue(self, tracks, nxt=False):
        tracks = [t for t in tracks if t.get("part")]
        with self.lock:
            if not self.running() or self.state().get("idle"):
                return self.play(tracks)
            bridge().musicAdd(self.items(tracks), bool(nxt))

    def stop(self):
        with self.lock:
            if not self.running():
                return
            self.report_end()
            bridge().musicStop()
            self.by_id = {}
            self.seen = {"id": None, "t": 0, "dur": 0, "done": False}

    def ctl(self, cmd, arg=None):
        if cmd == "stop":
            return self.stop()
        if not self.running():
            raise RuntimeError("muzyka nie gra")
        if cmd == "shuffle":
            self.shuffle = not self.shuffle
            bridge().musicCtl("shuffle", "1" if self.shuffle else "0")
        elif cmd in ("pause", "next", "prev", "seek", "jump", "repeat", "sleep"):
            bridge().musicCtl(cmd, "" if arg is None else str(arg))
        else:
            raise RuntimeError("nieznana komenda")

    def state(self, queue=0):
        try:
            st = json.loads(str(bridge().musicState(int(queue))))
        except Exception:
            return {"active": False}
        if not st.get("active"):
            return {"active": False}
        out = {k: st.get(k) for k in ("active", "pos", "time", "paused", "idle", "repeat", "count", "sleep")}
        out["shuffle"] = self.shuffle
        cur = self.by_id.get(st.get("cur"))
        if cur:
            out["cur"] = dict(cur, duration=int(st.get("dur") or 0) or cur.get("duration", 0))
        if queue:
            out["queue"] = [dict(self.by_id.get(i) or {"title": "?"}, qi=q) for q, i in st.get("queue", [])]
        return out

    # ----- raportowanie do Plexa (ostatnio słuchane, liczba odtworzeń) -----
    def report_end(self):
        s = self.seen
        if s["id"] and not s["done"] and s["dur"] and (s["t"] >= 0.5 * s["dur"] or s["t"] >= 240):
            s["done"] = True
            bg_http(srv_url("/:/scrobble", key=s["id"], identifier="com.plexapp.plugins.library"))

    def tick(self):
        if not self.running():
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
            bg_http(srv_url("/:/timeline", ratingKey=cur["id"], key="/library/metadata/%s" % cur["id"],
                            state="paused" if st["paused"] else "playing", time=int(st["time"] * 1000),
                            duration=cur.get("duration") or 0), drop=True)


music = Music()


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
    if kind == "mdl":
        tracks = mdl_tracks(key)
    elif d.get("ids"):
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


# ---------- pobieranie muzyki (na tę samą kartę co filmy) ----------
MDL_DIR = os.path.join(os.path.dirname(DL_DIR), "muzyka")
MDL_DB = os.path.join(MDL_DIR, "muzyka.json")
mdl = {}        # id utworu -> track_info + status/got/file
mdl_coll = {}   # "album:<id>" / "artist:<id>" / "playlist:<id>" -> {kind, id, title, sub, cover, ids, added}
mdl_lock = threading.RLock()
mdl_wake = threading.Event()
mdl_rt = {"speed": 0}


def mdl_save():
    os.makedirs(MDL_DIR, exist_ok=True)
    with mdl_lock:
        data = json.dumps({"tracks": mdl, "coll": mdl_coll}, ensure_ascii=False)
    with open(MDL_DB + ".tmp", "w") as f:
        f.write(data)
    os.replace(MDL_DB + ".tmp", MDL_DB)


def mdl_load():
    try:
        with open(MDL_DB) as f:
            d = json.load(f)
    except (OSError, ValueError):
        return
    mdl.update(d.get("tracks", {}))
    mdl_coll.update(d.get("coll", {}))
    for t in mdl.values():
        if t.get("status") == "downloading":
            t["status"] = "queued"


def mdl_cover_url(album):
    return "/mdl/%s/cover.jpg" % album if os.path.exists(os.path.join(MDL_DIR, str(album), "cover.jpg")) else None


def mdl_local(tid):
    t = mdl.get(str(tid))
    if not t or t.get("status") != "done" or not os.path.exists(t.get("file") or ""):
        return None
    return dict(t, thumb=mdl_cover_url(t.get("albumId")) or None, art=None)


def mdl_tracks(cid):
    if cid == "all":
        ids = sorted((t for t in mdl.values() if t.get("status") == "done"),
                     key=lambda t: (t.get("artist") or "", t.get("album") or "", t.get("disc") or 0, t.get("index") or 0))
        ids = [t["id"] for t in ids]
    else:
        ids = (mdl_coll.get(cid) or {}).get("ids", [])
    return [x for x in (mdl_local(i) for i in ids) if x]


def mdl_status(kind, key):
    c = mdl_coll.get("%s:%s" % (kind, key))
    if not c:
        return None
    st = [mdl.get(i, {}).get("status") for i in c["ids"]]
    return {"have": st.count("done"), "total": len(st), "error": st.count("error"),
            "size": sum(mdl.get(i, {}).get("size", 0) for i in c["ids"])}


def mdl_enqueue(kind, key):
    m = meta1(key)
    card = music_card(m)
    tracks = [t for t in tracks_for(kind, key) if t.get("part")]
    if not tracks:
        raise RuntimeError("brak utworów do pobrania")
    new = [t for t in tracks if t["id"] not in mdl]
    need = sum(t.get("size", 0) for t in new)
    with mdl_lock:
        pend = sum(t.get("size", 0) - t.get("got", 0) for t in mdl.values() if t.get("status") in ("queued", "downloading"))
    with dl_lock:
        pend += sum(e["size"] - e.get("got", 0) for e in dl.values() if e["status"] in ("queued", "downloading"))
    if need + pend > dl_free() - DL_MARGIN:
        raise RuntimeError("za mało miejsca: potrzeba %.1f GB, wolne %.1f GB" % ((need + pend) / 1e9, max(0, dl_free() - DL_MARGIN) / 1e9))
    cid = "%s:%s" % (kind, key)
    with mdl_lock:
        for t in new:
            mdl[t["id"]] = dict(t, status="queued", got=0, added=time.time())
        for t in tracks:
            if mdl[t["id"]].get("status") == "error":
                mdl[t["id"]]["status"] = "queued"
        mdl_coll[cid] = {"kind": kind, "id": str(key), "title": card["title"],
                         "sub": card.get("artistTitle") or card.get("sub") or "", "thumb": card.get("poster"),
                         "ids": [t["id"] for t in tracks], "added": time.time()}
    mdl_save()
    mdl_wake.set()
    return {"count": len(tracks), "new": len(new), "size": need}


def mdl_delete(kind, key):
    import shutil
    with mdl_lock:
        mdl_coll.pop("%s:%s" % (kind, key), None)
        keep = set(i for c in mdl_coll.values() for i in c["ids"])
        gone = [i for i in mdl if i not in keep]
        for i in gone:
            t = mdl.pop(i)
            for f in (t.get("file"), (t.get("file") or "") + ".part"):
                if f and os.path.exists(f):
                    try:
                        os.remove(f)
                    except OSError:
                        pass
        albums = set(str(t.get("albumId")) for t in mdl.values())
    for d in os.listdir(MDL_DIR) if os.path.isdir(MDL_DIR) else []:
        p = os.path.join(MDL_DIR, d)
        if os.path.isdir(p) and d not in albums and not d.startswith("_"):
            shutil.rmtree(p, ignore_errors=True)
    for f in os.listdir(os.path.join(MDL_DIR, "_c")) if os.path.isdir(os.path.join(MDL_DIR, "_c")) else []:
        if os.path.splitext(f)[0].replace("-", ":", 1) not in mdl_coll:
            try:
                os.remove(os.path.join(MDL_DIR, "_c", f))
            except OSError:
                pass
    mdl_save()


def mdl_cover(path, src):
    if src and not os.path.exists(path):
        os.makedirs(os.path.dirname(path), exist_ok=True)
        try:
            _fetch(srv_url("/photo/:/transcode", width=600, height=600, minSize=1, upscale=1, url=src), path)
        except Exception:
            pass


def mdl_one(t):
    d = os.path.join(MDL_DIR, str(t.get("albumId")))
    os.makedirs(d, exist_ok=True)
    mdl_cover(os.path.join(d, "cover.jpg"), t.get("thumb"))
    path = os.path.join(d, t["id"] + t.get("ext", ".mp3"))
    tmp = path + ".part"
    h = dict(HDR)
    h["X-Plex-Token"] = cfg["server_token"]
    req = urllib.request.Request(srv_url(t["part"], download=1), headers=h)
    got, t0 = 0, time.time()
    with urllib.request.urlopen(req, timeout=60, context=CTX) as r, open(tmp, "wb") as f:
        while True:
            chunk = r.read(1 << 18)
            if not chunk:
                break
            if t["id"] not in mdl:
                raise InterruptedError
            f.write(chunk)
            got += len(chunk)
            t["got"] = got
    mdl_rt["speed"] = got / max(0.1, time.time() - t0)
    os.replace(tmp, path)
    t["file"] = path
    t["status"] = "done"


def mdl_worker():
    while True:
        mdl_wake.wait(300)
        mdl_wake.clear()
        n = 0
        while True:
            with mdl_lock:
                q = sorted((t for t in mdl.values() if t.get("status") == "queued"), key=lambda t: t.get("added", 0))
                t = q[0] if q else None
                if t:
                    t["status"] = "downloading"
            if not t:
                break
            try:
                bridge().downloading(True)
            except Exception:
                pass
            try:
                mdl_one(t)
            except InterruptedError:
                continue
            except Exception as ex:
                t["status"] = "error"
                t["error"] = str(ex)
                mdl_save()
                if not server_online():      # brak sieci: wróć do kolejki i poczekaj
                    for x in mdl.values():
                        if x.get("status") == "error":
                            x["status"] = "queued"
                    mdl_wake.wait(60)
                continue
            n += 1
            if n % 5 == 0:
                mdl_save()
        for c in mdl_coll.values():       # okładki playlist / wykonawców
            mdl_cover(os.path.join(MDL_DIR, "_c", c["kind"] + "-" + c["id"] + ".jpg"), c.get("thumb"))
        mdl_save()
        mdl_rt["speed"] = 0
        keep_update()


def keep_update():
    busy = any(e["status"] in ("queued", "downloading") for e in dl.values()) or \
        any(t.get("status") in ("queued", "downloading") for t in mdl.values())
    try:
        bridge().downloading(bool(busy))
    except Exception:
        pass


def mdl_public():
    out = []
    with mdl_lock:
        for cid, c in sorted(mdl_coll.items(), key=lambda kv: -kv[1].get("added", 0)):
            st = mdl_status(c["kind"], c["id"])
            cover = "/mdl/_c/%s-%s.jpg" % (c["kind"], c["id"])
            if not os.path.exists(os.path.join(MDL_DIR, "_c", "%s-%s.jpg" % (c["kind"], c["id"]))):
                cover = mdl_cover_url(c["id"]) if c["kind"] == "album" else None
            out.append(dict(st, cid=cid, kind=c["kind"], mid=c["id"], title=c["title"], sub=c.get("sub", ""), poster=cover))
        q = [t for t in mdl.values() if t.get("status") in ("queued", "downloading")]
    return {"colls": out, "queued": len(q), "left": sum(t.get("size", 0) - t.get("got", 0) for t in q),
            "speed": mdl_rt["speed"] if q else 0, "tracks": sum(1 for t in mdl.values() if t.get("status") == "done")}


mdl_load()
threading.Thread(target=mdl_worker, daemon=True).start()
if any(t.get("status") == "queued" for t in mdl.values()):
    mdl_wake.set()


dl_scan()
threading.Thread(target=dl_worker, daemon=True).start()
threading.Thread(target=music_worker, daemon=True).start()
if any(e["status"] == "queued" for e in dl.values()) or any(e.get("sync") for e in dl.values()):
    dl_wake.set()
threading.Timer(20, dl_wake.set).start()     # seriale na bieżąco: sprawdź chwilę po starcie


# ---------- HTTP ----------
MIME = {".html": "text/html; charset=utf-8", ".js": "text/javascript; charset=utf-8", ".ttf": "font/ttf",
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
            if p == "/api/bifjpg":
                return self.send(200, bif_jpeg(q["part"], int(float(q["t"]))), "image/jpeg", cache=True)
            if p.startswith("/mdl/"):
                parts = [os.path.basename(x) for x in p.split("/")[2:4]]
                f = os.path.join(MDL_DIR, *parts)
                with open(f, "rb") as fh:
                    return self.send(200, fh.read(), "image/jpeg", cache=True)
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
                "/api/player/next": lambda: player_next(q.get("pq"), q["id"], int(q.get("step", 1))),
                "/api/downloads": lambda: view_downloads(),
                "/api/dlopts": lambda: dl_options(q["id"]),
                "/api/subsearch": lambda: sub_search(q["id"], q.get("lang", "pl")),
                "/api/langs": lambda: {"langs": LANGS},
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
                if data.get("id") and data.get("sub") is not None:
                    sub_choice_set(data["id"])
                part = str(data["part"])
                if part.startswith("off"):          # pobrany: zapamiętaj wybór w meta.json
                    e = dl.get(part[3:])
                    if e:
                        for st in e["streams"]:
                            if data.get("sub") is not None and st["type"] == 3:
                                st["selected"] = st["id"] == data["sub"]
                            if data.get("audio") is not None and st["type"] == 2:
                                st["selected"] = st["id"] == data["audio"]
                        dl_save(e)
                else:
                    set_streams(part, data.get("audio"), data.get("sub"))
                return self.send(200, {"ok": True})
            if u.path == "/api/subdownload":
                return self.send(200, sub_download(data["id"], data["key"], data.get("fetch", False)))
            if u.path == "/api/download":
                if data.get("season"):
                    return self.send(200, dl_enqueue_season(data["season"], data.get("unwatched", False), bool(data.get("lite"))))
                return self.send(200, dl_public(dl_enqueue(str(data["id"]), bool(data.get("lite")))))
            if u.path == "/api/mdl":
                return self.send(200, mdl_enqueue(data["kind"], str(data["id"])))
            if u.path == "/api/mdl/delete":
                mdl_delete(data["kind"], str(data["id"]))
                return self.send(200, {"ok": True})
            if u.path == "/api/download/auto":
                c = auto_conf()
                c["on"] = bool(data.get("on"))
                auto_save(c)
                auto_due[0] = True
                dl_wake.set()
                return self.send(200, {"on": c["on"]})
            if u.path == "/api/download/delete":
                show = (dl.get(str(data["id"])) or {}).get("show")
                dl_delete(str(data["id"]))
                auto_unfollow_if_empty(show)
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
            if u.path == "/api/player/progress":
                player_progress(data)
                return self.send(200, {"ok": True})
            return self.send(404, {"error": "not found"})
        except Exception as e:
            return self.send(500, {"error": "%s: %s" % (type(e).__name__, e)})


def main():
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), H)
    srv.daemon_threads = True
    print("Hyzi0 Plex: http://127.0.0.1:%d" % PORT, flush=True)
    srv.serve_forever()
