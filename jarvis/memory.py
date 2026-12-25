"""What Jarvis remembers about you: short facts in memory.json on this PC. You can see and delete all of it in Settings."""
import json
import re
import threading
import time
from pathlib import Path

from rapidfuzz import fuzz

BASE = Path(__file__).resolve().parent.parent
FILE = BASE / "memory.json"
MOST = 200
_lock = threading.RLock()
SECRET = re.compile(r"\b(?:passwords?|wachtwoord|pin(?: ?code)?|passcode|cvc|cvv|bsn|iban|api key|token|seed phrase|recovery code|2fa|credit card|card number)\b.*\S|\b(?:\d[ -]?){12,}\b|\b(?:sk|gsk|nvapi|ghp)[-_]\w{8,}", re.I)
STOP = set("a an the is are was were be my your his i you me it that this to of in on at for and or do does what when where who how which with about have has he she they we s".split())


def facts() -> list:
    try:
        return json.loads(FILE.read_text(encoding="utf-8")).get("facts", [])
    except (OSError, ValueError, AttributeError):
        return []


def _save(rows):
    tmp = FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps({"facts": rows[-MOST:]}, indent=1, ensure_ascii=False), encoding="utf-8")
    tmp.replace(FILE)


def _words(s):
    return {w for w in re.findall(r"[^\W_]+", s.lower()) if w not in STOP}


def add(text: str) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip(" .,")[:300]
    if len(text) < 4:
        return "Remember what?"
    if SECRET.search(text):
        return "I don't keep passwords, codes or card numbers. Use a password manager for that."
    text = text[0].upper() + text[1:]
    with _lock:
        rows = facts()
        for r in rows:
            if fuzz.ratio(r["text"].lower(), text.lower()) > 92:
                return "I knew that already."
        # a new answer to the same thing replaces the old one: "my favourite game is X"
        m = re.match(r"(my .+? (?:is|are)) ", text, re.I)
        if m:
            rows = [r for r in rows if not r["text"].lower().startswith(m.group(1).lower() + " ")]
        rows.append({"id": max([int(time.time() * 1000)] + [r["id"] + 1 for r in rows]), "text": text, "t": round(time.time())})
        _save(rows)
    return "I'll remember that."


def remove(fid) -> bool:
    with _lock:
        rows = facts()
        left = [r for r in rows if r["id"] != fid]
        _save(left)
        return len(left) < len(rows)


def clear():
    with _lock:
        _save([])


def _best(q, rows, least=60):
    hits = sorted(((fuzz.token_set_ratio(" ".join(_words(q)), " ".join(_words(r["text"]))), r) for r in rows if _words(q) & _words(r["text"])), key=lambda x: -x[0])
    return [r for s, r in hits if s >= least]


def forget(q: str) -> str:
    hit = _best(q, facts())
    if not hit:
        return "I didn't know that in the first place."
    remove(hit[0]["id"])
    return f"Forgotten: {hit[0]['text']}."


def about(q: str, most=12) -> list:
    """The facts that matter for this question: what fits first, then the newest."""
    rows = facts()
    hit = _best(q, rows, 30)
    return [r["text"] for r in (hit + [r for r in reversed(rows) if r not in hit])[:most]]


def spoken() -> str:
    rows = facts()
    if not rows:
        return "Nothing yet. Say: remember that, and then whatever you want me to know."
    show = [r["text"] for r in rows[-5:]]
    return f"I know {len(rows)} thing{'s' if len(rows) != 1 else ''} about you. " + ". ".join(show) + "." + (" The rest is in Settings." if len(rows) > 5 else "")


def talked(q: str, most=6) -> list:
    """Look back in old conversations: [(when, you, jarvis)]."""
    import appapi
    want = _words(q) - {"talk", "talked", "said", "say", "told", "ask", "asked", "yesterday", "remember", "discuss", "tell", "did", "last", "time"}
    out = []
    for r in appapi.history("", 1500):
        n = len(want & _words(r.get("user", "") + " " + r.get("jarvis", "")))
        if n and n >= max(1, len(want) // 2):
            out.append((n, r["t"], r.get("user", ""), r.get("jarvis", "")))
    out.sort(key=lambda x: (-x[0], -x[1]))
    return [x[1:] for x in out[:most]]


def parse(t: str, raw: str):
    a = lambda do, **k: {"type": "memory", "do": do, **k}  # noqa: E731
    m = re.fullmatch(r"(?:please )?(?:remember|don'?t forget|keep in mind|note)(?: that| this)? (.+)", t)
    if m and not re.match(r"(?:when|what|who|how|where|the last|to )", m.group(1)):
        s = re.search(r"\b(?:remember|forget|in mind|note)(?: that| this)?[,:]? (.+)$", raw or "", re.I)
        return a("add", text=(s.group(1) if s else m.group(1)))
    if re.fullmatch(r"what do you (?:know|remember)(?: about me)?|what have you (?:remembered|learned)(?: about me)?|(?:show|open)(?: me)? your memory", t):
        return a("list")
    if re.fullmatch(r"forget (?:everything|all)(?: (?:about me|you know(?: about me)?))?|(?:clear|wipe|erase) your memory", t):
        return {"type": "pc", "do": "forget_all"}
    m = re.fullmatch(r"forget (?:that |about |the fact that )(.+)", t)
    return a("forget", text=m.group(1)) if m else None


def run(a: dict) -> str:
    do = a.get("do")
    return add(a.get("text", "")) if do == "add" else forget(a.get("text", "")) if do == "forget" else spoken()


TOOL = {"type": "function", "function": {
    "name": "memory",
    "description": "Your long-term memory. do=add: keep one lasting fact about the user when he tells you something worth knowing next month (a name, a preference, a plan); never passwords, codes or health. "
                   "do=recall: look back in old conversations (text = what to look for). do=forget: drop a fact.",
    "parameters": {"type": "object", "properties": {"do": {"type": "string", "enum": ["add", "recall", "forget"]}, "text": {"type": "string"}}, "required": ["do", "text"]}}}
