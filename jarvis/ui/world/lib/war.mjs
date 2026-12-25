// War room mode and the places Jarvis watches for you. Everything on screen is a live number from a public source; a source that doesn't answer shows a dash.
const LAYERS = ["mil", "quakes", "events", "alerts", "zones", "attacks"], CSS = `
body { transition: background .8s; } #war { position: fixed; right: 22px; top: 22px; width: min(400px, 36vw); max-height: calc(100vh - 150px); overflow: auto; scrollbar-width: thin; scrollbar-color: var(--line) transparent; transform-origin: right top; }
.app #war { max-height: calc(100vh - 110px); } #war h2 { font-size: 22px; font-weight: 400; color: var(--ice); display: flex; justify-content: space-between; align-items: baseline; } #war h2 time { font-size: 15px; color: var(--cy); }
#war .nums { display: grid; grid-template-columns: repeat(3, 1fr); gap: 12px; margin: 14px 0 6px; } #war .nums b { display: block; font-size: 34px; font-weight: 300; line-height: 1; } #war .nums small { color: var(--dim); } #war h3 { margin: 16px 0 4px; font-size: 14px; font-weight: 600; color: var(--cy); }
#war .row { width: 100%; } #war .row.red { border-color: var(--red); } #war .none { color: var(--dim); margin: 4px 0; } #war .foot { display: flex; justify-content: space-between; align-items: center; gap: 12px; margin-top: 14px; color: var(--dim); font-size: 13px; }
#tick { position: fixed; left: 0; right: 0; bottom: 0; height: 34px; overflow: hidden; background: rgba(20, 5, 2, .86); border-top: 1px solid var(--line); display: flex; align-items: center; white-space: nowrap; } #tick div { display: inline-flex; gap: 60px; padding-left: 60px; animation: tick 60s linear infinite; } #tick span::before { content: ""; display: inline-block; width: 8px; height: 8px; margin-right: 14px; background: var(--cy); transform: rotate(45deg); }
@keyframes tick { to { transform: translateX(-50%); } } .war { --cy: #ff8a5c; --line: rgba(255, 120, 80, .34); --hair: rgba(255, 120, 80, .16); --dim: #c79c8c; --ice: #ffeee6; --glass: rgba(30, 9, 4, .76); } .war #veil { background: radial-gradient(ellipse at center, transparent 40%, rgba(46, 6, 0, .72) 100%); }
.war #layers { bottom: 58px; } .war #info, .war #card { bottom: 58px; } #flash { position: fixed; inset: 0; pointer-events: none; box-shadow: inset 0 0 180px 30px rgba(255, 60, 20, .8); opacity: 0; } #flash.go { animation: flash 1.3s ease-out; } @keyframes flash { 0%, 40% { opacity: 1; } 20% { opacity: .25; } 100% { opacity: 0; } }
@media (prefers-reduced-motion: reduce) { #tick div { animation: none; } #flash.go { animation: none; } }`;

export function setup(c) {
  const { map, $, el, get, layer, on, travel, unfold, put, calm, paused, km, order } = c, st = el("style", CSS), P = el("section", null, "pn"), F = el("div"), T = el("div"); let live = false, was = null, timer = 0, spin = 0, touched = 0, sig = "";
  P.id = "war"; P.hidden = true; F.id = "flash"; T.id = "tick"; T.hidden = true; T.append(el("div")); document.head.append(st); document.body.append(F, P, T);
  const n = v => v == null ? "–" : v.toLocaleString("en-GB"), go = p => travel({ zoom: 5, sub: "", ...p }), row = (t, s, f, red) => { const b = el("button", null, "row" + (red ? " red" : "")); b.append(el("span", t), el("small", s)); b.onclick = f; return b; };
  for (const e of ["mousedown", "wheel", "touchstart"]) map.getCanvas().addEventListener(e, () => touched = Date.now(), { passive: true });

  async function fill() {
    const d = await get("/world/situation").catch(() => null); if (!live) return;
    const h = el("h2", "War room"), t = el("time"); h.append(t); clearInterval(P.t); (P.t = setInterval(() => t.textContent = new Date().toISOString().slice(11, 19) + " UTC", 1000)); t.textContent = new Date().toISOString().slice(11, 19) + " UTC";
    if (!d || d.error) { P.replaceChildren(h, el("p", "The feeds aren't answering. I keep trying.", "none")); return; }
    const N = el("div", null, "nums"); for (const [v, s] of [[d.mil, "military aircraft in the air"], [d.quakes, "earthquakes in a day"], [d.alarms?.filter(a => a.red).length, "red disaster alerts"]]) { const x = el("div"); x.append(el("b", n(v)), el("small", s)); N.append(x); }
    const out = [h, N]; if (d.top) out.push(el("h3", "Strongest earthquake"), row(`Magnitude ${d.top.mag.toFixed(1)}`, d.top.place, () => go({ ...d.top, name: `Magnitude ${d.top.mag.toFixed(1)}`, sub: d.top.place })));
    out.push(el("h3", "Disasters now")); if (d.alarms?.length) out.push(...d.alarms.map(a => row([a.name, a.country].filter(Boolean).join(", "), a.title, () => go({ ...a, sub: a.country }), a.red))); else out.push(el("p", d.alarms ? "None right now." : "This feed isn't answering.", "none"));
    if (d.zones.length) out.push(el("h3", "Watching for you"), ...d.zones.map(z => row(z.name, z.kinds.map(k => ({ quakes: "earthquakes", disasters: "disasters", mil: "military planes" })[k]).join(", "), () => go(z))));
    const f = el("div", null, "foot"), x = el("button", "Stand down", "bt"); x.onclick = () => war({ on: false }); f.append(el("span", d.launch ? `Next launch: ${d.launch.name.split("|")[0].trim()}, ${new Date(d.launch.t * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}` : "adsb.lol, USGS, GDACS, BBC"), x); out.push(f); P.replaceChildren(...out);
    const s = JSON.stringify([d.alarms?.map(a => a.title), d.top?.place]); if (sig && s !== sig) flash(); sig = s;
    const L = [...(d.news || []).map(x => x.title), ...(d.alarms || []).filter(a => a.red).map(a => a.title)]; T.hidden = !L.length; T.firstChild.replaceChildren(...[...L, ...L].map(x => el("span", x))); T.firstChild.style.animationDuration = Math.max(24, L.join("").length / 5) + "s";
  }
  const flash = () => { F.classList.remove("go"); void F.offsetWidth; F.classList.add("go"); };
  const paint = v => { for (const [l, p, a, b] of [["tint", "background-color", "#7a1c08", "#08466b"], ["border", "line-color", "#ff8a5c", "#5fe1ff"], ["sea", "background-color", "#170603", "#031420"]]) if (map.getLayer(l)) map.setPaintProperty(l, p, v ? a : b); };
  function war({ on: v = true }) {
    if (v === live) return; live = v; document.body.classList.toggle("war", v); paint(v); clearInterval(timer); cancelAnimationFrame(spin); clearInterval(P.t);
    if (!v) { P.hidden = T.hidden = true; for (const k of LAYERS) if (was && !was[k] && on[k]) layer(k, false); return; }
    was = { ...on }; for (const k of LAYERS) if (!on[k] && k !== "attacks" && k !== "zones") layer(k, true); flash(); P.hidden = false; unfold(P); P.replaceChildren(el("h2", "War room"), el("p", "Calling the feeds", "none")); fill(); timer = setInterval(() => paused() || document.hidden || fill(), 60000);
    let last = 0; (function turn(t) { if (!live) return; spin = requestAnimationFrame(turn); if (calm || paused() || document.hidden || map.getZoom() > 3.2 || Date.now() - touched < 8000 || map.isMoving() || t - last < 50) return; last = t; const m = map.getCenter(); map.jumpTo({ center: [m.lng + .06, m.lat] }); })(0);
  }

  // rings round the watched places
  let zs = [];
  const circle = z => { const o = [], R = Math.PI / 180, d = z.km / 6371, a = z.lat * R; for (let i = 0; i <= 72; i++) { const b = i * 5 * R, la = Math.asin(Math.sin(a) * Math.cos(d) + Math.cos(a) * Math.sin(d) * Math.cos(b)); o.push([z.lon + Math.atan2(Math.sin(b) * Math.sin(d) * Math.cos(a), Math.cos(d) - Math.sin(a) * Math.sin(la)) / R, la / R]); } return o; };
  const draw = () => { const F1 = { type: "FeatureCollection", features: zs.flatMap(z => [{ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: circle(z) } }, { type: "Feature", properties: { t: z.name }, geometry: { type: "Point", coordinates: circle(z)[0] } }]) };
    if (map.getSource("watch")) return map.getSource("watch").setData(F1); map.addSource("watch", { type: "geojson", data: F1 });
    map.addLayer({ id: "watch-l", type: "line", source: "watch", filter: ["==", ["geometry-type"], "LineString"], paint: { "line-color": "#ffa53d", "line-width": 1.8, "line-opacity": .85, "line-dasharray": [4, 3] } });
    map.addLayer({ id: "watch-t", type: "symbol", source: "watch", filter: ["==", ["geometry-type"], "Point"], layout: { "text-field": ["concat", "Watching ", ["get", "t"]], "text-font": c.font, "text-size": 12, "text-offset": [0, -.9] }, paint: { "text-color": "#ffd9a8", "text-halo-color": "#1a0a02", "text-halo-width": 1.4 } }); };
  const zones = ({ items }) => { zs = items || []; draw(); if (live) fill(); };
  c.ready.then(() => get("/world/zones")).then(zones).catch(() => {});
  return { war, zones };
}
