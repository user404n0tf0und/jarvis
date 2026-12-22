"""LSC Smart Connect / Tuya lights over the local network (tinytuya).
Needs devices.json in the Jarvis folder, made once with:  venv\\Scripts\\python -m tinytuya wizard"""
import json
import os
import re
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent

COLOURS = {
    "rood": (255, 0, 0), "red": (255, 0, 0),
    "groen": (0, 255, 0), "green": (0, 255, 0),
    "blauw": (0, 60, 255), "blue": (0, 60, 255),
    "geel": (255, 200, 0), "yellow": (255, 200, 0),
    "oranje": (255, 110, 0), "orange": (255, 110, 0),
    "paars": (150, 0, 255), "purple": (150, 0, 255),
    "roze": (255, 60, 160), "pink": (255, 60, 160),
    "cyaan": (0, 220, 255), "cyan": (0, 220, 255), "turquoise": (0, 220, 180), "turquoise_nl": (0, 220, 180),
    "lichtblauw": (90, 170, 255), "light blue": (90, 170, 255),
    "magenta": (255, 0, 200),
}
WHITE = {"wit", "white", "normaal", "normal", "warm", "warm wit", "warm white"}

_devs = None


def _load():
    global _devs
    if _devs is not None:
        return _devs
    import tinytuya  # noqa: F401  (fails clearly if not installed)
    try:
        devices = json.loads((BASE / "devices.json").read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise RuntimeError("I don't know your lights yet. Run the tinytuya wizard first.")
    snap = {}
    try:
        for d in json.loads((BASE / "snapshot.json").read_text(encoding="utf-8")).get("devices", []):
            snap[d.get("id")] = d
    except Exception:
        pass
    out = []
    for d in devices:
        cat = d.get("category", "")
        if cat and cat not in ("dj", "dd", "xdd", "fwd", "dc", "fsd", "tgq", "tgkg"):
            continue
        s = snap.get(d["id"], {})
        ver = s.get("ver") or d.get("version") or 3.3
        try:
            ver = float(ver)
        except Exception:
            ver = 3.3
        out.append({"id": d["id"], "key": d.get("key", ""), "name": d.get("name", "lamp"),
                    "ip": s.get("ip") or d.get("ip") or "Auto", "ver": ver})
    _devs = out
    return out


def _bulb(d):
    import tinytuya
    b = tinytuya.BulbDevice(d["id"], d["ip"], d["key"], version=d["ver"])
    b.set_socketTimeout(3)
    return b


def _pick(which: str):
    devs = _load()
    which = (which or "").lower()
    named = [d for d in devs if which and d["name"].lower() in which]
    return named or devs


def parse_colour(text: str):
    t = (text or "").lower()
    for name in sorted(COLOURS, key=len, reverse=True):
        if re.search(r"\b" + re.escape(name.replace("_nl", "")) + r"\b", t):
            return name.replace("_nl", "")
    for w in WHITE:
        if re.search(r"\b" + w + r"\b", t):
            return "wit"
    return None


def states() -> list:
    """Name, on/off, mode, colour and brightness of every lamp, asked at the same time. ok=False: not answering."""
    import threading
    devs = _load()
    out = [None] * len(devs)

    def one(i, d):
        r = {"name": d["name"], "ok": False}
        try:
            b = _bulb(d)
            b.set_socketRetryLimit(1)
            s = b.status().get("dps") or {}
            if "20" in s or "1" in s:
                new = "20" in s
                r.update(ok=True, on=bool(s.get("20" if new else "1")), mode=s.get("21" if new else "2", ""))
                v, top = s.get("22" if new else "3"), 1000 if new else 255
                r["brightness"] = round(v / top * 100) if isinstance(v, (int, float)) else None
                c = s.get("24") if new else None
                if c and len(c) == 12:
                    r["hsv"] = [int(c[0:4], 16), int(c[4:8], 16) / 10, int(c[8:12], 16) / 10]
        except Exception as e:
            print(f"[lights] {d['name']}: {e}")
        out[i] = r

    ts = [threading.Thread(target=one, args=x, daemon=True) for x in enumerate(devs)]
    [t.start() for t in ts]
    [t.join(6) for t in ts]
    return [r or {"name": d["name"], "ok": False} for r, d in zip(out, devs)]


def rgb(r: int, g: int, b: int, which: str = "") -> str:
    """Any colour, from the wheel in the app."""
    targets, bad = _pick(which), 0
    for d in targets:
        try:
            x = _bulb(d)
            x.turn_on()
            x.set_colour(r, g, b)
        except Exception as e:
            bad += 1
            print(f"[lights] {d['name']}: {e}")
    return "" if bad < len(targets) else "The light isn't responding. Is it powered and on the same Wi-Fi?"


def pulse(colour: str, times: int = 3):
    """Flash the lamps that are ON in a colour, then put them back exactly as they were. Lamps that are off stay off."""
    import threading
    import time

    def one(d):
        b = _bulb(d)
        s = b.status().get("dps") or {}
        new = "20" in s
        if not s.get("20" if new else "1"):
            return
        # everything except the switch; brightness/white only counts in white mode, colour only in colour mode
        back = {k: s[k] for k in (("21", "22", "23", "24") if new else ("2", "3", "4", "5")) if k in s}
        try:
            for _ in range(times):
                b.set_colour(*COLOURS[colour])
                time.sleep(0.7)
                b.set_brightness_percentage(15)
                time.sleep(0.5)
        finally:
            b.set_multiple_values(back)

    for d in _load():
        threading.Thread(target=lambda d=d: _safe(one, d), daemon=True).start()


def _safe(fn, d):
    try:
        fn(d)
    except Exception as e:
        print(f"[lights] {d['name']}: {e}")


def control(action: str, colour: str = "", brightness=None, which: str = "") -> str:
    """action: on | off | colour | white | brightness"""
    targets = _pick(which)
    if not targets:
        return "I didn't find any lights."
    errors = 0
    for d in targets:
        try:
            b = _bulb(d)
            if action == "off":
                b.turn_off()
            elif action == "on":
                b.turn_on()
            elif action == "colour" and colour in COLOURS:
                b.turn_on()
                b.set_colour(*COLOURS[colour])
            elif action == "colour" or action == "white":
                b.turn_on()
                b.set_white_percentage(100 if brightness is None else int(brightness), 0 if "warm" in (colour or "") or colour == "wit" else 50)
            if action == "brightness" and brightness is not None:
                b.turn_on()
                if b.status().get("dps", {}).get("21") == "colour" or b.status().get("dps", {}).get("2") == "colour":
                    b.set_brightness_percentage(int(brightness))
                else:
                    b.set_brightness_percentage(int(brightness))
        except Exception as e:
            errors += 1
            print(f"[lights] {d['name']}: {e}")
    if errors == len(targets):
        return "The light isn't responding. Is it powered and on the same Wi-Fi?"
    word = {"off": "off", "on": "on", "brightness": f"at {brightness} percent"}.get(action, colour or "white")
    return f"Lights {word}."
