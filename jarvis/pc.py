"""Everything Jarvis can do to this PC by voice: windows, sound, screen, power, typing, clicking, browser tabs, files.

parse() turns what you said into an action without any AI, so it's instant. run() does it. Risky things are in RISKY and ask first.
"""
import ctypes
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import inputs
import windows

IS_WIN = sys.platform == "win32"
NOWIN = 0x08000000 if IS_WIN else 0
RISKY = {"shutdown": "Shut the PC down?", "restart": "Restart the PC?", "logout": "Sign out of Windows?", "hibernate": "Hibernate the PC?", "close_all": "Close every window?",
         "delete": "Delete it?", "empty_bin": "Empty the recycle bin? That is for good.", "kill": "Force it to close? Unsaved work is lost.", "forget_all": "Forget everything I know about you?"}
THIS = r"(?:it|this|that|(?:this|that|the|current) (?:window|app|one)|the window)"

KEYS = {
    r"undo(?: that)?|undo it": "ctrl+z", r"redo(?: that)?": "ctrl+y", r"copy(?: (?:this|that|it))?": "ctrl+c", r"paste(?: (?:this|that|it))?": "ctrl+v",
    r"cut(?: (?:this|that|it))?": "ctrl+x", r"select (?:all|everything)": "ctrl+a", r"save(?: (?:this|it|the file|my work))?": "ctrl+s", r"print (?:this|it|page|this page)": "ctrl+p",
    r"(?:open )?(?:a )?new tab": "ctrl+t", r"close (?:the |this |that )?tab": "ctrl+w", r"next tab|tab to the right": "ctrl+tab", r"(?:previous|last) tab|tab to the left": "ctrl+shift+tab",
    r"(?:reopen|restore|bring back|undo close)(?: (?:the|that|my|last|closed))* tab": "ctrl+shift+t", r"(?:open )?(?:a )?new window": "ctrl+n",
    r"(?:open )?(?:a )?(?:new )?(?:private|incognito)(?: window| tab)?": "incognito", r"(?:refresh|reload)(?: (?:the|this))?(?: page| tab)?": "f5",
    r"(?:go )?back (?:a|one) page|(?:previous|last) page|go back in (?:the|my) browser": "alt+left", r"(?:go )?forward (?:a|one) page|go forward": "alt+right",
    r"zoom in(?: a bit)?": "ctrl+plus", r"zoom out(?: a bit)?": "ctrl+minus", r"(?:reset|normal) zoom": "ctrl+0", r"(?:make it |go )?full ?screen|exit full ?screen|leave full ?screen": "f11",
    r"page down|next page": "pagedown", r"page up": "pageup", r"(?:scroll |go )?(?:all the way )?to the (?:top|start|beginning)(?: of the page)?|scroll all the way up": "ctrl+home",
    r"(?:scroll |go )?(?:all the way )?to the (?:bottom|end)(?: of the page)?|scroll all the way down": "ctrl+end",
    r"(?:press |hit )?(?:enter|return)|confirm that|send it": "enter", r"(?:press |hit )?(?:escape|esc)": "esc", r"(?:press |hit )?(?:backspace)|delete (?:that|the) (?:letter|character)": "backspace",
    r"delete (?:the |that |last )*word": "ctrl+backspace", r"next (?:field|box)": "tab", r"previous (?:field|box)": "shift+tab",
    r"(?:open |show )?(?:the )?start menu": "win", r"(?:open |show )?(?:the )?emoji(?:s| panel| picker)?": "win+period", r"(?:open |show )?(?:the )?clipboard history": "win+v",
    r"(?:open |show )?(?:the )?(?:notifications?(?: cent(?:er|re))?|action cent(?:er|re))": "win+n", r"(?:open |show )?(?:the )?quick settings": "win+a",
    r"(?:open |show )?(?:the )?task view|show (?:me )?all(?: my)? windows": "win+tab", r"(?:open )?(?:a )?new desktop": "win+ctrl+d", r"next desktop": "win+ctrl+right", r"(?:previous|last) desktop": "win+ctrl+left",
    r"(?:open |start )?(?:the )?snipping tool|snip(?: (?:this|that|something))?": "win+shift+s", r"(?:start|stop) recording(?: (?:my|the) screen)?|record my screen": "win+alt+r",
    r"(?:find|search) (?:on|in) (?:this |the )?page": "ctrl+f", r"(?:open )?(?:the )?dev(?:eloper)? tools": "f12",
}
SETTINGS = {
    r"display|screen|monitor|resolution": "display", r"sound|audio": "sound", r"bluetooth": "bluetooth", r"wi ?fi": "network-wifi", r"network|internet": "network", r"vpn": "network-vpn",
    r"windows update|update": "windowsupdate", r"apps?|installed apps": "appsfeatures", r"startup(?: apps)?": "startupapps", r"default apps": "defaultapps", r"storage": "storagesense",
    r"notifications?": "notifications", r"wallpaper|background": "personalization-background", r"personali[sz]ation|theme|colou?rs?": "personalization", r"taskbar": "taskbar", r"mouse": "mousetouchpad",
    r"keyboard|typing": "typing", r"power|battery|sleep": "powersleep", r"privacy": "privacy", r"microphone privacy": "privacy-microphone", r"camera": "camera", r"night ?light": "nightlight",
    r"date|time|clock": "dateandtime", r"language": "regionlanguage", r"printers?": "printers", r"accounts?": "yourinfo", r"game ?mode|gaming": "gaming-gamemode", r"about|pc info|system info": "about", r"accessibility": "easeofaccess",
}
NUM = {"half": 50, "max": 100, "maximum": 100, "full": 100, "min": 0, "minimum": 0, "zero": 0, "ten": 10, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80,
       "ninety": 90, "a hundred": 100, "hundred": 100, "a quarter": 25}
N = r"(\d{1,3}|" + "|".join(sorted(NUM, key=len, reverse=True)) + r")(?: ?%| percent| procent)?"
SMALL = {"a": 1, "an": 1, "one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twice": 2, "couple": 2, "a couple": 2, "a few": 3, "few": 3}


def num(s):
    return min(100, int(s)) if str(s).isdigit() else NUM.get(s, 50)


def few(s):
    s = (s or "").strip()
    return int(s) if s.isdigit() else SMALL.get(s, 1)


def _known(app, cfg) -> bool:
    if app in windows.PROC or app in ("jarvis", "yourself") or app in (cfg.get("apps") or {}):
        return True
    return bool(IS_WIN and len(app) > 2 and len(app.split()) < 5 and windows.find(app))


def _said(raw, rx):
    """The same words, but the way you said them: with capitals and punctuation."""
    m = re.search(rx, raw or "", re.I | re.S)
    return m.group(1).strip().rstrip(".").strip() if m else ""


PROVE = r"(?:(?:show|prove)(?: me)?(?: that)? (?:it|you|that|this) (?:still )?(?:works?|can)|show me|prove it|(?:test|see|check) if (?:you|it|that) (?:still )?works?|do a (?:quick )?test)"


def wheel(t: str, raw: str = ""):
    """'Take over and ...': he does it himself, with his own eyes and hands. Goes before everything else."""
    t = re.sub(r"^(?:please |(?:can|could|would) you (?:please )?|jarvis |just )+|(?: please| for me| right now| now)+$", "", t).strip()
    a = lambda do, **k: {"type": "pc", "do": do, **k}  # noqa: E731
    full = lambda rx: re.fullmatch(rx, t)  # noqa: E731
    if full(r"(?:stop|hands off|let go|that s enough|give (?:it|me) back(?: control)?|stop using my (?:pc|computer|mouse)|stop (?:it|that))"):
        import takeover
        if takeover.busy():
            return a("hands_off")
    if full(rf"(?:(?:show|prove to)(?: me)?(?: that)? (?:it|you) (?:still )?(?:works?|can control my (?:pc|computer|mouse))|(?:control|move) my (?:pc|computer|mouse)|(?:(?:you have|you ve got|do you have) (?:full )?(?:access|control) (?:to|over|of) my (?:pc|computer|mouse)|(?:can|could|do) you (?:really )?(?:control|use|move) my (?:pc|computer|mouse))(?: (?:please |so |then |and )*{PROVE})?|"
            rf"(?:take over|take control|use my (?:pc|computer|mouse))(?: and| to)? {PROVE}|move (?:my|the) mouse(?: (?:a|round|around|about|little|bit|for me))*|wiggle (?:my|the) mouse)"):
        return a("demo")
    if full(r"(?:take over|take control|use my (?:pc|computer|mouse))(?: and| to)? close (?:the|your|your own) (?:jarvis )?app"):
        return {"type": "app", "do": "hide"}
    m = full(r"(?:take over|take control|use my (?:pc|computer|mouse|screen)|use the (?:pc|computer)|do it (?:yourself|for me)|drive)(?: (?:and|to|then))? (.{4,})")
    if m:
        return a("use_pc", task=_said(raw, r"(?:take over|take control|use (?:my|the) \w+|do it (?:yourself|for me)|drive)[,:]?(?: (?:and|to|then))?[,:]? (.+)$") or m.group(1))
    return None


def parse(t: str, raw: str = "", cfg=None):
    """t: lower case, no punctuation. raw: the original sentence. Returns an action or None."""
    cfg = cfg or {}
    t = re.sub(r"^(?:please |(?:can|could|would) you (?:please )?|jarvis |just )+|(?: please| for me| right now| now)+$", "", t).strip()
    a = lambda do, **k: {"type": "pc", "do": do, **k}  # noqa: E731
    full = lambda rx: re.fullmatch(rx, t)  # noqa: E731

    # ---- what he sees
    if full(r"(?:(?:what(?:'s| is| s)|(?:look at|read|check|describe|explain|summari[sz]e)(?: what(?:'s| is| s))?)(?: on)? (?:my |the |this )?screen|what do you see on (?:my|the) screen|"
            r"what does (?:this|that) (?:error|message|popup|pop up) mean|(?:explain|fix|help me with) (?:this|that) (?:error|message|popup|problem|question)|what am i (?:looking at|doing wrong))") \
            or re.search(r"\b(?:on|at) my screen\b", t) and re.match(r"(?:what|who|which|where|how|why|is|are|can|does|do|look|read|translate|solve|explain|tell|summari[sz]e)\b", t):
        return a("see", q=raw or t)

    # ---- power
    if full(r"(?:lock|lock (?:the|my) (?:pc|computer|screen|workstation)|lock it)"):
        return a("lock")
    if full(r"(?:put (?:the|my) (?:pc|computer) to sleep|(?:pc|computer) sleep|sleep mode|go to sleep mode|sleep (?:the|my) (?:pc|computer))"):
        return a("sleep")
    m = full(r"(shut ?down|turn off|power off|power down|restart|reboot|hibernate)(?: (?:the|my|this))? (?:pc|computer|machine|system|windows)(?: in (\w+) (minute|hour)s?)?") or \
        full(r"(shut ?down|restart|reboot|hibernate)(?: in (\w+) (minute|hour)s?)?")
    if m:
        w = 0 if not m.group(2) else (int(m.group(2)) if m.group(2).isdigit() else NUM.get(m.group(2)) or SMALL.get(m.group(2), 0)) * (60 if m.group(3) == "minute" else 3600)
        return a("restart" if m.group(1) in ("restart", "reboot") else "hibernate" if m.group(1) == "hibernate" else "shutdown", wait=w)
    if full(r"(?:cancel|stop|abort)(?: the)? (?:shut ?down|restart|reboot)|don'?t (?:shut ?down|restart)"):
        return a("cancel_power")
    if full(r"(?:log|sign) (?:me )?(?:out|off)(?: of windows)?"):
        return a("logout")
    if full(r"(?:turn off|switch off|kill) (?:the |my )?(?:screens?|monitors?|displays?)|(?:screens?|monitors?|displays?) off"):
        return a("screen_off")
    if full(r"empty (?:the |my )?(?:recycle bin|trash|bin)|(?:take|throw) out the trash"):
        return a("empty_bin")

    # ---- sound
    m = full(r"(?:(?:set|put|turn) (?:the )?)?(?:volume|sound)(?: (?:to|at|on))? " + N) or full(r"(?:set|turn|put) (?:it|the volume|the sound) (?:to|at|up to|down to) " + N)
    if m:
        return a("volume", level=num(m.group(1)))
    if full(r"(?:half|full|max(?:imum)?) volume"):
        return a("volume", level=num(t.split()[0].replace("imum", "")))
    m = full(r"(?:(?:a )?(?:lot|much|way) (louder|quieter|softer)|(louder|quieter|softer) (?:a )?(?:lot|much))")
    if m:
        return a("volume", by=25 if "louder" in t else -25)
    if full(r"(?:(?:a )?(?:bit|little)(?: bit)? )?(?:louder|volume up)|turn (?:it|the (?:volume|sound|music)|this) up(?: a (?:bit|little|notch))?|(?:i can t|can t) hear (?:it|this|anything)|crank it(?: up)?|pump it up"):
        return a("volume", by=20 if "crank" in t or "pump" in t else 10)
    if full(r"(?:(?:a )?(?:bit|little)(?: bit)? )?(?:quieter|softer|volume down)|turn (?:it|the (?:volume|sound|music)|this) down(?: a (?:bit|little|notch))?|(?:it s|that s|this is)? ?too loud"):
        return a("volume", by=-10)
    if full(r"(?:what(?:'s| is| s)|how loud is) (?:the |my )?(?:volume|it|sound)"):
        return a("volume")
    m = full(r"(.+?)(?: s)? volume(?: (?:to|at))? " + N)
    if m and _known(m.group(1).removeprefix("set "), cfg):
        return a("app_volume", app=m.group(1).removeprefix("set "), level=num(m.group(2)))
    if full(r"(?:sound|audio|pc|computer) (?:off|on)|(?:un)?mute(?: (?:the|my))?(?: (?:sound|volume|audio|pc|computer|everything|speakers))?|silence|shush"):
        return a("mute", on=None if t in ("mute",) else not re.search(r"unmute| on$", t))
    m = full(r"(?:(un)?mute|turn (on|off)|switch (on|off)) (?:my |the )?(?:mic|microphone)|(?:my |the )?(?:mic|microphone) (on|off|mute|unmute)")
    if m:
        w = next((x for x in m.groups()[1:] if x), "")
        return a("mic", on=bool(m.group(1)) or w in ("on", "unmute"))
    m = full(r"(?:switch|change|set|move|put|use)(?: (?:the |my )?(?:sound|audio|music|output|sound output|audio output))?(?: (?:to|over to|on|through|from))? (?:my |the )?"
             r"(headphones?|headsets?|speakers?|ear ?buds|ear ?pods|air ?pods|tv|television|monitor speakers?|monitor sound|soundbar|(?:usb|bluetooth) (?:headset|speakers?|headphones?))(?: (?:for (?:the )?(?:sound|audio)))?")
    if m:
        return a("output", name=m.group(1))
    m = full(r"(?:switch|change|set|move) (?:the |my )?(?:sound|audio|output|sound output|audio output) (?:to|over to) (?:my |the )?(.+)")
    if m:
        return a("output", name=m.group(1))
    if full(r"(?:switch|change|next|other) (?:the |my )?(?:sound|audio)?(?: ?(?:output|device|sound device|audio device))"):
        return a("output", name="")
    m = full(r"(?:set |turn |put )?(?:the )?(.+?)(?: s)?(?: volume)? (?:to|at|on) " + N) if "volume" in t or "%" in t or "percent" in t else None
    if m and _known(m.group(1).removesuffix(" volume"), cfg):
        return a("app_volume", app=m.group(1).removesuffix(" volume"), level=num(m.group(2)))
    m = full(r"(?:turn|make) (?:the )?(.+?)(?: volume)? (up|down|louder|quieter|softer)(?: a (?:bit|little|lot))?") or full(r"(?:turn) (up|down) (?:the )?(.+?)(?: volume)?")
    if m:
        x, y = m.groups()
        app, d = (y, x) if x in ("up", "down") else (x, y)
        if app not in ("it", "this", "music", "the music", "volume", "sound") and _known(app, cfg):
            return a("app_volume", app=app, by=(30 if t.endswith("lot") else 15) * (1 if d in ("up", "louder") else -1))
    m = full(r"(un)?mute (?:the )?(.+)")
    if m and _known(m.group(2), cfg) and m.group(2) != "discord":
        return a("app_volume", app=m.group(2), mute=not m.group(1))

    # ---- screen and Windows itself
    m = full(r"(?:(?:set|turn|put) (?:the |my )?)?(?:screen |monitor )?brightness(?: (?:to|at|on))? " + N)
    if m:
        return a("brightness", level=num(m.group(1)))
    if full(r"(?:screen brighter|brighter screen|brightness up|(?:make|turn) (?:the |my )?(?:screen|monitor|brightness)s? (?:brighter|up)|(?:turn up|raise) (?:the |my )?(?:screen )?brightness)"):
        return a("brightness", by=20)
    if full(r"(?:(?:dimmer|darker) screen|screen (?:dimmer|darker)|brightness down|dim (?:the |my )?(?:screen|monitor)s?|(?:make|turn) (?:the |my )?(?:screen|monitor|brightness)s? (?:dimmer|darker|down)|(?:turn down|lower) (?:the |my )?(?:screen )?brightness)"):
        return a("brightness", by=-20)
    sw = r"(?:turn |switch |put |set )?(?:(on|off) )?(?:the |my )?{}(?: (?:mode))?(?: (on|off))?"
    for what, rx in (("night", r"(?:night ?light|blue light filter|warm screen)"), ("bluetooth", r"bluetooth"), ("dark", r"(?:windows )?dark ?mode|dark theme")):
        m = full(sw.format(f"(?:{rx})"))
        if m and (m.group(1) or m.group(2)):
            return a(what, on="on" in (m.group(1), m.group(2)))
    m = full(r"(?:turn on |switch to |go |use |enable )?(?:windows )?(dark|light) (?:mode|theme)")
    if m:
        return a("dark", on=m.group(1) == "dark")
    m = full(r"(?:open|show|go to)(?: me)? (?:the |my )?(?:windows )?(.+?) settings")
    if m:
        for rx, page in SETTINGS.items():
            if re.fullmatch(rx, m.group(1)):
                return a("settings", page=page)
    if full(r"(?:open |change )?(?:the |my )?(?:wallpaper|desktop background)"):
        return a("settings", page="personalization-background")

    # ---- facts about this PC
    if full(r"how long (?:has|is) (?:the|my|this) (?:pc|computer) (?:been )?(?:on|up|running)|(?:what(?:'s| is| s) (?:the|my) )?uptime"):
        return a("fact", what="uptime")
    if full(r"how much (?:disk |free |storage )*(?:space|storage)(?: do i have| is (?:left|free))?(?: left| free)?(?: on (?:my|the|this) .+)?|is my (?:disk|drive) full"):
        return a("fact", what="disk")
    if full(r"what(?:'s| is| s) (?:using|eating|hogging)(?: up)?(?: all)? (?:my|the) (?:cpu|processor|memory|ram|pc)|why is my (?:pc|computer) (?:so )?slow|what(?:'s| is| s) slowing (?:down )?my (?:pc|computer)(?: down)?"):
        return a("fact", what="busy")
    if full(r"what(?:'s| is| s) my (?:local )?ip(?: address)?"):
        return a("fact", what="ip")
    if full(r"what(?:'s| is| s)(?: on)? (?:my|the) battery(?: at)?|(?:how much )?battery(?: (?:level|left|do i have))?"):
        return a("fact", what="battery")

    # ---- windows
    if full(r"(?:minimi[sz]e|hide) (?:everything|all(?: (?:the|my))?(?: windows)?|all my windows)|(?:show|go to|give me)(?: me)? (?:the |my )?desktop|clear (?:the |my )?(?:screen|desktop)"):
        return a("min_all")
    m = full(r"(?:minimi[sz]e|hide|close) everything (?:except|but) (?:the |for )?(.+)")
    if m and "close" not in t:
        return a("min_all", but=m.group(1))
    if full(r"(?:bring|get) (?:everything|all(?: my)? windows|them)(?: all)? back|(?:restore|unhide|show) (?:everything|all(?: my| the)? windows)"):
        return a("key", keys="win+shift+m")
    if full(r"close (?:everything|all(?: (?:the|my))?(?: open)? (?:windows|apps|programs)|all of it)"):
        return a("close_all")
    if full(r"(?:next|other|previous|last|switch) window|switch windows|alt tab|(?:go )?back to (?:the |my )?(?:last|previous) (?:window|app)"):
        return a("key", keys="alt+tab")
    if full(r"what(?:'s| is| s)(?: all)? open|what (?:windows|apps|programs) (?:are|do i have) (?:open|running)|(?:which|what) windows are open"):
        return a("windows")
    m = full(r"(?:put|show|set|open)? ?(?:the )?(.+?) (?:and|next to|beside) (?:the )?(.+?)(?: (?:side by side|next to each other|beside each other))") or full(r"(?:put|move) (?:the )?(.+?) (?:next to|beside) (?:the )?(.+)")
    if m and _known(m.group(1), cfg) and _known(m.group(2), cfg):
        return a("beside", app=m.group(1), other=m.group(2))
    m = full(r"(?:save|remember|store) (?:this|my|the|these) (?:window )?(?:layout|windows|setup|window setup)(?: (?:as|called) (?:my )?(.+?)(?: layout)?)?") or full(r"save (?:layout|windows) as (.+)")
    if m:
        return a("layout_save", name=m.group(1) or "main")
    m = full(r"(?:use|load|open|restore|set up|switch to|go to|give me|start)? ?(?:my |the )?(.+?) layout")
    if m and (m.group(1) in windows.layouts() or re.match(r"(?:use|load|restore|set up|switch to|give me)", t)):
        return a("layout", name=m.group(1))
    m = full(r"(?:delete|remove|forget) (?:my |the )?(.+?) layout")
    if m:
        return a("layout_del", name=m.group(1))
    act = full(r"(minimi[sz]e|hide|maximi[sz]e|restore|close|quit|exit)(?: (?:the |my )?(.+?))?(?: window| app)?")
    if act and (not act.group(2) and act.group(1) not in ("hide", "restore", "close", "quit", "exit") or act.group(2) and (re.fullmatch(THIS, act.group(2)) or _known(act.group(2), cfg))):
        v = act.group(1)
        return {"type": "window", "app": act.group(2) or "this", "where": "",
                "action": "minimize" if v[:4] in ("mini", "hide") else "maximize" if v[:4] == "maxi" else "restore" if v == "restore" else "close"}
    if full(r"(?:make (?:it|this)(?: window)? )?(?:bigger|full size|as big as possible)"):
        return {"type": "window", "app": "this", "action": "maximize", "where": ""}
    m = full(rf"(?:snap|move|put|throw|drag|send|shove|place)(?: (?:the |my )?(.+?))? (?:to|on|in|into|over to)? ?(?:the |my )?((?:top |bottom |upper |lower )?(?:left|right)(?: (?:half|side|corner|top|bottom))?|(?:other|second|next|main|first|left|right) (?:screen|monitor|display)|(?:screen|monitor) (?:one|two|1|2)|cent(?:er|re)|middle|top|bottom)(?: (?:side|half|of (?:the|my) screen))*") or \
        full(rf"({THIS}) (?:to|on) (?:the )?(left|right|other screen|other monitor|main screen|middle|center|top|bottom)")
    m = m or full(r"()((?:top|bottom) (?:left|right)|(?:left|right) half)(?: corner| of (?:the|my) screen)?")
    if m and (not m.group(1) or re.fullmatch(THIS, m.group(1)) or _known(m.group(1), cfg)):
        pos = windows.parse_pos(m.group(2)) or "center"
        return {"type": "window", "app": m.group(1) or "this", "action": "move", "where": pos}
    m = full(r"(?:switch|go|change|jump|get me|take me)(?: back| over)* to (?:the |my )?(.+?)(?: window| app)?") or full(r"(?:focus(?: on)?|bring up|pull up) (?:the |my )?(.+?)(?: window| app)?") or \
        full(r"bring (?:the |my )?(.+?) (?:to the front|up|forward|back)")
    if m and _known(m.group(1), cfg) and m.group(1) not in ("youtube", "settings"):
        return {"type": "window", "app": m.group(1), "action": "switch", "where": ""}
    m = full(r"(?:kill|force(?: ?quit| close)|end|terminate) (?:the )?(.+?)(?: process| task)?")
    if m and _known(m.group(1), cfg):
        return a("kill", app=m.group(1))

    # ---- typing and clicking
    m = full(r"(?:type|type in|type out|write down here|enter the text) (.+)")
    if m and not re.match(r"(?:a|an) (?:\w+ )?(?:poem|story|letter|email|essay|song|script)\b", m.group(1)):
        text = _said(raw, r"\btype(?: in| out)?[,:]? (.+)$") or m.group(1)
        send = re.search(r"[, ]+(?:and |then |and then )(?:press |hit )?(?:enter|send it|send)[.! ]*$", text, re.I)
        return a("type", text=text[:send.start()].rstrip(" ,.") if send else text, enter=bool(send))
    if full(r"(?:start|begin) (?:dictating|dictation|typing(?: (?:what|everything) i say)?)|dictation(?: mode)?(?: on)?|take (?:a note here|dictation)|type what i say"):
        return a("dictate")
    m = full(r"(?:(double|right|middle) )?click(?: on)?(?: number)? (\d{1,3})") or full(r"(?:(double|right) )?(?:click )?number (\d{1,3})")
    if m:
        return a("mark", n=int(m.group(2)), how=m.group(1) or "")
    m = full(r"(?:(double|right|middle) )?click(?: (here|on it|it))?")
    if m:
        return a("click", how=m.group(1) or "", name="")
    m = full(r"(?:(?:(double|right|middle) )?click|press|hit|tap)(?: on)? (?:the )?(.+)")
    if m:
        key = re.sub(r"\b(?:key|keys|the|and|plus|button)\b", " ", m.group(2))
        how = few(k.group(1)) if (k := re.search(r"(\w+) times$", key)) else 2 if key.rstrip().endswith("twice") else 1
        key = " ".join(re.sub(r"\w+ times$|twice$", "", key).replace("page up", "pageup").replace("page down", "pagedown").replace("arrow", "").split())
        if not t.startswith(("click", "double", "right", "middle")) and (len(key.split()) > 1 or len(key) == 1 or key in inputs.VK or key in inputs.SAME) and "button" not in t:
            try:
                return a("key", keys="+".join(inputs.names(key)), times=how)
            except ValueError:
                pass
        if t.startswith(("click", "double", "right", "middle")) or t.endswith("button"):
            return a("click", name=_said(raw, r"\b(?:click|press|hit|tap)(?: on)? (?:the )?(.+)$") or m.group(2), how=m.group(1) or "")
    if full(r"(?:show|give)(?: me)? (?:the )?numbers|number (?:everything|the buttons)|numbers on"):
        return a("marks", on=True)
    if full(r"(?:hide|remove) (?:the )?numbers|numbers off"):
        return a("marks", on=False)
    m = full(r"(?:scroll|go) (up|down|left|right)(?: (?:a )?(bit|little|lot|more|(?:\w+ )?times|page))?(?: more)?") or full(r"keep scrolling()()")
    if m:
        return a("scroll", way=m.group(1) or "down", much={"bit": 2, "little": 2, "lot": 20}.get(m.group(2) or "", 7))
    for rx, keys in KEYS.items():
        if full(rx) and not (t in ("zoom in", "zoom out") and _globe()):
            return a("key", keys=keys)
    m = full(r"(?:go to )?tab (?:number )?(\d|one|two|three|four|five|six|seven|eight)|(?:go to )?(first|last) tab")
    if m:
        return a("key", keys=f"ctrl+{9 if m.group(2) == 'last' else 1 if m.group(2) else few(m.group(1))}")

    # ---- clipboard and screenshots
    if full(r"(?:take|make|grab)(?: me)? (?:a )?(?:screen ?shot|screen ?grab|picture of (?:my|the) screen)(?: of (?:everything|my screen|the screen|all(?: my)? screens))?|screen ?shot(?: this)?"):
        return a("shot")
    if full(r"(?:take |make )?(?:a )?screen ?shot (?:of )?(?:just )?(?:this|the|that|current)(?: \w+)?(?: window| app)"):
        return a("shot", window=True)
    if full(r"(?:read(?: me)?|what(?:'s| is| s)(?: on)?) (?:my |the )?clipboard(?: out| aloud)?|what did i (?:just )?copy|read (?:me )?what i(?: just)? copied"):
        return a("clip")
    if full(r"(?:clear|empty|wipe) (?:my |the )?clipboard"):
        return a("clip", clear=True)
    m = full(r"(translate|explain|summari[sz]e|read(?: me| out| aloud)?|check|fix|rewrite|simplify) (?:the )?(?:selected text|selection|what i(?: ve| have)?(?: just)? (?:selected|copied)|what(?:'s| is| s) on my clipboard|(?:my |the )?clipboard)(?: (?:to|in|into) (\w+))?")
    if m:
        return a("text", how=m.group(1), to=m.group(2) or "", selected="select" in t)

    # ---- files
    f = _files(t, raw, a, full)
    if f:
        return f
    return None


def _globe() -> bool:
    try:
        import world
        return world.alive()
    except Exception:
        return False


def _files(t, raw, a, full):
    import files
    kinds = r"(?:files?|documents?|docs?|folders?|pictures?|photos?|images?|videos?|movies?|songs?|pdfs?|spreadsheets?|presentations?|powerpoints?|zips?|installers?)"
    places = r"(?:downloads?|documents?|desktop|pictures|photos|videos|music)"
    m = full(rf"(?:open|show|go to)(?: me)? (?:the |my )?({places}) folder|(?:open|show)(?: me)? (?:the |my )?(downloads|documents|pictures)")
    if m:
        return a("folder", name=m.group(1) or m.group(2))
    m = full(rf"(?:open|show|play)(?: me)? (?:the |my )?(?:last|latest|newest|most recent) (download|screen ?shot|{kinds})(?: (?:i )?(?:downloaded|made|took|from (?:my |the )?(?:downloads|desktop|documents)))?")
    if m:
        return a("newest", kind=m.group(1).replace(" ", ""))
    m = full(rf"(?:find|search for|look for|where(?:'s| is| s| are)|locate|open)(?: me)? (?:the |my |a |an )?({kinds}) (?:called |named |about |with |for )?(.+?)(?: (?:on|in) (?:my |the )?(?:pc|computer|{places})(?: folder)?)?") or \
        full(rf"(?:find|search for|look for|where(?:'s| is| s| are)|locate|open)(?: me)? (?:the |my )()(.+?) (?:on|in|from) (?:my |the )?(?:pc|computer|files|{places})(?: folder)?")
    if not m:
        x = full(rf"(?:find|search for|look for|where(?:'s| is| s| are)|locate|open)(?: me)? (?:the |my )?(.+?) ({kinds})")
        x = x or full(rf"(?:find|search for|look for|where(?:'s| is| s| are)|locate|open)(?: me)? (?:the |my )?(.+?) ({kinds}) (?:on|in|from) (?:my |the )?(?:pc|computer|{places})(?: folder)?")
        m = x and x.group(1) not in ("a new", "new", "last") and [None, x.group(2), x.group(1)]
    if m:
        k, n = (m[1], m[2]) if isinstance(m, list) else (m.group(1), m.group(2))
        if not re.search(r"\b(?:map|globe|spotify|youtube|google|internet|web)\b", t):
            return a("find", kind=re.sub(r"^(?:files?|docs?)$", "", k or ""), name=n, open=t.startswith(("open", "show", "play")))
    if full(r"open (?:it|that|that one|the file|that file)") and files.current():
        return a("open_file")
    if full(r"(?:show|open) (?:it|that|the file)(?: to me)? in (?:its|the|a) folder|where is (?:it|that file)(?: saved)?") and files.current():
        return a("reveal")
    m = full(rf"(move|copy) (?:the |my )?(.+?) (?:to|into|in) (?:the |my )?(.+?)(?: folder)?")
    if m and (m.group(3) in files.ALSO or m.group(3) in files.GUID or t.endswith("folder")):
        return a("move", name=m.group(2), to=m.group(3), copy=m.group(1) == "copy")
    m = full(r"rename (?:the |my )?(.+?) (?:to|as|into) (.+)")
    if m:
        return a("rename", name=m.group(1), to=_said(raw, r"\brename .+? (?:to|as|into) (.+)$") or m.group(2))
    m = full(rf"(?:make|create|add)(?: me)? (?:a |an )?(?:new )?folder(?: (?:called|named) (.+?))?(?: (?:on|in) (?:the |my )?({places})(?: folder)?)?")
    if m:
        n = _said(raw, rf"\bfolder (?:called |named )(.+?)(?: (?:on|in) (?:the |my )?{places}(?: folder)?)?[.!]?$") if m.group(1) else ""
        return a("mkdir", name=n or m.group(1) or "New folder", where=m.group(2) or "desktop")
    m = full(rf"(?:delete|remove|trash|throw away) (?:the |my )?(?:(?:{kinds}) (?:called |named )?(.+)|(.+?) (?:file|folder|document)|(it|that file|this file|that folder))")
    if m and (m.group(1) or m.group(2) or files.current()):
        return a("delete", name=m.group(1) or m.group(2) or "it")
    return None


def risk(act: dict):
    """What to ask first, or None. Everything else just happens."""
    if act.get("type") != "pc" or act.get("do") not in RISKY:
        return None
    do = act["do"]
    if do == "delete":
        import files
        p = files.current(act.get("name", ""))
        act["path"] = str(p) if p else ""           # exactly this one, also when something changes before you say yes
        return f"Put {files.nice(p)} in the recycle bin?" if p else None
    if do == "kill":
        return f"Force {act.get('app')} to close? Unsaved work is lost."
    if act.get("wait"):
        return RISKY[do].rstrip("?") + f" in {round(act['wait'] / 60)} minutes?"
    return RISKY[do]


# ------------------------------------------------------------------ doing it
def _ps(script, wait=20):
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", script], capture_output=True, text=True, timeout=wait, creationflags=NOWIN)
    return r.returncode == 0, (r.stdout or r.stderr).strip()


def _audio():
    import comtypes
    comtypes.CoInitialize()
    from pycaw.pycaw import AudioUtilities
    return AudioUtilities


def outputs() -> list:
    """Speakers and headsets that are connected: [(id, name)]."""
    return [(d.id, d.FriendlyName) for d in _audio().GetAllDevices(0, 1) if d and d.FriendlyName]


SOUNDS = {"headphone": r"head|koptelefoon|hoofdtelefoon|ear|buds|pods|hyperx|arctis|steelseries|razer|jabra|bose|wh-", "speaker": r"speaker|luidspreker|realtek|soundbar|sonos", "earbud": r"bud|ear|pod",
          "tv": r"tv|hdmi|samsung|lg|philips|sony", "monitor": r"hdmi|display|nvidia|monitor", "soundbar": r"bar"}


def output(name="") -> str:
    from rapidfuzz import fuzz
    au, devs = _audio(), outputs()
    if len(devs) < 2:
        return "There's only one sound device connected."
    now = au.GetSpeakers().id
    if name:
        n = re.sub(r"s$", "", name.lower().replace(" ", ""))
        rx = next((v for k, v in SOUNDS.items() if k in n or n in k or (k == "headphone" and n in ("headset", "airpod", "earpod"))), None)
        best = max(devs, key=lambda d: (fuzz.partial_ratio(name.lower(), d[1].lower()) >= 85, bool(rx and re.search(rx, d[1], re.I)), d[0] != now))
        if fuzz.partial_ratio(name.lower(), best[1].lower()) < 85 and not (rx and re.search(rx, best[1], re.I)):
            return f"I don't see {name}. Connected are: {', '.join(d[1].split(' (')[0] for d in devs[:4])}."
    else:
        i = next((i for i, d in enumerate(devs) if d[0] == now), -1)
        best = devs[(i + 1) % len(devs)]
    from pycaw.constants import ERole
    au.SetDefaultDevice(best[0], [ERole.eConsole, ERole.eMultimedia, ERole.eCommunications])
    return f"Sound is on {re.sub(r'[(].*', '', best[1]).strip() or best[1]}."


def mic(on: bool) -> str:
    from ctypes import POINTER, cast
    from comtypes import CLSCTX_ALL
    from pycaw.pycaw import IAudioEndpointVolume
    n = 0
    for d in _audio().GetAllDevices(1, 1):
        try:
            v = cast(d._dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None), POINTER(IAudioEndpointVolume))
            v.SetMute(0 if on else 1, None)
            n += 1
        except Exception as e:
            print("[pc] mic:", e)
    if not n:
        return "I can't find a microphone."
    return "Your mic is on." if on else "Your mic is off. I'm deaf now too, so type mic on in my app when you want me back."


def app_volume(app, level=None, by=None, mute=None) -> str:
    want = windows.PROC.get(app, app.replace(" ", "") + ".exe").removesuffix(".exe")
    hit = []
    try:
        sessions = _audio().GetAllSessions()
    except OSError:
        return "I can't find a sound device."
    for s in sessions:
        try:
            n = s.Process.name().lower().removesuffix(".exe") if s.Process else ""
        except Exception:
            continue
        if n and (n == want or want in n or app == "browser" and n + ".exe" in windows.BROWSERS):
            v = s.SimpleAudioVolume
            if mute is not None:
                v.SetMute(1 if mute else 0, None)
            else:
                v.SetMasterVolume(max(0.0, min(1.0, level / 100 if level is not None else v.GetMasterVolume() + by / 100)), None)
            hit.append(n)
    return None if hit else f"{app.capitalize()} isn't making any sound right now."


def brightness(level=None, by=None) -> str:
    """Real monitors listen over the cable (DDC/CI), laptops through Windows."""
    done = 0
    if IS_WIN:
        from ctypes import wintypes
        dx = ctypes.windll.dxva2

        class PM(ctypes.Structure):
            _fields_ = [("h", wintypes.HANDLE), ("name", ctypes.c_wchar * 128)]
        for m in windows._monitors():
            n = wintypes.DWORD()
            if not dx.GetNumberOfPhysicalMonitorsFromHMONITOR(wintypes.HMONITOR(m["h"]), ctypes.byref(n)) or not n.value:
                continue
            pm = (PM * n.value)()
            dx.GetPhysicalMonitorsFromHMONITOR(wintypes.HMONITOR(m["h"]), n, pm)
            for p in pm:
                lo, cur, hi = wintypes.DWORD(), wintypes.DWORD(), wintypes.DWORD()
                if dx.GetMonitorBrightness(wintypes.HANDLE(p.h), ctypes.byref(lo), ctypes.byref(cur), ctypes.byref(hi)) and hi.value > lo.value:
                    span = hi.value - lo.value
                    v = lo.value + span * level / 100 if level is not None else cur.value + span * by / 100
                    done += bool(dx.SetMonitorBrightness(wintypes.HANDLE(p.h), int(max(lo.value, min(hi.value, v)))))
            dx.DestroyPhysicalMonitors(n, pm)
        if not done:
            want = f"{level}" if level is not None else f"[Math]::Max(0,[Math]::Min(100,(Get-CimInstance -Namespace root/WMI WmiMonitorBrightness -ErrorAction Stop)[0].CurrentBrightness+({by})))"
            done, _ = _ps("$b=" + want + "; $m=Get-CimInstance -Namespace root/WMI WmiMonitorBrightnessMethods -ErrorAction Stop; $m | Invoke-CimMethod -MethodName WmiSetBrightness -Arguments @{Timeout=0;Brightness=[byte]$b} -ErrorAction Stop | Out-Null")
    return None if done else "Your screen doesn't let me change its brightness. Some have DDC/CI turned off in their own menu."


def night(on: bool) -> str:
    """A warm screen, through the colour table of the graphics card."""
    from ctypes import wintypes
    g, u = ctypes.windll.gdi32, ctypes.windll.user32
    g.CreateDCW.restype = ctypes.c_void_p
    g.SetDeviceGammaRamp.argtypes, g.DeleteDC.argtypes = [ctypes.c_void_p, ctypes.c_void_p], [ctypes.c_void_p]

    class DD(ctypes.Structure):
        _fields_ = [("cb", wintypes.DWORD), ("name", ctypes.c_wchar * 32), ("text", ctypes.c_wchar * 128), ("flags", wintypes.DWORD), ("id", ctypes.c_wchar * 128), ("key", ctypes.c_wchar * 128)]
    ramp = (ctypes.c_ushort * 768)()
    for c, k in enumerate((1.0, .82, .62) if on else (1.0, 1.0, 1.0)):
        for i in range(256):
            ramp[c * 256 + i] = min(65535, int(i * 257 * k))
    i, ok = 0, 0
    while True:
        d = DD(cb=ctypes.sizeof(DD))
        if not u.EnumDisplayDevicesW(None, i, ctypes.byref(d), 0):
            break
        i += 1
        if d.flags & 1:
            dc = g.CreateDCW(d.name, None, None, None)
            if dc:
                ok += bool(g.SetDeviceGammaRamp(dc, ramp))
                g.DeleteDC(dc)
    if not ok:
        os.startfile("ms-settings:nightlight")
        return "Your graphics card won't let me, so I opened the night light settings."
    return None


BT = r'''
Add-Type -AssemblyName System.Runtime.WindowsRuntime
$as = ([System.WindowsRuntimeSystemExtensions].GetMethods() | ? { $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1' })[0]
function Aw($t, $r) { $n = $as.MakeGenericMethod($r).Invoke($null, @($t)); $n.Wait(8000) | Out-Null; $n.Result }
[Windows.Devices.Radios.Radio,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
[Windows.Devices.Radios.RadioAccessStatus,Windows.System.Devices,ContentType=WindowsRuntime] | Out-Null
Aw ([Windows.Devices.Radios.Radio]::RequestAccessAsync()) ([Windows.Devices.Radios.RadioAccessStatus]) | Out-Null
$r = Aw ([Windows.Devices.Radios.Radio]::GetRadiosAsync()) ([System.Collections.Generic.IReadOnlyList[Windows.Devices.Radios.Radio]]) | ? { $_.Kind -eq 'Bluetooth' }
if (-not $r) { 'none'; exit 1 }
Aw ($r.SetStateAsync('STATE')) ([Windows.Devices.Radios.RadioAccessStatus])
'''


def shot(window=False):
    """Screenshot to Pictures\\Screenshots and the clipboard. Returns the path."""
    from PIL import ImageGrab
    import files
    with inputs.pixels():
        if window and IS_WIN:
            w = windows.front()
            r = windows.RECT()
            if w:
                ctypes.windll.dwmapi.DwmGetWindowAttribute(ctypes.c_void_p(w["hwnd"]), 9, ctypes.byref(r), ctypes.sizeof(r))
            im = ImageGrab.grab((r.l, r.t, r.r, r.b) if w else None, all_screens=True, include_layered_windows=True)
        else:
            im = ImageGrab.grab(all_screens=True, include_layered_windows=True)
    d = files.roots().get("pictures", Path.home()) / "Screenshots"
    d.mkdir(parents=True, exist_ok=True)
    p = files._free(d / time.strftime("Jarvis %Y-%m-%d %H.%M.%S.png"))
    im.save(p)
    if IS_WIN:
        try:
            import search
            search.to_clipboard(p)
        except Exception as e:
            print("[pc] picture to clipboard:", e)
    files.note(p)
    return p


def fact(what: str) -> str:
    import psutil
    if what == "uptime":
        s = time.time() - psutil.boot_time()
        d, h, m = int(s // 86400), int(s % 86400 // 3600), int(s % 3600 // 60)
        return "On for " + (f"{d} day{'s' * (d != 1)} and {h} hour{'s' * (h != 1)}." if d else f"{h} hour{'s' * (h != 1)} and {m} minute{'s' * (m != 1)}." if h else f"{m} minute{'s' * (m != 1)}.")
    if what == "disk":
        out = []
        for p in psutil.disk_partitions(False):
            if "cdrom" in p.opts or not p.fstype:
                continue
            try:
                u = psutil.disk_usage(p.mountpoint)
            except OSError:
                continue
            if u.total > 8e9:
                out.append(f"{u.free / 1e9:.0f} gigabytes free on {p.device.rstrip(chr(92)).rstrip(':') or p.mountpoint}")
        return (", ".join(out[:4]) or "I can't read your disks") + "."
    if what == "ip":
        import socket
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as s:
            s.connect(("10.255.255.255", 1))
            return f"{s.getsockname()[0]} on your own network."
    if what == "battery":
        b = psutil.sensors_battery()
        return "This PC runs on the socket, no battery." if b is None else f"{b.percent:.0f} percent{', charging' if b.power_plugged else ''}."
    ps = [p for p in psutil.process_iter(["name", "memory_info"]) if p.info["name"] and p.pid]
    for p in ps:
        try:
            p.cpu_percent(None)
        except psutil.Error:
            pass
    time.sleep(.6)
    cpu, ram = {}, {}
    for p in ps:
        n = p.info["name"].removesuffix(".exe")
        if n.lower() in ("system idle process", "idle", "system"):
            continue
        try:
            cpu[n] = cpu.get(n, 0) + p.cpu_percent(None) / psutil.cpu_count()
        except psutil.Error:
            continue
        ram[n] = ram.get(n, 0) + (p.info["memory_info"].rss if p.info["memory_info"] else 0)
    c, r = max(cpu, key=cpu.get), sorted(ram, key=ram.get, reverse=True)[:2]
    return f"{c} uses the most processor, {cpu[c]:.0f} percent. In memory it's {r[0]} with {ram[r[0]] / 1e9:.1f} gigabytes" + (f", then {r[1]} with {ram[r[1]] / 1e9:.1f}." if len(r) > 1 else ".")


_marks = {}


def marks(on=True) -> str:
    """A number on everything you can click."""
    import overlay
    import uia
    _marks.clear()
    if not on:
        overlay.marks([])
        return None
    w = windows.front()
    with inputs.pixels():
        rows = uia.things(w["hwnd"]) if w else []
    if not rows:
        return "I don't see any buttons in this window."
    for i, r in enumerate(rows[:200], 1):
        _marks[i] = r["box"]
    overlay.marks([(i, b[0], b[1]) for i, b in _marks.items()])
    return "Say click and the number."


def _click_at(x, y, how=""):
    import overlay
    with inputs.pixels():
        inputs.move(x, y, .22)
    overlay.click()
    inputs.click({"right": "right", "middle": "middle"}.get(how, "left"), 2 if how == "double" else 1)


def click(name, how="", ctx=None) -> str:
    if not name:
        inputs.click({"right": "right", "middle": "middle"}.get(how, "left"), 2 if how == "double" else 1)
        return None
    import uia
    w = windows.front()
    with inputs.pixels():
        hit = uia.find(w["hwnd"], name) if w else None
    if hit:
        x, y, a, b = hit["box"]
        windows.focus(w["hwnd"])            # something may have popped up in front since you asked
        if not how:
            import overlay
            with inputs.pixels():
                inputs.move(x + a / 2, y + b / 2, .22)
            overlay.click()
            if uia.invoke(hit):
                return None
        _click_at(x + a / 2, y + b / 2, how)
        return None
    import takeover
    if takeover.ready():                # not a named button: look at the picture
        return takeover.start(f"Click on this and nothing else: {name}" + (f" ({how} click)" if how else ""), ctx, small=True)
    return f"I don't see {name}. Say show numbers and pick one."


def run(a: dict, ctx=None):
    """Does one action. Returns what to say, or None when you can see it happened."""
    do = a.get("do")
    try:
        return _run(do, a, ctx)
    except (ValueError, RuntimeError) as e:
        return str(e)


def _run(do, a, ctx):
    import files
    if do == "key":
        k = a.get("keys", "")
        if k == "incognito":
            w = windows.front()
            k = "ctrl+shift+p" if w and w["exe"] == "firefox.exe" else "ctrl+shift+n"
        inputs.press(k, a.get("times") or 1)
        return None
    if do == "type":
        inputs.type_text(a.get("text", ""))
        if a.get("enter"):
            time.sleep(.15)
            inputs.press("enter")
        return None
    if do == "dictate":
        if ctx is not None:
            ctx.dictating = True
            ctx.listen_soon()
        return "Go ahead. Say stop dictating when you're done."
    if do == "scroll":
        n = int(a.get("much") or 7)
        inputs.scroll(n if a.get("way") in ("up", "right") else -n, a.get("way") in ("left", "right"))
        return None
    if do == "click":
        return click(a.get("name", ""), a.get("how", ""), ctx)
    if do == "marks":
        return marks(a.get("on", True))
    if do == "mark":
        b = _marks.get(int(a.get("n") or 0))
        if not b:
            return "I don't have that number. Say show numbers first."
        _click_at(b[0] + b[2] / 2, b[1] + b[3] / 2, a.get("how", ""))
        marks(False)
        return None
    if do == "see":
        import vision
        return vision.screen(a.get("q", ""), ctx)
    if do == "demo":
        import takeover
        return takeover.demo()
    if do == "use_pc":
        import takeover
        return takeover.start(a.get("task", ""), ctx)
    if do == "use_ok":
        import appapi
        import takeover
        appapi.save_conf(pc_ok=True)
        if a.get("q"):
            import vision
            return vision.screen(a["q"], ctx)
        return takeover.start(a.get("task", ""), ctx)
    if do == "hands_off":
        import takeover
        takeover.stop("You told me to stop.")
        return None
    if do in ("min_all", "windows", "beside", "layout", "layout_save", "layout_del", "close_all"):
        if do == "layout_del":
            d = windows.layouts()
            if not d.pop(a.get("name", "").lower(), None):
                return f"I don't have a layout called {a.get('name')}."
            import json
            windows.LAYOUTS.write_text(json.dumps(d, indent=1), encoding="utf-8")
            return "Gone."
        if do == "layout_save":
            return windows.save_layout(a.get("name") or "main")
        return {"min_all": lambda: windows.minimize_all(a.get("but")), "windows": windows.spoken_list, "close_all": windows.close_all,
                "beside": lambda: windows.beside(a["app"], a["other"]), "layout": lambda: windows.use_layout(a.get("name", ""))}[do]()
    if do == "volume":
        import actions
        if a.get("level") is None and not a.get("by"):
            v = actions._get_volume()
            return f"The volume is at {round(v * 100)}." if v is not None else "I can't read the volume."
        actions.run({"type": "volume", "set": a["level"]} if a.get("level") is not None else {"type": "volume", "delta": a["by"]}, ctx)
        return None
    if do == "mute":
        import actions
        try:
            v = actions._endpoint_volume()
            v.SetMute(int(not v.GetMute() if a.get("on") is None else a["on"]), None)
        except Exception:
            inputs.press("volumemute")
        return None
    if do == "mic":
        return mic(bool(a.get("on")))
    if do == "output":
        return output(a.get("name", ""))
    if do == "app_volume":
        return app_volume(a["app"], a.get("level"), a.get("by"), a.get("mute"))
    if do == "brightness":
        return brightness(a.get("level"), a.get("by"))
    if do == "night":
        return night(bool(a.get("on")))
    if do == "bluetooth":
        ok, _ = _ps(BT.replace("STATE", "On" if a.get("on") else "Off"))
        return None if ok else "I can't find Bluetooth on this PC."
    if do == "dark":
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as k:
            for n in ("AppsUseLightTheme", "SystemUsesLightTheme"):
                winreg.SetValueEx(k, n, 0, winreg.REG_DWORD, 0 if a.get("on") else 1)
        ctypes.windll.user32.SendMessageTimeoutW(0xFFFF, 0x1A, 0, ctypes.c_wchar_p("ImmersiveColorSet"), 2, 500, None)
        return None
    if do == "settings":
        page = a.get("page", "")
        os.startfile("ms-settings:" + page if re.fullmatch(r"[a-z-]*", page) else "ms-settings:")
        return None
    if do == "lock":
        ctypes.windll.user32.LockWorkStation()
        return None
    if do == "sleep":
        import threading
        threading.Timer(2.5, lambda: ctypes.windll.powrprof.SetSuspendState(0, 0, 0)).start()
        return "Good night."
    if do == "hibernate":
        import threading
        threading.Timer(3, lambda: ctypes.windll.powrprof.SetSuspendState(1, 0, 0)).start()
        return "See you later."
    if do in ("shutdown", "restart"):
        w = max(8, int(a.get("wait") or 0))
        subprocess.run(["shutdown", "/s" if do == "shutdown" else "/r", "/t", str(w)], creationflags=NOWIN)
        return ("Shutting down" if do == "shutdown" else "Restarting") + (f" in {round(w / 60)} minutes. Say cancel shutdown if you change your mind." if w >= 60 else ". See you in a bit.")
    if do == "cancel_power":
        r = subprocess.run(["shutdown", "/a"], creationflags=NOWIN)
        return "Cancelled. We stay on." if r.returncode == 0 else "Nothing was planned."
    if do == "logout":
        subprocess.run(["shutdown", "/l"], creationflags=NOWIN)
        return None
    if do == "screen_off":
        ctypes.windll.user32.PostMessageW(0xFFFF, 0x112, 0xF170, 2)
        return None
    if do == "empty_bin":
        ctypes.windll.shell32.SHEmptyRecycleBinW(None, None, 1 | 2 | 4)
        return "The bin is empty."
    if do == "kill":
        h = windows.find(a["app"])
        exe = windows._exe_of(h) if h else windows.PROC.get(a["app"], "")
        if not exe or exe in ("explorer.exe", "python.exe", "pythonw.exe", "csrss.exe", "winlogon.exe"):
            return f"I can't close {a['app']} that way."
        subprocess.run(["taskkill", "/im", exe, "/f"], creationflags=NOWIN, capture_output=True)
        return f"{a['app'].capitalize()} is gone."
    if do == "fact":
        return fact(a.get("what", ""))
    if do == "shot":
        shot(a.get("window"))
        return "Got it. It's in your screenshots and on your clipboard."
    if do == "clip":
        if a.get("clear"):
            inputs.clipboard("")
            return "Cleared."
        c = inputs.clipboard().strip()
        return "There's no text on your clipboard." if not c else c[:500] + (". And it goes on." if len(c) > 500 else "")
    if do == "text":
        if a.get("selected"):
            old = inputs.clipboard()
            inputs.clipboard("")
            inputs.press("ctrl+c")
            time.sleep(.3)
            c = inputs.clipboard().strip()
            inputs.clipboard(old)
        else:
            c = inputs.clipboard().strip()
        if not c:
            return "I don't see any text there. Select it first, or copy it."
        how = a.get("how", "explain")
        if how.startswith("read"):
            return c[:900]
        import think
        to = f" into {a['to'].capitalize()}" if a.get("to") else " into English" if how == "translate" else ""
        return think.about_text(ctx, f"{how.capitalize()} this text{to}. Keep it short, your answer is read out loud.", c[:12000])

    # ---- files
    if do == "folder":
        p = files.folder(a.get("name", ""))
        if not p:
            return f"I can't find a folder called {a.get('name')}."
        os.startfile(str(p))
        return None
    if do == "newest":
        k = a.get("kind", "")
        if k == "screenshot":
            p = files.newest(files.roots().get("pictures", Path.home()) / "Screenshots") if (files.roots().get("pictures", Path.home()) / "Screenshots").is_dir() else None
        else:
            p = files.newest("downloads", "" if k in ("download", "file", "files") else k) or (files.newest("pictures", k) if k in ("photo", "picture", "image") else None)
        if not p:
            return "I don't see one."
        os.startfile(str(files.note(p)))
        return f"Opening {files.nice(p)}."
    if do == "find":
        hits = files.search(a.get("name", ""), a.get("kind", ""), only="folder" if a.get("kind", "").startswith("folder") else "")
        if not hits:
            return f"I can't find {a.get('name')} in your folders."
        p = files.note(hits[0])
        if a.get("open"):
            os.startfile(str(p))
            return f"Opening {files.nice(p)}."
        if IS_WIN:
            subprocess.Popen(["explorer", "/select,", str(p)])
        return f"Found {files.nice(p)} in {p.parent.name}." + (f" There are {len(hits) - 1} more like it." if len(hits) > 1 else "")
    if do in ("open_file", "reveal", "rename", "move"):
        p = files.current(a.get("name", ""))
        if not p:
            return f"I can't find {a.get('name') or 'it'}."
        if do == "open_file":
            os.startfile(str(p))
            return None
        if do == "reveal":
            subprocess.Popen(["explorer", "/select,", str(p)])
            return f"It's in {p.parent.name}."
        if do == "rename":
            return f"It's called {files.nice(files.rename(p, a.get('to', '')))} now."
        to = files.folder(a.get("to", ""))
        if not to:
            return f"I can't find a folder called {a.get('to')}."
        files.move(p, to, bool(a.get("copy")))
        return f"{'Copied' if a.get('copy') else 'Moved'} {files.nice(p)} to {to.name}."
    if do == "mkdir":
        w = files.folder(a.get("where", "desktop"))
        p = files.new_folder(a.get("name", ""), w)
        return f"Made the folder {p.name} in {p.parent.name}."
    if do == "delete":
        p = Path(a["path"]) if a.get("path") else files.current(a.get("name", ""))
        if not p or not p.exists():
            return f"I can't find {a.get('name') or 'it'}."
        n = files.nice(p)
        files.recycle(p)
        return f"{n} is in the recycle bin."
    return "I don't know how to do that on this PC yet."


# ------------------------------------------------------------------ the same things for the AI, as one tool
TOOL = {"type": "function", "function": {
    "name": "pc",
    "description": "Control this Windows PC. do: key (keys like ctrl+shift+t), type (text), click (name of a button, link or field in the window in front), scroll (way), volume (level 0-100 or by), "
                   "app_volume (app, level or mute), mute, mic (on), output (name of headset or speakers), brightness (level), night, dark, bluetooth (on), lock, sleep, screen_off, "
                   "shutdown, restart, min_all, close_all, beside (app + other side by side), windows (say what's open), layout (name), shot (screenshot), clip (read clipboard), "
                   "find (name, kind, open), folder (name), newest (kind), move (name, to, copy), rename (name, to), mkdir (name, where), delete (name), settings (page), fact (what), "
                   "see (q: a question about what is on his screen), "
                   "use_pc (task: when nothing else fits and it takes several steps with the mouse in an app or website; describe the whole task).",
    "parameters": {"type": "object", "properties": {
        "do": {"type": "string", "enum": ["key", "type", "click", "scroll", "volume", "app_volume", "mute", "mic", "output", "brightness", "night", "dark", "bluetooth", "lock", "sleep", "screen_off",
                                          "shutdown", "restart", "min_all", "close_all", "beside", "windows", "layout", "shot", "clip", "find", "folder", "newest", "move", "rename", "mkdir", "delete", "settings",
                                          "fact", "see", "use_pc"]},
        "keys": {"type": "string"}, "text": {"type": "string"}, "name": {"type": "string"}, "app": {"type": "string"}, "other": {"type": "string"}, "to": {"type": "string"}, "where": {"type": "string"},
        "kind": {"type": "string"}, "way": {"type": "string", "enum": ["up", "down", "left", "right"]}, "level": {"type": "integer"}, "by": {"type": "integer"}, "on": {"type": "boolean"},
        "mute": {"type": "boolean"}, "open": {"type": "boolean"}, "copy": {"type": "boolean"}, "q": {"type": "string"}, "task": {"type": "string"},
        "what": {"type": "string", "enum": ["uptime", "disk", "busy", "ip", "battery"]}, "page": {"type": "string"}}, "required": ["do"]}}}
