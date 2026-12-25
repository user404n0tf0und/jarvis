"""Runs one action. This list, together with pc.py, is everything Jarvis can do: nothing else can be triggered."""
import datetime
import os
import subprocess
import sys
import threading
import webbrowser

import web

import stats
from router import best_app

DRYRUN = bool(os.environ.get("NOVA_DRYRUN"))  # tests: record instead of executing
LOG: list = []
IS_WIN = sys.platform == "win32"
NOWIN = 0x08000000 if IS_WIN else 0


# --- lowest level: the only places that touch the OS -------------------------------
def _startfile(target: str):
    if DRYRUN:
        LOG.append(("startfile", target))
    elif IS_WIN:
        os.startfile(target)  # noqa: S606 - opens shortcuts, URIs and apps from config.json only
    else:
        webbrowser.open(target)


def _shell(cmd: str):
    if DRYRUN:
        LOG.append(("shell", cmd))
    else:
        subprocess.Popen(cmd, shell=True, creationflags=NOWIN)  # noqa: S602 - fixed strings only


def _key(name: str):
    if DRYRUN:
        LOG.append(("key", name))
        return
    import keyboard

    keyboard.send(name)


def _endpoint_volume():
    import comtypes

    comtypes.CoInitialize()     # every thread has to say hello to Windows' sound first
    from pycaw.pycaw import AudioUtilities

    dev = AudioUtilities.GetSpeakers()
    try:
        return dev.EndpointVolume  # newer pycaw
    except AttributeError:
        from ctypes import POINTER, cast

        from comtypes import CLSCTX_ALL
        from pycaw.pycaw import IAudioEndpointVolume

        iface = dev.Activate(IAudioEndpointVolume._iid_, CLSCTX_ALL, None)
        return cast(iface, POINTER(IAudioEndpointVolume))


def _get_volume():
    try:
        return float(_endpoint_volume().GetMasterVolumeLevelScalar())
    except Exception:
        return None


def _set_volume(level: float) -> bool:
    try:
        _endpoint_volume().SetMasterVolumeLevelScalar(max(0.0, min(1.0, level)), None)
        return True
    except Exception:
        return False


# --- actions ----------------------------------------------------------------------
CARD_KINDS = {"steam": "game", "upgrade_code": "project", "open_app": "name", "open_url": None, "youtube": "query", "google": "query",
              "ask_claude": "question", "spotify_play": "query", "spotify_search": "query", "build_code": "name"}


def run(action: dict, ctx) -> str | None:
    """Run one action and show the NOTFOUND launch card when it opens something."""
    kind = action.get("type")
    if kind in CARD_KINDS and not DRYRUN:
        import desktop

        title = {"youtube": "YouTube", "google": "Google", "ask_claude": "Claude",
                 "spotify_play": "Spotify", "spotify_search": "Spotify", "open_url": "Browser", "build_code": "VS Code", "upgrade_code": "VS Code", "steam": "Steam"}.get(kind) \
            or action.get("name", "") or "App"
        key = CARD_KINDS[kind]
        try:
            desktop.launch(title, (action.get(key, "") if key and kind != "open_app" else "OPENEN")[:20] or "OPENEN")
        except Exception:
            pass
        try:
            out = _run(action, ctx)
        except Exception:
            try:
                desktop.launch_fail(title)
            except Exception:
                pass
            raise
        if isinstance(out, str) and out.startswith("I don't have"):
            desktop.launch_fail(title)
        return out
    return _run(action, ctx)


def _run(action: dict, ctx) -> str | None:
    """Run one action. Returns text to speak (or None)."""
    kind = action.get("type")
    cfg = ctx.cfg

    if kind == "open_app":
        name = action.get("name", "")
        apps = cfg.get("apps", {})
        if "spotify" in name.lower():
            _startfile("spotify:")
            return None
        app = best_app(name, apps)
        if not app:
            import agent

            key = name.lower().replace(".com", "").replace("www.", "").strip()
            if key in agent.SITES or "." in name:
                return agent.open_site(name)
            if DRYRUN:
                return f"I don't have {name}."
            import apps_ctl

            return None if apps_ctl.launch(name) else f"I don't have an app called {name} on this PC."
        target = os.path.expandvars(os.path.expanduser(apps[app]))
        if not DRYRUN:
            import windows

            windows.size_after_launch(app)
        if target.startswith(("http://", "https://")):
            web.open_url(target) if not DRYRUN else LOG.append(("browser", target))
        else:
            _startfile(target)
        return None

    if kind == "open_url":
        url = action["url"]
        web.open_url(url) if not DRYRUN else LOG.append(("browser", url))
        return None

    if kind == "open_path":
        _startfile(os.path.expandvars(os.path.expanduser(action["path"])))
        return None

    if kind == "private_browse":
        url = action.get("url", "https://duckduckgo.com")
        _shell(f'start "" msedge --inprivate "{url}"')
        return None

    if kind == "spotify_search":
        from urllib.parse import quote

        _startfile("spotify:search:" + quote(action.get("query", "")))
        return None

    if kind in ("youtube", "google", "ask_claude"):
        import agent

        if kind == "youtube":
            return agent.youtube_play(action.get("query", ""))
        if kind == "google":
            return agent.run_tool("google", {"query": action.get("query", "")}, ctx, None)
        return agent.ask_claude(action.get("question", ""))

    if kind == "say":
        return action.get("text", "")

    if kind == "pc":
        import pc

        if action.get("do") == "forget_all":
            import memory

            memory.clear()
            return "Done. We've never met."
        return pc.run(action, ctx)

    if kind == "memory":
        import memory

        return memory.run(action)

    if kind == "spotify":
        import spotify_ctl

        return spotify_ctl.do(action.get("do", "now"), action.get("query", ""))

    if kind == "command":
        return ctx.command(action.get("text", ""))

    if kind == "app":
        import appapi

        return appapi.run(action)

    if kind == "world":
        import world

        return world.run(action, ctx)

    if kind == "globe":
        import globe

        return globe.run(action)

    if kind == "steam":
        import apps_ctl

        return apps_ctl.steam(action.get("action", "run"), action.get("game", ""))

    if kind == "discord":
        import apps_ctl

        return apps_ctl.discord(action.get("action", "open"), action.get("target", ""))

    if kind == "window":
        import windows

        return windows.control(action.get("app", ""), action.get("action", "move"), action.get("where", ""))

    if kind == "lights":
        import lights

        return lights.control(action.get("action", "on"), action.get("colour", ""), action.get("brightness"))

    if kind == "upgrade_code":
        import builder

        return builder.upgrade(action.get("change", ""), action.get("project", ""), ctx, action.get("engine", ""))

    if kind == "build_code":
        import builder

        return builder.build(action.get("task", ""), action.get("name", ""), ctx, action.get("engine", ""))

    if kind == "spotify_play":
        import spotify_ctl

        return spotify_ctl.play(action.get("query", ""), action.get("kind", "any"))

    if kind == "media":
        _key(action["key"])
        return None

    if kind == "volume":
        if "set" in action:
            level = action["set"] / 100.0
            if _set_volume(level):
                return None
            for _ in range(50):
                _key("volume down")
            for _ in range(int(action["set"] / 2)):
                _key("volume up")
            return None
        delta = action.get("delta", 0)
        cur = _get_volume()
        if cur is not None and _set_volume(cur + delta / 100.0):
            return None
        for _ in range(max(1, abs(delta) // 2)):
            _key("volume up" if delta > 0 else "volume down")
        return None

    if kind == "lock":
        import pc

        return pc.run({"do": "lock"}, ctx)

    if kind == "close_browsers":
        for exe in ("msedge.exe", "chrome.exe", "firefox.exe"):
            _shell(f"taskkill /im {exe} /f")
        return None

    if kind == "time":
        return "It's " + datetime.datetime.now().strftime("%H:%M") + "."

    if kind == "date":
        return "It's " + datetime.datetime.now().strftime("%A, %d %B") + "."

    if kind == "hw_status":
        return stats.spoken_report()

    if kind == "timer":
        sec = int(action["seconds"])
        t = threading.Timer(sec, lambda: ctx.say("Your timer is done."))
        t.daemon = True
        t.start()
        if sec >= 3600:
            return f"Timer set for {sec // 3600} hour{'s' if sec >= 7200 else ''}."
        if sec >= 60:
            return f"Timer set for {sec // 60} minute{'s' if sec >= 120 else ''}."
        return f"Timer set for {sec} seconds."

    if kind == "scram":
        try:
            ctx.llm.unload_all()
        except Exception:
            pass
        _shell('taskkill /fi "windowtitle eq Open WebUI*" /t /f')
        return "Reactor shut down. Models unloaded and Open WebUI stopped."

    return f"I don't know the action {kind}."
