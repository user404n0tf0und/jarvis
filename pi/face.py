#!/usr/bin/env python3
"""The little JARVIS screen on the Pi: time, date, and whether the camera is being watched. Draws straight on the display, no desktop needed."""
import glob
import math
import os
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

ICE, CYAN, DIM, GREEN, BG = (223, 248, 255), (95, 225, 255), (70, 110, 128), (83, 240, 189), (2, 7, 13)


def screen():
    """The small screen, never the HDMI one."""
    for d in sorted(glob.glob("/sys/class/graphics/fb[0-9]*")):
        name = Path(d, "name").read_text().strip().lower()
        if "ili9" in name or "piscreen" in name:
            w, h = map(int, Path(d, "virtual_size").read_text().split(","))
            return "/dev/" + os.path.basename(d), w, h, int(Path(d, "bits_per_pixel").read_text()), int(Path(d, "stride").read_text())
    return None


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


def main():
    s = None
    while not s:
        s = screen()
        if not s:
            print("No small screen found yet.", flush=True)
            time.sleep(10)
    dev, w, h, bits, stride = s
    print(f"Drawing on {dev}, {w} x {h}, {bits} bits", flush=True)
    spin = 0
    with open(dev, "r+b", buffering=0) as f:
        while True:
            b = pack(draw(w, h, time.localtime(), watched(), heat(), spin), bits, stride)
            f.seek(0)
            f.write(b)
            spin = (spin + 12) % 360
            time.sleep(1 - time.time() % 1)


if __name__ == "__main__":
    if len(sys.argv) == 4 and sys.argv[1] == "test":        # face.py test 480x320 out.png
        draw(*map(int, sys.argv[2].split("x")), time.localtime(), False, 52, 40).save(sys.argv[3])
    else:
        main()
