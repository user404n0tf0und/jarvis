"""Jarvis on your phone, anywhere: the phone page on your own domain, through a Cloudflare tunnel with Cloudflare Access (a login) in front.

Off until Remote-Access.bat made remote.json. This door listens on 127.0.0.1 only, so just the tunnel on this PC can knock, and it doesn't trust the tunnel:
every request must carry the login pass that Cloudflare signed for this address and for your e-mail. No valid pass, no page and no command. So when
somebody turns Access off by mistake, everything stops working instead of standing open.
"""
import base64
import json
import re
import threading
import time
from http.server import ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

import server

FILE = server.BASE / "remote.json"          # {"host": "jarvis.example.com", "team": "example", "aud": "64 hex", "email": "you@example.com"}
PORT = 8769
conf = {}
# what a button on a widget may start with one tap. Nothing here can break something or needs a yes
QUICK = {"pause": "pause", "next": "next song", "music": "play mf doom on spotify", "lights_on": "lights on", "lights_off": "lights off", "lights_red": "lights red",
         "mute": "mute discord", "game": "game time", "minimize": "minimize everything", "news": "what happened in the world today", "sitrep": "situation report"}
_keys, _asked, _lock = {}, 0.0, threading.Lock()


def load():
    """The settings, or {} when one of them is missing or strange."""
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if valid(d) else {}
    except (OSError, ValueError):
        return {}


def valid(d) -> bool:
    rx = {"host": r"(?:[a-z0-9-]+\.)+[a-z]{2,}", "team": r"[a-z0-9-]+", "aud": r"[0-9a-f]{64}", "email": r"[^@\s]+@[^@\s]+\.[^@\s]+"}
    return isinstance(d, dict) and all(isinstance(d.get(k), str) and re.fullmatch(r, d[k]) for k, r in rx.items())


def _b64(s: str) -> bytes:
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _key(kid: str):
    """Cloudflare's public key with this name. They change every few weeks, so an unknown name means: ask again, once a minute at most."""
    global _asked
    with _lock:
        if kid not in _keys and time.time() - _asked > 60 or time.time() - _asked > 6 * 3600:
            _asked = time.time()
            import httpx
            from cryptography.hazmat.primitives.asymmetric.rsa import RSAPublicNumbers
            r = httpx.get(f"https://{conf['team']}.cloudflareaccess.com/cdn-cgi/access/certs", timeout=10)
            r.raise_for_status()
            new = {k["kid"]: RSAPublicNumbers(int.from_bytes(_b64(k["e"]), "big"), int.from_bytes(_b64(k["n"]), "big")).public_key()
                   for k in r.json()["keys"] if k.get("kty") == "RSA"}
            _keys.clear()
            _keys.update(new)
        return _keys.get(kid)


def passed(token) -> bool:
    """Is this a pass that Cloudflare signed, for this address, for you, and still good?"""
    from cryptography.exceptions import InvalidSignature
    from cryptography.hazmat.primitives.asymmetric.padding import PKCS1v15
    from cryptography.hazmat.primitives.hashes import SHA256
    try:
        head, body, sig = (token or "").split(".")
        h = json.loads(_b64(head))
        if h.get("alg") != "RS256":
            return False
        key = _key(str(h.get("kid")))
        if key is None:
            return False
        key.verify(_b64(sig), f"{head}.{body}".encode(), PKCS1v15(), SHA256())
        d, now = json.loads(_b64(body)), time.time()
        aud = d.get("aud")
        return (d.get("iss") == f"https://{conf['team']}.cloudflareaccess.com" and conf["aud"] in (aud if isinstance(aud, list) else [aud])
                and float(d["exp"]) > now and float(d.get("nbf", 0)) <= now + 60 and str(d.get("email", "")).lower() == conf["email"].lower())
    except InvalidSignature:
        return False
    except Exception as e:
        if token:
            print("[remote] can't check a login:", type(e).__name__, str(e)[:120])
        return False


class Remote(server.Control):
    def _in(self) -> bool:
        if self.headers.get("Host", "").lower() == conf["host"] and passed(self.headers.get("Cf-Access-Jwt-Assertion")):
            return True
        self._json({"error": "log in first"}, 403)
        return False

    def end_headers(self):
        self.send_header("X-Frame-Options", "DENY")             # nobody can put your buttons under theirs
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        super().end_headers()

    def do_GET(self):
        if not self._in():
            return
        p = self.path.split("?")[0]
        if p == "/status":
            return self._json({"state": server.A.state, **server.LAST()})
        if p not in ("/", "/go"):
            return self._json({"error": "unknown"}, 404)
        c = parse_qs(urlparse(self.path).query).get("c", [""])[0] if p == "/go" else ""
        c = c if c in QUICK else ""
        # "none" = opened from outside a website: a widget, a bookmark, a typed address. A link on some site only shows the page, and you press the button yourself
        go = {"id": c, "text": QUICK.get(c, ""), "now": bool(c) and self.headers.get("Sec-Fetch-Site") == "none"}
        page = (server.BASE / "jarvis" / "ui" / "phone.html").read_text(encoding="utf-8")
        data = page.replace("/*REMOTE*/null", json.dumps(go), 1).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        if not self._in():
            return
        n = int(self.headers.get("Content-Length") or 0)
        if self.path != "/cmd" or self.headers.get("Origin") != "https://" + conf["host"] or self.headers.get("Content-Type") != "application/json" or not 0 < n <= 4000:
            return self._json({"error": "not allowed"}, 403)
        try:
            text = str(json.loads(self.rfile.read(n))["text"]).strip()[:300]
        except (ValueError, KeyError, TypeError):
            return self._json({"error": "bad request"}, 400)
        if text:
            print(f"[remote] {text!r}")
            threading.Thread(target=server.A.submit_text, args=(text,), daemon=True).start()
        self._json({"ok": True})


def start(port=PORT):
    global conf
    conf = load()
    if not conf:
        if FILE.exists():
            print("[remote] remote.json isn't complete. Run Remote-Access.bat again.")
        return None
    try:
        srv = ThreadingHTTPServer(("127.0.0.1", port), Remote)
    except OSError as e:
        print("[remote] can't start:", e)
        return None
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    print(f"[remote] ready for https://{conf['host']}")
    return srv
