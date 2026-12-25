"""His voice and his ears: playing a line, recording the microphone, and turning other apps down while he talks.

No sounddevice callbacks and no sd.play() on purpose. Those are not safe when two threads talk at the same time: the memory they share is freed
under a running stream, and that ended in "Exception ignored from cffi callback ... MemoryError". Here every stream belongs to one thread, from open to close.
"""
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


# ------------------------------------------------------------------ talking and listening
_voice = threading.Lock()


def play(samples, rate, ev, level=lambda v: None):
    """One piece of speech. One voice at a time; ev cuts it off in the middle of a word."""
    import numpy as np
    import sounddevice as sd
    x = np.ascontiguousarray(samples, dtype=np.float32).reshape(-1, 1)
    step = max(1, int(rate * .05))
    while not _voice.acquire(timeout=.1):
        if ev.is_set():
            return
    try:
        if ev.is_set():
            return
        st = sd.OutputStream(samplerate=rate, channels=1, dtype="float32")
        try:
            st.start()
            for i in range(0, len(x), step):
                if ev.is_set():
                    break
                seg = x[i:i + step]
                level(float(np.sqrt(np.mean(seg * seg))))
                st.write(seg)
            st.abort() if ev.is_set() else st.stop()        # stop() waits until the last bit is out
        finally:
            st.close()
    finally:
        _voice.release()


class Recorder:
    """The microphone, read by its own thread. on_block(samples) gets 50 ms of sound at a time."""

    def __init__(self, device, on_block, on_error=lambda e: None, rate=16000):
        import sounddevice as sd
        self.st, self.on_block, self.on_error, self.off = sd.InputStream(samplerate=rate, channels=1, dtype="float32", blocksize=800, device=device), on_block, on_error, threading.Event()
        try:
            self.st.start()
        except Exception:
            self.st.close()
            raise
        self.t = threading.Thread(target=self._run, daemon=True)
        self.t.start()

    def _run(self):
        try:
            while not self.off.is_set():
                x, _ = self.st.read(800)
                if not self.off.is_set():
                    self.on_block(x[:, 0].copy())
        except Exception as e:
            if not self.off.is_set():
                self.on_error(e)
        finally:
            try:
                self.st.close()
            except Exception:
                pass

    def close(self):
        """Safe from any thread, the recording one included."""
        self.off.set()
        if threading.current_thread() is not self.t:
            self.t.join(1.0)
