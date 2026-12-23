/* The Search screen. Backend: jarvis/search.py. Passwords and files are read here and never leave this page as they are. */
import { $, post, el } from "/app/lib/hud.js";
const hex = b => [...new Uint8Array(b)].map(x => x.toString(16).padStart(2, "0")).join("");
const COL = { bad: "#ff6a4d", warn: "#ffa53d", ok: "#53f0bd", unknown: "#86b4c6" };

export function searchScreen({ toast, fly }) {
  const out = $("sO"), box = $("sB"), ask = d => post("/app/search", d), err = e => toast({ title: e.message || String(e) }, 6000);
  const btn = (t, f, c = "") => {
    const b = el("button", t, "bt " + c); b.type = "button";
    b.onclick = async () => { b.disabled = true; try { await f(); } catch (e) { err(e); } finally { b.disabled = false; } };
    return b;
  };
  const p = (t, c = "dim") => el("p", t, c), said = r => r?.text && toast({ title: r.text }, 9000);
  const pan = (t, ...x) => { const d = el("div", null, "pn"); d.append(el("h2", t), ...x); return d; };
  const row = (...x) => { const d = el("div", null, "btns"); d.append(...x); return d; };
  const kv = f => { const d = el("dl", null, "skv"); for (const [a, b] of f) if (b) d.append(el("dt", a), el("dd", b)); return d; };
  const verdict = (v, t) => { const h = el("div", t, "sv"); h.style.color = COL[v]; return h; };
  const busy = t => out.replaceChildren(p(t));
  let mode = "all", run = 0;
  const M = {
    all: ["Everything", "Search anything, or paste a link", "Files on this PC, Wikipedia, GitHub, papers, books and the web."],
    picture: ["Picture", "Paste the address of a picture", "Or drop a picture anywhere on this screen, or paste one with Ctrl+V. It finds the same picture elsewhere. It doesn't search for faces."],
    file: ["File check", "", "Drop a file here. Only its fingerprint goes to VirusTotal, the file stays on this PC."],
    name: ["Username", "A name you want", "Says free or taken, so you can claim your own name."],
    pass: ["Password leak", "A password", "Checks if a password is in known leaks. The password never leaves this page: only 5 of the 40 characters of its hash go out."],
  };
  for (const [k, [n]] of Object.entries(M)) { const b = el("button", n, "bt"); b.type = "button"; b.dataset.k = k; b.onclick = () => set(k); $("sT").append(b); }
  function set(k, keep) {
    mode = k; run++; const i = $("sQ");
    for (const b of $("sT").children) b.setAttribute("aria-pressed", b.dataset.k === k);
    if (!keep) { i.value = ""; out.replaceChildren(); }
    i.type = k === "pass" ? "password" : "text"; i.autocomplete = k === "pass" ? "new-password" : "off";
    i.placeholder = M[k][1]; i.setAttribute("aria-label", M[k][1] || "Search");
    i.hidden = $("sG").hidden = k === "file"; $("sF").hidden = k !== "file" && k !== "picture"; $("sF").textContent = k === "file" ? "Choose a file" : "Choose a picture";
    $("sH").textContent = M[k][2]; if (!i.hidden) i.focus();
  }
  $("sF").onclick = () => { $("sI").accept = mode === "picture" ? "image/*" : ""; $("sI").value = ""; $("sI").click(); };
  $("sI").onchange = e => e.target.files[0] && take(e.target.files[0]);
  $("sW").onsubmit = async e => {
    e.preventDefault(); const q = $("sQ").value; if (!q.trim()) return;
    try { await ({ all, picture: byUrl, name, pass }[mode])(mode === "pass" ? q : q.trim()); } catch (x) { out.replaceChildren(p(x.message || String(x))); }
  };

  /* ---------- pictures */
  const twice = o => row(btn("TinEye", async () => said(await ask({ do: "reverse", site: "tineye", ...o })), "go"), btn("Google", async () => said(await ask({ do: "reverse", site: "lens", ...o }))));
  async function picture(f) {
    set("picture"); const me = run; busy("Looking at the picture");
    const r = await fetch("/app/search-image?name=" + encodeURIComponent(f.name || "picture"), { method: "POST", headers: { "Content-Type": "application/octet-stream" }, body: f }), d = await r.json();
    if (me !== run) return; if (d.error) return void out.replaceChildren(p(d.error));
    const id = d.id, im = el("img", null, "spic"), ans = el("div"); im.alt = "Your picture"; im.src = URL.createObjectURL(f); im.onload = () => URL.revokeObjectURL(im.src);
    const look = k => async () => {
      ans.replaceChildren(p("Thinking")); let a; try { a = await ask({ do: k, id }); } catch (e) { ans.replaceChildren(p(e.message)); return; }
      const t = k === "where" ? a.place : a.name; ans.replaceChildren(el("h3", t || "Not sure"), p(a.text, "")); if (t) ans.append(p(`How sure: ${a.sure || "low"}. It can be wrong.`));
      const b = row(); if (a.point) b.append(btn("Fly to this place", () => fly(a.point))); if (a.search) b.append(btn("Look it up", () => { $("sQ").value = a.search; set("all", true); return all(a.search); })); ans.append(b);
    };
    const hid = el("div"), b = row(btn("Save a clean copy", async () => said(await ask({ do: "strip", id })))); hid.append(kv(d.facts));
    if (d.gps) { hid.append(verdict("warn", "This picture gives away where it was taken")); b.append(btn("Show on the globe", () => fly({ name: "Taken here", sub: "", lat: d.gps.lat, lon: d.gps.lon, zoom: 14 }))); }
    hid.append(p(d.hidden ? "Everyone you send the original to can read this too." : "Nothing personal hidden in it."), b);
    const g = el("div", null, "scols"), side = el("div");
    side.append(pan("Where else is it?", p("Finds copies of this picture. The site gets the picture."), twice({ id })), pan("Ask about it", p("The picture goes to Google Gemini. It won't name people."), row(btn("What is this?", look("what")), btn("Where is this?", look("where"))), ans), pan("Hidden in the file", hid));
    g.append(im, side); out.replaceChildren(g);
  }
  function byUrl(u) { if (!/^https?:\/\//i.test(u)) throw new Error("That's not the address of a picture. Dropping the picture works too."); out.replaceChildren(pan("Where else is it?", twice({ url: u }))); }

  /* ---------- files */
  async function file(f) {
    set("file"); const me = run; if (f.size > 1.5e9) return void out.replaceChildren(p("That file is too big to check here. 1.5 GB is the limit."));
    busy("Taking the fingerprint of " + f.name); const sha256 = hex(await crypto.subtle.digest("SHA-256", await f.arrayBuffer())); if (me !== run) return; busy("Asking the virus scanners");
    let x; try { const d = await ask({ do: "file", sha256 }); x = [verdict(d.verdict, { bad: "Dangerous", warn: "Be careful", ok: "Looks clean", unknown: "Unknown file" }[d.verdict]), p(d.text, ""), kv([...d.facts, ["Fingerprint", sha256]])]; } catch (e) { x = [p(e.message, ""), kv([["Fingerprint", sha256]])]; }
    if (me === run) out.replaceChildren(pan(f.name, ...x));
  }
  const take = f => (mode !== "file" && /^image\//.test(f.type) ? picture(f) : file(f)).catch(err);

  /* ---------- names and passwords */
  const W = { free: ["Free", "ok"], taken: ["Taken", "bad"], unknown: ["No answer", "unknown"], "not allowed": ["Not allowed there", "unknown"] };
  async function name(q) {
    const me = ++run; busy("Asking around"); const d = await ask({ do: "username", name: q }); if (me !== run) return; const g = el("div", null, "sgrid");
    for (const [k, v] of d.rows) { const c = el("div", null, "scell"), s = el("b", W[v][0]); s.style.color = COL[W[v][1]]; c.append(el("span", k), s); g.append(c); }
    out.replaceChildren(pan(d.name, p(`Free on ${d.rows.filter(r => r[1] === "free").length} of ${d.rows.length}. Some sites also block names that look free here.`), g));
  }
  async function pass(q) {
    const me = ++run; $("sQ").value = ""; busy("Checking"); const h = hex(await crypto.subtle.digest("SHA-1", new TextEncoder().encode(q))).toUpperCase(), d = await ask({ do: "leaked", prefix: h.slice(0, 5) }); if (me !== run) return;
    const n = +(d.rows.map(r => r.split(":")).find(r => r[0] === h.slice(5))?.[1] || 0);
    out.replaceChildren(pan("Result", verdict(n ? "bad" : "ok", n ? `Leaked ${n.toLocaleString("en")} times` : "Not in any known leak"), p(n ? "Change it everywhere you use it. People who break into accounts try these first." : "Good. Still use a different one for every site.", "")));
  }

  /* ---------- everything */
  function hit(x) {
    const c = el("button", null, "srow"), t = el("span"); c.type = "button"; if (/^https:/.test(x.img || "")) { const i = el("img"); i.alt = ""; i.referrerPolicy = "no-referrer"; i.src = x.img; c.append(i); }
    t.append(el("b", x.t), el("small", x.s)); c.append(t); c.onclick = () => ask(x.file != null ? { do: "show", file: x.file } : { do: "go", url: x.u }).catch(err); return c;
  }
  async function all(q) {
    const me = ++run, isLink = /^(?:https?:\/\/)?(?:[\w-]+\.)+[a-z]{2,}(?:[/?#]\S*)?$/i.test(q), g = el("div", null, "scards"), st = p("Searching"); let left = 0, any = 0;
    out.replaceChildren(row(...[["web", "Google"], ["youtube", "YouTube"], ["images", "Images"], ["maps", "Maps"]].map(([k, n]) => btn(n, () => ask({ do: "go", on: k, q })))));
    if (isLink) { const w = p("Checking"), d = pan("Is it safe?", w); out.append(d); ask({ do: "link", q }).then(r => w.replaceWith(...(r.error ? [p(r.error)] : [verdict(r.verdict, { bad: "Don't open this", warn: "Be careful", ok: "Nothing bad known", unknown: "Couldn't check it" }[r.verdict]), p(r.say, ""), kv(r.facts)]))).catch(() => { w.textContent = "Couldn't check it."; }); }
    out.append(g, st);
    for (const [k, n] of isLink ? [["old", "Old versions of this site"]] : [["mine", "On this PC"], ["wiki", "Wikipedia"], ["github", "GitHub"], ["answers", "Stack Overflow"], ["papers", "Papers"], ["books", "Books"]]) {
      left++; const d = pan(n); d.hidden = true; g.append(d);
      ask({ do: "all", in: k, q }).then(r => { if (me !== run || !r.rows.length) return; any++; d.hidden = false; for (const x of r.rows) { d.append(hit(x)); if (x.place) d.append(btn("Show on the globe", () => fly(x.place))); } }).catch(() => {}).finally(() => { if (!--left && me === run) st.textContent = any ? "" : "Nothing found here. Try one of the buttons above."; });
    }
  }

  /* ---------- drop and paste */
  const live = () => $("search").classList.contains("on");
  addEventListener("dragover", e => { if (live()) { e.preventDefault(); box.classList.add("drop"); } });
  addEventListener("dragleave", e => { if (!e.relatedTarget) box.classList.remove("drop"); });
  addEventListener("drop", e => { if (!live()) return; e.preventDefault(); box.classList.remove("drop"); const f = e.dataTransfer.files[0]; if (f) take(f); });
  addEventListener("paste", e => { if (!live()) return; const f = [...e.clipboardData.files].find(x => x.type.startsWith("image/")); if (f) { e.preventDefault(); picture(f).catch(err); } });
  set("all");
  return { ask: d => { set(M[d.mode] ? d.mode : "all"); if (d.q) { $("sQ").value = d.q; $("sW").requestSubmit(); } }, focus: () => $("sQ").focus() };
}
