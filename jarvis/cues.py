"""Cues: fixed lines Jarvis reacts to (quotes, easter eggs, routines). Lives in cues.json."""
import json
import os
import re
import time
import unicodedata
from dataclasses import dataclass

try:
    from rapidfuzz import fuzz
except ImportError:
    fuzz = None

PRIO = {"low": 0, "normal": 1, "high": 2}


@dataclass
class Match:
    cue: dict
    score: int
    trigger: str


def normalize(s):
    if not s:
        return ""
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower()
    s = s.replace("'", "")
    s = re.sub(r"[^\w\s]", " ", s)
    return re.sub(r"\s+", " ", s).strip()


def _partial(a, b):
    if fuzz:
        return int(fuzz.partial_ratio(a, b))
    return 100 if a in b else 0


class Cues:
    def __init__(self, path, log_path=None):
        self.path = path
        self.log_path = log_path
        self.data = {"version": 1, "defaults": {}, "cues": []}
        self._mtime = 0
        self._checked = 0
        self._cd = {}
        self._last = -1e9
        self.load(force=True)

    def _log(self, line):
        if not self.log_path:
            return
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(time.strftime("%Y-%m-%d %H:%M:%S ") + line + "\n")
        except Exception:
            pass

    def load(self, force=False):
        """Hot reload: re-read when the file changed (checked at most every 2 s). Broken JSON keeps the old cues."""
        now = time.time()
        if not force and now - self._checked < 2:
            return
        self._checked = now
        try:
            m = os.path.getmtime(self.path)
        except OSError:
            return
        if m == self._mtime:
            return
        try:
            with open(self.path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data.get("cues"), list):
                raise ValueError("no 'cues' list")
            self.data = data
            self._log(f"loaded {len(data['cues'])} cues")
        except Exception as e:
            self._log(f"load failed, keeping old cues: {e}")
        self._mtime = m

    def match(self, text, now=None):
        self.load()
        t = normalize(text)
        if not t:
            return None
        d = self.data.get("defaults", {})
        now = time.time() if now is None else now
        if now - self._last < d.get("global_cooldown_s", 5):
            return None
        best, best_key = None, None
        for cue in self.data.get("cues", []):
            cid = cue.get("id", "")
            if now - self._cd.get(cid, -1e9) < cue.get("cooldown_s", d.get("cooldown_s", 30)):
                continue
            mode = cue.get("match", "fuzzy")
            th = cue.get("threshold", d.get("threshold", 88))
            for trig in cue.get("triggers", []):
                n = normalize(trig)
                if mode == "regex":
                    score = 100 if re.search(trig, t) else 0
                elif mode == "exact":
                    score = 100 if n == t or f" {n} " in f" {t} " else 0
                else:
                    if len(t) < len(n):  # said less than the trigger: compare whole strings
                        score = int(fuzz.ratio(n, t)) if fuzz else (100 if n == t else 0)
                    else:
                        score = _partial(n, t)
                if score >= th:
                    key = (PRIO.get(cue.get("priority", "normal"), 1), score, len(n))
                    if best_key is None or key > best_key:
                        best, best_key = Match(cue, score, trig), key
        if best:
            self._cd[best.cue.get("id", "")] = now
            self._last = now
            self._log(f"match {best.cue.get('id')} score={best.score} trigger={best.trigger!r} text={text!r}")
        return best

    def save(self):
        tmp = self.path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
        if os.path.exists(self.path):
            bak = self.path[:-5] + ".bak.json" if self.path.endswith(".json") else self.path + ".bak"
            with open(self.path, "rb") as src, open(bak, "wb") as dst:
                dst.write(src.read())
        os.replace(tmp, self.path)
        self._mtime = os.path.getmtime(self.path)

    ADD_RE = re.compile(
        r"(?:als ik zeg|when i say|if i say)\s+(.+?)\s*[,.]?\s+(?:antwoord|zeg|say|answer|reply)\s+(.+)$", re.I)

    def add_from_text(self, utterance):
        """'als ik zeg X, antwoord Y' -> new cue, saved to cues.json (old file kept as cues.bak.json)."""
        m = self.ADD_RE.search(utterance or "")
        if not m:
            return None
        trig = m.group(1).strip(" \"'.,!?")
        resp = m.group(2).strip(" \"'.,!?")
        if not trig or not resp:
            return None
        cue = {
            "id": "user_" + re.sub(r"\W+", "_", normalize(trig))[:30] + f"_{int(time.time()) % 100000}",
            "title": "Eigen cue",
            "triggers": [trig],
            "match": "fuzzy",
            "response": {"text": resp, "mode": "tts"},
            "actions": [],
        }
        self.data.setdefault("cues", []).append(cue)
        self.save()
        self._log(f"added {cue['id']}: {trig!r} -> {resp!r}")
        return cue
