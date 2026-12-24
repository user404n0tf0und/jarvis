"""Jarvis agent: Groq picks tools from a fixed list; each tool maps onto actions.py (the whitelist)."""
import datetime
import os
import re
from urllib.parse import quote

import httpx

import desktop
import web
import spotify_ctl

TOOLS = [
    {"type": "function", "function": {
        "name": "play_music",
        "description": "Play music on Spotify. Use kind=artist for 'something by X', track for a specific song, "
                       "album, playlist, or any when unsure.",
        "parameters": {"type": "object", "properties": {
            "query": {"type": "string", "description": "Artist, song, album or playlist, e.g. 'MF DOOM'"},
            "kind": {"type": "string", "enum": ["artist", "track", "album", "playlist", "any"]}},
            "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "open_app",
        "description": "Open an app, game, folder or website from the user's app list.",
        "parameters": {"type": "object", "properties": {"name": {"type": "string"}}, "required": ["name"]}}},
    {"type": "function", "function": {
        "name": "media",
        "description": "Media keys: play_pause, next, previous, mute.",
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["play_pause", "next", "previous", "mute"]}},
            "required": ["action"]}}},
    {"type": "function", "function": {
        "name": "volume",
        "description": "Set the PC volume to a level (0-100) or change it by a delta (e.g. -10).",
        "parameters": {"type": "object", "properties": {
            "level": {"type": "integer"}, "delta": {"type": "integer"}}}}},
    {"type": "function", "function": {
        "name": "timer",
        "description": "Start a timer.",
        "parameters": {"type": "object", "properties": {"seconds": {"type": "integer"}}, "required": ["seconds"]}}},
    {"type": "function", "function": {
        "name": "web_search",
        "description": "Open a web search in the browser for the user to look at.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "pc_status",
        "description": "Speak CPU, RAM and GPU usage and temperature.",
        "parameters": {"type": "object", "properties": {}}}},
    {"type": "function", "function": {
        "name": "desktop",
        "description": "Control the NOTFOUND desktop: game_mode (hide all widgets), next_theme, intro "
                       "(play the spy greeting), settings (open the settings panel).",
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["game_mode", "next_theme", "intro", "settings"]}},
            "required": ["action"]}}},
    {"type": "function", "function": {
        "name": "youtube",
        "description": "Play a video on YouTube in the browser: finds the best match and opens it playing.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "google",
        "description": "Search Google in the browser.",
        "parameters": {"type": "object", "properties": {"query": {"type": "string"}}, "required": ["query"]}}},
    {"type": "function", "function": {
        "name": "open_website",
        "description": "Open a website, e.g. 'google.com', 'youtube', 'github.com', 'netflix'.",
        "parameters": {"type": "object", "properties": {"site": {"type": "string"}}, "required": ["site"]}}},
    {"type": "function", "function": {
        "name": "ask_claude",
        "description": "Ask Claude (a smarter AI) and read its answer aloud, when the user says 'ask Claude' / "
                       "'vraag Claude' or the question is hard (explaining, advice, writing). Pass the full question.",
        "parameters": {"type": "object", "properties": {"question": {"type": "string"}}, "required": ["question"]}}},
    {"type": "function", "function": {
        "name": "upgrade_code",
        "description": "Change/improve a program Jarvis built before ('add a highscore', 'voeg een highscore toe', 'make the snake game prettier'). "
                       "change = what to add or change, in English; project = project name if said, else empty (= last project).",
        "parameters": {"type": "object", "properties": {"change": {"type": "string"}, "project": {"type": "string"}},
                       "required": ["change"]}}},
    {"type": "function", "function": {
        "name": "steam",
        "description": "Start (run), install or show (store) a game through Steam, e.g. 'installeer Asphalt Legends', 'start CS2'. Use for any game.",
        "parameters": {"type": "object", "properties": {"action": {"type": "string", "enum": ["run", "install", "store", "open"]},
                       "game": {"type": "string"}}, "required": ["action"]}}},
    {"type": "function", "function": {
        "name": "discord",
        "description": "Discord: open, mute/unmute the mic, deafen, open DMs, or goto a server/channel/friend by name (target).",
        "parameters": {"type": "object", "properties": {"action": {"type": "string", "enum": ["open", "mute", "deafen", "dms", "goto"]},
                       "target": {"type": "string"}}, "required": ["action"]}}},
    {"type": "function", "function": {
        "name": "window",
        "description": "Minimise, maximise, restore, close or move an app's window. where: left, right, center, tl, tr, bl, br, top, bottom, max, other (other screen), main.",
        "parameters": {"type": "object", "properties": {
            "app": {"type": "string"}, "action": {"type": "string", "enum": ["minimize", "maximize", "restore", "close", "move"]},
            "where": {"type": "string"}}, "required": ["app", "action"]}}},
    {"type": "function", "function": {
        "name": "lights",
        "description": "Control the user's smart lights (LSC/Tuya): on, off, a colour, white, or brightness 1-100.",
        "parameters": {"type": "object", "properties": {
            "action": {"type": "string", "enum": ["on", "off", "colour", "white", "brightness"]},
            "colour": {"type": "string", "description": "colour word, e.g. red, rood, blauw"},
            "brightness": {"type": "integer"}, "which": {"type": "string", "description": "lamp name, empty = all"}},
            "required": ["action"]}}},
    {"type": "function", "function": {
        "name": "app",
        "description": "The JARVIS app window. do: nav (open a screen), mini (shrink to a floating reactor), hide, boot (system check), "
                       "briefing (spoken world news briefing on the globe), look (look through the user's camera at a thing he holds up or shows; q = his question; "
                       "only when he asks about something he is showing you right now).",
        "parameters": {"type": "object", "properties": {
            "do": {"type": "string", "enum": ["nav", "mini", "hide", "boot", "briefing", "look"]}, "q": {"type": "string"},
            "screen": {"type": "string", "enum": ["home", "world", "cameras", "mission", "office", "lights", "media", "protocols",
                                                  "history", "settings"]}}, "required": ["do"]}}},
    {"type": "function", "function": {
        "name": "world",
        "description": "The holographic world globe. do: open, close, reset, goto (fly to place), camera (public camera closest "
                       "to place), cam_next, cam_close, radio (live radio from place), radio_next, radio_stop, attacks (DDoS / cyber "
                       "attack map), layer (show or hide a layer, optionally near place), track (follow a flight number), wiki (look q up on Wikipedia, "
                       "with picture; good for who/what is questions), launch (next rocket launch), directions (route from frm to to), report (file on "
                       "a place or country), link (is link q safe; empty q = the copied one), tool (open a panel). "
                       "place = city, country or landmark in English.",
        "parameters": {"type": "object", "properties": {
            "do": {"type": "string", "enum": ["open", "close", "reset", "goto", "camera", "cam_next", "cam_close", "radio",
                                              "radio_next", "radio_stop", "attacks", "layer", "track", "cockpit", "wiki", "launch", "directions", "report", "link", "tool"]},
            "q": {"type": "string"}, "frm": {"type": "string"}, "to": {"type": "string"},
            "tool": {"type": "string", "enum": ["news", "launches", "markets", "space", "network", "link", "measure"]},
            "place": {"type": "string"}, "flight": {"type": "string"},
            "layer": {"type": "string", "enum": ["flights", "ships", "cams", "radio", "quakes", "attacks", "iss", "cables", "night", "mil", "ports", "transit", "tv", "rain", "clouds",
                                                 "wind", "today", "airq", "fires", "storms", "sats", "satmil", "satnav", "satcom", "satobs", "satsci", "launches",
                                                 "alerts", "events", "zones", "front", "risk", "malware", "botnets", "outages", "nuclear", "terrain", "bld"]},
            "on": {"type": "boolean"}}, "required": ["do"]}}},
    {"type": "function", "function": {
        "name": "build_code",
        "description": "Build a NEW program for the user (to change one that exists, use upgrade_code) ('build/maak/bouw a snake game', 'make me a calculator app'). "
                       "Creates a project folder, opens VS Code and writes the code. task = full description in "
                       "English, name = 1-3 word project name. engine = 'claude' when the user wants Claude to build it "
                       "('let claude build', 'laat claude ... bouwen', 'met claude'), else leave empty.",
        "parameters": {"type": "object", "properties": {"task": {"type": "string"}, "name": {"type": "string"},
                                                        "engine": {"type": "string", "enum": ["", "claude"]}},
                       "required": ["task"]}}},
]

KEYS = {"play_pause": "play/pause media", "next": "next track", "previous": "previous track",
        "mute": "volume mute"}


def system_prompt(base: str, apps: list) -> str:
    now = datetime.datetime.now().strftime("%A %d %B %Y, %H:%M")
    w = desktop.weather_text()
    np_ = ""
    try:
        np_ = spotify_ctl.now_playing()
    except Exception:
        pass
    return (base
            + " You are JARVIS, the user's PC assistant, and you can act on the PC with the tools. "
            "When the user asks for something a tool can do, call the tool(s) and also give a very short "
            "spoken confirmation (a few words, a little dry wit is welcome). You may call several tools at once, "
            "for example open Spotify and play music. If the user wants a program, game, app or script made, ALWAYS "
            "call build_code (it opens VS Code by itself), never just open_app. Never invent tools. If the request needs nothing on the PC, "
            "just answer."
            + f" Current time: {now}."
            + (f" Weather (Buienradar): {w}" if w else "")
            + (f" Now playing on Spotify: {np_}." if np_ else "")
            + f" Apps you can open: {', '.join(apps)}.")


SITES = {"google": "https://www.google.com", "youtube": "https://www.youtube.com", "github": "https://github.com",
         "netflix": "https://www.netflix.com", "twitch": "https://www.twitch.tv", "reddit": "https://www.reddit.com",
         "gmail": "https://mail.google.com", "chatgpt": "https://chatgpt.com", "claude": "https://claude.ai",
         "buienradar": "https://www.buienradar.nl", "spotify": "https://open.spotify.com"}


def youtube_play(query: str) -> str:
    """Find the first YouTube result (no API key) and open it."""
    try:
        r = httpx.get("https://www.youtube.com/results", params={"search_query": query},
                      headers={"User-Agent": "Mozilla/5.0", "Accept-Language": "en"}, timeout=8, follow_redirects=True)
        ids = re.findall(r'"videoId":"([\w-]{11})"', r.text)
        if ids:
            web.open_url("https://www.youtube.com/watch?v=" + ids[0])
            return None
    except Exception as e:
        print("[jarvis] youtube search failed:", e)
    web.open_url("https://www.youtube.com/results?search_query=" + quote(query))
    return None


def open_site(site: str) -> str:
    s = (site or "").strip().lower()
    url = SITES.get(s.replace(".com", "").replace("www.", ""))
    if not url:
        url = s if s.startswith("http") else "https://" + (s if "." in s else s + ".com")
    web.open_url(url)
    return None


def ask_claude(question: str) -> str:
    """Ask Claude for real via Claude Code (uses the Pro plan, no API key) and speak the answer.
    Without Claude Code: open the Claude app with the question typed in."""
    import subprocess
    import builder

    exe = builder._claude_exe()
    if exe and question:
        prompt = ("Answer for text-to-speech: plain text, no markdown, at most 4 short sentences, "
                  "in the same language as the question. Question: " + question)
        try:
            builder.ROOT.mkdir(parents=True, exist_ok=True)
            p = subprocess.run([exe, "-p", prompt, "--model", builder.claude_model()], cwd=str(builder.ROOT), capture_output=True, text=True, env=builder.claude_env(), stdin=subprocess.DEVNULL,
                               encoding="utf-8", timeout=120, creationflags=0x08000000)
            out = (p.stdout or "").strip()
            if p.returncode == 0 and out:
                return out[:900]
            print("[claude] exit", p.returncode, (p.stderr or "")[:300])
        except Exception as e:
            print("[claude] failed:", e)
    os.startfile("claude://claude.ai/new?q=" + quote(question or ""))
    if not exe:
        return "I put it in the Claude app. Install Claude Code and I'll read the answer out myself."
    return "Claude Code didn't answer, so I put it in the Claude app."


CARD = {"youtube": ("YouTube", "query"), "google": ("Google", "query"), "open_website": (None, "site"),
        "ask_claude": ("Claude", "question"), "build_code": ("VS Code", "name"), "play_music": ("Spotify", "query"), "web_search": ("Zoeken", "query")}


def run_tool(name: str, args: dict, ctx, actions_mod):
    """Returns spoken text from the tool, or None. Shows the launch card for things that open."""
    if name in CARD:
        title, key = CARD[name]
        try:
            desktop.launch(title or args.get(key, "") or "Website", (args.get(key, "") or "OPENEN")[:20])
        except Exception:
            pass
    return _run_tool(name, args, ctx, actions_mod)


def _run_tool(name: str, args: dict, ctx, actions_mod):
    if name == "youtube":
        return youtube_play(args.get("query", ""))
    if name == "google":
        web.open_url("https://www.google.com/search?q=" + quote(args.get("query", "")))
        return None
    if name == "open_website":
        return open_site(args.get("site", ""))
    if name == "ask_claude":
        return ask_claude(args.get("question", ""))
    if name == "upgrade_code":
        import builder
        return builder.upgrade(args.get("change", ""), args.get("project", ""), ctx)
    if name in ("steam", "discord", "world", "app"):
        return actions_mod.run({"type": name, **args}, ctx)
    if name == "window":
        import windows
        return windows.control(args.get("app", ""), args.get("action", "move"), args.get("where", ""))
    if name == "lights":
        import lights
        return lights.control(args.get("action", "on"), (args.get("colour") or "").lower(),
                              args.get("brightness"), args.get("which", ""))
    if name == "build_code":
        import builder
        return builder.build(args.get("task", ""), args.get("name", ""), ctx)
    if name == "play_music":
        return spotify_ctl.play(args.get("query", ""), args.get("kind", "any"))
    if name == "open_app":
        nm = (args.get("name") or "").lower()
        if "spotify" in nm:  # Spotify is a Store app: open its URI
            return actions_mod.run({"type": "open_path", "path": "spotify:"}, ctx)
        return actions_mod.run({"type": "open_app", "name": nm}, ctx)
    if name == "media":
        return actions_mod.run({"type": "media", "key": KEYS.get(args.get("action"), "play/pause media")}, ctx)
    if name == "volume":
        if args.get("level") is not None:
            return actions_mod.run({"type": "volume", "set": max(0, min(100, int(args["level"])))}, ctx)
        return actions_mod.run({"type": "volume", "delta": int(args.get("delta") or 10)}, ctx)
    if name == "timer":
        return actions_mod.run({"type": "timer", "seconds": max(1, int(args.get("seconds") or 60))}, ctx)
    if name == "web_search":
        return actions_mod.run({"type": "open_url",
                                "url": "https://duckduckgo.com/?q=" + quote(args.get("query", ""))}, ctx)
    if name == "pc_status":
        return actions_mod.run({"type": "hw_status"}, ctx)
    if name == "desktop":
        a = args.get("action")
        fn = {"game_mode": "ToggleGame()", "next_theme": "CycleTheme()", "intro": "Greet()"}.get(a)
        if fn:
            desktop.core(fn)
        elif a == "settings":
            desktop._bang("!ActivateConfig", "NOTFOUND\\Settings", "Settings.ini")
        return None
    return None
