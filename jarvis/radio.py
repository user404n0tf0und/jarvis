"""World radio. Stations send all sorts of things a browser can't play by itself: playlist files, streams that refuse other
websites, expired certificates. So Jarvis fetches the stream and hands it to his own page. He also remembers which stations are
off the air, so those disappear from the globe for a while.
"""
import hashlib
import hmac
import ipaddress
import json
import re
import secrets
import socket
import threading
import time
from concurrent.futures import ThreadPoolExecutor, wait
from pathlib import Path
from urllib.parse import quote, urljoin

import httpx

FILE = Path(__file__).resolve().parent.parent / "cache" / "world-radio.json"
GOOD, BAD = 3 * 86400, 2 * 86400
KEY = secrets.token_bytes(16)
LISTS = ("mpegurl", "scpls", "pls+xml", "x-pls")
_lock = threading.Lock()
_state = None                 # id -> [1 or 0, when]
_pool = ThreadPoolExecutor(12, thread_name_prefix="radio")
_ports = {}


def _public(request):
    """A station (or a redirect of one) must never lead to something inside this house."""
    host = request.url.host
    if request.url.scheme not in ("http", "https"):
        raise ValueError("not a web address")
    if _ports.get(host, 0) > time.time():
        return
    for a in {x[4][0] for x in socket.getaddrinfo(host, None)}:
        if not ipaddress.ip_address(a.split("%")[0]).is_global:
            raise ValueError("not a public address")
    _ports[host] = time.time() + 300


def _client():
    # certificates are not checked: nothing private is sent, and many small stations let theirs expire
    return httpx.Client(timeout=httpx.Timeout(8.0, connect=5.0), follow_redirects=True, verify=False, max_redirects=6, event_hooks={"request": [_public]},
                        headers={"User-Agent": "Mozilla/5.0 (compatible; JarvisRadio/1.0)", "Accept": "*/*", "Accept-Encoding": "identity"},
                        limits=httpx.Limits(max_connections=60, max_keepalive_connections=4))


web = _client()


class Dead(Exception):
    pass


class OldServer(Exception):
    """An old Shoutcast server that answers 'ICY 200 OK'. Only the browser itself can play that."""


def _is_list(url, kind, head):
    return any(x in kind for x in LISTS) or head.lstrip()[:10].lower().startswith((b"#extm3u", b"[playlist]")) \
        or (re.search(r"\.(m3u8?|pls)(?:\?|$)", url, re.I) and not kind.startswith(("audio/mp", "audio/aac", "audio/ogg")))


def open_stream(url, depth=0):
    """(response, first bytes, content type) of something that plays, or (None, playlist text, address) for HLS."""
    try:
        r = web.send(web.build_request("GET", url), stream=True)
    except httpx.RemoteProtocolError as e:
        if "ICY" in str(e):
            raise OldServer from None
        raise Dead("broken answer") from None
    except (httpx.HTTPError, ValueError, OSError) as e:
        raise Dead(type(e).__name__ if not str(e) else str(e)[:80]) from None
    keep = False
    try:
        if r.status_code != 200:
            raise Dead(f"error {r.status_code}")
        kind, it, head = (r.headers.get("content-type") or "").lower().split(";")[0].strip(), r.iter_bytes(), b""
        try:
            while len(head) < 2048:
                head += next(it)
        except StopIteration:
            pass
        except httpx.HTTPError:
            raise Dead("no sound came in") from None
        if _is_list(str(r.url), kind, head):
            try:
                while len(head) < 200_000:
                    head += next(it)
            except (StopIteration, httpx.HTTPError):
                pass
            text = head.decode("utf-8", "replace")
            if "#EXT-X-" in text:
                return None, text, str(r.url)
            m = re.search(r"^\s*(?:File\d+\s*=\s*)?(https?://\S+)", text, re.M | re.I)
            if not m or depth > 2:
                raise Dead("empty playlist")
            return open_stream(m.group(1), depth + 1)
        if not head:
            raise Dead("no sound came in")
        sound = kind.startswith("audio/") or kind in ("application/ogg", "video/mp4", "video/mp2t") or \
            (kind in ("", "application/octet-stream", "binary/octet-stream") and (b"\xff\xfb" in head or b"\xff\xf1" in head or b"\xff\xf9" in head or head[:4] == b"OggS" or head[:3] == b"ID3"))
        if not sound:
            raise Dead(f"no sound but {kind or 'nothing'}")
        keep = True
        r.tail = it
        return r, head, {"audio/aacp": "audio/aac", "audio/x-aac": "audio/aac", "audio/mp3": "audio/mpeg", "audio/x-mpeg": "audio/mpeg"}.get(kind, kind if "/" in kind and "octet" not in kind else "audio/mpeg")
    finally:
        if not keep:
            r.close()


# ------------------------------------------------------------------ which stations work
def _all():
    global _state
    if _state is None:
        try:
            _state = json.loads(FILE.read_text(encoding="utf-8"))
        except Exception:
            _state = {}
    return _state


def known(sid):
    """1 works, 2 works and is HLS, 0 is off the air, None = not tried lately."""
    s = _all().get(sid)
    return s[0] if s and time.time() - s[1] < (GOOD if s[0] else BAD) else None


def mark(marks: dict):
    with _lock:
        d = _all()
        now = round(time.time())
        d.update({k: [int(v), now] for k, v in marks.items()})
        for k in [k for k, v in d.items() if now - v[1] > GOOD]:
            del d[k]
        try:
            FILE.parent.mkdir(exist_ok=True)
            tmp = FILE.with_suffix(".tmp")
            tmp.write_text(json.dumps(d), encoding="utf-8")
            tmp.replace(FILE)
        except OSError as e:
            print("[radio]", e)


def _probe(s):
    try:
        r, *_ = open_stream(s["url"])
        if r is not None:
            r.close()
        return (2 if r is None else 1), ""
    except OldServer:
        return 1, "old server"
    except Dead as e:
        return 0, str(e)
    except Exception as e:
        return 0, type(e).__name__


def check(rows, budget=8.0):
    """Try the stations nobody tried lately, all at once. Returns {id: works} for everything that is known afterwards."""
    todo = [s for s in rows if known(s["id"]) is None]
    if todo:
        jobs = {_pool.submit(_probe, s): s for s in todo}
        done, late = wait(jobs, timeout=budget)
        for j in late:
            j.cancel()
        got = {jobs[j]["id"]: j.result() for j in done}
        # everything failing at once says more about this connection than about the stations
        if got and (any(ok for ok, _ in got.values()) or len(got) < 5):
            mark({k: ok for k, (ok, _) in got.items()})
            off = [(jobs[j]["name"], j.result()[1]) for j in done if not j.result()[0]]
            if off:
                print(f"[radio] {len(got) - len(off)} of {len(got)} work. Off: " + "; ".join(f"{n[:28]} ({w})" for n, w in off[:8]))
        elif got:
            print(f"[radio] none of {len(got)} stations answered, so probably the connection")
    return {s["id"]: k for s in rows if (k := known(s["id"])) is not None}


# ------------------------------------------------------------------ handing the sound to the page
def _sign(u):
    return hmac.new(KEY, u.encode(), hashlib.sha256).hexdigest()[:24]


def _own(u):
    return f"/world/radio/part?u={quote(u, safe='')}&k={_sign(u)}"


def _rewrite(text, base):
    out = []
    for line in text.splitlines():
        t = line.strip()
        if t and not t.startswith("#"):
            t = _own(urljoin(base, t))
        elif 'URI="' in t:
            t = re.sub(r'URI="([^"]+)"', lambda m: f'URI="{_own(urljoin(base, m.group(1)))}"', t)
        out.append(t)
    return "\n".join(out).encode()


def _head(h, kind, code=200, size=None):
    h.send_response(code)
    h.send_header("Content-Type", kind)
    h.send_header("Cache-Control", "no-store")
    h.send_header("X-Content-Type-Options", "nosniff")
    if size is not None:
        h.send_header("Content-Length", str(size))
    h.end_headers()


def play(h, s):
    if not s:
        return h._json({"error": "unknown station"}, 404)
    try:
        r, head, kind = open_stream(s["url"])
    except OldServer:
        return h._json({"error": "direct"}, 502)
    except Dead as e:
        print(f"[radio] {s['name'][:40]}: {e}")
        mark({s["id"]: False})
        return h._json({"error": str(e)}, 502)
    mark({s["id"]: 2 if r is None else 1})
    if r is None:
        body = _rewrite(head, kind)
        _head(h, "application/vnd.apple.mpegurl", size=len(body))
        return h.wfile.write(body)
    h.close_connection = True
    try:
        _head(h, kind)
        h.wfile.write(head)
        for b in r.tail:
            h.wfile.write(b)
    except (OSError, httpx.HTTPError):
        pass                      # the listener or the station hung up
    finally:
        r.close()
    return None


def part(h, u, k):
    """A piece of an HLS stream. Only addresses Jarvis put in a playlist himself."""
    if not hmac.compare_digest(k, _sign(u)):
        return h._json({"error": "not allowed"}, 403)
    try:
        r = web.get(u)
        r.raise_for_status()
    except (httpx.HTTPError, ValueError, OSError):
        return h._json({"error": "gone"}, 502)
    body, kind = r.content, (r.headers.get("content-type") or "application/octet-stream").split(";")[0]
    if body.lstrip()[:7] == b"#EXTM3U":
        body, kind = _rewrite(body.decode("utf-8", "replace"), str(r.url)), "application/vnd.apple.mpegurl"
    try:
        _head(h, kind, size=len(body))
        h.wfile.write(body)
    except OSError:
        pass
    return None
