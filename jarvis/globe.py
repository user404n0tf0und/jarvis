"""What Jarvis knows about the world right now: news briefing, questions about the globe, situation reports, places he watches for you, the war room.

Only live sources that world.py and more.py already use. If a source doesn't answer he says so, he never makes up a number.
"""
import json
import re
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import appapi
import more
import world

BASE = Path(__file__).resolve().parent.parent
FILE = BASE / "zones.json"
KINDS = {"quakes": "earthquakes", "disasters": "storms and disasters", "mil": "military planes"}
_lock = threading.RLock()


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
        d = json.loads((world.UI / "data" / "places.json").read_text(encoding="utf-8"))
        g = {r[0]: r[0].lower() for r in d["places"] if r[5] > 1_500_000 and len(r[0]) > 4}
        g.update({n: n.lower() for n in d["countries"].values() if len(n) > 3 and n != "Georgia"})
        g.update(_PEOPLE)
        _gaz = (re.compile(r"\b(" + "|".join(re.escape(k) for k in sorted(g, key=len, reverse=True)) + r")\b"), g)
    return _gaz


def place_in(*texts):
    """First place a headline is about (country, big city or nationality), or None."""
    rx, g = _gazetteer()
    for t in texts:
        for m in rx.finditer(t or ""):
            p = world._load_places().get(g[m.group(1)])
            if p:
                nm = g[m.group(1)].title()
                return world._hit(nm, p[0], p[1], p[2], min(5.2, p[3]))
    return None


def _headlines(n=4):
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
    appapi.show("world") or world.open_window()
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
    A = appapi.A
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
            h = appapi.home()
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


# ------------------------------------------------------------------ what is going on around a place
def reach(g) -> int:
    """How far around a place still counts, in km: small for a city, large for a country."""
    return round(max(80, min(1800, 20000 / 2 ** float(g.get("zoom") or 9))))


def _near(g, lat, lon, km=None):
    d = world.dist_km(g["lat"], g["lon"], lat, lon)
    return d if d <= (km or reach(g)) else None


def _quakes(g=None, least=2.5):
    d = world.cached("quakes", 300, world.quakes)
    if d.get("error") and not d.get("items"):
        return None
    return sorted((q for q in d["items"] if q[2] >= least and (g is None or _near(g, q[1], q[0], max(300, reach(g))) is not None)), key=lambda q: -q[2])


def _planes(g):
    """Planes in the air around a place. One request reaches 460 km, for more it takes the world feed."""
    km = reach(g)
    d = world.flights(g["lat"], g["lon"], 6 if km <= 460 else 2)
    if not d.get("items"):
        return None if d.get("error") else []
    if km > 460 and d.get("area"):
        return None
    return [(p, x) for p in d["items"] if (x := _near(g, p[3], p[2])) is not None]


def _mil(g=None):
    d = world.cached("mil", 15, more.military)
    if d.get("error") and not d.get("items"):
        return None
    return [p for p in d["items"] if g is None or _near(g, p[3], p[2], max(250, reach(g))) is not None]


def _alarms(g=None):
    d = world.cached("disasters", 600, lambda: {"items": more.disasters()})
    if d.get("error") and not d.get("items"):
        return None
    return [x for x in d["items"] if g is None or _near(g, x["lat"], x["lon"], max(500, reach(g))) is not None or g["name"].lower() in x["country"].lower()]


def _news(g=None):
    """Headlines of the BBC, about this place when there is one."""
    try:
        rows = _headlines(12)
    except Exception as e:
        print("[globe] news:", str(e)[:100])
        return None
    return [n for n in rows if g is None or _near(g, n["place"]["lat"], n["place"]["lon"], max(400, reach(g))) is not None][:4]


def facts(g=None) -> dict:
    """All sources at once. None = that source didn't answer."""
    jobs = {"quakes": lambda: _quakes(g), "mil": lambda: _mil(g), "alarms": lambda: _alarms(g), "news": lambda: _news(g)}
    if g:
        jobs["planes"] = lambda: _planes(g)
    else:
        jobs["launch"] = lambda: next((x for x in world.cached("launches", 300, more.launches)["items"] if x["t"] > time.time()), None)

    def safe(f):
        try:
            return f()
        except Exception as e:
            print("[globe]", type(e).__name__, str(e)[:100])
            return None
    with ThreadPoolExecutor(6) as ex:
        return dict(zip(jobs, ex.map(safe, jobs.values())))


def _n(n, one, many=None):
    return f"{'no' if n == 0 else 'one' if n == 1 else n} {one if n == 1 else many or one + 's'}"


def situation() -> dict:
    """The numbers for the war room panel."""
    f = facts()
    q = f["quakes"]
    return {"t": time.time(), "mil": None if f["mil"] is None else len(f["mil"]), "quakes": None if q is None else len(q), "top": q and {"mag": q[0][2], "place": q[0][3], "lat": q[0][1], "lon": q[0][0]} or None,
            "alarms": [{k: a[k] for k in ("name", "country", "title", "red", "lat", "lon")} for a in f["alarms"] or []][:8] if f["alarms"] is not None else None,
            "news": [{"title": n["title"], "place": n["place"], "url": n["url"]} for n in f["news"] or []], "launch": f["launch"] and {k: f["launch"][k] for k in ("name", "t", "place")}, "zones": zones()}


def sitrep(place="") -> str:
    """A spoken report, with the numbers on a card."""
    g = world.geocode(place) if place else None
    if place and not g:
        return f"I couldn't find {place} on the map."
    f, say, rows = facts(g), [], []
    miss = [n for k, n in (("quakes", "the earthquake feed"), ("mil", "military traffic"), ("alarms", "the disaster feed"), ("news", "the news")) if f[k] is None]
    if g and f["planes"] is not None:
        rows.append(f"{len(f['planes'])} planes in the air")
        say.append(f"{_n(len(f['planes']), 'plane')} in the air")
    if f["mil"] is not None:
        rows.append(f"{len(f['mil'])} of them military" if g and f["planes"] is not None else f"{len(f['mil'])} military planes in the air")
        say.append(f"{_n(len(f['mil']), 'military aircraft', 'military aircraft')} on the scope" if f["mil"] or not g else "nothing military on the scope")
    if f["quakes"]:
        q = f["quakes"][0]
        rows.append(f"{len(f['quakes'])} earthquakes in a day, strongest {q[2]:.1f}: {q[3]}")
        say.append(f"{_n(len(f['quakes']), 'earthquake')} in the last day, the strongest {q[2]:.1f}" + ("" if g else f", {q[3]}"))
    elif f["quakes"] is not None and g:
        rows.append("No earthquakes in a day")
    if f["alarms"]:
        a = sorted(f["alarms"], key=lambda x: not x["red"])
        rows += [f"{x['name']}, {x['country']}" for x in a[:4]]
        say.append(f"{_n(len(a), 'active disaster')}, {a[0]['name'].lower()} in {a[0]['country']} first" if a[0]["country"] else _n(len(a), "active disaster"))
    elif f["alarms"] is not None:
        rows.append("No active disaster alerts")
    if f["news"]:
        rows += [n["title"] for n in f["news"][:3]]
    text = ". ".join(rows) + "."
    world._show("card", card={"title": f"Situation: {g['name']}" if g else "Situation: the world", "sub": f"Within {max(80, reach(g))} km" if g else "", "text": text, "img": "", "src": "adsb.lol, USGS, GDACS, BBC News", "url": "", "place": g})
    out = f"{g['name']}. " if g else "Situation report. "
    out += (". ".join(s[0].upper() + s[1:] for s in say) + "." if say else "All quiet.")
    if f["news"]:
        out += f" In the news: {f['news'][0]['title']}."
    return out + (f" I got nothing from {' and '.join(miss)}." if miss else "")


def _here(place):
    """'me', 'here' and nothing at all mean your own city."""
    if re.fullmatch(r"(?:me|us|here|my (?:house|home|city|area|location)|the house|home|this place|)", place or ""):
        h = appapi.home()
        return {"name": h[0], "lat": h[1], "lon": h[2], "sub": "", "zoom": 9} if h else None
    return world.geocode(place)


def _way(a, b):
    d = world.bearing(a["lat"], a["lon"], b[0], b[1])
    return ("north", "north-east", "east", "south-east", "south", "south-west", "west", "north-west")[round(d / 45) % 8]


def run(a: dict) -> str:
    do, place = a.get("do"), (a.get("place") or "").strip()
    if do == "sitrep":
        return sitrep(place)
    if do == "strongest":
        return strongest()
    if do == "watching":
        z = zones()
        return "I'm not watching any place. Say: keep an eye on Greece." if not z else "I'm watching " + ", ".join(f"{x['name']} for {' and '.join(KINDS[k] for k in x['kinds'])}" for x in z) + "."
    if do == "war":
        on = a.get("on", True)
        if on:
            world._show("war", on=True)
            return "War room. " + sitrep_short()
        world.push("war", on=False)
        return "Standing down."
    if do == "unwatch":
        n = unwatch(place)
        return f"I stopped watching {n}." if n else "I wasn't watching that."
    g = _here(place)
    if not g:
        return "Set your city in Settings first, then I know where here is." if not place or place in ("me", "here", "us") else f"I couldn't find {place} on the map."
    if do == "watch":
        return watch(g, a.get("kinds") or [])
    if do == "overhead":
        km = 60
        try:
            rows = sorted(((d, p) for p in world.flights(g["lat"], g["lon"], 8).get("items") or [] if (d := _near(g, p[3], p[2], km)) is not None), key=lambda x: x[0])
        except Exception:
            rows = []
        if not rows:
            return "I don't see any plane near you right now."
        d, p = rows[0]
        world._show("track", hex=p[0], place=world._hit(p[1] or "Plane", p[3], p[2], p[7] or "", 8.5))
        r = {}
        try:
            r = world.route(p[1], p[3], p[2]) if p[1] else {}
        except Exception:
            pass
        out = f"That's {(r.get('airline') + ' ') if r.get('airline') else ''}{p[1] or 'a plane without a callsign'}"
        out += f", from {r['from']} to {r['to']}" if r.get("from") and r.get("to") else ""
        return out + f". {d:.0f} kilometres {_way(g, (p[3], p[2]))} of you, at {round(p[4], -2):,} feet." + (f" There are {len(rows) - 1} more around." if len(rows) > 1 else "")
    if do == "count":
        what = a.get("what", "planes")
        rows = _mil(g) if what == "mil" else _planes(g)
        world.push("layer", layer="mil" if what == "mil" else "flights", on=True, place=g)
        world.open_window()
        if rows is None:
            return "The flight feed isn't answering for an area that big right now."
        return f"{_n(len(rows), 'military aircraft' if what == 'mil' else 'plane', 'military aircraft' if what == 'mil' else 'planes').capitalize()} around {g['name']} right now."
    if do == "quakes":
        rows = _quakes(g)
        if rows is None:
            return "The earthquake feed isn't answering."
        if not rows:
            return f"No earthquakes around {g['name']} in the last day, nothing above 2.5 anyway."
        q = rows[0]
        world._show("goto", place=world._hit(f"Magnitude {q[2]:.1f}", q[1], q[0], q[3], 6))
        world.push("layer", layer="quakes", on=True)
        return f"{_n(len(rows), 'earthquake').capitalize()} around {g['name']} in the last day. The strongest was {q[2]:.1f}, {q[3]}."
    return "I don't know that one."


def sitrep_short() -> str:
    f = facts()
    bits = [f"{len(f['mil'])} military aircraft in the air" if f["mil"] else "", _n(len([a for a in f["alarms"] if a["red"]]), "red alert") if f["alarms"] else "", f"strongest earthquake {f['quakes'][0][2]:.1f}" if f["quakes"] else ""]
    return (", ".join(b for b in bits if b) or "The feeds are quiet").capitalize() + "."


def strongest() -> str:
    rows = _quakes()
    if not rows:
        return "The earthquake feed isn't answering." if rows is None else "No earthquakes above 2.5 in the last day. Rare."
    q = rows[0]
    world._show("goto", place=world._hit(f"Magnitude {q[2]:.1f}", q[1], q[0], q[3], 5))
    world.push("layer", layer="quakes", on=True)
    h = round((time.time() - q[4]) / 3600)
    return f"Magnitude {q[2]:.1f}, {q[3]}, {'just now' if h < 1 else f'{h} hours ago' if h > 1 else 'an hour ago'}. There were {len(rows)} above 2.5 today."


# ------------------------------------------------------------------ places he keeps an eye on
def zones() -> list:
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return []


def _save(z):
    appapi._write(FILE, z)
    world.push("zones", items=z)


def watch(g, kinds) -> str:
    kinds = [k for k in kinds if k in KINDS] or ["quakes", "disasters"]
    with _lock:
        z = [x for x in zones() if x["name"].lower() != g["name"].lower()]
        if len(z) >= 12:
            return "I'm already watching twelve places. Let one go first."
        z.append({"id": int(time.time() * 1000), "name": g["name"], "lat": g["lat"], "lon": g["lon"], "zoom": g["zoom"], "km": max(150, reach(g)), "kinds": kinds})
        _save(z)
    _seen.pop(g["name"], None)
    world.push("goto", place=g)
    return f"I'm keeping an eye on {g['name']}: {' and '.join(KINDS[k] for k in kinds)}. I'll tell you when something happens."


def unwatch(name):
    with _lock:
        z = zones()
        hit = next((x for x in z if name in (x["id"], str(x["id"])) or re.sub(r"^the ", "", str(name).lower()) == re.sub(r"^the ", "", x["name"].lower())), None)
        if name in ("everything", "all", "every place") and z:
            _save([])
            return "everything"
        if hit:
            _save([x for x in z if x is not hit])
            return hit["name"]


_seen, _next = {}, 0.0


def check(alert):
    """Called every few seconds; looks at the watched places every five minutes."""
    global _next
    z, now = zones(), time.time()
    if not z or now < _next:
        return
    _next = now + 300
    for x in z:
        g, first = x, x["name"] not in _seen
        seen = _seen.setdefault(x["name"], {"ids": set(), "mil": 0.0})
        pt = lambda n, la, lo: {"name": n, "sub": x["name"], "lat": la, "lon": lo, "zoom": 6}  # noqa: E731, B023
        if "quakes" in x["kinds"]:
            for q in _quakes() or []:
                if q[2] < 4 or world.dist_km(g["lat"], g["lon"], q[1], q[0]) > x["km"] or (q[3], q[4]) in seen["ids"]:
                    continue
                seen["ids"].add((q[3], q[4]))
                if not first:
                    alert("quake", f"Magnitude {q[2]:.1f} near {x['name']}", q[3], f"You asked me to watch {x['name']}. Magnitude {q[2]:.1f} earthquake, {q[3]}.", "red" if q[2] >= 6 else "", pt(f"Magnitude {q[2]:.1f}", q[1], q[0]))
        if "disasters" in x["kinds"]:
            for d in _alarms() or []:
                if d["kind"] == "EQ" or d["id"] in seen["ids"] or world.dist_km(g["lat"], g["lon"], d["lat"], d["lon"]) > x["km"] and x["name"].lower() not in d["country"].lower():
                    continue
                seen["ids"].add(d["id"])
                if not first:
                    alert("disaster", f"{d['name']} near {x['name']}", d["title"], f"You asked me to watch {x['name']}. {d['name']}, {d['country']}.", "red" if d["red"] else "", pt(d["name"], d["lat"], d["lon"]))
        if "mil" in x["kinds"]:
            new = [p for p in _mil() or [] if p[0] not in seen["ids"] and world.dist_km(g["lat"], g["lon"], p[3], p[2]) <= x["km"]]
            seen["ids"].update(p[0] for p in new)
            if new and not first and now > seen["mil"]:
                seen["mil"] = now + 1800                # one message in half an hour is enough
                p = new[0]
                alert("mil", f"Military aircraft near {x['name']}", ", ".join(f"{q[1] or q[0]} {q[7]}".strip() for q in new[:3]), f"{_n(len(new), 'new military aircraft', 'new military aircraft').capitalize()} near {x['name']}.", "", pt(p[1] or "Aircraft", p[3], p[2]))


# ------------------------------------------------------------------ voice
def parse(t: str):
    a = lambda do, **k: {"type": "globe", "do": do, **k}  # noqa: E731
    full = lambda rx: re.fullmatch(rx, t)  # noqa: E731
    IN = r"(?:near|over|above|in|around|at|by|close to|for|on)"
    if full(r"(?:open |start |go to |enter |activate )?(?:the )?war ?room(?: mode)?(?: on)?"):
        return a("war", on=True)
    if full(r"(?:close|leave|exit|stop) (?:the )?war ?room(?: mode)?|war ?room off|stand down"):
        return a("war", on=False)
    m = full(r"(?:give me |show me |i want )?(?:a |the )?(?:situation report|sit ?rep|status report)(?: (?:on|for|of|about|in|from) (?:(?:the )?situation in )?(.+?))?(?: please)?") or \
        full(r"(?:what(?:'s| is| s) (?:happening|going on|the situation)) (?:in|with|around|near|over) (.+?)(?: right now| today)?")
    if m and (m.group(1) or "") not in ("the world", "world", "my life", "here", "this", "my pc", "my screen"):
        return a("sitrep", place=m.group(1) or "")
    if full(r"(?:what(?:'s| is| s)|which|what) (?:plane |flight |aircraft )?(?:is )?(?:that |this )?(?:plane |flight |aircraft )?(?:is )?(?:flying |that )?(?:over(?:head| me| us| my house| here)|above (?:me|us|my house)|up there)(?: right now)?|what plane (?:is|was) that|(?:any |are there (?:any )?)planes (?:overhead|above me|over my house|near me)"):
        return a("overhead", place="")
    m = full(rf"how many (?:(military) )?(?:planes|flights|aircraft|airplanes|jets) (?:are |fly |are there |are flying |are in the air )*(?:right now )?{IN} (.+?)(?: right now| now)?") or \
        full(rf"(?:are there |do you see )?any (?:(military) )(?:planes|flights|aircraft|jets) {IN} (.+?)(?: right now| now)?")
    if m:
        return a("count", what="mil" if m.group(1) else "planes", place=m.group(2))
    if full(r"(?:(?:what(?:'s| is| s| was)|show me|where was) )?(?:the )?(?:strongest|biggest|largest|heaviest) (?:earth)?quake(?: (?:today|right now|in the world|of today|of the day|in the last day|lately|recently))*"):
        return a("strongest")
    m = full(rf"(?:(?:were|was|are|is|have) there (?:been )?)?(?:any |an |how many )?(?:earth)?quakes?(?: (?:were|are) there)? (?:near|in|around|at|close to) (.+?)(?: today| lately| recently| right now)?")
    if m and not t.startswith(("earthquake", "quake")):
        return a("quakes", place=m.group(1))
    m = full(r"(?:watch|monitor|keep an eye on|keep watch (?:on|over)|guard) (.+?)(?: for (.+))?") or None
    alarm = full(rf"(?:alert|warn|tell|notify) me (?:about|of|for|when there(?:'s| is| are| s)|if there(?:'s| is| are| s)) (?:an? |any )?(.+?) {IN} (.+)")
    if alarm or m and (m.group(2) or t.startswith(("monitor", "keep"))) and not re.search(r"\b(?:movie|film|video|youtube|netflix|episode|spotify|pc|cpu|gpu|it|this|that|me|time)\b", m.group(1)):
        what, place = (alarm.group(1), alarm.group(2)) if alarm else (m.group(2) or "", m.group(1))
        kinds = [k for k, rx in (("quakes", r"quake|anything|everything"), ("disasters", r"storm|flood|volcano|disaster|hurricane|tsunami|fire|anything|everything"), ("mil", r"military|jets?|planes|aircraft|anything|everything")) if re.search(rx, what)]
        if kinds or not what:
            return a("watch", place=place, kinds=kinds)
    m = full(r"stop (?:watching|monitoring|keeping an eye on) (.+)|forget about watching (.+)")
    if m:
        return a("unwatch", place=m.group(1) or m.group(2))
    if full(r"what (?:places |zones )?are you (?:watching|monitoring|keeping an eye on)|(?:show |list )?(?:my |the )?watch ?(?:list|zones)"):
        return a("watching")
    return None
