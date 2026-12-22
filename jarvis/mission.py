"""Mission Control: a live HUD of what Jarvis' agents are really doing.

Events come from real work only: Claude Code's stream-json output (each subagent is a lane), or the
Groq fallback's actual steps. The HUD page (/mission) polls /events and draws them."""
import json
import os
import subprocess
import threading
import time
from pathlib import Path

_lock = threading.Lock()
_events = []
_seq = 0
_mission = {"id": 0, "title": "", "started": 0, "state": "idle", "folder": ""}
claude_usage = {}  # usage of the last Claude Code run (tokens, API-equivalent cost)
_stop = threading.Event()
procs = []         # running child processes of the mission (Claude Code, tests) so Stop can end them


class Stopped(Exception):
    pass


def kill_children():
    """End every process a build started, with its whole tree (Claude Code starts its own children)."""
    import subprocess
    for p in list(procs):
        try:
            if p.poll() is None:
                subprocess.run(["taskkill", "/T", "/F", "/PID", str(p.pid)], capture_output=True, timeout=10,
                               creationflags=0x08000000)
        except Exception:
            try:
                p.kill()
            except Exception:
                pass
    procs.clear()


def stop():
    """User pressed Stop: end child processes, let the builder unwind at its next checkpoint."""
    _stop.set()
    kill_children()
    emit("log", agent="main", text="⏹ mission stopped by you", tag="err")


def check():
    if _stop.is_set():
        raise Stopped()
groq = None        # set by main so /usage can read the rate limits
gemini = None      # set by teams when there is a Gemini key
HUD_TITLE = "JARVIS Mission Control"
PORT = 8766


def emit(kind: str, **kw):
    global _seq
    with _lock:
        _seq += 1
        ev = {"seq": _seq, "t": round(time.time(), 2), "kind": kind, "mission": _mission["id"], **kw}
        _events.append(ev)
        if len(_events) > 3000:
            del _events[:1000]
    return ev


def since(n: int):
    with _lock:
        return {"mission": dict(_mission), "events": [e for e in _events if e["seq"] > n][-400:], "seq": _seq}


def start(title: str, folder=None):
    with _lock:
        _mission.update(id=max(_mission["id"] + 1, int(time.time())), title=title, started=time.time(), state="running",
                        folder=str(folder or ""))
    claude_usage.clear()
    _stop.clear()
    emit("mission", title=title)
    agent("main", "ORCHESTRATOR", "plans the mission and splits the work")
    import songs
    songs.fire("retest" if title.startswith("RETEST") else "build")



def agent(aid: str, name: str, role: str = "", parent: str = "main"):
    emit("agent", agent=aid, name=name[:40], role=role[:120], parent=parent)


def model(aid: str, name: str):
    """Which model this agent is thinking with right now (shown on its card and in its log)."""
    if name:
        emit("model", agent=aid, model=str(name)[:60])


def log(aid: str, text: str, tag: str = "info", **kw):
    emit("log", agent=aid, text=str(text)[:220], tag=tag, **kw)


def detail(aid: str, title: str, text: str):
    """Longer content for the agent's log panel: its brief, its reasoning, a test report, its output."""
    text = str(text or "").strip()
    if text:
        emit("detail", agent=aid, title=title[:60], text=text[:8000])


def usage():
    out = {"groq": {}, "claude": dict(claude_usage), "gemini": gemini.usage() if gemini else None}
    try:
        import groq_brain
        out["haiku"] = dict(groq_brain.claude_spend)
        import extra_brains
        out["extra"] = {k: dict(v) for k, v in extra_brains.usage.items()}
        import claude_cli
        out["claude_sub"] = dict(claude_cli.usage)
    except Exception:
        pass
    if groq is not None:
        for model, v in groq.limits.items():
            out["groq"][model.split("/")[-1]] = v
    return out


def agent_done(aid: str, ok: bool = True):
    emit("agent_done", agent=aid, ok=ok)


def finish(ok: bool, summary: str = "", **stats):
    with _lock:
        _mission["state"] = "done" if ok else "failed"
    emit("finish", ok=ok, summary=summary[:300], **stats)
    save_log()
    if ok:
        import songs
        songs.fire("done")
    try:
        import appapi
        appapi.build_finished(ok, _mission.get("title", ""), summary)
    except Exception:
        pass
    try:
        import discord_bot
        discord_bot.notify(f"{'✅' if ok else '❌'} **{_mission.get('title', 'Mission')}**\n{summary[:500]}")
    except Exception:
        pass


def save_log():
    """MISSION-LOG.md in the project: per agent what it was asked, how it reasoned and what it did."""
    with _lock:
        m = dict(_mission)
        evs = [e for e in _events if e["mission"] == m["id"]]
    if not m.get("folder"):
        return
    names, order, by = {}, [], {}
    for e in evs:
        a = e.get("agent")
        if e["kind"] == "agent":
            names[a] = e["name"]
            order.append(a)
        if a:
            by.setdefault(a, []).append(e)
    t0 = m["started"]
    lines = [f"# {m['title']}", "", f"Started {time.strftime('%d-%m-%Y %H:%M', time.localtime(t0))}, "
             f"status: {m['state']}", ""]
    for a in order:
        lines += [f"## {names.get(a, a)}", ""]
        for e in by.get(a, []):
            ts = f"+{e['t'] - t0:5.1f}s"
            if e["kind"] == "log":
                lines.append(f"- `{ts}` [{e.get('tag')}] {e.get('text')}")
            elif e["kind"] == "detail":
                lines += ["", f"**{e['title']}** `{ts}`", "", "```", e["text"], "```", ""]
            elif e["kind"] == "agent_done":
                lines.append(f"- `{ts}` **{'done' if e.get('ok') else 'failed'}**")
        lines.append("")
    try:
        (Path(m["folder"]) / "MISSION-LOG.md").write_text("\n".join(lines), encoding="utf-8")
    except Exception as e:
        print("[mission] log save failed:", e)


# ------------------------------------------------------------------ HUD window
def open_hud():
    """Open the HUD as a chromeless Brave window and put it on the second screen."""
    url = f"http://127.0.0.1:{PORT}/mission"
    try:
        import appapi
        if appapi.show("mission"):
            return
    except Exception as e:
        print("[mission] app:", e)
    try:
        import web
        exe = web.brave()
        if exe:
            subprocess.Popen([exe, f"--app={url}", "--window-size=1600,900"])
        else:
            web.open_url(url)
    except Exception as e:
        print("[mission] HUD open failed:", e)
        return

    def place():
        try:
            import windows
            for _ in range(30):
                time.sleep(0.3)
                if windows.find("mission control"):
                    time.sleep(0.4)
                    windows.control("mission control", "move", "other")
                    time.sleep(0.3)
                    windows.control("mission control", "maximize")
                    return
        except Exception as e:
            print("[mission] place failed:", e)

    threading.Thread(target=place, daemon=True).start()


# ------------------------------------------------------------------ Claude Code stream -> lanes
def _short(p):
    return os.path.basename(str(p or "")) or str(p or "")


def describe_tool(name: str, inp: dict):
    inp = inp or {}
    if name in ("Write",):
        return "write", f"writes {_short(inp.get('file_path'))}"
    if name in ("Edit", "MultiEdit"):
        return "edit", f"bewerkt {_short(inp.get('file_path'))}"
    if name == "Read":
        return "read", f"reads {_short(inp.get('file_path'))}"
    if name == "Bash":
        return "bash", "$ " + str(inp.get("command", ""))[:90]
    if name in ("Glob", "Grep", "LS"):
        return "search", f"searches {inp.get('pattern') or inp.get('path') or ''}"[:90]
    if name == "TodoWrite":
        return "plan", "plan: " + " | ".join(t.get("content", "")[:30] for t in (inp.get("todos") or [])[:5])
    if name in ("WebSearch", "WebFetch"):
        return "web", f"{name}: {inp.get('query') or inp.get('url') or ''}"[:90]
    return "tool", f"{name}"


class ClaudeStream:
    """Feed it Claude Code stream-json lines; it turns them into lanes and log lines."""

    def __init__(self):
        self.lanes = {}  # Task tool_use id -> lane id
        self.names = {}
        self.tool_names = {}
        self.files = set()
        self.tools = 0

    def _lane(self, parent):
        return self.lanes.get(parent, "main") if parent else "main"

    def feed(self, line: str):
        try:
            m = json.loads(line)
        except Exception:
            return None
        t = m.get("type")
        lane = self._lane(m.get("parent_tool_use_id"))
        if t == "system" and m.get("subtype") == "init":
            log("main", f"Claude Code online · model {m.get('model', '?')}", "sys")
            model("main", f"Claude Code · {m.get('model', '?')}")
        elif t == "assistant":
            for c in (m.get("message") or {}).get("content") or []:
                if c.get("type") == "text" and c.get("text", "").strip():
                    log(lane, c["text"].strip().replace("\n", " ")[:220], "think")
                    if len(c["text"]) > 220:
                        detail(lane, "explanation", c["text"])
                elif c.get("type") == "thinking" and c.get("thinking", "").strip():
                    detail(lane, "reasoning", c["thinking"])
                    log(lane, "thinking...", "think")
                elif c.get("type") == "tool_use":
                    self.tools += 1
                    name, inp = c.get("name", ""), c.get("input") or {}
                    self.tool_names[c.get("id")] = name
                    if name in ("Task", "Agent"):
                        aid = "a" + str(len(self.lanes) + 1)
                        self.lanes[c.get("id")] = aid
                        self.names[aid] = (inp.get("description") or aid).upper()
                        agent(aid, (inp.get("description") or inp.get("subagent_type") or "AGENT").upper(),
                              (inp.get("prompt") or "")[:120], parent=lane)
                        detail(aid, "task", inp.get("prompt", ""))
                        log(lane, f"start agent → {inp.get('description', aid)}", "spawn", to=aid)
                    else:
                        tag, txt = describe_tool(name, inp)
                        if tag in ("write", "edit"):
                            self.files.add(_short(inp.get("file_path")))
                        extra = {}
                        if name == "Write" and inp.get("content"):
                            extra["code"] = str(inp["content"])[:1600]
                            extra["file"] = _short(inp.get("file_path"))
                        log(lane, txt, tag, **extra)
                        if name == "Bash":
                            detail(lane, "commando", inp.get("command", ""))
                        elif name in ("Task", "Agent"):
                            pass
                        elif name == "TodoWrite":
                            detail(lane, "plan", "\n".join("- " + t.get("content", "") for t in inp.get("todos") or []))
        elif t == "user":
            for c in (m.get("message") or {}).get("content") or []:
                if isinstance(c, dict) and c.get("type") == "tool_result":
                    tid = c.get("tool_use_id")
                    if tid in self.lanes:
                        agent_done(self.lanes[tid], not c.get("is_error"))
                        log(lane, f"agent done: {self.names.get(self.lanes[tid], self.lanes[tid])}", "ok")
                    elif c.get("is_error"):
                        log(lane, "tool error: " + str(c.get("content"))[:120], "err")
                        detail(lane, "foutmelding", str(c.get("content")))
        elif t == "result":
            u = m.get("usage") or {}
            claude_usage.update(
                tokens_in=(u.get("input_tokens") or 0) + (u.get("cache_read_input_tokens") or 0)
                + (u.get("cache_creation_input_tokens") or 0),
                tokens_out=u.get("output_tokens") or 0, api_value_usd=m.get("total_cost_usd"),
                turns=m.get("num_turns"))
            if m.get("result"):
                detail("main", "eindverslag", m.get("result"))
            return m
        return None
