"""Audio ducking: other apps go quieter while Jarvis talks, then come back."""
import atexit
import os
import threading
import time
from contextlib import contextmanager

try:
    from pycaw.pycaw import AudioUtilities
    _HAS = True
except Exception:
    _HAS = False

_lock = threading.Lock()
_saved = {}  # pid -> (iface, original volume)


def _coinit():
    try:
        import comtypes
        comtypes.CoInitialize()
    except Exception:
        pass


def _sessions():
    me = os.getpid()
    out = []
    for s in AudioUtilities.GetAllSessions():
        try:
            if s.Process and s.Process.pid != me and s.SimpleAudioVolume and s.State == 1:
                out.append(s)
        except Exception:
            pass
    return out


def _ramp(pairs, ms):
    """pairs: [(iface, start, end)] all faded together."""
    steps = max(1, int(ms / 20))
    for i in range(1, steps + 1):
        f = i / steps
        for iface, a, b in pairs:
            try:
                iface.SetMasterVolume(a + (b - a) * f, None)
            except Exception:
                pass
        time.sleep(ms / steps / 1000)


def _restore(ms=0):
    pairs = []
    for iface, vol in _saved.values():
        try:
            pairs.append((iface, iface.GetMasterVolume(), vol))
        except Exception:
            pass
    _saved.clear()
    if pairs:
        _ramp(pairs, ms) if ms else [p[0].SetMasterVolume(p[2], None) for p in pairs]


@contextmanager
def duck(target=0.25, down_ms=120, up_ms=350, enabled=True):
    if not (_HAS and enabled):
        yield
        return
    _coinit()
    ducked = False
    try:
        with _lock:
            pairs = []
            for s in _sessions():
                iface = s.SimpleAudioVolume
                cur = iface.GetMasterVolume()
                if s.Process.pid not in _saved:
                    _saved[s.Process.pid] = (iface, cur)
                orig = _saved[s.Process.pid][1]
                pairs.append((iface, cur, min(cur, orig * target)))
            if pairs:
                _ramp(pairs, down_ms)
                ducked = True
    except Exception as e:
        print("[audio] duck failed:", e)
    try:
        yield
    finally:
        if ducked:
            with _lock:
                try:
                    _restore(up_ms)
                except Exception as e:
                    print("[audio] restore failed:", e)


def _at_exit():
    try:
        _coinit()
        _restore(0)
    except Exception:
        pass


atexit.register(_at_exit)
