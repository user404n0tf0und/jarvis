"""Open web pages in Brave (falls back to the default browser)."""
import os
import subprocess
import webbrowser

CANDIDATES = [
    r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe",
    r"C:\Program Files (x86)\BraveSoftware\Brave-Browser\Application\brave.exe",
    os.path.expandvars(r"%LOCALAPPDATA%\BraveSoftware\Brave-Browser\Application\brave.exe"),
]


def brave():
    for c in CANDIDATES:
        if os.path.exists(c):
            return c
    return None


def open_url(url: str):
    exe = brave()
    if exe:
        try:
            subprocess.Popen([exe, url])
            return
        except Exception as e:
            print("[web] brave failed:", e)
    webbrowser.open(url)
