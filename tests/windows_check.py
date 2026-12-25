"""Does the PC control really work on Windows? Used by the release test, on a throwaway machine: it opens windows, types and clicks.
python tests/windows_check.py [folder for screenshots]"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import traceback
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BASE / "jarvis"))
OUT = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(tempfile.mkdtemp())
OUT.mkdir(parents=True, exist_ok=True)
bad = 0


def check(name, fn, need=True):
    global bad
    try:
        r = fn()
        ok, txt = r if isinstance(r, tuple) else (r, "")
    except Exception as e:
        ok, txt = False, f"{type(e).__name__}: {e} | " + traceback.format_exc().strip().splitlines()[-3].strip()
    bad += not ok and need
    print(f"{'OK  ' if ok else 'FAIL' if need else 'INFO'}  {name}  {txt}", flush=True)


FORM = r"""
Add-Type -AssemblyName System.Windows.Forms
$f = New-Object System.Windows.Forms.Form; $f.Text = 'Test shop'; $f.Width = 520; $f.Height = 340; $f.StartPosition = 'Manual'; $f.Left = 200; $f.Top = 200
$o = '%OUT%'; $y = 20
foreach ($n in 'Save', 'Place order', 'Send message') { $b = New-Object System.Windows.Forms.Button; $b.Text = $n; $b.Left = 20; $b.Top = $y; $b.Width = 160; $b.Add_Click({ [IO.File]::AppendAllText($o, $this.Text + "`n") }); $f.Controls.Add($b); $y += 40 }
$t = New-Object System.Windows.Forms.TextBox; $t.Left = 220; $t.Top = 20; $t.Width = 200; $t.AccessibleName = 'Your name'; $f.Controls.Add($t)
$p = New-Object System.Windows.Forms.TextBox; $p.Left = 220; $p.Top = 60; $p.Width = 200; $p.UseSystemPasswordChar = $true; $p.AccessibleName = 'Password'; $f.Controls.Add($p)
$f.Add_Shown({ $f.Activate() }); [void]$f.ShowDialog()
"""


def main():
    import commands  # noqa: F401
    import files
    import inputs
    import overlay
    import pc
    import takeover
    import think  # noqa: F401
    import uia
    import vision
    import windows
    clicked = OUT / "clicked.txt"
    clicked.unlink(missing_ok=True)
    ps = Path(tempfile.gettempdir()) / "form.ps1"
    ps.write_text(FORM.replace("%OUT%", str(clicked)), encoding="utf-8")
    note = subprocess.Popen(["notepad.exe"])
    form = subprocess.Popen(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ps)], creationflags=0x08000000)
    for _ in range(60):
        time.sleep(.5)
        if windows.find("test shop") and windows.find("notepad"):
            break
    time.sleep(1.5)
    print("open:", [(w["title"], w["exe"]) for w in windows.everything()], "| screens:", windows._monitors())

    def rect(h):
        r = windows.RECT()
        windows.U.GetWindowRect(h, windows.ctypes.byref(r))
        return r.l, r.t, r.r, r.b
    n = windows.find("notepad")
    m = windows._monitors()[0]

    def snap():
        windows.control("notepad", "move", "left")
        time.sleep(.4)
        a = rect(n)
        windows.control("it", "move", "right")
        time.sleep(.4)
        b = rect(n)
        return abs(a[0] - m["x"]) < 20 and abs(a[2] - m["x"] - m["w"] // 2) < 20 and abs(b[2] - m["x"] - m["w"]) < 20, f"{a} {b}"
    check("a window snaps left and right", snap)
    check("maximize", lambda: (windows.control("notepad", "maximize"), time.sleep(.4), windows.U.IsZoomed(n))[2] != 0)
    check("minimize", lambda: (windows.control("notepad", "minimize"), time.sleep(.4), windows.U.IsIconic(n))[2] != 0)
    check("switch back to it", lambda: (windows.control("notepad", "switch"), time.sleep(.5), windows.U.GetForegroundWindow() == n)[2])

    def typing():
        pc.run({"do": "type", "text": "Hoi Jan, ça va? 😀 100%"})
        time.sleep(.4)
        inputs.clipboard("")
        pc.run({"do": "key", "keys": "ctrl+a"})
        pc.run({"do": "key", "keys": "ctrl+c"})
        time.sleep(.4)
        t = inputs.clipboard()
        return t.strip() == "Hoi Jan, ça va? 😀 100%", repr(t)
    check("typing, select all, copy, clipboard", typing)

    def layout():
        windows.LAYOUTS = OUT / "layouts.json"
        windows.control("notepad", "move", "left")
        time.sleep(.3)
        a = rect(n)
        s = windows.save_layout("work")
        windows.control("notepad", "move", "right")
        time.sleep(.3)
        r = windows.use_layout("work")
        time.sleep(.5)
        return rect(n) == a, f"{s} {r} {a} {rect(n)}"
    check("saved layout comes back", layout)
    check("what is open", lambda: ("notepad" in windows.spoken_list().lower(), windows.spoken_list()))

    f = windows.find("test shop")
    windows.focus(f)
    time.sleep(.5)
    check("reads the buttons of a window", lambda: ({"Save", "Place order", "Send message"} <= {t["name"] for t in uia.things(f)}, str([(t["name"], t["kind"]) for t in uia.things(f)])[:300]))

    def spot():
        """What is under the mouse, who has the focus, and is a menu open?"""
        class GUI(windows.ctypes.Structure):
            _fields_ = [("cb", windows.wintypes.DWORD), ("flags", windows.wintypes.DWORD), ("h", windows.ctypes.c_void_p * 6), ("r", windows.RECT)]
        g = GUI(cb=windows.ctypes.sizeof(GUI))
        windows.U.GetGUIThreadInfo(0, windows.ctypes.byref(g))
        U = windows.U
        U.WindowFromPoint.argtypes, U.WindowFromPoint.restype = [windows.wintypes.POINT], windows.ctypes.c_void_p
        h = windows.ctypes.c_void_p(U.WindowFromPoint(windows.wintypes.POINT(*inputs.where())))
        top = windows.ctypes.c_void_p(U.GetAncestor(h, 2))
        return f"over {windows._title(h)!r} of {windows._title(top)!r} ({windows._exe_of(top)}), focus {windows._title(U.GetForegroundWindow())!r}, flags {g.flags}"

    def pressed(wait):
        for _ in range(wait * 10):
            time.sleep(.1)
            if clicked.exists():
                return "Save" in clicked.read_text()
        return False

    def first():
        """Known issue: on a fresh install the first real mouse click can go missing."""
        x, y, w, h = next(t for t in uia.things(f) if t["name"] == "Save")["box"]
        inputs.move(x + w / 2, y + h / 2, .22)
        a = spot()
        inputs.click()
        time.sleep(.1)
        b, ok = spot(), pressed(5)
        return ok, f"before: {a} | after: {b} | later: {spot()}"
    check("the very first mouse click (known issue)", first, need=False)

    def click():
        clicked.unlink(missing_ok=True)
        r = pc.run({"do": "click", "name": "Save"})
        return pressed(5), str(r)
    check("click Save", click)

    def password():
        pc.run({"do": "click", "name": "Password field"})
        time.sleep(.5)
        a = uia.secret_field()
        pc.run({"do": "click", "name": "your name"})
        time.sleep(.5)
        return a and not uia.secret_field(), f"password {a}, name {uia.secret_field()}"
    check("knows a password field", password)

    def numbers():
        r = pc.run({"do": "marks", "on": True})
        time.sleep(1)
        k = len(pc._marks)
        overlay.IN_SHOTS = True
        pc.run({"do": "marks", "on": True})
        time.sleep(1)
        vision.grab()[0].save(OUT / "numbers.png")
        i = next(i for i, b in pc._marks.items() if abs(b[1] - next(t for t in uia.things(windows.front()["hwnd"]) if t["name"] == "Save")["box"][1]) < 3 and b[2] == 160)
        clicked.unlink(missing_ok=True)
        pc.run({"do": "mark", "n": i})
        time.sleep(.6)
        return clicked.exists(), f"{r} {k} numbers"
    check("numbers on everything, click one", numbers)

    # ---- the takeover, with a pretend AI but a real mouse
    import appapi
    import main as jarvis
    A = appapi.A = jarvis.assistant
    said = []
    A.say, A.listen_soon = said.append, lambda: None
    appapi.save_conf(pc_ok=True, pc_use=True)
    vision.brain = lambda ctx=None: "claude"
    boxes = {t["name"]: t["box"] for t in uia.things(f)}
    script, seen = [], []

    def at(name):
        x, y, w, h = boxes[name]
        sx, sy, sw, sh = windows.screen_of(f)
        k = min(1, 1366 / max(sw, sh))
        return [round((x + w / 2 - sx) * k), round((y + h / 2 - sy) * k)]

    def fake(g, body, wait=60):
        seen.append(body)
        return script.pop(0)
    vision.claude = fake
    use = lambda name, i, **a: {"type": "tool_use", "id": f"t{i}", "name": name, "toolset_name": "computer", "input": a}  # noqa: E731
    done = lambda t: {"content": [{"type": "text", "text": t}], "usage": {}}  # noqa: E731

    def wait(s=25):
        end = time.time() + s
        while takeover.busy() and time.time() < end:
            time.sleep(.1)
        return not takeover.busy()

    def work():
        clicked.unlink(missing_ok=True)
        windows.focus(f)
        script[:] = [{"content": [{"type": "text", "text": "Filling in the name"}, use("left_click", 1, coordinate=at("Your name")), use("type", 2, text="JARVIS was here")]},
                     {"content": [{"type": "text", "text": "Trying to order"}, use("left_click", 3, coordinate=at("Place order"))]},
                     {"content": [{"type": "text", "text": "Saving it instead"}, use("left_click", 4, coordinate=at("Save"))]}, done("Saved it.")]
        takeover.NO_TYPE.discard("powershell.exe")              # that is what our test form runs in
        r = takeover.start("fill in my name and save", A)
        time.sleep(1.6)
        vision.grab()[0].save(OUT / "takeover.png")
        ok = wait()
        res = [str(x.get("content"))[:70] for m in seen[-1]["messages"] if isinstance(m["content"], list) for x in m["content"] if x.get("is_error")]
        got = clicked.read_text().split("\n")[0].strip() if clicked.exists() else ""
        takeover.NO_TYPE.add("powershell.exe")
        pc.run({"do": "click", "name": "your name"})
        inputs.press("end")
        inputs.press("shift+home")
        inputs.press("ctrl+c")
        time.sleep(.4)
        name = inputs.clipboard()
        return ok and got == "Save" and name == "JARVIS was here" and said[-1:] == ["Saved it."] and any("costs money" in x for x in res), f"{r} typed {name!r}, clicked {got!r}, refused {res}, said {said}"
    check("uses the PC himself, and won't press Place order", work)

    def terminal():
        script[:] = [{"content": [use("type", 11, text="dir")]}, done("I can't type there.")]
        takeover.start("type a command", A)
        ok = wait()
        res = [str(x.get("content")) for m in seen[-1]["messages"] if isinstance(m["content"], list) for x in m["content"] if x.get("is_error")]
        return ok and any("No typing in powershell" in x for x in res), str(res)
    check("won't type in a terminal", terminal)

    def ways():
        x, y, w, h = boxes["Place order"]
        n = [takeover.under(x + w / 2, y + h / 2) for _ in range(5)]
        api = uia._api
        uia._api = lambda: (_ for _ in ()).throw(OSError("test"))
        real = uia.things
        uia.things = lambda hwnd: [{"name": k, "kind": "button", "box": b} for k, b in boxes.items()]
        n.append(takeover.under(x + w / 2, y + h / 2))
        uia._api, uia.things = api, real
        return set(n) == {"Place order"}, str(n)
    check("reads the button under the mouse, also the second way", ways)

    def stop(how):
        windows.focus(windows.find("notepad"))
        script[:] = [{"content": [use("type", 9, text="he is typing " * 90)]}, done("no")]
        takeover.start("type a long story", A)
        time.sleep(2.5)
        t = time.time()
        if how == "esc":
            windows.U.keybd_event(0x1B, 0, 0, 0)
            time.sleep(.15)
            windows.U.keybd_event(0x1B, 0, 2, 0)
        else:
            for i in range(12):
                x, y = inputs.where()
                windows.U.SetCursorPos(x + 25, y + 10)
                time.sleep(.02)
        ok = wait(4)
        return ok and time.time() - t < 3, f"{time.time() - t:.1f} s, {said[-1]!r}"
    check("Esc stops him", lambda: stop("esc"))
    check("grabbing the mouse while he works stops him", lambda: stop("mouse"))

    def patient():
        """Moving the mouse while he only looks doesn't end the job. That went wrong in 2.0.0."""
        script[:] = [{"content": [use("wait", 9, duration=2)]}, done("Finished.")]
        takeover.start("wait", A)
        time.sleep(1.0)
        for i in range(12):
            x, y = inputs.where()
            windows.U.SetCursorPos(x + (25 if i % 2 else -25), y + 10)
            time.sleep(.02)
        return wait(8) and said[-1:] == ["Finished."], str(said[-1:])
    check("moving the mouse while he looks is fine", patient)

    def show_me():
        at0, seen_ = inputs.where(), set()
        r = takeover.demo()
        for _ in range(60):
            seen_.add(inputs.where())
            time.sleep(.08)
        return r and len(seen_) > 20 and abs(inputs.where()[0] - at0[0]) < 5, f"{r} {len(seen_)} places, back at {inputs.where()} from {at0}"
    check("shows that it works", show_me)

    def leak():
        import psutil
        me, g = psutil.Process(), lambda: windows.ctypes.windll.user32.GetGuiResources(windows.ctypes.c_void_p(-1), 0)
        rows = []
        for i in range(6):
            overlay.show(windows.screen_of(), f"Round {i}")
            for _ in range(12):
                vision.jpg(vision.grab()[0])
                overlay.click()
                overlay.show(windows.screen_of(), f"Round {i} {time.time()}")
                time.sleep(.15)
            overlay.hide()
            time.sleep(.6)
            rows.append((me.memory_info().private >> 20, g()))
        return rows[-1][0] - rows[1][0] < 30 and rows[-1][1] - rows[1][1] < 20, f"MB and handles per round: {rows}"
    check("no memory leak while he uses the PC", leak)

    def hidden():
        overlay.hide()
        time.sleep(.8)
        overlay.IN_SHOTS = False
        a = vision.grab()[0]
        overlay.show(windows.screen_of(), "You can't see this in a screenshot")
        time.sleep(1.2)
        b = vision.grab()[0]
        overlay.hide()
        from PIL import ImageChops
        d = ImageChops.difference(a.crop((0, 0, 1366, 60)), b.crop((0, 0, 1366, 60))).convert("L").point(lambda v: 255 if v > 24 else 0).histogram()[255]
        return d < 3000, f"{d} pixels differ"
    check("his own frame isn't in his screenshots", hidden)

    # ---- files and Windows itself
    def bin_():
        p = files.roots()["desktop"] / "jarvis test file.txt"
        p.write_text("x")
        q = files.current("jarvis test file")
        files.recycle(q)
        return q == p and not p.exists(), str(files.roots())
    check("find a file and put it in the recycle bin", bin_)

    def shot():
        p = pc.shot()
        return p.exists() and p.stat().st_size > 5000, f"{p.name} {p.stat().st_size}"
    check("screenshot", shot)
    for w in ("uptime", "disk", "busy", "ip", "battery"):
        check(f"fact: {w}", lambda w=w: (len(pc.fact(w)) > 5, pc.fact(w)))

    def dark():
        import winreg
        v = lambda: winreg.QueryValueEx(winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"), "AppsUseLightTheme")[0]  # noqa: E731
        pc.run({"do": "dark", "on": True})
        a = v()
        pc.run({"do": "dark", "on": False})
        return a == 0 and v() == 1
    check("dark mode", dark)

    def apps():
        import apps_ctl
        t = time.time()
        rows = apps_ctl.installed(True)
        hit = apps_ctl.match("paint", rows) or apps_ctl.match("notepad", rows) or apps_ctl.match("microsoft edge", rows)
        return len(rows) > 5 and bool(hit), f"{len(rows)} apps in {time.time() - t:.1f} s, {hit}, {[r[0] for r in rows[:12]]}"
    check("knows what is installed", apps)
    for name, fn in (("night light", lambda: pc.night(True) or pc.night(False)), ("brightness", lambda: pc.brightness(70)), ("sound devices", lambda: str(pc.outputs())), ("switch sound", lambda: pc.output("")),
                     ("mic", lambda: pc.mic(True)), ("bluetooth", lambda: pc.run({"do": "bluetooth", "on": True})), ("app volume", lambda: pc.app_volume("spotify", 30))):
        check(name + " (depends on the machine)", lambda fn=fn: (True, str(fn())), need=False)

    # ---- the ears: next to the onnxruntime that the voice uses, in one process
    def ears():
        import onnxruntime
        import soundfile
        import sherpa_onnx
        import stt
        s = stt.STT({})
        v = f"onnxruntime {onnxruntime.__version__}, sherpa {getattr(sherpa_onnx, '__version__', '?')}"
        if not (stt.EARS / "tokens.txt").exists() and os.environ.get("JARVIS_EARS", "1") == "1":
            s._get()
        if not s.fast:
            s._load_fast()
        a, sr = soundfile.read(BASE / "tests" / "hello.wav", dtype="float32")
        t = time.time()
        text, lang = s.transcribe(a)
        return "weather" in text.lower(), f"{v}: {text!r} ({lang}) in {time.time() - t:.2f} s for {len(a) / sr:.1f} s of speech"
    check("fast speech recognition", ears)

    def voice():
        import tts
        t = tts.TTS(json.loads((BASE / "config.json").read_text(encoding="utf-8"))["tts"])
        t.load()
        x = t.synth("Hello sir.", "en")
        return x is not None and len(x[0]) > 4000
    check("the voice still works next to it", voice, need=(BASE / "models" / "kokoro-v1.0.int8.onnx").exists())
    for p in (note, form):
        p.kill()


threading.Timer(600, lambda: (print("FAIL  took too long", flush=True), os._exit(1))).start()
main()
print("All PC checks passed." if not bad else f"{bad} PC checks failed.", flush=True)
os._exit(1 if bad else 0)
