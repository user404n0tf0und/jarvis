/* JARVIS cockpit: what the pilots of a real flight see, on real satellite pictures and real heights.
   Live = where the plane is now. Route = Jarvis flies the rest of the trip and lands. Hands on = you fly. */
const D = Math.PI / 180, FT = .3048, KT = .514444, clamp = (v, a, b) => Math.max(a, Math.min(b, v)), turn = (a, b) => ((b - a + 540) % 360) - 180, mix = (a, b, f) => a + (b - a) * f;
const el = (t, txt, cls) => { const e = document.createElement(t); if (txt != null) e.textContent = txt; if (cls) e.className = cls; return e; };
export const dist = (a, b) => { const h = Math.sin((b[1] - a[1]) * D / 2) ** 2 + Math.cos(a[1] * D) * Math.cos(b[1] * D) * Math.sin((b[0] - a[0]) * D / 2) ** 2; return 12742e3 * Math.asin(Math.sqrt(Math.min(1, h))); };
export const course = (a, b) => (Math.atan2(Math.sin((b[0] - a[0]) * D) * Math.cos(b[1] * D), Math.cos(a[1] * D) * Math.sin(b[1] * D) - Math.sin(a[1] * D) * Math.cos(b[1] * D) * Math.cos((b[0] - a[0]) * D)) / D + 360) % 360;
export const go = (p, hd, m) => { const d = m / 6371e3, a = p[1] * D, b = hd * D, la = Math.asin(Math.sin(a) * Math.cos(d) + Math.cos(a) * Math.sin(d) * Math.cos(b)); return [((p[0] + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(a), Math.cos(d) - Math.sin(a) * Math.sin(la)) / D + 540) % 360) - 180, la / D]; };
export const sunHeight = (lon, lat, ms) => {
  const t = ms / 864e5 + 2440587.5 - 2451545, g = (357.529 + .98560028 * t) * D, L = (280.459 + .98564736 * t) * D + (1.915 * Math.sin(g) + .02 * Math.sin(2 * g)) * D, e = 23.439 * D;
  const dec = Math.asin(Math.sin(e) * Math.sin(L)), ra = Math.atan2(Math.cos(e) * Math.sin(L), Math.cos(L)), st = ((18.697374558 + 24.06570982441908 * t) % 24) * 15 * D;
  return Math.asin(Math.sin(lat * D) * Math.sin(dec) + Math.cos(lat * D) * Math.cos(dec) * Math.cos(st + lon * D - ra)) / D;
};

/* ---------- how the plane moves. One set of rules for the route and for your own hands, close to an airliner. */
export const GLIDE = Math.tan(3 * D);
const cas = (kt, ft) => kt * Math.sqrt(Math.exp(-ft * FT / 9200));        // what the speed tape shows: thinner air higher up
export function plan(rw, b) {                                              // the straight line to the runway
  if (rw) return { end: [rw.lon, rw.lat], hd: rw.hd, elev: rw.elev, gate: go([rw.lon, rw.lat], rw.hd + 180, 22000), stop: rw.ft * FT };
  return null;
}
export function autopilot(s, P, dest, dt) {
  // where to steer and how high and fast to be there
  const at = [s.lon, s.lat]; let want, left, final = false;
  if (P) {
    const along = dist(at, P.end) * Math.cos(turn(course(at, P.end), P.hd) * D);      // metres still to go along the runway line
    const off = dist(at, P.end) * Math.sin(turn(course(at, P.end), P.hd) * D);
    if (s.leg !== "final" && dist(at, P.gate) < Math.max(4000, s.kt * 18)) s.leg = "final";
    if (s.leg === "final") { final = true; left = Math.max(0, along); want = P.hd - clamp(off / Math.max(250, Math.min(3000, left * .25)) * 45, -45, 45); }
    else { want = course(at, P.gate); left = dist(at, P.gate) + 22000; }
  } else { want = course(at, dest); left = dist(at, dest); }
  const elev = P ? P.elev : dest[2] || 0, path = elev + 50 + Math.max(0, left - 300) * GLIDE / FT;
  if (s.top == null) s.top = s.vs > 400 && left > 25e4 ? Math.max(s.alt, Math.min(36000, elev + left * .06)) : Math.max(s.alt, 3000);
  const target = Math.min(s.top, path), low = s.alt - elev;
  let kt = left < 9000 ? 140 : left < 20000 ? 170 : left < 45000 ? 210 : s.alt < 10500 ? 270 : s.top > 24000 ? Math.max(s.cruise || 440, 400) : Math.max(s.cruise || 280, 230);
  if (s.ground) return;
  s.kt += clamp(kt - s.kt, -1.9 * dt, 1.4 * dt);
  const roll = clamp(turn(s.hd, want) * (final ? 1.6 : 1.1), -25, 25); s.roll += clamp(roll - s.roll, -5 * dt, 5 * dt);
  let vs = clamp((target - s.alt) * 9, -2600, s.alt > 25000 ? 900 : 1900); if (path <= s.top) vs = clamp(-s.kt * KT * GLIDE / FT * 60 + (target - s.alt) * 6, -2600, 600);
  if (P && final && low < 60) vs = -Math.max(130, low * 11);                       // the flare
  s.vs += clamp(vs - s.vs, -260 * dt, 260 * dt) * (low < 60 ? 3 : 1);
}
export function hands(s, k, dt) {
  const r = (k.ArrowRight ? 1 : 0) - (k.ArrowLeft ? 1 : 0), p = (k.ArrowDown ? 1 : 0) - (k.ArrowUp ? 1 : 0), t = (k.KeyW ? 1 : 0) - (k.KeyS ? 1 : 0);
  s.roll = clamp(s.roll + r * 24 * dt, -60, 60); if (!r) s.roll -= clamp(s.roll, -4 * dt, 4 * dt) * (Math.abs(s.roll) < 8 ? 1 : 0);
  s.nose = clamp((s.nose ?? Math.atan2(s.vs / 60 * FT, s.kt * KT) / D) + p * 5 * dt, -25, 20); s.kt = clamp(s.kt + t * 9 * dt - Math.sin(s.nose * D) * 9 * dt, 0, 560);
  const slow = cas(s.kt, s.alt); s.stall = !s.ground && slow < 105; const climb = s.stall ? -14 : s.nose; s.vs += clamp(Math.sin(climb * D) * s.kt * KT / FT * 60 - s.vs, -5200 * dt, 5200 * dt);
}
export function move(s, dt, floor) {
  if (!s.ground) { s.turn = s.kt > 40 ? 9.81 * Math.tan(s.roll * D) / (s.kt * KT) / D : 0; s.hd = (s.hd + s.turn * dt + 360) % 360; s.alt += s.vs / 60 * dt; }
  [s.lon, s.lat] = go([s.lon, s.lat], s.hd, s.kt * KT * dt);
  const pitch = s.ground ? 0 : (s.nose != null ? s.nose : Math.atan2(s.vs / 60 * FT, s.kt * KT) / D) + (s.nose != null ? 0 : clamp(6.5 - cas(s.kt, s.alt) / 62, 1.8, 5)); s.pitch += (pitch - s.pitch) * Math.min(1, dt * 1.2);
  if (floor != null && s.alt <= floor + .1 && !s.ground) { s.alt = floor; s.touch = { fpm: Math.round(-s.vs), roll: Math.round(Math.abs(s.roll)) }; s.ground = true; s.vs = 0; s.nose = s.nose == null ? null : 0; }
  if (s.ground) { s.roll *= Math.max(0, 1 - 4 * dt); if (floor != null) s.alt = floor; if (s.nose > 3 && s.kt > 130) { s.ground = false; s.alt += 3; s.touch = null; } }
}

/* ---------- the view */
const CSS = `#cp{position:fixed;inset:0;z-index:40;background:#02070d;--sh:25vh;color:var(--ice)}#cp .m{position:absolute;inset:0}#cp canvas.h{position:absolute;inset:0;width:100%;height:100%;cursor:grab;touch-action:none}
#cp .sh{position:absolute;left:0;right:0;bottom:0;height:var(--sh);min-height:206px;display:grid;grid-template-columns:minmax(250px,1fr) minmax(230px,34vw) minmax(290px,1fr);gap:26px;padding:22px 34px 18px;background:linear-gradient(#0b1319,#05090d 30%);clip-path:polygon(0 34px,16% 6px,38% 0,62% 0,84% 6px,100% 34px,100% 100%,0 100%);align-items:center}
#cp .sh>div{min-width:0}#cp h2{font-size:24px;color:var(--ice)}#cp .rt{color:var(--cy);margin:2px 0 8px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}#cp .bar{height:4px;background:#12303f;margin:8px 0 10px}#cp .bar i{display:block;height:100%;background:var(--cy);width:0}
#cp dl{display:grid;grid-template-columns:auto 1fr;gap:2px 16px;margin:0;font-size:13.5px}#cp dt{color:var(--dim)}#cp dd{margin:0;text-align:right}#cp .nd{width:100%;height:calc(var(--sh) - 44px);min-height:160px;background:#010406;border:1px solid var(--line);display:block}
#cp .b{display:flex;gap:7px;flex-wrap:wrap;margin-bottom:8px}#cp .b button[aria-pressed=true]{border-color:var(--cy);background:rgba(95,225,255,.18);color:#fff}#cp .bt:disabled{opacity:.4;cursor:default}#cp .tip{color:var(--dim);font-size:13px;margin:0;min-height:2.6em}
#cp .say{position:absolute;left:50%;top:25%;transform:translateX(-50%);font-size:21px;padding:10px 22px;background:var(--glass);border:1px solid var(--line);text-align:center}#cp .maplibregl-ctrl-top-right{top:5.5vh;right:3vw}@media(max-width:1150px){#cp .sh{gap:16px;padding:22px 18px 12px}#cp dl{font-size:13px}}`;
let live = null;
export const isOpen = () => !!live;
export function close() { live?.end(); }

export function open({ ML, r, route, get, paused, onclose }) {
  close(); if (!document.getElementById("cpcss")) { const s = el("style", CSS); s.id = "cpcss"; document.head.append(s); }
  const s = { lon: r.at[0], lat: r.at[1], alt: r.alt || 0, kt: r.kt || 0, hd: r.hd || 0, vs: r.vs || 0, roll: 0, pitch: 2, turn: 0, cruise: r.kt }, box = el("section"); box.id = "cp"; box.setAttribute("aria-label", "Cockpit view");
  let mode = "live", speed = 1, real = true, obs = { ...s, t: r.t || Date.now() / 1000, vs: r.vs || 0 }, clock = Date.now(), look = [0, 0], dead = false, R = route, P = null, light = -9, seen = Date.now(), gone = false;
  const keys = {}, mdiv = el("div", null, "m"), hud = el("canvas", null, "h"), sh = el("div", null, "sh"), say = el("div", null, "say"); say.hidden = true; box.append(mdiv, hud, sh, say); document.body.append(box);
  const L = el("div"), M = el("div"), N = el("div"), h2 = el("h2", r.tag || "No callsign"), rt = el("p", "", "rt"), bar = el("div", null, "bar"), dl = el("dl"), nd = el("canvas", null, "nd"), tip = el("p", "", "tip"), rows = {};
  bar.append(el("i")); L.append(h2, rt, bar, dl); M.append(nd); sh.append(L, M, N); for (const n of ["To go", "Lands around", "Runway", "Local light"]) { rows[n] = el("dd", ""); dl.append(el("dt", n), rows[n]); }
  const B = (row, name, fn) => { const b = el("button", name, "bt"); b.type = "button"; b.onclick = () => { fn(); b.blur(); paint(); }; row.append(b); return b; }, r1 = el("div", null, "b"), r2 = el("div", null, "b"), r3 = el("div", null, "b"); N.append(r1, r2, r3, tip);
  const bl = B(r1, "Live", () => set("live")), br = B(r1, "Fly the route", () => set("route")), bh = B(r1, "Hands on", () => set("hand")), sp = [1, 10, 60].map(x => B(r2, x === 1 ? "Real speed" : x + "x", () => speed = x));
  const bd = B(r3, "Daylight", () => { real = !real; light = -9; }); B(r3, "Look ahead", () => look = [0, 0]); B(r3, "Leave cockpit", () => end());
  let sayT; const tell = (t, ms = 5000) => { say.textContent = t; say.hidden = false; clearTimeout(sayT); sayT = setTimeout(() => say.hidden = true, ms); };
  function set(m) {
    if (m === "route" && !R?.b) return; if (m === mode && !s.ground) return;
    if (s.ground || dead || m === "live") { const k = guess(); Object.assign(s, { lon: k[0], lat: k[1], alt: k[2], kt: obs.kt, hd: obs.hd, vs: obs.vs, roll: 0, ground: !!obs.ground }); clock = Date.now(); }
    s.touch = null; s.stall = dead = false; s.leg = s.top = null; s.cruise = obs.kt; s.nose = m === "hand" ? Math.atan2(s.vs / 60 * FT, Math.max(60, s.kt) * KT) / D : null; mode = m; if (m === "live") { speed = 1; seen = Date.now(); wait = 1e4; fetchPlane(); }
    if (m === "hand") tell("You have control"); if (m === "route") tell(`Jarvis flies you to ${R.b.city}`);
  }
  function paint() {
    bl.setAttribute("aria-pressed", mode === "live"); br.setAttribute("aria-pressed", mode === "route"); bh.setAttribute("aria-pressed", mode === "hand"); br.disabled = !R?.b; bd.setAttribute("aria-pressed", !real); r2.hidden = mode === "live";
    sp.forEach((b, i) => b.setAttribute("aria-pressed", speed === [1, 10, 60][i]));
    tip.textContent = mode === "live" ? "Where the plane is right now. Drag to look around, arrow keys to take over." : mode === "route" ? "A simulation from here to the runway. The real pilots may fly it differently." : "Arrows steer: down pulls the nose up. W is more speed, S is less.";
    rt.textContent = R?.a ? `${R.a.city} to ${R.b.city}` : "Destination unknown";
  }
  const adopt = x => { R = x; P = R?.b ? plan(R.rw, R.b) : null; lamps(); paint(); };

  /* the world outside */
  const map = new ML.Map({ container: mdiv, center: [s.lon, s.lat], zoom: 9, maxPitch: 180, interactive: false, attributionControl: false, fadeDuration: 0, maxTileCacheZoomLevels: 6, centerClampedToGround: false,
    style: { version: 8, transition: { duration: 0, delay: 0 }, sources: {
      sat: { type: "raster", tileSize: 256, maxzoom: 18, tiles: ["https://server.arcgisonline.com/ArcGIS/rest/services/World_Imagery/MapServer/tile/{z}/{y}/{x}"], attribution: "Imagery © Esri, Maxar, Earthstar Geographics" },
      lit: { type: "raster", tileSize: 256, maxzoom: 8, tiles: ["https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_CityLights_2012/default/2012-01-01/GoogleMapsCompatible_Level8/{z}/{y}/{x}.jpg"], attribution: "City lights NASA GIBS" },
      dem: { type: "raster-dem", encoding: "terrarium", tileSize: 256, maxzoom: 13, tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"], attribution: "Heights Mapzen, AWS" },
      omt: { type: "vector", url: "https://tiles.openfreemap.org/planet" }, rwy: { type: "geojson", data: { type: "FeatureCollection", features: [] } } },
      layers: [{ id: "bg", type: "background", paint: { "background-color": "#1a2c33" } }, { id: "sat", type: "raster", source: "sat", paint: { "raster-fade-duration": 0, "raster-contrast": .06 } }, { id: "lit", type: "raster", source: "lit", paint: { "raster-opacity": 0, "raster-fade-duration": 0 } },
        { id: "road", type: "line", source: "omt", "source-layer": "transportation", minzoom: 7, filter: ["match", ["get", "class"], ["motorway", "trunk", "primary", "secondary", "tertiary"], true, false], paint: { "line-color": "#ffbe6b", "line-opacity": 0, "line-width": ["interpolate", ["linear"], ["zoom"], 8, .6, 15, 3.5], "line-blur": 1 } },
        { id: "bld", type: "fill-extrusion", source: "omt", "source-layer": "building", minzoom: 14, paint: { "fill-extrusion-color": "#9c9a94", "fill-extrusion-height": ["coalesce", ["get", "render_height"], 5], "fill-extrusion-base": ["coalesce", ["get", "render_min_height"], 0], "fill-extrusion-opacity": .95 } },
        { id: "rwy", type: "circle", source: "rwy", paint: { "circle-color": ["get", "c"], "circle-radius": 2.3, "circle-pitch-scale": "viewport", "circle-blur": .35, "circle-opacity": .95 } }] } });
  map.addControl(new ML.AttributionControl({ compact: true }), "top-right"); map.setVerticalFieldOfView?.(FOV); map.on("error", () => {}); map.on("style.load", () => { try { map.setTerrain({ source: "dem", exaggeration: 1 }); } catch (e) { console.warn("terrain", e); } map.setCenterClampedToGround?.(false); lamps(); light = -9; });
  function lamps() {     // the lights you see on approach
    if (!P || !map.getSource("rwy")) return; const f = [], put = (p, c) => f.push({ type: "Feature", properties: { c }, geometry: { type: "Point", coordinates: p } }), a = P.end;
    for (let d = 0; d <= P.stop; d += 60) for (const w of [-28, 28]) put(go(go(a, P.hd, d), P.hd + 90, w), d === 0 ? "#6dff9a" : d > P.stop - 600 ? "#ffcf6b" : "#fff6dc");
    for (let w = -24; w <= 24; w += 6) put(go(a, P.hd + 90, w), "#6dff9a"); for (let w = -24; w <= 24; w += 6) put(go(go(a, P.hd, P.stop), P.hd + 90, w), "#ff5a4d"); for (let d = 60; d <= 840; d += 60) put(go(a, P.hd + 180, d), "#ffffff");
    for (let i = 0; i < 4; i++) put(go(go(a, P.hd, 320), P.hd - 90, 45 + i * 9), i < 2 ? "#ffffff" : "#ff5a4d"); map.getSource("rwy").setData({ type: "FeatureCollection", features: f });
  }
  const hex = c => c.match(/\w\w/g).map(x => parseInt(x, 16)), blend = (a, b, f) => "#" + hex(a).map((v, i) => Math.round(mix(v, hex(b)[i], f)).toString(16).padStart(2, "0")).join("");
  function daylight() {
    const e = real ? sunHeight(s.lon, s.lat, clock) : 40, day = clamp((e + 7) / 14, 0, 1), dusk = clamp(1 - Math.abs(e + 1) / 9, 0, 1); rows["Local light"].textContent = real ? e > 6 ? "Day" : e > 0 ? "Low sun" : e > -7 ? "Dusk" : "Night" : "Daylight, on purpose"; s.night = 1 - day;
    if (Math.abs(day - light) < .015 || !map.isStyleLoaded() && light >= 0) return; if (!map.getLayer("sat")) return; light = day; const thin = clamp(s.alt / 40000, 0, 1), hz = blend(blend("0a1420", "b9d3e6", day), "e0905a", dusk * .65), top = blend(blend("02050c", "4d8fd0", day), "123a72", thin * .5 * day);
    map.setSky({ "sky-color": top, "horizon-color": hz, "fog-color": blend(hz, "8fb0c4", day * .4), "sky-horizon-blend": .75, "horizon-fog-blend": .6, "fog-ground-blend": mix(.55, .72, day), "atmosphere-blend": 0 });
    map.setPaintProperty("sat", "raster-brightness-max", mix(.2, 1, day)); map.setPaintProperty("sat", "raster-saturation", mix(-.55, .05, day)); map.setPaintProperty("bg", "background-color", blend("04080b", "1a2c33", day));
    map.setPaintProperty("lit", "raster-opacity", (1 - day) * .62); map.setPaintProperty("road", "line-opacity", (1 - day) * .75); map.setPaintProperty("bld", "fill-extrusion-color", blend("1b1a18", "a5a39c", day)); map.setPaintProperty("rwy", "circle-opacity", mix(1, .45, day));
  }

  /* live position: fly on from the last report and slide towards the next, never jump */
  const guess = () => { const t = clamp(Date.now() / 1000 - obs.t, 0, 90), p = go([obs.lon, obs.lat], obs.hd, obs.ground ? 0 : obs.kt * KT * t); return [p[0], p[1], Math.max(0, obs.alt + obs.vs / 60 * Math.min(t, 40))]; };
  let dead0 = false, poll, wait = 1e4;      // ask less often when there is no answer, and leave when the plane is gone for good
  async function fetchPlane() {
    clearTimeout(poll); if (dead0) return; poll = setTimeout(fetchPlane, wait); if (document.hidden || paused() || mode !== "live") return; const d = await get("/world/plane?hex=" + r.id).catch(() => null);
    if (d?.lat != null) { obs = d; seen = Date.now(); gone = false; wait = 1e4; if (d.type && !r.x) r.x = d.type; } else { wait = Math.min(wait * 1.6, 3e5); if (Date.now() - seen > 15 * 6e4) return end(); } if (Date.now() - seen > 90e3 && !gone) { gone = true; tell("No fresh signal from this plane, flying on from the last one", 7000); }
  }
  fetchPlane();
  function liveStep(dt) {
    const g = guess(), off = dist([s.lon, s.lat], g); if (off > 9000) [s.lon, s.lat, s.alt] = g;
    const k = Math.min(1, dt * .3), before = s.hd; s.kt += (obs.kt - s.kt) * k; s.hd = (s.hd + clamp(turn(s.hd, obs.hd), -3 * dt, 3 * dt) + 360) % 360; s.turn = turn(before, s.hd) / Math.max(dt, .001);
    const bank = obs.roll != null ? obs.roll : clamp(Math.atan(s.turn * D * s.kt * KT / 9.81) / D, -30, 30); s.roll += (bank - s.roll) * Math.min(1, dt * .8); s.vs += (obs.vs - s.vs) * k;
    [s.lon, s.lat] = go([s.lon, s.lat], s.hd, obs.ground ? 0 : s.kt * KT * dt); s.lon += (((g[0] - s.lon + 540) % 360) - 180) * k; s.lat += (g[1] - s.lat) * k; s.alt += (g[2] - s.alt) * k + s.vs / 60 * dt * (1 - k);
    const p = Math.atan2(s.vs / 60 * FT, Math.max(60, s.kt) * KT) / D + clamp(6.5 - cas(s.kt, s.alt) / 62, 1.8, 5); s.pitch += ((obs.ground ? 0 : p) - s.pitch) * Math.min(1, dt);
  }

  /* drawing */
  const g = hud.getContext("2d"), n = nd.getContext("2d"), stars = Array.from({ length: 220 }, (_, i) => [(i * 137.508) % 360, Math.asin(((i * .61803) % 1) * .98 + .01) / D, .3 + ((i * 7.3) % 1) * .7]); let W, H, q = 1;
  const size = () => { q = Math.min(2, devicePixelRatio || 1); W = innerWidth; H = innerHeight; hud.width = W * q; hud.height = H * q; nd.width = nd.clientWidth * q; nd.height = nd.clientHeight * q; map.resize(); }; addEventListener("resize", size); size();
  function drawHud(cam, yaw) {
    g.setTransform(q, 0, 0, q, 0, 0); g.clearRect(0, 0, W, H); const f = H / 2 / Math.tan(FOV * D / 2), cx = W / 2, cy = H / 2, y = a => -Math.tan(clamp(a - cam, -80, 80) * D) * f;
    if (s.night > .55) { g.save(); g.translate(cx, cy); g.rotate(-s.roll * D); g.fillStyle = "#e6f2ff"; for (const [az, up, b] of stars) { const dx = turn(yaw, az); if (Math.abs(dx) > 62 || up < 4) continue; g.globalAlpha = b * (s.night - .55) * 1.8; g.fillRect(Math.tan(dx * D) * f / Math.cos((up - cam) * D), y(up), 1.6, 1.6); } g.restore(); g.globalAlpha = 1; }
    // window frame, seen from the left seat
    g.fillStyle = "#070c10"; const post = (a, b, c, d) => { g.beginPath(); g.moveTo(a, 0); g.lineTo(b, 0); g.lineTo(c, H); g.lineTo(d, H); g.fill(); }, sx = look[0] / 90 * W; post(-60 - sx, W * .035 - sx, -W * .03 - sx, -W * .12 - sx); post(W * .835 - sx, W * .868 - sx, W * .905 - sx, W * .862 - sx);
    g.beginPath(); g.moveTo(0, 0); g.lineTo(W, 0); g.lineTo(W, H * .035); g.quadraticCurveTo(W / 2, H * .012, 0, H * .05); g.fill(); if (Math.abs(look[0]) > 14 || Math.abs(look[1]) > 10) return;
    const C = "#7dffb0"; g.strokeStyle = g.fillStyle = C; g.lineWidth = 1.6; g.font = "14px " + getComputedStyle(document.body).fontFamily; g.textBaseline = "middle"; g.shadowColor = "rgba(0,20,8,.9)"; g.shadowBlur = 5; g.globalAlpha = .92; const wd = Math.min(W * .22, 330), top = H * .13, bot = Math.min(H * .7, H - sh.clientHeight - 16);
    g.save(); g.beginPath(); g.rect(cx - wd * .8, top + 24, wd * 1.6, bot - top - 24); g.clip(); g.translate(cx - look[0] / FOV * H, cy); g.rotate(-s.roll * D);
    for (let a = -30; a <= 30; a += 5) { const yy = y(a); if (Math.abs(yy) > H) continue; const l = a ? 58 : wd * 1.4; g.setLineDash(a < 0 ? [8, 6] : []); g.beginPath(); g.moveTo(-l - 26, yy); g.lineTo(-26, yy); g.moveTo(26, yy); g.lineTo(l + 26, yy); g.stroke(); if (a) { g.textAlign = "right"; g.fillText(Math.abs(a), -l - 32, yy); g.textAlign = "left"; g.fillText(Math.abs(a), l + 32, yy); } }
    g.setLineDash([]); const fp = y(Math.atan2(s.vs / 60 * FT, Math.max(40, s.kt) * KT) / D); g.lineWidth = 2; g.beginPath(); g.arc(0, fp, 8, 0, 7); g.moveTo(-26, fp); g.lineTo(-8, fp); g.moveTo(8, fp); g.lineTo(26, fp); g.moveTo(0, fp - 8); g.lineTo(0, fp - 17); g.stroke(); g.restore();
    const tape = (x, v, step, px, side, lab, minor) => { const yc = cy - 10, hh = 118; g.save(); g.beginPath(); g.rect(x - 90, yc - hh, 180, hh * 2); g.clip(); g.lineWidth = 1.4; for (let k = Math.ceil((v - hh / px) / minor) * minor; k <= v + hh / px; k += minor) { if (k < 0 && lab === "kt") continue; const yy = yc - (k - v) * px, big = Math.round(k / step) * step === k; g.beginPath(); g.moveTo(x, yy); g.lineTo(x - side * (big ? 14 : 8), yy); g.stroke(); if (big && Math.abs(yy - yc) > 15) { g.textAlign = side > 0 ? "right" : "left"; g.fillText(k.toLocaleString("en"), x - side * 20, yy); } } g.restore();
      g.fillStyle = "rgba(0,14,8,.75)"; g.fillRect(side > 0 ? x - 84 : x + 14, yc - 14, 70, 28); g.strokeRect(side > 0 ? x - 84 : x + 14, yc - 14, 70, 28); g.fillStyle = C; g.textAlign = "center"; g.font = "600 17px " + getComputedStyle(document.body).fontFamily; g.fillText(Math.round(v).toLocaleString("en"), side > 0 ? x - 49 : x + 49, yc + 1); g.font = "13px " + getComputedStyle(document.body).fontFamily; g.fillText(lab, side > 0 ? x - 49 : x + 49, yc - hh - 12); };
    const air = cas(s.kt, s.alt); tape(cx - wd, air, 20, 2.4, 1, "kt", 10); const step = 500; tape(cx + wd, Math.round(s.alt / 10) * 10, step, .13, -1, "ft", 100); g.textAlign = "left"; g.fillText(`${s.vs >= 0 ? "+" : "−"}${Math.abs(Math.round(s.vs / 50) * 50).toLocaleString("en")} ft/min`, cx + wd + 14, cy + 140); g.textAlign = "right"; g.fillText(`ground ${Math.round(s.kt)} kt`, cx - wd - 14, cy + 140);
    g.save(); g.beginPath(); g.rect(cx - 170, top - 22, 340, 46); g.clip(); g.textAlign = "center"; for (let a = -40; a <= 40; a += 5) { const h = (Math.round(s.hd / 5) * 5 + a + 360) % 360, x = cx + turn(s.hd, h) * 5; g.beginPath(); g.moveTo(x, top + 8); g.lineTo(x, top + (h % 10 ? 13 : 18)); g.stroke(); if (h % 10 === 0) g.fillText({ 0: "N", 90: "E", 180: "S", 270: "W" }[h] ?? h / 10, x, top - 3); } g.restore(); g.beginPath(); g.moveTo(cx, top + 21); g.lineTo(cx - 6, top + 30); g.lineTo(cx + 6, top + 30); g.closePath(); g.stroke();
    g.textAlign = "center"; if (s.stall && Date.now() % 700 < 450) { g.fillStyle = "#ff6a4d"; g.font = "600 30px " + getComputedStyle(document.body).fontFamily; g.fillText("STALL: nose down, W for speed", cx, H * .24); } g.shadowBlur = 0; g.globalAlpha = 1;
  }
  function drawNav() {      // map in the middle of the dashboard, nose up
    const w = nd.clientWidth, h = nd.clientHeight, left = R?.b ? dist([s.lon, s.lat], [R.b.lon, R.b.lat]) : 2e5, rng = [1e4, 2e4, 4e4, 8e4, 16e4, 32e4, 64e4].find(x => x > left * .9) || 64e4; n.setTransform(q, 0, 0, q, 0, 0); n.clearRect(0, 0, w, h); const cx = w / 2, cy = h - 26, k = (h - 50) / rng;
    const at = p => { const d = dist([s.lon, s.lat], p), a = turn(s.hd, course([s.lon, s.lat], p)) * D; return [cx + Math.sin(a) * d * k, cy - Math.cos(a) * d * k]; }; n.font = "12px " + getComputedStyle(document.body).fontFamily; n.strokeStyle = "rgba(95,225,255,.35)"; n.lineWidth = 1; n.fillStyle = "#86b4c6"; n.textAlign = "left";
    for (const f of [.5, 1]) { n.beginPath(); n.arc(cx, cy, rng * f * k, Math.PI * 1.08, Math.PI * 1.92); n.stroke(); n.textAlign = "right"; n.fillText(Math.round(rng * f / 1000) + " km", cx - 10, cy - rng * f * k + 14); n.textAlign = "left"; }
    if (R?.b) { const e = P ? P.end : [R.b.lon, R.b.lat], pts = P && s.leg !== "final" ? [[s.lon, s.lat], P.gate, e] : [[s.lon, s.lat], e]; n.strokeStyle = "#ff7ae0"; n.lineWidth = 2; n.beginPath(); pts.forEach((p, i) => n[i ? "lineTo" : "moveTo"](...at(p))); n.stroke(); if (P) { const a = at(P.end), b = at(go(P.end, P.hd, P.stop)); n.strokeStyle = "#fff"; n.lineWidth = 4; n.beginPath(); n.moveTo(...a); n.lineTo(...b); n.stroke(); } const t = at(e); if (left < rng) { n.fillStyle = "#dff8ff"; n.fillText(R.b.iata || R.b.city, t[0] + 8, t[1] - 6); } }
    n.fillStyle = "#fff"; n.beginPath(); n.moveTo(cx, cy - 11); n.lineTo(cx + 7, cy + 7); n.lineTo(cx, cy + 3); n.lineTo(cx - 7, cy + 7); n.fill(); n.fillStyle = "#5fe1ff"; n.textAlign = "center"; n.fillText(String(Math.round(s.hd) % 360).padStart(3, "0") + "°", cx, 14);
  }
  function texts() {
    if (R?.b) { const b = [R.b.lon, R.b.lat], left = dist([s.lon, s.lat], b), all = Math.max(left, dist([R.a.lon, R.a.lat], b)); bar.firstChild.style.width = clamp(100 - left / all * 100, 0, 100) + "%"; rows["To go"].textContent = Math.round(left / 1000).toLocaleString("en") + " km"; const min = left / Math.max(60, s.kt * KT) / 60 + (left > 1e5 ? 9 : 3); rows["Lands around"].textContent = s.ground && left < 9000 ? "Landed" : s.kt < 60 ? "" : new Date(clock + min * 6e4).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }) + " your time"; rows.Runway.textContent = P ? `${R.rw.name} (best for the wind)` : ""; }
    for (const k in rows) rows[k].previousSibling.hidden = rows[k].hidden = !rows[k].textContent;
  }

  /* one frame */
  let prev = performance.now(), slow = 0, id, landed = false;
  function frame(now) {
    id = requestAnimationFrame(frame); let dt = Math.min(.12, (now - prev) / 1000); prev = now; if (document.hidden || paused()) return; const eye = 14, gnd = () => { const v = map.queryTerrainElevation([s.lon, s.lat]); return v == null ? null : v / FT; };
    if (mode === "live") { liveStep(dt); clock = Date.now(); }
    else if (!dead) { const N = Math.max(1, Math.ceil(dt * speed / .1)), d = dt * speed / N, near = P && dist([s.lon, s.lat], P.end) < 9000, fl = near && mode === "route" ? P.elev : gnd() ?? (near ? P.elev : null); for (let i = 0; i < N; i++) { if (mode === "route") { autopilot(s, P, [R.b.lon, R.b.lat, R.b.elev], d); if (s.ground) { s.kt = Math.max(0, s.kt - 4.2 * d); s.hd += clamp(turn(s.hd, P ? P.hd : s.hd), -2 * d, 2 * d); } } else { hands(s, keys, d); if (s.ground) { s.kt = Math.max(0, s.kt - (keys.KeyS ? 6 : .6) * d); s.hd = (s.hd + ((keys.ArrowRight ? 1 : 0) - (keys.ArrowLeft ? 1 : 0)) * 12 * d + 360) % 360; } } move(s, d, fl); clock += d * 1000; }
      if (mode === "route" && speed > 10 && P && dist([s.lon, s.lat], P.end) < 32000 || speed > 1 && s.ground) { speed = s.ground ? 1 : 10; paint(); }
      if (mode === "route" && speed > 1 && P && s.leg === "final" && s.alt - P.elev < 900) { speed = 1; paint(); }
      if (s.touch && !landed) { landed = true; const t = s.touch; if (mode === "hand" && (t.fpm > 900 || t.roll > 18)) { dead = true; tell(`That was the ground. ${t.fpm.toLocaleString("en")} feet a minute. Press Live to start over.`, 12000); } else tell(mode === "route" ? `Welcome to ${R.b.city}` : t.fpm < 240 ? `Smooth. ${t.fpm} feet a minute` : `Down, at ${t.fpm} feet a minute`, 8000); } if (!s.touch) landed = false; }
    const G = s.alt < 9000 ? gnd() : null, h = Math.max(s.alt, G ?? -1e9) * FT + eye * FT, cam = clamp(s.pitch - 5 + look[1], -88, 60), yaw = s.hd + look[0], o = map.calculateCameraOptionsFromCameraLngLatAltRotation([s.lon, s.lat], h, yaw, clamp(90 + cam, 1, 150), s.roll * Math.cos(look[0] * D));
    if (isFinite(o.zoom) && isFinite(o.center.lng) && isFinite(o.center.lat)) map.jumpTo(o); drawHud(cam, yaw); if (now - slow > 200) { slow = now; drawNav(); texts(); daylight(); }
  }
  const down = e => { if (e.target.closest?.("input,textarea")) return; if (e.key === "Escape") { e.stopImmediatePropagation(); return end(); } if (!/^(Arrow|Key[WS])/.test(e.code) || e.ctrlKey || e.altKey) return; e.preventDefault(); if (mode !== "hand" && e.code.startsWith("Arrow")) { set("hand"); paint(); } keys[e.code] = true; }, up = e => delete keys[e.code], blur = () => { for (const k in keys) delete keys[k]; };
  addEventListener("keydown", down, true); addEventListener("keyup", up, true); addEventListener("blur", blur); let drag = null; hud.onpointerdown = e => { drag = [e.clientX, e.clientY, ...look]; hud.setPointerCapture(e.pointerId); }; hud.onpointermove = e => { if (drag) look = [clamp(drag[2] - (e.clientX - drag[0]) * .12, -110, 110), clamp(drag[3] + (e.clientY - drag[1]) * .1, -60, 35)]; }; hud.onpointerup = () => drag = null;
  function end() { if (dead0) return; dead0 = true; live = null; cancelAnimationFrame(id); clearTimeout(poll); clearTimeout(sayT); removeEventListener("keydown", down, true); removeEventListener("keyup", up, true); removeEventListener("blur", blur); removeEventListener("resize", size); map.remove(); box.remove(); onclose?.(); }
  live = { end, route: adopt, s, map, set: m => { set(m); paint(); }, speed: v => { speed = v; paint(); }, look: v => look = v, day: v => { real = !v; light = -9; } }; adopt(R); id = requestAnimationFrame(frame); return live;
}
const FOV = 50;
