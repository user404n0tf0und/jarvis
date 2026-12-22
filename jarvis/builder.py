"""'Jarvis, bouw een snake game': project folder + VS Code + Claude Code (Pro plan) or Groq as fallback."""
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path.home() / "Documents" / "JarvisProjects"
NOWIN = 0x08000000


def _slug(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", (text or "project").lower()).strip("-")
    return (s[:40] or "project")


CLAUDE_RE = (r"\b(?:met|with|via|door|using|use|gebruik)\s+(?:het\s+|the\s+)?(?:team\s+)?claude\b"
             r"|\b(?:let|laat|have|get|vraag|ask)\s+(?:het\s+|the\s+)?(?:team\s+)?claude\b"
             r"|^(?:hey\s+)?claude[,:]?\s+(?:bouw|build|maak|make|code)|\bclaude[\s-](?:team|code)\b|\bteam[\s-]claude\b")


def wants_claude(text: str) -> bool:
    return bool(re.search(CLAUDE_RE, (text or "").lower()))


def strip_claude(text: str) -> str:
    t = re.sub(r"\s*\b(?:met|with|via|door|using)\s+(?:het\s+|the\s+)?claude(?:[\s-](?:team|code))?\b", "", text, flags=re.I)
    t = re.sub(r"^\s*(?:let|laat|have|get|vraag|ask)\s+(?:het\s+|the\s+)?(?:team\s+)?claude(?:[\s-]team)?\s+(?:to\s+|om\s+)?",
               "", t, flags=re.I)
    return re.sub(r"^\s*(?:hey\s+)?claude[,:]?\s+", "", t, flags=re.I).strip()


def claude_env():
    """Environment for Claude Code without API keys, so it always runs on the Claude subscription login
    and never bills API credit (an ANTHROPIC_API_KEY in the environment would take priority)."""
    env = dict(os.environ)
    for k in ("ANTHROPIC_API_KEY", "ANTHROPIC_AUTH_TOKEN", "CLAUDE_CODE_USE_BEDROCK", "CLAUDE_CODE_USE_VERTEX"):
        env.pop(k, None)
    return env


FREE_RE = r"\b(?:gratis|free|met groq|with groq|via groq|free team|gratis team)\b"


def claude_model() -> str:
    """Model Claude Code uses for builds (on the subscription). Change "claude_code_model" in config.json."""
    try:
        cfg = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text(encoding="utf-8-sig"))
        return cfg.get("claude_code_model", "claude-sonnet-5-5") or "claude-sonnet-5-5"
    except Exception:
        return "claude-sonnet-5-5"


def claude_max_turns() -> int:
    """Hard cap on Claude Code steps per build (config "claude_max_turns"), so one build can't eat the plan."""
    try:
        cfg = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text(encoding="utf-8-sig"))
        return int(cfg.get("claude_max_turns", 30))
    except Exception:
        return 30


def _claude_exe():
    saved = ""
    try:  # written by Claude-Code.bat
        saved = (Path(__file__).resolve().parent.parent / "claude_path.txt").read_text(encoding="utf-8").strip()
    except Exception:
        pass
    local = os.environ.get("LOCALAPPDATA", "")
    for c in (saved, shutil.which("claude"), str(Path.home() / ".local" / "bin" / "claude.exe"),
              str(Path(local) / "Microsoft" / "WinGet" / "Links" / "claude.exe"),
              str(Path(local) / "Programs" / "claude" / "claude.exe"),
              str(Path(os.environ.get("APPDATA", "")) / "npm" / "claude.cmd")):
        if c and os.path.exists(c):
            return c
    return None


def _open_vscode(folder: Path, file: Path | None = None):
    args = ["cmd", "/c", "code", "--disable-workspace-trust", str(folder)] + ([str(file)] if file else [])
    try:
        subprocess.Popen(args, creationflags=NOWIN)
    except Exception as e:
        print("[builder] VS Code failed:", e)


def _extract_code(text: str) -> str:
    m = re.findall(r"```[\w#+.-]*[ \t]*\n(.*?)```", text, re.S)
    if m:
        return max(m, key=len)
    t = text.strip()
    t = re.sub(r"^```[\w#+.-]*[ \t]*\n", "", t)   # opened but never closed (cut off): drop the fence line
    return re.sub(r"\n```\s*$", "", t)


def _is_cut_off(raw: str) -> bool:
    """The model opened a code block and never closed it: it ran out of room."""
    return bool(re.search(r"```[\w#+.-]*[ \t]*\n", raw)) and raw.count("```") % 2 == 1


LANG_OF = {}  # project folder -> language


def _lang(folder: Path):
    import langs
    return LANG_OF.get(str(folder)) or langs.detect_project(folder)


LAST = ROOT / ".last_project"


def project_exists(name: str) -> bool:
    want = _slug(name)
    return bool(want) and ROOT.exists() and any(d.is_dir() and (want in d.name or d.name in want) for d in ROOT.iterdir())


def find_project(name: str):
    """Project folder by (part of) its name, else the last one Jarvis built."""
    if not ROOT.exists():
        return None
    want = _slug(name) if name else ""
    dirs = sorted((d for d in ROOT.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime, reverse=True)
    if want:
        for d in dirs:
            if want in d.name or d.name in want:
                return d
        words = [w for w in want.split("-") if len(w) > 2]
        for d in dirs:
            if words and all(w in d.name for w in words[:2]):
                return d
    try:
        p = Path(LAST.read_text(encoding="utf-8").strip())
        if p.exists():
            return p
    except Exception:
        pass
    return dirs[0] if dirs else None


def upgrade(change: str, project: str, ctx, engine: str = "") -> str:
    folder = find_project(project)
    if not folder:
        return "I don't have a project to change yet. Say: build a ... first."
    import json
    import langs
    have = langs.detect_project(folder)
    want = langs.detect(change, default=have)
    if want != have:
        miss = langs.missing_tool(want)
        if miss:
            return f"I need {miss} on your PC for that."
        code = {k: v[:6000] for k, v in _existing(folder).items()}
        task = (f"Make a {langs.LANGS[want]['label']} version of this existing {langs.LANGS[have]['label']} project, with "
                f"the same features, and: {change}. Existing code for reference: {json.dumps(code)[:16000]}")
        return build(task, folder.name + "-" + want, ctx, engine, lang=want)
    LANG_OF[str(folder)] = have
    import modes
    use_claude = engine == "claude" or wants_claude(change) or (
        engine != "free" and modes.get("projects") == "claude" and not re.search(FREE_RE, (change or "").lower()))
    exe = _claude_exe() if use_claude else None
    threading.Thread(target=_run, args=(change, folder, exe, ctx, True), daemon=True).start()
    return f"Updating {folder.name}. Watch it on your second screen."


def build(task: str, name: str, ctx, engine: str = "", lang: str = "") -> str:
    import langs
    lang = lang or langs.detect(task)
    miss = langs.missing_tool(lang)
    if miss:
        return f"For {langs.LANGS[lang]['label']} I need {miss} on your PC. Install it, or say: in Python."
    folder = ROOT / _slug(name or task)
    if folder.exists():
        folder = folder.with_name(folder.name + time.strftime("-%H%M"))
    folder.mkdir(parents=True, exist_ok=True)
    try:
        LAST.write_text(str(folder), encoding="utf-8")
    except Exception:
        pass
    import modes
    use_claude = engine == "claude" or wants_claude(task) or (
        engine != "free" and modes.get("projects") == "claude" and not re.search(FREE_RE, (task or "").lower()))
    exe = _claude_exe() if use_claude else None
    LANG_OF[str(folder)] = lang
    threading.Thread(target=_run, args=(task, folder, exe, ctx), daemon=True).start()
    who = ("Claude Code" if exe else "The free Groq team") + f" is building it in {langs.LANGS[lang]['label']}"
    if use_claude and not exe:
        who = "Claude Code isn't on your PC, so the free Groq team"
    return f"Setting up {name or 'the project'} in Documents, JarvisProjects. {who}. I'll report back when it's built and tested."


def _done(ctx, text):
    try:
        import desktop
        desktop.widget_notice(text)
        if hasattr(ctx, "say"):
            ctx.say(text)
    except Exception as e:
        print("[builder]", e)


def _run(task, folder: Path, exe, ctx, upgrade_mode=False):
    import mission
    log = folder / ".jarvis-build.log"
    mission.start(f"{'UPGRADE' if upgrade_mode else 'BUILD'}: {folder.name}", folder)
    mission.detail("main", "task", task)
    try:
        LAST.write_text(str(folder), encoding="utf-8")
    except Exception:
        pass
    mission.open_hud()
    import json as _json
    import langs
    import teams
    b = teams.brains(ctx)
    notes, research_txt = {}, ""
    mission.agent("planner", "PLANNER", "lead developer: makes the plan", "main")
    try:
        notes = teams.kickoff(task, langs.LANGS[_lang(folder)]["label"], b, mission)
        mission.check()
        research_txt = teams.research(task, (notes.get("researcher") or {}).get("queries"), b, mission)
    except mission.Stopped:
        mission.finish(False, "stopped by you")
        return _done(ctx, "Mission stopped.")
    except Exception as e:
        mission.log("main", f"meeting overgeslagen: {str(e)[:100]}", "err")
    brief = ""
    if (notes.get("designer") or {}).get("details"):
        brief += "\nDesign brief (from the designer): " + notes["designer"]["details"]
    if notes.get("decision"):
        brief += "\nTeam decision from the kick-off meeting: " + notes["decision"]
    if research_txt:
        brief += "\nResearch notes (from the researcher, with sources):\n" + research_txt[:4000]
    TEAM_BRIEF[str(folder)] = brief
    if exe:
        _open_vscode(folder)
        L = langs.LANGS[_lang(folder)]
        prompt = (f"This folder already holds a working {L['label']} project (entry point {L['entry']}). Change it: "
                  f"{task}. Read the existing files first and keep everything that works. Stack: {L['brief']} "
                  f"Work alone (no subagents) and change only what is needed. Do not ask questions.") if upgrade_mode else \
                 (f"{task}. Stack: {L['brief']} Also add a short README.md. Work alone (no subagents, no Task tool) "
                  f"to keep usage low: write a short plan, build it file by file, check it once, done. Keep the "
                  f"project compact. If the task names a reference website, open it with WebFetch once and match its "
                  f"style, layout and feel (with your own content). Do not ask questions, just build it.")
        prompt += brief
        cmd = [exe, "-p", prompt, "--model", claude_model(), "--max-turns", str(claude_max_turns()),
               "--output-format", "stream-json", "--verbose",
               "--permission-mode", "acceptEdits",
               "--allowedTools", "Bash(python -m py_compile:*)", "Bash(py -m py_compile:*)", "WebFetch", "WebSearch"]
        try:
            st = mission.ClaudeStream()
            result = None
            with open(log, "w", encoding="utf-8") as lf:
                # stdin closed: with an open stdin `claude -p` waits to read it first and never starts
                p = subprocess.Popen(cmd, cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                     encoding="utf-8", errors="replace", env=claude_env(), creationflags=NOWIN,
                                     stdin=subprocess.DEVNULL)
                mission.procs.append(p)
                t0 = time.time()
                for line in p.stdout:
                    lf.write(line)
                    lf.flush()
                    r = st.feed(line)
                    if r:
                        result = r
                    if time.time() - t0 > 1200:
                        p.kill()
                        break
                p.wait(timeout=30)
            ok = p.returncode == 0 and (folder / L["entry"]).exists()
            stats = {"files": len(st.files), "tools": st.tools, "agents": len(st.lanes) + 1}
            if result:
                stats.update(seconds=round((result.get("duration_ms") or 0) / 1000), turns=result.get("num_turns"))
            if ok:
                install_requirements(folder)
                ok, report = test_and_fix(task, folder, getattr(ctx, "groq", None), exe)
                if ok:
                    design_review(task, folder, getattr(ctx, "groq", None), exe)
                if ok and not upgrade_mode:
                    teams.marketing(task, folder, [p.name for p in folder.iterdir()], notes, b, mission)
                if not ok:
                    mission.agent_done("main", False)
                    mission.finish(False, f"still failing after {MAX_TRIES} tries, see TEST-REPORT.md",
                                   files=len(st.files), tools=st.tools, agents=len(st.lanes) + 1)
                    return _done(ctx, f"{folder.name} still doesn't run after {MAX_TRIES} tries. The report is in TEST-REPORT.md.")
            mission.agent_done("main", ok)
            mission.finish(ok, f"{folder.name}: {len(st.files)} files" if ok else f"Claude Code stopped without {L['entry']}",
                           **stats)
            if ok:
                url = langs.show(_lang(folder), folder)
                return _done(ctx, f"Done and tested. {folder.name} is {'updated' if upgrade_mode else 'built'}" +
                             (f" and running at {url}" if url else " and open in VS Code") + ".")
            print("[builder] claude code exit", p.returncode)
        except Exception as e:
            print("[builder] claude code failed:", e)
            mission.log("main", f"Claude Code error: {e}", "err")
        # fall through to Groq if Claude Code didn't produce anything
    try:
        groq = getattr(ctx, "groq", None)
        if not groq or not groq.ready:
            mission.finish(False, "no Claude Code and no Groq")
            return _done(ctx, "I can't build: Claude Code isn't on your PC and Groq isn't available.")
        ok, files, secs, n_agents = _groq_team(task, folder, groq, upgrade_mode)
        if install_requirements(folder):
            n_agents += 1
        tested, report = test_and_fix(task, folder, groq)
        n_agents += 1
        ok = tested
        if ok:
            design_review(task, folder, groq)
        if ok and not upgrade_mode:
            teams.marketing(task, folder, files, notes, b, mission)
        n_agents += len([k for k in ("designer", "researcher", "marketing") if notes.get(k)])
        mission.agent_done("main", ok)
        mission.finish(ok, f"{folder.name}: tested and working" if ok else f"{folder.name}: still failing after {MAX_TRIES} tries",
                       files=len(files), agents=n_agents, seconds=secs)
        import langs
        _open_vscode(folder, folder / langs.LANGS[_lang(folder)]["entry"])
        url = langs.show(_lang(folder), folder) if ok else None
        _done(ctx, (f"Done and tested. {folder.name} is running at {url}" if url else
                    f"Done and tested. {folder.name} is open in VS Code. Press F5 to run it.") if ok else
              f"{folder.name} still doesn't run after {MAX_TRIES} tries. The report is in TEST-REPORT.md.")
    except mission.Stopped:
        mission.finish(False, "stopped by you")
        _done(ctx, "Mission stopped.")
    except Exception as e:
        log.write_text(str(e), encoding="utf-8")
        mission.finish(False, str(e)[:200])
        _done(ctx, f"Build failed: {e}"[:120])


# ------------------------------------------------------------------ free team on Groq
CODER_MODELS = ["20b", "qwen", "120b"]


def _json_from(text):
    """Lenient JSON: strips code fences, finds the outer object, tolerates trailing commas. {} if hopeless."""
    import json
    t = re.sub(r"^```\w*\s*|\s*```$", "", (text or "").strip())
    for cand in (t, (re.search(r"\{.*\}", t, re.S) or [None])[0] if re.search(r"\{.*\}", t, re.S) else None):
        if not cand:
            continue
        for fix in (cand, re.sub(r",\s*([}\]])", r"\1", cand)):
            try:
                v = json.loads(fix)
                return v if isinstance(v, dict) else {}
            except Exception:
                pass
    return {}


def _existing(folder: Path):
    out = {}
    for p in sorted(folder.glob("*")):
        if p.is_file() and p.suffix in CODE_EXT and not p.name.startswith((".", "TEST-RAPPORT", "TEST-REPORT")):
            out[p.name] = p.read_text(encoding="utf-8", errors="ignore")[:12000]
    return out


class LiveFile:
    """Writes a file while the model is still generating it, a few times per second, so an open VS Code tab
    shows the code appear line by line. Only the code inside the first fenced block is written."""

    def __init__(self, path: Path, open_in_vscode=True):
        self.path, self.last, self.t, self.written = path, "", 0.0, 0
        path.write_text("", encoding="utf-8")
        if open_in_vscode:
            try:
                subprocess.Popen(["cmd", "/c", "code", "-r", "--disable-workspace-trust", str(path)], creationflags=NOWIN)
            except Exception:
                pass

    @staticmethod
    def code_part(text):
        m = re.search(r"```[\w#+.-]*[ \t]*\n", text)
        if not m:
            return ""
        body = text[m.end():]
        end = body.find("```")
        return body if end < 0 else body[:end]

    def update(self, text):
        code = self.code_part(text)
        now = time.time()
        # flush on whole lines, at most ~8x per second
        if code and now - self.t > 0.12 and code != self.last:
            cut = code.rfind("\n") + 1 or len(code)
            part = code[:cut]
            if part != self.last:
                self.path.write_text(part, encoding="utf-8")
                self.last, self.t = part, now


CODE_EXT = (".py", ".md", ".txt", ".html", ".css", ".js", ".json", ".cs", ".csproj", ".java")


TEAM_BRIEF = {}  # folder -> design brief + meeting decision + research notes


def _groq_team(task, folder: Path, groq, upgrade_mode=False):
    import langs
    L = langs.LANGS[_lang(folder)]
    """Planner -> parallel coders (one file each, different models) -> reviewer -> inspector. All real calls."""
    import json
    import py_compile
    import mission
    t0 = time.time()
    mission.log("main", "free mode: team on Groq", "sys")
    mission.agent("planner", "PLANNER", "lead developer: makes the plan", "main")
    mission.log("main", "task to PLANNER", "spawn", to="planner")
    team_brief = TEAM_BRIEF.get(str(folder), "")
    mission.log("planner", "denkt na over de opbouw...", "think")
    existing = _existing(folder) if upgrade_mode else {}
    if existing:
        mission.log("planner", "reading existing project: " + ", ".join(existing), "read")
    try:
      plan_raw = groq.write([
        {"role": "system", "content": (
            (f"You are a lead {L['label']} developer changing an EXISTING project for a team. List only the files that must "
             "change or be added; each listed file gets fully rewritten, so keep everything that already works. "
             if existing else f"You are a lead {L['label']} developer planning a small project for a team. ") +
            "Reply with JSON only: "
            '{"summary": str, "files": [{"name": "main.py", "role": "short role", "spec": "2-5 sentences: what this '
            'file does, the classes/functions/ids it defines and what it uses from the other files. No code."}]}. '
            f"Stack: {L['brief']} The entry point is always {L['entry']}. Use as few files as sensible, at most "
            f"{L['max_files']}. Define shared names, ids and functions precisely so the files fit together.")},
        {"role": "user", "content": (f"Change request: {task}\nExisting files: {json.dumps(existing)[:20000]}"
                                     if existing else task) + team_brief}], max_tokens=2500, prefer="120b", json_mode=True)
    except Exception as e:
        mission.log("planner", f"planning failed ({str(e)[:80]}), continuing with 1 file", "err")
        plan_raw = ""
    plan = _json_from(plan_raw)
    mission.model("planner", groq.last_model())
    mission.detail("planner", "reasoning", groq.last_reasoning())
    mission.detail("planner", "plan", json.dumps(plan, ensure_ascii=False, indent=2) if plan else plan_raw)
    files = [f for f in (plan.get("files") or []) if str(f.get("name", "")).endswith(CODE_EXT)
             and "/" not in str(f.get("name")) and "\\" not in str(f.get("name"))][:L["max_files"]]
    if not any(f["name"] == L["entry"] for f in files) and not (existing and files):
        files = [{"name": L["entry"], "role": "the whole program", "spec": task}]
    mission.log("planner", "plan: " + " | ".join(f"{f['name']} ({f.get('role', '')[:25]})" for f in files), "plan")
    mission.agent_done("planner", True)
    plan_txt = json.dumps({"summary": plan.get("summary", ""), "files": files}, ensure_ascii=False)

    results = {}

    def code_one(i, f):
        aid = f"coder{i}"
        if mission._stop.is_set():
            return
        model = CODER_MODELS[i % len(CODER_MODELS)]
        mission.agent(aid, f"CODER {f['name']}", f.get("role", ""), "planner")
        mission.log("planner", f"{f['name']} to CODER {i + 1}", "spawn", to=aid)
        mission.log(aid, f"writing {f['name']} with {model}...", "think")
        mission.detail(aid, "task", f"File: {f['name']}\nRole: {f.get('role', '')}\n\n{f.get('spec', '')}")
        backup = None
        try:
            target = folder / f["name"]
            backup = target.read_text(encoding="utf-8", errors="ignore") if target.exists() else None
            live = LiveFile(target, open_in_vscode=True)
            streamed = {"n": 0}

            def on_delta(txt, _f=f["name"], _aid=aid):
                live.update(txt)
                lines = txt.count("\n")
                if lines - streamed["n"] >= 25:  # progress in the HUD every 25 lines
                    streamed["n"] = lines
                    mission.log(_aid, f"typt {_f}... regel {lines}", "write")

            out = groq.write_stream([
                {"role": "system", "content": "You are one developer in a team. Write ONLY the file you are given, complete "
                 "and working, in one fenced code block, nothing else. Follow the shared plan exactly so it fits the "
                 f"other files (same ids, class names and function names). Stack: {L['brief']}"},
                {"role": "user", "content": f"Project: {task}\nShared plan: {plan_txt}{team_brief}\nYour file: {f['name']}\n"
                 f"Spec: {f.get('spec', '')}" + (f"\nCurrent version of this file (rewrite it completely with the "
                 f"change):\n{existing[f['name']]}" if f["name"] in existing else "") +
                 (f"\nOther files in the project: {json.dumps({k: v[:3000] for k, v in existing.items() if k != f['name']})}"
                  if existing else "")}], on_delta, max_tokens=16000, prefer=model)
            for more in range(3):  # cut off by the length limit: ask to continue exactly where it stopped
                if not _is_cut_off(out):
                    break
                mission.log(aid, f"{f['name']} was cut off, continuing (part {more + 2})", "write")
                tail = out[-1500:]
                cont = groq.write([
                    {"role": "system", "content": "Continue the file exactly where the text stops. Output ONLY the "
                     "remaining raw code (no fences, no repetition, no explanation), then end with ``` on its own line."},
                    {"role": "user", "content": f"File {f['name']} so far ends with:\n{tail}"}],
                    max_tokens=12000, prefer=model)
                cont = re.sub(r"^```[\w#+.-]*[ \t]*\n", "", cont.strip())
                out = out.rstrip("\n") + "\n" + cont
                live.update(out)
            code = _extract_code(out)
            (folder / f["name"]).write_text(code, encoding="utf-8")
            results[f["name"]] = code
            mission.model(aid, groq.last_model())
            mission.detail(aid, "reasoning", groq.last_reasoning())
            mission.log(aid, f"writes {f['name']} ({len(code.splitlines())} lines)", "write", code=code[:1600], file=f["name"])
            mission.detail(aid, f"result: {f['name']}", code)
            mission.agent_done(aid, True)
        except Exception as e:
            if backup is not None:
                target.write_text(backup, encoding="utf-8")  # never leave a half-typed file behind
            mission.log(aid, f"error: {e}"[:150], "err")
            mission.agent_done(aid, False)

    threads = [threading.Thread(target=code_one, args=(i, f), daemon=True) for i, f in enumerate(files)]
    for t in threads:
        t.start()
        time.sleep(0.4)
    for t in threads:
        t.join(timeout=240)
    n_agents = 1 + 1 + len(files)

    mission.check()
    py = {**{k: v for k, v in existing.items() if k.endswith(CODE_EXT[:1] + CODE_EXT[3:])},
          **{k: v for k, v in results.items() if k.endswith(CODE_EXT[:1] + CODE_EXT[3:])}}
    if len(py) > 1:
        n_agents += 1
        mission.agent("reviewer", "REVIEWER", "makes the files fit together", "main")
        mission.log("main", "everything to REVIEWER", "spawn", to="reviewer")
        mission.log("reviewer", f"reading {len(py)} files together...", "read")
        try:
            rev = groq.write([
                {"role": "system", "content": f"You review a small {L['label']} project. Check imports, names and calls between "
                 'files. Reply JSON only: {"ok": true} if it all fits, else {"ok": false, "files": {"name.py": "full corrected '
                 'file content"}} with only the files you changed.'},
                {"role": "user", "content": json.dumps(py, ensure_ascii=False)[:24000]}], max_tokens=8000, prefer="openrouter",
                json_mode=True)
            r = _json_from(rev)
            mission.model("reviewer", groq.last_model())
            mission.detail("reviewer", "reasoning", groq.last_reasoning())
            fixed = (r.get("files") or {}) if not r.get("ok") else {}
            mission.detail("reviewer", "verdict", "Everything fits together." if not fixed else
                           "Aangepast: " + ", ".join(fixed))
            for name, code in fixed.items():
                if name in py and isinstance(code, str) and len(code) > 20:
                    (folder / name).write_text(code, encoding="utf-8")
                    results[name] = code
                    mission.log("reviewer", f"bewerkt {name}", "edit", code=code[:1600], file=name)
            mission.log("reviewer", "everything fits together" if not fixed else f"{len(fixed)} file(s) improved", "ok")
            mission.agent_done("reviewer", True)
        except Exception as e:
            mission.log("reviewer", f"review failed: {e}"[:150], "err")
            mission.agent_done("reviewer", False)

    n_agents += 1
    mission.agent("inspector", "INSPECTOR", "checks syntax", "main")
    mission.log("main", "to INSPECTOR", "spawn", to="inspector")
    ok = (folder / L["entry"]).exists() and bool(results)
    for name in [k for k in py if k.endswith(".py")]:
        try:
            py_compile.compile(str(folder / name), doraise=True)
            mission.log("inspector", f"py_compile {name}: ok", "ok")
        except py_compile.PyCompileError as e:
            ok = False
            mission.log("inspector", f"{name}: {str(e)[:120]}", "err")
    if L is langs.LANGS["python"] and any("pygame" in c for c in results.values()) and not (folder / "requirements.txt").exists():
        (folder / "requirements.txt").write_text("pygame-ce\n", encoding="utf-8")
        mission.log("inspector", "writes requirements.txt", "write")
        results["requirements.txt"] = "pygame"
    mission.agent_done("inspector", ok)
    return ok, list(results), round(time.time() - t0), n_agents


# ------------------------------------------------------------------ installer
# Packages the installer may add on its own. Anything else in requirements.txt is shown, not installed,
# so a made-up or misspelled name from a model never gets installed blindly.
SAFE_PKGS = {"pygame", "pygame-ce", "numpy", "requests", "pillow", "rich", "colorama", "matplotlib", "flask",
             "pyttsx3", "keyboard", "pyautogui", "psutil", "opencv-python", "pandas", "textual", "arcade",
             "pyglet", "pymunk", "customtkinter", "playsound", "pynput", "beautifulsoup4", "openpyxl"}


_py = None


def _system_python():
    """The Python VS Code runs (python on PATH, not the Microsoft Store stub, not Jarvis' own venv)."""
    global _py
    if _py:
        return _py
    own = str(Path(__file__).resolve().parent.parent).lower()
    for c in (shutil.which("python"), shutil.which("py")):
        if c and "windowsapps" not in c.lower() and not c.lower().startswith(own):
            try:
                a = [c] + (["-3"] if os.path.basename(c).lower().startswith("py.") else []) + ["-m", "pip", "--version"]
                if subprocess.run(a, capture_output=True, timeout=20, creationflags=NOWIN).returncode == 0:
                    _py = c
                    return c
            except Exception:
                pass
    # nothing usable on this PC: the Python Jarvis himself runs on (not his own packages, those are in venv)
    c = Path(sys.base_prefix) / "python.exe"
    _py = str(c) if c.exists() else "python"
    return _py


def install_requirements(folder: Path, agent_parent="main"):
    import mission
    req = folder / "requirements.txt"
    if not req.exists():
        return True
    names = []
    for line in req.read_text(encoding="utf-8", errors="ignore").splitlines():
        n = re.split(r"[<>=!~\[; ]", line.strip(), maxsplit=1)[0].strip().lower()
        if n and not n.startswith("#"):
            names.append(n)
    if not names:
        return True
    mission.agent("installer", "INSTALLER", "installs what the project needs", agent_parent)
    mission.log(agent_parent, "to INSTALLER", "spawn", to="installer")
    # classic pygame has no wheels for new Python versions; pygame-ce is a drop-in (still "import pygame")
    names = ["pygame-ce" if n == "pygame" else n for n in names]
    ok_names = [n for n in names if n in SAFE_PKGS]
    for n in names:
        if n not in SAFE_PKGS:
            mission.log("installer", f"{n}: not automatic (unknown package), install it yourself if you trust it", "err")
    if not ok_names:
        mission.agent_done("installer", False)
        return False
    py = _system_python()
    mission.log("installer", f"$ {os.path.basename(py)} -m pip install " + " ".join(ok_names), "bash")
    try:
        args = [py] + (["-3"] if os.path.basename(py).lower().startswith("py.") else []) + \
               ["-m", "pip", "install", "--disable-pip-version-check", *ok_names]
        p = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace", creationflags=NOWIN)
        for line in p.stdout:
            line = line.strip()
            if line.startswith(("Collecting", "Downloading", "Successfully", "Requirement already", "ERROR")):
                mission.log("installer", line[:150], "err" if line.startswith("ERROR") else "info")
        p.wait(timeout=600)
        ok = p.returncode == 0
    except Exception as e:
        mission.log("installer", f"pip failed: {e}"[:150], "err")
        ok = False
    mission.log("installer", "everything installed" if ok else "install failed", "ok" if ok else "err")
    mission.agent_done("installer", ok)
    return ok


# ------------------------------------------------------------------ tester + fixer loop
MODULE_PKG = {"pygame": "pygame-ce", "PIL": "pillow", "cv2": "opencv-python", "bs4": "beautifulsoup4",
              "numpy": "numpy", "requests": "requests", "rich": "rich", "colorama": "colorama",
              "matplotlib": "matplotlib", "flask": "flask", "pyttsx3": "pyttsx3", "keyboard": "keyboard",
              "pyautogui": "pyautogui", "psutil": "psutil", "pandas": "pandas", "arcade": "arcade",
              "pyglet": "pyglet", "pymunk": "pymunk", "customtkinter": "customtkinter", "pynput": "pynput",
              "openpyxl": "openpyxl", "textual": "textual", "playsound": "playsound"}
MAX_TRIES = 5


def run_once(folder: Path, seconds=6):
    """Start main.py with a hidden window. Still running after `seconds` = it starts fine.
    Returns (ok, report)."""
    py = _system_python()
    args = [py] + (["-3"] if os.path.basename(py).lower().startswith("py.") else []) + ["-X", "utf8", "main.py"]
    env = dict(os.environ, SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy", PYTHONUNBUFFERED="1",
               PYGAME_HIDE_SUPPORT_PROMPT="1")
    try:
        p = subprocess.Popen(args, cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             text=True, encoding="utf-8", errors="replace", env=env, creationflags=NOWIN)
    except Exception as e:
        return False, f"could not start python: {e}"
    try:
        out, _ = p.communicate(timeout=seconds)
    except subprocess.TimeoutExpired:
        p.kill()
        out, _ = p.communicate()
        if "Traceback" not in (out or ""):
            return True, f"main.py ran {seconds}s without crashing"
    out = (out or "").strip()
    if p.returncode == 0 and "Traceback" not in out:
        return True, "main.py finished without errors"
    return False, "\n".join(out.splitlines()[-40:]) or f"exit code {p.returncode}"


def _install(pkgs, mission):
    py = _system_python()
    args = [py] + (["-3"] if os.path.basename(py).lower().startswith("py.") else []) + \
           ["-m", "pip", "install", "--disable-pip-version-check", *pkgs]
    mission.log("tester", "$ pip install " + " ".join(pkgs), "bash")
    p = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace", creationflags=NOWIN)
    last = [l for l in (p.stdout + p.stderr).splitlines() if l.startswith(("Successfully", "ERROR", "Requirement already"))]
    for l in last[-3:]:
        mission.log("tester", l[:150], "err" if l.startswith("ERROR") else "ok")
    return p.returncode == 0


def _fix_with_groq(groq, task, folder, report, attempt):
    import json
    import mission
    aid = f"fixer{attempt}"
    mission.agent(aid, f"FIXER #{attempt}", "fixes the bug from the test report", "tester")
    mission.log("tester", f"report to FIXER #{attempt}", "spawn", to=aid)
    mission.log(aid, "reading report and code...", "think")
    files = _existing(folder)
    out = groq.write([
        {"role": "system", "content": f"You fix a small {__import__('langs').LANGS[_lang(folder)]['label']} project. "
         "You get the test report (error output / browser console) and all "
         'files. Reply JSON only: {"cause": "one sentence", "files": {"name.py": "full corrected file content"}} with only '
         "the files you change. Keep the program's features; fix the root cause."},
        {"role": "user", "content": f"Goal: {task}\nTest report:\n{report}\nFiles: {json.dumps(files)[:24000]}"}],
        max_tokens=9000, prefer="120b", json_mode=True)
    r = _json_from(out)
    mission.detail(aid, "test report (input)", report)
    mission.model(aid, groq.last_model())
    mission.detail(aid, "reasoning", groq.last_reasoning())
    if r.get("cause"):
        mission.log(aid, "oorzaak: " + str(r["cause"])[:160], "think")
    changed = 0
    for name, code in (r.get("files") or {}).items():
        if isinstance(code, str) and len(code) > 10 and "/" not in name and "\\" not in name:
            (folder / name).write_text(code, encoding="utf-8")
            mission.log(aid, f"bewerkt {name}", "edit", code=code[:1600], file=name)
            changed += 1
    mission.agent_done(aid, changed > 0)
    return changed > 0


def _fix_with_claude(exe, folder, report, attempt):
    import mission
    aid = f"fixer{attempt}"
    mission.agent(aid, f"FIXER #{attempt} (CLAUDE)", "fixes the bug from the test report", "tester")
    mission.log("tester", f"report to FIXER #{attempt}", "spawn", to=aid)
    prompt = ("Running this project fails in testing. Fix the root cause in the code, keep all features. "
              "Test report:\n" + report[-3000:])
    st = mission.ClaudeStream()
    st.lanes = {}
    try:
        p = subprocess.Popen([exe, "-p", prompt, "--model", claude_model(), "--output-format", "stream-json", "--verbose", "--permission-mode",
                              "acceptEdits"], cwd=folder, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                             encoding="utf-8", errors="replace", creationflags=NOWIN, env=claude_env(), stdin=subprocess.DEVNULL)
        for line in p.stdout:
            try:
                m = __import__("json").loads(line)
                m["parent_tool_use_id"] = m.get("parent_tool_use_id") or "FIX"
                st.lanes["FIX"] = aid
                st.feed(__import__("json").dumps(m))
            except Exception:
                pass
        p.wait(timeout=600)
        ok = p.returncode == 0
    except Exception as e:
        mission.log(aid, f"Claude Code error: {e}"[:150], "err")
        ok = False
    mission.agent_done(aid, ok)
    return ok


def design_review(task, folder: Path, groq=None, exe=None, rounds=2):
    """Web only, needs Gemini: screenshot -> Gemini looks at it like a designer -> fixer -> test again."""
    import mission
    import langs
    import teams
    b = teams._brains
    if _lang(folder) != "web" or not (b and b.has_gemini):
        return
    mission.agent("reviewer_design", "DESIGN REVIEW", "looks at the page like a visitor", "main")
    for rnd in range(1, rounds + 1):
        png = folder / ".jarvis-shot.png"
        mission.log("reviewer_design", f"taking a screenshot (round {rnd})", "read")
        if not langs.screenshot(folder, png):
            mission.log("reviewer_design", "screenshot failed", "err")
            break
        try:
            out = b.gemini.look(png.read_bytes(),
                                f"You are a strict senior web designer reviewing a screenshot of: {task}. Score it 1-10 on "
                                "how polished and professional it looks. Reply JSON only: {\"score\": n, "
                                "\"say\": \"one short English sentence for the team\", \"fixes\": [\"concrete visual fix\", ...]} "
                                "with at most 6 fixes (layout, spacing, hierarchy, contrast, alignment, empty areas, "
                                "anything broken or unstyled).")
        except Exception as e:
            mission.log("reviewer_design", f"review failed: {str(e)[:100]}", "err")
            break
        d = teams._json(out)
        score = d.get("score")
        mission.log("reviewer_design", f"cijfer {score}/10: {d.get('say', '')}", "meet")
        mission.detail("reviewer_design", f"review round {rnd}", json.dumps(d, ensure_ascii=False, indent=2))
        try:
            if float(score) >= 8:
                break
        except Exception:
            pass
        report = "Visual design review of a screenshot (score %s/10). Fix these:\n- " % score + \
                 "\n- ".join(str(x) for x in (d.get("fixes") or []))
        fixed = _fix_with_claude(exe, folder, report, f"D{rnd}") if exe else \
            (_fix_with_groq(groq, task, folder, report, f"D{rnd}") if groq else False)
        if not fixed:
            break
        ok, rep = langs.test("web", folder)
        if not ok:  # the visual fix broke something: let the normal test/fix loop repair it
            test_and_fix(task, folder, groq, exe)
    mission.agent_done("reviewer_design", True)
    try:
        (folder / ".jarvis-shot.png").unlink()
    except Exception:
        pass


def test_and_fix(task, folder: Path, groq=None, exe=None):
    """Tester runs the project; on failure it installs missing packages or sends a report to a fixer.
    Up to MAX_TRIES rounds. Returns (ok, report)."""
    import mission
    mission.agent("tester", "TESTER", "runs and debugs the project", "main")
    mission.log("main", "to TESTER", "spawn", to="tester")
    report = ""
    for attempt in range(1, MAX_TRIES + 1):
        mission.check()
        import langs
        lang = _lang(folder)
        how = {"web": "open in headless browser", "csharp": "dotnet build + run", "java": "javac + java Main",
               "node": "node index.js"}.get(lang, "python main.py")
        mission.log("tester", f"try {attempt}/{MAX_TRIES}: {how}", "bash")
        ok, report = langs.test(lang, folder, _system_python())
        if ok:
            mission.log("tester", f"works: {report}", "ok")
            mission.detail("tester", f"passed on try {attempt}", report)
            mission.agent_done("tester", True)
            return True, report
        last = report.strip().splitlines()[-1] if report.strip() else "unknown error"
        mission.log("tester", f"crash: {last}"[:200], "err")
        mission.detail("tester", f"report try {attempt}", report)
        m = re.search(r"No module named '([\w\.]+)'", report) if lang == "python" else None
        if m:
            mod = m.group(1).split(".")[0]
            pkg = MODULE_PKG.get(mod)
            if pkg:
                _install([pkg], mission)
                continue
            mission.log("tester", f"'{mod}' is not a known package, the fixer removes it", "err")
        try:
            # free fixer first; Claude (subscription) gets at most one go, on try 2, if the free one failed
            fixed = _fix_with_groq(groq, task, folder, report, attempt) if groq else False
            if not fixed and exe and attempt == 2:
                fixed = _fix_with_claude(exe, folder, report, attempt)
        except Exception as e:
            mission.log("tester", f"fixer failed: {str(e)[:120]}", "err")
            fixed = False
        if not fixed:
            mission.log("tester", "fixer could not change anything", "err")
    mission.agent_done("tester", False)
    (folder / "TEST-REPORT.md").write_text(
        f"# Test report\n\nAfter {MAX_TRIES} tries the project still doesn't run properly.\n\nLast output:\n\n```\n{report}\n```\n",
        encoding="utf-8")
    return False, report


# ------------------------------------------------------------------ control panel helpers
def projects(n=12):
    import langs
    if not ROOT.exists():
        return []
    out = []
    for d in sorted((d for d in ROOT.iterdir() if d.is_dir()), key=lambda d: d.stat().st_mtime, reverse=True)[:n]:
        out.append({"name": d.name, "lang": langs.LANGS[langs.detect_project(d)]["label"],
                    "when": time.strftime("%d-%m %H:%M", time.localtime(d.stat().st_mtime))})
    return out


def open_project(name, what):
    import langs
    folder = find_project(name) if name else find_project("")
    if not folder:
        return "no project"
    if what == "folder":
        os.startfile(str(folder))
    elif what == "vscode":
        _open_vscode(folder, folder / langs.LANGS[langs.detect_project(folder)]["entry"])
    elif what == "run":
        lang = langs.detect_project(folder)
        if lang == "web":
            langs.show("web", folder)
        else:
            _open_vscode(folder, folder / langs.LANGS[lang]["entry"])
    return folder.name


def retest(name, ctx):
    import mission
    folder = find_project(name)
    if not folder:
        return "no project"

    def run():
        mission.start(f"RETEST: {folder.name}", folder)
        try:
            ok, rep = test_and_fix("Keep this project working", folder, getattr(ctx, "groq", None))
            mission.agent_done("main", ok)
            mission.finish(ok, "works" if ok else "still failing, see TEST-REPORT.md")
        except mission.Stopped:
            mission.finish(False, "stopped by you")
    threading.Thread(target=run, daemon=True).start()
    return folder.name
