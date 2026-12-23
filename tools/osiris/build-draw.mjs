import esbuild from "esbuild"; import path from "path"; import fs from "fs"; const root = path.resolve(".");
const plug = { name: "jarvis", setup(b) {
  b.onResolve({ filter: /^maplibre-gl$/ }, () => ({ path: "/world/lib/maplibre-gl.mjs", external: true }));
  b.onResolve({ filter: /^@\// }, a => { const p = path.join(root, "src", a.path.slice(2)); return { path: [p, p + ".ts", p + ".tsx"].find(x => fs.existsSync(x) && fs.statSync(x).isFile()) }; });
  b.onLoad({ filter: /(wind-gl-layer|live-clouds-client)\.ts$/ }, a => ({ loader: "ts", contents: fs.readFileSync(a.path, "utf8").replace(/new Worker\(new URL\('\.\/(\S+)\.worker\.ts', import\.meta\.url\), \{ type: 'module' \}\)/g, (_, n) => `new Worker("/world/lib/osiris-${n.includes("wind") ? "wind" : "clouds"}.js")`) }));
} };
const o = { bundle: true, platform: "browser", target: "chrome120", minify: true, logLevel: "error", plugins: [plug] };
await esbuild.build({ ...o, entryPoints: ["draw.js"], format: "esm", outfile: "osiris-draw.mjs" });
await esbuild.build({ ...o, entryPoints: ["src/lib/wind-streamlines.worker.ts"], format: "iife", outfile: "osiris-wind.js" });
await esbuild.build({ ...o, entryPoints: ["src/lib/live-clouds.worker.ts"], format: "iife", outfile: "osiris-clouds.js" });
