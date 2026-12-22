"""Wspólny rdzeń Hyzi0 Plex (Surface/Linux i Android): konto, biblioteka, strona główna, wyszukiwarka,
osoby, napisy. Różnice między urządzeniami są w platforma.py; odtwarzanie, pobieranie i muzyka w server.py."""
import json
import os
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid

import platforma
from platforma import CONF_DIR, THUMB_DIR

CONF = os.path.join(CONF_DIR, "config.json")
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
    "X-Plex-Product": platforma.PRODUKT,
    "X-Plex-Version": platforma.WERSJA,
    "X-Plex-Client-Identifier": cfg["client_id"],
    "X-Plex-Device-Name": platforma.NAZWA,
    "X-Plex-Platform": platforma.SYSTEM,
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
    rows = hub_rows(hubs, home=True)
    cw = next((r for r in rows if r["wide"]), None)
    try:
        it = ogladaj_dalej()
    except (OSError, ValueError, KeyError) as e:   # rząd Plexa zostaje taki, jaki był
        print("oglądaj dalej:", e, flush=True)
        return {"rows": rows}
    rows = [r for r in rows if r is not cw]
    if it:
        rows.insert(0, {"title": "Oglądaj dalej", "items": it, "wide": True, "key": None, "more": False})
    return {"rows": rows}


def ogladaj_dalej():
    """Zaczęte pozycje + następne odcinki seriali, od ostatnio oglądanych.
    Hub „Kontynuuj oglądanie” Plexa zwraca naszej aplikacji tylko rzeczy przerwane w połowie; po skończonym odcinku
    następny jest wyłącznie w /library/onDeck (jeden na serial)."""
    zaczete = pms("/hubs/home/continueWatching", includeImages=1,
                  **{"X-Plex-Container-Start": 0, "X-Plex-Container-Size": 40}).get("Metadata", [])
    deck = pms("/library/onDeck", includeImages=1,
               **{"X-Plex-Container-Start": 0, "X-Plex-Container-Size": 60}).get("Metadata", [])
    seriale = {m.get("grandparentRatingKey") for m in zaczete if m.get("type") == "episode"}
    nast = [m for m in deck if m.get("type") == "episode" and not m.get("viewOffset")
            and m.get("grandparentRatingKey") not in seriale]
    out = []
    for m in sorted(zaczete + nast, key=lambda m: m.get("lastViewedAt") or 0, reverse=True):
        c = card(m)
        c["next"] = m.get("type") == "episode" and not m.get("viewOffset")
        out.append(c)
    return out[:30]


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


# ---------- muzyka: przeglądanie ----------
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


def dl_state(key):
    """Stan pobierania pozycji; prawdziwą funkcję podstawia server.py (pobieranie zależy od urządzenia)."""
    return None
