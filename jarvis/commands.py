"""From a sentence to actions: several commands in one go, 'again', and 'a bit more'. The router looks at one command at a time."""
import re

from router import Intent, normalize, route

GREEDY = re.compile(r"^(?:please |can you |could you )?(?:type|write|say|dictate|google|ask|search|remember|don'?t forget|build|make me|create|add|note|translate|rename|new (?:routine|protocol)|(?:make|create) (?:a )?(?:routine|protocol)|"
                    r"when i say|if i say|take over|use my|do it|take control|show me how|explain|tell|why|what|who|how|when|where|is|are|does|do i|should)\b", re.I)
CUT = re.compile(r"\s*(?:,\s*(?:and\s+)?(?:then\s+)?|;\s*|\.\s+(?=\w)|\s+(?:and\s+then|and\s+also|and|then|after\s+that|also)\s+)(?=\S)", re.I)
MORE = re.compile(r"(?:(?:a )?(?:bit|little)(?: bit)? )?more|(?:a )?(?:bit|little)(?: bit)? more|even more|keep going|more please")
AGAIN = re.compile(r"(?:do (?:it|that) )?(?:again|once more|one more time)|repeat (?:it|that)|same (?:again|thing)")
last = {"acts": [], "t": 0.0}
VERB = r"(?:open|close|start|launch|minimi[sz]e|maximi[sz]e|mute|unmute|show)"


def pieces(raw: str) -> list:
    """'open Steam, play some Queen and turn the lights off' -> three commands. Text you want typed stays whole."""
    out, rest = [], raw.strip()
    while rest:
        if GREEDY.match(rest):
            out.append(rest)
            break
        m = CUT.search(rest)
        if not m:
            out.append(rest)
            break
        out.append(rest[:m.start()].strip())
        rest = rest[m.end():].strip()
    # "open steam and discord": the second one borrows the verb
    for i in range(1, len(out)):
        v = re.match(VERB, out[i - 1], re.I)
        if v and len(out[i].split()) <= 3 and not re.match(r"(?:" + VERB[3:-1] + r"|play|turn|switch|pause|stop|next|lock|sleep|scroll|press|click|set|put|move|take|go|volume|louder|quieter|lights?|copy|paste|save|undo|find|snap)\b", out[i], re.I):
            out[i] = v.group(0) + " " + out[i]
    return [p for p in out if p]


def understand(text: str, cfg: dict, mode: str, pending: bool) -> Intent:
    import time
    names = [cfg.get("assistant_name", "Jarvis")] + list(cfg.get("name_aliases", []))
    t = normalize(text, names)
    if not pending and mode == "normal" and last["acts"] and time.time() - last["t"] < 600:
        if AGAIN.fullmatch(t):
            return Intent("actions", actions=[dict(a) for a in last["acts"]])
        if MORE.fullmatch(t):
            again = [a for a in last["acts"] if a.get("by") or a.get("delta") or a.get("do") == "scroll"]
            if again and time.time() - last["t"] < 60:
                return _done(Intent("actions", actions=[dict(a) for a in again]))
    raw = re.sub(rf"^\W*(?:(?:hey|hi|ok|okay|yo)[ ,]+)?(?:{'|'.join(re.escape(n) for n in names if n)})\b[\s,.!]*", "", text, flags=re.I)
    if not pending and mode == "normal":
        parts = pieces(raw)
        if 1 < len(parts) <= 8:
            got = [route(p, cfg, mode, False) for p in parts]
            if all(g.kind == "actions" for g in got):
                asks = [g.prompt for g in got if g.confirm]
                return _done(Intent("actions", actions=[a for g in got for a in g.actions], reply=" ".join(g.reply for g in got if g.reply), confirm=bool(asks), prompt=" ".join(asks)))
    return _done(route(raw if raw.strip() or t else text, cfg, mode, pending))


def _done(i: Intent) -> Intent:
    import time
    if i.kind == "actions" and not any(a.get("do") in ("dictate", "add", "forget_all") for a in i.actions):
        last.update(acts=i.actions, t=time.time())
    return i
