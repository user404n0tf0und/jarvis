"""Keyboard and mouse, the way Windows sees a real one (SendInput). Everything that types, presses or clicks goes through here."""
import ctypes
import threading
import time
from ctypes import wintypes

U = ctypes.windll.user32 if hasattr(ctypes, "windll") else None
LOG = None                    # tests put a list here: then nothing is really pressed
_lock = threading.RLock()
own = {"key": 0.0, "esc": 0.0, "at": None}          # when we pressed something and where we put the mouse, so a real hand can be told apart

VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "win": 0x5B, "enter": 0x0D, "esc": 0x1B, "tab": 0x09, "space": 0x20, "backspace": 0x08, "delete": 0x2E,
      "insert": 0x2D, "home": 0x24, "end": 0x23, "pageup": 0x21, "pagedown": 0x22, "left": 0x25, "up": 0x26, "right": 0x27, "down": 0x28,
      "capslock": 0x14, "printscreen": 0x2C, "menu": 0x5D, "plus": 0xBB, "minus": 0xBD, "comma": 0xBC, "period": 0xBE, "slash": 0xBF,
      "volumemute": 0xAD, "volumedown": 0xAE, "volumeup": 0xAF, "nexttrack": 0xB0, "prevtrack": 0xB1, "playpause": 0xB3,
      **{f"f{i}": 0x6F + i for i in range(1, 25)}, **{c: ord(c.upper()) for c in "abcdefghijklmnopqrstuvwxyz0123456789"}}
SAME = {"control": "ctrl", "windows": "win", "super": "win", "meta": "win", "cmd": "win", "return": "enter", "escape": "esc", "page_up": "pageup", "page_down": "pagedown",
        "prior": "pageup", "next": "pagedown", "del": "delete", "back_space": "backspace", "arrowup": "up", "arrowdown": "down", "arrowleft": "left", "arrowright": "right",
        "option": "alt", "+": "plus", "=": "plus", "equal": "plus", "-": "minus", ",": "comma", ".": "period", "/": "slash", "spacebar": "space", "apps": "menu"}
FAR = {"win", "insert", "home", "end", "pageup", "pagedown", "left", "up", "right", "down", "delete", "menu", "printscreen", "nexttrack", "prevtrack", "playpause",
       "volumemute", "volumedown", "volumeup"}      # the keys Windows calls "extended"


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_void_p)]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", ctypes.c_long), ("dy", ctypes.c_long), ("mouseData", ctypes.c_ulong), ("dwFlags", ctypes.c_ulong), ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_void_p)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]
    _anonymous_ = ("u",)
    _fields_ = [("type", ctypes.c_ulong), ("u", _U)]


def _send(*events):
    arr = (INPUT * len(events))(*events)
    if U.SendInput(len(events), arr, ctypes.sizeof(INPUT)) != len(events):
        raise RuntimeError("Windows didn't let me press that. The window in front probably runs as administrator.")


def _k(vk=0, scan=0, flags=0):
    i = INPUT(type=1)
    i.ki = KEYBDINPUT(vk, scan, flags, 0, None)
    return i


def _m(flags, data=0):
    i = INPUT(type=0)
    i.mi = MOUSEINPUT(0, 0, data & 0xFFFFFFFF, flags, 0, None)
    return i


def names(combo) -> list:
    """'Ctrl+Shift+T' or 'control shift t' -> ['ctrl', 'shift', 't']. An unknown key is a ValueError."""
    s = str(combo).strip().lower()
    parts = [s] if s in SAME or s in VK else [p for p in s.replace("+", " ").split() if p]
    if s.endswith("++") or s.endswith("+ +"):
        parts.append("+")
    out = [SAME.get(p, p) for p in parts]
    bad = [p for p in out if p not in VK]
    if bad or not out:
        raise ValueError(f"I don't know the key {' '.join(bad) or combo}.")
    return out


def press(combo, times=1, hold=0.0):
    keys = names(combo)
    if LOG is not None:
        LOG.append(("press", "+".join(keys), times))
        return
    with _lock:
        for _ in range(max(1, min(100, int(times)))):
            own["key"] = time.time()
            if "esc" in keys:
                own["esc"] = time.time() + max(0, hold)
            _send(*[_k(VK[k], U.MapVirtualKeyW(VK[k], 0), 1 if k in FAR else 0) for k in keys])
            time.sleep(max(.02, min(10, hold)))
            _send(*[_k(VK[k], U.MapVirtualKeyW(VK[k], 0), (1 if k in FAR else 0) | 2) for k in reversed(keys)])
            own["key"] = time.time()
            time.sleep(.02)


def type_text(text, stop=None):
    """Types any text, letters from every language and emoji included. A new line is Shift+Enter in chats, so there it is up to the caller."""
    if LOG is not None:
        LOG.append(("type", text))
        return
    with _lock:
        for ch in str(text).replace("\r\n", "\n"):
            if stop is not None and stop.is_set():
                return
            own["key"] = time.time()
            if ch in "\n\t":
                v = VK["enter" if ch == "\n" else "tab"]
                _send(_k(v), _k(v, flags=2))
            else:
                b = ch.encode("utf-16-le")
                units = [int.from_bytes(b[i:i + 2], "little") for i in range(0, len(b), 2)]
                _send(*[_k(scan=u, flags=4) for u in units], *[_k(scan=u, flags=6) for u in units])
            time.sleep(.006)
        own["key"] = time.time()


# ------------------------------------------------------------------ mouse
BUTTON = {"left": (2, 4), "right": (8, 16), "middle": (32, 64)}


def where():
    if U is None:
        return own["at"] or (0, 0)
    p = wintypes.POINT()
    U.GetCursorPos(ctypes.byref(p))
    return p.x, p.y


def move(x, y, seconds=0.0, stop=None):
    """Glides there, so you can follow what he does."""
    x, y = int(round(x)), int(round(y))
    if LOG is not None:
        LOG.append(("move", x, y))
        own["at"] = (x, y)
        return
    x0, y0 = where()
    n = max(1, int(seconds / .008))
    for i in range(1, n + 1):
        if stop is not None and stop.is_set():
            return
        k = i / n
        k = k * k * (3 - 2 * k)
        p = (round(x0 + (x - x0) * k), round(y0 + (y - y0) * k))
        own["at"] = p
        U.SetCursorPos(*p)
        if n > 1:
            time.sleep(.008)
    own["at"] = where()


def click(button="left", times=1, hold=None):
    if LOG is not None:
        LOG.append(("click", button, times, hold or ""))
        return
    down, up = BUTTON[button]
    mods = names(hold) if hold else []
    with _lock:
        for k in mods:
            _send(_k(VK[k]))
        try:
            for i in range(times):
                _send(_m(down))
                time.sleep(.03)
                _send(_m(up))
                time.sleep(.05)
        finally:
            for k in reversed(mods):
                _send(_k(VK[k], flags=2))
            own["key"] = time.time()


def button(which, down):
    if LOG is not None:
        LOG.append(("down" if down else "up", which))
        return
    _send(_m(BUTTON[which][0 if down else 1]))


def scroll(steps, sideways=False):
    """Up and right are positive."""
    if LOG is not None:
        LOG.append(("scroll", steps, sideways))
        return
    d = 1 if steps > 0 else -1
    for _ in range(min(60, abs(int(steps)))):
        _send(_m(0x1000 if sideways else 0x800, d * 120))
        time.sleep(.012)


# ------------------------------------------------------------------ real pixels, also on a screen that is set to 125%
class pixels:
    """with pixels(): every position in this thread is a real screen pixel."""
    def __enter__(self):
        self.old = None
        if U is not None:
            try:
                U.SetThreadDpiAwarenessContext.restype = ctypes.c_void_p
                U.SetThreadDpiAwarenessContext.argtypes = [ctypes.c_void_p]
                self.old = U.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
            except (AttributeError, OSError):
                pass
        return self

    def __exit__(self, *a):
        if self.old:
            U.SetThreadDpiAwarenessContext(ctypes.c_void_p(self.old))


# ------------------------------------------------------------------ clipboard (text)
def clipboard(text=None):
    """Read the text on the clipboard, or put text on it."""
    if U is None or LOG is not None:
        if text is not None:
            own["clip"] = text
        return own.get("clip", "")
    k = ctypes.windll.kernel32
    k.GlobalAlloc.restype = k.GlobalLock.restype = ctypes.c_void_p
    k.GlobalAlloc.argtypes, k.GlobalLock.argtypes, k.GlobalUnlock.argtypes = [ctypes.c_uint, ctypes.c_size_t], [ctypes.c_void_p], [ctypes.c_void_p]
    U.GetClipboardData.restype, U.SetClipboardData.argtypes = ctypes.c_void_p, [ctypes.c_uint, ctypes.c_void_p]
    for _ in range(20):
        if U.OpenClipboard(None):
            break
        time.sleep(.03)
    else:
        raise RuntimeError("Another program is holding the clipboard.")
    try:
        if text is None:
            h = U.GetClipboardData(13)
            p = k.GlobalLock(h) if h else None
            if not p:
                return ""
            try:
                return ctypes.wstring_at(p)
            finally:
                k.GlobalUnlock(h)
        U.EmptyClipboard()
        if text:
            b = text.encode("utf-16-le") + b"\0\0"
            h = k.GlobalAlloc(2, len(b))
            p = k.GlobalLock(h)
            ctypes.memmove(p, b, len(b))
            k.GlobalUnlock(h)
            U.SetClipboardData(13, h)
        return text
    finally:
        U.CloseClipboard()
