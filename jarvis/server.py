"""The two doors of Jarvis: Control for this PC only (the app, the widget) and Phone for your phone on the same wifi, with a PIN."""
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import desktop

BASE = Path(__file__).resolve().parent.parent
PORT = 8766
A = None                      # the Assistant
LAST = dict                   # the last thing said, from the Hub


class Control(BaseHTTPRequestHandler):
    """Tiny local control API for the widget: /toggle /mode/normal /mode/wild /ping /quit"""

    def _ok(self, body="ok"):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def _own(self) -> bool:
        """Only this PC's own pages and tools (the app, the widget, curl). A website in a browser sends one of these
        headers along, so it can't press Jarvis' buttons through his local port."""
        ok = (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
        origin = self.headers.get("Origin")
        return (self.headers.get("Host", ok[0]) in ok and self.headers.get("Sec-Fetch-Site", "none") in ("none", "same-origin")
                and (origin is None or origin.removeprefix("http://") in ok))

    def do_POST(self):
        p = self.path.split("?")[0]
        kind = self.headers.get("Content-Type") or ""
        if self._own() and p == "/app/song-file" and kind == "application/octet-stream":
            import appapi
            return appapi.song_file(self)
        if self._own() and p == "/app/search-image" and kind == "application/octet-stream":
            import appapi
            return appapi.search_image(self)
        if not self._own() or not kind.startswith("application/json"):
            return self._json({"error": "not allowed"}, 403)
        if p.startswith("/app/"):
            import appapi
            return appapi.post(self, p)
        if p.startswith("/world/"):
            import more
            try:
                return more.post(self, p)
            except (ValueError, TypeError, KeyError) as e:
                return self._json({"error": str(e)[:100]}, 400)
        return self._json({"error": "unknown"}, 404)

    def do_GET(self):
        p = self.path.split("?")[0]
        if not self._own():
            return self._json({"error": "not allowed"}, 403)
        if p == "/toggle":
            threading.Thread(target=A.toggle, daemon=True).start()
        elif p.startswith("/say"):
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(self.path).query).get("text", [""])[0]
            threading.Thread(target=A.submit_text, args=(q,), daemon=True).start()
        elif p.startswith("/mode/"):
            m = p.rsplit("/", 1)[-1]
            if m in ("normal", "wild"):
                def _sw():
                    with A.lock:
                        gen, ev = A.gen, A.cancel
                    A.switch_mode(m, gen, ev)
                    A.set_state("idle")
                threading.Thread(target=_sw, daemon=True).start()
        elif p == "/mission":
            return self._file(BASE / "jarvis" / "ui" / "mission.html")
        elif p == "/app" or p.startswith("/app/"):
            import appapi
            return appapi.serve(self, p, LAST())
        elif p == "/world" or p.startswith("/world/"):
            import world
            return world.serve(self, p, A, LAST())
        elif p == "/office":
            return self._file(BASE / "jarvis" / "ui" / "office.html")
        elif p == "/office/layout.json":
            return self._file(BASE / "jarvis" / "ui" / "office" / "layout.json", "application/json")
        elif p.startswith("/office/") and re.fullmatch(r"/office/[\w.-]+\.png", p):
            return self._file(BASE / "jarvis" / "ui" / "office" / p.rsplit("/", 1)[1], "image/png")
        elif p.startswith("/api/"):
            from urllib.parse import parse_qs, urlparse
            import builder
            import mission
            q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            act = p[5:]
            if act == "stop":
                mission.stop()
                return self._json({"ok": True})
            if act == "projects":
                return self._json({"projects": builder.projects()})
            if act == "open":
                return self._json({"ok": True, "project": builder.open_project(q.get("name", ""), q.get("what", "folder"))})
            if act == "retest":
                return self._json({"ok": True, "project": builder.retest(q.get("name", ""), A)})
            if act == "mode":
                import modes
                try:
                    d = modes.set_mode(q.get("which", ""), q.get("set", "toggle")) if q.get("which") else modes.all_modes()
                except ValueError:
                    return self._json({"error": "bad mode"}, 400)
                return self._json(d)
            if act == "say":
                t = q.get("text", "")[:400]
                if t.strip():
                    threading.Thread(target=A.submit_text, args=(t,), daemon=True).start()
                return self._json({"ok": True})
            return self._json({"error": "unknown"}, 404)
        elif p == "/usage":
            import mission
            mission.groq = getattr(A, "groq", None)
            return self._json(mission.usage())
        elif p == "/events":
            import json as _j
            from urllib.parse import parse_qs, urlparse
            import mission
            n = int((parse_qs(urlparse(self.path).query).get("since", ["0"])[0]) or 0)
            return self._json(mission.since(n))
        elif p == "/quit":
            self._ok("bye")
            try:  # never leave a Claude Code build running in the background (it keeps using the plan)
                import mission
                mission.kill_children()
            except Exception:
                pass
            desktop.status("off", "")
            import os
            threading.Timer(0.3, lambda: os._exit(0)).start()
            return
        self._ok(A.state)

    def _file(self, path, ctype="text/html; charset=utf-8"):
        try:
            data = Path(path).read_bytes()
        except OSError:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        import json as _j
        body = _j.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class Phone(Control):
    """Phone remote on the home wifi (port 8767). Every request needs the PIN from phone.json."""

    def _authed(self):
        from urllib.parse import parse_qs, urlparse
        k = parse_qs(urlparse(self.path).query).get("k", [""])[0]
        import hmac
        return bool(PHONE_PIN) and hmac.compare_digest(k, PHONE_PIN)

    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/", "/phone"):
            return self._file(BASE / "jarvis" / "ui" / "phone.html")
        if not self._authed():
            return self._json({"error": "pin"}, 403)
        if p == "/status":
            return self._json({"state": A.state, **LAST()})
        if p == "/cmd":
            return self.do_POST()
        self._json({"error": "unknown"}, 404)

    def do_POST(self):
        if not self._authed():
            return self._json({"error": "pin"}, 403)
        from urllib.parse import parse_qs, urlparse
        q = parse_qs(urlparse(self.path).query).get("text", [""])[0][:300]
        if q.strip():
            print(f"[phone] {q!r}")
            threading.Thread(target=A.submit_text, args=(q,), daemon=True).start()
        self._json({"ok": True})


PHONE_PIN = ""


def start_phone(cfg):
    """Phone remote: http://<pc-ip>:8767/?k=<pin>. PIN is made once and kept in phone.json."""
    global PHONE_PIN
    import json as _j
    import secrets
    import socket
    pc = cfg.get("phone", {}) or {}
    if pc.get("enabled", True) is False:
        return
    f = BASE / "phone.json"
    try:
        PHONE_PIN = _j.loads(f.read_text(encoding="utf-8")).get("pin", "")
    except Exception:
        PHONE_PIN = ""
    if not PHONE_PIN:
        PHONE_PIN = secrets.token_urlsafe(8)
    ip = "?"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
    except Exception:
        pass
    url = f"http://{ip}:{pc.get('port', 8767)}/?k={PHONE_PIN}"
    try:
        f.write_text(_j.dumps({"pin": PHONE_PIN, "url": url}, indent=2), encoding="utf-8")
        (BASE / "Phone-link.txt").write_text(
            "Open this link on your phone (same Wi-Fi) and add it to your home screen:\n\n" + url +
            "\n\nDon't share this link: whoever has it can control Jarvis.\n", encoding="utf-8")
        srv = ThreadingHTTPServer(("0.0.0.0", int(pc.get("port", 8767))), Phone)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(f"[jarvis] Phone remote on port {pc.get('port', 8767)} (link in Phone-link.txt)")
    except Exception as e:
        print("[jarvis] Phone remote failed:", e)


def start(assistant, last, port, cfg):
    global A, LAST, PORT
    A, LAST, PORT = assistant, last, port
    srv = ThreadingHTTPServer(("127.0.0.1", port), Control)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    start_phone(cfg)
    import remote
    remote.start()
