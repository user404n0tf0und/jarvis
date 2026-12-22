"""Steam and Discord by voice.

Steam: find the game's app id (installed games first, else the Steam store search) and use steam:// links,
so Steam itself starts or installs it. Discord: focus the window and use Discord's own shortcuts
(mute, deafen, Ctrl+K to jump to a server, channel or DM)."""
import ctypes
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

STEAM_DIRS = [r"C:\Program Files (x86)\Steam", r"C:\Program Files\Steam"]


# ------------------------------------------------------------------ Steam
def _libraries():
    libs = []
    for d in STEAM_DIRS:
        vdf = Path(d) / "steamapps" / "libraryfolders.vdf"
        if vdf.exists():
            libs.append(Path(d) / "steamapps")
            for m in re.finditer(r'"path"\s+"([^"]+)"', vdf.read_text(encoding="utf-8", errors="ignore")):
                p = Path(m.group(1).replace("\\\\", "\\")) / "steamapps"
                if p.exists() and p not in libs:
                    libs.append(p)
    return libs


def installed_games():
    games = {}
    for lib in _libraries():
        for acf in lib.glob("appmanifest_*.acf"):
            t = acf.read_text(encoding="utf-8", errors="ignore")
            a, n = re.search(r'"appid"\s+"(\d+)"', t), re.search(r'"name"\s+"([^"]+)"', t)
            if a and n:
                games[n.group(1)] = a.group(1)
    return games


def _norm(s):
    return re.sub(r"[^a-z0-9]+", " ", (s or "").lower()).strip()


def find_game(name: str):
    """(appid, real name, installed?)"""
    want = _norm(name)
    games = installed_games()
    best = None
    for real, aid in games.items():
        r = _norm(real)
        if want == r or want in r or (r in want and len(r) > 3):
            score = len(set(want.split()) & set(r.split()))
            if not best or score > best[0]:
                best = (score, aid, real)
    if best:
        return best[1], best[2], True
    try:
        url = "https://store.steampowered.com/api/storesearch/?" + urllib.parse.urlencode(
            {"term": name, "l": "dutch", "cc": "NL"})
        with urllib.request.urlopen(url, timeout=6) as r:
            items = json.load(r).get("items") or []
        if items:
            aid = str(items[0]["id"])
            return aid, items[0]["name"], aid in games.values()
    except Exception as e:
        print("[steam] store search failed:", e)
    return None, None, False


def steam(action: str, game: str = "") -> str:
    if action == "open" or not game:
        os.startfile("steam://open/main")
        return None
    aid, real, have = find_game(game)
    if not aid:
        return f"I can't find {game} on Steam."
    if action == "install":
        if have:
            return f"{real} is already on your PC."
        os.startfile(f"steam://install/{aid}")
        return f"Steam will install {real}. Confirm it in the Steam window."
    if action == "store":
        os.startfile(f"steam://store/{aid}")
        return None
    os.startfile(f"steam://rungameid/{aid}")
    return f"Starting {real}." if have else f"{real} isn't on your PC yet, Steam will ask if you want to install it."


# ------------------------------------------------------------------ keyboard (SendInput)
if hasattr(ctypes, "windll"):
    U = ctypes.windll.user32
else:
    U = None

VK = {"ctrl": 0x11, "shift": 0x10, "alt": 0x12, "enter": 0x0D, "esc": 0x1B, "k": 0x4B, "m": 0x4D, "d": 0x44}


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", ctypes.c_ushort), ("wScan", ctypes.c_ushort), ("dwFlags", ctypes.c_ulong),
                ("time", ctypes.c_ulong), ("dwExtraInfo", ctypes.c_void_p)]


class INPUT(ctypes.Structure):
    class _U(ctypes.Union):
        _fields_ = [("ki", KEYBDINPUT), ("pad", ctypes.c_byte * 32)]
    _anonymous_ = ("u",)
    _fields_ = [("type", ctypes.c_ulong), ("u", _U)]


def _send(vk=0, scan=0, flags=0):
    i = INPUT(type=1)
    i.ki = KEYBDINPUT(vk, scan, flags, 0, None)
    U.SendInput(1, ctypes.byref(i), ctypes.sizeof(INPUT))


def hotkey(*keys):
    for k in keys:
        _send(VK[k])
    for k in reversed(keys):
        _send(VK[k], flags=2)


def type_text(text):
    for ch in text:
        _send(scan=ord(ch), flags=4)
        _send(scan=ord(ch), flags=4 | 2)
        time.sleep(0.01)


def _focus(app):
    import windows
    hwnd = windows.find(app)
    if not hwnd:
        return False
    U.ShowWindow(hwnd, 9)
    # Windows only lets a background process take focus right after a key event
    _send(VK["alt"])
    _send(VK["alt"], flags=2)
    U.SetForegroundWindow(hwnd)
    time.sleep(0.35)
    return U.GetForegroundWindow() == hwnd


# ------------------------------------------------------------------ Discord
def discord(action: str, target: str = "") -> str:
    import windows
    if action == "open" or not windows.find("discord"):
        os.startfile("discord://-/channels/@me")
        if action == "open":
            return None
        for _ in range(30):
            time.sleep(0.5)
            if windows.find("discord"):
                time.sleep(2.5)
                break
        else:
            return "Discord won't start."
    if not _focus("discord"):
        return "I can't bring Discord to the front."
    if action == "mute":
        hotkey("ctrl", "shift", "m")
        return "Discord muted or unmuted."
    if action == "deafen":
        hotkey("ctrl", "shift", "d")
        return "Discord deafened or undeafened."
    if action == "goto" and target:
        hotkey("ctrl", "k")
        time.sleep(0.4)
        type_text(target)
        time.sleep(0.8)
        hotkey("enter")
        return f"Going to {target} on Discord."
    if action == "dms":
        os.startfile("discord://-/channels/@me")
        return None
    return None
