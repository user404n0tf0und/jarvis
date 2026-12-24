// Shared by the app and the mini reactor: helpers, the reactor drawing, the camera player.
export const $ = id => document.getElementById(id), sleep = ms => new Promise(r => setTimeout(r, ms));
export const get = async u => (await fetch(u, { cache: "no-store" })).json();
export const post = async (u, d = {}) => { const r = await (await fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(d) })).json(); if (r.error) throw new Error(r.error); return r; };
export const el = (t, txt, cls) => { const e = document.createElement(t); if (txt != null) e.textContent = txt; if (cls) e.className = cls; return e; };
export const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
const C = "95,225,255", H = "255,165,61", ICE = "223,248,255", TAU = Math.PI * 2;

// state: idle listening thinking speaking off loading; level: real loudness of his voice 0..1; power: 0..1 during start-up
export class Reactor {
  constructor(cv) { this.cv = cv; this.g = cv.getContext("2d"); this.e = .1; this.l = 0; this.spin = 0; this.last = 0; this.power = 1; }
  draw(ms, state, level) {
    const g = this.g, S = this.cv.width, m = S / 2, r = S / 2 * .97, t = ms / 1000, dt = Math.min(.05, t - this.last || .016); this.last = t;
    const P = this.power, want = { listening: .95, thinking: .72, speaking: .7, off: .04, loading: .2 }[state] ?? .5; this.e += (want * P - this.e) * .08; this.l += (level - this.l) * .35;
    const hot = state === "listening" ? H : C, e = this.e, speed = calm ? 0 : state === "thinking" ? 3.2 : state === "listening" ? 1.6 : 1; this.spin += dt * speed; const s = this.spin;
    const arc = (k, a, b, w, c, o) => { if (o <= .01 || b <= a) return; g.beginPath(); g.arc(m, m, r * k, a, b); g.lineWidth = Math.max(1, w * r / 300); g.strokeStyle = `rgba(${c},${Math.min(1, o)})`; g.stroke(); };
    g.clearRect(0, 0, S, S);
    const pulse = calm ? .5 : .5 + .5 * Math.sin(t * 1.6), q = g.createRadialGradient(m, m, 0, m, m, r * .62); q.addColorStop(0, `rgba(240,253,255,${Math.min(1, .3 * P + e * .5 + this.l * .5)})`); q.addColorStop(.2, `rgba(${hot},${e * .55 + this.l * .5})`); q.addColorStop(1, `rgba(${hot},0)`); g.fillStyle = q; g.fillRect(0, 0, S, S);
    // outer: fine ticks, then slow heavy arcs going both ways
    const on = k => Math.max(0, Math.min(1, P * 5 - k));
    for (let i = 0; i < 120; i++) { if (i / 120 > on(3)) break; const a = i * TAU / 120 - s * .03, big = i % 10 === 0; g.beginPath(); g.moveTo(m + Math.cos(a) * r * .985, m + Math.sin(a) * r * .985); g.lineTo(m + Math.cos(a) * r * (big ? .945 : .967), m + Math.sin(a) * r * (big ? .945 : .967)); g.lineWidth = Math.max(1, r / 260); g.strokeStyle = `rgba(${C},${big ? .75 : .3})`; g.stroke(); }
    for (const [k, w, v, n, len, o] of [[.905, 3, .16, 2, 1.25, .7], [.905, 9, .16, 2, .3, .85], [.86, 14, -.1, 3, .62, .2], [.815, 2, .34, 3, 1.5, .55], [.775, 5, -.26, 4, .5, .5]]) for (let i = 0; i < n; i++) { const a = s * v + i * TAU / n + (len < .4 ? 1.1 : 0); arc(k, a, a + len * on(2), w, C, o * (.55 + e)); }
    arc(.905, s * -.42, s * -.42 + .14 * on(2), 11, H, .9);
    // voice ring: moves with how loud he really talks
    const bars = 72; for (let i = 0; i < bars; i++) { if (i / bars > on(1)) break; const a = i * TAU / bars - Math.PI / 2, n = Math.abs(Math.sin(i * 1.7 + t * 7) * Math.sin(i * .6 - t * 5)), v = .012 + (state === "speaking" ? this.l * n * .13 : state === "listening" ? .05 * n : .012 * pulse); g.beginPath(); g.moveTo(m + Math.cos(a) * r * .66, m + Math.sin(a) * r * .66); g.lineTo(m + Math.cos(a) * r * (.66 + v), m + Math.sin(a) * r * (.66 + v)); g.lineWidth = Math.max(1, r / 90); g.strokeStyle = `rgba(${hot},${.35 + e * .6})`; g.stroke(); }
    // the ten coils
    for (let i = 0; i < 10; i++) { const a = i * TAU / 10 + s * .08, f = state === "thinking" ? .35 + .65 * Math.max(0, Math.sin(t * 7 - i * .63)) : .75 + .25 * pulse, o = i / 10 < on(0) ? f * (.2 + e * .75) : 0; arc(.52, a + .07, a + TAU / 10 - .07, 44, hot, o * .55); arc(.585, a + .05, a + TAU / 10 - .05, 3, ICE, o); arc(.452, a + .07, a + TAU / 10 - .07, 2, ICE, o * .8); }
    arc(.37, 0, TAU, 4, ICE, .3 * P + e * .7); arc(.33, s * .6, s * .6 + 4.4, 2, hot, .7 * P); arc(.27, -s * .9, -s * .9 + 2.1, 6, hot, .5 * P); arc(.27, -s * .9 + 3.14, -s * .9 + 5.2, 6, hot, .5 * P);
    const c = r * (.17 + this.l * .05); g.beginPath(); for (let i = 0; i < 3; i++) { const a = i * TAU / 3 - Math.PI / 2; g[i ? "lineTo" : "moveTo"](m + c * Math.cos(a), m + c * Math.sin(a)); } g.closePath(); g.lineJoin = "round"; g.lineWidth = Math.max(1.5, r / 45); g.strokeStyle = `rgba(255,255,255,${.25 * P + e * .75})`; g.fillStyle = `rgba(${ICE},${.1 + e * .35 + this.l * .4})`; g.fill(); g.stroke();
  }
}

export const LABEL = { idle: "Online", listening: "Listening", thinking: "Thinking", speaking: "Speaking", loading: "Starting", off: "Offline" };
const bust = u => u + (u.includes("?") ? "&" : "?") + "t=" + Date.now();
// Puts a live camera in a box. Returns a function that stops it.
export function playCam(box, c) {
  let hls, timer, dead = false, via = false; const say = t => box.replaceChildren(el("p", t, "msg"));
  const still = () => { const im = el("img"), own = c.still || c.url, u = via ? "/world/still?u=" + encodeURIComponent(own) : own; im.alt = "Camera " + c.name; im.referrerPolicy = "no-referrer"; im.onerror = () => { clearInterval(timer); if (dead) return; if (!via) { via = true; still(); } else say("Not answering right now"); }; im.src = bust(u); box.replaceChildren(im); clearInterval(timer); timer = setInterval(() => im.src = bust(u), 20000); };
  if (!c || c.kind === "down") say("Not answering right now"); else if (c.kind === "link") say("Only on the owner's site"); else if (c.kind === "img") still();
  else if (c.kind === "youtube" || c.kind === "iframe") { const f = el("iframe"); f.title = c.name; f.allow = "autoplay; fullscreen; encrypted-media"; f.referrerPolicy = "strict-origin-when-cross-origin"; f.src = c.kind === "youtube" ? `https://www.youtube-nocookie.com/embed/${encodeURIComponent(c.url)}?autoplay=1&mute=1&playsinline=1&controls=0` : c.url; if (c.kind === "iframe") f.setAttribute("sandbox", "allow-scripts allow-same-origin"); box.replaceChildren(f); }
  else { const v = el("video"); Object.assign(v, { muted: true, autoplay: true, playsInline: true, loop: c.kind === "mp4" }); if (c.still) v.poster = c.still; const bad = () => { if (!dead) c.still ? still() : say("Not answering right now"); }; box.replaceChildren(v);
    if (c.kind === "hls" && window.Hls?.isSupported()) { hls = new Hls({ liveDurationInfinity: true, maxBufferLength: 10 }); let own = false; hls.on(Hls.Events.ERROR, (_, d) => { if (!d.fatal) return; if (!own && d.type === Hls.ErrorTypes.NETWORK_ERROR) { own = true; hls.loadSource("/world/hls?u=" + encodeURIComponent(c.url)); hls.startLoad(); } else { hls?.destroy(); hls = null; bad(); } }); hls.loadSource(c.url); hls.attachMedia(v); } else { v.onerror = bad; v.src = c.still ? bust(c.url) : c.url; if (c.still) timer = setInterval(() => v.src = bust(c.url), 120000); } v.play().catch(() => {}); }
  return () => { dead = true; clearInterval(timer); hls?.destroy(); box.replaceChildren(); };
}
