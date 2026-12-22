"""The talk key: tap it to start or stop listening. Any key or combination, chosen in Settings and active right away."""
import threading
import time

MODS = {"ctrl", "right ctrl", "shift", "right shift", "alt", "right alt", "alt gr", "left windows", "right windows"}
STRONG = MODS - {"shift", "right shift"}       # shift with a letter is just typing
ORDER = ["left windows", "right windows", "ctrl", "right ctrl", "alt", "right alt", "alt gr", "shift", "right shift"]
TYPING = {"space", "enter", "tab", "backspace", "delete", "esc", "escape", "up", "down", "left", "right", "home", "end", "page up", "page down",
          "caps lock", "left windows", "right windows"}
ALIAS = {"left ctrl": "ctrl", "left shift": "shift", "left alt": "alt", "control": "ctrl", "windows": "left windows"}

_combo = frozenset({"right ctrl"})
_held = {}                    # key -> (name, last seen)
_lock = threading.RLock()
_rec = None                   # while recording: {"best": set, "done": Event}
_tap = {"on": False, "t": 0.0, "fired": False}
_hooked = False
_fire = None


def parse(text) -> frozenset:
    s = str(text or "").lower().strip()
    if s in ("+", ""):
        return frozenset({s}) if s else frozenset()
    return frozenset(ALIAS.get(p.strip(), p.strip()) for p in s.split("+") if p.strip())


def text(keys) -> str:
    return "+".join(sorted(keys, key=lambda k: (ORDER.index(k) if k in ORDER else 99, k)))


def label(keys=None) -> str:
    names = text(_combo if keys is None else keys).split("+")
    return " + ".join(n.upper() if len(n) == 1 else "Windows" if n.endswith("windows") else n[:1].upper() + n[1:] for n in names)


def problem(keys) -> str:
    """Why these keys can't be the talk key, or an empty string."""
    if not keys:
        return "I didn't catch a key."
    if len(keys) == 1:
        k = next(iter(keys))
        if len(k) == 1 or k in TYPING:
            return "You need that key for typing. Pick another one, or combine it with Ctrl or Alt."
    elif not keys & STRONG:
        return "Combine it with Ctrl, Alt or Windows, otherwise it goes off while you type."
    return ""


def _now_held() -> set:
    names = {n for n, _ in _held.values()}
    return names - {"ctrl"} if "alt gr" in names else names      # Windows reports AltGr as Ctrl and AltGr together


def _event(e):
    global _tap
    raw = (e.name or "").lower()
    name = ALIAS.get(raw, raw)
    if not name:
        return
    key, now, fire = name if name in MODS else e.scan_code, time.time(), False
    with _lock:
        for k in [k for k, (_, t) in _held.items() if now - t > 8]:      # a release can get lost, for example at the lock screen
            del _held[k]
        if e.event_type == "down":
            fresh = key not in _held
            _held[key] = (name, now)
            held = _now_held()
            if _rec is not None:
                if name in ("esc", "escape") and len(held) == 1:
                    _rec["best"] = set()
                    _rec["done"].set()
                elif len(held) >= len(_rec["best"]):
                    _rec["best"] = held
                return
            if len(_combo) == 1:
                if held == _combo:
                    if fresh:
                        _tap = {"on": True, "t": now, "fired": False}
                else:
                    _tap["on"] = False                    # used together with another key, so not a tap
            elif held == _combo and fresh:
                fire = True
        else:
            was = _held.pop(key, None)
            if _rec is not None:
                if _rec["best"]:
                    _rec["done"].set()
                return
            if len(_combo) == 1 and was and name in _combo and _tap["on"]:
                _tap["on"] = False
                fire = now - _tap["t"] < 0.8
    if fire and _fire:
        print(f"[hotkey] {label()}")
        threading.Thread(target=_fire, daemon=True).start()


def set_keys(value) -> str:
    global _combo
    k = parse(value)
    bad = problem(k)
    if bad:
        raise ValueError(bad)
    with _lock:
        _combo = k
        _tap["on"] = False
    return text(k)


def record(seconds: float = 10) -> str:
    """Wait for the next key or combination and return it (not saved yet). Esc cancels."""
    global _rec
    if not _hooked:
        raise ValueError("I can't read the keyboard on this PC.")
    with _lock:
        if _rec is not None:
            raise ValueError("I'm already waiting for a key.")
        _rec = r = {"best": set(), "done": threading.Event()}
        _held.clear()
    try:
        if not r["done"].wait(seconds) and not r["best"]:
            raise ValueError("I didn't see a key. The old one still works.")
    finally:
        with _lock:
            _rec = None
            _held.clear()
    if not r["best"]:
        raise ValueError("Cancelled. The old one still works.")
    bad = problem(r["best"])
    if bad:
        raise ValueError(bad)
    return text(r["best"])


def start(value, fire):
    global _hooked, _fire
    _fire = fire
    try:
        set_keys(value or "right ctrl")
    except ValueError as e:
        print(f"[jarvis] The hotkey in config.json can't be used ({e}) Using right ctrl.")
    try:
        import keyboard
        keyboard.hook(_event)
        _hooked = True
        print(f"[jarvis] Hotkey ready: {label()} to talk.")
    except Exception as e:
        print("[jarvis] Global hotkey unavailable:", e)
