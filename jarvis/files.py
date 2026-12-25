"""Files by voice: find, open, move, copy, rename, make a folder, and delete (always to the recycle bin). Only inside your own folders."""
import os
import re
import shutil
import sys
import time
from pathlib import Path

from rapidfuzz import fuzz

GUID = {"downloads": "{374DE290-123F-4565-9164-39C4925E467B}", "documents": "Personal", "desktop": "Desktop", "pictures": "My Pictures", "videos": "My Video", "music": "My Music"}
ALSO = {"download": "downloads", "document": "documents", "picture": "pictures", "photos": "pictures", "images": "pictures", "video": "videos", "my documents": "documents", "movies": "videos"}
KIND = {"picture": ".jpg .jpeg .png .gif .webp .bmp .heic .svg", "video": ".mp4 .mkv .mov .avi .webm", "song": ".mp3 .flac .wav .m4a .ogg", "pdf": ".pdf",
        "document": ".docx .doc .pdf .txt .odt .md .rtf .pptx .xlsx", "spreadsheet": ".xlsx .xls .csv .ods", "presentation": ".pptx .ppt .odp", "zip": ".zip .rar .7z", "installer": ".exe .msi"}
KIND.update(photo=KIND["picture"], image=KIND["picture"], movie=KIND["video"], music=KIND["song"], doc=KIND["document"], powerpoint=KIND["presentation"], excel=KIND["spreadsheet"])
SKIP = {"node_modules", "__pycache__", ".git", "venv", ".venv", "appdata", "site-packages", "$recycle.bin", ".cache"}
last = {"path": None, "t": 0.0}
ROOTS = None                    # tests


def roots() -> dict:
    """Where your folders really are. OneDrive likes to move them."""
    if ROOTS:
        return ROOTS
    out = {}
    if sys.platform == "win32":
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders") as k:
            for n, v in GUID.items():
                try:
                    out[n] = Path(os.path.expandvars(winreg.QueryValueEx(k, v)[0]))
                except OSError:
                    pass
    for n in GUID:
        out.setdefault(n, Path.home() / n.capitalize())
    return {n: p for n, p in out.items() if p.is_dir()}


def folder(name: str):
    """'my downloads folder' -> Path. Also a folder by name inside one of your own."""
    n = re.sub(r"^(?:the|my) |(?: folder| map| directory)$", "", (name or "").strip().lower())
    n = re.sub(r"^(?:the|my) |(?: folder)$", "", n)
    r = roots()
    n = ALSO.get(n, n)
    if n in r:
        return r[n]
    hits = search(n, only="folder", wait=2.0)
    return hits[0] if hits else None


def _words(s):
    return re.sub(r"[^a-z0-9]+", " ", str(s).lower()).strip()


def search(name: str, kind="", only="", where=None, wait=4.0) -> list:
    """The best matches in your own folders, newest first when they are equally good."""
    want, exts = _words(name), KIND.get(kind.rstrip("s"), "").split() if kind else []
    end, out = time.time() + wait, []
    for base in ([where] if where else list(roots().values())):
        for d, subs, names in os.walk(base):
            deep = len(Path(d).relative_to(base).parts)
            subs[:] = [s for s in subs if s.lower() not in SKIP and not s.startswith(".")] if deep < 6 else []
            for n in (subs if only == "folder" else names + ([] if exts or only == "file" else subs)):
                stem, ext = os.path.splitext(n)
                if exts and ext.lower() not in exts or n.lower() in ("desktop.ini", "thumbs.db"):
                    continue
                w = _words(stem if n not in subs else n)
                s = 100 if w == want else 94 if want and f" {want} " in f" {w} " else 90 if want and want.replace(" ", "") in w.replace(" ", "") else fuzz.token_set_ratio(want, w) * .9 if want else 100
                if s >= 78:
                    out.append((s - deep * .4, Path(d) / n))
            if time.time() > end:
                break
    def age(p):
        try:
            return p.stat().st_mtime
        except OSError:
            return 0
    out.sort(key=lambda x: (round(x[0] / 4), age(x[1])), reverse=True)
    return list(dict.fromkeys(p for _, p in out))[:20]


def newest(where: str, kind="", n=1):
    base = roots().get(ALSO.get(where, where)) if isinstance(where, str) else where
    if not base:
        return None
    exts = KIND.get(kind.rstrip("s"), "").split()
    rows = [p for p in base.iterdir() if p.is_file() and not p.name.startswith(".") and p.suffix.lower() not in (".ini", ".tmp", ".crdownload", ".part") and (not exts or p.suffix.lower() in exts)]
    return max(rows, key=lambda p: p.stat().st_mtime, default=None)


def note(p: Path):
    last.update(path=p, t=time.time())
    return p


def current(name=""):
    """The file you mean: a name, or 'it' for the one we just talked about."""
    n = re.sub(r"^(?:the |my )?(?:file |document |folder )?(?:called |named )?", "", (name or "").strip().lower())
    if n in ("", "it", "that", "this", "that file", "this file", "the file", "file", "that one", "that folder", "folder", "document"):
        return last["path"] if last["path"] and last["path"].exists() and time.time() - last["t"] < 900 else None
    hits = search(n)
    return note(hits[0]) if hits else None


def nice(p: Path) -> str:
    return re.sub(r"[_\-]+", " ", p.stem if p.is_file() else p.name).strip()[:60]


def _free(p: Path) -> Path:
    i, q = 2, p
    while q.exists():
        q, i = p.with_name(f"{p.stem} ({i}){p.suffix}"), i + 1
    return q


def _mine(p: Path) -> bool:
    p = p.resolve()
    return any(p != r.resolve() and p.is_relative_to(r.resolve()) for r in roots().values())


def move(p: Path, to: Path, copy=False) -> Path:
    if not _mine(p):
        raise ValueError("I only touch files in your own folders.")
    if to.resolve() == p.parent.resolve() and not copy or to.resolve().is_relative_to(p.resolve()):
        raise ValueError("It's already there.")
    dest = _free(to / p.name)
    if copy:
        shutil.copytree(p, dest) if p.is_dir() else shutil.copy2(p, dest)
    else:
        shutil.move(str(p), str(dest))
    return note(dest)


def rename(p: Path, name: str) -> Path:
    if not _mine(p):
        raise ValueError("I only touch files in your own folders.")
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip(" .")
    if not n:
        raise ValueError("That isn't a name Windows accepts.")
    if p.is_file() and Path(n).suffix.lower() != p.suffix.lower():
        n += p.suffix                   # never lose what kind of file it is
    q = p.with_name(n)
    if q.exists() and q != p and q.name.lower() != p.name.lower():
        raise ValueError(f"There already is a {n} there.")
    p.rename(q)
    return note(q)


def new_folder(name: str, where=None) -> Path:
    n = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "", name).strip(" .")[:80] or "New folder"
    q = (where or roots()["desktop"]) / n
    if q.exists():
        raise ValueError(f"There already is a folder called {n} there.")
    q.mkdir()
    return note(q)


def recycle(p: Path):
    """To the recycle bin, never gone for good."""
    if not _mine(p):
        raise ValueError("I only touch files in your own folders.")
    if sys.platform != "win32":
        bin_ = Path(os.environ.get("JARVIS_TEST_BIN", "/tmp/jarvis-bin"))
        bin_.mkdir(exist_ok=True)
        shutil.move(str(p), str(_free(bin_ / p.name)))
        return
    import ctypes
    from ctypes import wintypes

    class OP(ctypes.Structure):
        _fields_ = [("hwnd", wintypes.HWND), ("func", ctypes.c_uint), ("frm", wintypes.LPCWSTR), ("to", wintypes.LPCWSTR), ("flags", ctypes.c_ushort),
                    ("aborted", wintypes.BOOL), ("maps", ctypes.c_void_p), ("title", wintypes.LPCWSTR)]
    # allow undo, no question (Jarvis already asked), but do warn when it is too big for the bin
    op = OP(None, 3, str(p) + "\0", None, 0x40 | 0x10 | 0x4 | 0x400 | 0x4000, False, None, None)
    if ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op)) or op.aborted or p.exists():
        raise ValueError("Windows wouldn't delete it. Maybe it's still open.")
