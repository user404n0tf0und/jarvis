"""What you see when Jarvis uses your PC: a glowing frame round the screen, a bar with what he is doing, and a reactor ring round the mouse.

Plain layered windows: always on top, you click straight through them, and they are left out of screenshots so he doesn't look at himself.
"""
import ctypes
import math
import queue
import sys
import threading
import time
from ctypes import wintypes

from PIL import Image, ImageChops, ImageDraw, ImageFont

CY, ICE, AMBER, VOID = (95, 225, 255), (223, 248, 255), (255, 165, 61), (3, 14, 24)
IN_SHOTS = False              # tests: also show up in screenshots
_q, _thread, _on = queue.Queue(), None, threading.Event()


def font(size, bold=False):
    for f in (("bahnschrift.ttf", "segoeuib.ttf") if bold else ("segoeui.ttf",)) + ("arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            continue
    return ImageFont.load_default(size)


# ------------------------------------------------------------------ drawing (works anywhere, so it can be tested without Windows)
def frame(w, h, side, deep=46):
    """One edge of the glowing frame. side: top, bottom, left, right."""
    flat = side in ("top", "bottom")
    n = h if flat else w
    ramp = Image.new("L", (1, n))
    for i in range(n):
        d = i if side in ("top", "left") else n - 1 - i
        ramp.putpixel((0, i), 255 if d < 2 else int(150 * (1 - d / deep) ** 2.6) if d < deep else 0)
    a = ramp.resize((w, h)) if flat else ramp.rotate(90, expand=True).resize((w, h))
    im = Image.new("RGBA", (w, h), CY + (0,))
    im.putalpha(a)
    d = ImageDraw.Draw(im)
    L = 130
    for x in (0, w - L) if flat else ():
        d.rectangle([x, 0 if side == "top" else h - 6, x + L, 5 if side == "top" else h - 1], fill=ICE + (255,))
    for y in (0, h - L) if not flat else ():
        d.rectangle([0 if side == "left" else w - 6, y, 5 if side == "left" else w - 1, y + L], fill=ICE + (255,))
    return im


def _reactor(size, spin=0.0, hot=False):
    k, s = 3, size * 3
    im, c, m = Image.new("RGBA", (s, s), CY + (0,)), AMBER if hot else CY, s / 2
    d = ImageDraw.Draw(im)
    ring = lambda r, w, a, b, o, col=c: d.arc([m - r, m - r, m + r, m + r], a, b, fill=col + (o,), width=max(1, int(w * k)))  # noqa: E731
    for i in range(3):
        ring(m * .92, 2, spin + i * 120, spin + i * 120 + 78, 255)
    for i in range(4):
        ring(m * .74, 1.4, -spin * 1.6 + i * 90, -spin * 1.6 + i * 90 + 50, 210, ICE)
    return im.resize((size, size), Image.Resampling.LANCZOS)


def ring(size=74, spin=0.0, wave=0.0):
    """Round the mouse. wave 0..1 is the ripple after a click."""
    im = Image.new("RGBA", (size, size), CY + (0,))
    r = _reactor(46, spin, wave > 0)
    im.alpha_composite(r, ((size - 46) // 2,) * 2)
    if wave > 0:
        w = Image.new("RGBA", (size * 2, size * 2), AMBER + (0,))
        k = 24 + wave * (size - 28)
        ImageDraw.Draw(w).ellipse([size - k, size - k, size + k, size + k], outline=AMBER + (int(255 * (1 - wave)),), width=5)
        im.alpha_composite(w.resize((size, size), Image.Resampling.LANCZOS))
    return im


def bar(text, width=640, title="JARVIS IS USING YOUR PC", hint="Esc or move the mouse to stop", hot=False):
    h, c = 78, AMBER if hot else CY
    im = Image.new("RGBA", (width, h), VOID + (0,))
    d = ImageDraw.Draw(im)
    cut = 18
    shape = [(cut, 1), (width - 2, 1), (width - 2, h - cut), (width - cut, h - 2), (1, h - 2), (1, cut)]
    d.polygon(shape, fill=VOID + (238,))
    d.line(shape + shape[:1], fill=c + (150,), width=1)
    d.line([(cut, 1), (cut + 90, 1)], fill=c + (255,), width=3)
    d.line([(width - cut - 90, h - 2), (width - cut, h - 2)], fill=c + (255,), width=3)
    im.alpha_composite(_reactor(50, 20, hot), (20, 14))
    a, b, s = font(15, True), font(18), font(13)
    d.text((86, 13), title, font=a, fill=c + (255,))
    d.text((width - 20 - d.textlength(hint, font=s), 15), hint, font=s, fill=(140, 176, 192, 255))
    t = " ".join(str(text or "Looking at the screen").split())
    while t and d.textlength(t, font=b) > width - 112:
        t = t[:-2].rstrip(" .…") + "…"
    d.text((86, 38), t, font=b, fill=ICE + (255,))
    return im


def badge(n):
    f = font(15, True)
    w = 14 + 9 * len(str(n))
    im = Image.new("RGBA", (w, 22), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rounded_rectangle([0, 0, w - 1, 21], 4, fill=(4, 24, 38, 245), outline=CY + (255,))
    d.text((w / 2, 11), str(n), font=f, fill=ICE + (255,), anchor="mm")
    return im


# ------------------------------------------------------------------ windows
class _Win:
    def __init__(self, ov):
        self.u, self.g, self.size, self.keep = ov.u, ov.g, None, None
        # layered, click-through, topmost, no taskbar button, never takes the focus
        self.h = self.u.CreateWindowExW(0x80000 | 0x20 | 0x8 | 0x80 | 0x08000000, "JarvisOverlay", "NOTFOUND overlay", 0x80000000, 0, 0, 1, 1, None, None, None, None)
        if not IN_SHOTS:
            self.u.SetWindowDisplayAffinity(self.h, 0x11)        # not in screenshots or screen sharing

    def put(self, im, x, y, alpha=255):
        """Show this picture here. The same picture again is cheap."""
        if im is not self.keep:
            self.free()
            w, h = im.size
            r, g, b, a = im.split()
            pre = Image.merge("RGBA", [ImageChops.multiply(c, a) for c in (b, g, r)] + [a]).tobytes()
            hdr = (ctypes.c_uint32 * 10)(40, w, ctypes.c_uint32(-h).value, 1 | 32 << 16, 0, 0, 0, 0, 0, 0)
            bits = ctypes.c_void_p()
            self.dc = self.g.CreateCompatibleDC(None)
            self.bmp = self.g.CreateDIBSection(self.dc, hdr, 0, ctypes.byref(bits), None, 0)
            ctypes.memmove(bits, pre, len(pre))
            self.old = self.g.SelectObject(self.dc, self.bmp)
            self.keep, self.size = im, wintypes.SIZE(w, h)
        blend = (ctypes.c_ubyte * 4)(0, 0, max(0, min(255, int(alpha))), 1)
        self.u.UpdateLayeredWindow(self.h, None, ctypes.byref(wintypes.POINT(int(x), int(y))), ctypes.byref(self.size), self.dc,
                                   ctypes.byref(wintypes.POINT(0, 0)), 0, blend, 2)
        self.u.SetWindowPos(self.h, wintypes.HWND(-1), 0, 0, 0, 0, 0x1 | 0x2 | 0x10 | 0x40)       # stay on top, visible, don't activate

    def free(self):
        if self.keep is not None:
            self.g.SelectObject(self.dc, self.old)
            self.g.DeleteObject(self.bmp)
            self.g.DeleteDC(self.dc)
            self.keep = None

    def close(self):
        self.free()
        self.u.DestroyWindow(self.h)


class _Overlay(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.start()

    def run(self):
        try:
            import inputs
            with inputs.pixels():
                self._run()
        except Exception as e:
            print("[overlay]", type(e).__name__, e)

    def _run(self):
        u, g = self.u, self.g = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        V = ctypes.c_void_p
        for f, res, args in ((u.CreateWindowExW, V, [wintypes.DWORD, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.DWORD] + [ctypes.c_int] * 4 + [V] * 4),
                             (u.DefWindowProcW, ctypes.c_ssize_t, [V, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t]), (u.DestroyWindow, None, [V]),
                             (u.UpdateLayeredWindow, ctypes.c_int, [V, V, V, V, V, V, wintypes.DWORD, V, wintypes.DWORD]),
                             (u.SetWindowPos, ctypes.c_int, [V, V] + [ctypes.c_int] * 4 + [ctypes.c_uint]), (u.SetWindowDisplayAffinity, ctypes.c_int, [V, wintypes.DWORD]),
                             (g.CreateCompatibleDC, V, [V]), (g.CreateDIBSection, V, [V, V, ctypes.c_uint, V, V, wintypes.DWORD]), (g.SelectObject, V, [V, V]),
                             (g.DeleteObject, None, [V]), (g.DeleteDC, None, [V])):
            f.restype, f.argtypes = res, args
        proc = ctypes.WINFUNCTYPE(ctypes.c_ssize_t, V, ctypes.c_uint, ctypes.c_size_t, ctypes.c_ssize_t)(lambda *a: u.DefWindowProcW(*a))

        class WC(ctypes.Structure):
            _fields_ = [("style", ctypes.c_uint), ("proc", V), ("a", ctypes.c_int), ("b", ctypes.c_int), ("inst", V), ("icon", V), ("cur", V), ("bg", V), ("menu", V), ("name", wintypes.LPCWSTR)]
        wc = WC(proc=ctypes.cast(proc, V), name="JarvisOverlay")
        u.RegisterClassW(ctypes.byref(wc))
        edges, pill, cur, marks, at, wave, t0, rings = [], None, None, [], None, None, 0, None
        msg = wintypes.MSG()

        def clear():
            nonlocal edges, pill, cur, at
            for w in [e[0] for e in edges] + [x for x in (pill, cur) if x]:
                w.close()
            edges, pill, cur, at = [], None, None, None
        while True:
            busy = bool(edges)
            try:
                k, a = _q.get(timeout=.03 if busy else .4)
            except queue.Empty:
                k, a = "", None
            if k == "show":
                box, text, hot = a
                if at != box:
                    clear()
                    x, y, w, h = at = box
                    for side, r in (("top", (x, y, w, 46)), ("bottom", (x, y + h - 46, w, 46)), ("left", (x, y, 46, h)), ("right", (x + w - 46, y, 46, h))):
                        edges.append((_Win(self), frame(r[2], r[3], side), r[0], r[1]))
                    pill, cur, t0 = _Win(self), _Win(self), time.time()
                    rings = rings or [ring(spin=i * 5) for i in range(24)]
                x, y, w, h = box
                bim = bar(text, min(680, w - 60), hot=hot)
                pill.put(bim, x + (w - bim.width) // 2, y + 22)
            elif k == "click":
                wave = time.time()
            elif k == "marks":
                for w in marks:
                    w.close()
                marks = []
                for n, mx, my in a or []:
                    w = _Win(self)
                    w.put(badge(n), mx, my)
                    marks.append(w)
            elif k == "hide":
                clear()
            if edges:
                t = time.time() - t0
                al = min(1, t / .4) * (185 + 70 * math.sin(t * 2.6))
                for w, im, ex, ey in edges:
                    w.put(im, ex, ey, al)
                p = wintypes.POINT()
                u.GetCursorPos(ctypes.byref(p))
                v = (time.time() - wave) / .45 if wave else 1
                cur.put(ring(spin=t * 90, wave=v) if v < 1 else rings[int(t * 18) % 24], p.x - 37, p.y - 37)
            while u.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                u.TranslateMessage(ctypes.byref(msg))
                u.DispatchMessageW(ctypes.byref(msg))


def _send(k, a=None):
    global _thread
    if sys.platform != "win32":
        return
    if _thread is None or not _thread.is_alive():
        _thread = _Overlay()
    _q.put((k, a))


def show(box, text, hot=False):
    """box: the screen he works on, (x, y, width, height)."""
    _on.set()
    _send("show", (tuple(box), text, hot))


def click():
    _send("click")


def marks(rows):
    """Number badges: [(number, x, y)], or nothing to remove them."""
    _send("marks", rows)


def hide():
    if _on.is_set():
        _on.clear()
        _send("hide")
