"""Spotify playback through the Web API (needs Spotify Premium + a free developer app client ID).

Without a client ID it falls back to opening the Spotify search page.
"""
import json
import os
import time
from pathlib import Path
from urllib.parse import quote

BASE = Path(__file__).resolve().parent.parent
SCOPES = "user-read-playback-state user-modify-playback-state user-read-currently-playing"
REDIRECT = "http://127.0.0.1:8888/callback"

_sp = None
_err = ""


def _client_id():
    f = BASE / "keys.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8")).get("spotify_client_id", "").strip()
        except Exception:
            return ""
    return ""


def client(interactive=True):
    """Spotipy client using PKCE (no secret). First use opens a browser to log in once.
    interactive=False never opens the browser (used for background info like now playing)."""
    global _sp, _err
    if _sp is not None:
        return _sp
    if not interactive and not (BASE / ".spotify_token").exists():
        return None
    cid = _client_id()
    if not cid:
        _err = "no client id"
        return None
    try:
        import spotipy
        from spotipy.oauth2 import SpotifyPKCE

        auth = SpotifyPKCE(client_id=cid, redirect_uri=REDIRECT, scope=SCOPES,
                           cache_path=str(BASE / ".spotify_token"), open_browser=True)
        _sp = spotipy.Spotify(auth_manager=auth, requests_timeout=8)
        return _sp
    except Exception as e:
        _err = str(e)
        print("[spotify] not available:", e)
        return None


def _device(sp):
    devs = sp.devices().get("devices", [])
    if not devs:
        os.startfile("spotify:")  # start the app, then wait for it to register
        for _ in range(15):
            time.sleep(1)
            devs = sp.devices().get("devices", [])
            if devs:
                break
    if not devs:
        return None
    active = [d for d in devs if d.get("is_active")]
    pc = [d for d in devs if d.get("type") == "Computer"]
    dev = (active or pc or devs)[0]["id"]
    if not active:
        # an open but idle Spotify won't take play commands until playback is moved to it
        try:
            sp.transfer_playback(dev, force_play=False)
            time.sleep(0.8)
        except Exception as e:
            print("[spotify] transfer failed:", e)
    return dev


def _start(sp, dev, **kw):
    """start_playback with one retry after waking the device (404 'no active device')."""
    try:
        sp.start_playback(device_id=dev, **kw)
    except Exception as e:
        if "404" not in str(e) and "NO_ACTIVE_DEVICE" not in str(e).upper():
            raise
        sp.transfer_playback(dev, force_play=True)
        time.sleep(1.2)
        sp.start_playback(device_id=dev, **kw)


def song() -> str:
    """What the Spotify app plays, read from its window title: 'Artist - Song'. Works without any login."""
    try:
        import windows
        w = next((w for w in windows.everything() if w["exe"] == "spotify.exe"), None)
        return w["title"] if w and " - " in w["title"] else ""
    except Exception:
        return ""


def _keys(*combo) -> bool:
    """Press something in the Spotify app and go back to where you were."""
    import inputs
    import windows
    was, h = windows.front(), windows.find("spotify")
    if not h or not windows.focus(h):
        return False
    time.sleep(.25)
    for k in combo:
        if callable(k):
            k()
        else:
            inputs.press(k)
        time.sleep(.12)
    if was and was["hwnd"] != h:
        time.sleep(.15)
        windows.focus(was["hwnd"])
    return True


def play_by_hand(query: str) -> bool:
    """Without the Spotify API: his own quick search in the app, Ctrl+K, and Shift+Enter to play the best hit."""
    import inputs
    import windows
    if not windows.find("spotify"):
        os.startfile("spotify:")
        for _ in range(24):
            time.sleep(.5)
            if windows.find("spotify"):
                time.sleep(2.5)
                break
        else:
            return False
    before = song()
    if not _keys("ctrl+k", "ctrl+a", lambda: inputs.type_text(query), lambda: time.sleep(1.3), "shift+enter", lambda: time.sleep(.3), "esc"):
        return False
    for _ in range(12):
        time.sleep(.25)
        if song() and song() != before:
            return True
    return bool(song())


def do(what: str, query: str = "") -> str:
    """The small things: what's this, like it, shuffle, repeat, queue."""
    if what == "now":
        n = song()
        if n:
            a, _, s = n.partition(" - ")
            return f"{s} by {a}."
        n = now_playing()
        return n + "." if n else "Nothing is playing on Spotify."
    if what == "like":
        return "Added to your liked songs." if _keys("alt+shift+b") else "Spotify isn't open."
    if what == "resume":
        import inputs
        import windows
        if song():
            return None
        if not windows.find("spotify"):
            os.startfile("spotify:")
            for _ in range(20):
                time.sleep(.5)
                if windows.find("spotify"):
                    time.sleep(3)
                    break
        inputs.press("playpause")
        return None
    sp = client(interactive=False)
    try:
        if what.startswith("shuffle"):
            if sp:
                sp.shuffle(what.endswith("on"))
                return "Shuffle is on." if what.endswith("on") else "Shuffle is off."
        elif what.startswith("repeat"):
            if sp:
                sp.repeat("track" if what.endswith("on") else "off")
                return "On repeat." if what.endswith("on") else "Repeat is off."
        elif what == "liked":
            if sp:
                _start(sp, _device(sp), context_uri=f"spotify:user:{sp.current_user()['id']}:collection")
                return "Your liked songs."
        elif what == "queue" and sp:
            t = sp.search(q=query, type="track", limit=1)["tracks"]["items"]
            if not t:
                return f"I can't find {query}."
            sp.add_to_queue(t[0]["uri"])
            return f"{t[0]['name']} is up next."
    except Exception as e:
        print("[spotify]", what, "through the API failed:", str(e)[:160])
    if what.startswith("shuffle"):
        return "I pressed shuffle." if _keys("ctrl+s") else "Spotify isn't open."
    if what.startswith("repeat"):
        return "I pressed repeat." if _keys("ctrl+r") else "Spotify isn't open."
    if what == "liked":
        os.startfile("spotify:collection")
        return "Here they are. Press play once, Spotify doesn't let me."
    return "I need Spotify linked for that."


def play(query: str, kind: str = "any") -> str:
    """Play something. kind: artist | track | album | playlist | any. Returns a short spoken note."""
    query = (query or "").strip()
    sp = client()
    if sp is None:
        if play_by_hand(query):
            return f"Playing {query}."
        os.startfile("spotify:search:" + quote(query))
        return f"Here's {query} on Spotify."
    try:
        kinds = {"artist": "artist", "track": "track", "song": "track", "album": "album",
                 "playlist": "playlist"}.get(kind, "")
        types = kinds or "track,artist,playlist"
        res = sp.search(q=query, type=types, limit=5)
        dev = _device(sp)
        if dev is None:
            return "Spotify isn't running on any device. Open it once and try again."
        a = (res.get("artists") or {}).get("items") or []
        t = (res.get("tracks") or {}).get("items") or []
        al = (res.get("albums") or {}).get("items") or []
        p = [x for x in ((res.get("playlists") or {}).get("items") or []) if x]

        def is_artist_hit():
            return a and (kind == "artist" or a[0]["name"].lower().replace(" ", "") in query.lower().replace(" ", ""))

        if kind == "track" and t:
            _start(sp, dev, uris=[t[0]["uri"]])
            return f"Playing {t[0]['name']} by {t[0]['artists'][0]['name']}."
        if kind == "album" and al:
            _start(sp, dev, context_uri=al[0]["uri"])
            return f"Playing the album {al[0]['name']}."
        if kind == "playlist" and p:
            _start(sp, dev, context_uri=p[0]["uri"])
            return f"Playing the playlist {p[0]['name']}."
        if is_artist_hit():
            try:
                sp.shuffle(True, device_id=dev)
            except Exception:
                pass
            _start(sp, dev, context_uri=a[0]["uri"])
            return f"Playing {a[0]['name']}."
        if t:
            _start(sp, dev, uris=[t[0]["uri"]])
            return f"Playing {t[0]['name']} by {t[0]['artists'][0]['name']}."
        if p:
            _start(sp, dev, context_uri=p[0]["uri"])
            return f"Playing the playlist {p[0]['name']}."
        return f"I couldn't find {query} on Spotify."
    except Exception as e:
        msg = str(e)
        print("[spotify] play failed:", msg)
        if "PREMIUM" in msg.upper():
            return "Spotify says this needs Premium."
        if play_by_hand(query):
            return f"Playing {query}."
        os.startfile("spotify:search:" + quote(query))
        return f"Spotify didn't take the command, so I opened the search for {query}."


def now_playing() -> str:
    sp = client(interactive=False)
    if sp is None:
        return ""
    try:
        cur = sp.current_playback()
        if cur and cur.get("item"):
            it = cur["item"]
            return f"{it['name']} by {', '.join(x['name'] for x in it['artists'])}"
    except Exception:
        pass
    return ""
