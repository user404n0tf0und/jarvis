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


def play(query: str, kind: str = "any") -> str:
    """Play something. kind: artist | track | album | playlist | any. Returns a short spoken note."""
    query = (query or "").strip()
    sp = client()
    if sp is None:
        os.startfile("spotify:search:" + quote(query))
        return f"Opened Spotify search for {query}. Add a Spotify client ID in Setup-Jarvis to let me press play."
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
