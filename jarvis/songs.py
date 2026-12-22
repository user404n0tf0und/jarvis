"""Scene songs: a song for a moment, started by voice, by a button, or by something that happens (double clap, a build, a game).

JARVIS comes without any music. Everybody adds their own copy of a song (kept in songs/ on this PC, never in git), and when
there is no file but Spotify is linked, the song plays there from the same second.
"""
import json
import os
import re
import threading
import time
from pathlib import Path

try:
    import sounddevice as sd
except Exception:
    sd = None
from rapidfuzz import fuzz

BASE = Path(__file__).resolve().parent.parent
FILE = BASE / "songs.json"
DIR = BASE / "songs"
EXT = {".mp3", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".wav", ".wma"}
MAX = 80 * 1024 * 1024
WHEN = ("voice", "clap", "build", "retest", "done", "game")
RATE = 44100
FIELDS = {"title": str, "song": str, "artist": str, "movie": str, "start": (int, float), "length": (int, float), "when": str, "december": bool,
          "say": list, "file": str, "name": str}


def _s(id, title, song, artist, movie, start, say, when="voice", december=False):
    return {"id": id, "title": title, "song": song, "artist": artist, "movie": movie, "start": start, "length": 45, "when": when,
            "december": december, "say": say, "file": "", "name": ""}


DEFAULTS = [
    _s("tinker", "Workshop", "Institutionalized", "Suicidal Tendencies", "Iron Man", 0, ["workshop mode", "time to tinker", "let's tinker"]),
    _s("boot", "Lab boot", "Should I Stay or Should I Go", "The Clash", "Iron Man 2", 18, ["lab boot", "boot the lab", "start a session"], "clap"),
    _s("project", "Side project", "Some Kind of Joke", "AWOLNATION", "Iron Man 3", 0, ["side project time", "project mode"], "build"),
    _s("test", "Testing a build", "Jingle Bells (Bombay Dub Orchestra Remix)", "Joe Williams", "Iron Man 3", 0, ["test the new build", "testing a new build"], "retest", True),
    _s("launch", "Launch", "Shoot to Thrill", "AC/DC", "Iron Man 2", 5, ["launch", "go live", "we are live"]),
    _s("boss", "Boss fight", "Another One Bites the Dust", "Queen", "Iron Man 2", 57, ["boss fight", "debugging time", "debug mode"]),
    _s("pvp", "PvP", "Robot Rock", "Daft Punk", "Iron Man 2", 58, ["pvp mode", "pvp time", "game on"]),
    _s("warmup", "Warm-up", "The Magnificent Seven", "The Clash", "Iron Man 2", 23, ["warm up", "warm up time", "warming up"]),
    _s("done", "Task done", "Iron Man", "Black Sabbath", "Iron Man", 0, ["task done", "mission accomplished", "job done"], "done"),
]

A = None
_lock = threading.RLock()
_now = None                   # {"id", "title", "source", "stop": Event}
_uris = {}


# ------------------------------------------------------------------ the list (songs.json only holds what differs from the defaults)
def _saved() -> dict:
    try:
        d = json.loads(FILE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        print("[songs] songs.json is damaged, using the standard list:", e)
        return {}


def _write(d: dict):
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(d, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, FILE)


def scenes() -> list:
    d = _saved()
    out = [{**s, **{k: v for k, v in (d.get(s["id"]) or {}).items() if k in FIELDS}} for s in DEFAULTS]
    known = {s["id"] for s in DEFAULTS}
    out += [{**_s(i, "", "", "", "", 0, []), **{k: v for k, v in x.items() if k in FIELDS}, "own": True} for i, x in d.items() if i not in known and isinstance(x, dict)]
    return out


def scene(sid: str):
    return next((s for s in scenes() if s["id"] == sid), None)


def _path(s):
    f = DIR / s["file"] if s and re.fullmatch(r"[a-z0-9_]+\.[a-z0-9]+", s["file"] or "") else None
    return f if f and f.is_file() else None


def _spotify():
    import spotify_ctl
    return spotify_ctl.client(interactive=False)


def view() -> dict:
    sp = _spotify() is not None
    n = _now
    return {"scenes": [{**s, "source": "file" if _path(s) else "spotify" if sp and s["song"] else ""} for s in scenes()], "playing": n["id"] if n else "",
            "spotify": sp}


def playing() -> str:
    n = _now
    return n["title"] if n else ""


def save(d: dict) -> dict:
    with _lock:
        all_, sid = _saved(), str(d.get("id") or "")
        old = scene(sid) if sid else None
        if sid and not old:
            raise ValueError("That scene is gone.")
        t = str(d.get("title") or "").strip()[:40]
        if not t:
            raise ValueError("Give the scene a name.")
        if not sid:
            base = re.sub(r"[^a-z0-9]+", "_", t.lower()).strip("_")[:24] or "scene"
            sid, i, ids = base, 2, {s["id"] for s in scenes()}
            while sid in ids:
                sid, i = f"{base}_{i}", i + 1
        say = [x.strip()[:60] for x in d.get("say") or [] if isinstance(x, str) and x.strip()][:10]
        new = {"title": t, "say": say, "when": d.get("when") if d.get("when") in WHEN else "voice", "december": bool(d.get("december"))}
        for k in ("song", "artist", "movie"):
            new[k] = str(d.get(k) or "").strip()[:100]
        for k, hi in (("start", 3600), ("length", 3600)):
            try:
                new[k] = round(max(0.0, min(hi, float(d.get(k) or 0))), 1)
            except (TypeError, ValueError):
                raise ValueError("Write the time like 0:57.") from None
        all_[sid] = {**(all_.get(sid) or {}), **new}
        _write(all_)
        _uris.pop(sid, None)
        return scene(sid)


def delete(sid: str):
    """Own scenes disappear, standard ones go back to how they came. The file goes too."""
    if _now and _now["id"] == sid:
        stop()
    with _lock:
        s, all_ = scene(sid), _saved()
        if s and _path(s):
            _path(s).unlink(missing_ok=True)
        all_.pop(sid, None)
        _write(all_)


def upload(sid: str, name: str, rfile, size: int) -> dict:
    import av
    s = scene(sid)
    if not s:
        raise ValueError("That scene is gone.")
    name = re.split(r"[\\/]", name)[-1].strip()[:120]
    ext = Path(name).suffix.lower()
    if ext not in EXT:
        raise ValueError("I can play MP3, M4A, FLAC, OGG and WAV files.")
    if not 0 < size <= MAX:
        raise ValueError("That file is too big. 80 MB is the maximum.")
    DIR.mkdir(exist_ok=True)
    tmp = DIR / f"{sid}.part"
    try:
        with open(tmp, "wb") as f:
            left = size
            while left:
                b = rfile.read(min(left, 1 << 20))
                if not b:
                    raise ValueError("The upload stopped halfway. Try again.")
                f.write(b)
                left -= len(b)
        try:
            with av.open(str(tmp)) as c:
                next(c.decode(c.streams.audio[0]))
                dur = float(c.duration or 0) / 1e6
        except Exception:
            raise ValueError("There's no music in that file that I can play.") from None
        if _now and _now["id"] == sid:
            stop(wait=True)
        with _lock:
            old = _path(s)
            if old:
                old.unlink(missing_ok=True)
            os.replace(tmp, DIR / f"{sid}{ext}")
            all_ = _saved()
            all_[sid] = {**(all_.get(sid) or {}), "file": f"{sid}{ext}", "name": name}
            _write(all_)
    finally:
        tmp.unlink(missing_ok=True)
    return {"scene": scene(sid), "warn": "The start time is past the end of this file." if dur and s["start"] >= dur else ""}


def remove_file(sid: str):
    if _now and _now["id"] == sid:
        stop(wait=True)
    with _lock:
        s, all_ = scene(sid), _saved()
        if s and _path(s):
            _path(s).unlink(missing_ok=True)
        if sid in all_:
            all_[sid].update(file="", name="")
            _write(all_)


# ------------------------------------------------------------------ playing
def _volume() -> float:
    import appapi
    return float(appapi.conf()["song_volume"])


def _want() -> float:
    """Quieter while Jarvis listens or talks."""
    s = A.state if A else "idle"
    return _volume() * (0.08 if s == "listening" else 0.25 if s in ("speaking", "thinking") else 1)


def _note(text):
    import appapi
    appapi.push("note", text=text)


def _run_file(me, path, start, length):
    global _now
    try:
        import av
        import numpy as np
        with av.open(str(path)) as c, sd.OutputStream(samplerate=RATE, channels=2, dtype="float32") as out:
            st = c.streams.audio[0]
            if start:
                c.seek(int(start * av.time_base))
            rs = av.AudioResampler(format="flt", layout="stereo", rate=RATE)
            gain, sent, total = 0.0, 0, int(length * RATE) if length else None
            fade = int(1.5 * RATE)
            for fr in c.decode(st):
                if fr.time is not None and fr.time + fr.samples / fr.sample_rate < start:
                    continue                       # a seek lands a bit too early
                for r in rs.resample(fr):
                    x = r.to_ndarray().reshape(-1, 2)
                    for i in range(0, len(x), 1024):
                        b = x[i:i + 1024]
                        end = me["stop"].is_set()
                        want = 0.0 if end else _want()
                        if total is not None:
                            want *= max(0.0, min(1.0, (total - sent) / fade))
                        step = want if abs(want - gain) < 0.02 else gain + (want - gain) * (0.45 if end else 0.12)
                        out.write((b * np.linspace(gain, step, len(b), dtype=np.float32)[:, None]).astype(np.float32))
                        gain, sent = step, sent + len(b)
                        if end and gain < 0.01 or total is not None and sent >= total:
                            return
    except Exception as e:
        print("[songs] playing:", e)
        _note("I can't play that song. Is there a speaker or headset connected?")
    finally:
        with _lock:
            if _now is me:
                _now = None
        me["over"].set()


def _run_spotify(me, s):
    global _now
    try:
        import spotify_ctl
        sp = _spotify()
        uri = _uris.get(s["id"])
        if not uri:
            q = f"{s['song']} {s['artist']}".strip()
            t = (sp.search(q=q, type="track", limit=5).get("tracks") or {}).get("items") or []
            if not t:
                return _note(f"Spotify doesn't have {s['song']}.")
            best = max(t, key=lambda x: fuzz.token_set_ratio(f"{x['name']} {x['artists'][0]['name']}".lower(), q.lower()))
            uri = _uris[s["id"]] = best["uri"]
        dev = spotify_ctl._device(sp)
        if dev is None:
            return _note("Spotify isn't open anywhere. Open it once and try again.")
        if me["stop"].is_set():
            return None
        spotify_ctl._start(sp, dev, uris=[uri], position_ms=int(s["start"] * 1000))
        cut = me["stop"].wait(s["length"] or 3600)
        c = sp.current_playback()
        if c and c.get("is_playing") and (c.get("item") or {}).get("uri") == uri and (cut or s["length"]):
            sp.pause_playback()                    # only when it's still our song
    except Exception as e:
        print("[songs] spotify:", e)
        _note("Spotify needs Premium for this." if "PREMIUM" in str(e).upper() else "Spotify didn't want to play that one.")
    finally:
        with _lock:
            if _now is me:
                _now = None
        me["over"].set()


def stop(wait=False) -> bool:
    n = _now
    if not n:
        return False
    n["stop"].set()
    if wait:
        n["over"].wait(3)
    return True


def play(sid: str, asked=True):
    """Start a scene. Returns a line to say when it can't, or None."""
    global _now
    s = scene(sid)
    if not s:
        return "I don't know that scene."
    if s["december"] and time.localtime().tm_mon != 12:
        return "That one is only for December, sir. Patience."
    f = _path(s)
    if not f and not (s["song"] and _spotify() is not None):
        return f"There's no song for {s['title']} yet. Add yours on the media screen."
    if f and sd is None:
        return "I can't play sound on this PC."
    stop(wait=True)
    me = {"id": sid, "title": f"{s['song'] or s['name'] or s['title']}", "stop": threading.Event(), "over": threading.Event()}
    with _lock:
        _now = me
    args = (me, f, float(s["start"]), float(s["length"])) if f else (me, s)
    threading.Thread(target=_run_file if f else _run_spotify, args=args, daemon=True).start()
    return None


def fire(event: str) -> bool:
    """Something happened. Plays the first scene that waits for it; False = nothing to play."""
    try:
        import appapi
        if event != "game" and (appapi._game or (event != "clap" and appapi._quiet())):
            return False
        dec = time.localtime().tm_mon == 12
        sp = None
        for s in scenes():
            if s["when"] != event or s["december"] and not dec:
                continue
            if not _path(s):
                sp = (_spotify() is not None) if sp is None else sp
                if not (sp and s["song"]):
                    continue
            return play(s["id"], False) is None
    except Exception as e:
        print("[songs]", e)
    return False


# ------------------------------------------------------------------ voice
def _norm(t):
    return re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", t.lower().replace("'", ""))).strip()


def parse(t: str):
    t = _norm(t)
    if _now and re.fullmatch(r"(?:stop|pause|enough|quiet|silence|turn (?:it|that) off|(?:stop|pause|kill|cut) (?:the |this |that )?(?:music|song|track|scene))", t):
        return {"type": "app", "do": "song_stop"}
    m = re.fullmatch(r"(?:play|start|run) (?:the |my )?(.+?) (?:song|scene|theme|music)", t)
    for s in scenes():
        if m and fuzz.ratio(m.group(1), _norm(s["title"])) >= 88:
            return {"type": "app", "do": "song", "id": s["id"]}
        if any(fuzz.ratio(t, _norm(p)) >= 92 for p in s["say"]):
            return {"type": "app", "do": "song", "id": s["id"]}
    return None


def start(assistant):
    global A
    A = assistant
