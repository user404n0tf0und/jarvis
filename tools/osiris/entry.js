/* The data side of OSIRIS (MIT, simplifaisoul), running inside JARVIS. Requests go out through JARVIS, answers come back as the same JSON. */
import "./env.js";
import { loadPlaces } from "./shim/places.js";
import { regionsAt, ALL } from "@/app/api/cctv/route";
ROUTES_IMPORT
const ROUTES = { ROUTES_MAP };
async function call(path) {
  const u = new URL(path, "http://osiris.local"), f = ROUTES[u.pathname.replace(/^\/api\//, "")]; if (!f) throw new Error("unknown " + path);
  if (/region-dossier|conflicts|news|flight/.test(path)) await loadPlaces();
  if (u.pathname === "/api/regions") return ALL();
  const { NextRequest } = await import("./shim/next.js"), r = await f(new NextRequest(u.href)); const t = r.headers.get("content-type") || "";
  if (t.includes("json")) return r.json(); return t.startsWith("text/") ? r.text() : r.arrayBuffer();
}
const own = { regions: () => new Response(JSON.stringify(ALL()), { headers: { "content-type": "application/json" } }), "regions-at": q => { const p = new URL(q.url).searchParams; return new Response(JSON.stringify(regionsAt(+p.get("lat"), +p.get("lng"), +p.get("r"))), { headers: { "content-type": "application/json" } }); } };
Object.assign(ROUTES, own);
const running = new Map();
function serve(port) { port.onmessage = async e => { const { id, path } = e.data || {}; if (!path) return; let p = running.get(path); if (!p) { p = call(path); running.set(path, p); p.catch(() => {}).finally(() => running.delete(path)); } try { port.postMessage({ id, ok: await p }); } catch (x) { port.postMessage({ id, error: String(x?.message || x).slice(0, 200) }); } }; port.start?.(); }
if (typeof SharedWorkerGlobalScope !== "undefined" && self instanceof SharedWorkerGlobalScope) self.onconnect = e => serve(e.ports[0]); else serve(self);
self.osiris = call;
