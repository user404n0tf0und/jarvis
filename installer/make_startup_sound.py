"""Makes sounds/startup.wav from scratch: a reactor powering up. Our own sound, so everybody may use it. Needs numpy."""
import sys
import wave

import numpy as np

R, L = 44100, 2.8
t = np.arange(int(R * L)) / R
rng = np.random.default_rng(7)
up = np.clip(t / 1.7, 0, 1)
f = 48 + 150 * up ** 2.4
ph = 2 * np.pi * np.cumsum(f) / R
hum = sum(np.sin(ph * k) / k ** 1.3 for k in (1, 2, 3, 5)) * up ** 1.4
hum *= np.where(t < 1.7, 1, np.exp(-(t - 1.7) * 2.6)) * (1 + .25 * np.sin(2 * np.pi * (5 + 14 * up) * t))
n = rng.normal(size=len(t))
air = np.convolve(n, np.hanning(40) / 20, "same") * up ** 3 * np.where(t < 1.7, 1, np.exp(-(t - 1.7) * 5))
hit = np.where(t >= 1.7, np.sin(2 * np.pi * (46 + 50 * np.exp(-(t - 1.7) * 18)) * (t - 1.7)) * np.exp(-(t - 1.7) * 4.5), 0)
bell = sum(np.where(t >= 1.7 + d, np.sin(2 * np.pi * h * (t - 1.7 - d)) * np.exp(-(t - 1.7 - d) * 3.4), 0) * g
           for h, d, g in ((587.33, 0, .5), (880, .07, .42), (1174.66, .14, .3), (1760, .21, .12)))
x = np.tanh(.42 * hum + .22 * air + .75 * hit + .33 * bell)
x *= np.minimum(1, (L - t) / .35) * np.minimum(1, t / .02)
x = (x / np.abs(x).max() * .82 * 32767).astype("<i2")
with wave.open(sys.argv[1] if len(sys.argv) > 1 else "sounds/startup.wav", "wb") as w:
    w.setnchannels(1), w.setsampwidth(2), w.setframerate(R)
    w.writeframes(x.tobytes())
