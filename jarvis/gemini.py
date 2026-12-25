"""Google Gemini (free tier from aistudio.google.com) as a second brain next to Groq.

Same interface as Groq.write / write_stream / last_reasoning, plus search() that answers with Google Search
grounding. The model is picked at runtime from the models the key can use (newest 'flash'), so a renamed or
retired model doesn't break anything. Key: "gemini" in keys.json."""
import json
import re
import threading
import time
from pathlib import Path

import httpx

BASE = Path(__file__).resolve().parent.parent
resting = {}                  # "search" or a model name -> not before this time


def rest(what, status=0, text=""):
    """Out of quota or too slow: leave it alone for a while instead of making you wait again. A day limit rests longer."""
    s = 3600 if status == 429 and re.search(r"per ?day|daily", text, re.I) else 120 if status == 429 else 300
    resting[what] = time.time() + s
    print(f"[gemini] {what} rests for {s // 60} min")


def rests(what) -> bool:
    return resting.get(what, 0) > time.time()


API = "https://generativelanguage.googleapis.com/v1beta"
COUNT_FILE = BASE / "logs" / "gemini_usage.json"


def load_key() -> str:
    try:
        return json.loads((BASE / "keys.json").read_text(encoding="utf-8")).get("gemini", "").strip()
    except Exception:
        return ""


class Gemini:
    def __init__(self, cfg: dict):
        g = (cfg or {}).get("gemini", {}) or {}
        self.key = load_key()
        self.want = g.get("model", "")  # optional fixed model id, else auto
        self.http = httpx.Client(timeout=httpx.Timeout(90.0, connect=8.0))
        self.model = None
        self.lite = None          # the fastest one, for when the normal model is busy
        self._tl = threading.local()
        self.blocked_until = 0.0
        self.count = self._load_count()

    @property
    def ready(self) -> bool:
        return bool(self.key) and self.blocked_until < time.time()

    def _h(self):
        return {"x-goog-api-key": self.key, "Content-Type": "application/json"}

    # ---------------------------------------------------------------- usage counter (Gemini sends no quota headers)
    def _load_count(self):
        try:
            d = json.loads(COUNT_FILE.read_text(encoding="utf-8"))
            if d.get("day") == time.strftime("%Y-%m-%d"):
                return d
        except Exception:
            pass
        return {"day": time.strftime("%Y-%m-%d"), "requests": 0, "tokens": 0}

    def _counted(self, data):
        if self.count.get("day") != time.strftime("%Y-%m-%d"):
            self.count = {"day": time.strftime("%Y-%m-%d"), "requests": 0, "tokens": 0}
        self.count["requests"] += 1
        try:
            self.count["tokens"] += int((data.get("usageMetadata") or {}).get("totalTokenCount") or 0)
        except Exception:
            pass
        try:
            COUNT_FILE.parent.mkdir(exist_ok=True)
            COUNT_FILE.write_text(json.dumps(self.count), encoding="utf-8")
        except Exception:
            pass

    def usage(self):
        return {"requests_today": self.count.get("requests", 0), "tokens_today": self.count.get("tokens", 0),
                "model": self.model or self.want or "?", "blocked": self.blocked_until > time.time()}

    # ---------------------------------------------------------------- model choice
    def pick_model(self):
        if self.model:
            return self.model
        if self.want:
            self.model = self.want
            return self.model
        try:
            r = self.http.get(API + "/models", headers=self._h(), params={"pageSize": 200}, timeout=8.0)
            names = [m["name"].split("/")[-1] for m in r.json().get("models", [])
                     if "generateContent" in (m.get("supportedGenerationMethods") or [])]
        except Exception as e:
            print("[gemini] model list failed:", e)
            names = []
        flash = [n for n in names if "flash" in n and not re.search(r"lite|image|tts|live|audio|exp|preview|thinking", n)]
        flash = flash or [n for n in names if "flash" in n and not re.search(r"image|tts|live|audio", n)]

        lite = [n for n in names if "flash-lite" in n and not re.search(r"image|tts|live|audio|exp|preview", n)]

        def ver(n):
            m = re.search(r"(\d+(?:\.\d+)?)", n)
            return (float(m.group(1)) if m else 0, "latest" in n)
        self.model = sorted(flash, key=ver)[-1] if flash else "gemini-flash-latest"
        self.lite = sorted(lite, key=ver)[-1] if lite else "gemini-flash-lite-latest"
        print("[gemini] using", self.model)
        return self.model

    def last_reasoning(self) -> str:
        return getattr(self._tl, "reasoning", "") or ""

    # ---------------------------------------------------------------- calls
    @staticmethod
    def _convert(messages):
        system = "\n\n".join(m["content"] for m in messages if m["role"] == "system")
        contents = [{"role": "model" if m["role"] == "assistant" else "user", "parts": [{"text": m["content"]}]}
                    for m in messages if m["role"] != "system"]
        return system, contents

    def _body(self, messages, max_tokens, json_mode=False, search=False):
        system, contents = self._convert(messages)
        body = {"contents": contents,
                "generationConfig": {"temperature": 0.4, "maxOutputTokens": max_tokens,
                                     "thinkingConfig": {"includeThoughts": True}}}
        if system:
            body["systemInstruction"] = {"parts": [{"text": system}]}
        if json_mode and not search:
            body["generationConfig"]["responseMimeType"] = "application/json"
        if search:
            body["tools"] = [{"google_search": {}}]
        return body

    def _parse(self, data):
        text, thoughts = "", ""
        for c in data.get("candidates") or []:
            for p in (c.get("content") or {}).get("parts") or []:
                if p.get("thought"):
                    thoughts += p.get("text", "")
                else:
                    text += p.get("text", "")
        return text, thoughts

    def _post(self, body, stream=False):
        model = self.pick_model()
        url = f"{API}/models/{model}:{'streamGenerateContent?alt=sse' if stream else 'generateContent'}"
        return url

    def _err(self, r):
        if r.status_code == 429:
            self.blocked_until = time.time() + 60
        raise RuntimeError(f"gemini {r.status_code}: {r.text[:200]}")

    def write(self, messages, max_tokens=8000, prefer="", json_mode=False, search=False):
        if not self.key:
            raise RuntimeError("no Gemini key")
        body = self._body(messages, max_tokens, json_mode, search)
        r = self.http.post(self._post(body), headers=self._h(), json=body)
        if r.status_code == 400 and "thinking" in r.text.lower():
            body["generationConfig"].pop("thinkingConfig", None)  # model without thinking support
            r = self.http.post(self._post(body), headers=self._h(), json=body)
        if r.status_code >= 400:
            if search and r.status_code in (429, 503):
                rest("search", r.status_code, r.text)
            self._err(r)
        data = r.json()
        self._counted(data)
        text, thoughts = self._parse(data)
        self._tl.reasoning = thoughts
        if search:
            self._tl.sources = [
                {"title": (ch.get("web") or {}).get("title", ""), "url": (ch.get("web") or {}).get("uri", "")}
                for c in data.get("candidates") or []
                for ch in ((c.get("groundingMetadata") or {}).get("groundingChunks") or [])]
        return text.strip()

    def write_stream(self, messages, on_delta, max_tokens=8000, prefer=""):
        if not self.key:
            raise RuntimeError("no Gemini key")
        body = self._body(messages, max_tokens)
        text, thoughts, last = "", "", {}
        with self.http.stream("POST", self._post(body, True), headers=self._h(), json=body) as r:
            if r.status_code >= 400:
                r.read()
                self._err(r)
            for line in r.iter_lines():
                if not line.startswith("data: "):
                    continue
                try:
                    d = json.loads(line[6:])
                except Exception:
                    continue
                last = d
                t, th = self._parse(d)
                thoughts += th
                if t:
                    text += t
                    on_delta(text)
        self._counted(last)
        self._tl.reasoning = thoughts
        return text.strip()

    def look(self, png_bytes: bytes, prompt: str, max_tokens=2000) -> str:
        """Vision: send a screenshot plus a question."""
        import base64
        body = {"contents": [{"role": "user", "parts": [
                    {"inline_data": {"mime_type": "image/png", "data": base64.b64encode(png_bytes).decode()}},
                    {"text": prompt}]}],
                "generationConfig": {"temperature": 0.3, "maxOutputTokens": max_tokens,
                                     "responseMimeType": "application/json"}}
        r = self.http.post(self._post(body), headers=self._h(), json=body)
        if r.status_code >= 400:
            self._err(r)
        data = r.json()
        self._counted(data)
        return self._parse(data)[0].strip()

    def glance(self, jpg: bytes, prompt: str, wait=11.0) -> str:
        """A quick look at a picture, for when someone is waiting. Little thinking, and on to the fast model when the first is slow or busy."""
        import base64
        self.pick_model()
        part = [{"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(jpg).decode()}}, {"text": prompt}]
        last = None
        two = list(dict.fromkeys(m for m in (self.model, self.lite) if m))
        for model in [m for m in two if not rests(m)] or two[-1:]:
            t, slow = time.time(), max(wait, 20.0) if model == two[-1] else wait        # after the last one there is nothing left, so give it time
            for think in ({"thinkingLevel": "low"}, None):
                conf = {"temperature": 0.3, "maxOutputTokens": 2000, "responseMimeType": "application/json"}
                if think:
                    conf["thinkingConfig"] = think
                try:
                    r = self.http.post(f"{API}/models/{model}:generateContent", headers=self._h(), timeout=httpx.Timeout(slow, connect=5.0),
                                       json={"contents": [{"role": "user", "parts": part}], "generationConfig": conf})
                    if r.status_code == 400 and think and "thinking" in r.text.lower():
                        continue            # this model doesn't know that setting
                    if r.status_code >= 400:
                        if r.status_code in (429, 503):
                            rest(model, r.status_code, r.text)
                        raise RuntimeError(f"HTTP {r.status_code}: {r.text[:120]}")
                    self._counted(r.json())
                    text = self._parse(r.json())[0].strip()
                    if not text:
                        raise RuntimeError("empty answer")
                    print(f"[gemini] {model} looked at a picture in {time.time() - t:.1f} s")
                    return text
                except Exception as e:
                    last = e
                    if isinstance(e, httpx.TimeoutException):
                        rest(model)
                    print(f"[gemini] {model} gave up after {time.time() - t:.1f} s: {str(e)[:140]}")
                    break
        raise last

    def sources(self):
        return getattr(self._tl, "sources", []) or []
