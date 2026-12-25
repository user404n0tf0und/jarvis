"""Reads the buttons, links and fields of the window in front (Windows UI Automation), so "click Save" works without a picture or an AI."""
import re
import sys

from rapidfuzz import fuzz

# control types you can click: button, checkbox, combobox, edit, link, list item, menu item, radio, tab, tree item, split button
KINDS = {50000: "button", 50002: "checkbox", 50003: "list", 50004: "field", 50005: "link", 50007: "item", 50011: "menu item", 50013: "option", 50019: "tab",
         50024: "item", 50031: "button", 50020: "text"}
WORD = {"button": "button", "link": "link", "tab": "tab", "field": "field", "box": "field", "checkbox": "checkbox", "menu": "menu item", "option": "option", "icon": "button"}
_ui = None


def _api():
    global _ui
    import comtypes
    import comtypes.client
    comtypes.CoInitialize()
    if _ui is None:
        comtypes.client.GetModule("UIAutomationCore.dll")
        from comtypes.gen import UIAutomationClient as c
        _ui = c
    return comtypes.client.CreateObject(_ui.CUIAutomation, interface=_ui.IUIAutomation), _ui


def things(hwnd, text=False, most=400) -> list:
    """[{name, kind, box: (x, y, w, h)}] of everything in this window you could click."""
    if sys.platform != "win32" or not hwnd:
        return []
    a, c = _api()
    kinds = [k for k in KINDS if text or k != 50020]
    cond = a.CreatePropertyCondition(30003, kinds[0])
    for k in kinds[1:]:
        cond = a.CreateOrCondition(cond, a.CreatePropertyCondition(30003, k))
    cond = a.CreateAndCondition(cond, a.CreatePropertyCondition(30022, False))      # not scrolled out of sight
    want = a.CreateCacheRequest()
    for p in (30005, 30003, 30001, 30010, 30013):      # name, type, place, enabled, help text
        want.AddProperty(p)
    found = a.ElementFromHandle(hwnd).FindAllBuildCache(4, cond, want)
    out = []
    for i in range(min(found.Length, most)):
        e = found.GetElement(i)
        r = e.CachedBoundingRectangle
        w, h = r.right - r.left, r.bottom - r.top
        if w > 2 and h > 2 and e.CachedIsEnabled:
            out.append({"name": (e.CachedName or e.CachedHelpText or "").strip(), "kind": KINDS.get(e.CachedControlType, ""), "box": (r.left, r.top, w, h), "el": e})
    return out


def invoke(thing) -> bool:
    """Press a button through Windows itself, so it also works when a mouse click would go missing. False = this thing can't do that."""
    if thing.get("el") is None or thing["kind"] not in ("button", "link", "menu item"):
        return False
    try:
        p = thing["el"].GetCurrentPattern(10000)
        if not p:
            return False
        p.QueryInterface(_ui.IUIAutomationInvokePattern).Invoke()
        return True
    except Exception as e:
        print("[uia] press:", type(e).__name__, str(e)[:120])
        return False


def score(want: str, thing: dict, kind="") -> float:
    n, w = re.sub(r"[^\w ]", " ", thing["name"].lower()).strip(), re.sub(r"[^\w ]", " ", want.lower()).strip()
    if not n or not w:
        return 0
    n = re.sub(r"\s+", " ", n)
    s = 100 if n == w else 93 if n.startswith(w + " ") else 86 if re.search(rf"\b{re.escape(w)}\b", n) and len(n) < 6 * len(w) + 20 else fuzz.ratio(w, n) * .95
    return s + (5 if kind and thing["kind"] == kind else 0) - (6 if thing["kind"] == "text" else 0) - min(4, len(n) / 60)


def find(hwnd, want: str):
    """Best match for what you said, or None."""
    m = re.fullmatch(r"(?:the |on |the word )*(.+?)(?: (button|link|tab|field|box|checkbox|menu|option|icon))?", want.strip().lower())
    name, kind = m.group(1), WORD.get(m.group(2) or "", "")
    for text in (False, True):
        best = max(((score(name, t, kind), i, t) for i, t in enumerate(things(hwnd, text))), default=None, key=lambda x: (x[0], -x[1]))
        if best and best[0] >= 78:
            return best[2]
    return None


def secret_field() -> bool:
    """Is the cursor in a password field?"""
    if sys.platform != "win32":
        return False
    try:
        return bool(_api()[0].GetFocusedElement().CurrentIsPassword)
    except Exception:
        return False
