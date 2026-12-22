"""Updates for copies that came from the installer: look, tell, and install after a click.

The feed is download/latest.json in the GitHub repository. GitHub Actions writes it after a new installer passed its test.
A copy that wasn't installed with the installer (a developer's own folder) is never touched.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
MARK = BASE / ".jarvis-install"
SEEN = BASE / "cache" / "update.json"
DIR = BASE / "cache" / "update"
FEED = "https://raw.githubusercontent.com/user404n0tf0und/jarvis/main/download/latest.json"
_t = os.environ.get("JARVIS_UPDATE_FEED", "")
if _t.startswith("http://127.0.0.1:"):          # the installer test serves its own feed on this PC
    FEED = _t
EVERY = 3 * 3600

_lock = threading.Lock()
_new = None                   # {"version", "sha256", "notes"} when there is something newer
_error = ""
_busy = False


def _num(v: str):
    return tuple(int(x) for x in v.split("."))


def current() -> str:
    try:
        v = MARK.read_text(encoding="utf-8").strip()
    except OSError:
        return ""
    return v if re.fullmatch(r"\d+\.\d+\.\d+", v) else ""


def status() -> dict:
    return {"version": current(), "new": _new and {"version": _new["version"], "notes": _new["notes"]}, "error": _error, "busy": _busy}


def available() -> str:
    return _new["version"] if _new else ""


def check() -> dict:
    global _new, _error
    import world
    if not current():
        return status()
    try:
        r = world.http.get(FEED, timeout=15, headers={"Cache-Control": "no-cache"})
        if r.status_code != 200:
            raise ValueError(f"The update page isn't reachable ({r.status_code}).")
        d = r.json()
        v, sha = str(d.get("version", "")), str(d.get("sha256", "")).lower()
        if not re.fullmatch(r"\d{1,5}\.\d{1,5}\.\d{1,5}", v) or not re.fullmatch(r"[0-9a-f]{64}", sha):
            raise ValueError("The update page has something odd on it.")
        notes = [str(n).strip()[:300] for n in d.get("notes") or [] if str(n).strip()][:12]
        _new = {"version": v, "sha256": sha, "notes": notes} if _num(v) > _num(current()) else None
        _error = ""
    except ValueError as e:
        _error = str(e)[:120] if "update page" in str(e) else "The update page has something odd on it."
    except Exception as e:
        _error = "Can't reach the update page. Is the internet working?"
        print("[update]", e)
    return status()


def install() -> dict:
    """Download the installer, check it, and hand over. It closes Jarvis, updates him and starts him again."""
    global _busy
    import world
    check()
    if not _new:
        raise ValueError(_error or "You already have the newest version.")
    with _lock:
        if _busy:
            raise ValueError("The update is already running.")
        _busy = True
    try:
        n, name = _new, f"JARVIS-Setup-{_new['version']}.exe"
        r = world.http.get(FEED.rsplit("/", 1)[0] + "/" + name, timeout=300)
        if r.status_code != 200:
            raise ValueError("The download didn't work. Try again in a few minutes.")
        if hashlib.sha256(r.content).hexdigest() != n["sha256"]:
            raise ValueError("The download doesn't match its check code, so I didn't run it. Try again in a few minutes.")
        DIR.mkdir(parents=True, exist_ok=True)
        f = DIR / name
        f.write_bytes(r.content)
        # NSIS wants /D last and without quotes, also when the path has spaces
        subprocess.Popen(f'"{f}" /UPDATE /D={BASE}', cwd=str(DIR), close_fds=True, creationflags=getattr(subprocess, "DETACHED_PROCESS", 0))
    except BaseException:
        _busy = False
        raise

    def release():                # still alive after ten minutes: the installer never got going
        global _busy
        time.sleep(600)
        _busy = False
    threading.Thread(target=release, daemon=True).start()
    return {"ok": True, "text": "Updating. Jarvis closes and comes back by himself."}


def _loop(tell):
    time.sleep(20)
    while True:
        n = check()["new"]
        if n:
            try:
                told = json.loads(SEEN.read_text(encoding="utf-8")).get("told")
            except Exception:
                told = ""
            if told != n["version"] and tell(n):
                SEEN.parent.mkdir(exist_ok=True)
                SEEN.write_text(json.dumps({"told": n["version"]}), encoding="utf-8")
        time.sleep(EVERY if not n or told == n["version"] else 600)


def start(tell):
    """tell(new) shows the notification and returns False when now isn't a good moment."""
    if not current():
        return
    shutil.rmtree(DIR, ignore_errors=True)
    threading.Thread(target=_loop, args=(tell,), daemon=True).start()
