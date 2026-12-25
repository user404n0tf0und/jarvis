"""JARVIS World: the holographic globe (/world). Finds places and cameras and feeds the live layers.

Voice -> router.py / agent.py -> run() here -> a command in _cmds -> ui/world.html polls /world/poll and animates it.
Camera catalogue, cables and place names come from OSIRIS (MIT, see ui/world/CREDITS.txt); the rest are public feeds.
Every upstream is only asked while the window is open.
"""
import json
import math
import re
import subprocess
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

import httpx
import more
import radio as air
from rapidfuzz import fuzz, process

BASE = Path(__file__).resolve().parent.parent
UI = BASE / "jarvis" / "ui" / "world"
CACHE = BASE / "cache"
PORT = 8766
UA = "JarvisWorld/1.0 (personal desktop assistant)"
http = httpx.Client(timeout=httpx.Timeout(20.0, connect=8.0), headers={"User-Agent": UA}, follow_redirects=True)

# ------------------------------------------------------------------ commands to the page
_lock = threading.Lock()
_cmds, _seq = [], int(time.time())
_last_poll = 0.0
_view = {"lat": 51.9, "lon": 4.5, "zoom": 1.6}
_near = {"list": [], "i": 0, "place": ""}   # cameras around the last place, for "next camera"


def push(cmd: str, **kw):
    global _seq
    with _lock:
        _seq += 1
        _cmds.append({"seq": _seq, "t": time.time(), "cmd": cmd, **kw})
        del _cmds[:-30]


def alive() -> bool:
    return time.time() - _last_poll < 4


def open_window():
    """Inside the JARVIS app when it's installed. Otherwise its own Brave window."""
    try:
        import appapi
        if appapi.running():
            appapi.show("world")
            return
        if alive() or appapi.show("world"):
            return
    except Exception as e:
        print("[world] app:", e)
    if alive():
        return
    try:        # open but asleep (minimised for a while): wake it instead of opening a second one
        import windows
        if windows.find("jarvis world"):
            windows.control("jarvis world", "restore")
            return
    except Exception:
        pass
    url = f"http://127.0.0.1:{PORT}/world"
    import web
    exe = web.brave()
    if not exe:
        web.open_url(url)
        return
    subprocess.Popen([exe, f"--app={url}", "--window-size=1600,900", "--no-first-run", "--no-default-browser-check",
                      "--autoplay-policy=no-user-gesture-required", f"--user-data-dir={CACHE / 'world-profile'}"])

    def place():
        try:
            import windows
            for _ in range(40):
                time.sleep(0.3)
                if windows.find("jarvis world"):
                    time.sleep(0.4)
                    windows.control("jarvis world", "move", "other")
                    time.sleep(0.3)
                    windows.control("jarvis world", "maximize")
                    return
        except Exception as e:
            print("[world] place failed:", e)

    threading.Thread(target=place, daemon=True).start()


# ------------------------------------------------------------------ places
# A plain geocoder sends "Big Ben" to a hill in Australia, so well-known spots are fixed here.
LANDMARKS = {
    "big ben": (51.5007, -0.1246, "London"), "buckingham palace": (51.5014, -0.1419, "London"),
    "tower bridge": (51.5055, -0.0754, "London"), "london eye": (51.5033, -0.1196, "London"),
    "piccadilly circus": (51.5101, -0.1342, "London"), "trafalgar square": (51.5080, -0.1281, "London"),
    "abbey road": (51.5320, -0.1779, "London"), "heathrow": (51.4700, -0.4543, "London"),
    "eiffel tower": (48.8584, 2.2945, "Paris"), "louvre": (48.8606, 2.3376, "Paris"),
    "arc de triomphe": (48.8738, 2.2950, "Paris"), "notre dame": (48.8530, 2.3499, "Paris"),
    "colosseum": (41.8902, 12.4922, "Rome"), "trevi fountain": (41.9009, 12.4833, "Rome"),
    "vatican": (41.9022, 12.4539, "Vatican City"), "tower of pisa": (43.7230, 10.3966, "Pisa"),
    "sagrada familia": (41.4036, 2.1744, "Barcelona"), "brandenburg gate": (52.5163, 13.3777, "Berlin"),
    "red square": (55.7539, 37.6208, "Moscow"), "kremlin": (55.7520, 37.6175, "Moscow"),
    "acropolis": (37.9715, 23.7257, "Athens"), "hagia sophia": (41.0086, 28.9802, "Istanbul"),
    "erasmus bridge": (51.9090, 4.4870, "Rotterdam"), "euromast": (51.9054, 4.4666, "Rotterdam"),
    "markthal": (51.9200, 4.4868, "Rotterdam"), "port of rotterdam": (51.9500, 4.1400, "Rotterdam"),
    "de kuip": (51.8939, 4.5231, "Rotterdam"), "dam square": (52.3731, 4.8926, "Amsterdam"),
    "schiphol": (52.3105, 4.7683, "Amsterdam"), "efteling": (51.6500, 5.0480, "Kaatsheuvel"),
    "statue of liberty": (40.6892, -74.0445, "New York"), "times square": (40.7580, -73.9855, "New York"),
    "empire state building": (40.7484, -73.9857, "New York"), "central park": (40.7812, -73.9665, "New York"),
    "brooklyn bridge": (40.7061, -73.9969, "New York"), "golden gate bridge": (37.8199, -122.4783, "San Francisco"),
    "hollywood sign": (34.1341, -118.3215, "Los Angeles"), "santa monica pier": (34.0100, -118.4960, "Los Angeles"),
    "white house": (38.8977, -77.0365, "Washington DC"), "pentagon": (38.8719, -77.0563, "Washington DC"),
    "area 51": (37.2350, -115.8111, "Nevada"), "las vegas strip": (36.1147, -115.1728, "Las Vegas"),
    "grand canyon": (36.0544, -112.1401, "Arizona"), "mount rushmore": (43.8791, -103.4591, "South Dakota"),
    "niagara falls": (43.0799, -79.0747, "Canada"), "kennedy space center": (28.5729, -80.6490, "Florida"),
    "starbase": (25.9971, -97.1566, "Texas"), "machu picchu": (-13.1631, -72.5450, "Peru"),
    "christ the redeemer": (-22.9519, -43.2105, "Rio de Janeiro"), "copacabana": (-22.9711, -43.1822, "Rio de Janeiro"),
    "pyramids": (29.9792, 31.1342, "Giza"), "pyramids of giza": (29.9792, 31.1342, "Giza"),
    "suez canal": (30.5852, 32.2654, "Egypt"), "panama canal": (9.0800, -79.6800, "Panama"),
    "strait of gibraltar": (35.9700, -5.6000, "Gibraltar"), "burj khalifa": (25.1972, 55.2744, "Dubai"),
    "mecca": (21.4225, 39.8262, "Saudi Arabia"), "taj mahal": (27.1751, 78.0421, "Agra"),
    "mount everest": (27.9881, 86.9250, "Nepal"), "great wall of china": (40.4319, 116.5704, "Beijing"),
    "forbidden city": (39.9163, 116.3972, "Beijing"), "tokyo tower": (35.6586, 139.7454, "Tokyo"),
    "shibuya crossing": (35.6595, 139.7005, "Tokyo"), "mount fuji": (35.3606, 138.7274, "Japan"),
    "marina bay sands": (1.2834, 103.8607, "Singapore"), "sydney opera house": (-33.8568, 151.2153, "Sydney"),
    "uluru": (-25.3444, 131.0369, "Australia"), "north pole": (89.5, 0.0, "Arctic"),
    "south pole": (-89.5, 0.0, "Antarctica"), "mariana trench": (11.3500, 142.2000, "Pacific Ocean"),
    "chernobyl": (51.3890, 30.0990, "Ukraine"), "cern": (46.2330, 6.0557, "Geneva"),
    "silverstone": (52.0733, -1.0147, "England"), "zandvoort circuit": (52.3888, 4.5409, "Zandvoort"),
}
ALIASES = {"eiffeltoren": "eiffel tower", "erasmusbrug": "erasmus bridge", "de dam": "dam square", "elizabeth tower": "big ben",
           "piramides": "pyramids", "vrijheidsbeeld": "statue of liberty", "witte huis": "white house",
           "rode plein": "red square", "haven van rotterdam": "port of rotterdam", "rotterdam port": "port of rotterdam",
           "shibuya": "shibuya crossing", "leaning tower of pisa": "tower of pisa", "tsjernobyl": "chernobyl"}
DUTCH = {"londen": "london", "parijs": "paris", "rome": "rome", "berlijn": "berlin", "brussel": "brussels",
         "antwerpen": "antwerp", "den haag": "the hague", "lissabon": "lisbon", "athene": "athens", "moskou": "moscow",
         "wenen": "vienna", "praag": "prague", "warschau": "warsaw", "kopenhagen": "copenhagen", "tokio": "tokyo",
         "peking": "beijing", "nederland": "netherlands", "duitsland": "germany", "frankrijk": "france",
         "spanje": "spain", "italie": "italy", "belgie": "belgium", "engeland": "united kingdom",
         "amerika": "united states", "america": "united states", "usa": "united states", "uk": "united kingdom",
         "den bosch": "'s-Hertogenbosch"}
_places = None
_geo_cache = {}


def _load_places():
    global _places
    if _places is None:
        d = json.loads((UI / "data" / "places.json").read_text(encoding="utf-8"))
        idx = {}
        for n, lat, lon, cc, reg, *_ in d["places"]:   # biggest first, so the first hit wins
            idx.setdefault(n.lower(), (lat, lon, d["countries"].get(cc, cc), 11.5))
        for n, lat, lon, cc, reg, *rest in d["areas"]:
            if rest and rest[-1] == "country":
                idx[n.lower()] = (lat, lon, "", 4.2)
        _places = idx
    return _places


def big_cities(country: str, n=10):
    """Largest cities of a country, biggest first."""
    d = json.loads((UI / "data" / "places.json").read_text(encoding="utf-8"))
    c = country.lower().removeprefix("the ").strip()
    c = DUTCH.get(c, c)
    cc = next((k for k, v in d["countries"].items() if v.lower().removeprefix("the ") == c), None)
    return [_hit(r[0], r[1], r[2], d["countries"][cc], 11.5) for r in d["places"] if r[3] == cc][:n] if cc else []


def camera_place(q: str):
    """Where to look for a camera. 'a big city in China' = one of its big cities, 'Germany' = its biggest city with a camera."""
    import random
    m = re.search(r"\b(?:city|cities|place|town|stad|plek|somewhere|ergens)\b.*\b(?:in|of|van)\s+(.+)$", q.lower())
    rows = big_cities(m.group(1) if m else q)
    if not rows:
        return geocode(m.group(1) if m else q)
    if m:
        random.shuffle(rows)
    cams()
    for g in rows:
        near = nearest(g["lat"], g["lon"], 1)
        if near and near[0]["km"] < 40:
            return g
    return rows[0]


def _hit(name, lat, lon, sub, zoom):
    return {"name": name, "lat": lat, "lon": lon, "sub": sub, "zoom": zoom}


def geocode(q: str):
    """Landmarks, then the offline city list, then OpenStreetMap. None = unknown."""
    q = re.sub(r"\s+", " ", (q or "").lower()).strip(" .,!?")
    q = re.sub(r"^(?:the|de|het)\s+", "", q) if q not in ("de dam", "de kuip", "the hague") else q
    if not q:
        return None
    if q in _geo_cache:
        return _geo_cache[q]
    k = ALIASES.get(q, q)
    if k not in LANDMARKS:
        squash = {n.replace(" ", ""): n for n in LANDMARKS}      # speech gives "bigben"
        k = squash.get(k.replace(" ", ""), k)
    if k in LANDMARKS:
        la, lo, sub = LANDMARKS[k]
        return _hit(k.title(), la, lo, sub, 15.8)
    name = DUTCH.get(q, q)
    p = _load_places().get(name.lower()) or _load_places().get("the " + name.lower()) or _load_places().get(name.lower() + " city")
    if p:
        return _hit(name.title() if name.islower() else name, *p)
    r = process.extractOne(k, list(LANDMARKS), scorer=fuzz.ratio, score_cutoff=86)
    if r:
        la, lo, sub = LANDMARKS[r[0]]
        return _hit(r[0].title(), la, lo, sub, 15.8)
    try:
        rows = http.get("https://nominatim.openstreetmap.org/search",
                        params={"q": q, "format": "jsonv2", "limit": 10, "accept-language": "en"}).json()
    except Exception as e:
        print("[world] geocoder:", e)
        return None
    if not rows:
        return None
    b = max(rows, key=lambda x: float(x.get("importance") or 0))
    bb = [float(x) for x in b.get("boundingbox") or [0, 0, 0, 0]]
    span = max(bb[1] - bb[0], (bb[3] - bb[2]) * 0.6, 0.002)
    parts = [x.strip() for x in b.get("display_name", "").split(",")]
    out = _hit(b.get("name") or parts[0], float(b["lat"]), float(b["lon"]), parts[-1] if len(parts) > 1 else "",
               max(3.5, min(15.8, math.log2(360 / span) - 0.3)))
    _geo_cache[q] = out
    return out


def dist_km(a, b, c, d):
    p = math.radians
    h = math.sin(p(c - a) / 2) ** 2 + math.cos(p(a)) * math.cos(p(c)) * math.sin(p(d - b) / 2) ** 2
    return 12742 * math.asin(math.sqrt(min(1, h)))


def spoken_dist(km):
    if km < 1:
        return f"{max(10, round(km * 1000, -1)):.0f} metres"
    return f"{km:.1f} kilometres" if km < 10 else f"{km:.0f} kilometres"


# ------------------------------------------------------------------ cameras
_cams, _cams_at, _cam_sources, _base_cams = {}, 0.0, {}, {}
_cam_lock = threading.Lock()


def _cam(i, name, city, country, lat, lon, kind, url, still="", page="", src=""):
    return {"id": i, "name": name, "city": city, "country": country, "lat": round(float(lat), 5),
            "lon": round(float(lon), 5), "kind": kind, "url": url, "still": still, "page": page, "src": src}


def _tfl():
    out = []
    for c in http.get("https://api.tfl.gov.uk/Place/Type/JamCam").json():
        p = {x.get("key"): x.get("value") for x in c.get("additionalProperties") or []}
        if c.get("lat") and p.get("imageUrl"):
            out.append(_cam("tfl-" + c["id"], c.get("commonName") or "London", "London", "UK", c["lat"], c["lon"],
                            "mp4" if p.get("videoUrl") else "img", p.get("videoUrl") or p["imageUrl"], p["imageUrl"],
                            src="Transport for London"))
    return out


def _rws():
    return [_cam(f"rws-{c['id']}", f"{c.get('road', '')} {c.get('near', '')}".strip(), c.get("near") or "", "Netherlands",
                 c["latitude"], c["longitude"], "iframe", c["stream_url"], src="Rijkswaterstaat")
            for c in http.get("https://api.rwsverkeersinfo.nl/api/cameras").json()
            if c.get("stream_url") and c.get("latitude") and c.get("longitude")]


def _caltrans():
    out, off = [], 0
    while off < 10000:
        d = http.get("https://caltrans-gis.dot.ca.gov/arcgis/rest/services/CHhighway/CCTV/FeatureServer/0/query", params={
            "where": "1=1", "outFields": "OBJECTID,latitude,longitude,locationName,nearbyPlace,inService,"
            "currentImageURL,streamingVideoURL", "orderByFields": "OBJECTID", "resultOffset": off,
            "resultRecordCount": 2000, "f": "json"}, timeout=90).json()
        for f in d.get("features") or []:
            a = f.get("attributes") or {}
            if not (a.get("latitude") and a.get("longitude") and a.get("currentImageURL")) or a.get("inService") != "True":
                continue
            v = (a.get("streamingVideoURL") or "").strip()
            hls = v.startswith("https://") and ".m3u8" in v
            out.append(_cam(f"cal-{a['OBJECTID']}", a.get("locationName") or "Caltrans", a.get("nearbyPlace") or "California",
                            "USA", a["latitude"], a["longitude"], "hls" if hls else "img", v if hls else a["currentImageURL"],
                            a["currentImageURL"], src="Caltrans"))
        if not d.get("exceededTransferLimit"):
            break
        off += 2000
    return out


def _finland():
    out = []
    d = http.get("https://tie.digitraffic.fi/api/weathercam/v1/stations", headers={"Digitraffic-User": "JarvisWorld"}).json()
    for f in d.get("features") or []:
        p, g = f.get("properties") or {}, (f.get("geometry") or {}).get("coordinates") or []
        pre = [x for x in p.get("presets") or [] if x.get("inCollection", True)]
        if len(g) >= 2 and pre:
            u = f"https://weathercam.digitraffic.fi/{pre[0]['id']}.jpg"
            out.append(_cam(f"fin-{p.get('id')}", (p.get("name") or "Weather camera").replace("_", " "), "", "Finland",
                            g[1], g[0], "img", u, u, src="Fintraffic"))
    return out


def _singapore():
    out = []
    items = http.get("https://api.data.gov.sg/v1/transport/traffic-images").json().get("items") or [{}]
    for c in items[0].get("cameras") or []:
        loc = c.get("location") or {}
        if loc.get("latitude") and c.get("image"):
            # the picture has a new address every minute, so the page asks /world/sg for the current one
            out.append(_cam(f"sg-{c['camera_id']}", f"Traffic camera {c['camera_id']}", "Singapore", "Singapore",
                            loc["latitude"], loc["longitude"], "img", f"/world/sg?id={c['camera_id']}", src="LTA Singapore"))
    return out


SOURCES = {"tfl": _tfl, "rws": _rws, "caltrans": _caltrans, "finland": _finland, "singapore": _singapore}


# The webcam catalogue puts a camera it can't place on the middle of its town. Those get "vague": the HUD says so, and the
# real spot is looked up in OpenStreetMap (Photon, else Nominatim) the first time somebody comes near. Found = kept for good.
PLACED = CACHE / "world-cam-places.json"
CAM_WORDS = set("""webcam webcams camera cam cams live stream livestream view views panorama panoramic beach plage playa strand port porto harbour harbor
    haven church hotel restaurant bar square street centre center city town old new saint san santa the and from with over bij van vanaf naar zicht het den der
    del della las los les des sur aan zee""".split())
_placed, _place_lock, _place_at = None, threading.Lock(), 0.0


def _placed_all() -> dict:
    global _placed
    if _placed is None:
        try:
            _placed = json.loads(PLACED.read_text(encoding="utf-8"))
        except Exception:
            _placed = {}
    return _placed


def _fold(t):
    import unicodedata
    return unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode().lower()


def _words(t):
    return {w for w in re.findall(r"[a-z0-9]+", _fold(t)) if (len(w) > 2 or w.isdigit()) and w not in CAM_WORDS}


def _mark_vague(rows):
    from collections import defaultdict
    pins = defaultdict(set)
    for c in rows:
        pins[c["lat"], c["lon"]].add(c["name"])
    try:
        hints = json.loads((UI / "data" / "cam-hints.json").read_text(encoding="utf-8"))
    except Exception:
        hints = {}
    towns, done = _load_places(), _placed_all()
    for c in rows:
        if c["src"] == "APRR":
            continue
        h = hints.get(c["id"].removeprefix("pubcam-netherlands-"), {})
        t = towns.get(c["city"].lower())
        if h or len(pins[c["lat"], c["lon"]]) > 1 or t and dist_km(c["lat"], c["lon"], t[0], t[1]) < 0.4:
            c["pin"] = [c["lat"], c["lon"]]
            c["vague"], c["q"] = True, h.get("q", "")
            at = (done.get(c["id"]) or {}).get("at") or h.get("at")
            if at:
                c.update(lat=at[0], lon=at[1], vague=False)


def _search_place(q, lat, lon):
    """[(name, lat, lon)] near a point. One question a second at most, that's what these free services ask."""
    global _place_at
    time.sleep(max(0, 1.1 - (time.time() - _place_at)))
    _place_at = time.time()
    try:
        d = http.get("https://photon.komoot.io/api/", params={"q": q, "lat": lat, "lon": lon, "limit": 8}, timeout=6)
        d.raise_for_status()
        return [(f["properties"].get("name") or f["properties"].get("street") or "", f["geometry"]["coordinates"][1], f["geometry"]["coordinates"][0])
                for f in d.json().get("features") or [] if f["properties"].get("type") not in ("city", "state", "country", "county")]
    except Exception as e:
        print("[world] photon:", str(e)[:80])
    d = 0.35
    time.sleep(1.1)
    _place_at = time.time()
    rows = http.get("https://nominatim.openstreetmap.org/search", timeout=6, params={
        "q": q, "format": "jsonv2", "limit": 8, "bounded": 1, "viewbox": f"{lon - d},{lat + d},{lon + d},{lat - d}"}).json()
    return [(x.get("name") or x["display_name"].split(",")[0], float(x["lat"]), float(x["lon"])) for x in rows if x.get("category") != "boundary"]


def place_cam(c) -> bool:
    """Look up where a vague camera really is. True when it moved."""
    if not c.get("vague"):
        return False
    with _place_lock:
        done = _placed_all()
        old = done.get(c["id"])
        if not c.get("vague") or old and time.time() - old.get("t", 0) < 60 * 86400:
            return False
        import html
        name = re.sub(r"\([^)]*\)", " ", html.unescape(re.sub(r"(&#\d+);?", r"\1;", c["name"])))
        name = re.sub(r"(?i)\b(?:live ?stream|web ?cams?|bouwcam|beachcam|rail ?cam|cam(?:era)?(?: \d+)?|vanaf|zicht op|rondkijken (?:bij|op|in)|overzicht|"
                      r"panorama of|panoramic view(?: of)?|views? (?:from|of|over)|nabij|bij)\b", " ", name)
        name = re.sub(r"\s+", " ", name).strip(" -/,|")
        lat0, lon0 = c["pin"]
        found, failed = None, False
        for q in [c["q"]] if c.get("q") else dict.fromkeys([name] + [x.strip() for x in re.split(r"\s[-/|]\s", name)][:2]):
            want = _words(q) - _words(c["city"]) - _words(c["country"])
            if not c.get("q") and not want:
                continue
            try:
                rows = _search_place(q if c.get("q") and "texel" in q.lower() else f"{q} {c['city']}", lat0, lon0)
            except Exception as e:
                print("[world] place lookup:", str(e)[:80])
                failed = True
                break
            best = 0
            for n, la, lo in rows:
                d = dist_km(lat0, lon0, la, lo)
                hit = _words(n)
                # every word that makes this place special has to be there, and it can't be in the next town
                score = fuzz.token_set_ratio(_fold(q), _fold(n)) - d if want <= hit or want and len(want & hit) / len(want) >= 0.6 else 0
                if d < 25 and score > max(best, 45):
                    best, found = score, [round(la, 5), round(lo, 5)]
            if found:
                break
        if failed:
            return False
        done[c["id"]] = {"at": found, "t": round(time.time())}
        try:
            CACHE.mkdir(exist_ok=True)
            tmp = PLACED.with_suffix(".tmp")
            tmp.write_text(json.dumps(done), encoding="utf-8")
            tmp.replace(PLACED)
        except OSError as e:
            print("[world] cam places:", e)
        if not found:
            return False
        c.update(lat=found[0], lon=found[1], vague=False)
        print(f"[world] placed {c['name']} ({c['city']})")
        return True


_placing = threading.Lock()


def _place_around(rows, n=10):
    """Quietly place the other cameras of a list, then let the globe redraw them."""
    def go():
        if not _placing.acquire(blocking=False):
            return
        try:
            todo = [_cams[r["id"]] for r in rows if _cams.get(r["id"], {}).get("vague")][:n]
            if sum(place_cam(c) for c in todo):
                push("cams_moved")
        finally:
            _placing.release()
    threading.Thread(target=go, daemon=True).start()


def _set_cams(got):
    got = {**got, "osiris": json.loads((UI / "data" / "cams.json").read_text(encoding="utf-8"))}
    _mark_vague(got["osiris"])
    _cam_sources.update({k: len(v) for k, v in got.items()})
    global _base_cams
    _base_cams = {c["id"]: c for rows in got.values() for c in rows}
    remix_cams()


def remix_cams():
    """Our own lists first, then the cameras the page collected."""
    global _cams
    if _base_cams:
        extra = more.extra_cams(_base_cams)
        _cam_sources["more"] = len(extra)
        _cams = {**_base_cams, **extra}


def cams():
    """All cameras by id. Live lists refresh every 6 hours; when a source is down its last list is kept.
    The list saved last time is used at once, and refreshed in the background."""
    global _cams_at
    if _cams and time.time() - _cams_at < 6 * 3600:
        return _cams
    with _cam_lock:
        if _cams and time.time() - _cams_at < 6 * 3600:
            return _cams
        f = CACHE / "world-cams.json"
        try:
            old = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            old = {}
        if old and not _cams:
            _set_cams(old)
            fresh = time.time() - f.stat().st_mtime < 6 * 3600
            _cams_at = f.stat().st_mtime if fresh else time.time() - 6 * 3600 + 5
            if not fresh:
                threading.Timer(6, cams).start()
            return _cams
        got = {}

        late = threading.Event()

        def grab(name, fn):
            try:
                rows = fn()
                got[name] = rows
                print(f"[world] cameras {name}: {len(rows)}")
                if late.is_set():       # a slow source: add it when it does arrive
                    now_ = {**final, name: rows}
                    final.update(now_)
                    _set_cams(now_)
                    f.write_text(json.dumps(now_), encoding="utf-8")
            except Exception as e:
                got[name] = old.get(name) or []
                print(f"[world] cameras {name} failed ({e}), using {len(got[name])} saved")

        ts = [threading.Thread(target=grab, args=x, daemon=True) for x in SOURCES.items()]
        [t.start() for t in ts]
        end = time.time() + 25
        [t.join(max(0.1, end - time.time())) for t in ts]
        final = {}
        late.set()
        got = dict(got)
        for k in SOURCES:
            got.setdefault(k, old.get(k) or [])
        final.update(got)
        try:
            CACHE.mkdir(exist_ok=True)
            f.write_text(json.dumps(got), encoding="utf-8")
        except Exception as e:
            print("[world] cache:", e)
        _set_cams(got)
        # one source down: try again in 10 minutes instead of 6 hours
        _cams_at = time.time() - (0 if all(got.values()) else 6 * 3600 - 600)
        return _cams


def _age_min(url):
    """Minutes since a still was last refreshed, or None when the server doesn't say. Raises when it is gone."""
    from email.utils import parsedate_to_datetime
    r = http.head(url, timeout=6)
    if r.status_code >= 400:
        raise ValueError(f"HTTP {r.status_code}")
    lm = r.headers.get("last-modified")
    return max(0, (time.time() - parsedate_to_datetime(lm).timestamp()) / 60) if lm else None


_resolved = {}


def _youtube_id(url):
    """Which broadcast is live right now behind a channel's /live page or a webcam page that embeds YouTube."""
    host = (urlparse(url).hostname or "").lower()
    if not any(host == h or host.endswith("." + h) for h in ("youtube.com", "youtu.be", "skylinewebcams.com")):
        return None
    m = re.search(r"(?:v=|youtu\.be/|/live/|/embed/)([\w-]{11})(?:[?&/]|$)", url)
    if m:
        return m.group(1)
    hit = _resolved.get(url)
    if hit and time.time() - hit[0] < 1800:
        return hit[1]
    vid = None
    try:
        t = http.get(url, headers={"Accept-Language": "en", "Cookie": "SOCS=CAI"}, timeout=10).text
        if "skylinewebcams" in host:
            m = re.search(r"(?:youtube(?:-nocookie)?\.com/embed/|videoId['\"]?\s*[:=]\s*['\"])([\w-]{11})", t)
        else:
            m = re.search(r'<link rel="canonical" href="https://www\.youtube\.com/watch\?v=([\w-]{11})"', t)
        vid = m.group(1) if m else None
    except Exception as e:
        print("[world] webcam page:", e)
    _resolved[url] = (time.time(), vid)
    return vid


def _tfl_off(url) -> bool:
    """London shows a grey "camera offline" card instead of an error. True when the picture is mostly that one grey."""
    import io
    from PIL import Image
    im = Image.open(io.BytesIO(http.get(url, timeout=6).content)).convert("RGB").resize((64, 48))
    px = list(im.getdata())
    top = max(set(px), key=px.count)
    grey = max(top) - min(top) < 12 and 90 < top[0] < 190
    return grey and sum(all(abs(a - b) < 7 for a, b in zip(p, top)) for p in px) > .7 * len(px)


def ready(c):
    """Camera with something to play, checked just now. kind 'link' = only watchable on the owner's site."""
    c = dict(c)
    try:
        if c["kind"] == "page":
            v = _youtube_id(c["page"])
            c["kind"], c["url"] = ("youtube", v) if v else ("link", c["page"])
        elif c.get("still"):
            c["age"] = more.alive(c["still"]) if c["id"].startswith("os-") else _age_min(c["still"])
            if c["age"] is not None and c["age"] > 90:
                return None
            if "jamcams" in c["still"] and _tfl_off(c["still"]):
                return None
    except Exception as e:
        print(f"[world] camera {c['id']} skipped: {e}")
        return None
    return c


def nearest(lat, lon, n=8):
    rows = [(dist_km(lat, lon, c["lat"], c["lon"]), c["id"], bool(c.get("vague"))) for c in cams().values()]
    # a camera that is only "somewhere in town" goes behind the ones with a known spot
    rows = sorted(rows, key=lambda r: r[0] + (3 if r[2] else 0))[:n]
    return [{**_cams[i], "km": round(d, 3)} for d, i, _ in rows]


def cam_dist(c, place):
    """'De Dam, 130 metres away', but no made-up distance when only the town is known."""
    return f"{c['name']}, somewhere in {c['city'] or place}" if c.get("vague") else f"{c['name']}, {spoken_dist(c['km'])} away"


def pick_camera(lat, lon):
    """Closest camera that plays inside the HUD; a link-only one is used only when nothing else is near."""
    near = nearest(lat, lon, 14)
    # the first few may get their real spot now, and that can change which one is closest
    if any([place_cam(_cams[c["id"]]) for c in near[:3] if c.get("vague")]):
        push("cams_moved")
        near = nearest(lat, lon, 14)
    _place_around(near)
    link = None
    for i, c in enumerate(near[:10]):
        if link and c["km"] > max(3, link["km"] * 5):
            break
        r = ready(c)
        if r and r["kind"] != "link":
            return r, i, near
        if r and not link:
            link, li = r, i
    return (link, li, near) if link else (None, 0, near)


# ------------------------------------------------------------------ live layers
_layer = {}
_layer_locks = {}


_said = {}


def cached(key, ttl, fn):
    """One upstream call per ttl, however often the page asks. Keeps the last good answer when a feed is down."""
    lk = _layer_locks.setdefault(key, threading.Lock())
    with lk:
        hit = _layer.get(key)
        if hit and time.time() < hit[0]:
            return hit[1]
        try:
            v = fn()
            _layer[key] = (time.time() + ttl, v)
            return v
        except Exception as e:
            say = f"[world] {key}: {str(e).splitlines()[0][:160] if str(e) else type(e).__name__}"
            if _said.get(key, ("", 0))[0] != say or time.time() - _said[key][1] > 1800:      # once is enough
                _said[key] = (say, time.time())
                print(say)
            v = {**(hit[1] if hit else {"items": []}), "error": str(e)[:120]}
            _layer[key] = (time.time() + min(ttl, 60), v)
            return v


_sky = {"until": 0.0, "snap": None, "at": 0.0}


def _opensky():
    # anonymous OpenSky allows about 100 world snapshots a day: one per 4 minutes, planes glide on in between
    if _sky["snap"] and time.time() - _sky["at"] < 240:
        return _sky["snap"]
    if time.time() < _sky["until"]:
        return _sky["snap"] if _sky["snap"] and time.time() - _sky["at"] < 900 else None
    r = http.get("https://opensky-network.org/api/states/all", timeout=30)
    if r.status_code != 200:
        _sky["until"] = time.time() + 900
        print("[world] OpenSky", r.status_code, "- pausing 15 min")
        return None
    rows = []
    for s in r.json().get("states") or []:
        if s[5] is None or s[6] is None or s[8]:
            continue
        rows.append([s[0], (s[1] or "").strip(), round(s[5], 4), round(s[6], 4), round((s[7] or 0) * 3.28084),
                     round((s[9] or 0) * 1.94384), round(s[10] or 0), s[2] or "", s[4] or 0,
                     round(((s[11] if len(s) > 11 else 0) or 0) * 196.85)])
    _sky.update(snap=rows, at=time.time())
    return rows


def _adsb(lat, lon):
    err = None
    for base in ("https://api.adsb.lol/v2/point/%.2f/%.2f/250", "https://opendata.adsb.fi/api/v3/lat/%.2f/lon/%.2f/dist/250"):
        try:
            r = http.get(base % (lat, lon), timeout=12)
            r.raise_for_status()
            now = time.time()
            return [[a["hex"], (a.get("flight") or "").strip(), a["lon"], a["lat"],
                     a["alt_baro"] if isinstance(a.get("alt_baro"), (int, float)) else 0, round(a.get("gs") or 0),
                     round(a.get("track") or 0), a.get("t") or "", now - (a.get("seen_pos") or 0),
                     round(a.get("baro_rate") or a.get("geom_rate") or 0)]
                    for a in r.json().get("ac") or r.json().get("aircraft") or []
                    if "lat" in a and a.get("alt_baro") != "ground"]
        except Exception as e:
            err = e
    raise err


def flights(lat, lon, zoom):
    if zoom >= 5:
        la, lo = round(lat), round(lon)
        return cached(f"fl:{la}:{lo}", 12, lambda: {"items": _adsb(la, lo), "src": "adsb.lol", "area": True})

    def world_():
        rows = _opensky()
        if rows:
            return {"items": rows, "src": "OpenSky"}
        la, lo = (lat, lon) if zoom > 3 else (51.0, 5.0)
        return {"items": _adsb(la, lo), "src": "adsb.lol", "area": True,
                "note": "World feed is on its limit, showing one region"}
    return cached("fl:world", 30, world_)


_rest = {}


def plane(hx):
    """One plane, for the cockpit: fresher and more exact than the layer."""
    a = None
    for base in ("https://api.adsb.lol/v2/hex/", "https://opendata.adsb.fi/api/v2/hex/"):
        until, pause = _rest.get(base, (0, 30))
        if time.time() < until:
            continue
        try:
            r = http.get(base + hx, timeout=8)
        except httpx.HTTPError:
            continue
        if r.status_code != 200:            # asked too often: leave them alone, longer every time
            _rest[base] = (time.time() + pause, min(pause * 2, 1800))
            continue
        _rest.pop(base, None)
        d = r.json()
        a = next((x for x in d.get("ac") or d.get("aircraft") or [] if "lat" in x), None)
        if a:
            break
    if not a:
        return {}
    ground = a.get("alt_baro") == "ground"
    return {"lat": a["lat"], "lon": a["lon"], "alt": 0 if ground else a.get("alt_geom") or a.get("alt_baro") or 0, "ground": ground, "kt": a.get("gs") or 0,
            "hd": a.get("track") or a.get("true_heading") or 0, "vs": a.get("baro_rate") or a.get("geom_rate") or 0, "roll": a.get("roll"),
            "ias": a.get("ias"), "wd": a.get("wd"), "ws": a.get("ws"), "type": a.get("t") or "", "reg": a.get("r") or "", "t": time.time() - (a.get("seen_pos") or 0)}


def flown(hx):
    """Where the plane has been on this flight (OpenSky). Not every plane has it."""
    r = http.get("https://opensky-network.org/api/tracks/all", params={"icao24": hx, "time": 0}, timeout=12)
    if r.status_code != 200:
        return {"items": []}
    return {"items": [[p[2], p[1]] for p in r.json().get("path") or [] if p[1] is not None and p[2] is not None]}


def _route_adsbdb(cs):
    r = http.get(f"https://api.adsbdb.com/v0/callsign/{cs}", timeout=8)
    f = (r.json().get("response") or {}) if r.status_code == 200 else {}
    f = f.get("flightroute") if isinstance(f, dict) else None
    if not f:
        return {}
    ap = lambda a: {"city": a["municipality"], "name": a["name"], "iata": a["iata_code"], "icao": a["icao_code"],  # noqa: E731
                    "lat": float(a["latitude"]), "lon": float(a["longitude"]), "elev": a.get("elevation") or 0}
    return {"airline": (f.get("airline") or {}).get("name", ""), "a": ap(f["origin"]), "b": ap(f["destination"])}


def _route_adsblol(cs, lat, lon):
    r = http.post("https://api.adsb.lol/api/0/routeset", json={"planes": [{"callsign": cs, "lat": lat, "lng": lon}]}, timeout=8)
    x = (r.json() or [{}])[0] if r.status_code in (200, 201) and r.content.strip() else {}
    ports = [{"city": a.get("location") or a.get("name", ""), "name": a.get("name", ""), "iata": a.get("iata", ""), "icao": a.get("icao", ""),
              "lat": float(a["lat"]), "lon": float(a["lon"]), "elev": a.get("alt_feet") or 0} for a in x.get("_airports") or []]
    legs = list(zip(ports, ports[1:]))          # some flights make a stop: take the leg the plane is on
    if not legs:
        return {}
    a, b = min(legs, key=lambda g: _detour(g[0], g[1], lat, lon))
    return {"airline": "", "a": a, "b": b}


def _detour(a, b, lat, lon):
    """How much longer the trip is via this point: 1 = exactly on the way."""
    return (dist_km(a["lat"], a["lon"], lat, lon) + dist_km(lat, lon, b["lat"], b["lon"]) + 60) / (dist_km(a["lat"], a["lon"], b["lat"], b["lon"]) + 60)


_runways = None


def runway(ap):
    """The runway end that most likely is in use: the longest ones, landing into the wind of this moment."""
    global _runways
    if _runways is None:
        _runways = json.loads((UI / "data" / "runways.json").read_text(encoding="utf-8"))
    rows = _runways.get(ap["icao"])
    if not rows:
        return None
    try:
        w = cached(f"wind:{ap['icao']}", 1200, lambda: http.get("https://api.open-meteo.com/v1/forecast", timeout=6, params={
            "latitude": ap["lat"], "longitude": ap["lon"], "current": "wind_speed_10m,wind_direction_10m"}).json()).get("current") or {}
    except Exception:
        w = {}
    wd, ws = w.get("wind_direction_10m"), w.get("wind_speed_10m") or 0
    best = None
    for x in rows:
        for a, b in (((x[0], *x[1:4]), (x[4], *x[5:8])), ((x[4], *x[5:8]), (x[0], *x[1:4]))):
            hd = bearing(a[1], a[2], b[1], b[2])
            head = math.cos(math.radians(wd - hd)) * min(ws, 40) if wd is not None else 0
            side = abs(math.sin(math.radians(wd - hd))) * min(ws, 40) if wd is not None else 0
            score = head - side * 0.5 + x[8] / 1500
            if best is None or score > best[0]:
                best = (score, {"name": a[0], "lat": a[1], "lon": a[2], "elev": a[3], "hd": round(hd, 2), "ft": x[8], "end": [b[2], b[1]]})
    return best[1]


def bearing(a, b, c, d):
    a, b, c, d = map(math.radians, (a, b, c, d))
    return math.degrees(math.atan2(math.sin(d - b) * math.cos(c), math.cos(a) * math.sin(c) - math.sin(a) * math.cos(c) * math.cos(d - b))) % 360


def route(cs, lat, lon):
    """Where a flight comes from and goes to. Route lists are made by people and age, so one that can't be right is dropped."""
    f = cached("route:" + cs, 3600, lambda: _route_adsbdb(cs))
    if not f.get("a") or _detour(f["a"], f["b"], lat, lon) > 1.35:
        f = cached(f"route2:{cs}:{round(lat / 3)}:{round(lon / 3)}", 1800, lambda: _route_adsblol(cs, lat, lon))
        if not f.get("a") or _detour(f["a"], f["b"], lat, lon) > 1.35:
            return {}
    return {**f, "from": f["a"]["city"], "to": f["b"]["city"], "rw": runway(f["b"])}


def quakes():
    d = http.get("https://earthquake.usgs.gov/earthquakes/feed/v1.0/summary/2.5_day.geojson").json()
    return {"src": "USGS", "items": [[f["geometry"]["coordinates"][0], f["geometry"]["coordinates"][1],
                                      f["properties"]["mag"], f["properties"]["place"], f["properties"]["time"] / 1000]
                                     for f in d["features"] if f["properties"].get("mag") is not None]}


def iss():
    d = http.get("https://api.wheretheiss.at/v1/satellites/25544", timeout=8).json()
    return {"lat": d["latitude"], "lon": d["longitude"], "alt": d["altitude"], "vel": d["velocity"], "t": d["timestamp"]}


def outages_and_attacks():
    """Cloudflare Radar: which countries layer-3 DDoS traffic goes between (share of the last day)."""
    key = _key("cloudflare")
    if not key:
        return {"items": [], "need_key": True}
    r = http.get("https://api.cloudflare.com/client/v4/radar/attacks/layer3/top/attacks",
                 params={"limit": 40, "limitPerLocation": 6, "dateRange": "1d", "format": "json"},
                 headers={"Authorization": f"Bearer {key}"})
    if r.status_code in (400, 401, 403):
        return {"items": [], "error": "Cloudflare refused the token. It needs Radar read access."}
    r.raise_for_status()
    cc = _centroids()
    out = []
    for x in (r.json().get("result") or {}).get("top_0") or []:
        a, b = cc.get(x.get("originCountryAlpha2")), cc.get(x.get("targetCountryAlpha2"))
        if a and b:
            out.append([x.get("originCountryName") or "", a[1], a[0], x.get("targetCountryName") or "", b[1], b[0],
                        round(float(x.get("value") or 0), 2)])
    return {"src": "Cloudflare Radar, last 24 h", "items": out}


def _centroids():
    d = json.loads((UI / "data" / "places.json").read_text(encoding="utf-8"))
    return {a[3]: (a[1], a[2]) for a in d["areas"] if a[-1] == "country"}


# --- radio
RADIO = ["https://de1.api.radio-browser.info", "https://de2.api.radio-browser.info", "https://all.api.radio-browser.info"]


def _radio_get(path, **params):
    err = None
    for b in RADIO:
        try:
            r = http.get(b + path, params={"hidebroken": "true", **params}, timeout=20)
            r.raise_for_status()
            return r.json()
        except Exception as e:
            err = e
    raise err


def _station(s):
    return {"id": s["stationuuid"], "name": (s.get("name") or "").strip()[:60], "url": s.get("url_resolved") or s.get("url"),
            "lat": s.get("geo_lat"), "lon": s.get("geo_long"), "tags": (s.get("tags") or "")[:60], "hls": bool(s.get("hls")) or air.known(s["stationuuid"]) == 2,
            "place": ", ".join(x for x in (s.get("state"), s.get("country")) if x)[:60]}


def radio():
    rows = _radio_get("/json/stations/search", limit=5000, has_geo_info="true", order="clickcount", reverse="true")
    return {"src": "Radio Browser", "items": [_station(s) for s in rows if s.get("geo_lat") and s.get("geo_long")
                                              and str(s.get("url_resolved") or "").startswith("http")]}


def stations_near(lat, lon, n=12):
    rows = [s for s in cached("radio", 6 * 3600, radio)["items"]]
    rows.sort(key=lambda s: dist_km(lat, lon, s["lat"], s["lon"]))
    # popular stations first within the same area (rows were sorted by clicks before; sort() is stable)
    rows = [s for s in rows if air.known(s["id"]) != 0]
    near = [s for s in rows if dist_km(lat, lon, s["lat"], s["lon"]) < 60] or rows[:n]
    order = {s["id"]: i for i, s in enumerate(_layer["radio"][1]["items"])} if "radio" in _layer else {}
    near = sorted(near[:60], key=lambda s: order.get(s["id"], 9e9))[:n + 8]
    ok = air.check(near, 5)
    # what works first, then the ones that were too slow to tell
    return [{**s, "hls": ok[s["id"]] == 2} for s in near if ok.get(s["id"])][:n] or [s for s in near if s["id"] not in ok][:n]


def station(sid):
    return next((s for s in cached("radio", 6 * 3600, radio)["items"] if s["id"] == sid), None)


# --- place names. The map is OpenStreetMap, where anybody can rename a town for fun. Names that look wrong are checked against GeoNames.
_towns = None


def town(lat, lon, name):
    global _towns
    if _towns is None:
        _towns = [(p[0], p[1], p[2], p[5]) for p in json.loads((UI / "data" / "places.json").read_text(encoding="utf-8"))["places"]]
    near = [(dist_km(lat, lon, p[1], p[2]), p) for p in _towns if abs(p[1] - lat) < 0.3 and abs(p[2] - lon) < 0.6]
    if any(p[0].lower() == name.lower() and d < 25 for d, p in near):       # Luxembourg really is called Luxembourg
        return name
    near = [(p[3] / (1 + d) ** 2, p[0]) for d, p in near if d < 6]
    return max(near)[1] if near else ""


# --- ships: Fintraffic, the Baltic Sea only. There is no free worldwide AIS feed left (aisstream.io stopped on 31 Dec 2026).


def _digitraffic():
    h = {"Digitraffic-User": "JarvisWorld", "Accept-Encoding": "gzip"}
    names = cached("shipnames", 6 * 3600, lambda: {"items": [], "n": {
        str(v["mmsi"]): (v.get("name", ""), v.get("shipType") or 0, v.get("destination", ""))
        for v in http.get("https://meri.digitraffic.fi/api/ais/v1/vessels", headers=h).json()}}).get("n", {})
    now, out = time.time(), []
    for f in http.get("https://meri.digitraffic.fi/api/ais/v1/locations",
                      params={"from": int((now - 1800) * 1000)}, headers=h).json()["features"]:
        p, g = f["properties"], f["geometry"]["coordinates"]
        n = names.get(str(f["mmsi"]), ("", 0, ""))
        hd = p.get("heading")
        out.append([f["mmsi"], n[0], g[0], g[1], p.get("sog") or 0, p.get("cog") or 0 if hd in (None, 511) else hd, n[1], n[2]])
    return {"items": out, "src": "Fintraffic"}


def ships(lat, lon, zoom):
    d = cached("ships", 60, _digitraffic)
    return {**d, "src": "Fintraffic (Baltic Sea only)"}


def _key(name):
    try:
        return (json.loads((BASE / "keys.json").read_text(encoding="utf-8")).get(name) or "").strip()
    except Exception:
        return ""


# ------------------------------------------------------------------ voice
CAM = r"(?:cameras?|cams?|webcams?|cctv)"
NEARW = (r"(?:(?:that(?:'s| is)?|which is)\s+)?(?:closest to|nearest to|nearest|closest|near to|near|next to|around|close to|at|by|in|of|"
         r"from|on|het dichtst bij|dichtst bij|dichtbij|dicht bij|vlakbij|bij|van|op|rond)")
LAYERS = {
    "flights": r"flights?|planes?|aircraft|airplanes?|air traffic|vliegtuigen|vluchten|vliegverkeer",
    "ships": r"ships?|vessels?|boats?|marine traffic|ship traffic|schepen|scheepvaart|boten",
    "cams": r"(?:all )?(?:the )?(?:cameras|webcams)", "quakes": r"earthquakes?|quakes?|aardbevingen",
    "cables": r"(?:internet|undersea|submarine|sea) cables?|internetkabels|zeekabels", "iss": r"iss|space station",
    "radio": r"radio stations|radiostations", "night": r"day and night|night side|daylight",
    "mil": r"(?:military|army|air force) (?:planes?|aircraft|flights?|jets?)|militaire vliegtuigen", "ports": r"(?:sea ?)?ports|harbou?rs|choke ?points|havens",
    "transit": r"(?:public )?transport|public transit|buses|trams|trains|buses and trains|openbaar vervoer|bussen|treinen", "tv": r"(?:live )?(?:news channels?|tv(?: channels?)?|television)",
    "rain": r"rain(?: radar| map)?|precipitation|weather radar|buienradar|regen(?:radar)?", "clouds": r"clouds?(?: cover)?|wolken", "wind": r"winds?(?: map| speeds?)?|wind",
    "today": r"satellite (?:photo|picture|image)s?(?: of today)?|today from space", "airq": r"air (?:quality|pollution)|smog|luchtkwaliteit",
    "fires": r"(?:wild|forest|active )?fires?|bosbranden", "storms": r"disasters?|natural disasters|severe weather|storms?|hurricanes?|volcanoes|rampen",
    "sats": r"(?:all )?satellites?|satellieten", "satmil": r"(?:military|spy) satellites?|spionagesatellieten", "satnav": r"(?:gps|navigation) satellites?", "satcom": r"star ?links?(?: satellites?)?|communication satellites?",
    "satobs": r"earth observation satellites?|weather satellites?", "satsci": r"space stations|space telescopes?", "launches": r"rocket launches|launch ?pads?|raketlanceringen",
    "alerts": r"news(?: pins)?(?: on the (?:map|globe))|news pins", "events": r"world events|protests|events", "zones": r"(?:conflict|war) ?zones?|conflicts|wars|oorlogen|conflictgebieden",
    "front": r"front ?lines?(?: (?:in|of) ukraine)?|ukraine front ?lines?", "risk": r"country risks?|risk (?:map|scores?)", "malware": r"malware(?: servers?)?", "botnets": r"botnets?(?: servers?)?", "outages": r"internet outages?|outages|internetstoringen",
    "nuclear": r"nuclear (?:plants?|power plants?|facilities|reactors?)|kerncentrales?", "terrain": r"(?:3d |three d )?(?:terrain|mountains)", "bld": r"(?:3d |three d )?buildings",
}
LAYER_NAMES = {"mil": "Military flights", "ports": "Ports and chokepoints", "transit": "Buses, trams and trains", "tv": "News channels", "rain": "Rain radar", "clouds": "Clouds", "wind": "Wind", "today": "Today from space",
               "airq": "Air quality", "fires": "Fires", "storms": "Disasters", "sats": "Satellites", "satmil": "Military satellites", "satnav": "Navigation satellites", "satcom": "Starlink and friends", "satobs": "Earth observation satellites",
               "satsci": "Stations and telescopes", "launches": "Rocket launches", "alerts": "News pins", "events": "World events", "zones": "Conflict zones", "front": "Front lines", "risk": "Country risk", "malware": "Malware servers",
               "botnets": "Botnet servers", "outages": "Internet outages", "nuclear": "Nuclear plants", "terrain": "3D terrain", "bld": "3D buildings"}
TOOLS = {
    "markets": r"(?:stock|crypto|financial) (?:markets?|prices?)|markets", "space": r"space weather|solar (?:storms?|flares?|activity)", "network": r"network tools?|ip lookup|domain lookup",
    "link": r"link (?:checker|scanner)", "news": r"(?:world |breaking |latest )?news feed|breaking news", "launches": r"(?:rocket )?launch (?:list|calendar|schedule)", "measure": r"(?:measure|ruler|measuring)(?: tool)?",
}
SHOW = r"(?:show|open|display|enable|turn on|put up|bring up|laat|toon|zet)(?: me)?"
HIDE = r"(?:hide|close|disable|turn off|remove|verberg|sluit)"
MAPW = r"(?:glove|world ?map|globe|world view|osiris|wereldkaart|wereldbol|holo ?map|the world|de wereld)"
ART = r"(?:the |a |an |de |het |een |all |alle |live |some )*"


def parse(t: str):
    """Voice text (lower case, no punctuation) -> world action, or None when it isn't for the globe."""
    t = re.sub(r"^(?:please|can you|could you|kun je|kan je)\s+", "", t).strip()
    t = re.sub(r"\s+(?:please|alsjeblieft|zien)$", "", t)
    a = lambda do, **k: {"type": "world", "do": do, **k}  # noqa: E731
    onmap = rf"(?:\s+(?:on|op)\s+(?:the |de |my )?(?:map|kaart|{MAPW}))?"
    if re.fullmatch(rf"(?:{SHOW}|start|launch) (?:the |my |de )?{MAPW}", t) or re.fullmatch(MAPW, t) and t not in ("the world", "de wereld"):
        return a("open")
    if re.fullmatch(rf"(?:{HIDE}|quit|stop) (?:the |my |de )?{MAPW}", t):
        return a("close")
    # radio
    if re.search(r"\bradio\b", t):
        if re.search(r"\b(?:stop|off|uit|mute|close|sluit|kill)\b", t):
            return a("radio_stop")
        if re.search(r"\bradio ?garden\b", t):
            m = re.search(r"\bradio ?garden\s+(?:in|from|near|van|uit|bij)\s+(.+)$", t)
            return a("radio", place=m.group(1)) if m else a("garden")
        m = re.search(r"\bradio(?: stations?)?\s+(?:from|in|near|of|van|uit|bij|around)\s+(.+?)$", t) or \
            re.search(r"^(?:play|put on|speel|zet)\s+(?:some |the |wat )?(.+?)\s+radio(?:\s+(?:on|aan))?$", t)
        if m and not re.search(r"\b(?:spotify|youtube)\b", t):
            return a("radio", place=re.sub(onmap + "$", "", m.group(1)))
        if re.fullmatch(rf"(?:{SHOW}|play|speel) {ART}radio(?: stations?)?(?: aan| on)?", t):
            return a("radio", place="")
    if re.fullmatch(r"(?:next|another|volgende|andere) (?:radio )?(?:station|zender|radio)", t):
        return a("radio_next")
    # botnets: "show me where a botnet server is", "where are the c2 servers", "find a botnet near germany"
    net = r"(?:bot ?nets?(?: (?:c2|command and control))?(?: (?:servers?|controllers?))?|(?:c2|c and c|command and control)(?: servers?)?)"
    if re.fullmatch(rf"{HIDE} {ART}{net}{onmap}", t):
        return a("botnet", on=False)
    m = re.fullmatch(rf"(?:(?:can|could) you )?(?:please )?(?:{SHOW}|find(?: me)?|locate|take me to|bring me to|go to|fly to|where(?: is| are|'?s)|do you know where)(?: where)? {ART}(?:active |real |known |public |closest |nearest )*({net})"
                     rf"(?: (?:is|are))?(?: (?:located|hosted|running))?(?: (?:right )?now)?{onmap}(?: (?:near|around|in|close to|closest to|from) (.+?))?{onmap}(?: please)?", t)
    if m:
        home = ""
        if not m.group(2) and re.search(r"\b(?:closest|nearest|near me|close to me)\b", t):
            import appapi
            home = appapi.conf()["home_city"]
        return a("botnet", on=True, one=bool(m.group(2) or home) or not re.search(r"nets\b|servers\b|controllers\b", m.group(1)), place=re.sub(r"^(?:me|here)$", "", m.group(2) or "") or home)
    # attacks
    if re.search(r"\b(?:ddos|d dos|cyber ?attacks?|cyber ?aanvallen|attack map|cyber ?map|cyber threat map)\b", t):
        return a("layer", layer="attacks", on=False) if re.match(HIDE, t) else a("attacks")
    # cameras
    if re.fullmatch(rf"(?:next|another|volgende|andere) {CAM}", t):
        return a("cam_next")
    if re.fullmatch(rf"{HIDE} {ART}{CAM}(?: feed)?", t):
        return a("cam_close") if not re.search(r"cameras|webcams", t) else a("layer", layer="cams", on=False)
    m = re.search(rf"\b(?:closest|nearest|dichtstbijzijnde)\s+(?:\w+\s+)?{CAM}\s+(?:to|near|at|bij|van|naar)\s+(.+)$", t) or \
        re.search(rf"^(?:(?:{SHOW}|find|zoek|watch|get|give me|geef)\s+)?{ART}(?:closest |nearest |traffic |security )?{CAM}(?: feed)?\s+{NEARW}\s+(.+)$", t) or \
        re.search(rf"^{SHOW} (?:the |de )?(.+?) {CAM}$", t)
    if m:
        place = re.sub(onmap + "$", "", m.group(1)).strip()
        if place and not re.fullmatch(r"(?:all|live|my|mijn|traffic|discord|obs|web|phone|pi|front|door|closest|nearest)(?: the)?", place):
            return a("camera", place=place)
    x = _parse_more(t, a, onmap)
    if x:
        return x
    # layers, with or without a place
    for k, rx in LAYERS.items():
        if re.fullmatch(rf"{HIDE} {ART}(?:{rx}){onmap}", t):
            return a("layer", layer=k, on=False)
        m = re.fullmatch(rf"{SHOW} {ART}(?:{rx}){onmap}(?:\s+(?:near|around|over|above|in|at|to|by|bij|boven|rond|van)\s+(.+?){onmap})?", t)
        if m:
            return a("layer", layer=k, on=True, place=m.group(1) or "")
    if re.fullmatch(r"where(?:'s| is| s)? (?:the )?(?:iss|(?:international )?space station)(?: right now| now)?|waar is (?:het |de )?(?:iss|ruimtestation)(?: nu)?", t):
        return a("layer", layer="iss", on=True, place="")
    m = re.fullmatch(r"(?:track|follow|find|volg) (?:the )?(?:flight|vlucht|plane) (.+)", t) or \
        re.fullmatch(rf"(?:(?:{SHOW}) )?(?:the )?(?:route|destination) (?:of|for) (?:the )?(?:flight |plane )?(.+)", t)
    if m and not re.fullmatch(r"(?:it|that|this)(?: (?:flight|plane))?", m.group(1)):
        return a("track", flight=m.group(1))
    if re.fullmatch(rf"(?:{HIDE}|leave|exit|quit|stop) (?:the )?(?:cockpit|pilot)(?: view| mode)?", t):
        return a("cockpit_close")
    m = re.fullmatch(rf"(?:(?:{SHOW}|go to|enter|switch to|give me) )?(?:the )?(?:cockpit|pilots?|pilot s)(?: view| mode)?(?: (?:of|for|from|on|in) (?:the )?(?:flight |plane )?(.+))?", t) or \
        re.fullmatch(r"(?:fly|ride|sit) (?:along )?(?:with|in|on) (?:the )?(?:flight |plane )(.+)", t)
    if m:
        return a("cockpit", flight="" if re.fullmatch(r"(?:it|that|this)(?: (?:flight|plane))?", m.group(1) or "it") else m.group(1))
    # travel
    m = re.fullmatch(rf"(?:fly(?: me)? to|zoom(?: in)?(?: on| to| into)|take me to|vlieg naar|zoom in op) (.+?){onmap}", t) or \
        re.fullmatch(rf"(?:{SHOW}|find|go to|where is|waar is|ga naar) (.+?)\s+(?:on|op) (?:the |de |my )?(?:map|kaart|{MAPW})", t)
    if m:
        return a("goto", place=m.group(1))
    if alive() and re.fullmatch(r"(?:zoom (?:all the way )?out|zoom uit|reset (?:the )?(?:view|globe|map)|back to (?:the )?(?:globe|world|space))", t):
        return a("reset")
    return None


def _parse_more(t, a, onmap):
    """Wikipedia, rockets, routes, the link checker and the tool panels."""
    m = re.fullmatch(r"(?:look up|search|find|zoek|open)?\s*(?:for )?(.+?) (?:on|in|op) (?:the )?wikipedia(?: for me)?", t) or \
        re.fullmatch(r"(?:search |ask |open |check |zoek op )?wikipedia (?:for |about |on |over |naar )?(.+)", t) or \
        re.fullmatch(r"what does wikipedia (?:say|know) about (.+)", t)
    if m:
        return a("wiki", q=re.sub(r"^(?:for|about|the article (?:on|about)) ", "", m.group(1)))
    if re.fullmatch(r"(?:is|are) (?:this|that|the) (?:link|url|website|site)(?: i copied)? (?:safe|ok|okay|legit|a virus)|(?:check|scan) (?:this|that|the|my) (?:link|url|website)(?: i copied)?(?: for (?:viruses|me))?|"
                    r"(?:check|scan) (?:the )?(?:link|url) (?:on|in|from) my clipboard", t):
        return a("link")
    if re.fullmatch(r"(?:when is |when's |whens |what is |what's |whats |show me |show )?(?:the )?(?:next|upcoming) (?:rocket|space|spacex) ?launch(?:es)?", t):
        return a("launch")
    m = re.fullmatch(r"(?:(?:show|give|get|plan)(?: me)? )?(?:the |a )?(?:directions|route|way|drive) from (.+?) to (.+?)(?: by (car|bike|foot)| on (foot))?", t) or \
        re.fullmatch(r"how (?:long is the drive|far is it|do i (?:get|drive)) from (.+?) to (.+?)(?: by (car|bike|foot)| on (foot))?", t)
    if m:
        return a("directions", frm=m.group(1), to=m.group(2), how=m.group(3) or m.group(4) or "car")
    m = re.fullmatch(rf"(?:what do you know about|tell me about|scan) (?:this|that) (?:place|area|country|region)|(?:{SHOW} )?(?:the )?(?:country|place) (?:report|file|dossier)(?: (?:on|of|for|about) (.+))?", t)
    if m:
        return a("report", place=m.group(1) or "")
    for k, rx in TOOLS.items():
        if re.fullmatch(rf"{SHOW} {ART}(?:{rx}){onmap}", t) or t == "space weather" and k == "space" or alive() and re.fullmatch(rx, t):
            return a("tool", tool=k)
    if alive():
        m = re.fullmatch(r"(?:(?:turn on|switch to|enable|activate|show) )?(?:the )?(night vision|thermal|infrared|black and white|normal)(?: view| vision| mode)?", t)
        if m:
            return a("look", look={"night vision": "night", "infrared": "thermal", "black and white": "mono"}.get(m.group(1), m.group(1)))
    return None


def _callsign(s):
    """'KLM 1234' / 'k l m one two' / 'KL1234' -> what planes send (KLM1234)."""
    w = {"zero": "0", "one": "1", "two": "2", "three": "3", "four": "4", "five": "5", "six": "6", "seven": "7",
         "eight": "8", "nine": "9"}
    s = "".join(w.get(x, x) for x in (s or "").lower().split())
    s = re.sub(r"[^a-z0-9]", "", s).upper()
    m = re.fullmatch(r"([A-Z]{2}|[A-Z]\d|\d[A-Z])(\d{1,4}[A-Z]?)", s)
    iata = {"KL": "KLM", "HV": "TRA", "BA": "BAW", "AF": "AFR", "LH": "DLH", "FR": "RYR", "U2": "EZY", "EK": "UAE",
            "AA": "AAL", "DL": "DAL", "UA": "UAL", "QR": "QTR", "TK": "THY", "SQ": "SIA", "VS": "VIR", "SN": "BEL"}
    return iata[m.group(1)] + m.group(2) if m and m.group(1) in iata else s


def _show(cmd, **kw):
    """Queue first, then open: a fresh window picks up commands of the last 25 seconds."""
    push(cmd, **kw)
    open_window()


def run(a: dict, ctx=None):
    """Do a world action. Returns what Jarvis says."""
    do, place = a.get("do", "open"), (a.get("place") or "").strip()
    if do == "open":
        threading.Thread(target=cams, daemon=True).start()
        _show("intro")
        return "World view online."
    if do in ("radio_stop", "radio_next"):
        try:
            import appapi
            if appapi.running():        # the app has the radio, also when the globe isn't open
                appapi.push(do)
                return "Radio off." if do == "radio_stop" else "Next station."
        except Exception:
            pass
    if do == "close":
        try:
            import appapi
            if appapi.running():
                push("reset")
                appapi.push("nav", screen="home")
                return "Closing the world view."
        except Exception:
            pass
    if do == "close":
        if alive():
            push("bye")
            try:
                import windows
                windows.control("jarvis world", "close")
            except Exception as e:
                print("[world] close:", e)
            return "Closing the world view."
        return "The world view isn't open."
    if do in ("reset", "cam_close", "radio_stop", "cockpit_close"):
        if not alive():
            return "The world view isn't open."
        push(do)
        return {"reset": "Back to orbit.", "cam_close": "Camera closed.", "radio_stop": "Radio off.", "cockpit_close": "Leaving the cockpit."}[do]
    if do == "cockpit" and not a.get("flight"):
        if not alive():
            return "Pick a plane on the globe first, or name a flight."
        push("cockpit")
        return "Taking you to the cockpit."
    if do == "garden":
        import web
        web.open_url("https://radio.garden/")
        return "Radio Garden is open."
    if do == "attacks":
        _show("attacks")
        return "Bringing up the attack map."

    g = None
    if place:
        g = camera_place(place) if do == "camera" else geocode(place)
        if not g:
            return f"I couldn't find {place} on the map."

    if do in ("wiki", "link", "launch", "directions", "report", "tool", "look"):
        return _run_more(do, a, g)
    if do == "goto":
        if not g:
            return "Where to?"
        _show("goto", place=g)
        return f"Setting course for {g['name']}."
    if do == "camera":
        if not g:
            return "Which place should I find a camera for?"
        push("locate", place=g)          # start the flight while the camera is being checked
        open_window()
        c, i, near = pick_camera(g["lat"], g["lon"])
        if not c or near[0]["km"] > 400:
            push("nocam", place=g)
            return f"I have no public camera anywhere near {g['name']}."
        _near.update(list=near, i=i, place=g["name"])
        push("camera", place=g, cam=c, near=near)
        if c["kind"] == "link":
            return (f"The closest camera to {g['name']} is {cam_dist(c, g['name'])}. "
                    "Its owner only shows it on their own site, so there's a button for it.")
        return f"Closest working camera to {g['name']}: {cam_dist(c, g['name'])}."
    if do == "cam_next":
        L = _near["list"]
        for _ in range(len(L)):
            _near["i"] = (_near["i"] + 1) % len(L)
            c = ready(L[_near["i"]])
            if c and c["kind"] != "link":
                _show("camera", cam=c, near=L, hop=True)
                return f"{cam_dist(c, _near['place'])}."
        return "Ask me for a camera near a place first." if not L else "No other working camera around there."
    if do in ("radio", "radio_next"):
        if do == "radio_next":
            if not alive():
                return "Ask me for radio from a place first."
            push("radio_next")
            return "Next station."
        if not g:
            _show("radio_map")
            return "Radio stations are on the globe. Pick one, or name a city."
        st = stations_near(g["lat"], g["lon"])
        if not st:
            return "The radio directory isn't answering right now."
        _show("radio", place=g, stations=st)
        return f"Tuning in to {st[0]['name']}, {g['name']}."
    if do == "botnet":
        on = a.get("on", True)
        if not on and not alive():
            return "The world view isn't open."
        push("botnet", on=on, one=bool(a.get("one", True)), place=g)
        if not on:
            return "Botnet servers hidden."
        open_window()
        return ("Flying to one" + (f" near {g['name']}" if g else "") if a.get("one", True) else "Botnet servers on screen") + ", from the public security lists. The dot is where it's hosted, not who runs it."
    if do == "layer":
        k, on = a.get("layer"), a.get("on", True)
        if k == "iss" and on:
            d = cached("iss", 3, iss)
            if "lat" not in d:
                return "The space station tracker isn't answering."
            _show("iss", place=_hit("ISS", d["lat"], d["lon"], "Low Earth orbit", 3.2))
            return f"The space station is {d['alt']:.0f} kilometres up, doing {round(d['vel'], -2):.0f} kilometres an hour."
        if not on and not alive():
            return "The world view isn't open."
        push("layer", layer=k, on=on, place=g)
        if on:
            open_window()
        nm = {"flights": "Air traffic", "ships": "Shipping", "cams": "Cameras", "quakes": "Earthquakes",
              "cables": "Undersea cables", "radio": "Radio stations", "night": "Day and night", "attacks": "Attack map", **LAYER_NAMES}.get(k, k)
        extra = " I can only see ships in the Baltic Sea." if k == "ships" and on else ""
        return f"{nm} {'on screen' if on else 'hidden'}{', near ' + g['name'] if g else ''}.{extra}"
    if do in ("track", "cockpit"):
        cs = _callsign(a.get("flight", ""))
        try:
            ac = http.get(f"https://api.adsb.lol/v2/callsign/{quote(cs)}", timeout=10).json().get("ac") or []
        except Exception:
            ac = []
        ac = [x for x in ac if "lat" in x]
        if not ac:
            return f"I can't see {cs} in the air right now."
        p = ac[0]
        _show("track", hex=p["hex"], cockpit=do == "cockpit", place=_hit(cs, p["lat"], p["lon"], p.get("t") or "", 7.5))
        alt = p.get("alt_baro")
        if do == "cockpit":
            return f"Taking you to the cockpit of {cs}."
        return f"Got {cs}" + (f", at {alt} feet." if isinstance(alt, (int, float)) else ", on the ground.")
    return "I don't know that one for the world view."


def _run_more(do, a, g):
    if do == "wiki":
        try:
            w = more.wiki(a.get("q") or a.get("place") or "")
        except Exception as e:
            print("[world] wikipedia:", e)
            return "Wikipedia isn't answering right now."
        if not w:
            return "Wikipedia has nothing on that."
        _show("card", card=w)
        return more.short(w["text"])
    if do == "link":
        try:
            r = more.check_link(a.get("q") or more.clipboard())
        except Exception as e:
            print("[world] link:", e)
            return "I couldn't read your clipboard."
        if r.get("error"):
            return "Copy a link first, then ask me again."
        _show("tool", tool="link", result=r)
        return r["say"]
    if do == "launch":
        L = cached("launches", 300, more.launches)["items"]
        if not L:
            return "The launch calendar isn't answering right now."
        x = L[0]
        push("layer", layer="launches", on=True)
        _show("tool", tool="launches", place=_hit(x["rocket"] or x["name"], x["lat"], x["lon"], x["place"], 11))
        left = x["t"] - time.time()
        when = "right about now" if left < 60 else f"in {left / 60:.0f} minutes" if left < 5400 else f"in {left / 3600:.0f} hours" if left < 48 * 3600 else time.strftime("on %A %d %B", time.localtime(x["t"]))
        return f"Next up is {x['name'].replace('|', 'with')}, {when}, from {x['place'].split(',')[0]}."
    if do == "directions":
        A, B = geocode(a.get("frm", "")), geocode(a.get("to", ""))
        if not A or not B:
            return f"I couldn't find {a.get('frm') if not A else a.get('to')} on the map."
        _show("directions", a=A, b=B, how=a.get("how", "car"))
        return f"Plotting the route from {A['name']} to {B['name']}."
    if do == "report":
        if not g and not alive():
            return "Which place?"
        _show("report", place=g)
        return f"Pulling the file on {g['name']}." if g else "Looking up what's below us."
    if do == "look":
        push("look", look=a.get("look", "normal"))
        return "Done."
    _show("tool", tool=a.get("tool", "news"))
    return "On screen."


# ------------------------------------------------------------------ web server part (called from main.Control)
MIME = {".mjs": "text/javascript", ".js": "text/javascript", ".css": "text/css", ".json": "application/json", ".txt": "text/plain"}


def serve(h, p: str, assistant, last: dict):
    """Everything under /world. h is the request handler."""
    global _last_poll
    if h.headers.get("Sec-Fetch-Site") == "cross-site" and p != "/world":
        return h._json({"error": "cross-site"}, 403)
    if p == "/world":
        return h._file(BASE / "jarvis" / "ui" / "world.html")
    m = re.fullmatch(r"/world/(lib|data)/([\w-]+(?:\.[\w-]+)*\.(?:mjs|js|css|json|txt))", p)
    if m:
        return h._file(UI / m.group(1) / m.group(2), MIME[Path(m.group(2)).suffix] + "; charset=utf-8")
    q = {k: v[0] for k, v in parse_qs(urlparse(h.path).query).items()}

    def num(k, d, lo, hi):
        try:
            v = float(q.get(k, d))
            return max(lo, min(hi, v)) if math.isfinite(v) else d
        except ValueError:
            return d
    lat, lon, zoom = num("lat", 51.9, -90, 90), num("lon", 4.5, -180, 180), num("z", 2, 0, 22)
    act = p[7:]
    if act == "poll":
        n = int(num("since", 0, 0, 1e12))
        _last_poll = now = time.time()
        with _lock:
            # a fresh window (since=0) only gets what was asked in the last 25 seconds
            c = [x for x in _cmds if x["seq"] > n and (n or now - x["t"] < 25)]
        return h._json({"seq": _seq, "cmds": c, "state": assistant.state, "user": last.get("user", ""),
                        "reply": last.get("reply", "")})
    if act == "cams":
        cs = cams()
        return h._json({"items": [[c["id"], c["name"], c["lon"], c["lat"], bool(c.get("vague"))] for c in cs.values()],
                        "sources": _cam_sources})
    if act == "cam":
        c = cams().get(q.get("id", ""))
        if c and place_cam(c):
            push("cams_moved")
        r = ready(c) if c else None
        if r:
            near = nearest(r["lat"], r["lon"], 12)
            _place_around(near)
            _near.update(list=near, i=0, place=r["name"])
            return h._json({"cam": {**r, "km": 0}, "near": near})
        return h._json({"error": "This camera isn't answering right now."})
    if act == "sg":
        url = next((c.get("image") for it in cached("sg", 50, lambda: http.get(
            "https://api.data.gov.sg/v1/transport/traffic-images").json()).get("items") or [] for c in it.get("cameras") or []
            if str(c.get("camera_id")) == q.get("id")), None)
        if not url or not url.startswith("https://images.data.gov.sg/"):
            return h._json({"error": "no picture"}, 404)
        h.send_response(302)
        h.send_header("Location", url)
        h.send_header("Cache-Control", "no-store")
        h.end_headers()
        return None
    if act == "flights":
        return h._json(flights(lat, lon, zoom))
    if act == "ships":
        return h._json(ships(lat, lon, zoom))
    if act == "quakes":
        return h._json(cached("quakes", 300, quakes))
    if act == "iss":
        return h._json(cached("iss", 4, iss))
    if act == "attacks":
        return h._json(cached("attacks", 600, outages_and_attacks))
    if act == "radio":
        d = cached("radio", 6 * 3600, radio)
        return h._json({**d, "items": [s for s in d["items"] if air.known(s["id"]) != 0]})
    if act == "radio/play":
        return air.play(h, station(q.get("id", "")))
    if act == "radio/part":
        return air.part(h, q.get("u", ""), q.get("k", ""))
    if act == "radio/check":
        ids = set(q.get("ids", "").split(",")[:40])
        return h._json({"ok": air.check([s for s in cached("radio", 6 * 3600, radio)["items"] if s["id"] in ids])})
    if act == "town":
        return h._json({"name": town(lat, lon, q.get("name", "")[:80])})
    if act == "stations":
        return h._json({"stations": stations_near(lat, lon)})
    if act == "route":
        cs = re.sub(r"[^A-Z0-9]", "", q.get("cs", "").upper())[:9]
        return h._json(route(cs, lat, lon) if cs else {})
    if act == "track":
        hx = q.get("hex", "").lower()
        return h._json(cached("track:" + hx, 90, lambda: flown(hx)) if re.fullmatch(r"[0-9a-f]{6}", hx) else {"items": []})
    if act == "plane":
        hx = q.get("hex", "").lower()
        return h._json(cached("plane:" + hx, 6, lambda: plane(hx)) if re.fullmatch(r"[0-9a-f]{6}", hx) else {})
    if act == "weather":
        la, lo = round(lat, 2), round(lon, 2)
        return h._json(cached(f"wx:{la}:{lo}", 900, lambda: http.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": la, "longitude": lo, "current": "temperature_2m,wind_speed_10m,weather_code,is_day",
            "timezone": "auto"}).json()))
    return more.get(h, act, q)
