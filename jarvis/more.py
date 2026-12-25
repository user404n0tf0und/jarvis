"""The extra senses of the globe: the connection for the OSIRIS data code in the page, more cameras, rain radar,
military flights, rocket launches, air quality, Wikipedia, the link checker and the disaster watch.

The OSIRIS data code (MIT) runs inside the page (ui/world/lib/osiris-core.js). A page may not read other websites,
so it asks /world/net here. Only Jarvis' own page can use that, and only for public addresses, never for this house.
"""
import base64
import hashlib
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import quote, unquote, urljoin, urlparse

import httpx
import radio

BASE = Path(__file__).resolve().parent.parent
CACHE = BASE / "cache"
UA = "JarvisWorld/1.4 (personal desktop assistant; +https://github.com/user404n0tf0und/jarvis)"
MAX = 48 * 1024 * 1024
web = httpx.Client(timeout=httpx.Timeout(45.0, connect=10.0), follow_redirects=True, max_redirects=6, headers={"User-Agent": UA},
                   event_hooks={"request": [radio._public]}, limits=httpx.Limits(max_connections=48, max_keepalive_connections=12))

# ------------------------------------------------------------------ the connection of the page
SLOW = {"celestrak.org": (2, 6 * 3600)}      # host: how many at once, how long a copy stays good. CelesTrak bans whoever asks too often
_gates, _gate_lock = {}, threading.Lock()
DROP = {"host", "cookie", "content-length", "connection", "origin", "user-agent", "accept-encoding", "x-forwarded-for", "x-real-ip",
        "authorization", "proxy-authorization", "transfer-encoding"}


def _gate(host):
    with _gate_lock:
        return _gates.setdefault(host, threading.BoundedSemaphore(SLOW.get(host, (6, 0))[0]))


def fetch(method, url, headers=None, body=None, limit=MAX):
    """-> status, headers, bytes, final address. Raises when it can't be reached."""
    host = (urlparse(url).hostname or "").lower()
    f = CACHE / "net" / hashlib.sha256(url.encode()).hexdigest()[:32] if method == "GET" and host in SLOW else None
    copy = f and f.exists()
    if copy and time.time() - f.stat().st_mtime < SLOW[host][1]:
        return 200, {"content-type": "text/plain"}, f.read_bytes(), url
    try:
        with _gate(host), web.stream(method, url, headers=headers, content=body) as r:
            out = bytearray()
            for part in r.iter_bytes():
                out += part
                if len(out) > limit:
                    raise ValueError("too big")
            h = {k: v for k, v in r.headers.items() if k in ("content-type", "last-modified", "etag", "cache-control", "retry-after", "location")}
            if f and r.status_code == 200 and len(out) > 100 and b"has not updated since" not in out:
                f.parent.mkdir(parents=True, exist_ok=True)
                tmp = f.with_suffix(f".{threading.get_ident()}")
                tmp.write_bytes(out)
                tmp.replace(f)
            if copy and r.status_code != 200:
                return 200, {"content-type": "text/plain"}, f.read_bytes(), url
            return r.status_code, h, bytes(out), str(r.url)
    except Exception:
        if copy:
            return 200, {"content-type": "text/plain"}, f.read_bytes(), url
        raise


def _send(h, code, kind, body, extra=None):
    try:
        h.send_response(code)
        h.send_header("Content-Type", kind)
        h.send_header("Content-Length", str(len(body)))
        h.send_header("Cache-Control", "no-store")
        h.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra or {}).items():
            h.send_header(k, v)
        h.end_headers()
        h.wfile.write(body)
    except (BrokenPipeError, ConnectionError):
        pass


def _body(h, limit):
    n = int(h.headers.get("Content-Length") or 0)
    if not 0 < n <= limit:
        raise ValueError("bad size")
    return json.loads(h.rfile.read(n))


def post(h, p):
    if p == "/world/net":
        try:
            d = _body(h, 4 << 20)
            m = d.get("m", "GET")
            if m not in ("GET", "POST", "HEAD"):
                raise ValueError("method")
            head = {str(k).lower(): str(v) for k, v in (d.get("h") or {}).items() if str(k).lower() not in DROP}
            st, hd, body, url = fetch(m, str(d["u"]), head, base64.b64decode(d["b"]) if d.get("b") else None)
        except Exception as e:
            return _send(h, 200, "application/octet-stream", b"", {"X-Error": quote(f"{type(e).__name__}: {e}"[:160])})
        # the answer is never shown as a page of its own, whatever the site says it is
        return _send(h, 200, "application/octet-stream", body, {"X-Status": str(st), "X-Headers": quote(json.dumps(hd)), "X-Url": quote(url, safe="")})
    if p == "/world/cams":
        d = _body(h, 24 << 20)
        return h._json({"added": take_cams(str(d.get("region") or ""), d.get("cameras") or [])})
    return h._json({"error": "unknown"}, 404)


# ------------------------------------------------------------------ cameras from the page
FILE = CACHE / "world-cams-more.json"
_more, _cam_lock, _save_t = None, threading.RLock(), None


def _load():
    global _more
    with _cam_lock:
        if _more is None:
            try:
                _more = json.loads(FILE.read_text(encoding="utf-8"))
            except Exception:
                _more = {}
        return _more


def _save():
    with _cam_lock:
        text = json.dumps(_more, separators=(",", ":"))
    try:
        CACHE.mkdir(exist_ok=True)
        tmp = FILE.with_suffix(".tmp")
        tmp.write_text(text, encoding="utf-8")
        tmp.replace(FILE)
    except OSError as e:
        print("[world] camera file:", e)


def _url(u):
    u = str(u or "").strip()
    return u if re.match(r"https?://[^/\s]+", u) and len(u) < 1500 else ""


def _convert(region, c):
    """A camera as OSIRIS describes it -> one of ours, or None when there is nothing to watch."""
    lat, lon = float(c["lat"]), float(c["lng"])
    if not (-90 <= lat <= 90 and -180 <= lon <= 180) or (abs(lat) < .01 and abs(lon) < .01):
        return None
    still, live, page, k = _url(c.get("feed_url")), _url(c.get("stream_url")), _url(c.get("external_url")), c.get("stream_type")
    host = urlparse(page).hostname or ""
    if live and k == "jpg" or live and not k and re.search(r"\.(?:jpe?g|png)(?:\?|$)", live, re.I):
        kind, url, still = "img", live, live
    elif live and k == "mjpeg":
        kind, url, still = "img", live, ""
    elif live and k in ("hls", "mp4", "iframe"):
        kind, url = k, live
    elif live and ".m3u8" in live:
        kind, url = "hls", live
    elif still:
        kind, url = "img", still
    elif re.search(r"(?:^|\.)(?:youtube\.com|youtu\.be|skylinewebcams\.com)$", host):
        kind, url = "page", page
    elif page or live:
        kind, url = "link", page or live
    else:
        return None
    s = lambda v, n: re.sub(r"<[^>]{1,40}>|\s+", " ", str(v or "")).strip()[:n]  # noqa: E731
    return {"id": f"os-{region}-{hashlib.sha1(str(c.get('id') or url).encode()).hexdigest()[:10]}", "name": s(c.get("name"), 120) or "Camera", "city": s(c.get("city"), 60),
            "country": s(c.get("country"), 60), "lat": round(lat, 5), "lon": round(lon, 5), "kind": kind, "url": url, "still": still, "page": page or url, "src": s(c.get("source"), 60)}


def take_cams(region, rows):
    global _save_t
    if not re.fullmatch(r"[a-z0-9-]{2,40}", region):
        raise ValueError("region")
    got = {}
    for c in rows[:40000]:
        try:
            x = _convert(region, c)
        except (KeyError, TypeError, ValueError):
            x = None
        if x:
            got[x["id"]] = x
    with _cam_lock:
        old = _load().get(region)
        if not got and old and old["cams"]:
            old["t"] = time.time() - 5 * 86400      # that agency is down: keep the old list and ask again tomorrow
        else:
            _more[region] = {"t": time.time(), "cams": list(got.values())}
        if _save_t:
            _save_t.cancel()
        _save_t = threading.Timer(20, _save)
        _save_t.daemon = True
        _save_t.start()
    import world
    world.remix_cams()
    return len(got)


def extra_cams(base):
    """The page's cameras that aren't on the list yet."""
    urls = {c["url"] for c in base.values()} | {c["still"] for c in base.values() if c.get("still")}
    spots = {(round(c["lat"], 3), round(c["lon"], 3), c["name"].lower()) for c in base.values()}
    out = {}
    with _cam_lock:
        for r in _load().values():
            for c in r["cams"]:
                k = (round(c["lat"], 3), round(c["lon"], 3), c["name"].lower())
                if c["url"] in urls or k in spots:
                    continue
                urls.add(c["url"])
                spots.add(k)
                out[c["id"]] = c
    return out


def cam_ages():
    now = time.time()
    with _cam_lock:
        return {k: round((now - v["t"]) / 3600, 1) for k, v in _load().items()}


REFERER = {"stream.inmoves.nl": "https://inmoves.nl/"}


def alive(url):
    """Is there a picture right now? Minutes since it was taken, None when the server doesn't say. Raises when it's gone."""
    from email.utils import parsedate_to_datetime
    ref = REFERER.get(urlparse(url).hostname)
    with web.stream("GET", url, headers={"Referer": ref} if ref else None, timeout=8) as r:
        if r.status_code >= 400 or "text/html" in r.headers.get("content-type", ""):
            raise ValueError(f"HTTP {r.status_code}")
        lm = r.headers.get("last-modified")
    try:
        return max(0, (time.time() - parsedate_to_datetime(lm).timestamp()) / 60) if lm else None
    except ValueError:
        return None


def still(h, url):
    """A picture that only loads through Jarvis."""
    ref = REFERER.get(urlparse(url).hostname)
    try:
        st, hd, body, _ = fetch("GET", url, {"Referer": ref} if ref else None, limit=12 << 20)
        kind = hd.get("content-type", "").split(";")[0].lower()
        if kind not in ("image/jpeg", "image/png", "image/gif", "image/webp"):
            kind = "image/jpeg" if body[:2] == b"\xff\xd8" else "image/png" if body[:4] == b"\x89PNG" else ""
        if st != 200 or not kind:
            raise ValueError(f"HTTP {st}")
    except Exception as e:
        return h._json({"error": str(e)[:100]}, 502)
    return _send(h, 200, kind, body)


def hls(h, url):
    """A live stream whose server doesn't let other pages play it. Playlists get their links turned into ours."""
    try:
        st, hd, body, final = fetch("GET", url, limit=40 << 20)
        if st != 200:
            raise ValueError(f"HTTP {st}")
    except Exception as e:
        return h._json({"error": str(e)[:100]}, 502)
    if body[:7] == b"#EXTM3U":
        own = lambda u: "/world/hls?u=" + quote(urljoin(final, u), safe="")  # noqa: E731
        rows = [re.sub(r'URI="([^"]+)"', lambda m: f'URI="{own(m.group(1))}"', x) if x.startswith("#") else own(x) if x.strip() else x
                for x in body.decode("utf-8", "replace").splitlines()]
        return _send(h, 200, "application/vnd.apple.mpegurl", "\n".join(rows).encode())
    if body[:1] == b"<" or "html" in hd.get("content-type", ""):
        return h._json({"error": "not a video"}, 502)
    return _send(h, 200, "video/mp2t" if body[:1] == b"G" else "application/octet-stream", body)


# ------------------------------------------------------------------ feeds
def rain():
    d = web.get("https://api.rainviewer.com/public/weather-maps.json").json()
    host = d["host"]
    if not host.startswith("https://"):
        raise ValueError("rain host")
    return {"host": host, "frames": [{"t": f["time"], "p": f["path"]} for f in d["radar"]["past"] if re.fullmatch(r"/v2/radar/[0-9a-z]+", f["path"], re.I)]}


def military():
    rows = web.get("https://api.adsb.lol/v2/mil").json().get("ac") or []
    now = time.time()
    return {"items": [[a["hex"], (a.get("flight") or "").strip(), a["lon"], a["lat"], a.get("alt_baro") if isinstance(a.get("alt_baro"), (int, float)) else 0, a.get("gs") or 0,
                       a.get("track") or a.get("true_heading") or 0, a.get("desc") or a.get("t") or "", now - (a.get("seen_pos") or 0), a.get("r") or ""]
                      for a in rows if "lat" in a and "lon" in a], "src": "adsb.lol"}


def _launch(x):
    pad = x.get("pad") or {}
    loc = pad.get("location") or {}
    rocket = ((x.get("rocket") or {}).get("configuration") or {})
    vids = x.get("vid_urls") or x.get("vidURLs") or []
    im = x.get("image")
    return {"id": x["id"], "name": x.get("name", ""), "t": datetime.fromisoformat(x["net"].replace("Z", "+00:00")).timestamp(), "status": (x.get("status") or {}).get("name", ""),
            "exact": (x.get("net_precision") or {}).get("name", "") not in ("Month", "Quarter", "Day", "Week", "Year", "Half"), "lat": float(pad["latitude"]), "lon": float(pad["longitude"]), "pad": pad.get("name", ""), "place": loc.get("name", ""),
            "rocket": rocket.get("full_name") or rocket.get("name", ""), "by": (x.get("launch_service_provider") or {}).get("name", ""), "mission": ((x.get("mission") or {}).get("description") or "")[:500],
            "orbit": (((x.get("mission") or {}).get("orbit") or {}).get("name") or ""), "video": _url(vids[0].get("url")) if vids and isinstance(vids[0], dict) else "", "img": _url(im.get("image_url") if isinstance(im, dict) else im)}


def launches():
    """Launch Library gives 15 questions an hour for free, so the list is kept on disk."""
    f = CACHE / "launches.json"
    try:
        old = json.loads(f.read_text(encoding="utf-8"))
    except Exception:
        old = None
    if old and time.time() - f.stat().st_mtime < 1500:
        return {**old, "items": [x for x in old["items"] if x["t"] > time.time() - 3600]}
    out = []
    try:
        r = web.get("https://ll.thespacedevs.com/2.3.0/launches/upcoming/?limit=25&mode=normal")
        r.raise_for_status()
        for x in r.json().get("results") or []:
            try:
                out.append(_launch(x))
            except (KeyError, TypeError, ValueError):
                pass
        out.sort(key=lambda x: x["t"])
        d = {"items": out}
        CACHE.mkdir(exist_ok=True)
        f.write_text(json.dumps(d), encoding="utf-8")
        return {"items": [x for x in out if x["t"] > time.time() - 3600]}
    except Exception as e:
        print("[world] launches:", str(e)[:120])
        return {"items": [x for x in old["items"] if x["t"] > time.time() - 3600]} if old else {"items": [], "error": "The launch calendar isn't answering."}


def air():
    """Air quality in the biggest cities, from Open-Meteo (Copernicus CAMS)."""
    d = json.loads((BASE / "jarvis" / "ui" / "world" / "data" / "places.json").read_text(encoding="utf-8"))
    ps, n, out = [], {}, []
    for r in d["places"]:
        if n.get(r[3], 0) < 8:       # not only China and India
            n[r[3]] = n.get(r[3], 0) + 1
            ps.append(r)
        if len(ps) == 300:
            break
    for i in range(0, len(ps), 100):
        part = ps[i:i + 100]
        rows = web.get("https://air-quality-api.open-meteo.com/v1/air-quality", params={"latitude": ",".join(f"{p[1]:.2f}" for p in part),
                       "longitude": ",".join(f"{p[2]:.2f}" for p in part), "current": "european_aqi,pm2_5,pm10,nitrogen_dioxide,ozone"}).json()
        for p, a in zip(part, rows if isinstance(rows, list) else [rows]):
            c = a.get("current") or {}
            if c.get("european_aqi") is not None:
                out.append([p[2], p[1], p[0], d["countries"].get(p[3], p[3]), c["european_aqi"], c.get("pm2_5"), c.get("pm10"), c.get("nitrogen_dioxide"), c.get("ozone")])
    return {"items": out, "src": "Open-Meteo, Copernicus CAMS"}


# ------------------------------------------------------------------ Wikipedia
WIKI = "https://en.wikipedia.org"


def wiki(q):
    """Best article for a question -> title, text, picture, place."""
    q = re.sub(r"\s+", " ", q or "").strip()[:120]
    if not q:
        return None
    hit = web.get(WIKI + "/w/api.php", params={"action": "query", "list": "search", "srsearch": q, "srlimit": 1, "format": "json"}).json()["query"]["search"]
    if not hit:
        return None
    d = web.get(f"{WIKI}/api/rest_v1/page/summary/{quote(hit[0]['title'].replace(' ', '_'), safe='')}").json()
    if not d.get("extract"):
        return None
    c, im = d.get("coordinates") or {}, d.get("thumbnail") or {}
    return {"title": d["title"], "text": d["extract"][:1200], "sub": d.get("description") or "", "img": _url(im.get("source")), "src": "Wikipedia",
            "url": ((d.get("content_urls") or {}).get("desktop") or {}).get("page") or f"{WIKI}/wiki/{quote(d['title'])}",
            "place": {"name": d["title"], "sub": d.get("description") or "", "lat": c["lat"], "lon": c["lon"], "zoom": 14} if "lat" in c else None}


def short(text, n=320):
    """The first sentence or two, to say out loud."""
    text = re.sub(r"\s*\([^()]*\)", "", text)
    out = ""
    for s in re.split(r"(?<=[a-z0-9\"')]\.)\s+(?=[A-Z])", text):
        if out and len(out) + len(s) > n:
            break
        out += (" " if out else "") + s
        if out.count(". ") >= 1:
            break
    return out if len(out) <= n + 200 else out[:n].rsplit(" ", 1)[0] + "."


# ------------------------------------------------------------------ is this link safe?
SHORT = {"bit.ly", "t.co", "tinyurl.com", "goo.gl", "is.gd", "ow.ly", "buff.ly", "cutt.ly", "rb.gy", "t.ly", "shorturl.at", "rebrand.ly", "tiny.cc", "s.id"}


def _domain(host):
    p = host.split(".")
    two = {"co", "com", "org", "net", "gov", "ac", "edu"}
    return ".".join(p[-3:] if len(p) > 2 and len(p[-1]) == 2 and p[-2] in two else p[-2:])


def check_link(text):
    """Looks a link up without opening it. Only the address goes out, nothing gets submitted or made public."""
    import world
    m = re.search(r"(?:https?://)?(?:[\w-]+\.)+[a-z][\w-]{1,30}(?::\d+)?(?:[/?#]\S*)?|https?://[\d.]+\S*", text or "", re.I)
    if not m:
        return {"error": "There's no web address in there."}
    url = m.group(0) if "://" in m.group(0) else "https://" + m.group(0)
    hops = [url]
    while (urlparse(url).hostname or "").lower() in SHORT and len(hops) < 5:
        try:
            to = web.request("HEAD", url, follow_redirects=False, timeout=8).headers.get("location")
        except Exception:
            break
        if not to:
            break
        url = urljoin(url, to)
        hops.append(url)
    host = (urlparse(url).hostname or "").lower()
    dom, facts, bad, warn = _domain(host), [], [], []
    if len(hops) > 1:
        facts.append(["Really goes to", host])
    if re.fullmatch(r"[\d.]+", host):
        warn.append("it has a bare number instead of a name")
    if "xn--" in host:
        warn.append("the name uses look-alike letters")
    if "@" in urlparse(url).netloc:
        warn.append("the real address is hidden behind an @")
    if url.startswith("http://") and "://" in m.group(0):
        facts.append(["Connection", "Not encrypted"])
    vt_key = world._key("virustotal")

    def age():
        d = web.get(f"https://rdap.org/domain/{dom}", timeout=12)
        t = next((e["eventDate"] for e in d.json().get("events") or [] if e.get("eventAction") == "registration"), None) if d.status_code == 200 else None
        return (datetime.now(timezone.utc) - datetime.fromisoformat(t.replace("Z", "+00:00"))).days if t else None

    def vt(path):
        r = web.get("https://www.virustotal.com/api/v3/" + path, headers={"x-apikey": vt_key}, timeout=15)
        if r.status_code in (401, 403):
            return "key"
        return r.json()["data"]["attributes"].get("last_analysis_stats") if r.status_code == 200 else None

    def scan():
        d = web.get("https://urlscan.io/api/v1/search/", params={"q": f"page.domain:{host}", "size": 20}, timeout=15).json()
        return d.get("total", 0), sum(1 for x in d.get("results") or [] if ((x.get("verdicts") or {}).get("malicious")))
    with ThreadPoolExecutor(4) as ex:
        jobs = {"age": ex.submit(age), "scan": ex.submit(scan)}
        if vt_key:
            jobs["url"] = ex.submit(vt, "urls/" + base64.urlsafe_b64encode(url.encode()).decode().rstrip("="))
            jobs["dom"] = ex.submit(vt, "domains/" + dom)
        got = {}
        for k, j in jobs.items():
            try:
                got[k] = j.result(25)
            except Exception as e:
                print(f"[link] {k}: {str(e)[:80]}")
    a = got.get("age")
    if a is not None:
        facts.append(["Site exists for", f"{a} days" if a < 90 else f"{a // 30} months" if a < 700 else f"{a // 365} years"])
        if a < 45:
            warn.append(f"the site is only {a} days old")
    if "key" in (got.get("url"), got.get("dom")):
        facts.append(["VirusTotal", "Refuses the key"])
    else:
        for k, n in (("url", "this link"), ("dom", "the site")):
            s = got.get(k)
            if s:
                b, w = s.get("malicious", 0), s.get("suspicious", 0)
                facts.append([f"VirusTotal, {n}", f"{b} of {sum(s.values())} say it's bad" if b else "Nobody says it's bad"])
                if b >= 3:
                    bad.append(f"{b} virus scanners flag {n}")
                elif b or w:
                    warn.append(f"{b + w} virus scanner{'s' if b + w > 1 else ''} flag{'' if b + w > 1 else 's'} {n}")
    if got.get("scan"):
        n, b = got["scan"]
        facts.append(["urlscan.io", f"Scanned {n:,} times" if n else "Never scanned"])
        if b:
            warn.append("urlscan has seen it doing bad things")
    if not vt_key:
        facts.append(["VirusTotal", "No key yet, add a free one with Keys.bat"])
    known = any(got.get(k) not in (None, "key") for k in got)
    v = "bad" if bad else "warn" if warn else "ok" if known else "unknown"
    why = " and ".join((bad + warn)[:2])
    say = {"bad": f"Don't open {host}: {why}.", "warn": f"Careful with {host}: {why}.", "ok": f"I found nothing bad about {host}. That's no guarantee, so still use your head.",
           "unknown": f"I couldn't check {host} right now."}[v]
    return {"verdict": v, "say": say, "host": host, "url": url[:300], "facts": facts}


def clipboard():
    import subprocess
    return subprocess.run(["powershell", "-NoProfile", "-Command", "Get-Clipboard -Raw"], capture_output=True, text=True, timeout=10,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()[:3000]


# ------------------------------------------------------------------ disaster watch
KIND = {"TC": "Tropical storm", "FL": "Flood", "VO": "Volcano", "WF": "Wildfire", "DR": "Drought", "TS": "Tsunami", "EQ": "Earthquake"}
_seen, _next, _first = set(), 0.0, True


def disasters():
    r = web.get("https://www.gdacs.org/xml/rss.xml")
    r.raise_for_status()
    x = r.text
    out = []
    for it in x.split("<item>")[1:]:
        g = lambda t: (re.search(rf"<{t}(?:\s[^>]*)?>(?:<!\[CDATA\[)?(.*?)(?:\]\]>)?</{t}>", it, re.S) or [0, ""])[1].strip()  # noqa: E731, B023
        lvl, kind, la, lo = g("gdacs:alertlevel"), g("gdacs:eventtype"), g("geo:lat"), g("geo:long")
        if lvl in ("Orange", "Red") and la and lo and g("gdacs:iscurrent") != "false":
            import html
            out.append({"id": f"{kind}{g('gdacs:eventid')}{lvl}", "red": lvl == "Red", "kind": kind, "name": KIND.get(kind, "Disaster"), "title": html.unescape(g("title"))[:160], "country": html.unescape(g("gdacs:country")),
                        "lat": float(la), "lon": float(lo)})
    return out


def watch(conf, alert):
    """Called every few seconds by the app; asks the outside world every 15 minutes."""
    global _next, _first
    now = time.time()
    if now < _next:
        return
    _next = now + 900
    if conf.get("alert_disasters"):
        try:
            for d in disasters():
                if d["id"] in _seen:
                    continue
                _seen.add(d["id"])
                if not _first and d["kind"] != "EQ":        # earthquakes have their own alert
                    alert("disaster", f"{d['name']}{', ' + d['country'] if d['country'] else ''}", d["title"], f"Red alert. {d['name']} in {d['country'] or 'the world'}." if d["red"] else "",
                          "red" if d["red"] else "", {"name": d["name"], "sub": d["country"], "lat": d["lat"], "lon": d["lon"], "zoom": 5})
            _first = False
        except Exception as e:
            print("[app] disasters:", str(e)[:100])
    if conf.get("alert_launches"):
        for x in launches()["items"]:
            left = x["t"] - now
            if x["exact"] and 0 < left < 1300 and "L" + x["id"] not in _seen:
                _seen.add("L" + x["id"])
                alert("launch", f"Rocket launch in {max(1, round(left / 60))} minutes", f"{x['name']}, {x['place']}", "", "", {"name": x["rocket"] or x["name"], "sub": x["pad"], "lat": x["lat"], "lon": x["lon"], "zoom": 12})


# ------------------------------------------------------------------ routes under /world (GET)
def get(h, act, q):
    import world
    try:
        if act == "rain":
            return h._json(world.cached("rain", 120, rain))
        if act == "mil":
            return h._json(world.cached("mil", 15, military))
        if act == "launches":
            return h._json(world.cached("launches", 300, launches))
        if act == "situation":
            import globe
            return h._json(world.cached("situation", 45, globe.situation))
        if act == "zones":
            import globe
            return h._json({"items": globe.zones()})
        if act == "air":
            return h._json(world.cached("air", 3600, air))
        if act == "camage":
            return h._json(cam_ages())
        if act == "geo":
            return h._json({"place": world.geocode(q.get("q", "")[:120])})
        if act == "wiki":
            return h._json(wiki(q.get("q", "")) or {"error": "Wikipedia has nothing on that."})
        if act == "link":
            return h._json(check_link(q.get("q", "")[:3000]))
        if act == "still":
            return still(h, q.get("u", ""))
        if act == "hls":
            return hls(h, q.get("u", ""))
    except Exception as e:
        print(f"[world] {act}: {str(e)[:120]}")
        return h._json({"error": "That source isn't answering right now.", "items": []}, 200)
    return h._json({"error": "unknown"}, 404)
