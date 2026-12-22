"""The office teams around the programmers: a real kick-off meeting, research, design and marketing.

Every line the agents 'say' in the meeting is a real model answer, and the plan the programmers get is built
from it. Gemini (if there's a key) does design, research (with Google Search) and marketing; Groq does the rest,
so the two free quotas share the load."""
import html
import json
import re
import threading
import time
import urllib.parse

import httpx

_brains = None


class Brains:
    """Pick a provider per job, fall back to the other one when it fails or is out of quota."""

    def __init__(self, groq, gemini):
        self.groq, self.gemini = groq, gemini
        self._tl = threading.local()

    @property
    def has_gemini(self):
        return bool(self.gemini and self.gemini.ready)

    def write(self, messages, prefer="groq", json_mode=False, max_tokens=4000, model_hint="120b", search=False):
        """Automatic model picking: the preferred brain first, then every other free brain that still has room
        (Gemini, Groq, OpenRouter, NVIDIA), and only when all of them are out: Claude on the subscription."""
        import extra_brains
        free = ["gemini", "groq", "openrouter", "nvidia"]
        order = ([prefer] if prefer in free else []) + [p for p in free if p != prefer]
        last = None
        for p in order:
            try:
                if p in ("openrouter", "nvidia"):
                    if p not in extra_brains.providers():
                        continue
                    out = extra_brains.write(messages, max_tokens, order=(p,))
                    if out:
                        self._tl.who, self._tl.reasoning = extra_brains.last_model() or p, ""
                        return out
                elif p == "gemini":
                    if not self.has_gemini or getattr(self.gemini, "blocked_until", 0) > time.time():
                        continue
                    out = self.gemini.write(messages, max_tokens=max_tokens, json_mode=json_mode, search=search)
                    self._tl.who, self._tl.reasoning = "Gemini · " + (self.gemini.model or "").replace("models/", ""), self.gemini.last_reasoning()
                    return out
                elif p == "groq" and self.groq and self.groq.ready and any(self.groq._usable(m) for m in self.groq.models):
                    out = self.groq.write(messages, max_tokens=max_tokens, prefer=model_hint, json_mode=json_mode)
                    self._tl.who, self._tl.reasoning = self.groq.last_model() or "Groq", self.groq.last_reasoning()
                    return out
            except Exception as e:
                last = e
                if p == "gemini" and "429" in str(e) and self.gemini is not None:
                    self.gemini.blocked_until = time.time() + 600  # quota gone: stop asking for a while
        import claude_cli
        out = claude_cli.ask(messages, max_tokens)
        if out:
            self._tl.who, self._tl.reasoning = claude_cli.last_model(), ""
            return out
        raise RuntimeError(f"no AI available: the free models are out of quota (Claude fallback is off) ({last})")

    def who(self):
        return getattr(self._tl, "who", "")

    def reasoning(self):
        return getattr(self._tl, "reasoning", "") or ""


def brains(ctx):
    global _brains
    if _brains is None or _brains.groq is not getattr(ctx, "groq", None):
        gem = None
        try:
            import gemini
            g = gemini.Gemini(getattr(ctx, "cfg", {}) or {})
            gem = g if g.key else None
        except Exception as e:
            print("[teams] gemini unavailable:", e)
        _brains = Brains(getattr(ctx, "groq", None), gem)
        import mission
        mission.gemini = gem
    return _brains


def _json(text):
    t = re.sub(r"^```\w*\s*|\s*```$", "", (text or "").strip())
    m = re.search(r"\{.*\}", t, re.S)
    for cand in (t, m.group(0) if m else ""):
        for fix in (cand, re.sub(r",\s*([}\]])", r"\1", cand)):
            try:
                v = json.loads(fix)
                if isinstance(v, dict):
                    return v
            except Exception:
                pass
    return {}


# ------------------------------------------------------------------ kick-off meeting
ROLES = {
    "designer": ("DESIGNER", "design team: colours, fonts and animations",
                 "You are the designer. Propose the look: a colour palette (4-6 hex colours with their use), fonts "
                 "(system fonts only), the mood, and 3-5 concrete animations or micro-interactions. For non-visual "
                 "projects, propose clear output formatting instead."),
    "researcher": ("RESEARCHER", "research team: finds examples and docs",
                   "You are the researcher. Name the 2 things that are worth looking up before building (how others "
                   "solve it, pitfalls, an API detail) and give them as short web search queries."),
    "marketing": ("MARKETING", "marketing team: name, slogan and promo",
                  "You are marketing. Propose a catchy product name, a one-line slogan, the target user, and the one "
                  "feature that should feel special."),
    "planner": ("PLANNER", "lead developer: makes the plan", None),
}


def kickoff(task, lang_label, b, mission):
    """Round 1: every team speaks (in parallel). Round 2: the lead decides. Returns the meeting notes."""
    mission.emit("meeting", state="start", title="kick-off")
    for k in ("designer", "researcher", "marketing"):
        name, role, _ = ROLES[k]
        mission.agent(k, name, role, "main")
    mission.log("main", "kick-off meeting with all teams", "spawn", to="planner")
    said = {}

    def speak(k):
        name, role, brief = ROLES[k]
        fmt = ('Reply JSON only: {"say": "what you say in the meeting, 1-2 short sentences, English", '
               '"details": "your full proposal, max 120 words, English"' +
               (', "queries": ["search query 1", "search query 2"]' if k == "researcher" else "") + "}")
        try:
            out = b.write([{"role": "system", "content": f"{brief} The team builds this in {lang_label}. {fmt}"},
                           {"role": "user", "content": task}], prefer="groq", json_mode=True, max_tokens=1500,
                          model_hint="20b")
            d = _json(out)
            said[k] = d
            mission.log(k, d.get("say") or "(knikt)", "meet")
            mission.model(k, b.who())
            mission.detail(k, f"proposal ({b.who()})", d.get("details", out))
            mission.detail(k, "reasoning", b.reasoning())
        except Exception as e:
            said[k] = {}
            mission.log(k, f"couldn't join the meeting: {str(e)[:80]}", "err")

    ts = [threading.Thread(target=speak, args=(k,), daemon=True) for k in ("designer", "researcher", "marketing")]
    for t in ts:
        t.start()
        time.sleep(0.3)
    for t in ts:
        t.join(timeout=90)

    notes = {k: v for k, v in said.items() if v}
    try:
        out = b.write([{"role": "system", "content":
                        "You are the lead programmer chairing a kick-off meeting. Read the team's proposals, decide "
                        "what we do (and what we skip to keep it small and working). Reply JSON only: "
                        '{"say": "your decision as spoken in the meeting, 1-2 short sentences, English", '
                        '"decision": "the agreed direction for the programmers, max 120 words, English"}'},
                       {"role": "user", "content": f"Task: {task}\nProposals: {json.dumps(notes, ensure_ascii=False)}"}],
                      prefer="groq", json_mode=True, max_tokens=1500)
        d = _json(out)
        mission.log("planner", d.get("say") or "okay, that's the plan.", "meet")
        mission.detail("planner", "besluit kick-off", d.get("decision", out))
        notes["decision"] = d.get("decision", "")
    except Exception as e:
        mission.log("planner", f"decision failed: {str(e)[:80]}", "err")
    mission.emit("meeting", state="end")
    for k in ("designer", "marketing"):
        mission.agent_done(k, bool(notes.get(k)))
    return notes


# ------------------------------------------------------------------ research
UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) Jarvis/1.0"}


def ddg(query, n=4):
    """Free web search without a key (DuckDuckGo's HTML page)."""
    r = httpx.post("https://html.duckduckgo.com/html/", data={"q": query}, headers=UA, timeout=15, follow_redirects=True)
    out = []
    for m in re.finditer(r'class="result__a" href="([^"]+)"[^>]*>(.*?)</a>.*?class="result__snippet"[^>]*>(.*?)</a>',
                         r.text, re.S):
        url = m.group(1)
        q = urllib.parse.parse_qs(urllib.parse.urlparse(url).query).get("uddg")
        url = q[0] if q else url
        strip = lambda s: html.unescape(re.sub(r"<[^>]+>", "", s)).strip()
        out.append({"title": strip(m.group(2)), "url": url, "snippet": strip(m.group(3))})
        if len(out) >= n:
            break
    return out


def page_text(url, limit=5000):
    try:
        r = httpx.get(url, headers=UA, timeout=12, follow_redirects=True)
        t = re.sub(r"(?is)<(script|style|nav|footer|header)[^>]*>.*?</\1>", " ", r.text)
        t = html.unescape(re.sub(r"<[^>]+>", " ", t))
        return re.sub(r"\s+", " ", t)[:limit]
    except Exception:
        return ""


def research(task, queries, b, mission):
    """The researcher looks things up for real and hands the programmers short notes with sources."""
    queries = [q for q in (queries or []) if isinstance(q, str) and q.strip()][:2]
    ref_notes = []
    for u in re.findall(r"reference site: ([^)]+)\)", task or "")[:1]:
        for url in [x.strip() for x in u.split(",")][:2]:
            url = url if url.startswith("http") else "https://" + url
            mission.log("researcher", f"looking at the reference site {url}", "web")
            txt = page_text(url, 3000)
            if txt:
                ref_notes.append(f"## Reference site {url}\n{txt[:3000]}\n")
                mission.log("researcher", f"reference site read ({len(txt)} chars)", "ok")
            else:
                mission.log("researcher", f"{url} unreachable", "warn")
    if not queries and ref_notes:
        mission.agent_done("researcher", True)
        return "\n".join(ref_notes)
    if not queries:
        mission.log("researcher", "nothing to look up", "info")
        mission.agent_done("researcher", True)
        return ""
    notes = []
    for q in queries:
        mission.log("researcher", f"searching the web: {q}", "web")
        try:
            if b.has_gemini:
                ans = b.gemini.write([{"role": "user", "content":
                                       f"Research for a developer building: {task}\nQuestion: {q}\n"
                                       "Answer in max 120 words with concrete, practical facts."}],
                                     max_tokens=1200, search=True)
                src = b.gemini.sources()[:4]
                mission.model("researcher", "Gemini · " + (b.gemini.model or "").replace("models/", "") + " + Google Search")
                notes.append(f"## {q}\n{ans}\n" + "\n".join(f"- {s['title']}: {s['url']}" for s in src))
                mission.detail("researcher", f"findings: {q} (Google Search)",
                               ans + "\n\nSources:\n" + "\n".join(f"- {s['title']} {s['url']}" for s in src))
            else:
                hits = ddg(q)
                for h in hits[:3]:
                    mission.log("researcher", f"reading {h['title'][:60]}", "read")
                text = "\n\n".join(f"[{h['title']}]({h['url']})\n{h['snippet']}\n{page_text(h['url'], 2500)}"
                                   for h in hits[:2])
                ans = b.write([{"role": "system", "content": "Summarise web findings for a developer: max 120 "
                                "words of concrete, practical facts. Mention which source said what."},
                               {"role": "user", "content": f"Building: {task}\nQuestion: {q}\nPages:\n{text[:9000]}"}],
                              prefer="groq", max_tokens=1200, model_hint="20b")
                mission.model("researcher", b.who() + " + DuckDuckGo")
                notes.append(f"## {q}\n{ans}\n" + "\n".join(f"- {h['title']}: {h['url']}" for h in hits[:3]))
                mission.detail("researcher", f"findings: {q} (DuckDuckGo)", ans + "\n\nSources:\n" +
                               "\n".join(f"- {h['title']} {h['url']}" for h in hits[:3]))
            mission.log("researcher", f"done with: {q}", "ok")
        except Exception as e:
            mission.log("researcher", f"search failed: {str(e)[:100]}", "err")
    mission.log("researcher", "notes to the developers", "spawn", to="planner")
    mission.agent_done("researcher", bool(notes or ref_notes))
    return "\n\n".join(ref_notes + notes)


# ------------------------------------------------------------------ marketing (after it works)
def marketing(task, folder, files, notes, b, mission):
    mission.agent("marketing", "MARKETING", ROLES["marketing"][1], "main")
    mission.log("marketing", "writing README and promo...", "write")
    code = {}
    for n in files:
        p = folder / n
        if p.exists() and p.suffix in (".py", ".js", ".html", ".cs", ".java"):
            code[n] = p.read_text(encoding="utf-8", errors="ignore")[:3000]
    try:
        out = b.write([{"role": "system", "content":
                        "You are the marketing team. Write for the finished project. Reply JSON only: "
                        '{"readme": "README.md in markdown (name, slogan, what it is, features, how to run, controls)", '
                        '"promo": "PROMO.md in markdown (name, slogan, 50-word pitch, 3 short social posts)", '
                        '"say": "one short English sentence you say to the team"}'},
                       {"role": "user", "content": f"Task: {task}\nMeeting notes: {json.dumps(notes.get('marketing', {}))}\n"
                                                   f"Code: {json.dumps(code)[:9000]}"}],
                      prefer="nvidia", json_mode=True, max_tokens=3000)
        d = _json(out)
        for name, key in (("README.md", "readme"), ("PROMO.md", "promo")):
            if d.get(key):
                (folder / name).write_text(d[key], encoding="utf-8")
                mission.log("marketing", f"writes {name}", "write", code=d[key][:1600], file=name)
        mission.model("marketing", b.who())
        mission.detail("marketing", f"reasoning ({b.who()})", b.reasoning())
        if d.get("say"):
            mission.log("marketing", d["say"], "meet")
        mission.agent_done("marketing", True)
    except Exception as e:
        mission.log("marketing", f"promo failed: {str(e)[:100]}", "err")
        mission.agent_done("marketing", False)
