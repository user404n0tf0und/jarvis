export const OSIRIS_UA = "";
async function request(url, { timeoutMs = 20000, headers = {} } = {}) { const r = await fetch(url, { headers: { Accept: "application/json", ...headers }, signal: AbortSignal.timeout(timeoutMs) }); if (r.status >= 400) throw new Error("HTTP " + r.status); return r; }
export const httpText = async (u, o) => (await request(u, o)).text();
export const httpJson = async (u, o) => (await request(u, o)).json();
export async function httpConditional(u, { etag, lastModified, ...o } = {}) { const r = await request(u, { ...o, headers: { ...o.headers, ...(etag && { "If-None-Match": etag }), ...(lastModified && { "If-Modified-Since": lastModified }) } }), n = { etag: r.headers.get("etag") || etag, lastModified: r.headers.get("last-modified") || lastModified }; return r.status === 304 ? { changed: false, body: null, ...n } : { changed: true, body: await r.text(), ...n }; }
export const optional = async p => { try { return await p; } catch { return null; } };
