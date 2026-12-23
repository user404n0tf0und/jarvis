// OSIRIS makes up home addresses and browser names here to get around limits. JARVIS asks under his own name instead.
export const stealthHeaders = (h = {}) => ({ "Accept-Language": "en-US,en;q=0.9", ...h });
export const stealthFetch = (u, i) => fetch(u, i);
