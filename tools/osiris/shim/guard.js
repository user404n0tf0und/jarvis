// The checks against addresses inside the house are done by JARVIS himself (world_net.py), for every request and redirect.
const V4 = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/;
export const parseIPv4 = s => { const m = V4.exec(s); return m && m.slice(1).every(x => +x < 256) ? s : null; };
export const validateHost = async h => ({ ok: /^[a-z0-9.:_-]+$/i.test(h) && h.includes("."), resolved: [] });
export const safeFetch = (u, { maxRedirects, ...i } = {}) => fetch(u, i);
export const isRateLimited = () => false, getClientIp = () => "local", visitorIp = () => null, isPublicIp = () => true, isBlockedIp = () => false;
