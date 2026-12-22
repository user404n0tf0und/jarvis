"""The JARVIS app window: one native Windows window (WebView2), a tray icon and the mini reactor.

Runs next to main.py (the assistant). Start it with the JARVIS shortcut. Starting it twice just brings the first one forward.
  app.py [home|world|mission|...]   open on a screen
  app.py --tray                     start hidden in the tray (used by "start with Windows")
"""
import ctypes
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
CACHE = BASE / "cache"
URL = "http://127.0.0.1:8766"
CONTROL_PORT = 8768
STATE = CACHE / "app-window.json"
ICON = BASE / "jarvis" / "ui" / "app" / "jarvis.ico"
SPLASH = """<body style="margin:0;height:100vh;display:grid;place-items:center;background:#02070d;color:#dff8ff;font:300 44px Bahnschrift,'Segoe UI'">
<div style="text-align:center;text-shadow:0 0 40px #5fe1ff">J.A.R.V.I.S.<p style="font-size:15px;color:#86b4c6;text-shadow:none">Starting</p></div></body>"""

if sys.stdout is None or "pythonw" in sys.executable.lower():
    (BASE / "logs").mkdir(exist_ok=True)
    sys.stdout = sys.stderr = open(BASE / "logs" / "app.log", "a", encoding="utf-8", buffering=1)


def up() -> bool:
    try:
        with urllib.request.urlopen(URL + "/ping", timeout=1.5) as r:
            return r.status == 200
    except Exception:
        return False


def start_server():
    if not up():
        w = Path(sys.executable).with_name("pythonw.exe")
        subprocess.Popen([str(w if w.exists() else sys.executable), str(BASE / "jarvis" / "main.py")], cwd=str(BASE))


def token() -> str:
    CACHE.mkdir(exist_ok=True)
    f = CACHE / "app.token"
    if not f.exists():
        f.write_text(secrets.token_urlsafe(24), encoding="utf-8")
    return f.read_text(encoding="utf-8").strip()


def tell(msg: dict) -> bool:
    """Send a command to an app that is already running."""
    try:
        with socket.create_connection(("127.0.0.1", CONTROL_PORT), timeout=1) as s:
            s.sendall((json.dumps({**msg, "token": token()}) + "\n").encode())
            s.settimeout(3)
            return s.recv(16).startswith(b"ok")
    except OSError:
        return False


class Api:
    """The only thing the page may call directly: turning Jarvis on when he is off (his own server can't do that)."""

    def start_jarvis(self):
        start_server()


class App:
    def __init__(self, webview, screen, tray_only):
        self.wv, self.screen, self.tray_only = webview, screen, tray_only
        self.quitting, self.mini, self.icon, self.maxed = False, None, None, False
        try:
            st = json.loads(STATE.read_text(encoding="utf-8"))
        except Exception:
            st = {}
        scr = webview.screens
        x, y, w, h = (st.get(k) for k in "xywh")
        if not (w and h and any(s.x - 50 <= x < s.x + s.width - 100 and s.y - 50 <= y < s.y + s.height - 100 for s in scr)):
            s = scr[1] if len(scr) > 1 else scr[0]      # first time: the second monitor
            w, h = min(1600, s.width - 80), min(920, s.height - 100)
            x, y, st = s.x + (s.width - w) // 2, s.y + (s.height - h) // 2, {"max": len(scr) > 1}
        self.maxed = bool(st.get("max"))
        self.win = webview.create_window("JARVIS", html=SPLASH, js_api=Api(), x=int(x), y=int(y), width=int(w), height=int(h), min_size=(980, 620),
                                         background_color="#02070D", maximized=self.maxed and not tray_only, hidden=tray_only, text_select=True)
        self.win.events.closing += self.on_closing
        self.win.events.maximized += lambda: setattr(self, "maxed", True)
        self.win.events.restored += lambda: setattr(self, "maxed", False)
        self.win.events.shown += self.dark_frame

    def dark_frame(self):
        """Title bar in the app's own colour (Windows 11)."""
        try:
            hwnd = self.win.native.Handle.ToInt32()
            for attr, val in ((20, 1), (35, 0x0D0702), (36, 0xFFE15F), (34, 0x40301A)):
                v = ctypes.c_int(val)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attr, ctypes.byref(v), 4)
        except Exception as e:
            print("[app] frame:", e)

    def save(self):
        try:
            d = {"max": self.maxed}
            if self.maxed or self.win.x < -30000:      # minimised or maximised: keep the last normal size
                try:
                    d = {**json.loads(STATE.read_text(encoding="utf-8")), **d}
                except Exception:
                    d.update(x=self.win.x + 60, y=self.win.y + 60, w=1400, h=860)
            else:
                d.update(x=self.win.x, y=self.win.y, w=self.win.width, h=self.win.height)
            STATE.write_text(json.dumps(d), encoding="utf-8")
        except Exception as e:
            print("[app] save:", e)

    def on_closing(self):
        """The X hides to the tray, so Jarvis stays one click away. Quit is in the tray menu."""
        self.save()
        if self.quitting:
            return True
        threading.Thread(target=self.win.hide, daemon=True).start()
        return False

    def show(self, screen=""):
        if self.mini:
            self.mini.hide()
        self.win.show()
        try:
            hwnd, big = self.win.native.Handle.ToInt32(), self.maxed
            if ctypes.windll.user32.IsIconic(hwnd):
                self.win.restore()
                if big:
                    self.win.maximize()
            ctypes.windll.user32.SetForegroundWindow(hwnd)
        except Exception:
            pass

    def go_mini(self):
        self.save()
        if self.mini is None:
            s = self.wv.screens[0]
            self.mini = self.wv.create_window("JARVIS mini", URL + "/app/mini", x=s.x + s.width - 230, y=s.y + s.height - 290, width=200, height=220,
                                              min_size=(120, 120), frameless=True, easy_drag=True, on_top=True, resizable=False,
                                              background_color="#02070D", focus=False)
        else:
            self.mini.show()
        self.win.hide()

    def restart(self):
        def go():
            try:
                urllib.request.urlopen(URL + "/quit", timeout=3).read()
            except Exception:
                pass
            for _ in range(20):
                time.sleep(0.3)
                if not up():
                    break
            start_server()
        threading.Thread(target=go, daemon=True).start()

    def notify(self, title, text):
        """A normal Windows notification, so it also shows up when the window is closed."""
        try:
            if self.icon:
                self.icon.notify(text, title)
        except Exception as e:
            print("[app] notification:", e)

    def quit(self, stop_jarvis=False):
        self.quitting = True
        if stop_jarvis:
            try:
                urllib.request.urlopen(URL + "/quit", timeout=3).read()
            except Exception:
                pass
        if self.icon:
            self.icon.stop()
        if self.mini:
            self.mini.destroy()
        self.win.destroy()

    def do(self, m: dict):
        d = m.get("do")
        fn = {"show": lambda: self.show(), "full": lambda: self.show(), "mini": self.go_mini, "hide": lambda: (self.save(), self.win.hide()),
              "fullscreen": self.win.toggle_fullscreen, "restart": self.restart, "quit": self.quit,
              "notify": lambda: self.notify(str(m.get("title", ""))[:60], str(m.get("text", ""))[:200])}.get(d)
        if fn:
            threading.Thread(target=fn, daemon=True).start()
        return d == "ping" or fn is not None

    def listen(self, srv):
        tok = token()
        while not self.quitting:
            try:
                c, _ = srv.accept()
                with c:
                    c.settimeout(2)
                    try:
                        m = json.loads(c.makefile("rb").readline(4000))
                        ok = isinstance(m, dict) and secrets.compare_digest(str(m.get("token", "")), tok) and self.do(m)
                    except Exception:
                        ok = False
                    c.sendall(b"ok" if ok else b"no")
            except OSError:
                if self.quitting:
                    return

    def tray(self):
        try:
            import pystray
            from PIL import Image
            I = pystray.MenuItem  # noqa: E741
            get = lambda path: threading.Thread(target=lambda: _get(path), daemon=True).start()  # noqa: E731
            self.icon = pystray.Icon("jarvis", Image.open(ICON), "JARVIS", pystray.Menu(
                I("Open", lambda: self.show(), default=True), I("Talk", lambda: get("/toggle")), I("Mini mode", lambda: self.go_mini()),
                pystray.Menu.SEPARATOR, I("Restart Jarvis", lambda: self.restart()), I("Close the app, keep listening", lambda: self.quit()),
                I("Turn everything off", lambda: self.quit(True))))
            self.icon.run()
        except Exception as e:
            print("[app] tray:", e)

    def ready(self):
        """Runs once the window loop is up."""
        start_server()
        for _ in range(240):
            if up():
                break
            time.sleep(0.25)
        self.win.load_url(f"{URL}/app#{self.screen}")


def _get(path):
    try:
        urllib.request.urlopen(URL + path, timeout=3).read()
    except Exception:
        pass


def main():
    args = sys.argv[1:]
    screen = next((a for a in args if a.isalpha()), "home")
    if tell({"do": "show", "screen": screen}):
        return
    try:
        import webview
    except ImportError:
        ctypes.windll.user32.MessageBoxW(0, "The app window is not installed. Run Repair.bat in the Jarvis folder, then start JARVIS again.", "JARVIS", 0x40)
        return
    srv = socket.socket()
    try:
        srv.bind(("127.0.0.1", CONTROL_PORT))
        srv.listen(8)
    except OSError:
        print("[app] control port is taken, another app is running")
        return
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Jarvis.App")
    except Exception:
        pass
    # radio and video may start by voice, without a click first
    os.environ["WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS"] = "--autoplay-policy=no-user-gesture-required"
    app = App(webview, screen, "--tray" in args)
    threading.Thread(target=app.listen, args=(srv,), daemon=True).start()
    threading.Thread(target=app.tray, daemon=True).start()
    webview.start(app.ready, private_mode=False, storage_path=str(CACHE / "app-profile"), icon=str(ICON))
    app.quitting = True
    os._exit(0)


if __name__ == "__main__":
    main()
