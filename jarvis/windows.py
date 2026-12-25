"""Windows by voice: switch, snap, move, minimise, close, two side by side, and saved layouts. Pure ctypes (Windows)."""
import ctypes
import json
import re
import threading
import time
from ctypes import wintypes
from pathlib import Path

PROC = {"claude": "claude.exe", "spotify": "spotify.exe", "discord": "discord.exe", "brave": "brave.exe",
        "browser": "brave.exe", "vs code": "code.exe", "vscode": "code.exe", "code": "code.exe",
        "steam": "steamwebhelper.exe", "verkenner": "explorer.exe", "explorer": "explorer.exe",
        "lunar": "lunar client.exe", "minecraft": "javaw.exe", "github": "githubdesktop.exe",
        "chrome": "chrome.exe", "edge": "msedge.exe", "notepad": "notepad.exe", "kladblok": "notepad.exe",
        "google chrome": "chrome.exe", "microsoft edge": "msedge.exe", "firefox": "firefox.exe", "opera": "opera.exe", "file explorer": "explorer.exe",
        "visual studio code": "code.exe", "task manager": "taskmgr.exe", "word": "winword.exe", "excel": "excel.exe", "powerpoint": "powerpnt.exe",
        "whatsapp": "whatsapp.exe", "obs": "obs64.exe", "vlc": "vlc.exe", "telegram": "telegram.exe", "terminal": "windowsterminal.exe",
        "github desktop": "githubdesktop.exe", "roblox": "robloxplayerbeta.exe", "epic games": "epicgameslauncher.exe", "counter strike": "cs2.exe", "cs2": "cs2.exe"}
BROWSERS = ("brave.exe", "chrome.exe", "msedge.exe", "firefox.exe", "opera.exe", "vivaldi.exe")
# size Jarvis gives an app when it opens it (w, h), centred on the main screen
DEFAULT_SIZE = {"claude": (600, 740)}

if hasattr(ctypes, "windll"):
    U = ctypes.windll.user32
    K = ctypes.windll.kernel32
else:  # lets the module import on Linux for tests
    U = K = None

SW_MIN, SW_MAX, SW_RESTORE = 6, 3, 9


class RECT(ctypes.Structure):
    _fields_ = [("l", ctypes.c_long), ("t", ctypes.c_long), ("r", ctypes.c_long), ("b", ctypes.c_long)]


class MONITORINFO(ctypes.Structure):
    _fields_ = [("cbSize", wintypes.DWORD), ("rcMonitor", RECT), ("rcWork", RECT), ("dwFlags", wintypes.DWORD)]


def _exe_of(hwnd):
    pid = wintypes.DWORD()
    U.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    h = K.OpenProcess(0x1000, False, pid.value)
    if not h:
        return ""
    try:
        buf = ctypes.create_unicode_buffer(512)
        n = wintypes.DWORD(512)
        if K.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(n)):
            return buf.value.rsplit("\\", 1)[-1].lower()
    finally:
        K.CloseHandle(h)
    return ""


def _title(hwnd):
    n = U.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(n + 1)
    U.GetWindowTextW(hwnd, buf, n + 1)
    return buf.value


def everything() -> list:
    """All app windows you can see, from front to back: [{hwnd, title, exe}]."""
    out = []
    if U is None:
        return out

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if not U.IsWindowVisible(hwnd) or not U.GetWindowTextLengthW(hwnd) or U.GetWindow(hwnd, 4) or U.GetWindowLongW(hwnd, -20) & 0x80:
            return True
        hid = ctypes.c_int(0)       # Store apps leave invisible windows behind
        ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 14, ctypes.byref(hid), 4)
        t = _title(hwnd)
        if not hid.value and t != "Program Manager" and not t.startswith("NOTFOUND") and "\\NOTFOUND\\" not in t:
            out.append({"hwnd": hwnd, "title": t, "exe": _exe_of(hwnd)})
        return True

    U.EnumWindows(cb, 0)
    return out


THIS = {"", "it", "this", "that", "this window", "that window", "the window", "window", "this one", "that one", "current window", "this app", "that app"}
last = {"hwnd": None, "app": ""}        # what "it" is


def is_jarvis(w) -> bool:
    return w["title"] in ("JARVIS", "JARVIS mini") and w["exe"].startswith("python")


def front():
    """The window you are working in. Jarvis' own window doesn't count."""
    if U is None:
        return None
    h, ws = U.GetForegroundWindow(), everything()
    w = next((w for w in ws if w["hwnd"] == h and not is_jarvis(w)), None)
    return w or next((w for w in ws if not is_jarvis(w) and not U.IsIconic(w["hwnd"])), None)


def _flat(s):
    return re.sub(r"[^a-z0-9]", "", (s or "").lower())


def find(app: str):
    """Main window of an app: by program, else by title. "it" is the last one we talked about, or the one in front."""
    app = re.sub(r"^(?:the|my) ", "", (app or "").lower().strip())
    if U is None:
        return None
    if app in THIS:
        if app in ("it", "that", "that one", "that window", "that app") and last["hwnd"] and U.IsWindow(last["hwnd"]):
            return last["hwnd"]
        w = front()
        return w["hwnd"] if w else None
    ws, flat = everything(), _flat(app)
    if app in ("jarvis", "yourself", "the jarvis app"):
        return next((w["hwnd"] for w in ws if is_jarvis(w)), None)
    exe = PROC.get(app)
    tests = [lambda w: exe and w["exe"] == exe, lambda w: app == "browser" and w["exe"] in BROWSERS, lambda w: _flat(w["exe"].removesuffix(".exe")) == flat,
             lambda w: len(flat) > 3 and _flat(w["exe"]).startswith(flat), lambda w: re.search(r"\b" + re.escape(app) + r"\b", w["title"].lower())]
    for ok in tests:
        for w in ws:
            if not is_jarvis(w) and ok(w):
                return w["hwnd"]
    return None


def focus(hwnd) -> bool:
    """Bring a window to the front. Windows only allows that right after a key, so tap Alt first."""
    if U.IsIconic(hwnd):
        U.ShowWindow(hwnd, SW_RESTORE)
    import inputs
    for _ in range(3):
        if U.GetForegroundWindow() == hwnd:
            return True
        # the empty key in between keeps Alt from opening a menu, which would swallow the next click
        inputs._send(inputs._k(0x12), inputs._k(0xE8), inputs._k(0xE8, flags=2), inputs._k(0x12, flags=2))
        U.SetForegroundWindow(hwnd)
        time.sleep(.12)
    return U.GetForegroundWindow() == hwnd


def _monitors():
    mons = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(RECT), wintypes.LPARAM)
    def cb(hmon, hdc, rc, _):
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        U.GetMonitorInfoW(hmon, ctypes.byref(mi))
        w = mi.rcWork
        mons.append({"h": hmon, "x": w.l, "y": w.t, "w": w.r - w.l, "h_": w.b - w.t, "primary": bool(mi.dwFlags & 1),
                     "full": (mi.rcMonitor.l, mi.rcMonitor.t, mi.rcMonitor.r - mi.rcMonitor.l, mi.rcMonitor.b - mi.rcMonitor.t)})
        return True

    U.EnumDisplayMonitors(0, 0, cb, 0)
    mons.sort(key=lambda m: (not m["primary"], m["x"]))
    return mons


def _monitor_of(hwnd, mons):
    hm = U.MonitorFromWindow(hwnd, 2)
    for i, m in enumerate(mons):
        if m["h"] == hm:
            return i
    return 0


def screen_of(hwnd=None) -> tuple:
    """(x, y, width, height) of the screen this window is on, or of the main one."""
    mons = _monitors()
    return mons[_monitor_of(hwnd, mons) if hwnd else 0]["full"]


def _place(hwnd, x, y, w, h):
    U.ShowWindow(hwnd, SW_RESTORE)
    # windows have an invisible edge; without this there are gaps between two halves
    a, b = RECT(), RECT()
    U.GetWindowRect(hwnd, ctypes.byref(a))
    l = t = r = d = 0
    if ctypes.windll.dwmapi.DwmGetWindowAttribute(wintypes.HWND(hwnd), 9, ctypes.byref(b), ctypes.sizeof(b)) == 0:
        l, t, r, d = [v if 0 <= v <= 20 else 0 for v in (b.l - a.l, b.t - a.t, a.r - b.r, a.b - b.b)]
    U.SetWindowPos(hwnd, 0, int(x - l), int(y - t), int(w + l + r), int(h + t + d), 0x0004 | 0x0040)  # NOZORDER | SHOWWINDOW


POS = {
    "links": "left", "left": "left", "rechts": "right", "right": "right",
    "midden": "center", "center": "center", "centre": "center", "middle": "center",
    "linksboven": "tl", "top left": "tl", "links boven": "tl", "rechtsboven": "tr", "top right": "tr", "rechts boven": "tr",
    "linksonder": "bl", "bottom left": "bl", "links onder": "bl", "rechtsonder": "br", "bottom right": "br", "rechts onder": "br",
    "boven": "top", "top": "top", "onder": "bottom", "bottom": "bottom",
    "bottom left corner": "bl", "bottom right corner": "br", "top left corner": "tl", "top right corner": "tr", "left half": "left", "right half": "right", "upper": "top", "lower": "bottom",
}


def parse_pos(text: str):
    t = (text or "").lower()
    if re.search(r"\b(ander|andere|tweede|other|second|scherm 2|monitor 2|screen 2|screen two|monitor two)\b", t):
        return "other"
    if re.search(r"\b(scherm 1|monitor 1|screen 1|screen one|monitor one|first screen|first monitor|main monitor|hoofdscherm|main screen|eerste scherm)\b", t):
        return "main"
    if re.search(r"\b(volledig|groot|fullscreen|full screen|maxim)", t):
        return "max"
    for k in sorted(POS, key=len, reverse=True):
        if re.search(r"\b" + k + r"\b", t):
            return POS[k]
    return None


def name_of(hwnd) -> str:
    e = _exe_of(hwnd)
    return next((k for k, v in PROC.items() if v == e and k not in ("code", "verkenner", "kladblok", "browser", "claude")), "") or e.removesuffix(".exe") or "that"


def control(app: str, action: str, where: str = "") -> str:
    hwnd = find(app)
    if not hwnd:
        return f"I don't see {app} open." if (app or "").lower() not in THIS else "I don't see a window to do that with."
    last.update(hwnd=hwnd, app=app)
    if action == "minimize":
        U.ShowWindow(hwnd, SW_MIN)
        return None
    if action == "maximize":
        U.ShowWindow(hwnd, SW_MAX)
        return None
    if action in ("restore", "switch"):
        if action == "restore":
            U.ShowWindow(hwnd, SW_RESTORE)
        focus(hwnd)
        return None
    if action == "close":
        U.PostMessageW(hwnd, 0x0010, 0, 0)
        last["hwnd"] = None
        return None
    # move
    mons = _monitors()
    if not mons:
        return "I can't find your screens."
    cur = _monitor_of(hwnd, mons)
    r = RECT()
    U.GetWindowRect(hwnd, ctypes.byref(r))
    w, h = r.r - r.l, r.b - r.t
    pos = where or "center"
    if pos in ("other", "main"):
        tgt = (cur + 1) % len(mons) if pos == "other" else 0
        a, b = mons[cur], mons[tgt]
        fx, fy = (r.l - a["x"]) / max(1, a["w"]), (r.t - a["y"]) / max(1, a["h_"])
        _place(hwnd, b["x"] + fx * b["w"], b["y"] + fy * b["h_"], min(w, b["w"]), min(h, b["h_"]))
        return None
    m = mons[cur]
    X, Y, W, H = m["x"], m["y"], m["w"], m["h_"]
    if pos == "max":
        U.ShowWindow(hwnd, SW_MAX)
        return None
    if pos == "left":
        _place(hwnd, X, Y, W // 2, H)
    elif pos == "right":
        _place(hwnd, X + W // 2, Y, W // 2, H)
    elif pos in ("tl", "tr", "bl", "br"):
        _place(hwnd, X + (W // 2 if pos[1] == "r" else 0), Y + (H // 2 if pos[0] == "b" else 0), W // 2, H // 2)
    elif pos == "top":
        _place(hwnd, X, Y, W, H // 2)
    elif pos == "bottom":
        _place(hwnd, X, Y + H // 2, W, H // 2)
    else:  # center, in its default size if it has one
        dw, dh = DEFAULT_SIZE.get(app.lower(), (min(w, W), min(h, H)))
        _place(hwnd, X + (W - dw) // 2, Y + (H - dh) // 2, dw, dh)
    return None


def size_after_launch(app: str):
    """When Jarvis opens an app with a default size, wait for its window and put it in that size."""
    key = (app or "").lower()
    if key not in DEFAULT_SIZE or U is None:
        return

    def run():
        for _ in range(40):
            time.sleep(0.25)
            hwnd = find(key)
            if hwnd:
                time.sleep(0.6)
                control(key, "move", "center")
                return

    threading.Thread(target=run, daemon=True).start()


# ------------------------------------------------------------------ all windows at once
def beside(a: str, b: str) -> str:
    """Two apps side by side on the screen of the first one."""
    for app, pos in ((a, "left"), (b, "right")):
        if not find(app):
            return f"I don't see {app} open."
    ha, hb = find(a), find(b)
    mons = _monitors()
    m = mons[_monitor_of(ha, mons)]
    _place(ha, m["x"], m["y"], m["w"] // 2, m["h_"])
    _place(hb, m["x"] + m["w"] // 2, m["y"], m["w"] - m["w"] // 2, m["h_"])
    focus(hb)
    focus(ha)
    return None


def minimize_all(but=None):
    keep = find(but) if but else None
    if but and not keep:
        return f"I don't see {but} open."
    for w in everything():
        if w["hwnd"] != keep:
            U.ShowWindow(w["hwnd"], SW_MIN)
    if keep:
        focus(keep)
    return None


def close_all():
    n = 0
    for w in everything():
        if not is_jarvis(w):
            U.PostMessageW(w["hwnd"], 0x0010, 0, 0)
            n += 1
    return f"Closed {n} window{'s' if n != 1 else ''}. Anything unsaved will ask you first." if n else "There was nothing open."


def spoken_list() -> str:
    seen = []
    for w in everything():
        n = "me" if is_jarvis(w) else name_of(w["hwnd"])
        if n not in seen:
            seen.append(n)
    if not seen:
        return "Nothing. A clean desk."
    return "You have " + (seen[0] if len(seen) == 1 else ", ".join(seen[:-1]) + " and " + seen[-1]) + " open."


LAYOUTS = Path(__file__).resolve().parent.parent / "layouts.json"


def layouts() -> dict:
    try:
        return json.loads(LAYOUTS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_layout(name: str) -> str:
    rows = []
    for w in everything():
        r, z = RECT(), "min" if U.IsIconic(w["hwnd"]) else "max" if U.IsZoomed(w["hwnd"]) else ""
        U.GetWindowRect(w["hwnd"], ctypes.byref(r))
        if z != "min":
            rows.append({"exe": w["exe"], "title": w["title"][:80], "at": [r.l, r.t, r.r - r.l, r.b - r.t], "max": z == "max"})
    if not rows:
        return "There's nothing open to remember."
    d = layouts()
    d[name.lower()] = rows
    LAYOUTS.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
    return f"Saved. {len(rows)} window{'s' if len(rows) != 1 else ''}. Say {name} layout to get it back."


def use_layout(name: str) -> str:
    d = layouts()
    if name.lower() not in d:
        return f"I don't have a layout called {name}." + (f" I do have {', '.join(d)}." if d else " Put your windows where you want them and say: save this layout as work.")
    left, gone = everything(), []
    for row in reversed(d[name.lower()]):
        w = next((w for w in left if w["exe"] == row["exe"] and w["title"] == row["title"]), None) or next((w for w in left if w["exe"] == row["exe"]), None)
        if not w:
            gone.append(row["exe"].removesuffix(".exe"))
            continue
        left.remove(w)
        x, y, wd, h = row["at"]
        U.ShowWindow(w["hwnd"], SW_RESTORE)
        U.SetWindowPos(w["hwnd"], 0, x, y, wd, h, 0x0004 | 0x0040)
        if row["max"]:
            U.ShowWindow(w["hwnd"], SW_MAX)
        focus(w["hwnd"])
    gone = list(dict.fromkeys(gone))
    return f"Done, but {' and '.join(gone[:3])} {'is' if len(gone) == 1 else 'are'}n't open." if gone else None
