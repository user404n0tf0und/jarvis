#!/usr/bin/env python3
"""The little JARVIS screen on the Pi: a mirror with a clock (what the camera sees), or only the clock. Draws straight on the display, no desktop needed."""
import fcntl
import glob
import json
import math
import os
import struct
import subprocess
import sys
import threading
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

CONF = Path(__file__).resolve().parent / "face.json"
ICE, CYAN, DIM, GREEN, BG = (223, 248, 255), (95, 225, 255), (70, 110, 128), (83, 240, 189), (2, 7, 13)


def screen():
    """The small screen, never the HDMI one."""
    for d in sorted(glob.glob("/sys/class/graphics/fb[0-9]*")):
        name = Path(d, "name").read_text().strip().lower()
        if "ili9" in name or "piscreen" in name:
            w, h = map(int, Path(d, "virtual_size").read_text().split(","))
            return "/dev/" + os.path.basename(d), w, h, int(Path(d, "bits_per_pixel").read_text()), int(Path(d, "stride").read_text())
    return None


def wake(f):
    """Linux only switches a screen on for the text console, and that one is on HDMI. Without this the panel stays white."""
    v = bytearray(160)                                    # struct fb_var_screeninfo
    fcntl.ioctl(f, 0x4600, v)                             # read it
    struct.pack_into("<I", v, 21 * 4, 128)                # activate = now, even when nothing changed
    fcntl.ioctl(f, 0x4601, v)                             # write it back: this sets the panel up
    try:
        fcntl.ioctl(f, 0x4611, 0)                         # and out of standby
    except OSError:
        pass


def pack(im, bits, stride):
    a = np.asarray(im.convert("RGB")).astype(np.uint32)
    if bits == 32:
        out = (a[..., 0] << 16 | a[..., 1] << 8 | a[..., 2]).astype("<u4")
    else:
        out = ((a[..., 0] >> 3) << 11 | (a[..., 1] >> 2) << 5 | a[..., 2] >> 3).astype("<u2")
    full = np.zeros((out.shape[0], stride), np.uint8)
    raw = out.view(np.uint8)
    full[:, :raw.shape[1]] = raw
    return full.tobytes()


def font(size, light=False):
    for f in (["DejaVuSans-ExtraLight.ttf"] if light else []) + ["DejaVuSans.ttf"]:
        try:
            return ImageFont.truetype(f, size)
        except OSError:
            pass
    return ImageFont.load_default(size)


def watched():
    """The streamer starts its camera helper only while something is looking."""
    for f in glob.glob("/proc/[0-9]*/cmdline"):
        try:
            if b"mtxrpicam" in Path(f).read_bytes():
                return True
        except OSError:
            pass
    return False


def heat():
    try:
        return round(int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000)
    except (OSError, ValueError):
        return None


def draw(w, h, now, eye, temp, spin):
    k = 2                      # drawn twice as big, then made smaller: smooth lines
    im = Image.new("RGB", (w * k, h * k), BG)
    d = ImageDraw.Draw(im)
    tall = h > w
    r = min(w, h) * k * (.24 if tall else .30)
    cx, cy = (w * k / 2, h * k * .30) if tall else (w * k * .25, h * k * .5)
    ring = lambda q, a, b, wd, c: d.arc([cx - r * q, cy - r * q, cx + r * q, cy + r * q], a, b, fill=c, width=int(wd * k))  # noqa: E731
    main = GREEN if eye else CYAN
    ring(1.15, 0, 360, 1, (18, 48, 60))
    ring(1.15, spin, spin + 70, 3, main)
    ring(1.15, spin + 180, spin + 250, 3, main)
    for i in range(10):
        ring(.92, i * 36 + 4 - 90, i * 36 + 32 - 90, 9, main if eye or i * 6 <= now.tm_sec else (16, 60, 76))
    ring(.62, -spin * 2, -spin * 2 + 240, 2, ICE)
    p = [(cx + r * .36 * math.cos(math.radians(a)), cy + r * .36 * math.sin(math.radians(a))) for a in (-90, 30, 150)]
    d.line([*p, p[0], p[1]], fill=ICE, width=3 * k, joint="curve")
    x, a, y = (w * k / 2, "mm", h * k * .62) if tall else (w * k * .735, "mm", h * k * .38)
    room = w * k * (.9 if tall else .47)
    big = font(int(room / 2.75), True)
    d.text((x, y), time.strftime("%H:%M", now), ICE, big, a)
    small = font(int(min(w, h) * k * .062))
    y += room / 2.75 * .78
    d.text((x, y), time.strftime("%A %-d %b", now), CYAN, small, a)
    y += small.size * 2.3
    text = "Eye open" if eye else "Eye closed"
    tw = d.textlength(text, small)
    dot = small.size * .3
    d.ellipse([x - tw / 2 - dot * 3.6, y - dot, x - tw / 2 - dot * 1.6, y + dot], fill=GREEN if eye else DIM)
    d.text((x, y), text, GREEN if eye else DIM, small, a)
    if temp is not None:
        d.text((w * k - 10 * k, h * k - 8 * k), f"{temp} °C", (255, 106, 77) if temp >= 78 else DIM, font(int(small.size * .8)), "rs")
    return im.resize((w, h), Image.LANCZOS)


class Selfie(threading.Thread):
    """What the camera sees, like a mirror. ffmpeg reads the stream of this same Pi, only the newest picture is kept."""

    def __init__(self, w, h, url="rtsp://127.0.0.1:8554/cam", fps=10):
        super().__init__(daemon=True)
        self.w, self.h, self.pic, self.t, self.on, self.p, self.new = w, h, None, 0.0, True, None, threading.Event()
        look = f"fps={fps},scale={w}:{h}:force_original_aspect_ratio=increase:flags=fast_bilinear,crop={w}:{h},hflip"
        self.cmd = ["ffmpeg", "-nostdin", "-loglevel", "error", "-fflags", "nobuffer", "-flags", "low_delay", "-probesize", "32768", "-analyzeduration", "100000", "-rtsp_transport", "tcp",
                    "-timeout", "5000000", "-threads", "1", "-i", url, "-an", "-vf", look, "-pix_fmt", "rgb24", "-f", "rawvideo", "pipe:1"]

    def run(self):
        size = self.w * self.h * 3
        while self.on:
            self.p = subprocess.Popen(self.cmd, stdout=subprocess.PIPE, bufsize=size)
            while self.on:
                b = self.p.stdout.read(size)
                if len(b) < size:
                    break
                self.pic, self.t = b, time.time()
                self.new.set()
            self.p.kill()
            self.p.wait()
            if self.on:
                time.sleep(3)

    def stop(self):
        self.on = False
        if self.p:
            self.p.kill()


def over(im, now, temp):
    """Clock and corners on top of the camera picture."""
    d = ImageDraw.Draw(im)
    w, h = im.size
    big, small = font(30), font(15)
    out = {"stroke_width": 2, "stroke_fill": BG}
    d.text((16, 12), time.strftime("%H:%M", now), ICE, big, **out)
    hot = temp is not None and temp >= 78
    if hot:
        d.text((w - 16, h - 14), f"{temp} °C", (255, 106, 77), small, "rs", **out)
    d.ellipse([w - 26, 16, w - 16, 26], fill=(255, 106, 77) if now.tm_sec % 2 else (110, 50, 40))
    for x, y, sx, sy in ((5, 5, 1, 1), (w - 6, 5, -1, 1), (5, h - 6, 1, -1), (w - 6, h - 6, -1, -1)):
        d.line([(x + 22 * sx, y), (x, y), (x, y + 22 * sy)], fill=CYAN, width=2)
    return im


def settings():
    try:
        d = json.loads(CONF.read_text())
        return d.get("show", "selfie"), bool(d.get("turned"))
    except (OSError, ValueError, AttributeError):
        return "selfie", False


def main():
    s = None
    while not s:
        s = screen()
        if not s:
            print("No small screen found yet.", flush=True)
            time.sleep(10)
    dev, w, h, bits, stride = s
    print(f"Drawing on {dev}, {w} x {h}, {bits} bits", flush=True)
    show, turned = settings()
    cam = Selfie(w, h) if show == "selfie" else None
    if cam:
        cam.start()
    spin, temp, temp_t = 0, None, 0.0
    with open(dev, "r+b", buffering=0) as f:
        try:
            wake(f)
            print("The screen is switched on", flush=True)
        except OSError as e:
            print("Can't switch the screen on:", e, flush=True)
        while True:
            t = time.time()
            if t - temp_t > 5:
                temp, temp_t = heat(), t
            if cam and t - cam.t < 3:
                cam.new.wait(1)
                cam.new.clear()
                im = over(Image.frombytes("RGB", (w, h), cam.pic), time.localtime(), temp)
            else:
                im = draw(w, h, time.localtime(), watched(), temp, spin)
                spin = (spin + 12) % 360
                time.sleep(1 - time.time() % 1)
            if turned:
                im = im.transpose(Image.ROTATE_180)
            f.seek(0)
            f.write(pack(im, bits, stride))


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "test":        # face.py test 480x320 out.png
        draw(*map(int, sys.argv[2].split("x")), time.localtime(), False, 52, 40).save(sys.argv[3])
    else:
        main()
