"""Last-resort brain: Claude through Claude Code on the user's Claude subscription (never the API).

Used when every free provider (Groq, Gemini, OpenRouter, NVIDIA) is rate limited or unreachable,
so the build team keeps working instead of stalling.
"""
import subprocess
import threading
import time

NOWIN = 0x08000000
_tl = threading.local()
_down_until = 0.0
usage = {"calls": 0, "errors": 0, "last_error": ""}


def enabled() -> bool:
    """Off by default: free models running out should not quietly spend the Claude plan.
    Turn on with "claude_fallback": true in config.json."""
    try:
        import json
        from pathlib import Path
        cfg = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text(encoding="utf-8-sig"))
        return bool(cfg.get("claude_fallback", False))
    except Exception:
        return False


def last_model() -> str:
    return getattr(_tl, "model", "") or ""


def _prompt(messages) -> str:
    parts = []
    for m in messages:
        role, text = m.get("role", "user"), m.get("content") or ""
        if isinstance(text, list):
            text = " ".join(str(x.get("text", "")) for x in text if isinstance(x, dict))
        parts.append(("INSTRUCTIONS:\n" if role == "system" else "ASSISTANT:\n" if role == "assistant" else "USER:\n") + text)
    return "\n\n".join(parts) + "\n\nReply with only the requested output, no extra commentary."


def ask(messages, max_tokens=8000, timeout=300):
    """Plain text answer from Claude Code. Returns None if Claude Code isn't available."""
    global _down_until
    if time.time() < _down_until or not enabled():
        return None
    import builder
    exe = builder._claude_exe()
    if not exe:
        return None
    model = builder.claude_model()
    try:
        r = subprocess.run([exe, "-p", _prompt(messages), "--model", model, "--output-format", "text"],
                           cwd=str(builder.ROOT), capture_output=True, text=True, encoding="utf-8", errors="replace",
                           stdin=subprocess.DEVNULL, timeout=timeout, env=builder.claude_env(), creationflags=NOWIN)
    except Exception as e:
        usage.update(errors=usage["errors"] + 1, last_error=str(e)[:200])
        _down_until = time.time() + 120
        return None
    out = (r.stdout or "").strip()
    if r.returncode != 0 or not out:
        usage.update(errors=usage["errors"] + 1, last_error=(r.stderr or r.stdout or "")[-200:])
        low = (r.stdout + r.stderr).lower()
        _down_until = time.time() + (1800 if "limit" in low or "login" in low else 120)
        return None
    usage.update(calls=usage["calls"] + 1, last_error="")
    _tl.model = f"Claude · {model.replace('claude-', '')} (subscription)"
    return out
