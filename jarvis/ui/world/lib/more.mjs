/* JARVIS World: the extra layers and the tool panels.
   Data comes from osiris-core.js (the data side of OSIRIS, MIT) and from Jarvis himself; everything you see is drawn here. */
export const GROUPS = ["Air and sea", "Cameras and radio", "Weather", "Nature", "Space", "News and conflict", "Cyber", "On the ground", "Map"];
export const LAYERS = {
  mil: { g: 0, n: "Military flights", c: "#ff9d6b", every: 20 }, ports: { g: 0, n: "Ports and chokepoints", c: "#53f0bd", every: 0 },
  tv: { g: 1, n: "News channels", c: "#ff8fd0", every: 0 },
  rain: { g: 2, n: "Rain radar", c: "#4fa3ff", every: 300 }, clouds: { g: 2, n: "Clouds", c: "#e6f3f8", every: 300 }, wind: { g: 2, n: "Wind", c: "#9ff0e0", every: 1800 },
  airq: { g: 2, n: "Air quality", c: "#b7e26a", every: 3600 }, today: { g: 2, n: "Today from space", c: "#7fb6d8", every: 0 },
  fires: { g: 3, n: "Fires", c: "#ff7a2f", every: 900 }, storms: { g: 3, n: "Disasters", c: "#ffd24a", every: 300 },
  sats: { g: 4, n: "All satellites", c: "#bfe9ff", every: 60 }, satcom: { g: 4, n: "Starlink and comms", c: "#8fb8ff", every: 60 }, satmil: { g: 4, n: "Military satellites", c: "#ff7d7d", every: 60 },
  satnav: { g: 4, n: "GPS and navigation", c: "#8dffb0", every: 60 }, satobs: { g: 4, n: "Earth watchers", c: "#ffe08a", every: 60 }, satsci: { g: 4, n: "Stations, telescopes", c: "#ffffff", every: 60 },
  launches: { g: 4, n: "Rocket launches", c: "#ffb1e6", every: 600 },
  alerts: { g: 5, n: "News pins", c: "#ff8a70", every: 180 }, events: { g: 5, n: "World events", c: "#ffc46b", every: 900 }, zones: { g: 5, n: "Conflict zones", c: "#ff5c5c", every: 900 },
  front: { g: 5, n: "Ukraine front line", c: "#ff4d4d", every: 1800 }, risk: { g: 5, n: "Country risk", c: "#e08a5a", every: 0 },
  malware: { g: 6, n: "Malware servers", c: "#ff5fa2", every: 1800 }, botnets: { g: 6, n: "Botnet servers", c: "#d56bff", every: 1800 }, outages: { g: 6, n: "Internet outages", c: "#ff9d3d", every: 600 },
  transit: { g: 7, n: "Buses, trams, trains", c: "#5eead4", every: 20 }, nuclear: { g: 7, n: "Nuclear plants", c: "#c9ff5f", every: 0 },
  terrain: { g: 8, n: "3D mountains", c: "#a5c0a0", every: 0 }, bld: { g: 8, n: "3D buildings", c: "#3cc3ee", every: 0, ids: ["bld"] },
};
export const OLD = { flights: 0, ships: 0, cams: 1, radio: 1, quakes: 3, attacks: 6, iss: 4, cables: 7, night: 8 };

/* ---------- the OSIRIS data code, in a worker so the globe never stutters */
let W = null, id = 0; const wait = new Map();
function osi(path, ms = 120000) {
  if (!W) {
    W = new Worker("/world/lib/osiris-core.js");
    W.onmessage = ({ data }) => { const p = wait.get(data.id); if (!p) return; wait.delete(data.id); clearTimeout(p.t); data.error ? p.no(new Error(data.error)) : p.ok(data.ok); };
    W.onerror = e => { console.warn("osiris:", e.message); };
  }
  return new Promise((ok, no) => { const n = ++id; wait.set(n, { ok, no, t: setTimeout(() => { wait.delete(n); no(new Error("too slow")); }, ms) }); W.postMessage({ id: n, path: "/api/" + path }); });
}

export function setup(x) {
  const { ML, map, $, el, get, put, info, move, travel, toast, layer, LY, on, raw, count, PT, FC, km, dist, click, order, icon, unfold, font, showCam, dropTrip, load, task, sweep, calm, APP } = x;
  const nice = s => String(s).replace(/([a-z])([A-Z])/g, "$1 $2").replace(/_/g, " ").replace(/^./, c => c.toUpperCase()), many = n => (+n).toLocaleString("en");
  const when = t => { const d = new Date(typeof t === "number" ? t * (t < 1e12 ? 1000 : 1) : t); return isNaN(d) ? "" : d.toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }); };
  const web = u => /^https?:\/\//.test(u || "") ? u : "";
  const link = (t, u) => { const a = el("a", t, "bt"); a.href = u; a.target = "_blank"; a.rel = "noopener noreferrer"; return a; };
  const btn = (t, f) => { const b = el("button", t, "bt"); b.onclick = f; return b; };
  /* details panel with a picture and buttons */
  function show(title, sub, rows, o = {}) {
    info(title, sub, rows); const ex = [];
    if (web(o.img)) { const im = el("img", null, "pic"); im.referrerPolicy = "no-referrer"; im.alt = title; im.onerror = () => im.remove(); im.src = o.img; $("iD").before(im); ex.push(im); }
    if (o.text) { const p = el("p", o.text, "ptx"); $("iD").before(p); ex.push(p); }
    const l = (o.links || []).filter(a => typeof a[1] === "function" || web(a[1])); if (l.length) { const d = el("div", null, "acts"); d.append(...l.map(([t, u]) => typeof u === "function" ? btn(t, u) : link(t, u))); $("iD").after(d); ex.push(d); }
    $("iD").extra = [...($("iD").extra || []), ...ex];
  }

  /* ---------- point layers: one recipe for all of them */
  const src = (k, o = {}) => map.addSource(k, { type: "geojson", data: FC([]), ...o });
  const lay = (k, o, before) => { map.addLayer({ source: k, ...o, layout: { visibility: "none", ...o.layout } }, before); (LY[k].ids ||= []).push(o.id); };
  function points(k, { items, pt, info: show1, r = 4, label, halo = 0 }) {
    src(k); const c = ["coalesce", ["get", "c"], LY[k].c], big = typeof r === "number" ? ["interpolate", ["linear"], ["zoom"], 1, r * .55, 6, r, 12, r * 1.8] : r;
    if (halo) lay(k, { id: k + "H", type: "circle", paint: { "circle-color": c, "circle-opacity": .16, "circle-radius": ["*", ["coalesce", ["get", "s"], 1], halo] } }, "tripL");
    lay(k, { id: k, type: "circle", paint: { "circle-color": c, "circle-opacity": .85, "circle-radius": big, "circle-stroke-color": c, "circle-stroke-opacity": .35, "circle-stroke-width": r === 1.6 ? 0 : 2.5 } }, "tripL");
    if (label) lay(k, { id: k + "T", type: "symbol", minzoom: label, layout: { "text-field": ["get", "t"], "text-font": font, "text-size": 11, "text-offset": [0, 1.1], "text-anchor": "top", "text-optional": true }, paint: { "text-color": "#dff8ff", "text-halo-color": "#02131f", "text-halo-width": 1.2 } });
    LY[k].go = async () => {
      if (!raw[k]) count(k, "loading"); const l = (await items()).filter(a => a && isFinite(pt(a)[0]) && isFinite(pt(a)[1])); if (!on[k]) return;
      raw[k] = l; put(k, l.map((a, i) => { const p = pt(a); return PT(p[0], p[1], { i, t: p[2] || "", ...(p[3] ? { c: p[3] } : {}), ...(p[4] ? { s: p[4] } : {}) }); })); count(k, many(l.length));
    };
    order.push(k); click[k] = p => { const a = raw[k]?.[p.i]; if (a) { dropTrip(); show1(a); } };
  }
  const list = (path, key) => async () => { const d = await osi(path); if (d.error && !d[key]?.length) throw new Error(d.error); return d[key] || []; };
  const own = (path, key = "items") => async () => { const d = await get("/world/" + path); if (d.error && !d[key]?.length) throw new Error(d.error); return d[key] || []; };
  const LL = a => [+a.lng, +a.lat];

  icon("mil", "#ff9d6b", "M12 1.500l1.700 5.500 7.300 8.500v2l-7-2 .4 4.500 2.100 1.500v1l-4.500-.8-4.500.8v-1l2.100-1.500.4-4.500-7 2v-2l7.300-8.500z");
  src("mil"); lay("mil", { id: "mil", type: "symbol", layout: { "icon-image": "mil", "icon-size": ["interpolate", ["linear"], ["zoom"], 1, .4, 7, .9], "icon-rotate": ["get", "hd"], "icon-rotation-alignment": "map", "icon-allow-overlap": true, "icon-ignore-placement": true, "text-field": ["step", ["zoom"], "", 5, ["get", "t"]], "text-optional": true, "text-font": font, "text-size": 11, "text-offset": [0, 1.4], "text-anchor": "top" }, paint: { "text-color": "#ffe0cf", "text-halo-color": "#02131f", "text-halo-width": 1.2 } });
  LY.mil.go = async () => { raw.mil = await own("mil")(); put("mil", raw.mil.map((a, i) => PT(a[2], a[3], { i, hd: a[6], t: a[1] || a[9] }))); count("mil", many(raw.mil.length)); };
  order.push("mil"); click.mil = p => { const a = raw.mil[p.i]; dropTrip(); info(a[1] || a[9] || "No callsign", "Military aircraft", [["Type", a[7]], ["Registration", a[9]], ["Altitude", a[4] ? many(a[4]) + " ft" : "On the ground"], ["Speed", Math.round(a[5] * 1.852) + " km/h"], ["Source", "adsb.lol"]]); };

  points("ports", { items: async () => { const d = await osi("maritime"); return [...d.ports.map(a => ({ ...a, k: 0 })), ...d.chokepoints.map(a => ({ ...a, k: 1 }))]; }, r: 5, label: 3.5, pt: a => [...LL(a), a.name, a.k ? "#ffa53d" : ""],
    info: a => a.k ? show(a.name, "Shipping chokepoint", [["What passes", a.traffic]]) : show(a.name, "Port, " + (a.country || ""), [["Kind", nice(a.type || "")], ["Volume", String(a.volume || "").split("|")[0].trim()], ["World rank", a.rank]]) });
  points("tv", { items: list("live-news", "feeds"), r: 6, label: 3, pt: a => [...LL(a), a.name], info: a => showCam({ id: a.id, name: a.name, city: a.city, country: a.country, lat: a.lat, lon: a.lng, kind: a.embed_allowed ? "iframe" : "link", url: a.url, src: a.category === "state" ? "State media" : "" }, null, "Live television") });

  /* weather and nature */
  const AQ = v => v <= 20 ? ["#54d6a0", "Good"] : v <= 40 ? ["#b7e26a", "Fair"] : v <= 60 ? ["#ffd24a", "Moderate"] : v <= 80 ? ["#ff9a3d", "Poor"] : v <= 100 ? ["#ff5c5c", "Very poor"] : ["#c65bff", "Extremely poor"];
  points("airq", { items: own("air"), r: 5, label: 4, halo: 14, pt: a => [a[0], a[1], `${a[2]}  ${Math.round(a[4])}`, AQ(a[4])[0]], info: a => show(a[2], a[3], [["Air", AQ(a[4])[1]], ["European index", Math.round(a[4])], ["Fine dust PM2.5", a[5] + " µg/m³"], ["PM10", a[6] + " µg/m³"], ["Nitrogen dioxide", a[7] + " µg/m³"], ["Ozone", a[8] + " µg/m³"], ["Source", "Open-Meteo"]]) });
  points("fires", { items: list("fires", "fires"), r: 2.4, pt: a => [...LL(a), a.title || "", a.type === "volcano" ? "#ff4d4d" : a.frp > 100 ? "#ffd9a0" : a.frp > 30 ? "#ffa04a" : "#ff6a24"],
    info: a => a.type === "volcano" ? show(a.title.replace("[VOLCANO] ", ""), "Active volcano", [["Since", a.date]]) : show("Fire", "Heat seen from space", [["Power", Math.round(a.frp) + " MW"], ["Seen", `${a.date} ${String(a.time).replace(/^(\d\d?)(\d\d)$/, "$1:$2")} UTC`], ["Confidence", { h: "High", n: "Normal", l: "Low", high: "High", nominal: "Normal", low: "Low" }[a.confidence] || a.confidence], ["Source", "NASA FIRMS"]]) });
  const SEV = { extreme: "#ff4d4d", severe: "#ff4d4d", red: "#ff4d4d", high: "#ff7a3d", orange: "#ff7a3d", moderate: "#ffd24a", medium: "#ffd24a" };
  points("storms", { items: list("weather", "events"), r: 6, label: 4.5, halo: 15, pt: a => [...LL(a), a.type || "", SEV[String(a.severity).toLowerCase()] || ""], info: a => show(a.title, a.type || "", [["Area", a.area], ["Severity", nice(a.levelText || a.severity || "")], ["Impact", a.impact], ["People", a.population], ["Reported", when(a.date)], ["Source", a.provider]], { links: [["Read more", a.source]] }) });

  /* satellites */
  let sk = null; const sats = () => (sk && Date.now() - sk.at < 40000 ? sk.p : (sk = { at: Date.now(), p: osi("satellites") }).p.catch(e => { sk = null; throw e; }));
  src("orbit"); map.addLayer({ id: "orbit", type: "line", source: "orbit", paint: { "line-color": "#ffffff", "line-opacity": .75, "line-width": 1.6, "line-dasharray": [3, 2] } }, "tripL"); let pick = "";
  async function track(n, name) { pick = n; try { const d = await osi("satellites/orbit?id=" + n); if (pick !== n) return; put("orbit", (d.segments || []).map(s => ({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: s.map(p => [p[0], p[1]]) } }))); if (d.periodMinutes) { $("iD").append(el("dt", "One lap"), el("dd", Math.round(d.periodMinutes) + " min")); } } catch { /* no orbit, still a dot */ } }
  x.dropped.push(() => { pick = ""; put("orbit", []); });
  for (const [k, cat] of [["sats", ""], ["satcom", "comms"], ["satmil", "military"], ["satnav", "navigation"], ["satobs", "earth_obs"], ["satsci", "science"]])
    points(k, { items: async () => (await sats()).satellites.filter(a => !cat || a.category === cat), r: cat === "comms" || !cat ? 1.6 : 3, label: cat && cat !== "comms" ? 3.5 : 6, pt: a => [...LL(a), a.name, cat ? "" : a.color],
      info: a => { show(a.name, a.mission === "Unknown" ? "Satellite" : a.mission, [["Height", many(a.alt) + " km"], ["Number", a.noradId], ["Source", "CelesTrak"]]); track(a.noradId); } });
  for (const k of ["sats", "satcom", "satmil", "satnav", "satobs", "satsci"]) LY[k].off = () => { if (pick) $("iX").click(); };
  const left = t => { const s = t - Date.now() / 1000; return s < 0 ? "Launched" : s < 5400 ? `In ${Math.ceil(s / 60)} min` : s < 172800 ? `In ${Math.round(s / 3600)} hours` : when(t); };
  const launchInfo = a => show(a.name, a.place, [["Launch", when(a.t)], ["Countdown", a.exact ? left(a.t) : "Time not fixed yet"], ["Rocket", a.rocket], ["By", a.by], ["Goes to", a.orbit], ["Pad", a.pad], ["Status", a.status]], { img: a.img, text: a.mission.length > 220 ? a.mission.slice(0, 217).replace(/\s\S*$/, "") + "..." : a.mission, links: [["Watch live", a.video]] });
  points("launches", { items: own("launches"), r: 7, label: 3, halo: 18, pt: a => [a.lon, a.lat, a.rocket + "\n" + left(a.t)], info: launchInfo });

  /* news and conflict */
  const spot = a => a.coords ? [a.coords[1], a.coords[0]] : a.lng != null ? LL(a) : [NaN, NaN];
  const newsInfo = a => show(a.title, [a.source_name || a.source, when(a.published)].filter(Boolean).join(", "), [["About", a.place?.name || nice(a.coords_anchor || "")], ["Also reported by", (a.also_reported_by || []).map(s => s.name || s.source_name || s).filter(s => typeof s === "string").slice(0, 3).join(", ")]], { text: a.summary && a.summary !== a.title ? a.summary.slice(0, 260) : "", links: [["Read it", a.link]] });
  const news = async () => (await list("news", "news")()).slice(0, 250);
  points("alerts", { items: async () => (await news()).filter(a => a.coords && !a.coords_default), r: 5, halo: 13, pt: a => [...spot(a), a.title.slice(0, 40), a.risk_score >= 8 ? "#ff4d4d" : ""], info: newsInfo });
  const Q = ["", "#6fd6a5", "#a8e06f", "#ffc46b", "#ff5c5c"];
  points("events", { items: list("gdelt-events?limit=900&min_articles=3", "events"), r: 4, pt: a => [...LL(a), "", Q[a.quad]], info: a => show(a.name || a.country, a.quad_label, [["Articles", a.articles], ["Sources", a.sources], ["Tone", a.tone > 1 ? "Positive" : a.tone < -4 ? "Very negative" : a.tone < -1 ? "Negative" : "Neutral"], ["Source", "GDELT, read by a machine"]], { links: [["Read it", a.url]] }) });
  points("zones", { items: list("conflicts", "zones"), r: 7, label: 2, halo: 26, pt: a => [...LL(a), nice(a.label.toLowerCase()), { war: "#ff4d4d", high: "#ff7a3d" }[a.severity] || "#ffb15c", a.severity === "war" ? 1.5 : 1],
    info: a => { show(nice(a.label.toLowerCase()), "On a list kept by OSIRIS, not live", [["Level", nice(a.severity)]], { text: a.description }); if (a.headlines?.length) { const o = rows(a.headlines.slice(0, 5).map(h => [h.title, h.source || "", () => open(h.link || h.url)])); $("iD").after(o); $("iD").extra = [...($("iD").extra || []), o]; } } });
  src("front"); lay("front", { id: "front", type: "fill", filter: ["==", ["geometry-type"], "Polygon"], paint: { "fill-color": ["coalesce", ["get", "fill"], "#ff4d4d"], "fill-opacity": .28 } }, "tripL");
  lay("front", { id: "frontL", type: "line", filter: ["!=", ["geometry-type"], "Point"], paint: { "line-color": ["coalesce", ["get", "stroke"], "#ff4d4d"], "line-width": 1.6, "line-opacity": .9 } }, "tripL");
  LY.front.go = async () => { const d = (await osi("frontlines")).frontlines, m = d?.map || d, f = (m?.features || []).filter(a => a.geometry?.type !== "Point"); if (!f.length) throw 0; const flat = a => ({ ...a, geometry: { ...a.geometry, coordinates: JSON.parse(JSON.stringify(a.geometry.coordinates), (_, v) => Array.isArray(v) && typeof v[0] === "number" ? v.slice(0, 2) : v) } }); put("front", f.map(flat)); count("front", "on"); if (map.getZoom() < 4) move({ center: [35.5, 48.3], zoom: 5.2 }, 2200); };
  let lands; const riskAt = async () => { lands ||= Object.fromEntries((await (await fetch("/world/data/places.json")).json()).areas.filter(a => a[a.length - 1] === "country").map(a => [a[3], a])); return (await list("country-risk", "countries")()).map(a => ({ ...a, land: lands[a.code] })).filter(a => a.land); };
  points("risk", { items: riskAt, r: 7, label: 2.5, halo: 20, pt: a => [a.land[2], a.land[1], `${a.land[0]}  ${Math.round(a.risk_score)}`, a.risk_score >= 75 ? "#ff4d4d" : a.risk_score >= 50 ? "#ff8a3d" : a.risk_score >= 30 ? "#ffd24a" : "#7fd6a0"],
    info: a => show(a.land[0], "Scores set by the makers of OSIRIS", [["Risk", Math.round(a.risk_score) + " of 100"], ["Why", (a.tags || []).map(nice).join(", ")]], { links: [["Country file", () => report([a.land[2], a.land[1]], a.land[0])]] }) });

  /* cyber and ground */
  points("malware", { items: list("malware", "threats"), r: 3.6, pt: a => LL(a), info: a => show(a.malware || "Malware server", "Reported, not proof of who runs it", [["Address", a.ip + (a.port ? ":" + a.port : "")], ["Kind", nice(a.threat_type || "")], ["Hosted in", [a.city, a.country].filter(Boolean).join(", ")], ["Network", a.as_name], ["Last seen", a.last_seen], ["Source", a.source]]) });
  points("botnets", { items: list("cyber-attacks", "indicators"), r: 4.5, pt: a => [...LL(a), "", a.status === "online" ? "" : "#7d6a8a"], info: a => show(a.malware || "Botnet server", nice(a.status || ""), [["Address", a.ip + (a.port ? ":" + a.port : "")], ["Hosted in", a.country], ["Network", a.as_name], ["First seen", a.first_seen], ["Source", a.source || "Feodo Tracker"]]) });
  const land = new Intl.DisplayNames("en", { type: "region", fallback: "code" });
  points("outages", { items: list("radar", "outages"), r: 7, label: 2.5, halo: 20, pt: a => [...LL(a), land.of(a.code)], info: a => show(land.of(a.code), "Internet trouble", [["From", when(a.from)], ["Until", when(a.until)], ["Seen through", a.datasource], ["Source", "IODA, Georgia Tech"]]) });
  points("nuclear", { items: list("infrastructure", "infrastructure"), r: 6, label: 4, pt: a => [...LL(a), a.name, /conflict|risk/i.test(a.status) ? "#ff7a3d" : ""], info: a => show(a.name, [a.city, a.country].filter(Boolean).join(", "), [["Status", a.status], ["Reactors", a.reactors], ["Power", a.capacityMW ? many(a.capacityMW) + " MW" : ""], ["Owner", a.owner]]) });
  const MODE = { bus: "#5eead4", tram: "#ffe08a", metro: "#ff8fd0", rail: "#8fb8ff", ferry: "#53f0bd", cable: "#ffffff" };
  points("transit", { items: async () => {
    if (map.getZoom() < 8.5) { LY.transit.note = "zoom in"; return []; } LY.transit.note = ""; const b = map.getBounds();
    const d = await osi(`transit?bbox=${[b.getWest(), b.getSouth(), b.getEast(), b.getNorth()].map(v => v.toFixed(3))}`); feeds = Object.fromEntries((d.feeds || []).map(f => [f.id, f])); return d.vehicles || [];
  }, r: 4, label: 12.5, pt: a => [...LL(a), a.name || "", MODE[a.mode]], info: a => show((a.name ? "Line " + a.name : nice(a.mode || "Vehicle")), feeds[a.f]?.provider || "", [["Kind", nice(a.mode || "")], ["Speed", a.s != null ? Math.round(a.s * 3.6) + " km/h" : ""], ["Vehicle", a.id]]) });
  let feeds = {}; { const go = LY.transit.go; LY.transit.go = async () => { await go(); if (LY.transit.note) count("transit", LY.transit.note); }; map.on("moveend", () => { if (on.transit) load("transit"); }); }

  /* ---------- rain, clouds, wind, photo of today */
  const bar = $("time"); let bk = "", tick;
  function timebar(k, o) { bk = k; clearInterval(tick); bar.replaceChildren(); if (!o) { bar.hidden = true; return; } const r = el("input"), l = el("b"), p = btn("Pause", () => { o.play = !o.play; p.textContent = o.play ? "Pause" : "Play"; }); r.type = "range"; r.min = 0; r.max = o.n - 1; r.value = o.i; r.setAttribute("aria-label", o.name + " time");
    const set = i => { r.value = i; l.textContent = o.label(i); o.set(i); }; r.oninput = () => { o.play = false; p.textContent = "Play"; set(+r.value); }; p.textContent = o.play ? "Pause" : "Play"; bar.append(p, el("span", o.name), r, l); bar.hidden = false; set(o.i); tick = setInterval(() => { if (o.play && !document.hidden && !x.paused()) set((+r.value + 1) % o.n); }, o.ms || 800); }
  const off = k => { if (bk === k) timebar(k); };
  let rainIds = [];
  LY.rain.go = async () => {
    const d = await get("/world/rain"), f = (d.frames || []).slice(-9); if (!f.length || !on.rain) throw 0; const key = f.at(-1).p; if (raw.rain === key) return; raw.rain = key; for (const i of rainIds) { map.removeLayer(i); map.removeSource(i); }
    rainIds = f.map((a, i) => { const n = "rain" + i; map.addSource(n, { type: "raster", tileSize: 512, maxzoom: 6, tiles: [`${d.host}${a.p}/512/{z}/{x}/{y}/2/1_1.png`], attribution: "Rain: RainViewer" }); map.addLayer({ id: n, type: "raster", source: n, paint: { "raster-opacity": 0, "raster-opacity-transition": { duration: 150 }, "raster-fade-duration": 0, "raster-hue-rotate": 0 } }, "night"); return n; });
    LY.rain.ids = rainIds; timebar("rain", { name: "Rain", n: f.length, i: f.length - 1, play: !calm, ms: 900, label: i => new Date(f[i].t * 1000).toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" }), set: i => rainIds.forEach((n, j) => map.getLayer(n) && map.setPaintProperty(n, "raster-opacity", i === j ? .75 : 0)) }); count("rain", "on");
  };
  LY.rain.off = () => { off("rain"); for (const i of rainIds) { map.removeLayer(i); map.removeSource(i); } rainIds = LY.rain.ids = []; raw.rain = null; };
  let D; const draw = async () => D ||= await import("/world/lib/osiris-draw.mjs");
  let cl; LY.clouds.go = async () => { const d = await draw(); if (!on.clouds) return; if (!cl) { cl = d.createCloudLayer("clouds"); map.addLayer(cl, "night"); LY.clouds.ids = ["clouds"]; } cl.setFrame(d.frameTime()); count("clouds", "on"); map.triggerRepaint(); };
  LY.clouds.off = () => { if (cl) map.removeLayer("clouds"); cl = null; LY.clouds.ids = []; };
  let wi, field, wrun = ""; const grids = new Map();
  LY.wind.go = async () => {
    if (!wi) count("wind", "loading"); const [d, m] = await Promise.all([draw(), osi("wind")]); if (!on.wind) return; if (m.error) throw new Error(m.error); if (wrun === m.run && wi) return; wrun = m.run; grids.clear(); wi ||= new d.WindOverlay(map);
    const now = Date.now(), all = m.times.map(Date.parse), s = all.reduce((b, t, i) => t <= now ? i : b, 0), use = m.times.slice(s, s + 9); let want = 0;
    const grid = t => { if (!grids.has(t)) { const p = osi(`wind?run=${m.run}&t=${t}`).then(g => { if (g.error) throw new Error(g.error); return g; }); grids.set(t, p); p.catch(() => grids.delete(t)); } return grids.get(t); };
    await grid(use[0]); if (!on.wind) return; count("wind", "on");
    timebar("wind", { name: "Wind", n: use.length, i: 0, play: false, ms: 6000, label: i => i ? "+" + Math.round((Date.parse(use[i]) - now) / 36e5) + " h" : "Now", set: async i => { const me = ++want; try { const g = await grid(use[i]); if (me === want && wi) { field = d.blendWind(g, g, 0); wi.setField(field); } } catch { toast("That wind map isn't there yet"); } } });
  };
  LY.wind.off = () => { off("wind"); wi?.remove(); wi = null; wrun = ""; };
  LY.today.go = async () => { if (map.getSource("today")) return; const d = new Date(Date.now() - 30 * 36e5).toISOString().slice(0, 10); map.addSource("today", { type: "raster", tileSize: 256, maxzoom: 9, tiles: [`https://gibs.earthdata.nasa.gov/wmts/epsg3857/best/VIIRS_NOAA20_CorrectedReflectance_TrueColor/default/${d}/GoogleMapsCompatible_Level9/{z}/{y}/{x}.jpg`], attribution: "NASA GIBS" }); map.addLayer({ id: "today", type: "raster", source: "today", paint: { "raster-opacity": .92 } }, "border"); LY.today.ids = ["today"]; count("today", "on"); };
  LY.terrain.go = async () => { if (!map.getSource("dem")) map.addSource("dem", { type: "raster-dem", encoding: "terrarium", tileSize: 256, maxzoom: 13, tiles: ["https://s3.amazonaws.com/elevation-tiles-prod/terrarium/{z}/{x}/{y}.png"], attribution: "Heights Mapzen, AWS" }); map.setTerrain({ source: "dem", exaggeration: 1.25 }); count("terrain", "on"); };
  LY.terrain.off = () => map.setTerrain(null);
  LY.bld.go = async () => {};

  /* ---------- all the cameras of the world, region by region, and gently */
  let ages = null, camBusy = false, all = null; const queue = [];
  async function fill(r) {
    const d = await osi("cctv?region=" + r, 180000), got = d.cameras || []; if (d.pendingRegions?.includes(r) && !got.length) return false;
    await fetch("/world/cams", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ region: r, cameras: got }) }); ages[r] = 0; return got.length > 0;
  }
  async function cams() {
    if (camBusy || !on.cams || document.hidden || x.paused()) return; camBusy = true;
    try {
      ages ||= await get("/world/camage"); const z = map.getZoom(), c = map.getCenter().wrap(); let r;
      if (z > 5) r = (await osi(`regions-at?lat=${c.lat.toFixed(2)}&lng=${c.lng.toFixed(2)}&r=${Math.round(Math.min(900, 20000 / 2 ** z))}`)).find(k => !(ages[k] < 24));
      if (!r && Date.now() - (cams.t || 0) > 15000) { cams.t = Date.now(); all ||= await osi("regions"); r = all.find(k => !(ages[k] < 24 * 6)); }
      if (r) { ages[r] = 0; if (await fill(r)) load("cams"); }
    } catch (e) { console.warn("cameras:", e.message); } finally { camBusy = false; }
  }
  setInterval(cams, 4000);

  /* ---------- tool panels on the right */
  const T = $("tool"), B = $("tB"); let open_ = "";
  const rows = l => { const d = el("div", null, "rows"); d.append(...l.map(([a, b, f, c]) => { const r = el(f ? "button" : "div", null, "row"); r.append(el("span", a), el("small", b)); if (c) r.style.setProperty("--c", c); if (f) r.onclick = f; return r; })); return d; };
  const open = u => { if (web(u)) window.open(u, "_blank", "noopener"); };
  const say = t => el("p", t, "ptx");
  function panel(k, title, sub = "") { open_ = k; $("cam").hidden || $("cX").click(); $("atk").hidden = true; $("tN").textContent = title; $("tS").textContent = sub; B.replaceChildren(); if (!$("info").hidden) $("iX").click(); $("card").hidden = true; unfold(T); return B; }
  const shut = () => { T.hidden = true; open_ = ""; ruler(false); };
  $("tX").onclick = shut;
  const field1 = (ph, go, text = "Look up") => { const f = el("form", null, "ask"), i = el("input"), b = el("button", text, "bt"); i.placeholder = ph; i.setAttribute("aria-label", ph); f.append(i, b); f.onsubmit = e => { e.preventDefault(); if (i.value.trim()) go(i.value.trim()); }; f.box = i; return f; };
  const busy = (d, t = "One moment") => d.replaceChildren(say(t)), fail = d => d.replaceChildren(say("That source isn't answering right now."));
  /* anything a lookup sends back, as neat rows */
  function tree(o, skip = /timestamp|^id$|^source$|^status$|sanctions/i, deep = 0) {
    const d = el("dl", null, "kv"); for (const [k, v] of Object.entries(o || {})) {
      if (v == null || v === "" || skip.test(k) || Array.isArray(v) && !v.length) continue; let t;
      if (typeof v !== "object") t = typeof v === "boolean" ? v ? "Yes" : "No" : String(v); else if (Array.isArray(v) && typeof v[0] !== "object") t = v.slice(0, 40).join(", ") + (v.length > 40 ? ` and ${v.length - 40} more` : "");
      if (t != null) d.append(el("dt", nice(k)), el("dd", t.slice(0, 900))); else if (deep < 3) { const h = el("dt", nice(k), "wide"); d.append(h); for (const a of Array.isArray(v) ? v.slice(0, 12) : [v]) { const w = el("dd", null, "wide"); w.append(tree(a, skip, deep + 1)); if (w.firstChild.childElementCount) d.append(w); } }
    } return d;
  }
  const TOOLS = {
    async news() { const b = panel("news", "World news", "Newsrooms and public channels, newest first"); busy(b, "Reading the papers"); try { const l = await news(); if (open_ !== "news") return; const f = field1("Search the news", q => draw1(q), "Search"), box = el("div"); const draw1 = q => box.replaceChildren(rows(l.filter(a => !q || (a.title + a.summary).toLowerCase().includes(q.toLowerCase())).slice(0, 60).map(a => [a.title, [a.source_name || a.source, when(a.published)].filter(Boolean).join(", "), async () => { if (a.coords && !a.coords_default) await travel({ name: nice(a.place?.name || a.coords_anchor || "News"), sub: "", lat: spot(a)[1], lon: spot(a)[0], zoom: 5.5 }); newsInfo(a); }]))); draw1(""); b.replaceChildren(f, box); } catch { fail(b); } },
    async launches() { const b = panel("launches", "Rocket launches", "Times are yours"); busy(b); const d = await get("/world/launches").catch(() => ({ items: [] })); if (open_ !== "launches") return; if (!d.items.length) return fail(b); b.replaceChildren(rows(d.items.map(a => [a.name, `${a.exact ? left(a.t) : when(a.t).split(",")[0] + ", time open"}, ${a.place}`, async () => { layer("launches", true); await travel({ name: a.rocket || a.name, sub: a.place, lat: a.lat, lon: a.lon, zoom: 12 }); launchInfo(a); }]))); },
    async markets() {
      const b = panel("markets", "Markets", "For looking, not for advice"); busy(b); try {
        const d = await osi("markets"); if (open_ !== "markets") return; b.replaceChildren(); for (const [k, n] of [["indices", "Indices"], ["stocks", "Stocks"], ["crypto", "Crypto"], ["commodities", "Commodities"], ["oil", "Oil"], ["fx", "Currencies"]]) {
          const l = Object.values(d[k] || {}); if (!l.length) continue; b.append(el("h3", n)); for (const q of l) { const r = el("div", null, "quote"), up = q.up, s = q.spark || [], lo = Math.min(...s), hi = Math.max(...s); r.append(el("span", q.name)); r.insertAdjacentHTML("beforeend", s.length > 1 ? `<svg viewBox="0 0 60 18" width="60" height="18" aria-hidden="true"><path d="M${s.map((v, i) => (i / (s.length - 1) * 60).toFixed(1) + " " + (17 - (v - lo) / (hi - lo || 1) * 16).toFixed(1)).join("L")}" fill="none" stroke="${up ? "#53f0bd" : "#ff6a4d"}" stroke-width="1.4"/></svg>` : "<i></i>"); r.append(el("b", (+q.price).toLocaleString("en", { maximumFractionDigits: q.price < 10 ? 4 : 2 }))); const c = el("em", `${up ? "+" : ""}${(+q.change_percent).toFixed(2)}%`); c.style.color = up ? "#53f0bd" : "#ff8a70"; r.append(c); b.append(r); }
        } if (!b.childElementCount) fail(b); } catch { fail(b); }
    },
    async space() { const b = panel("space", "Space weather", "NOAA"); busy(b); try { const d = await osi("space-weather"); if (open_ !== "space") return; const k = d.kp_index; b.replaceChildren(el("div", k == null ? "–" : (+k).toFixed(1), "huge"), say(k == null ? "No reading right now." : `Kp index: ${d.storm_level}. ${k >= 7 ? "Look for northern lights tonight, even down to the middle of Europe." : k >= 5 ? "A solar storm. Northern lights over Scandinavia and Scotland." : "The sun is behaving."}`)); if (d.solar_flares?.length) b.append(el("h3", "Solar flares"), rows(d.solar_flares.map(f => ["Class " + f.class, when(f.peak || f.begin)]))); if (d.alerts?.length) b.append(el("h3", "Notices"), rows(d.alerts.slice(0, 4).map(a => [String(a.message).replace(/\s+/g, " ").slice(0, 160), when((a.issue_datetime || "").replace(" ", "T") + "Z")]))); } catch { fail(b); } },
    network(q) {
      const b = panel("network", "Network tools", "Website, IP address, AS number, CVE or MAC address"), out = el("div"); const f = field1("github.com, 1.1.1.1, CVE-2024-3094", go); b.append(f, out); if (q) { f.box.value = q; go(q); } else f.box.focus();
      async function go(v) {
        v = v.trim().replace(/^https?:\/\//i, "").replace(/[/?#].*$/, ""); const e = encodeURIComponent(v); let jobs;
        if (/^cve-\d{4}-\d+$/i.test(v)) jobs = [["Weakness", "osint/cve?cve=" + e]]; else if (/^(?:[0-9a-f]{2}[:-]){2,5}[0-9a-f]{2}$/i.test(v)) jobs = [["Maker of this device", "osint/mac?mac=" + e]]; else if (/^(?:\d{1,3}\.){3}\d{1,3}$/.test(v)) jobs = [["Where it is", "osint/ip?ip=" + e], ["Open to the internet", "osint/shodan?ip=" + e], ["Reports", "osint/threats?query=" + e], ["Network", "osint/bgp?query=" + e]];
        else if (/^(?:as)?\d+$/i.test(v)) jobs = [["Network", "osint/bgp?query=" + e]]; else if (/^[\w-]+(\.[\w-]+)+$/.test(v)) jobs = [["Registration", "osint/whois?domain=" + e], ["DNS", "osint/dns?domain=" + e], ["Certificates", "osint/certs?domain=" + e]]; else return out.replaceChildren(say("I don't recognise that. Try a website, an IP address, an AS number, a CVE or a MAC address."));
        out.replaceChildren(...jobs.map(([n, p]) => { const d = el("div"), h = el("h3", n), w = say("Looking it up"); d.append(h, w); osi(p, 40000).then(r => { const t = r?.error ? null : tree(r); w.replaceWith(t?.childElementCount ? t : say(r?.error || "Nothing found.")); if (n === "Where it is") { const g = r.geo || r.location || r, la = +(g.lat ?? g.latitude), lo = +(g.lon ?? g.lng ?? g.longitude); if (la || lo) h.after(btn("Fly there", () => travel({ name: v, sub: [g.city, g.country].filter(Boolean).join(", "), lat: la, lon: lo, zoom: 9 }))); } }).catch(() => { w.textContent = "That source isn't answering right now."; }); return d; }));
      }
    },
    link(q, r) {
      const b = panel("link", "Link checker", "Looks a link up without opening it"), out = el("div"), f = field1("Paste a link", go, "Check"); b.append(f, out); const V = { bad: ["Don't open this", "#ff6a4d"], warn: ["Be careful", "#ffa53d"], ok: ["Nothing bad known", "#53f0bd"], unknown: ["Couldn't check it", "#86b4c6"] };
      const draw2 = d => { if (d.error) return out.replaceChildren(say(d.error)); const h = el("div", V[d.verdict][0], "verdict"); h.style.color = V[d.verdict][1]; const k = el("dl", null, "kv"); for (const a of d.facts) k.append(el("dt", a[0]), el("dd", a[1])); out.replaceChildren(h, say(d.say), k); };
      async function go(v) { busy(out, "Checking"); draw2(await get("/world/link?q=" + encodeURIComponent(v)).catch(() => ({ error: "Jarvis isn't answering." }))); } if (r) { f.box.value = r.url; draw2(r); } else f.box.focus();
    },
    wiki() { const b = panel("wiki", "Wikipedia", "Look something up"), out = el("div"), f = field1("Eiffel Tower", async v => { busy(out); const w = await get("/world/wiki?q=" + encodeURIComponent(v)).catch(() => ({ error: "Wikipedia isn't answering." })); if (w.error) return out.replaceChildren(say(w.error)); out.replaceChildren(...wikiBits(w)); }); b.append(f, out); f.box.focus(); },
    directions() { const b = panel("directions", "Directions", "By car, bike or on foot"), f = el("form", null, "ask col"), a = el("input"), c = el("input"), m = el("select"), out = el("div"); a.placeholder = "From"; c.placeholder = "To"; for (const i of [a, c]) i.setAttribute("aria-label", i.placeholder); m.setAttribute("aria-label", "How"); for (const [v, t] of [["car", "Car"], ["bike", "Bike"], ["foot", "On foot"]]) { const o = el("option", t); o.value = v; m.append(o); } f.append(a, c, m, el("button", "Plot the route", "bt")); b.append(f, out); b.out = out; f.onsubmit = async e => { e.preventDefault(); busy(out, "Finding both places"); const [p, q] = await Promise.all([a, c].map(i => get("/world/geo?q=" + encodeURIComponent(i.value)).then(d => d.place).catch(() => null))); if (!p || !q) return out.replaceChildren(say(`I couldn't find ${!p ? a.value : c.value}.`)); route(p, q, m.value, out); }; a.focus(); return { a, c, m, out }; },
    measure() { panel("measure", "Measure", "Click points on the globe").append(btn("Start over", () => { pts.length = 0; ruler(true); }), el("div")); pts.length = 0; ruler(true); },
    report() { report(); },
    look() { const b = panel("look", "Vision", "How the globe looks"); b.append(rows([["Normal", "The Jarvis look", () => look("normal")], ["Night vision", "Green and grainy", () => look("night")], ["Thermal", "Hot and cold", () => look("thermal")], ["Black and white", "Spy satellite", () => look("mono")]])); },
  };
  const look = k => { $("map").dataset.look = k; sweep(); };
  function wikiBits(w) { const o = []; if (web(w.img)) { const i = el("img", null, "pic"); i.alt = w.title; i.referrerPolicy = "no-referrer"; i.src = w.img; o.push(i); } o.push(el("h3", w.title), say(w.text)); const d = el("div", null, "acts"); if (w.place) d.append(btn("Fly there", () => travel(w.place))); d.append(link("Read more", w.url)); o.push(d); return o; }

  /* directions */
  src("route"); map.addLayer({ id: "routeG", type: "line", source: "route", layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": "#5fe1ff", "line-width": 9, "line-opacity": .22, "line-blur": 5 } }, "tripL"); map.addLayer({ id: "route", type: "line", source: "route", layout: { "line-cap": "round", "line-join": "round" }, paint: { "line-color": "#dff8ff", "line-width": 2.6 } }, "tripL");
  async function route(A, C, how, out) {
    busy(out, "Plotting"); try {
      const d = await osi(`directions?from=${A.lat},${A.lon}&to=${C.lat},${C.lon}&mode=${{ car: "auto", bike: "bicycle", foot: "pedestrian" }[how] || "auto"}`, 60000); if (d.error || !d.geometry) throw 0; put("route", [{ type: "Feature", properties: {}, geometry: d.geometry }]);
      const K = d.distance / 1000, S = Math.round(d.duration / 60) * 60, h = S / 3600 | 0, st = d.steps || [];
      out.replaceChildren(el("div", `${h ? h + " h " : ""}${Math.round(S % 3600 / 60)} min`, "huge"), say(`${dist(K)}, ${A.name} to ${C.name}`), ...(st.length ? [rows(st.slice(0, 80).map(s => [s.instruction, s.distance ? dist(s.distance / 1000) : ""]))] : []), btn("Remove the line", () => { put("route", []); shut(); }), say("Routes: OpenStreetMap, Valhalla. No live traffic."));
      const g = d.geometry.coordinates.flat(d.geometry.type === "MultiLineString" ? 1 : 0), X = g.map(p => p[0]), Y = g.map(p => p[1]), w = Math.max(Math.max(...X) - Math.min(...X), (Math.max(...Y) - Math.min(...Y)) * 1.7, .004); x.stop(); move({ center: [(Math.max(...X) + Math.min(...X)) / 2, (Math.max(...Y) + Math.min(...Y)) / 2], zoom: Math.min(15, Math.log2(innerWidth * .55 / 512 * 360 / w)), pitch: 0, bearing: 0 }, 2400);
    } catch { out.replaceChildren(say("I couldn't find a route between those two.")); }
  }

  /* measure */
  const pts = []; let measuring = false; src("ruler"); map.addLayer({ id: "rulerL", type: "line", source: "ruler", filter: ["!=", ["geometry-type"], "Point"], paint: { "line-color": "#ffa53d", "line-width": 2.2, "line-dasharray": [2, 1.5] } }); map.addLayer({ id: "rulerP", type: "circle", source: "ruler", filter: ["==", ["geometry-type"], "Point"], paint: { "circle-radius": 5, "circle-color": "#02131f", "circle-stroke-color": "#ffa53d", "circle-stroke-width": 2.5 } });
  function area(p) { let s = 0; const r = Math.PI / 180; for (let i = 0; i < p.length; i++) { const a = p[i], b = p[(i + 1) % p.length]; s += (((b[0] - a[0] + 540) % 360) - 180) * r * (2 + Math.sin(a[1] * r) + Math.sin(b[1] * r)); } return Math.abs(s * 6371 ** 2 / 2); }
  function ruler(v) {
    measuring = v; map.getCanvas().classList.toggle("cross", v); if (!v) pts.length = 0; const f = pts.map(p => PT(p[0], p[1], {})); if (pts.length > 1) f.push({ type: "Feature", properties: {}, geometry: { type: "LineString", coordinates: pts.slice(1).reduce((o, p, i) => [...o, ...x.great(pts[i], p)], []) } }); put("ruler", f);
    if (v && open_ === "measure") { const d = B.lastChild; let s = 0; for (let i = 1; i < pts.length; i++) s += km(pts[i - 1], pts[i]); d.replaceChildren(el("div", pts.length > 1 ? s < 1 ? Math.round(s * 1000) + " m" : many(+s.toFixed(s < 100 ? 2 : 0)) + " km" : "–", "huge"), say(pts.length > 2 ? `Area inside: ${(a => a < 1 ? many(Math.round(a * 1e6)) + " m²" : many(+a.toFixed(a < 100 ? 2 : 0)) + " km²")(area(pts))}` : "Two points for a distance, three or more for an area too.")); }
  }
  x.before.push(e => { if (!measuring) return false; pts.push(e.lngLat.wrap().toArray()); ruler(true); return true; });

  /* what is here: country, leader, Wikipedia, air, and the last satellite photo */
  async function report(at, name) {
    const c = at || map.getCenter().wrap().toArray(), b = panel("report", "What's here", `${c[1].toFixed(3)}, ${c[0].toFixed(3)}`); busy(b, "Opening the file");
    try {
      const d = await osi(`region-dossier?lat=${c[1]}&lng=${c[0]}`, 45000); let w = d.wikipedia; if (name) { const v = await get("/world/wiki?q=" + encodeURIComponent(name)).catch(() => 0); if (v?.text) w = { extract: v.text, image: v.img }; } if (open_ !== "report") return; const L = d.location || {}, C = d.country || {}; b.replaceChildren(); $("tN").textContent = name || L.city || L.country || "Open water"; $("tS").textContent = name ? L.country !== name ? L.country || "" : "" : [L.state, L.country].filter(v => v && v !== L.city).join(", ");
      const im = w?.thumbnail?.source || w?.thumbnail || w?.image; if (web(im)) { const i = el("img", null, "pic"); i.alt = L.city || ""; i.referrerPolicy = "no-referrer"; i.src = im; b.append(i); } if (w?.extract) b.append(say(w.extract.length > 420 ? w.extract.slice(0, 417).replace(/\s\S*$/, "") + "..." : w.extract)); if (!L.country) b.append(say("No town or country here. Just fish."));
      if (d.country) { b.append(el("h3", L.country), tree({ ...(d.head_of_state ? { [d.head_of_state.position || "Leader"]: d.head_of_state.name } : {}), ...C }, /timestamp|^id$|flag|code|cca|cioc|^name$|coat|maps|source|lat|lng/i)); }
      const [wx, sn] = [el("div"), el("div")]; b.append(wx, sn);
      get(`/world/weather?lat=${c[1]}&lon=${c[0]}`).then(v => { if (v.current) wx.append(el("h3", "Weather now"), tree({ temperature: Math.round(v.current.temperature_2m) + " °C", wind: Math.round(v.current.wind_speed_10m) + " km/h" })); }).catch(() => {});
      osi(`sentinel?lat=${c[1]}&lng=${c[0]}&radius=0.2`, 40000).then(v => { const l = (v.scenes || []).filter(s => web(s.thumbnail)).slice(0, 6); if (!l.length || open_ !== "report") return; const g = el("div", null, "shots"); for (const s of l) { const a = el("a"), i = el("img"); a.href = s.thumbnail; a.target = "_blank"; a.rel = "noopener noreferrer"; i.alt = "Satellite photo " + when(s.datetime); i.loading = "lazy"; i.onerror = () => a.remove(); i.src = s.thumbnail; a.append(i, el("small", when(s.datetime).split(",")[0] + (s.cloud_cover != null ? `, ${Math.round(s.cloud_cover)}% cloud` : ""))); g.append(a); } sn.append(el("h3", "Latest satellite photos"), g); }).catch(() => {});
    } catch { fail(b); }
  }
  map.on("contextmenu", e => { if (!measuring) report(e.lngLat.wrap().toArray()); });

  const NAMES = [["news", "World news"], ["wiki", "Wikipedia"], ["report", "What's here"], ["directions", "Directions"], ["measure", "Measure"], ["launches", "Rocket launches"], ["space", "Space weather"], ["markets", "Markets"], ["link", "Link checker"], ["network", "Network tools"], ["look", "Vision"]];
  $("tools").append(...NAMES.map(([k, n]) => { const b = el("button", null, "ly"); b.style.setProperty("--c", "#5fe1ff"); b.append(el("i"), el("span", n), el("span", "")); b.onclick = () => open_ === k ? shut() : TOOLS[k](); return b; }));
  return {
    shut, tool: async c => { if (c.place) travel(c.place); await TOOLS[c.tool]?.(c.q, c.result); }, look: c => look(c.look),
    card: c => { const k = $("card"); shut(); if (!$("info").hidden) $("iX").click(); k.replaceChildren(el("small", c.card.src), ...wikiBits(c.card)); unfold(k); const b = el("button", "✕", "x"); b.setAttribute("aria-label", "Close"); b.onclick = () => k.hidden = true; k.prepend(b); },
    directions: c => { const f = TOOLS.directions(); f.a.value = c.a.name; f.c.value = c.b.name; f.m.value = { bike: "bike", foot: "foot" }[c.how] || "car"; route(c.a, c.b, f.m.value, f.out); },
    report: async c => { if (c.place) await travel(c.place); report(c.place ? [c.place.lon, c.place.lat] : null, c.place?.name); }, isOpen: () => !T.hidden,
  };
}
