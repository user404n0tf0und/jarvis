"""System vitals for the HUD and for spoken status reports."""
import shutil
import subprocess
import sys

try:
    import psutil
except ImportError:  # pragma: no cover
    psutil = None

NOWIN = 0x08000000 if sys.platform == "win32" else 0  # CREATE_NO_WINDOW


def gpu():
    exe = shutil.which("nvidia-smi")
    if not exe:
        return None
    try:
        out = subprocess.run(
            [exe, "--query-gpu=temperature.gpu,utilization.gpu,memory.used,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=3, creationflags=NOWIN,
        ).stdout.strip().splitlines()[0]
        temp, util, used, total = [float(x) for x in out.split(",")]
        return {"temp": temp, "util": util, "mem_used": used, "mem_total": total}
    except Exception:
        return None


def system():
    if psutil is None:
        return {"cpu": None, "ram": None}
    return {"cpu": psutil.cpu_percent(interval=None), "ram": psutil.virtual_memory().percent}


def spoken_report() -> str:
    g, s = gpu(), system()
    parts = []
    if g:
        parts.append(
            f"GPU is at {g['temp']:.0f} degrees, {g['util']:.0f} percent load, "
            f"{g['mem_used'] / 1024:.1f} of {g['mem_total'] / 1024:.0f} gigabytes of video memory."
        )
    else:
        parts.append("I can't read the GPU sensors.")
    if s["cpu"] is not None:
        parts.append(f"CPU load is {s['cpu']:.0f} percent and RAM is at {s['ram']:.0f} percent.")
    return " ".join(parts)
