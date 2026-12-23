import { Buffer } from "buffer"; globalThis.Buffer = Buffer; globalThis.process ??= { env: {}, cwd: () => "/", platform: "browser", nextTick: f => queueMicrotask(f), on() {} }; globalThis.global ??= globalThis;
const real = globalThis.fetch.bind(globalThis); globalThis.realFetch = real; let open = 0; const line = []; const next = () => { open--; line.shift()?.(); };
const b64 = async b => { const u = new Uint8Array(await new Response(b).arrayBuffer()); let s = ""; for (let i = 0; i < u.length; i += 8192) s += String.fromCharCode(...u.subarray(i, i + 8192)); return btoa(s); };
globalThis.fetch = async (u, i = {}) => {
  if (u instanceof Request) { i = { method: u.method, headers: u.headers, signal: u.signal, ...i }; u = u.url; } u = String(u); if (!/^https?:/.test(u)) return real(u, i);
  const h = Object.fromEntries(new Headers(i.headers || {})); for (const k of ["user-agent", "x-forwarded-for", "x-real-ip", "host", "accept-encoding"]) delete h[k];
  while (open >= 24) await new Promise(r => line.push(r)); open++;
  try { const r = await real("/world/net", { method: "POST", signal: i.signal, headers: { "Content-Type": "application/json" }, body: JSON.stringify({ u, m: i.method || "GET", h, b: i.body == null ? null : await b64(i.body), r: i.redirect || "follow" }) });
    const st = +r.headers.get("X-Status"); if (!st) throw new TypeError(r.headers.get("X-Error") || "fetch failed"); const res = new Response([101, 204, 205, 304].includes(st) ? null : r.body, { status: st < 200 ? 200 : st, headers: JSON.parse(decodeURIComponent(r.headers.get("X-Headers") || "%7B%7D")) }); Object.defineProperty(res, "url", { value: decodeURIComponent(r.headers.get("X-Url") || "") || u }); return res;
  } finally { next(); }
};
