"""Turns an utterance into an Intent: a mode switch, a whitelisted action, or plain chat.

Everything that touches the PC is matched here with fixed patterns, so a small
language model never decides which command to run.
"""
import re
from dataclasses import dataclass, field

from rapidfuzz import fuzz, process

WILD_PHRASES = ["wild mode", "go wild", "safeties off", "disengage safeties", "disengage the safeties"]
NORMAL_PHRASES = [
    "normal mode", "back to normal", "behave", "safeties on", "engage safeties",
    "engage the safeties", "stand down",
]
YES = {"yes", "yeah", "yep", "yup", "sure", "confirm", "do it", "go ahead", "ja", "jawel",
       "doe maar", "affirmative", "okay do it", "ok", "okay", "please do", "yes please"}
NO = {"no", "nope", "cancel", "stop", "never mind", "nevermind", "nee", "abort", "negative"}

NUM_WORDS = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5,
             "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "fifteen": 15,
             "twenty": 20, "thirty": 30}


@dataclass
class Intent:
    kind: str  # empty | mode | confirm_yes | confirm_no | actions | blocked | chat
    actions: list = field(default_factory=list)
    reply: str = ""
    confirm: bool = False
    prompt: str = ""
    mode: str = ""


def normalize(text: str, names) -> str:
    t = text.lower().strip()
    t = re.sub(r"[^\w\s'%]", " ", t)
    t = re.sub(r"\s+", " ", t).strip()
    alt = "|".join(re.escape(n.lower()) for n in names if n)
    if alt:
        t = re.sub(rf"^(?:(?:hey|hi|ok|okay|yo)\s+)?(?:{alt})\b\s*", "", t)
        t = re.sub(rf"\s*\b(?:{alt})$", "", t)
    return t.strip()


def _has(t: str, phrase: str) -> bool:
    return re.search(rf"\b{re.escape(phrase)}\b", t) is not None


def best_app(name: str, apps: dict):
    if not apps:
        return None
    r = process.extractOne(name, list(apps.keys()), scorer=fuzz.WRatio, score_cutoff=78)
    return r[0] if r else None


def _amount(s: str):
    s = s.strip()
    return int(s) if s.isdigit() else NUM_WORDS.get(s)


def route(text: str, cfg: dict, mode: str, pending: bool) -> Intent:
    names = [cfg.get("assistant_name", "Nova")] + list(cfg.get("name_aliases", []))
    t = normalize(text, names)
    words = t.split()
    if not t:
        return Intent("empty")

    if pending:
        if t in YES or (words and len(words) <= 5 and words[0] in {"yes", "yeah", "yep", "ja", "sure", "confirm", "okay", "ok"}):
            return Intent("confirm_yes")
        if t in NO or (words and words[0] in {"no", "nope", "nee", "cancel"}):
            return Intent("confirm_no")

    # Mode switches (short utterances only, so normal sentences never trigger them)
    if len(words) <= 6:
        if any(_has(t, p) for p in WILD_PHRASES):
            return Intent("mode", mode="wild")
        if any(_has(t, p) for p in NORMAL_PHRASES):
            return Intent("mode", mode="normal")

    found = _match_command(t, words, cfg, text)
    if found is not None:
        if mode == "wild":
            return Intent("blocked", reply="I'm chat only in wild mode. Say normal mode first.")
        return found
    return Intent("chat")


def _act(*actions, reply="", confirm=False, prompt="") -> Intent:
    return Intent("actions", actions=list(actions), reply=reply, confirm=confirm, prompt=prompt)


def _safe(name, fn):
    """One broken module must not take the others down with it."""
    try:
        return fn()
    except Exception as e:
        print(f"[{name}] parse: {type(e).__name__}: {e}")
        return None


MUSIC = r"(?:the |this |that |my )?(?:music|song|track|spotify|video|playback|it|this|that)"
SPOTIFY = {
    "now": r"what(?:'s| is| s) (?:this song|playing|this track|this called|the name of this song|on)(?: right now| now| on spotify)?|(?:what|which) (?:song|track|music) (?:is|'s) (?:this|that|playing)(?: right now| now)?|who (?:sings|made|is) this(?: song)?|name (?:of )?(?:this|that) song",
    "like": r"(?:like|love|save|heart|favou?rite) (?:this|that|the) (?:song|track|one)|add (?:this|it)(?: song)? to my (?:liked|favou?rite)(?: songs)?|i (?:like|love) this(?: song| one)?",
    "shuffle_on": r"shuffle(?: (?:on|my music|the music|it|everything))?|(?:turn on|enable) shuffle", "shuffle_off": r"shuffle off|(?:turn off|disable|stop) shuffl(?:e|ing)",
    "repeat_on": r"repeat (?:this|the|that)(?: song| track| one)?|(?:put (?:this|it) on|turn on) repeat|loop (?:this|it)(?: song)?", "repeat_off": r"(?:repeat|loop) off|(?:turn off|stop) (?:repeat(?:ing)?|loop(?:ing)?)",
    "liked": r"play (?:my )?(?:liked songs|likes|favou?rites|favou?rite songs)", "resume": r"play (?:some |my |the |us some )?(?:music|songs?|tunes|something|spotify)|(?:put|turn) (?:some |the )?music on|music(?: on| please)?",
}


def _match_command(t: str, words: list, cfg: dict, raw: str = ""):
    # 0) the app's own screens, mini mode, world briefing
    import appapi
    import globe
    import memory
    import pc
    import think
    import world
    if t in ("open", "show", "start", "open up") and re.search(r"\w+\W+\w", raw):       # "open Jarvis": the name itself was cut off
        return _act({"type": "app", "do": "nav", "screen": "home"})
    p = _safe("pc", lambda: pc.wheel(t, raw))
    if p:
        return _act(p)
    g = _safe("globe", lambda: globe.parse(t))
    if g:
        return _act(g)
    ap = _safe("app", lambda: appapi.parse(t))
    if ap:
        return _act(ap)
    # JARVIS World: globe, cameras, flights, ships, radio, attack map
    w = _safe("world", lambda: world.parse(t))
    if w:
        return _act(w)

    m = _safe("memory", lambda: memory.parse(t, raw))
    if m:
        q = pc.risk(m)
        return _act(m, confirm=bool(q), prompt=q or "")
    for do, rx in SPOTIFY.items():
        if re.fullmatch(rx, t):
            return _act({"type": "spotify", "do": do})
    m = re.fullmatch(r"(?:queue|add to (?:the |my )?queue|put in the queue|play next) (.+)|(?:queue up|add) (.+) (?:to (?:the |my )?queue|next)", t)
    if m:
        return _act({"type": "spotify", "do": "queue", "query": m.group(1) or m.group(2)})
    p = _safe("pc", lambda: pc.parse(t, raw, cfg))
    if p:
        q = _safe("pc", lambda: pc.risk(p))
        return _act(p, confirm=bool(q), prompt=q or "")
    say = _safe("think", lambda: think.quick(t, raw, cfg.get("assistant_name", "Jarvis")))
    if say:
        return _act({"type": "say", "text": say})

    # 6y) steam & discord
    if "steam" in t:
        m = re.search(r"\b(?:installeer|install|download)\s+(.+?)\s+(?:op|on|via|van|from)\s+steam\b", t)
        if m:
            return _act({"type": "steam", "action": "install", "game": m.group(1).strip()})
        m = re.search(r"\b(?:start|speel|launch|run|open|play)\s+(.+?)\s+(?:op|on|via|in)\s+steam\b", t)
        if m:
            return _act({"type": "steam", "action": "run", "game": m.group(1).strip()})
    if "discord" in t:
        if re.search(r"\b(un)?mute|demp|microfoon|mic\b", t):
            return _act({"type": "discord", "action": "mute"})
        if re.search(r"\b(un)?deafen|doof|koptelefoon|headset\b", t):
            return _act({"type": "discord", "action": "deafen"})
        if re.search(r"\b(dm|dms|berichten|messages)\b", t):
            return _act({"type": "discord", "action": "dms"})
        m = re.search(r"\b(?:ga naar|open|go to|naar|switch to)\s+(.+?)\s+(?:op|on|in)\s+discord\b", t) or \
            re.search(r"\bdiscord\s+(?:naar|to|open)\s+(.+)$", t)
        if m and m.group(1) not in ("discord",):
            return _act({"type": "discord", "action": "goto", "target": m.group(1).strip()})

    apps = cfg.get("apps", {})

    # 1) user macros (fuzzy, so "open the chernobyl control rooms" still matches)
    best = None
    for m in cfg.get("macros", []):
        for p in m.get("phrases", []):
            pn = normalize(p, [cfg.get("assistant_name", "Nova")] + list(cfg.get("name_aliases", [])))
            if len(words) > len(pn.split()) + 4 or len(t) < len(pn) * .6:
                continue
            score = fuzz.WRatio(t, pn)
            if score >= 88 and (best is None or score > best[0]):
                best = (score, m)
    if best:
        m = best[1]
        return _act(*m.get("actions", []), reply=m.get("reply", ""),
                    confirm=m.get("confirm", False), prompt=m.get("confirm_prompt", "Are you sure?"))

    # 2) timers
    m = (re.search(r"\btimer (?:for |of )?(\w+) (second|minute|hour)s?\b", t)
         or re.search(r"\b(\w+) (second|minute|hour)s? timer\b", t))
    if m:
        n = _amount(m.group(1))
        if n:
            mult = {"second": 1, "minute": 60, "hour": 3600}[m.group(2)]
            return _act({"type": "timer", "seconds": n * mult})

    # 4) media keys
    if re.fullmatch(rf"(?:play|resume|pause|stop|continue|unpause|play pause)|(?:pause|stop|resume|play|continue|unpause) {MUSIC}|(?:shut up|stop) spotify|music off", t):
        return _act({"type": "media", "key": "play/pause media"})
    if re.fullmatch(r"(?:next|skip)(?: (?:the|this|that|it))?(?: (?:song|track|one|video|please))?|next one|(?:i don'?t like|i hate) this(?: song| one)?|(?:play )?something else|(?:play )?(?:a|another) (?:different )?(?:song|one)", t):
        return _act({"type": "media", "key": "next track"})
    m = re.fullmatch(r"skip (\w+) (?:songs?|tracks?)", t)
    if m and _amount(m.group(1)):
        return _act(*[{"type": "media", "key": "next track"}] * min(10, _amount(m.group(1))))
    if re.fullmatch(r"(?:previous|last|go back)(?: (?:a |one )?(?:song|track|one))?|(?:play )?(?:the )?(?:previous|last) (?:song|track|one)(?: again)?", t):
        return _act({"type": "media", "key": "previous track"}, {"type": "media", "key": "previous track"})
    if re.fullmatch(r"(?:restart|replay) (?:the |this )?(?:song|track)|(?:play )?(?:it|this|the song|this song) from the (?:start|beginning)|(?:play )?(?:that|this) (?:song )?again|start (?:this|the) song over", t):
        return _act({"type": "media", "key": "previous track"})

    # 5) info
    if re.search(r"\bwhat(?:'s| is)? (?:the )?time\b|\bwhat time is it\b", t):
        return _act({"type": "time"})
    if re.search(r"\bwhat(?:'s| is)? (?:the )?(?:date|day)\b|\bwhat day is it\b|\btoday's date\b", t):
        return _act({"type": "date"})
    if re.search(r"\b(?:gpu|graphics card|video card) (?:temp|temperature)\b|\bhow hot\b|"
                 r"\b(?:hardware|system) status\b|\bhow is my (?:pc|computer|gpu)\b", t):
        return _act({"type": "hw_status"})

    # 7) open / launch (any target), start / run (only if it is a known app)
    # upgrade an existing project: "voeg een grid toe aan de snake game", "add a highscore to snake",
    # "verbeter snake game met een mooie ui"
    import builder as _b
    eng = "claude" if _b.wants_claude(t) else ""
    tc = _b.strip_claude(t) if eng else t
    m = re.search(r"\b(?:maak|bouw|make|build|geef)\s+(?:een |a |an )?(.+?)\s+(?:voor|for)\s+(?:de |het |mijn |m'n |the |my )?(.+)$", tc)
    if m:
        import builder
        if builder.project_exists(m.group(2)):
            return _act({"type": "upgrade_code", "change": "Make " + m.group(1), "project": m.group(2).strip(), "engine": eng})
    m = re.search(r"\b(?:ga verder met|werk verder aan|continue|keep working on)\s+(?:de |het |mijn |m'n |the |my )?"
                  r"(.+?)(?:\s*[,.]?\s+(?:en|and)\s+(.+))?$", tc)
    if m:
        return _act({"type": "upgrade_code", "change": m.group(2) or "Improve it", "project": m.group(1).strip(),
                     "engine": eng})
    m = re.search(r"\bvoeg\s+(.+?)\s+toe(?:\s+aan\s+(?:de |het |mijn |m'n )?(.+))?$", tc) or \
        re.search(r"\badd\s+(.+?)\s+to\s+(?:the |my )?(.+)$", tc)
    if m:
        return _act({"type": "upgrade_code", "change": "Add " + m.group(1), "project": (m.group(2) or "").strip(),
                     "engine": eng})
    m = re.search(r"\b(?:verbeter|upgrade|improve|update|pas)\s+(?:de |het |mijn |m'n |the |my )?(.+?)"
                  r"(?:\s+aan)?\s+(?:met|with|zodat|so that|door|:)\s+(.+)$", tc)
    if m:
        return _act({"type": "upgrade_code", "change": m.group(2), "project": m.group(1).strip(), "engine": eng})

    if re.search(r"\b(?:bouw\w*|maak|maken|build|make|code|coden|programmeer\w*|schrijf|schrijven|creeer|create)\b", t):
        m = re.search(r"\b(?:een|a|an)\s+((?:\w+\s+){0,4}?\w*?(?:game|spel|spelletje|app|programma|script|tool|website|site|bot|calculator|rekenmachine)\b)", t)
        if m:
            what = re.sub(r"\b(?:in|met|with)\s+python\b", "", m.group(1)).strip()
            refs = [f"{d}.{tld}" for d, tld in re.findall(
                r"\b(?:like|zoals|als|similar to|lijkt op|style of|stijl van)\s+(?:de |the )?([a-z0-9-]+) "
                r"(com|io|nl|dev|net|org|ai|co|be|de)\b", t)]
            task = tc + (" (look and feel like the reference site: " + ", ".join(refs) + ")" if refs else "")
            return _act({"type": "build_code", "task": task, "name": " ".join(what.split()[:3]), "engine": eng})
    m = re.match(r"^(?:play|speel|zet)\s+(.+?)\s+(?:on|op)\s+youtube(?:\s+(?:af|op))?$", t) or \
        re.match(r"^youtube\s+(.+)$", t)
    if m:
        return _act({"type": "youtube", "query": m.group(1)})
    m = re.match(r"^(?:google|zoek op google(?: naar)?|search google for)\s+(.+)$", t)
    if m:
        return _act({"type": "google", "query": m.group(1)})
    m = re.match(r"^(?:ask|vraag(?: aan)?)\s+claude\s+(?:of |om |naar |to |if |whether )?(.+)$", t)
    if m:
        return _act({"type": "ask_claude", "question": m.group(1)},
                    reply="I've lined it up for Claude. Press Enter.")
    m = re.match(r"^(?:please )?(open|launch|start|run)(?: up)? (?:the |my )?(.+)$", t)
    if m and re.search(r"\b(and|en|then|daarna)\b", m.group(2)):
        m = None  # compound request: Groq handles it
    if m:
        verb, target = m.group(1), m.group(2).strip()
        if verb in ("open", "launch") or best_app(target, apps):
            return _act({"type": "open_app", "name": target})

    # 6z) windows: "minimize claude", "maximaliseer spotify", "verplaats claude naar rechts", "zet discord op het andere scherm"
    m = re.match(r"^(minimi[sz]e|minimali[sz]eer|verberg|hide|maximi[sz]e|maximali[sz]eer|herstel|restore|"
                 r"sluit|close|verplaats|move|schuif|zet|put|snap)\s+(?:de |het |the |my |mijn )?(.+?)"
                 r"(?:\s+(?:naar|to|op|on|in|aan)\s+(?:de |het |the |my |mijn )?(.+?))?(?:\s+(?:neer|af))?$", t)
    if m:
        import windows
        verb, app, where = m.group(1), m.group(2).strip(), (m.group(3) or "")
        act = ("minimize" if verb[:4] in ("mini", "verb", "hide") else "maximize" if verb.startswith("maxi")
               else "restore" if verb in ("herstel", "restore") else "close" if verb in ("sluit", "close") else "move")
        pos = windows.parse_pos(where) if act == "move" else None
        known = app in windows.PROC or app in (cfg.get("apps") or {})
        if known and (act != "move" or pos):
            return _act({"type": "window", "app": app, "action": act, "where": pos or ""})

    # 7a) lights: "licht uit", "enable red", "zet de lamp op blauw", "licht op 40 procent"
    if re.search(r"\b(licht|lichten|lamp|lampen|light|lights|lamps?|kleur|colou?r|enable|rgb)\b", t) and "spotify" not in t:
        import lights
        col = lights.parse_colour(t)
        pct = re.search(r"\b(\d{1,3})\s*(?:%|procent|percent)", t)
        if pct and not col:
            return _act({"type": "lights", "action": "brightness", "brightness": max(1, min(100, int(pct.group(1))))})
        if col:
            return _act({"type": "lights", "action": "white" if col == "wit" else "colour", "colour": col})
        if re.search(r"\b(uit|off|disable)\b", t):
            return _act({"type": "lights", "action": "off"})
        if re.search(r"\b(aan|on)\b", t) and re.search(r"\b(licht|lichten|lamp|lampen|light|lights|lamps?)\b", t):
            return _act({"type": "lights", "action": "on"})

    # 7b) "open spotify and play some mf doom" / "speel iets van mf doom" -> straight to Spotify
    if "youtube" not in t:
        m = re.search(r"\b(?:play|speel|zet|draai)\s+(.+)$", t)
        if m:
            q = m.group(1)
            q = re.sub(r"\s+(?:on|op|in|via|met)\s+spotify\b.*$", "", q)
            q = re.sub(r"\s+(?:af|op|aan)$", "", q)
            q = re.sub(r"^(?:some|something|iets|wat|een paar|a few|een)\s+", "", q)
            q = re.sub(r"^(?:music|muziek|songs?|nummers?|liedjes?|tracks?)\s+", "", q)
            q = re.sub(r"^(?:by|from|of|van)\s+", "", q).strip()
            if q and q not in {"music", "muziek", "something", "iets", "spotify", "it", "dat", "af"} and len(q.split()) <= 6:
                return _act({"type": "spotify_play", "query": q, "kind": "any"})

    # 8) play <something>
    m = re.match(r"^(?:please )?(?:play|put on) (.+)$", t)
    if m:
        q = m.group(1).strip()
        if len(q.split()) > 6 or re.search(r"\b(something|iets|music|muziek|some|songs?|nummer)\b", q):
            return None  # fuzzy request: let the Groq brain work out what to play
        return _act({"type": "spotify_play", "query": q})
    return None
