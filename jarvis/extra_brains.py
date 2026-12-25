"""Extra free brains on OpenAI-compatible APIs: OpenRouter (":free" models) and NVIDIA (build.nvidia.com).

They are used two ways:
- backup: when Haiku and Groq are unavailable (no credit, rate limit, blocked network)
- variety: some agents in the build team (reviewer, inspector) think with a different model family

Models are not hard-coded: each provider's model list is fetched once and the best free match is picked,
because free model line-ups change often. Pin one in config.json if you want: "extra_brains": {"openrouter": "id"}.
"""
import json
import threading
import time
from pathlib import Path

import httpx

BASE = Path(__file__).resolve().parent.parent

# substrings in order of preference (bigger / better at tools first)
PREFER = {
    "openrouter": ["deepseek-chat", "deepseek-v3", "qwen3", "llama-4", "llama-3.3-70b", "gemma-3-27b", "mistral"],
    "nvidia": ["llama-3.3-70b", "llama-4", "qwen3", "deepseek-v3", "nemotron", "mistral-large", "llama-3.1-70b"],
}
URLS = {"openrouter": "https://openrouter.ai/api/v1", "nvidia": "https://integrate.api.nvidia.com/v1"}
usage = {}  # provider -> {"calls", "errors", "model", "last_error"}
_tl = threading.local()


def last_model() -> str:
    return getattr(_tl, "model", "") or ""


def _keys():
    try:
        return json.loads((BASE / "keys.json").read_text(encoding="utf-8"))
    except Exception:
        return {}


class Provider:
    def __init__(self, name, key, pinned=""):
        self.name, self.key, self.pinned = name, key, pinned
        self.base = URLS[name]
        self.http = httpx.Client(timeout=httpx.Timeout(60.0, connect=8.0))
        self._models = None
        self.down_until = 0.0
        self._lock = threading.Lock()
        usage.setdefault(name, {"calls": 0, "errors": 0, "model": "", "last_error": ""})

    def _headers(self):
        h = {"Authorization": f"Bearer {self.key}"}
        if self.name == "openrouter":
            h.update({"HTTP-Referer": "http://localhost/jarvis", "X-Title": "Jarvis"})
        return h

    def models(self, need_tools=False):
        """Best usable models, best first."""
        with self._lock:
            if self._models is None:
                ids = []
                try:
                    r = self.http.get(self.base + "/models", headers=self._headers(), timeout=15)
                    for m in r.json().get("data", []):
                        mid = m.get("id", "")
                        if self.name == "openrouter":
                            if not mid.endswith(":free"):
                                continue  # never spend OpenRouter credit
                            tools = "tools" in (m.get("supported_parameters") or [])
                        else:
                            if any(x in mid for x in ("embed", "rerank", "guard", "vision", "vl", "clip", "parse",
                                                      "reward", "safety", "coder-1", "retriev")):
                                continue
                            tools = True  # NVIDIA lists no capabilities; a failed call moves on
                        ids.append((mid, tools))
                except Exception as e:
                    usage[self.name]["last_error"] = f"model list: {e}"[:200]
                pref = PREFER[self.name]

                def rank(item):
                    mid = item[0].lower()
                    for i, p in enumerate(pref):
                        if p in mid:
                            return i
                    return len(pref)
                ids.sort(key=rank)
                self._models = [m for m in ids if rank(m) < len(pref)][:4] or ids[:3]
        out = [m for m, tools in self._models if tools or not need_tools]
        if self.pinned:
            out = [self.pinned] + [m for m in out if m != self.pinned]
        return out

    def _post(self, body):
        if time.time() < self.down_until:
            return None
        try:
            r = self.http.post(self.base + "/chat/completions", headers=self._headers(), json=body)
        except Exception as e:
            usage[self.name].update(errors=usage[self.name]["errors"] + 1, last_error=str(e)[:200])
            return None
        if r.status_code >= 400:
            usage[self.name].update(errors=usage[self.name]["errors"] + 1,
                                    last_error=f"{body['model']}: {r.status_code} {r.text[:160]}")
            if r.status_code in (401, 403):
                self.down_until = time.time() + 3600
            elif r.status_code in (402, 429):
                self.down_until = time.time() + (600 if "day" in r.text.lower() else 60)
            return None
        try:
            msg = r.json()["choices"][0]["message"]
        except Exception:
            return None
        usage[self.name].update(calls=usage[self.name]["calls"] + 1, model=body["model"], last_error="")
        return msg

    def decide(self, messages, tools):
        for model in self.models(need_tools=True)[:2]:
            msg = self._post({"model": model, "messages": messages, "temperature": 0.4, "max_tokens": 900,
                              **({"tools": tools, "tool_choice": "auto"} if tools else {})})
            if msg is None:
                continue
            calls = []
            for tc in msg.get("tool_calls") or []:
                fn = tc.get("function", {})
                try:
                    args = json.loads(fn.get("arguments") or "{}")
                except Exception:
                    args = {}
                calls.append((fn.get("name", ""), args))
            return (msg.get("content") or "").strip(), calls, f"{self.name}:{model}"
        return None

    def write(self, messages, max_tokens=8000):
        for model in self.models()[:2]:
            msg = self._post({"model": model, "messages": messages, "temperature": 0.3,
                              "max_tokens": min(max_tokens, 8000)})
            if msg is not None and (msg.get("content") or "").strip():
                _tl.model = f"{'OpenRouter' if self.name == 'openrouter' else 'NVIDIA'} · {model.replace(':free', '')}"
                return msg["content"].strip()
        return None


_providers = None


def providers(cfg=None):
    global _providers
    if _providers is None:
        k = _keys()
        pins = (cfg or {}).get("extra_brains", {})
        _providers = {n: Provider(n, k[n].strip(), pins.get(n, "")) for n in URLS if k.get(n, "").strip()}
        if _providers:
            print("[brains] extra:", ", ".join(_providers))
    return _providers


def decide(messages, tools, order=("openrouter", "nvidia")):
    for n in order:
        p = providers().get(n)
        if p:
            res = p.decide(messages, tools)
            if res:
                return res
    return None


def write(messages, max_tokens=8000, order=("openrouter", "nvidia")):
    for n in order:
        p = providers().get(n)
        if p:
            out = p.write(messages, max_tokens)
            if out:
                return out
    return None
