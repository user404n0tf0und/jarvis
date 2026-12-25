"""Backend of the JARVIS app (ui/app.html): state, vitals, lights, media, protocols, history, alerts, briefing, settings.

main.Control hands every /app... request to serve() / post(). The window itself lives in app.py (a separate process);
show() and window() talk to it over a small local control port that needs the token from cache/app.token.
Reads are GET, everything that changes something is POST.
"""
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE = Path(__file__).resolve().parent.parent
UI = BASE / "jarvis" / "ui"
FILE = BASE / "app.json"
HIST = BASE / "logs" / "history.jsonl"
CONTROL_PORT = 8768
SCREENS = ("home", "world", "cameras", "search", "mission", "office", "lights", "media", "protocols", "history", "settings")
DEFAULTS = {"setup_done": False, "home_city": "", "boot": True, "history": True, "wall": [], "wall_hidden": [], "quiet_from": 23, "quiet_to": 8,
            "alert_quakes": True, "alert_iss": True, "alert_builds": True, "alert_lights": True, "alert_voice": True, "alert_updates": True, "alert_disasters": True, "alert_launches": True, "song_volume": 0.7, "quake_min": 6.0,
            "hands": False, "hands_host": "jarvis-eye.local", "hands_speed": 1.0, "hands_flip": ""}

A = None                      # the Assistant
_lock = threading.RLock()
_events, _seq = [], int(time.time())
_alerts = []
_level, _last_poll, _game = 0.0, 0.0, False


# ------------------------------------------------------------------ own settings (app.json)
def conf() -> dict:
    d = dict(DEFAULTS)
    try:
        d.update({k: v for k, v in json.loads(FILE.read_text(encoding="utf-8")).items() if k in DEFAULTS})
    except FileNotFoundError:
        pass
    except Exception as e:
        print("[app] app.json is damaged, using defaults:", e)
    return d


def save_conf(**kw) -> dict:
    with _lock:
        d = conf()
        for k, v in kw.items():
            if k in DEFAULTS and isinstance(v, type(DEFAULTS[k])) or k in ("quake_min", "song_volume", "hands_speed") and isinstance(v, (int, float)) and not isinstance(v, bool):
                d[k] = v
        _write(FILE, d)
        return d


def _write(path: Path, obj):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, indent=2, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def home():
    """(name, lat, lon) of where the user lives, or None when not set."""
    c = conf()["home_city"].strip()
    if not c:
        return None
    import world
    g = world.geocode(c)
    return (g["name"], g["lat"], g["lon"]) if g else None


# ------------------------------------------------------------------ events to the page, window control
def push(kind: str, **kw):
    global _seq
    with _lock:
        _seq += 1
        _events.append({"seq": _seq, "t": time.time(), "kind": kind, **kw})
        del _events[:-40]


def _control(msg: dict, timeout=0.6) -> bool:
    try:
        tok = (BASE / "cache" / "app.token").read_text(encoding="utf-8").strip()
        with socket.create_connection(("127.0.0.1", CONTROL_PORT), timeout=timeout) as s:
            s.sendall((json.dumps({**msg, "token": tok}) + "\n").encode())
            s.settimeout(timeout)
            return s.recv(16).startswith(b"ok")
    except Exception:
        return False


def running() -> bool:
    return time.time() - _last_poll < 4 or _control({"do": "ping"})


def installed() -> bool:
    from importlib.util import find_spec
    return find_spec("webview") is not None


def show(screen: str = "") -> bool:
    """Bring the app to the front on a screen, starting it when needed. False = the app isn't installed."""
    if screen:
        push("nav", screen=screen)
    if _control({"do": "show", "screen": screen}):
        return True
    if not installed():
        return False
    exe = Path(sys.executable)
    w = exe.with_name("pythonw.exe")
    subprocess.Popen([str(w if w.exists() else exe), str(BASE / "jarvis" / "app.py"), screen or "home"], cwd=str(BASE))
    return True


# ------------------------------------------------------------------ voice: moving around in the app
_NAV = {
    "home": r"home screen|dashboard|main screen|hoofdscherm", "cameras": r"camera wall|cameramuur|wall of cameras",
    "search": r"search(?: screen| panel)?|zoekscherm", "mission": r"mission control|missie ?controle", "office": r"(?:pixel )?office|kantoor",
    "lights": r"light(?:s)? (?:panel|screen|control)|smart home|lampen ?scherm", "media": r"media (?:deck|screen|player)|music screen",
    "protocols": r"protocols?(?: editor| screen)?|protocollen", "history": r"(?:conversation |chat )?history|geschiedenis",
    "settings": r"(?:jarvis|app) settings|jarvis instellingen",
}


def parse(t: str):
    a = lambda do, **k: {"type": "app", "do": do, **k}  # noqa: E731
    import songs
    s = songs.parse(t)
    if s:
        return s
    m = re.fullmatch(r"(?:(turn on|start|enable|activate)|(turn off|stop|disable|pause)) (?:the )?(?:hand|gesture) (?:control|tracking|controls|mouse)|(?:hand|gesture) (?:control|tracking|controls|mouse) (?:(on)|(off))", t)
    if m:
        return a("hands", on=bool(m.group(1) or m.group(3)))
    if re.fullmatch(r"(?:(?:can|could) you )?(?:tell me |guess |see )?(?:(?:what|which) (?:\w+ )?(?:is|are|s) (?:this|that|these)(?: thing| things)?|what(?: is|s|'s) (?:this|that)(?: thing)?|what (?:am i|i am|i'm|im) (?:holding(?: up)?|showing you)|"
                    r"what(?: is|s|'s) in my hand|what do you see|what does (?:this|it) say|(?:look at|identify|recogni[sz]e) (?:this|that|what i'?m holding))(?: here| in my hand)?|(?:(?:can|could) you )?tell me what (?:this|that) is|wat is dit", t):
        return a("look", q=t)
    m = re.fullmatch(r"(?:is|check if|check whether) (?:the )?(?:username|user name|name) (\S+)(?: is)? (?:free|taken|available)", t)
    if m:
        return a("search", mode="name", q=m.group(1))
    if re.fullmatch(r"(?:do a |start a )?reverse image search|(?:where (?:is|does)|search) (?:this|that) (?:image|picture|photo)(?: come)?(?: from)?", t):
        return a("search", mode="picture")
    if re.fullmatch(r"(?:has|is|was) my password (?:been )?leaked|(?:check|test) my password|password leak check", t):
        return a("search", mode="pass")
    if re.fullmatch(r"(?:scan|check) (?:a|this|my) (?:file|download)(?: for viruses)?", t):
        return a("search", mode="file")
    m = re.fullmatch(r"(?:search|look) everywhere for (.+)|search everything for (.+)", t)
    if m:
        return a("search", mode="all", q=m.group(1) or m.group(2))
    go = r"(?:(?:show|open|go to|switch to|bring up|take me to|ga naar|laat|toon)(?: me)?\s+)"
    for s, rx in _NAV.items():
        if re.fullmatch(rf"{go}(?:the |my |de |het |mijn )?(?:{rx})(?: zien)?", t) or (s in ("mission", "cameras") and re.fullmatch(rx, t)):
            return a("nav", screen=s)
    if re.fullmatch(r"(?:open|show|start|launch)(?: up)?(?: me)? (?:the |your )?(?:own )?(?:jarvis(?: app)?|app)|open yourself|show yourself|laat jezelf zien", t):
        return a("nav", screen="home")
    if re.fullmatch(r"(?:go |switch to )?(?:mini|small|compact) ?(?:mode|size)?|go small|make yourself small|maak jezelf klein", t) and t not in ("small", "compact", "mini"):
        return a("mini")
    if re.fullmatch(r"(?:hide|minimi[sz]e) (?:yourself|the app|jarvis)|verberg jezelf", t):
        return a("hide")
    if re.search(r"\b(?:world|global|news|wereld) ?(?:briefing|update|nieuws)\b|\bwhat(?:'s|s| is) (?:happening|going on) (?:in|around) the world\b|"
                 r"\bbrief me\b|\bgive me the news\b|\bwat gebeurt er in de wereld\b", t):
        return a("briefing")
    if re.fullmatch(r"(?:run |start )?(?:the )?(?:boot sequence|system check|systems check|diagnostics)", t):
        return a("boot")
    return None


def run(a: dict):
    do = a.get("do")
    if do == "nav":
        s = a.get("screen") if a.get("screen") in SCREENS else "home"
        if not show(s):
            return "The app isn't installed yet. Run Repair first."
        return None if s == "home" else {"mission": "Mission control.", "cameras": "Camera wall.", "lights": "Smart home.", "media": "Media deck.",
                                         "world": "World view."}.get(s, s.capitalize() + ".")
    if do == "look":
        import search
        return search.see(str(a.get("q") or ""))
    if do == "hands":
        import hands
        if a.get("on"):
            if not conf()["hands"]:
                save_conf(hands=True)
                _hands()
            hands.arm(True)
            i = hands.info()
            return "Hand control is on. Show me your hand." if i["ok"] or i["text"] == "Starting" else i["text"]
        hands.arm(False)
        return "Hand control is resting."
    if do == "search":
        if not show("search"):
            return "The app isn't installed yet. Run Repair first."
        push("search", mode=a.get("mode"), q=a.get("q") or "")
        return {"name": f"Checking {a.get('q')}.", "picture": "Drop the picture in.", "pass": "Type it on the screen, don't say it out loud.", "file": "Drop the file in."}.get(a.get("mode"), "Searching.")
    if do in ("mini", "hide"):
        return ("Shrinking." if do == "mini" else None) if _control({"do": do}, 2) else "The app isn't running."
    if do == "boot":
        push("boot")
        show("home")
        bad = [c["name"] for c in checks() if not c["ok"]]
        return "All systems online." if not bad else f"Online, except: {', '.join(bad).lower()}."
    if do == "briefing":
        return briefing()
    if do == "song":
        import songs
        return songs.play(str(a.get("id")))
    if do == "song_stop":
        import songs
        songs.stop()
    return None


# ------------------------------------------------------------------ game mode: follows the NOTFOUND suite
_game_hits = 0


def _rainmeter_titles():
    import ctypes
    from ctypes import wintypes
    out = []
    u = ctypes.windll.user32

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wintypes.HWND, wintypes.LPARAM)
    def cb(h, _):
        n = u.GetWindowTextLengthW(h)
        if n:
            b = ctypes.create_unicode_buffer(n + 1)
            u.GetWindowTextW(h, b, n + 1)
            if "\\NOTFOUND\\" in b.value:
                out.append(b.value.split("\\NOTFOUND\\", 1)[1].split("\\")[0].lower())
        return True
    u.EnumWindows(cb, 0)
    return out


def _check_game():
    """In game mode the suite closes all widgets and only keeps its Core running, by hand or for a detected game."""
    global _game, _game_hits
    try:
        t = set(_rainmeter_titles())
        g = "core" in t and not (t - {"core", "launch"})
    except Exception:
        g = False
    _game_hits = _game_hits + 1 if g else 0
    if g and _game_hits >= 2 or not g:      # two readings in a row, a theme refresh also closes them for a moment
        if g and not _game:
            import songs
            songs.fire("game")
        _game = g


# ------------------------------------------------------------------ vitals
_vit = {"at": 0.0, "gpu_at": 0.0, "gpu": None, "net": None, "d": {}}


def vitals() -> dict:
    import stats
    with _lock:
        now = time.time()
        if now - _vit["at"] < 0.9:
            return _vit["d"]
        d = {**stats.system()}
        if now - _vit["gpu_at"] > 3:
            _vit["gpu"], _vit["gpu_at"] = stats.gpu(), now
        d["gpu"] = _vit["gpu"]
        if stats.psutil:
            p = stats.psutil
            m, n, du = p.virtual_memory(), p.net_io_counters(), p.disk_usage(os.path.abspath(os.sep))
            if _vit["net"]:
                t0, a, b = _vit["net"]
                dt = max(0.1, now - t0)
                d["down"], d["up"] = max(0, n.bytes_recv - a) / dt, max(0, n.bytes_sent - b) / dt
            _vit["net"] = (now, n.bytes_recv, n.bytes_sent)
            d.update(ram_used=m.used, ram_total=m.total, disk=du.percent, disk_free=du.free, uptime=now - p.boot_time())
        _vit.update(at=now, d=d)
        return d


def checks() -> list:
    """What the boot sequence shows. Every line is a real check."""
    import spotify_ctl
    import world
    out = []

    def add(name, fn):
        try:
            ok, txt = fn()
        except Exception as e:
            ok, txt = False, str(e)[:60]
        out.append({"name": name, "ok": bool(ok), "text": txt})

    add("Voice", lambda: (A.state != "loading", "Ready" if A.state != "loading" else "Still loading"))
    add("Microphone", lambda: (A.input_name and A.input_name != "default microphone", A.input_name))
    add("Wake word", lambda: ((A.cfg.get("wake") or {}).get("enabled", False), "Listening for hey Jarvis" if (A.cfg.get("wake") or {}).get("enabled") else "Off"))
    add("Brain", lambda: (A.groq.ready or A.groq.claude_on, "Claude Haiku" if A.groq.claude_on else "Groq" if A.groq.ready else "No key yet"))

    def li():
        import lights
        n = len(lights._load())
        return n, f"{n} lamp{'s' if n != 1 else ''} linked"
    add("Lights", li)
    add("Spotify", lambda: (lambda c: (c is not None, "Linked" if c else "Not linked"))(spotify_ctl.client(interactive=False)))
    add("Cameras", lambda: (True, f"{len(world._cams):,} on file" if world._cams else "Loads with the globe"))
    return out


# ------------------------------------------------------------------ conversation history
_turn = {}


def _on_hub(msg: dict):
    global _level, _turn
    t = msg.get("type")
    if t == "level":
        _level = float(msg.get("v") or 0)
    elif t == "user":
        _flush()
        _turn = {"t": round(time.time()), "user": msg.get("text", ""), "jarvis": ""}
    elif t == "assistant":
        if not _turn:
            _turn = {"t": round(time.time()), "user": "", "jarvis": ""}
        _turn["jarvis"] = (_turn["jarvis"] + " " + msg.get("text", "")).strip()
    elif t == "state":
        if msg.get("state") != "speaking":
            _level = 0.0
        if msg.get("state") == "idle":
            _flush()


def _flush():
    global _turn
    row, _turn = _turn, {}
    if not row or not (row["user"] or row["jarvis"]) or not conf()["history"]:
        return
    try:
        HIST.parent.mkdir(exist_ok=True)
        with _lock, open(HIST, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception as e:
        print("[app] history:", e)


def history(q="", n=200) -> list:
    try:
        lines = HIST.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return []
    q, out = q.lower().strip(), []
    for ln in reversed(lines):
        if q and q not in ln.lower():
            continue
        try:
            out.append(json.loads(ln))
        except Exception:
            continue
        if len(out) >= n:
            break
    return out


# ------------------------------------------------------------------ alerts
def _quiet() -> bool:
    c, h = conf(), time.localtime().tm_hour
    a, b = int(c["quiet_from"]), int(c["quiet_to"])
    return a != b and (a <= h < b if a < b else h >= a or h < b)


def alert(kind: str, title: str, text: str = "", say: str = "", colour: str = "", point=None):
    """A card in the app. Lights and voice only outside quiet hours and not during a game."""
    c = conf()
    e = {"id": int(time.time() * 1000), "t": time.time(), "type": kind, "title": title, "text": text, "point": point}
    with _lock:
        _alerts.append(e)
        del _alerts[:-40]
    push("alert", alert=e)
    if _quiet() or _game:
        return
    if colour and c["alert_lights"]:
        def pulse():
            try:
                import lights
                lights.pulse(colour)
            except Exception as err:
                print("[app] light pulse:", err)
        threading.Thread(target=pulse, daemon=True).start()
    if say and c["alert_voice"] and A and A.state == "idle":
        threading.Thread(target=A.say, args=(say,), daemon=True).start()


def build_finished(ok: bool, title: str, summary: str = ""):
    if conf()["alert_builds"]:
        # the builder already says this out loud itself
        alert("build", f"{title or 'Build'} {'is finished' if ok else 'failed'}", summary[:200], colour="green" if ok else "red")


def _tell_update(n: dict) -> bool:
    if _game or not conf()["alert_updates"]:
        return False
    text = (n["notes"][0].rstrip(".") if n["notes"] else "Open Settings to install it")
    alert("update", f"JARVIS {n['version']} is ready", text[:200])
    _control({"do": "notify", "title": f"JARVIS {n['version']} is ready", "text": "Open JARVIS and go to Settings to install it."}, 2)
    return True


def _hands():
    """Hand control follows its switch in Settings."""
    import hands
    hands.sync(conf(), lambda: _game, lambda on: push("note", text="Your hand is the mouse now" if on else "Hand control is resting"))


def _watch():
    import world
    try:
        _hands()
    except Exception as e:
        print("[app] hand control:", e)
    seen, first, iss_next, iss_near, quake_next = set(), True, 0.0, False, 0.0
    while True:
        time.sleep(5)
        try:
            _check_game()
            c, now = conf(), time.time()
            world.more.watch(c, alert)
            if c["alert_quakes"] and now >= quake_next:
                quake_next = now + 300
                for lon, lat, mag, place, t in world.cached("quakes", 290, world.quakes).get("items") or []:
                    k = (place, t)
                    if k in seen or mag < float(c["quake_min"]):
                        continue
                    seen.add(k)
                    if not first and now - t < 3 * 3600:
                        alert("quake", f"Magnitude {mag:.1f} earthquake", place, f"Heads up. Magnitude {mag:.1f} earthquake, {place}.", "red",
                              {"name": f"Magnitude {mag:.1f}", "sub": place, "lat": lat, "lon": lon, "zoom": 6})
                first = False
            if c["alert_iss"] and now >= iss_next:
                h = home()
                if not h:
                    iss_next = now + 600
                    continue
                d = world.cached("iss", 4, world.iss)
                if "lat" not in d or d.get("error"):
                    iss_next = now + 300
                    continue
                km = world.dist_km(h[1], h[2], d["lat"], d["lon"])
                if km < 900 and not iss_near:
                    iss_near = True
                    alert("iss", f"The space station is passing {h[0]}", f"{km:.0f} km away, {d['alt']:.0f} km up",
                          f"Sir, the space station is passing over near {h[0]}.", "cyan")
                elif km > 2500:
                    iss_near = False
                iss_next = now + max(40, min(900, (km - 900) / 9))     # it does 7.7 km/s, so no need to ask when it's far away
        except Exception as e:
            print("[app] watch:", e)
            time.sleep(30)


# ------------------------------------------------------------------ world briefing
FEED = "https://feeds.bbci.co.uk/news/world/rss.xml"
_PEOPLE = {"Russian": "russia", "Ukrainian": "ukraine", "Israeli": "israel", "Palestinian": "palestinian territory", "Gaza": "gaza", "Iranian": "iran",
           "Chinese": "china", "Indian": "india", "Pakistani": "pakistan", "Japanese": "japan", "Korean": "south korea", "French": "france",
           "German": "germany", "Italian": "italy", "Spanish": "spain", "Dutch": "the netherlands", "Turkish": "turkey", "Syrian": "syria",
           "Lebanese": "lebanon", "Egyptian": "egypt", "Sudanese": "sudan", "Nigerian": "nigeria", "Brazilian": "brazil", "Mexican": "mexico",
           "Canadian": "canada", "Australian": "australia", "British": "united kingdom", "UK": "united kingdom", "US": "united states",
           "American": "united states", "White House": "washington", "Kremlin": "moscow", "Trump": "united states", "Afghan": "afghanistan",
           "Venezuelan": "venezuela", "Greek": "greece", "Polish": "poland", "Swiss": "switzerland", "Swedish": "sweden", "EU": "brussels"}
_brief_on = threading.Event()
_gaz = None


def _gazetteer():
    global _gaz
    if _gaz is None:
        import world
        d = json.loads((world.UI / "data" / "places.json").read_text(encoding="utf-8"))
        g = {r[0]: r[0].lower() for r in d["places"] if r[5] > 1_500_000 and len(r[0]) > 4}
        g.update({n: n.lower() for n in d["countries"].values() if len(n) > 3 and n != "Georgia"})
        g.update(_PEOPLE)
        _gaz = (re.compile(r"\b(" + "|".join(re.escape(k) for k in sorted(g, key=len, reverse=True)) + r")\b"), g)
    return _gaz


def place_in(*texts):
    """First place a headline is about (country, big city or nationality), or None."""
    import world
    rx, g = _gazetteer()
    for t in texts:
        for m in rx.finditer(t or ""):
            p = world._load_places().get(g[m.group(1)])
            if p:
                nm = g[m.group(1)].title()
                return world._hit(nm, p[0], p[1], p[2], min(5.2, p[3]))
    return None


def _headlines(n=4):
    import world
    import xml.etree.ElementTree as ET
    out, used = [], set()
    for it in ET.fromstring(world.http.get(FEED, timeout=12).content).iter("item"):
        ti, de, li = (it.findtext(x) or "" for x in ("title", "description", "link"))
        p = place_in(ti, de)
        if p and p["name"] not in used:
            used.add(p["name"])
            out.append({"title": ti.strip(), "text": de.strip(), "url": li.strip() if li.startswith("https://") else "", "place": p, "src": "BBC News"})
            if len(out) >= n:
                break
    return out


def briefing():
    """Fly past the news and the day's strongest quake while talking. Any new command stops it."""
    if _brief_on.is_set():
        return "I'm already on it."
    import world
    show("world") or world.open_window()
    try:
        news = _headlines()
    except Exception as e:
        print("[app] news:", e)
        news = []
    steps = [(h, f"{h['place']['name']}. {h['title']}.") for h in news]
    q = max(world.cached("quakes", 300, world.quakes).get("items") or [], key=lambda x: x[2], default=None)
    if q and q[2] >= 5:
        steps.append(({"title": f"Magnitude {q[2]:.1f} earthquake", "text": q[3], "src": "USGS", "url": "",
                       "place": world._hit(q[3].split(", ")[-1], q[1], q[0], "", 4.5)}, f"The strongest earthquake today was magnitude {q[2]:.1f}, {q[3]}."))
    if not steps:
        return "I can't reach the news right now."
    _brief_on.set()
    gen0 = A.gen

    def go():
        try:
            t0 = time.time()
            while A.state != "idle" and time.time() - t0 < 25:      # let the intro finish
                time.sleep(0.2)
            for card, line in steps:
                if A.gen != gen0:
                    return
                world.push("brief", place=card["place"], card={k: card[k] for k in ("title", "text", "src", "url")})
                time.sleep(3.6)
                if A.gen != gen0:
                    return
                t1 = time.time()
                A.say(line)
                time.sleep(max(1.5, 7 - (time.time() - t1)))      # arrive and read the card before moving on
            h = home()
            if A.gen == gen0:
                world.push("reset")
                A.say(f"That's the world. Back to you in {h[0]}." if h else "That's the world.")
        except Exception as e:
            print("[app] briefing:", e)
        finally:
            _brief_on.clear()
    threading.Thread(target=go, daemon=True).start()
    n = len(news)
    return f"World briefing. {n} {'story' if n == 1 else 'stories'} from the BBC." if n else "World briefing. No news feed right now, so just the ground shaking."


# ------------------------------------------------------------------ protocols (cues.json)
ALLOWED = {"island_status": ("text",), "lights": ("action", "colour", "brightness"), "spotify_play": ("query", "kind"), "open_app": ("name",),
           "volume": ("value",), "wait": ("ms",), "desktop": ("action", "value"), "world": ("do", "place", "layer", "on"), "app": ("do", "screen"),
           "media": ("key",), "youtube": ("query",), "duck": ("target",), "say": ("text",)}


def protocols() -> list:
    A.cues.load(force=False)
    return A.cues.data.get("cues", [])


def save_protocol(d: dict) -> dict:
    title = str(d.get("title") or "").strip()[:60]
    trig = [x.strip()[:80] for x in d.get("triggers") or [] if isinstance(x, str) and x.strip()][:20]
    if not title or not trig:
        raise ValueError("Give it a name and at least one thing to say.")
    with _lock:
        cues = protocols()
        old = next((c for c in cues if c.get("id") == d.get("id")), None) if d.get("id") else None
        kept = (old or {}).get("actions", [])
        acts = []
        for a in (d.get("actions") or [])[:20]:
            if a in kept:                       # something the editor doesn't know: leave as it was
                acts.append(a)
            elif isinstance(a, dict) and a.get("type") in ALLOWED:
                acts.append({"type": a["type"], **{k: a[k] for k in ALLOWED[a["type"]] if isinstance(a.get(k), (str, int, float, bool)) and a[k] != ""}})
        cue = dict(old or {"id": "", "match": "fuzzy", "priority": "high", "cooldown_s": 5})
        cue.update(title=title, triggers=trig, actions=acts)
        cue["response"] = {**(cue.get("response") or {"mode": "tts"}), "text": str(d.get("say") or "")[:400]}
        if not old:
            base = re.sub(r"\W+", "_", title.lower()).strip("_")[:40] or "protocol"
            ids, i = {c.get("id") for c in cues}, 2
            cue["id"] = base
            while cue["id"] in ids:
                cue["id"], i = f"{base}_{i}", i + 1
            cues.append(cue)
        else:
            cues[cues.index(old)] = cue
        A.cues.save()
        return cue


def run_protocol(cid: str):
    cue = next((c for c in protocols() if c.get("id") == cid), None)
    if not cue:
        raise ValueError("That protocol is gone.")

    def go():
        with A.lock:
            if A.state in ("thinking", "speaking"):
                A._interrupt()
            A.gen += 1
            gen, ev = A.gen, A.cancel
        A.set_state("thinking")
        try:
            A.run_cue(cue, gen, ev)
        finally:
            A.set_state("idle", gen)
    threading.Thread(target=go, daemon=True).start()


# ------------------------------------------------------------------ media
def spotify() -> dict:
    import spotify_ctl
    sp = spotify_ctl.client(interactive=False)
    if sp is None:
        return {"linked": False}
    try:
        c = sp.current_playback()
    except Exception as e:
        return {"linked": True, "error": str(e)[:100]}
    if not c or not c.get("item"):
        return {"linked": True, "playing": False}
    it = c["item"]
    im = (it.get("album") or {}).get("images") or []
    return {"linked": True, "playing": bool(c.get("is_playing")), "name": it.get("name", ""), "artist": ", ".join(x["name"] for x in it.get("artists") or []),
            "album": (it.get("album") or {}).get("name", ""), "art": im[0]["url"] if im else "", "pos": c.get("progress_ms") or 0,
            "len": it.get("duration_ms") or 1, "vol": (c.get("device") or {}).get("volume_percent"), "device": (c.get("device") or {}).get("name", ""),
            "shuffle": bool(c.get("shuffle_state"))}


def spotify_do(d: dict):
    import spotify_ctl
    do = d.get("do")
    if do == "link":
        threading.Thread(target=lambda: (lambda c: c and c.current_playback())(spotify_ctl.client()), daemon=True).start()
        return {"ok": True}
    if do == "search":
        return {"ok": True, "text": spotify_ctl.play(str(d.get("q") or "")[:120], "any")}
    sp = spotify_ctl.client(interactive=False)
    if sp is None:
        raise ValueError("Spotify isn't linked yet.")
    try:
        if do == "toggle":
            c = sp.current_playback()
            sp.pause_playback() if c and c.get("is_playing") else spotify_ctl._start(sp, spotify_ctl._device(sp))
        elif do == "next":
            sp.next_track()
        elif do == "prev":
            sp.previous_track()
        elif do == "seek":
            sp.seek_track(max(0, int(d.get("ms") or 0)))
        elif do == "vol":
            sp.volume(max(0, min(100, int(d.get("v") or 0))))
        elif do == "shuffle":
            sp.shuffle(bool(d.get("on")))
    except Exception as e:
        raise ValueError("Spotify needs Premium for this." if "PREMIUM" in str(e).upper() else "Spotify isn't playing anywhere. Open it once.") from e
    return {"ok": True}


# ------------------------------------------------------------------ settings
KEY_NAMES = {"groq": "Groq", "anthropic": "Claude API", "gemini": "Google Gemini", "openrouter": "OpenRouter", "nvidia": "NVIDIA",
             "spotify_client_id": "Spotify", "cloudflare": "Cloudflare Radar (DDoS)", "virustotal": "VirusTotal (links and files)"}
BATS = {"keys": "Keys.bat", "lights": "Link-Lamps.bat", "discord": "Discord-Bot.bat", "claude": "Claude-Code.bat"}


def settings() -> dict:
    try:
        k = json.loads((BASE / "keys.json").read_text(encoding="utf-8"))
    except Exception:
        k = {}
    mics = []
    try:
        import sounddevice as sd
        api = [h["name"] for h in sd.query_hostapis()]
        mics = sorted({d["name"] for d in sd.query_devices() if d["max_input_channels"] > 0 and api[d["hostapi"]] == "Windows WASAPI"})
    except Exception as e:
        print("[app] microphones:", e)
    c = A.cfg
    import hotkey
    import modes
    import updates
    return {**conf(), "wall": None, "wall_hidden": None, "keys": [{"name": n, "set": bool(k.get(i))} for i, n in KEY_NAMES.items()], "mics": mics, "mic": A.input_name, "hotkey": hotkey.label(), "update": updates.status(),
            "speed": (c.get("tts") or {}).get("speed", 1.0), "wake": (c.get("wake") or {}).get("enabled", False),
            "clap": (c.get("clap") or {}).get("enabled", True), "modes": modes.all_modes(), "autostart": _autostart(), "phone": (BASE / "phone.json").exists(),
            "tools": [i for i, f in BATS.items() if (BASE / f).exists()]}


def save_config(d: dict) -> bool:
    """Change a few known fields in config.json (old one kept as config.bak.json). True = needs a restart."""
    f = BASE / "config.json"
    with _lock:
        c = json.loads(f.read_text(encoding="utf-8"))
        restart = False
        if isinstance(d.get("speed"), (int, float)):
            v = round(max(0.7, min(1.5, float(d["speed"]))), 2)
            c.setdefault("tts", {})["speed"] = v
            A.cfg.setdefault("tts", {})["speed"] = v
            try:
                A.tts.cfg["speed"] = v
            except Exception:
                restart = True
        for k in ("wake", "clap"):
            if isinstance(d.get(k), bool):
                c.setdefault(k, {})["enabled"] = d[k]
                restart = True
        if isinstance(d.get("mic"), str) and d["mic"].strip():
            c["input_device"] = [d["mic"].strip()[:60].lower()]
            restart = True
        if isinstance(d.get("hotkey"), str):
            import hotkey
            c["hotkey"] = A.cfg["hotkey"] = hotkey.set_keys(d["hotkey"])       # works right away
        shutil.copyfile(f, BASE / "config.bak.json")
        _write(f, c)
        return restart


RUN = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _autostart(on=None):
    try:
        import winreg
    except ImportError:
        return False
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN, 0, winreg.KEY_READ | winreg.KEY_WRITE) as k:
            if on is None:
                try:
                    return bool(winreg.QueryValueEx(k, "JARVIS")[0])
                except FileNotFoundError:
                    return False
            if on:
                winreg.SetValueEx(k, "JARVIS", 0, winreg.REG_SZ,
                                  f'"{BASE / "venv" / "Scripts" / "pythonw.exe"}" "{BASE / "jarvis" / "app.py"}" --tray')
            else:
                try:
                    winreg.DeleteValue(k, "JARVIS")
                except FileNotFoundError:
                    pass
            return bool(on)
    except OSError as e:
        print("[app] autostart:", e)
        return False


# ------------------------------------------------------------------ camera wall
WALL = ["big ben", "amsterdam", "shibuya crossing", "santa monica pier", "singapore", "helsinki", "rotterdam", "golden gate bridge", "venice",
        "tower bridge", "oulu", "seoul"]


WALL_MAX = 25


def _tile(i) -> dict:
    """A camera of the user, checked now. It always gives a tile, so a broken one can be removed too."""
    import world
    c = world.cams().get(i)
    if not c:
        return {"cam": {"id": i, "name": "This camera is gone", "city": "Its owner took it off the list", "country": "", "kind": "down"}, "fav": True}
    return {"cam": world.ready(c) or {**c, "kind": "down"}, "fav": True}


def wall() -> dict:
    """The user's own cameras, and suggestions until there are six. A camera he removed leaves its place empty."""
    import world
    world.cams()
    fav, hidden = conf()["wall"][:WALL_MAX], set(conf()["wall_hidden"])
    ideas, got = 6 - len(fav) - len(hidden), {}

    def one(n):
        if n < len(fav):
            got[n] = _tile(fav[n])
            return
        g = world.geocode(WALL[n - len(fav)])
        c = world.pick_camera(g["lat"], g["lon"])[0] if g else None
        if c and c["kind"] != "link" and c["id"] not in fav and c["id"] not in hidden:
            got[n] = {"cam": c, "fav": False}
    ts = [threading.Thread(target=one, args=(n,), daemon=True) for n in range(len(fav) + (len(WALL) if ideas > 0 else 0))]
    [t.start() for t in ts]
    end = time.time() + 20
    [t.join(max(0.05, end - time.time())) for t in ts[:len(fav)]]
    ready = time.time() + 6        # suggestions are extra, his own cameras don't wait long for them
    while any(t.is_alive() for t in ts[len(fav):]) and time.time() < end and (time.time() < ready or not got) and len(got) < len(fav) + ideas:
        time.sleep(0.1)
    for n, i in enumerate(fav):
        if n not in got:        # too slow to check, still his camera
            got[n] = {"cam": {**(world.cams().get(i) or {"id": i, "name": "Camera", "city": "", "country": ""}), "kind": "down"}, "fav": True}
    return {"tiles": [got[n] for n in sorted(got)][:len(fav) + max(0, ideas)], "max": WALL_MAX}


def wall_edit(d) -> dict:
    import world
    w, hidden, i = list(conf()["wall"]), list(conf()["wall_hidden"]), str(d.get("id") or "")
    if d.get("do") == "remove":
        if not i:
            raise ValueError("Which camera?")
        save_conf(wall=[x for x in w if x != i], wall_hidden=([x for x in hidden if x != i] + [i])[-200:])
        return {"ok": True}
    if d.get("do") != "add":
        raise ValueError("unknown")
    if len(w) >= WALL_MAX and i not in w:
        raise ValueError(f"The wall is full, {WALL_MAX} cameras is the maximum. Remove one first.")
    tile = None
    if d.get("place"):
        g = world.geocode(str(d["place"])[:120])
        if not g:
            raise ValueError("I can't find that place.")
        # the closest one that isn't on the wall yet, so adding the same place again gives the next camera
        c = world.pick_camera(g["lat"], g["lon"])[0]
        if not c or c["kind"] == "link" or c["id"] in w:
            c = next((r for r in (world.ready(x) for x in world.nearest(g["lat"], g["lon"], 40) if x["id"] not in w and x["km"] < 60) if r and r["kind"] != "link"), None)
        if not c:
            raise ValueError("I found no other camera there that plays inside the app.")
        i, tile = c["id"], {"cam": c, "fav": True}
    if i not in world.cams():
        raise ValueError("I don't know that camera.")
    save_conf(wall=[x for x in w if x != i] + [i], wall_hidden=[x for x in hidden if x != i])
    return {"ok": True, "tile": tile}


# ------------------------------------------------------------------ requests
MIME = {".css": "text/css", ".js": "text/javascript", ".png": "image/png"}


def serve(h, p: str, last: dict):
    global _last_poll
    q = {k: v[0] for k, v in parse_qs(urlparse(h.path).query).items()}
    if p in ("/app", "/app/mini"):
        return h._file(UI / ("app.html" if p == "/app" else "mini.html"))
    m = re.fullmatch(r"/app/lib/([\w-]+\.(?:css|js|png))", p)
    if m:
        return h._file(UI / "app" / m.group(1), MIME[Path(m.group(1)).suffix] + ("" if p.endswith("png") else "; charset=utf-8"))
    act = p[5:]
    if act == "state":
        import songs
        import updates
        try:
            n = int(q.get("since", 0))
        except ValueError:
            n = 0
        now = time.time()
        if q.get("w") != "mini":
            _last_poll = now
        with _lock:
            ev = [e for e in _events if e["seq"] > n and now - e["t"] < 25]
        return h._json({"seq": _seq, "events": ev, "state": A.state, "level": round(min(1, _level * 5), 3), "user": last.get("user", ""),
                        "reply": last.get("reply", ""), "game": _game, "brief": _brief_on.is_set(),
                        "update": updates.available(), "song": songs.playing()})
    if act == "vitals":
        return h._json(vitals())
    if act == "checks":
        return h._json({"checks": checks(), "boot": conf()["boot"], "setup": not conf()["setup_done"]})
    if act == "lights":
        import lights
        try:
            return h._json({"lights": lights.states()})
        except Exception as e:
            return h._json({"lights": [], "error": str(e)[:160]})
    if act == "spotify":
        return h._json(spotify())
    if act == "stations":
        import world
        g = world.geocode(q.get("place", ""))
        return h._json({"place": g, "stations": world.stations_near(g["lat"], g["lon"], 24)} if g else {"error": "I can't find that place."})
    if act == "protocols":
        return h._json({"cues": protocols(), "apps": sorted((A.cfg.get("apps") or {}).keys())})
    if act == "history":
        return h._json({"rows": history(q.get("q", "")), "on": conf()["history"]})
    if act == "songs":
        import songs
        return h._json({**songs.view(), "volume": conf()["song_volume"]})
    if act == "alerts":
        return h._json({"alerts": _alerts[::-1]})
    if act == "settings":
        return h._json(settings())
    if act == "hands":
        import hands
        return h._json(hands.info())
    if act == "hands.jpg":
        import hands
        b = hands.picture()
        if not b:
            return h._json({"error": "no picture"}, 404)
        import more
        return more._send(h, 200, "image/jpeg", b)
    if act == "wall":
        return h._json(wall())
    if act == "weather":
        import world
        g = home()
        if not g:
            return h._json({})
        d = world.cached(f"wxh:{g[0]}", 900, lambda: world.http.get("https://api.open-meteo.com/v1/forecast", params={
            "latitude": g[1], "longitude": g[2], "current": "temperature_2m,apparent_temperature,wind_speed_10m,weather_code",
            "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max", "forecast_days": 3, "timezone": "auto"}).json())
        return h._json({"city": g[0], **d})
    return h._json({"error": "unknown"}, 404)


def song_file(h):
    """A song from the media screen: /app/song-file?id=boss&name=song.mp3 with the file itself as the body."""
    import songs
    q = {k: v[0] for k, v in parse_qs(urlparse(h.path).query).items()}
    try:
        return h._json({"ok": True, **songs.upload(q.get("id", ""), q.get("name", ""), h.rfile, int(h.headers.get("Content-Length") or 0))})
    except ValueError as e:
        h.close_connection = True
        return h._json({"error": str(e)[:200]}, 400)
    except Exception as e:
        print("[songs] upload:", e)
        h.close_connection = True
        return h._json({"error": "Saving that file didn't work."}, 500)


def search_image(h):
    """A picture for the Search screen, the file itself as the body."""
    import search
    q = {k: v[0] for k, v in parse_qs(urlparse(h.path).query).items()}
    try:
        return h._json(search.picture(h.rfile, int(h.headers.get("Content-Length") or 0), q.get("name", "")))
    except Exception as e:
        h.close_connection = True
        if not isinstance(e, ValueError):
            print("[search] picture:", e)
        return h._json({"error": str(e)[:200] if isinstance(e, ValueError) else "I can't read that picture."}, 200)


def post(h, p: str):
    try:
        n = int(h.headers.get("Content-Length") or 0)
        d = json.loads(h.rfile.read(n) or b"{}") if 0 <= n < 200_000 else None
        if not isinstance(d, dict):
            raise ValueError("bad request")
        return h._json(_post(p[5:], d))
    except ValueError as e:
        return h._json({"error": str(e)[:200]}, 400)
    except Exception as e:
        print(f"[app] {p}: {e}")
        return h._json({"error": str(e)[:200]}, 500)


def _post(act: str, d: dict) -> dict:
    if act == "search":
        import search
        return search.post(d)
    if act == "say":
        t = str(d.get("text") or "").strip()[:400]
        if t:
            threading.Thread(target=A.submit_text, args=(t,), daemon=True).start()
        return {"ok": True}
    if act == "talk":
        threading.Thread(target=A.toggle, daemon=True).start()
        return {"ok": True}
    if act == "window":
        if d.get("do") not in ("mini", "full", "fullscreen", "hide", "restart", "quit"):
            raise ValueError("unknown")
        return {"ok": _control({"do": d["do"]}, 2)}
    if act == "world":
        import world
        a = {k: d[k] for k in ("do", "place", "layer", "on") if k in d}
        if isinstance(d.get("point"), dict):
            pt = d["point"]
            world.push("goto", place=world._hit(str(pt.get("name", ""))[:60], float(pt["lat"]), float(pt["lon"]), str(pt.get("sub", ""))[:80],
                                                float(pt.get("zoom") or 6)))
            push("nav", screen="world")
            return {"ok": True}
        return {"ok": True, "text": world.run(a)}
    if act == "briefing":
        return {"ok": True, "text": briefing()}
    if act == "lights":
        import lights
        which = str(d.get("which") or "")
        if isinstance(d.get("rgb"), list) and len(d["rgb"]) == 3:
            return {"text": lights.rgb(*[max(0, min(255, int(x))) for x in d["rgb"]], which=which)}
        a = d.get("action")
        if a not in ("on", "off", "colour", "white", "brightness"):
            raise ValueError("unknown")
        b = d.get("brightness")
        return {"text": lights.control(a, str(d.get("colour") or ""), max(1, min(100, int(b))) if b is not None else None, which)}
    if act == "spotify":
        return spotify_do(d)
    if act == "protocol":
        if d.get("do") == "run":
            run_protocol(str(d.get("id")))
            return {"ok": True}
        if d.get("do") == "delete":
            with _lock:
                c = protocols()
                A.cues.data["cues"] = [x for x in c if x.get("id") != d.get("id")]
                A.cues.save()
            return {"ok": True}
        return {"ok": True, "cue": save_protocol(d)}
    if act == "history":
        if d.get("do") == "clear":
            with _lock:
                HIST.unlink(missing_ok=True)
        return {"ok": True}
    if act == "wall":
        return wall_edit(d)
    if act == "settings":
        restart = save_config(d) if any(k in d for k in ("speed", "wake", "clap", "mic")) else False
        if isinstance(d.get("home_city"), str) and d["home_city"].strip():
            import world
            if not world.geocode(d["home_city"]):
                raise ValueError("I can't find that city.")
        if isinstance(d.get("autostart"), bool):
            _autostart(d["autostart"])
        if isinstance(d.get("hands_speed"), (int, float)):
            d["hands_speed"] = max(0.4, min(2.5, float(d["hands_speed"])))
        if "hands_flip" in d and d["hands_flip"] not in ("", "turned", "mirror", "upside"):
            raise ValueError("unknown")
        if isinstance(d.get("hands_host"), str):
            import hands
            d["hands_host"] = d["hands_host"].strip()[:80] or DEFAULTS["hands_host"]
            hands.address(d["hands_host"])
        save_conf(**d)
        if any(k.startswith("hands") for k in d):
            _hands()
        return {"ok": True, "restart": restart}
    if act == "song":
        import songs
        do, sid = d.get("do"), str(d.get("id") or "")
        if do == "play":
            t = songs.play(sid)
            if t:
                raise ValueError(t)
        elif do == "stop":
            songs.stop()
        elif do == "save":
            return {"ok": True, "scene": songs.save(d)}
        elif do == "delete":
            songs.delete(sid)
        elif do == "remove_file":
            songs.remove_file(sid)
        else:
            raise ValueError("unknown")
        return {"ok": True}
    if act == "hotkey":
        import hotkey
        k = "right ctrl" if d.get("do") == "reset" else hotkey.record()
        save_config({"hotkey": k})
        return {"ok": True, "label": hotkey.label()}
    if act == "update":
        import updates
        return updates.install() if d.get("do") == "install" else {"ok": True, "update": updates.check()}
    if act == "tool":
        f = BATS.get(d.get("name"))
        if not f or not (BASE / f).exists():
            raise ValueError("That tool isn't there.")
        os.startfile(str(BASE / f))
        return {"ok": True}
    raise ValueError("unknown")


def start(assistant, hub):
    global A
    A = assistant
    hub.listeners.append(_on_hub)
    threading.Thread(target=_watch, daemon=True).start()
    import songs
    import updates
    songs.start(assistant)
    updates.start(_tell_update)
