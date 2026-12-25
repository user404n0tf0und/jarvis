// The living part of the home screen: a slow field of points behind the reactor, the greeting, and words that type themselves.
import { el, calm } from "/app/lib/hud.js";
export class Sky {
  constructor(cv) { this.cv = cv; this.g = cv.getContext("2d"); this.p = []; this.mx = this.my = 0; this.e = 0; addEventListener("pointermove", e => { this.tx = e.clientX / innerWidth - .5; this.ty = e.clientY / innerHeight - .5; }, { passive: true }); }
  fit() { const b = this.cv.getBoundingClientRect(), w = Math.round(b.width), h = Math.round(b.height); if (!w || w === this.cv.width && h === this.cv.height) return; this.cv.width = w; this.cv.height = h; const n = Math.min(110, w * h / 14000 | 0); this.p = Array.from({ length: n }, () => ({ x: Math.random() * w, y: Math.random() * h, z: .3 + Math.random() * .7, a: Math.random() * 6.28 })); }
  draw(ms, state, level) {
    this.fit(); const { g, cv, p } = this, w = cv.width, h = cv.height, t = ms / 1000, hot = state === "listening" ? "255,165,61" : "95,225,255"; if (!w) return; this.mx += ((this.tx || 0) - this.mx) * .04; this.my += ((this.ty || 0) - this.my) * .04; this.e += ((state === "thinking" ? 1 : state === "speaking" ? .35 + level : state === "listening" ? .6 : 0) - this.e) * .05;
    g.clearRect(0, 0, w, h); const cx = w / 2, cy = h * .47, v = calm ? 0 : .12 + this.e * 1.3;
    for (const q of p) { const dx = q.x - cx, dy = q.y - cy, d = Math.hypot(dx, dy) || 1; if (state === "thinking") { q.x += -dy / d * v * q.z * 2.4 - dx / d * .25; q.y += dx / d * v * q.z * 2.4 - dy / d * .25; } else { q.x += Math.cos(q.a) * v * q.z; q.y += Math.sin(q.a) * v * q.z; } if (q.x < -20) q.x = w + 19; if (q.x > w + 20) q.x = -19; if (q.y < -20) q.y = h + 19; if (q.y > h + 20) q.y = -19; if (d < 60) q.x += dx > 0 ? w * .3 : -w * .3; q.sx = q.x - this.mx * 46 * q.z; q.sy = q.y - this.my * 46 * q.z; }
    g.lineWidth = 1; for (let i = 0; i < p.length; i++) { const a = p[i]; for (let j = i + 1; j < p.length; j++) { const b = p[j], dx = a.sx - b.sx; if (dx > 120 || dx < -120) continue; const d = Math.hypot(dx, a.sy - b.sy); if (d < 120) { g.strokeStyle = `rgba(${hot},${(1 - d / 120) * (.26 + this.e * .2)})`; g.beginPath(); g.moveTo(a.sx, a.sy); g.lineTo(b.sx, b.sy); g.stroke(); } } }
    for (const q of p) { g.fillStyle = `rgba(${hot},${(.38 + this.e * .3) * q.z + .06 * Math.sin(t * 1.3 + q.a * 9)})`; g.fillRect(q.sx - q.z, q.sy - q.z, q.z * 2.2, q.z * 2.2); }
  }
}
export const greeting = (d = new Date()) => { const h = d.getHours(); return h < 5 ? "Still up, sir?" : h < 12 ? "Good morning, sir" : h < 18 ? "Good afternoon, sir" : "Good evening, sir"; };
// words appear while he says them, a second line replaces the first
export function typing(node) { let want = "", at = 0, t = 0; return text => { if (text === want) return; const grow = text.startsWith(want) && want; want = text; if (!grow) at = 0; clearInterval(t); if (calm || !text) { node.textContent = text; return; } t = setInterval(() => { at = Math.min(want.length, at + 2); node.textContent = want.slice(0, at); if (at >= want.length) clearInterval(t); }, 22); }; }
export function tiles(box, rows, run) { for (const [name, d, say] of rows) { const b = el("button", null, "qt"); b.innerHTML = `<svg viewBox="0 0 24 24" aria-hidden="true"><path d="${d}"/></svg>`; b.append(el("span", name)); b.onclick = () => run(say, b); box.append(b); } }
