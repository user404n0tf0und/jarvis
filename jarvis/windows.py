"""Window control by voice: minimise / maximise / restore / move apps. Pure ctypes (Windows)."""
import ctypes
import re
import threading
import time
from ctypes import wintypes

PROC = {"claude": "claude.exe", "spotify": "spotify.exe", "discord": "discord.exe", "brave": "brave.exe",
        "browser": "brave.exe", "vs code": "code.exe", "vscode": "code.exe", "code": "code.exe",
        "steam": "steamwebhelper.exe", "verkenner": "explorer.exe", "explorer": "explorer.exe",
        "lunar": "lunar client.exe", "minecraft": "javaw.exe", "github": "githubdesktop.exe",
        "chrome": "chrome.exe", "edge": "msedge.exe", "notepad": "notepad.exe", "kladblok": "notepad.exe"}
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


def find(app: str):
    """Main visible top-level window of an app (by process name, else by title)."""
    app = (app or "").lower().strip()
    exe = PROC.get(app, app.replace(" ", "") + ".exe")
    hits = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(hwnd, _):
        if U.IsWindowVisible(hwnd) and U.GetWindowTextLengthW(hwnd) > 0 and not U.GetWindow(hwnd, 4):
            t = _title(hwnd)
            if t in ("Program Manager",) or t.startswith("NOTFOUND"):
                return True
            e = _exe_of(hwnd)
            if e == exe:
                hits.append((0, hwnd))
            elif app and app in t.lower():
                hits.append((1, hwnd))
        return True

    U.EnumWindows(cb, 0)
    hits.sort(key=lambda x: x[0])
    return hits[0][1] if hits else None


def _monitors():
    mons = []

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HMONITOR, wintypes.HDC, ctypes.POINTER(RECT), wintypes.LPARAM)
    def cb(hmon, hdc, rc, _):
        mi = MONITORINFO()
        mi.cbSize = ctypes.sizeof(MONITORINFO)
        U.GetMonitorInfoW(hmon, ctypes.byref(mi))
        w = mi.rcWork
        mons.append({"h": hmon, "x": w.l, "y": w.t, "w": w.r - w.l, "h_": w.b - w.t, "primary": bool(mi.dwFlags & 1)})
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


def _place(hwnd, x, y, w, h):
    U.ShowWindow(hwnd, SW_RESTORE)
    U.SetWindowPos(hwnd, 0, int(x), int(y), int(w), int(h), 0x0004 | 0x0040)  # NOZORDER | SHOWWINDOW


POS = {
    "links": "left", "left": "left", "rechts": "right", "right": "right",
    "midden": "center", "center": "center", "centre": "center", "middle": "center",
    "linksboven": "tl", "top left": "tl", "links boven": "tl", "rechtsboven": "tr", "top right": "tr", "rechts boven": "tr",
    "linksonder": "bl", "bottom left": "bl", "links onder": "bl", "rechtsonder": "br", "bottom right": "br", "rechts onder": "br",
    "boven": "top", "top": "top", "onder": "bottom", "bottom": "bottom",
}


def parse_pos(text: str):
    t = (text or "").lower()
    if re.search(r"\b(ander|andere|tweede|other|second|scherm 2|monitor 2|screen 2)\b", t):
        return "other"
    if re.search(r"\b(scherm 1|monitor 1|screen 1|hoofdscherm|main screen|eerste scherm)\b", t):
        return "main"
    if re.search(r"\b(volledig|groot|fullscreen|full screen|maxim)", t):
        return "max"
    for k in sorted(POS, key=len, reverse=True):
        if re.search(r"\b" + k + r"\b", t):
            return POS[k]
    return None


def control(app: str, action: str, where: str = "") -> str:
    hwnd = find(app)
    if not hwnd:
        return f"I don't see {app} open."
    if action == "minimize":
        U.ShowWindow(hwnd, SW_MIN)
        return f"{app.capitalize()} geminimaliseerd."
    if action == "maximize":
        U.ShowWindow(hwnd, SW_MAX)
        return None
    if action == "restore":
        U.ShowWindow(hwnd, SW_RESTORE)
        U.SetForegroundWindow(hwnd)
        return None
    if action == "close":
        U.PostMessageW(hwnd, 0x0010, 0, 0)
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
    elif pos == "left":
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
