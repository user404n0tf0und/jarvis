"""Hand control: a camera (a Raspberry Pi running pi/setup.sh) sees a hand, and the hand is the mouse.

Eye reads the video, hand_track finds the 21 points, Gestures turns them into actions, Mouse carries those out.
Video stays in this house: it goes from the Pi to this PC and is never saved. Only addresses in the home network are accepted.
Nothing moves until an open palm has been held still for a second, and the same gesture stops it.
"""
import io
import ipaddress
import re
import socket
import threading
import time

import numpy as np

PALM, FIST = "open", "fist"


# ------------------------------------------------------------------ from points to gestures
def _ease(v, a, b):
    t = min(1.0, max(0.0, (v - a) / (b - a)))
    return t * t * (3 - 2 * t)


class Gestures:
    """Knows nothing about cameras or Windows, so it can be tested with made-up hands.

    Distances are measured in palms (wrist to middle knuckle), so it works the same close by and far away.
    update() gives actions: ("on",) ("off",) ("move", x, y) in pixels, ("down"/"up", "left"/"right"), ("wheel", steps), ("next",).
    """
    HOLD, REST = 1.0, 120.0

    def __init__(self, speed=1.0):
        self.speed, self.armed = speed, False
        self.reset()
        self.palm_t = None
        self.used = False         # this open palm already switched something
        self.last_seen = 0.0

    def reset(self):
        self.name, self.cand, self.cand_t = "", "", 0.0
        self.pos = self.raw = self.size = self.t = None
        self.vel = np.zeros(2)
        self.down, self.pin, self.drag, self.trail, self.wheel = "", np.zeros(2), False, [], 0.0

    # what the fingers do, in 3D so pointing at the camera works too
    @staticmethod
    def shape(w):
        d = lambda a, b: float(np.linalg.norm(w[a] - w[b]))  # noqa: E731
        palm = max(d(0, 9), 1e-4)
        straight = [d(m, m + 3) / max(d(m, m + 1) + d(m + 1, m + 2) + d(m + 2, m + 3), 1e-6) for m in (5, 9, 13, 17)]
        return straight, d(4, 8) / palm, d(4, 12) / palm, d(4, 5) / palm

    @staticmethod
    def facing(w):
        """1 when the palm (or the back of the hand) looks straight at the camera, 0 from the side."""
        n = np.cross(w[5] - w[0], w[17] - w[0])
        return float(abs(n[2]) / max(np.linalg.norm(n), 1e-9))

    def _read(self, w, p):
        s, pinch, pinch2, thumb = self.shape(w)
        up = [v > .87 for v in s]
        low = [v < .74 for v in s]
        near = .50 if self.down == "left" else .32
        near2 = .50 if self.down == "right" else .32
        if s[0] < .58 and all(low[1:]) and self.down != "left":
            return FIST
        if pinch < near and self.down != "right" and (pinch <= pinch2 or self.down == "left"):
            return "pinch"
        if pinch2 < near2 and self.down != "left" and (up[0] or self.down == "right"):
            return "pinch2"
        if all(up) and thumb > .55 and p[12, 1] < p[0, 1] and self.facing(w) > .55:      # holding a phone is not a palm
            return PALM
        if up[0] and up[1] and low[2] and low[3]:
            return "two"
        if up[0] and low[2] and low[3]:
            return "point"
        if all(low):
            return FIST
        return ""

    def update(self, t, p, w, height):
        out = []
        if p is None:
            if self.t is not None and t - self.t > .35:
                out += self._let_go()
                self.reset()
                self.palm_t, self.used = None, False
            if self.armed and t - self.last_seen > self.REST:
                self.armed = False
                out.append(("off",))
            return out
        self.last_seen = t
        size = float(np.hypot(*(p[0, :2] - p[9, :2])) + np.hypot(*(p[5, :2] - p[17, :2]))) / 1.7
        self.size = size if self.size is None else self.size + .12 * (size - self.size)
        now = np.array([-(p[5, 0] + p[9, 0] + p[13, 0]) / 3, (p[5, 1] + p[9, 1] + p[13, 1]) / 3])     # mirrored, like a mirror
        if self.t is None or t - self.t > .5 or t <= self.t:
            self.t, self.raw, self.pos, self.vel = t, now, now.copy(), np.zeros(2)
            return out
        dt, self.t = t - self.t, t
        v = (now - self.raw) / max(self.size, 1) / dt
        self.raw = now
        self.vel += (1 - np.exp(-2 * np.pi * 2.5 * dt)) * (v - self.vel)
        fast = float(np.hypot(*self.vel))
        # slow hand: a lot of smoothing. Fast hand: almost none, so it doesn't lag behind
        old = self.pos.copy()
        self.pos += (1 - np.exp(-2 * np.pi * (1.3 + 2.2 * fast) * dt)) * (now - self.pos)
        step = (self.pos - old) / max(self.size, 1)
        self.trail = [x for x in self.trail if t - x[0] < .35] + [(t, now[0] / max(self.size, 1), now[1] / max(self.size, 1))]

        g = self._read(w, p)
        if g != self.name:
            if g != self.cand:
                self.cand, self.cand_t = g, t
            wait = .05 if g in ("pinch", "pinch2") or self.down else .09
            if t - self.cand_t < wait:
                g = self.name
            else:
                if self.down and g not in ("pinch", "pinch2"):
                    out += self._let_go()
                self.name, self.wheel = g, 0.0
                if g != PALM:
                    self.palm_t, self.used = None, False
                if g in ("pinch", "pinch2") and self.armed and not self.down:
                    self.down, self.pin, self.drag = "left" if g == "pinch" else "right", np.zeros(2), False
                    out.append(("down", self.down))
        else:
            self.cand = g

        if g == PALM:
            if fast > .8:
                self.palm_t = None
            elif self.palm_t is None:
                self.palm_t = t
            if self.palm_t is not None and t - self.palm_t >= self.HOLD and not self.used:
                self.used, self.armed = True, not self.armed
                out.append(("on",) if self.armed else ("off",))
            dx, dy = now[0] / max(self.size, 1) - self.trail[0][1], now[1] / max(self.size, 1) - self.trail[0][2]
            if self.armed and not self.used and abs(dx) > 1.7 and abs(dy) < abs(dx) * .6:
                self.used, self.trail = True, []
                out.append(("next",))
            return out
        if not self.armed:
            return out
        if g == "two":
            self.wheel -= step[1] * 9 * self.speed
            n = int(self.wheel * 4) / 4
            if n:
                self.wheel -= n
                out.append(("wheel", n))
        elif g == "point" or g in ("pinch", "pinch2"):
            if self.down and not self.drag:       # a click keeps still, a drag has to mean it
                self.pin = self.pin + step
                if np.hypot(*self.pin) < .22:
                    return out
                self.drag = True
            if np.hypot(*step) / dt > .04:
                gain = (190 + 1050 * _ease(fast, .4, 5.0)) * self.speed
                out.append(("move", float(step[0] * gain), float(step[1] * gain)))
        return out

    def _let_go(self):
        b, self.down = self.down, ""
        return [("up", b)] if b else []

    def stop(self):
        out = self._let_go() + ([("off",)] if self.armed else [])
        self.armed = False
        self.reset()
        return out

    def progress(self, t):
        return 0.0 if self.palm_t is None or self.used else min(1.0, (t - self.palm_t) / self.HOLD)


# ------------------------------------------------------------------ the mouse of Windows
class Mouse:
    FLAGS = {("down", "left"): 0x2, ("up", "left"): 0x4, ("down", "right"): 0x8, ("up", "right"): 0x10}

    def __init__(self):
        import ctypes
        from ctypes import wintypes
        self.u, self.c, self.P = ctypes.windll.user32, ctypes, wintypes.POINT
        self.left = np.zeros(2)      # movement still to do
        self.lock, self.wake, self.on, self.last, self.hands_off = threading.Lock(), threading.Event(), True, None, 0.0
        self.rest, self.held = np.zeros(2), set()
        threading.Thread(target=self._run, daemon=True).start()

    def _at(self):
        p = self.P()
        self.u.GetCursorPos(self.c.byref(p))
        return p.x, p.y

    def _run(self):
        """Spreads the 30 steps a second of the camera over more, smaller ones."""
        while self.on:
            self.wake.wait()
            time.sleep(.008)
            with self.lock:
                if np.hypot(*self.left) < .3:
                    self.wake.clear()
                    self.last = None
                    continue
                at = self._at()
                if self.last and abs(at[0] - self.last[0]) + abs(at[1] - self.last[1]) > 12:
                    self.hands_off, self.left = time.time() + 1.0, np.zeros(2)       # the real mouse wins
                    self.last = None
                    continue
                s = self.left * .38 + self.rest
                k = np.trunc(s)
                self.rest = s - k
                self.left *= .62
                self.u.SetCursorPos(int(at[0] + k[0]), int(at[1] + k[1]))
                self.last = self._at()

    def do(self, a):
        k = a[0]
        if k == "move":
            if time.time() > self.hands_off:
                with self.lock:
                    self.left = self.left + [a[1], a[2]]
                self.wake.set()
        elif k in ("down", "up"):
            (self.held.add if k == "down" else self.held.discard)(a[1])
            self.u.mouse_event(self.FLAGS[(k, a[1])], 0, 0, 0, 0)
        elif k == "wheel":
            self.u.mouse_event(0x800, 0, 0, self.c.c_ulong(int(a[1] * 120) & 0xFFFFFFFF).value, 0)
        elif k == "next":
            for vk, f in ((0x12, 0), (0x09, 0), (0x09, 2), (0x12, 2)):
                self.u.keybd_event(vk, 0, f, 0)

    def close(self):
        for b in list(self.held):
            self.do(("up", b))
        self.on = False
        self.wake.set()


def _full_screen_game():
    try:
        import ctypes
        s = ctypes.c_int()
        ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(s))
        return s.value == 3
    except Exception:
        return False


# ------------------------------------------------------------------ the eye
def address(host):
    """The camera's address, only when it is inside this home network."""
    host = str(host or "").strip().lower()
    host = re.sub(r"^\w+://", "", host).split("/")[0].split(":")[0]
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]{0,60}[a-z0-9])?", host):
        raise ValueError("That's not an address. It looks like jarvis-eye.local or 192.168.1.20.")
    try:
        ips = [i[4][0].split("%")[0] for i in socket.getaddrinfo(host, 8554, type=socket.SOCK_STREAM)]
    except (OSError, UnicodeError):
        raise ValueError("I can't find the camera. Is the Pi on, and in the same network?")
    good = [i for i in ips if ipaddress.ip_address(i).is_private]
    if not good or len(good) != len(ips):
        raise ValueError("That address is outside your home network.")
    return next((i for i in good if ":" not in i), good[0])


class Eye(threading.Thread):
    """Always holds only the newest picture, old ones are thrown away. A queue would become delay."""

    def __init__(self, url):
        super().__init__(daemon=True)
        self.url, self.on, self.frame, self.n, self.t, self.error = url, True, None, 0, 0.0, ""
        self.new = threading.Event()

    def run(self):
        import av
        while self.on:
            try:
                with av.open(self.url, options={"rtsp_transport": "tcp", "fflags": "nobuffer", "flags": "low_delay", "max_delay": "0", "probesize": "32768", "analyzeduration": "100000"}, timeout=(8, 4)) as c:
                    v = c.streams.video[0]
                    v.thread_type = "NONE"
                    for f in c.decode(v):
                        if not self.on:
                            return
                        self.frame, self.t, self.error = f, time.time(), ""
                        self.n += 1
                        self.new.set()
                    raise OSError("the stream ended")
            except Exception as e:
                self.error = "The camera isn't sending a picture."
                print("[hands] camera:", str(e)[:120])
            for _ in range(30):
                if self.on:
                    time.sleep(.1)


FLIPS = {"": (1, 1), "turned": (-1, -1), "mirror": (1, -1), "upside": (-1, 1)}      # step down, step across


class Hands(threading.Thread):
    def __init__(self, host, speed, flip="", busy=lambda: False, tell=lambda *a: None, mouse=None):
        super().__init__(daemon=True)
        self.flip = flip if flip in FLIPS else ""
        self.host, self.busy, self.tell, self.on = host, busy, tell, True
        self.g, self.mouse, self.eye = Gestures(speed), mouse, None
        self.state = {"text": "Starting", "ok": False}
        self.pts, self.shape, self.fps, self.jpg_at, self.arm = None, (480, 640), 0.0, 0.0, None

    def run(self):
        try:
            import hand_track
            tr = hand_track.Tracker()
            self.mouse = self.mouse or Mouse()
        except Exception as e:
            print("[hands] can't start:", e)
            self.state = {"text": "Hand control can't start on this PC. The reason is in logs\\jarvis.log.", "ok": False}
            return
        while self.on:
            try:
                ip = address(self.host)
                break
            except ValueError as e:
                self.state = {"text": str(e), "ok": False}
                for _ in range(50):
                    if self.on:
                        time.sleep(.1)
        if not self.on:
            return
        self.eye = Eye(f"rtsp://{'[' + ip + ']' if ':' in ip else ip}:8554/cam")
        self.eye.start()
        n, game, game_t, search_t, times, flip = 0, False, 0.0, 0.0, [], self.flip
        try:
            while self.on:
                got = self.eye.new.wait(.4)
                self.eye.new.clear()
                t = time.time()
                if t - game_t > 1.5:
                    game_t, game = t, bool(self.busy()) or _full_screen_game()
                if game:
                    self._act(self.g.stop())
                    self.pts, tr.roi = None, None
                    self.state = {"text": "Paused, you're gaming", "ok": True}
                    time.sleep(.5)
                    continue
                if self.arm is not None:
                    self._arm(self.arm)
                    self.arm = None
                if not got or self.eye.n == n or t - self.eye.t > .5:
                    self._act(self.g.update(t, None, None, 1))
                    self.pts = None
                    if t - self.eye.t > 2:
                        self.state = {"text": self.eye.error or "Connecting to the camera", "ok": False}
                    continue
                n = self.eye.n
                img = self.eye.frame.to_ndarray(format="rgb24")
                if self.flip != flip:       # changed in Settings: the hand is somewhere else now
                    flip, tr.roi = self.flip, None
                    self._act(self.g.stop())
                if flip:
                    dy, dx = FLIPS[flip]
                    img = np.ascontiguousarray(img[::dy, ::dx])
                search = t - search_t > (.1 if self.g.armed else .2)      # the slow search isn't needed for every picture
                had = tr.roi is not None
                r = tr.look(img, search)
                if search and not had:
                    search_t = t
                self.shape = img.shape[:2]
                p, w = r or (None, None)
                self._act(self.g.update(self.eye.t, p, w, img.shape[0]))
                self.pts = p
                times = [x for x in times if t - x < 1] + [t]
                self.fps = len(times)
                self.state = {"text": "On, your hand is the mouse" if self.g.armed else "Ready. Hold up an open hand for a second", "ok": True}
        except Exception as e:
            print("[hands] stopped:", type(e).__name__, e)
            self.state = {"text": "Hand control stopped. Switch it off and on again.", "ok": False}
        finally:
            self._act(self.g.stop())
            self.eye.on = False
            self.mouse.close()

    def _arm(self, v):
        if v != self.g.armed:
            if v:
                self.g.armed, self.g.last_seen = True, time.time()
                self._act([("on",)])
            else:
                self._act(self.g.stop())

    def _act(self, acts):
        for a in acts:
            if a[0] in ("on", "off"):
                self.tell(a[0] == "on")
            else:
                self.mouse.do(a)

    def info(self):
        p = self.pts
        return {**self.state, "armed": self.g.armed, "gesture": self.g.name if p is not None else "", "fps": self.fps, "hold": round(self.g.progress(time.time()), 2),
                "points": [[round(float(x) / self.shape[1], 4), round(float(y) / self.shape[0], 4)] for x, y in p[:, :2]] if p is not None else []}

    def picture(self):
        f = self.eye and self.eye.frame
        if f is None or time.time() - self.eye.t > 3:
            return None
        b = io.BytesIO()
        im = f.to_image()
        dy, dx = FLIPS[self.flip]
        if dy < 0:
            im = im.transpose(1)       # top and bottom
        if dx < 0:
            im = im.transpose(0)       # left and right
        im.save(b, "JPEG", quality=70)
        return b.getvalue()


# ------------------------------------------------------------------ switch, used by the app
_now, _set, _lock = None, None, threading.Lock()


def _sound(on):
    try:
        import winsound
        for f in ((660, 990) if on else (990, 660)):
            winsound.Beep(f, 70)
    except Exception:
        pass


def sync(conf, busy=lambda: False, tell=lambda on: None):
    """Start, stop or restart so it matches the settings."""
    global _now, _set
    want = (conf["hands_host"], float(conf["hands_speed"]), conf["hands_flip"]) if conf["hands"] else None
    with _lock:
        if want == _set and (_now is None or _now.is_alive()):
            return
        if _now and want and _set and want[0] == _set[0] and _now.is_alive():
            _now.g.speed, _now.flip, _set = want[1], want[2] if want[2] in FLIPS else "", want
            return
        if _now:
            _now.on = False
        _now, _set = None, want
        if want:
            def told(on):
                threading.Thread(target=_sound, args=(on,), daemon=True).start()
                tell(on)
            _now = Hands(*want, busy, told)
            _now.start()


def info():
    h = _now
    return h.info() if h else {"text": "Off", "ok": False, "armed": False, "points": [], "gesture": "", "fps": 0, "hold": 0}


def picture():
    return _now.picture() if _now else None


def _sharp(img):
    g = img[..., 1].astype(np.float32)
    return float(np.abs(np.diff(g, axis=0)).mean() + np.abs(np.diff(g, axis=1)).mean())


def snap(conf, wait=1.0):
    """The sharpest of a second of pictures, as PNG. Turns the camera on for it when hand control is off."""
    from PIL import Image
    h, eye, own = _now, None, False
    if h and h.eye and time.time() - h.eye.t < 1:
        eye = h.eye
    else:
        ip = address(conf["hands_host"])
        eye, own = Eye(f"rtsp://{'[' + ip + ']' if ':' in ip else ip}:8554/cam"), True
        eye.start()
    try:
        end = time.time() + 12
        while time.time() - eye.t > 1:
            if time.time() > end or own and eye.error:
                raise ValueError("The camera isn't sending a picture.")
            time.sleep(.05)
        if own:
            time.sleep(.8)         # a camera that just woke up needs a moment to get used to the light
        best, n, end = None, -1, time.time() + wait
        while time.time() < end:
            if eye.n != n:
                n, img = eye.n, eye.frame.to_ndarray(format="rgb24")
                s = _sharp(img)
                if best is None or s > best[0]:
                    best = (s, img)
            time.sleep(.03)
    finally:
        if own:
            eye.on = False
    dy, dx = FLIPS.get(conf["hands_flip"], (1, 1))
    b = io.BytesIO()
    Image.fromarray(np.ascontiguousarray(best[1][::dy, ::dx])).save(b, "PNG")
    return b.getvalue()


def arm(v):
    if _now:
        _now.arm = v
    return bool(_now)
