"""Languages the build team can work in: what to write, how to install, how to test, how to show the result."""
import functools
import os
import re
import shutil
import socket
import subprocess
import tempfile
import threading
import time
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

NOWIN = 0x08000000

LANGS = {
    "python": {
        "label": "Python", "entry": "main.py", "max_files": 3, "fence": "python",
        "brief": "Python 3. Entry point main.py (python main.py). Prefer pygame-ce (import pygame) for games, otherwise "
                 "the standard library. Put needed packages in requirements.txt.",
    },
    "web": {
        "label": "Web", "entry": "index.html", "max_files": 1, "fence": "",
        "brief": "A static web app in ONE file: index.html with all CSS in a <style> tag and all JavaScript in a "
                 "<script> tag at the end of <body> (plain modern JavaScript, no build step, no npm, no external "
                 "CDNs, everything local). Use a clear structure: header, main sections, footer. Make it look "
                 "polished: a cohesive colour palette, smooth CSS transitions and keyframe animations, "
                 "requestAnimationFrame for game loops, canvas for games, responsive layout, hover and press states, "
                 "a start screen for games, localStorage for things like high scores, generous spacing, a max-width "
                 "content column and good typography (system-ui font stack). No console errors. No image files: "
                 "draw visuals with CSS, gradients, inline SVG or emoji. Use the same product name everywhere.",
    },
    "node": {
        "label": "Node.js", "entry": "index.js", "max_files": 3, "fence": "javascript",
        "brief": "Node.js. Entry point index.js (node index.js), CommonJS or ES modules with a package.json. "
                 "Only use npm packages when really needed and list them in package.json dependencies.",
    },
    "csharp": {
        "label": "C#", "entry": "Program.cs", "max_files": 3, "fence": "csharp",
        "brief": "C# (.NET 8 or newer) console app: an App.csproj (OutputType Exe, TargetFramework net8.0, "
                 "ImplicitUsings and Nullable enabled) plus Program.cs and other .cs files. Runs with 'dotnet run'. "
                 "No NuGet packages unless really needed.",
    },
    "java": {
        "label": "Java", "entry": "Main.java", "max_files": 3, "fence": "java",
        "brief": "Java 17+, no build tool: Main.java with a public class Main and main(), other classes in their own "
                 ".java files in the same folder, default package. Swing is fine for a GUI. Compiles with "
                 "'javac *.java' and runs with 'java Main'.",
    },
}

WORDS = [
    ("web", r"\b(website|web ?app|webpagina|web gui|html|css|localhost|browser|in de browser|webversie|web versie|"
            r"site|javascript game|js game)\b"),
    ("node", r"\b(node(\.?js)?|express|discord bot|npm)\b"),
    ("csharp", r"(c#|c sharp|csharp|\.net|dotnet)"),
    ("java", r"\bjava\b(?!script)"),
    ("python", r"\b(python|pygame|py)\b"),
]


def detect(text: str, default="python"):
    t = (text or "").lower()
    for lang, rx in WORDS:
        if re.search(rx, t):
            return lang
    if re.search(r"\b(mooie (gui|ui|interface)|animaties|animations)\b", t):
        return "web"
    return default


def detect_project(folder: Path):
    f = {p.name.lower() for p in folder.iterdir()} if folder.exists() else set()
    if "index.html" in f:
        return "web"
    if "package.json" in f or "index.js" in f:
        return "node"
    if any(n.endswith(".csproj") for n in f):
        return "csharp"
    if "main.java" in f:
        return "java"
    return "python"


# ------------------------------------------------------------------ toolchains
def _find(*cands):
    for c in cands:
        if not c:
            continue
        p = shutil.which(c) if not os.path.isabs(c) else (c if os.path.exists(c) else None)
        if p:
            return p
    return None


def tool(name):
    if name == "dotnet":
        return _find("dotnet", r"C:\Program Files\dotnet\dotnet.exe")
    if name == "node":
        return _find("node", r"C:\Program Files\nodejs\node.exe")
    if name == "npm":
        return _find("npm.cmd", "npm", r"C:\Program Files\nodejs\npm.cmd")
    if name in ("java", "javac"):
        p = _find(name)
        if p:
            return p
        base = Path(r"C:\Program Files\Eclipse Adoptium")
        if base.exists():
            for jdk in sorted(base.iterdir(), reverse=True):
                exe = jdk / "bin" / f"{name}.exe"
                if exe.exists():
                    return str(exe)
        return None
    if name == "browser":
        import web
        return web.brave() or _find("chrome", r"C:\Program Files\Google\Chrome\Application\chrome.exe",
                                    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
    return _find(name)


def missing_tool(lang):
    need = {"node": "node", "csharp": "dotnet", "java": "javac", "web": "browser"}.get(lang)
    if need and not tool(need):
        return {"node": "Node.js (nodejs.org)", "dotnet": ".NET SDK", "javac": "a Java JDK",
                "browser": "a browser"}[need]
    return None


# ------------------------------------------------------------------ running things
def _run(args, cwd, seconds, env=None):
    """(state, output): state is 'ok' (exit 0), 'alive' (still running at the time limit) or 'fail'."""
    try:
        p = subprocess.Popen(args, cwd=cwd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL,
                             text=True, encoding="utf-8", errors="replace", env=env, creationflags=NOWIN)
    except Exception as e:
        return "fail", f"could not start {args[0]}: {e}"
    try:
        out, _ = p.communicate(timeout=seconds)
    except subprocess.TimeoutExpired:
        p.kill()
        out, _ = p.communicate()
        return ("fail" if "Traceback" in (out or "") or "Exception in thread" in (out or "") else "alive"), out or ""
    return ("ok" if p.returncode == 0 else "fail"), out or ""


def _tail(out, n=40):
    return "\n".join((out or "").strip().splitlines()[-n:])


# small static server so web apps run on http://localhost (needed for modules, fetch, localStorage)
_servers = {}


def serve(folder: Path) -> str:
    key = str(folder)
    if key in _servers:
        return _servers[key]
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()

    class Quiet(SimpleHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            # test mode: serve index.html with a small checker that writes its findings into the page
            if "jarvis_test=1" in self.path and self.path.split("?")[0] in ("/", "/index.html"):
                try:
                    page = (folder / "index.html").read_text(encoding="utf-8", errors="replace")
                except OSError:
                    return super().do_GET()
                page = page.replace("<head>", "<head><script>" + QA_HEAD + "</script>", 1)
                page = page.replace("</body>", "<script>" + QA_TAIL + "</script></body>", 1) if "</body>" in page \
                    else page + "<script>" + QA_TAIL + "</script>"
                body = page.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
                return
            return super().do_GET()

        def end_headers(self):
            self.send_header("Cache-Control", "no-store")
            super().end_headers()

    srv = ThreadingHTTPServer(("127.0.0.1", port), functools.partial(Quiet, directory=str(folder)))
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://localhost:{port}/"
    _servers[key] = url
    return url


QA_HEAD = "window.__jerr=[];addEventListener('error',function(e){window.__jerr.push((e.message||'resource failed')+' '+((e.target&&(e.target.src||e.target.href))||e.filename||''))},true);"
QA_TAIL = r"""
setTimeout(function(){
  var p=[];
  document.querySelectorAll('link[rel=stylesheet]').forEach(function(l){
    var ok=false; try{ ok = l.sheet && l.sheet.cssRules.length>0 }catch(e){ ok=true }
    if(!ok) p.push('stylesheet '+l.getAttribute('href')+' did not load or has no valid rules');
  });
  document.querySelectorAll('img').forEach(function(i){ if(!i.complete||i.naturalWidth===0) p.push('image missing: '+i.getAttribute('src')); });
  var b=getComputedStyle(document.body);
  if(/times/i.test(b.fontFamily) && b.margin==='8px') p.push('page looks unstyled (default browser font and margins)');
  if(document.documentElement.scrollWidth>innerWidth+8) p.push('horizontal overflow: page is wider than the window');
  if(document.body.innerText.trim().length<5 && !document.querySelector('canvas')) p.push('page is empty');
  (window.__jerr||[]).forEach(function(e){ p.push('error: '+e) });
  var pre=document.createElement('pre'); pre.id='__jarvis_qa'; pre.textContent=JSON.stringify(p); document.body.appendChild(pre);
}, 1500);
"""


def static_web_check(folder: Path):
    """Checks that need no browser: stray markdown fences, files that index.html refers to but don't exist."""
    probs = []
    for p in list(folder.glob("*.html")) + list(folder.glob("*.css")) + list(folder.glob("*.js")):
        t = p.read_text(encoding="utf-8", errors="ignore")
        if "```" in t:
            probs.append(f"{p.name} contains a markdown code fence (```) - the file must be pure {p.suffix[1:]}")
    idx = folder / "index.html"
    if idx.exists():
        h = idx.read_text(encoding="utf-8", errors="ignore")
        css = h + "".join(p.read_text(encoding="utf-8", errors="ignore") for p in folder.glob("*.css"))
        css = " ".join(re.findall(r"<style[^>]*>(.*?)</style>", css, re.S)) + \
            "".join(p.read_text(encoding="utf-8", errors="ignore") for p in folder.glob("*.css"))
        used = set(re.findall(r'class=["\']([^"\']+)', h))
        used = {c for grp in used for c in grp.split()}
        js = h + "".join(p.read_text(encoding="utf-8", errors="ignore") for p in folder.glob("*.js"))
        sel = set(re.findall(r"\.([a-zA-Z][\w-]*)\s*[{,:\s>+~\[]", re.sub(r"/\*.*?\*/", "", css, flags=re.S)))
        sel = {c for c in sel if not re.fullmatch(r"\d.*|com|html|css|js|png|svg|jpg", c)}
        if len(sel) >= 6:
            hit = [c for c in sel if c in used or re.search(r"['\"`.\s]" + re.escape(c) + r"['\"`\s]", js)]
            if len(hit) / len(sel) < 0.35:
                miss = sorted(sel - set(hit))[:12]
                probs.append(f"the CSS does not match the HTML: {len(sel) - len(hit)} of {len(sel)} CSS classes are "
                             f"never used in the page (for example: {', '.join(miss)}). Rewrite the CSS for the "
                             f"actual HTML structure, or the HTML to use these classes.")
        for ref in re.findall(r'(?:src|href)=["\']([^"\'#?]+)', h):
            if re.match(r"^(https?:|data:|mailto:|tel:|//)", ref):
                continue
            if not (folder / ref.lstrip("/")).exists():
                probs.append(f"index.html refers to {ref}, which does not exist (use CSS/SVG instead of image files)")
    return probs


def test_web(folder: Path):
    """Load the page in a headless browser for a few seconds and collect console errors."""
    probs = static_web_check(folder)
    if probs:
        return False, "static check failed:\n- " + "\n- ".join(probs)
    url = serve(folder) + "?jarvis_test=1"
    exe = tool("browser")
    if not exe:
        return False, "no browser found"
    prof = tempfile.mkdtemp(prefix="jarvis-test-")
    args = [exe, "--headless=new", f"--user-data-dir={prof}", "--disable-gpu", "--no-first-run",
            "--enable-logging=stderr", "--v=0", "--virtual-time-budget=5000", "--dump-dom", url]
    state, out = _run(args, folder, 25)
    shutil.rmtree(prof, ignore_errors=True)
    errs = [l for l in out.splitlines() if "CONSOLE" in l and re.search(r"Uncaught|Error|is not defined|Failed", l)]
    errs += [l for l in out.splitlines() if "Failed to load resource" in l or "net::ERR_" in l]
    if "<body" not in out.lower() and state != "alive":
        return False, "page did not load:\n" + _tail(out)
    m = re.search(r'<pre id="__jarvis_qa">(.*?)</pre>', out, re.S)
    qa = []
    if m:
        import html as _h
        import json as _j
        try:
            qa = _j.loads(_h.unescape(m.group(1)))
        except Exception:
            qa = []
    if errs or qa:
        return False, "browser test failed:\n- " + "\n- ".join(qa + errs[-10:])
    return True, f"page loads at {url.split('?')[0]}: styles applied, no missing files, no errors"


def screenshot(folder: Path, out_png: Path, width=1280, height=860):
    exe = tool("browser")
    if not exe:
        return False
    url = serve(folder)
    prof = tempfile.mkdtemp(prefix="jarvis-shot-")
    _run([exe, "--headless=new", f"--user-data-dir={prof}", "--disable-gpu", "--hide-scrollbars",
          f"--window-size={width},{height}", "--virtual-time-budget=2500", f"--screenshot={out_png}", url], folder, 30)
    shutil.rmtree(prof, ignore_errors=True)
    return out_png.exists() and out_png.stat().st_size > 1000


def test(lang, folder: Path, python_exe=None):
    """Returns (ok, report)."""
    env = dict(os.environ, PYTHONUNBUFFERED="1", SDL_VIDEODRIVER="dummy", SDL_AUDIODRIVER="dummy",
               PYGAME_HIDE_SUPPORT_PROMPT="1", DOTNET_CLI_TELEMETRY_OPTOUT="1", DOTNET_NOLOGO="1")
    if lang == "web":
        js = [p for p in folder.glob("*.js")]
        if js and tool("node"):
            for p in js:
                st, out = _run([tool("node"), "--check", p.name], folder, 15)
                if st == "fail":
                    return False, f"syntax error in {p.name}:\n" + _tail(out, 15)
        return test_web(folder)
    if lang == "python":
        py = python_exe or "python"
        args = [py] + (["-3"] if os.path.basename(py).lower().startswith("py.") else []) + ["-X", "utf8", "main.py"]
        st, out = _run(args, folder, 6, env)
    elif lang == "node":
        st, out = _run([tool("node"), "index.js"], folder, 6, env)
    elif lang == "csharp":
        st, out = _run([tool("dotnet"), "build", "-nologo", "-v", "q"], folder, 180, env)
        if st == "fail":
            return False, "build failed:\n" + _tail(out)
        st, out = _run([tool("dotnet"), "run", "--no-build"], folder, 8, env)
    elif lang == "java":
        srcs = [p.name for p in folder.glob("*.java")]
        st, out = _run([tool("javac"), "-encoding", "UTF-8", *srcs], folder, 90, env)
        if st == "fail":
            return False, "javac failed:\n" + _tail(out)
        env["JAVA_TOOL_OPTIONS"] = "-Djava.awt.headless=false"
        st, out = _run([tool("java"), "Main"], folder, 6, env)
    else:
        return False, f"unknown language {lang}"
    if st in ("ok", "alive") and "Traceback" not in out and "Unhandled exception" not in out:
        return True, ("ran 6s without crashing" if st == "alive" else "finished without errors")
    return False, _tail(out) or "crashed without output"


def show(lang, folder: Path):
    """After a good build: open the result. Web apps get a local server and a Brave app window."""
    if lang == "web":
        url = serve(folder)
        exe = tool("browser")
        if exe:
            subprocess.Popen([exe, f"--app={url}", "--window-size=1280,860"])
        else:
            os.startfile(url)
        return url
    return None
