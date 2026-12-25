"""Every line in the app's "Everything you can say" list has to work without an AI. Run: python tests/test_phrases.py"""
import json
import re
import sys
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "jarvis"))
import commands  # noqa: E402
import files  # noqa: E402
import main  # noqa: E402
import windows  # noqa: E402

windows.layouts = lambda: {"work": []}
cfg = {**json.loads((BASE / "config.json").read_text(encoding="utf-8")), "assistant_name": "Jarvis"}
src = (BASE / "jarvis/ui/app/phrases.js").read_text(encoding="utf-8")
part = lambda n: json.loads(re.sub(r",(\s*[\]}])", r"\1", re.search(rf"export const {n} = (\[.*?\n\]|\[.*?\]);", src, re.S).group(1)))  # noqa: E731
lines = [(g, p) for g, ps in part("GROUPS") for p in ps] + [("hint", p) for p in part("HINTS")] + [("routine " + t[0], p) for t in part("TEMPLATES") for p in t[3]]
SELF = {"Routines": lambda p: main.Assistant.ROUTINE_RE.search(p), "stop dictating": lambda p: True, "a bit more": lambda p: commands.MORE.fullmatch(p), "hands off": lambda p: True}
bad = 0
files.last.update(path=BASE / "README.md", t=9e12)
commands.last.update(acts=[{"type": "pc", "do": "volume", "by": 10}], t=9e12)
for g, p in lines:
    if g in SELF or p in SELF:
        ok = SELF.get(g, SELF.get(p))(p)
        kind = "own"
    else:
        i = commands.understand(p, cfg, "normal", False)
        ok, kind = i.kind == "actions", " + ".join(f"{a['type']}:{a.get('do') or a.get('action') or a.get('name') or a.get('query') or ''}" for a in i.actions)
    if not ok or "-v" in sys.argv:
        print("OK  " if ok else "FAIL", f"{g}: {p}  ->  {kind}")
    bad += not ok
print(f"{len(lines) - bad} of {len(lines)} phrases work")
sys.exit(bool(bad))
