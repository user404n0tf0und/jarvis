# The OSIRIS data code

`jarvis/ui/world/lib/osiris-*.js` is made here from [OSIRIS](https://github.com/simplifaisoul/osiris) (MIT, see `jarvis/ui/world/LICENSE-osiris.txt`). OSIRIS is a website with its own server. These scripts take the part that collects data, and make it run inside JARVIS.

- `entry.js` picks the feeds. `env.js` sends every request through JARVIS (`/world/net` in `jarvis/more.py`).
- `shim/` replaces server-only parts. OSIRIS pretends to be other visitors for some sites. JARVIS does not: he says who he is.
- `build.mjs` makes `osiris-core.js`. `build-draw.mjs` makes the wind and cloud drawing.

To rebuild: put the `src` folder of OSIRIS next to these files, then

    npm install esbuild satellite.js@7 rss-parser buffer fflate @noble/hashes
    node build.mjs && node build-draw.mjs
