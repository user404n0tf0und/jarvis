"""Finds a hand in a picture: 21 points per hand. Google's MediaPipe hand models (Apache 2.0), as ONNX by OpenCV Zoo, run with onnxruntime.

A slow model finds palms in the whole picture. After that a fast one follows the hand from frame to frame.
"""
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent / "hands_model"
BONES = [(0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8), (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14), (14, 15), (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (0, 17)]


def _anchors():
    out = []
    for n, k in ((24, 2), (12, 6)):
        y, x = np.mgrid[0:n, 0:n]
        out.append(np.repeat(np.stack([(x.ravel() + .5) / n, (y.ravel() + .5) / n], 1), k, 0))
    return np.concatenate(out).astype(np.float32)


def _cut(img, cx, cy, size, angle, n):
    """A turned square out of the picture, n x n, black outside of it. Bilinear."""
    c, s = np.cos(angle), np.sin(angle)
    g = (np.arange(n, dtype=np.float32) + .5) / n * size - size / 2
    x = cx + c * g[None, :] - s * g[:, None] - .5
    y = cy + s * g[None, :] + c * g[:, None] - .5
    h, w = img.shape[:2]
    ok = (x > -1) & (y > -1) & (x < w) & (y < h)
    x, y = np.clip(x, 0, w - 1.001), np.clip(y, 0, h - 1.001)
    x0, y0 = x.astype(np.int32), y.astype(np.int32)
    fx, fy = (x - x0)[..., None], (y - y0)[..., None]
    f = img.reshape(-1, 3)
    i = y0 * w + x0
    p = (f[i] * (1 - fx) + f[i + 1] * fx) * (1 - fy) + (f[i + w] * (1 - fx) + f[i + w + 1] * fx) * fy
    return p.astype(np.float32) * ok[..., None]


def _light(p):
    """Only to 0..1. Brightening a dark room was tested and makes the palm finder worse, not better."""
    return p / 255


class Tracker:
    def __init__(self):
        import onnxruntime as ort
        o = ort.SessionOptions()
        o.intra_op_num_threads, o.inter_op_num_threads, o.log_severity_level = 2, 1, 3
        o.add_session_config_entry("session.intra_op.allow_spinning", "0")       # don't burn the processor while waiting
        self.palm = ort.InferenceSession(str(HERE / "palm.onnx"), o, providers=["CPUExecutionProvider"])
        self.hand = ort.InferenceSession(str(HERE / "hand.onnx"), o, providers=["CPUExecutionProvider"])
        self.anchors, self.roi, self.score = _anchors(), None, 0.0

    def palms(self, img, least=.5):
        """-> [(score, box centre x, y, size, angle)] in pixels, best first."""
        h, w = img.shape[:2]
        side = max(h, w)
        d, s = self.palm.run(None, {"input_1": _light(_cut(img, w / 2, h / 2, side, 0, 192))[None].astype(np.float32)})
        s = 1 / (1 + np.exp(-np.clip(s[0, :, 0], -50, 50)))
        out = []
        for i in np.argsort(-s)[:30]:
            if s[i] < least:
                break
            a, r = self.anchors[i], d[0, i]
            sc = lambda v: (v / 192 + a) * side - [(side - w) / 2, (side - h) / 2]  # noqa: E731, B023
            c, size = sc(r[:2]), float(max(r[2:4])) / 192 * side
            if any(np.hypot(*(c - np.array(o[1:3]))) < max(size, o[3]) * .6 for o in out):
                continue
            p0, p2 = sc(r[4:6]), sc(r[8:10])       # wrist and the base of the middle finger
            out.append((float(s[i]), float(c[0]), float(c[1]), size, float(np.arctan2(p2[0] - p0[0], -(p2[1] - p0[1])))))
        return out

    def points(self, img, roi):
        cx, cy, size, a = roi
        lm, score, right, world = self.hand.run(None, {"input_1": _light(_cut(img, cx, cy, size, a, 224))[None].astype(np.float32)})
        p = (lm[0].reshape(21, 3) / 224 - [.5, .5, 0]) * size
        c, s = np.cos(a), np.sin(a)
        return np.stack([cx + c * p[:, 0] - s * p[:, 1], cy + s * p[:, 0] + c * p[:, 1], p[:, 2]], 1), float(score[0, 0]), world[0].reshape(21, 3)

    @staticmethod
    def _next(p):
        """Where to look in the next picture, from the points in this one."""
        q = p[[0, 1, 2, 3, 5, 6, 9, 10, 13, 14, 17, 18], :2]
        a = np.arctan2((p[5, 0] + 2 * p[9, 0] + p[13, 0]) / 4 - p[0, 0], -((p[5, 1] + 2 * p[9, 1] + p[13, 1]) / 4 - p[0, 1]))
        c, s = np.cos(a), np.sin(a)
        r = np.stack([c * q[:, 0] + s * q[:, 1], -s * q[:, 0] + c * q[:, 1]], 1)
        lo, hi = r.min(0), r.max(0)
        size = float(max(hi - lo))
        m = (lo + hi) / 2 + [0, -.1 * size]
        return float(c * m[0] - s * m[1]), float(s * m[0] + c * m[1]), size * 2.0, float(a)

    def look(self, img, search=True):
        """-> (21x3 points in pixels, 21x3 points in metres) or None."""
        if self.roi:
            p, self.score, w = self.points(img, self.roi)
            if self.score > .5:
                self.roi = self._next(p)
                return p, w
            self.roi = None
        if not search:
            return None
        best = None
        for s, cx, cy, size, a in self.palms(img)[:3]:
            roi = (cx + np.sin(a) * size * .5, cy - np.cos(a) * size * .5, size * 2.6, a)
            p, sc, w = self.points(img, roi)
            if sc > .6 and (best is None or sc * size > best[0]):
                best = (sc * size, p, w, sc)
        if not best:
            self.score = 0.0
            return None
        self.score, self.roi = best[3], self._next(best[1])
        return best[1], best[2]
