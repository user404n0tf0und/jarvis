"""Talks to the NOTFOUND Rainmeter suite: island status, game mode, themes, intro, weather."""
import os
import re
import subprocess
from pathlib import Path

RM = r"C:\Program Files\Rainmeter\Rainmeter.exe"


def _skins() -> Path:
    """The suite's folder. Rainmeter knows best: Documents is often moved to OneDrive."""
    try:
        ini = Path(os.environ["APPDATA"]) / "Rainmeter" / "Rainmeter.ini"
        raw = ini.read_bytes()
        txt = raw.decode("utf-16" if raw[:2] == b"\xff\xfe" else "utf-8", "ignore")
        m = re.search(r"(?mi)^SkinPath=(.+?)\s*$", txt)
        if m:
            return Path(m.group(1)) / "NOTFOUND"
    except (OSError, KeyError):
        pass
    return Path.home() / "Documents" / "Rainmeter" / "Skins" / "NOTFOUND"


SKINS = _skins()
NOWIN = 0x08000000


def _bang(*args):
    if not os.path.exists(RM):
        return
    try:
        subprocess.Popen([RM, *args], creationflags=NOWIN)
    except Exception as e:
        print("[desktop] rainmeter bang failed:", e)


def _ascii(text: str, n=70) -> str:
    t = (text or "").replace("'", "").replace('"', "").replace("[", "(").replace("]", ")")
    t = t.encode("ascii", "ignore").decode().strip()
    if len(t) > n:
        t = t[: n - 3].rstrip() + "..."
    return t


def island(state: str, text: str = ""):
    """state: listening | thinking | speaking | idle"""
    if state in ("loading", "off"):
        state = "idle"
    _bang("!CommandMeasure", "mScript", f"Jarvis('{state}','{_ascii(text)}')", "NOTFOUND\\Island")


WIDGET = "NOTFOUND\\Jarvis"


def status(state: str, text: str = ""):
    """Island + widget. state: loading | idle | listening | thinking | speaking | off"""
    island(state, text)
    _bang("!CommandMeasure", "mScript", f"State('{state}')", WIDGET)


def widget_user(text: str):
    _bang("!CommandMeasure", "mScript", f"User('{_ascii(text, 120)}')", WIDGET)


def widget_reply(text: str):
    _bang("!CommandMeasure", "mScript", f"Reply('{_ascii(text, 180)}')", WIDGET)


def widget_notice(text: str):
    _bang("!CommandMeasure", "mScript", f"Notice('{_ascii(text, 120)}')", WIDGET)


def core(fn: str):
    _bang("!CommandMeasure", "mScript", fn, "NOTFOUND\\Core")


def weather_text() -> str:
    f = SKINS / "@Resources" / "Cache" / "Weather.inc"
    if not f.exists():
        return ""
    v = {}
    for line in f.read_text(encoding="latin-1", errors="ignore").splitlines():
        m = re.match(r"(\w+)=(.*)", line.strip())
        if m:
            v[m.group(1)] = m.group(2)
    if v.get("WTemp", "--") == "--":
        return ""
    s = (f"Rotterdam: {v.get('WTempExact', v.get('WTemp'))} C, {v.get('WDesc', '')}, feels like "
         f"{v.get('WFeel')} C, wind {v.get('WWindDir')} {v.get('WWindBft')} Bft. Rain: {v.get('RainSummary', '')}. ")
    for i in range(1, 4):
        if v.get(f"WD{i}Day"):
            s += f"{v[f'WD{i}Day']}: {v.get(f'WD{i}Min')} to {v.get(f'WD{i}Max')} C, {v.get(f'WD{i}Rain')}% rain. "
    return s


THEMES = ("Midnight", "Ice", "Sunset", "Blueprint")


def set_theme(name: str):
    for t in THEMES:
        if t.lower() == (name or "").strip().lower():
            core(f"SetTheme('{t}')")
            return True
    return False


def launch(title: str, status: str = "OPENEN"):
    """Show the NOTFOUND launch card (it closes by itself)."""
    _bang("!CommandMeasure", "mScript", f"Start('{_ascii(title, 30)}','{_ascii(status, 20)}')", "NOTFOUND\\Launch")


def launch_fail(title: str):
    _bang("!CommandMeasure", "mScript", f"Fail('{_ascii(title, 30)}')", "NOTFOUND\\Launch")
