"""Two switches, saved in modes.json so they survive a restart.

commands: "paid" = Claude Haiku via the API (smart, costs a tiny bit), "free" = Groq only
projects: "free" = the free Groq/Gemini team, "claude" = Claude Code on your Claude subscription (not the API)
"""
import json
import threading
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
FILE = BASE / "modes.json"
_lock = threading.Lock()
CHOICES = {"commands": ("paid", "free"), "projects": ("free", "claude")}


def _defaults():
    try:
        has_key = bool(json.loads((BASE / "keys.json").read_text(encoding="utf-8")).get("anthropic"))
    except Exception:
        has_key = False
    return {"commands": "paid" if has_key else "free", "projects": "free"}


def all_modes() -> dict:
    d = _defaults()
    try:
        d.update({k: v for k, v in json.loads(FILE.read_text(encoding="utf-8")).items() if k in CHOICES})
    except Exception:
        pass
    return d


def get(which: str) -> str:
    return all_modes().get(which, CHOICES.get(which, ("",))[0])


def set_mode(which: str, value: str = "toggle") -> dict:
    if which not in CHOICES:
        raise ValueError(which)
    with _lock:
        d = all_modes()
        a, b = CHOICES[which]
        d[which] = (b if d[which] == a else a) if value == "toggle" else value
        if d[which] not in CHOICES[which]:
            raise ValueError(value)
        FILE.write_text(json.dumps(d, indent=2), encoding="utf-8")
    push(d)
    return d


def labels(d=None) -> tuple:
    d = d or all_modes()
    return ("HAIKU" if d["commands"] == "paid" else "FREE", "CLAUDE" if d["projects"] == "claude" else "FREE")


def push(d=None):
    """Show the switches on the desktop widget."""
    try:
        import desktop
        c, p = labels(d)
        desktop._bang("!CommandMeasure", "mScript", f"Modes('{c}','{p}')", desktop.WIDGET)
    except Exception as e:
        print("[modes] widget update failed:", e)
