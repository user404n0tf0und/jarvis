import { inflateSync } from "fflate"; import { sha1, md5 } from "@noble/hashes/legacy.js"; import { sha256 } from "@noble/hashes/sha2.js"; import { Buffer } from "buffer";
const A = { sha1, md5, sha256 };
export const createHash = n => { const p = []; const h = { update: d => (p.push(typeof d === "string" ? Buffer.from(d) : Buffer.from(d.buffer ?? d, d.byteOffset, d.byteLength)), h), digest: e => { const b = Buffer.from(A[n](Uint8Array.from(Buffer.concat(p)))); return e === "base64url" ? b.toString("base64").replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "") : e ? b.toString(e) : b; } }; return h; };
export const inflateRawSync = b => Buffer.from(inflateSync(new Uint8Array(b)));
const no = () => { throw new Error("not in JARVIS"); };
const files = new Map();
export const existsSync = p => files.has(p), readFileSync = p => files.has(p) ? files.get(p) : no(), writeFileSync = (p, d) => { files.set(p, d); }, mkdirSync = () => {}, mkdtempSync = no, rmSync = () => {}, tmpdir = () => "", join = (...a) => a.join("/"), dirname = p => p,  lookup = async () => [], isIP = s => /^\d+\.\d+\.\d+\.\d+$/.test(s) ? 4 : s.includes(":") ? 6 : 0;
export const readFile = no, writeFile = async () => {}, mkdir = async () => {}, rename = async () => {}, promises = { readFile: async () => { throw 0; }, writeFile: async () => {}, mkdir: async () => {} };
/* get(url, options, callback) as Node has it, on top of fetch */
export function get(url, opts, cb, auto = true) {
  if (typeof opts === "function") { cb = opts; opts = {}; } const on = {}, req = { on: (e, f) => (on[e] = f, req), once: (e, f) => (on[e] = f, req), setTimeout: () => req, write: d => { sent.push(Buffer.from(d)); return true; }, end: d => { if (d) sent.push(Buffer.from(d)); go(); return req; }, destroy: e => { gone = true; if (e) on.error?.(e); return req; } }; let gone = false, begun = false; const sent = [];
  const go = () => { if (begun) return; begun = true; fetch(String(url), { method: opts.method || "GET", headers: opts.headers || {}, body: sent.length ? Buffer.concat(sent) : undefined, signal: AbortSignal.timeout(opts.timeout || 20000) }).then(async r => {
    const body = Buffer.from(await r.arrayBuffer()); if (gone) return; const ev = {}, res = { statusCode: r.status, headers: Object.fromEntries(r.headers), resume() {}, setEncoding() {}, on: (e, f) => (ev[e] = f, res), destroy() {} };
    cb?.(res); on.response?.(res); queueMicrotask(() => { ev.data?.(body); ev.end?.(); ev.close?.(); });
  }).catch(e => on.error?.(e)); };
  if (auto) go(); return req;
}
export const request = (u, o, cb) => get(u, o, cb, false);
export default { createHash, inflateRawSync, existsSync, readFileSync, writeFileSync, mkdirSync, request, get, isIP, promises, randomUUID: () => globalThis.crypto.randomUUID() };
