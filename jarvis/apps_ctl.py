"""Steam and Discord by voice.

Steam: find the game's app id (installed games first, else the Steam store search) and use steam:// links,
so Steam itself starts or installs it. Discord: focus the window and use Discord's own shortcuts
(mute, deafen, Ctrl+K to jump to a server, channel or DM)."""
import json
import os
import re
import time
import urllib.parse
import urllib.request
from pathlib import Path

from inputs import press, type_text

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


def _focus(app):
    import windows
    hwnd = windows.find(app)
    if not hwnd or not windows.focus(hwnd):
        return False
    time.sleep(0.25)
    return True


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
        press("ctrl+shift+m")
        return "Discord muted or unmuted."
    if action == "deafen":
        press("ctrl+shift+d")
        return "Discord deafened or undeafened."
    if action == "goto" and target:
        press("ctrl+k")
        time.sleep(0.4)
        type_text(target)
        time.sleep(0.8)
        press("enter")
        return f"Going to {target} on Discord."
    if action == "dms":
        os.startfile("discord://-/channels/@me")
        return None
    return None


# ------------------------------------------------------------------ anything that is installed
_start, _start_t = [], 0.0


def installed(fresh=False) -> list:
    """Everything in the Start menu, Store apps included: [(name, id)]."""
    global _start, _start_t
    if _start and not fresh and time.time() - _start_t < 3600:
        return _start
    import subprocess
    try:
        r = subprocess.run(["powershell", "-NoProfile", "-Command", "[Console]::OutputEncoding=[Text.Encoding]::UTF8; Get-StartApps | ConvertTo-Json -Compress"],
                           capture_output=True, encoding="utf-8", errors="replace", timeout=25, creationflags=0x08000000)
        rows = json.loads(r.stdout or "[]")
        _start, _start_t = [(x["Name"], x["AppID"]) for x in (rows if isinstance(rows, list) else [rows])], time.time()
    except Exception as e:
        print("[apps] Start menu:", type(e).__name__, str(e)[:120])
    return _start


def match(name: str, rows):
    from rapidfuzz import fuzz
    want, best = _norm(name), None
    for n, i in rows:
        r = _norm(n)
        if not r or re.search(r"\b(?:uninstall|readme|help|manual|website|release notes)\b", r):
            continue
        s = 100 if r == want else 92 if r.startswith(want + " ") else 86 if len(want) > 3 and f" {want} " in f" {r} " else fuzz.ratio(want, r)
        if s >= 80 and (not best or s - len(r) / 200 > best[0]):
            best = (s - len(r) / 200, n, i)
    return best and best[1:]


def launch(name: str):
    """Start anything that's on this PC by name. Returns its real name, or None."""
    hit = match(name, installed()) or match(name, installed(True))
    if hit:
        import subprocess
        subprocess.Popen(["explorer.exe", "shell:AppsFolder\\" + hit[1]])
        return hit[0]
    games = installed_games()
    hit = match(name, list(games.items()))
    if hit:
        os.startfile(f"steam://rungameid/{hit[1]}")
        return hit[0]
    return None
