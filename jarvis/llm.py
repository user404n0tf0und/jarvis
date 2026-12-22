"""Ollama client: model discovery, streaming chat, unloading."""
import json
import time

import httpx

WILD_KEYWORDS = ("abliterat", "uncensor", "heretic", "unfilter", "uncen", "wild")


class ThinkFilter:
    """Drops <think>...</think> blocks from a streamed reply (reasoning models)."""

    def __init__(self):
        self.buf = ""
        self.inside = False

    def feed(self, s: str) -> str:
        out = ""
        self.buf += s
        while True:
            if self.inside:
                i = self.buf.find("</think>")
                if i < 0:
                    self.buf = self.buf[-8:]
                    return out
                self.buf = self.buf[i + 8 :]
                self.inside = False
            else:
                i = self.buf.find("<think>")
                if i < 0:
                    keep = 6
                    if len(self.buf) > keep:
                        out += self.buf[:-keep]
                        self.buf = self.buf[-keep:]
                    return out
                out += self.buf[:i]
                self.buf = self.buf[i + 7 :]
                self.inside = True

    def flush(self) -> str:
        out = "" if self.inside else self.buf
        self.buf = ""
        return out


class Ollama:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.url = cfg.get("ollama_url", "http://127.0.0.1:11434").rstrip("/")
        self.http = httpx.Client(timeout=httpx.Timeout(None, connect=5.0))
        self._cache = (0.0, None)

    def tags(self):
        r = self.http.get(self.url + "/api/tags", timeout=5)
        r.raise_for_status()
        return r.json().get("models", [])

    def pick(self, force: bool = False) -> dict:
        """Find the normal and the uncensored Gemma. Config can override with exact names."""
        now = time.time()
        if not force and self._cache[1] and now - self._cache[0] < 15:
            return self._cache[1]
        try:
            models = self.tags()
        except Exception:
            return self._cache[1] or {"normal": None, "wild": None, "error": True}
        names = [m["name"] for m in sorted(models, key=lambda m: m.get("modified_at", ""), reverse=True)]

        def is_wild(n):
            return any(k in n.lower() for k in WILD_KEYWORDS)

        gemma = [n for n in names if "gemma" in n.lower()]
        normal = next((n for n in gemma if not is_wild(n)), None)
        wild = next((n for n in gemma if is_wild(n)), None) or next((n for n in names if is_wild(n)), None)
        want = self.cfg.get("models", {})
        if want.get("normal", "auto") != "auto":
            normal = want["normal"]
        if want.get("wild", "auto") != "auto":
            wild = want["wild"]
        res = {"normal": normal, "wild": wild, "error": False}
        self._cache = (now, res)
        return res

    def model_for(self, mode: str):
        picked = self.pick()
        primary, other = ("wild", "normal") if mode == "wild" else ("normal", "wild")
        return picked.get(primary) or picked.get(other)

    def stream_chat(self, model: str, messages: list, cancel):
        payload = {
            "model": model,
            "messages": messages,
            "stream": True,
            "think": False,
            "keep_alive": self.cfg.get("keep_alive", "10m"),
            "options": {
                "num_ctx": self.cfg.get("num_ctx", 4096),
                "temperature": self.cfg.get("temperature", 0.7),
            },
        }
        flt = ThinkFilter()
        for attempt in (0, 1):
            with self.http.stream("POST", self.url + "/api/chat", json=payload) as r:
                if r.status_code == 400 and attempt == 0 and "think" in payload:
                    body = r.read().decode("utf-8", "ignore").lower()
                    if "think" in body:  # model has no thinking support: retry without the flag
                        payload.pop("think")
                        continue
                if r.status_code != 200:
                    body = r.read().decode("utf-8", "ignore")[:200]
                    raise RuntimeError(f"Ollama returned {r.status_code}: {body}")
                for line in r.iter_lines():
                    if cancel.is_set():
                        return
                    if not line:
                        continue
                    obj = json.loads(line)
                    piece = obj.get("message", {}).get("content", "")
                    if piece:
                        out = flt.feed(piece)
                        if out:
                            yield out
                    if obj.get("done"):
                        break
                tail = flt.flush()
                if tail:
                    yield tail
                return

    def warm(self, model: str):
        self.http.post(self.url + "/api/generate",
                       json={"model": model, "prompt": "", "keep_alive": self.cfg.get("keep_alive", "10m")},
                       timeout=300)

    def unload_all(self):
        r = self.http.get(self.url + "/api/ps", timeout=5)
        for m in r.json().get("models", []):
            self.http.post(self.url + "/api/generate",
                           json={"model": m["name"], "keep_alive": 0}, timeout=30)
