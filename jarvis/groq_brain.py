"""Groq: the fast cloud brain. One call per command: it picks the actions AND the spoken reply.

Free-plan limits are small (about 100 requests a day per model), so:
- simple commands never reach Groq (router.py handles them locally)
- each command costs one call
- when a model is out of quota we move on to the next one, then fall back to local Ollama
"""
import io
import json
import time
from pathlib import Path

import threading

import httpx

BASE = Path(__file__).resolve().parent.parent
API = "https://api.groq.com/openai/v1"


def load_key() -> str:
    f = BASE / "keys.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8")).get("groq", "").strip()
        except Exception:
            return ""
    return ""


class OutOfQuota(Exception):
    pass


CLAUDE_API = "https://api.anthropic.com/v1"
# prices in USD per million tokens (input, output), for the spend counter
CLAUDE_PRICES = {"claude-haiku-5-5": (0.10, 0.50), "claude-sonnet-5-6": (2.0, 10.0), "claude-sonnet-5-5": (2.0, 10.0), "claude-opus-5-6": (4.0, 20.0), "claude-opus-5-5": (4.0, 20.0)}
claude_spend = {"calls": 0, "in": 0, "out": 0, "usd": 0.0, "model": "", "error": ""}


def spent(model, tin, tout):
    """Keep the spend counter up to date."""
    pin, pout = CLAUDE_PRICES.get(model, (0.10, 0.50))
    claude_spend.update(calls=claude_spend["calls"] + 1, model=model, error="", **{"in": round(claude_spend["in"] + tin), "out": claude_spend["out"] + tout,
                                                                                  "usd": round(claude_spend["usd"] + (tin * pin + tout * pout) / 1e6, 5)})


def load_claude_key() -> str:
    f = BASE / "keys.json"
    try:
        return json.loads(f.read_text(encoding="utf-8")).get("anthropic", "").strip() if f.exists() else ""
    except Exception:
        return ""


class Groq:
    def __init__(self, cfg: dict):
        g = cfg.get("groq", {})
        self.models = g.get("models", ["openai/gpt-oss-20b", "openai/gpt-oss-120b", "qwen/qwen3.8-27b"])
        self.stt_model = g.get("stt_model", "whisper-large-v3-turbo")
        self.key = load_key()
        self.limits = {}  # model -> rate-limit numbers from Groq's response headers
        self._tl = threading.local()  # reasoning of the last call, per thread (coders run in parallel)
        self.http = httpx.Client(timeout=httpx.Timeout(25.0, connect=6.0), event_hooks={"response": [self._track]})
        self.blocked_until = {}  # model -> time it may be used again
        c = cfg.get("claude_api", {})
        self.claude_key = load_claude_key()
        self.claude_model = c.get("model", "claude-haiku-5-5")
        self.claude_on = bool(c.get("enabled", True)) and bool(self.claude_key)
        self.claude_down_until = 0.0
        self.claude_http = httpx.Client(timeout=httpx.Timeout(20.0, connect=6.0))

    def _track(self, resp):
        """Groq sends what's left of the free quota with every answer; keep it for the usage bar."""
        h = resp.headers
        if "x-ratelimit-limit-requests" not in h:
            return
        try:
            import json as _j
            model = _j.loads(resp.request.content or b"{}").get("model", "?")
        except Exception:
            model = self.stt_model

        def num(k):
            try:
                return int(float(h.get(k)))
            except Exception:
                return None
        self.limits[model] = {
            "req_left": num("x-ratelimit-remaining-requests"), "req_limit": num("x-ratelimit-limit-requests"),
            "tok_left": num("x-ratelimit-remaining-tokens"), "tok_limit": num("x-ratelimit-limit-tokens"),
            "reset": h.get("x-ratelimit-reset-requests", ""), "at": time.time()}

    def last_model(self) -> str:
        return getattr(self._tl, "model", "") or ""

    def last_reasoning(self) -> str:
        return getattr(self._tl, "reasoning", "") or ""

    @property
    def ready(self) -> bool:
        return bool(self.key)

    # ---- Claude (paid, cheap Haiku): first choice for commands --------------------
    def _claude_decide(self, messages: list, tools: list, hard: int = 1):
        """Returns (text, calls, model) or None to fall back."""
        if not self.claude_on or time.time() < self.claude_down_until:
            return None
        try:
            import modes
            if modes.get("commands") == "free":
                return None
        except Exception:
            pass
        # Claude 5 models refuse temperature < 1 here, and thinking is on by default: leave both out
        model = self.claude_model
        if hard == 2:
            try:
                import appapi
                import vision
                model = vision.MODELS[appapi.conf()["deep_brain"]]
            except Exception:
                pass
        # his own API and not the OpenAI look-alike: only here "effort" does something, and that decides how fast he is
        body = {"model": model, "max_tokens": (900, 1800, 8000)[hard], "system": "\n".join(m["content"] for m in messages if m["role"] == "system"),
                "messages": [{"role": m["role"], "content": m["content"]} for m in messages if m["role"] in ("user", "assistant") and str(m["content"]).strip()],
                "output_config": {"effort": ("low", "low", "high")[hard]}}
        if tools:
            body["tools"] = [{"name": t["function"]["name"], "description": t["function"]["description"], "input_schema": t["function"]["parameters"]} for t in tools]
        try:
            r = self.claude_http.post(CLAUDE_API + "/messages", json=body, timeout=httpx.Timeout(45.0 if hard == 2 else 20.0, connect=6.0),
                                      headers={"x-api-key": self.claude_key, "anthropic-version": "2023-06-01"})
        except Exception as e:
            claude_spend["error"] = str(e)[:200]
            self.claude_down_until = time.time() + 60
            print("[claude] unreachable, using Groq for a minute:", e)
            return None
        if r.status_code >= 400:
            claude_spend["error"] = f"{r.status_code} {r.text[:200]}"
            low = r.text.lower()
            if r.status_code in (401, 403):
                wait, why = 3600, "key rejected"
            elif "credit" in low or "billing" in low or r.status_code == 402:
                wait, why = 3600, "credit is used up (top up in the Claude Console)"
            elif r.status_code in (429, 529):
                wait, why = 30, "busy"
            else:
                wait, why = 60, f"error {r.status_code}"
            self.claude_down_until = time.time() + wait
            print(f"[claude] {why}: {r.text[:200]} -> Groq for {wait}s")
            return None
        data = r.json()
        u = data.get("usage") or {}
        spent(model, int(u.get("input_tokens") or 0), int(u.get("output_tokens") or 0))
        rows = data.get("content") or []
        return ("".join(b.get("text", "") for b in rows if b.get("type") == "text").strip(),
                [(b.get("name", ""), b.get("input") or {}) for b in rows if b.get("type") == "tool_use"], model)

    def _headers(self):
        return {"Authorization": f"Bearer {self.key}"}

    def _usable(self, model):
        return self.blocked_until.get(model, 0) < time.time()

    def _block(self, model, resp):
        wait = 60.0
        try:
            ra = resp.headers.get("retry-after")
            if ra:
                wait = float(ra)
        except Exception:
            pass
        # daily quota gone: the message says so; park the model for an hour
        try:
            if "per day" in resp.text.lower() or "rpd" in resp.text.lower():
                wait = max(wait, 3600)
        except Exception:
            pass
        self.blocked_until[model] = time.time() + wait
        print(f"[groq] {model} rate limited, parked for {int(wait)}s")

    # ---- chat with tools ----------------------------------------------------------
    def decide(self, messages: list, tools: list, hard: int = 1):
        """Returns (text, tool_calls, model). tool_calls: list of (name, args dict). hard: 0 quick, 1 normal, 2 think about it."""
        res = self._claude_decide(messages, tools, hard)
        if res is not None:
            return res
        if not self.key:
            return self._extra_decide(messages, tools, "no Groq key")
        last_err = "connection refused by Groq" if self.refused() else None
        order = sorted(self.models, key=lambda m: "120b" not in m) if hard == 2 else self.models        # the big one first when it matters
        for model in order:
            if self.refused() or not self._usable(model):
                continue
            body = {"model": model, "messages": messages, "temperature": 0.5, "max_completion_tokens": (300, 500, 3000)[hard],
                    **({"tools": tools, "tool_choice": "auto"} if tools else {})}
            if model.startswith("openai/gpt-oss"):
                body["reasoning_effort"] = "medium" if hard == 2 else "low"
            if model.startswith("qwen/"):
                body["reasoning_format"] = "hidden"
            try:
                r = self.http.post(API + "/chat/completions", headers=self._headers(), json=body)
            except Exception as e:
                last_err = e
                continue
            if r.status_code == 429:
                self._block(model, r)
                continue
            if r.status_code == 401:
                raise OutOfQuota("Groq key rejected (401). Run Keys.bat to set it.")
            if r.status_code == 403:
                self._refuse(r)
                last_err = "connection refused by Groq"
                break
            if r.status_code >= 400:
                last_err = RuntimeError(f"{model}: {r.status_code} {r.text[:200]}")
                # a model that chokes on tools: try the next one
                continue
            msg = r.json()["choices"][0]["message"]
            calls = []
            for tc in msg.get("tool_calls") or []:
                fn = tc.get("function", {})
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except Exception:
                    args = {}
                calls.append((fn.get("name", ""), args))
            return (msg.get("content") or "").strip(), calls, model
        return self._extra_decide(messages, tools, f"all Groq models busy or out of quota ({last_err})")

    def _extra_decide(self, messages, tools, why):
        try:
            import extra_brains
            res = extra_brains.decide(messages, tools)
            if res:
                return res
        except Exception as e:
            print("[brains] extra failed:", e)
        raise OutOfQuota(why)

    def write(self, messages: list, max_tokens=8000, prefer: str = "120b", json_mode: bool = False) -> str:
        """Plain long answer (code), preferred model first, others as fallback. No tools.
        prefer="openrouter" or "nvidia" asks for that extra brain first (variety in the team)."""
        if prefer in ("openrouter", "nvidia"):
            try:
                import extra_brains
                out = extra_brains.write(messages, max_tokens, order=(prefer, "nvidia" if prefer == "openrouter" else "openrouter"))
                if out:
                    self._tl.reasoning, self._tl.model = "", extra_brains.last_model()
                    return out
            except Exception as e:
                print("[brains] extra failed:", e)
            prefer = "120b"
        if not self.key:
            return self._extra_write(messages, max_tokens, "no Groq key")
        order = sorted(self.models, key=lambda m: 0 if prefer in m else 1)
        last_err = None
        for model in order:
            if not self._usable(model):
                continue
            body = {"model": model, "messages": messages, "temperature": 0.3, "max_completion_tokens": max_tokens}
            if json_mode:
                body["response_format"] = {"type": "json_object"}
            if model.startswith("openai/gpt-oss"):
                body["reasoning_effort"] = "medium"
            if model.startswith("qwen/"):
                body["reasoning_format"] = "parsed"
            try:
                r = self.http.post(API + "/chat/completions", headers=self._headers(), json=body, timeout=120)
            except Exception as e:
                last_err = e
                continue
            if r.status_code == 429:
                self._block(model, r)
                continue
            if r.status_code >= 400:
                # JSON mode refused the answer: Groq still sends what the model wrote, usually close enough to parse
                try:
                    fg = r.json().get("error", {}).get("failed_generation")
                except Exception:
                    fg = None
                if fg:
                    self._tl.model = "Groq · " + model.split("/")[-1]
                    return str(fg).strip()
                last_err = RuntimeError(f"{model}: {r.status_code} {r.text[:200]}")
                if json_mode:
                    body.pop("response_format", None)  # try the same model once more without JSON mode
                    try:
                        r2 = self.http.post(API + "/chat/completions", headers=self._headers(), json=body, timeout=120)
                        if r2.status_code < 400:
                            msg = r2.json()["choices"][0]["message"]
                            self._tl.reasoning = msg.get("reasoning") or ""
                            self._tl.model = "Groq · " + model.split("/")[-1]
                            return (msg.get("content") or "").strip()
                    except Exception as e:
                        last_err = e
                continue
            msg = r.json()["choices"][0]["message"]
            self._tl.reasoning = msg.get("reasoning") or ""
            self._tl.model = "Groq · " + model.split("/")[-1]
            return (msg.get("content") or "").strip()
        return self._extra_write(messages, max_tokens, f"all Groq models busy or out of quota ({last_err})")

    def _extra_write(self, messages, max_tokens, why):
        """Groq is out: try the other free brains, then Claude on the subscription as the last resort."""
        try:
            import extra_brains
            out = extra_brains.write(messages, max_tokens)
            if out:
                self._tl.model = extra_brains.last_model()
                return out
        except Exception as e:
            print("[brains] extra failed:", e)
        try:
            import claude_cli
            out = claude_cli.ask(messages, max_tokens)
            if out:
                print("[brains] free models are out, Claude (subscription) answered")
                self._tl.reasoning, self._tl.model = "", claude_cli.last_model()
                return out
        except Exception as e:
            print("[brains] claude fallback failed:", e)
        raise OutOfQuota(why)

    def write_stream(self, messages: list, on_delta, max_tokens=8000, prefer: str = "120b") -> str:
        """Like write(), but streams: on_delta(text_so_far) is called as tokens arrive."""
        import json as _json
        if not self.key:
            out = self._extra_write(messages, max_tokens, "no Groq key")
            on_delta(out)
            return out
        order = sorted(self.models, key=lambda m: 0 if prefer in m else 1)
        last_err = None
        for model in order:
            if not self._usable(model):
                continue
            body = {"model": model, "messages": messages, "temperature": 0.3, "max_completion_tokens": max_tokens,
                    "stream": True}
            if model.startswith("openai/gpt-oss"):
                body["reasoning_effort"] = "medium"
            if model.startswith("qwen/"):
                body["reasoning_format"] = "parsed"
            text, reasoning = "", ""
            try:
                with self.http.stream("POST", API + "/chat/completions", headers=self._headers(), json=body,
                                      timeout=httpx.Timeout(120.0, connect=6.0)) as r:
                    if r.status_code == 429:
                        r.read()
                        self._block(model, r)
                        continue
                    if r.status_code >= 400:
                        r.read()
                        last_err = RuntimeError(f"{model}: {r.status_code} {r.text[:200]}")
                        continue
                    for line in r.iter_lines():
                        if not line.startswith("data: ") or line.strip() == "data: [DONE]":
                            continue
                        try:
                            delta = _json.loads(line[6:])["choices"][0].get("delta", {})
                            d = delta.get("content")
                            reasoning += delta.get("reasoning") or ""
                        except Exception:
                            d = None
                        if d:
                            text += d
                            on_delta(text)
                self._tl.reasoning = reasoning
                self._tl.model = "Groq · " + model.split("/")[-1]
                return text.strip()
            except Exception as e:
                last_err = e
                if text:
                    return text.strip()
        out = self._extra_write(messages, max_tokens, f"all Groq models busy or out of quota ({last_err})")
        on_delta(out)
        return out

    # ---- speech to text ------------------------------------------------------------
    # A 403 is not about the key or the quota: Groq doesn't want this internet connection (VPN, proxy, some networks).
    # Asking again with every sentence only costs time, so leave it alone for ten minutes.
    def refused(self) -> bool:
        return time.time() < getattr(self, "refused_until", 0)

    def _refuse(self, r):
        self.refused_until = time.time() + 600
        print(f"[groq] refuses this connection (403), local for 10 minutes: {r.text[:160]}")

    def check(self) -> bool:
        """At start-up: does Groq want to talk to us?"""
        try:
            r = self.http.get(API + "/models", headers=self._headers(), timeout=6)
        except Exception as e:
            print("[groq] not reachable:", str(e)[:100])
            return False
        if r.status_code == 403:
            self._refuse(r)
        return r.status_code < 400

    def transcribe(self, audio, sr=16000):
        """audio: float32 mono. Returns (text, lang) or raises OutOfQuota."""
        if not self.key or not self._usable(self.stt_model):
            raise OutOfQuota("stt unavailable")
        import soundfile as sf

        buf = io.BytesIO()
        sf.write(buf, audio, sr, format="WAV", subtype="PCM_16")
        buf.seek(0)
        files = {"file": ("speech.wav", buf, "audio/wav")}
        data = {"model": self.stt_model, "response_format": "verbose_json", "temperature": "0"}
        r = self.http.post(API + "/audio/transcriptions", headers=self._headers(), files=files, data=data)
        if r.status_code == 429:
            self._block(self.stt_model, r)
            raise OutOfQuota("stt rate limited")
        if r.status_code == 403:
            self._refuse(r)
            raise OutOfQuota("Groq refuses this connection")
        r.raise_for_status()
        j = r.json()
        lang = (j.get("language") or "").lower()
        lang = {"english": "en", "dutch": "nl", "russian": "ru"}.get(lang, lang[:2] or None)
        return (j.get("text") or "").strip(), lang
