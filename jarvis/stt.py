"""Speech to text on this PC, for when Groq is out, refuses the connection, or you want nothing to leave the house.

First choice is Parakeet (NVIDIA, CC-BY-4.0, 25 languages) through sherpa-onnx: about ten times faster than you talk on a normal processor.
It is 490 MB, so it comes in the background the first time it's needed. Until then, and if it doesn't work here, Whisper does the job.
"""
import hashlib
import os
import shutil
import tarfile
import threading
import time
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
EARS = BASE / "models" / "ears"
URL = "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2"
SHA = "45894326b0394a80b928be7f80dad937e94275acd0ebbd8de356c95f4d539f9d"
FILES = ("encoder.int8.onnx", "encoder.int8.weights", "decoder.int8.onnx", "joiner.int8.onnx", "tokens.txt")
DUTCH = {"de", "het", "een", "ik", "je", "is", "van", "op", "zet", "doe", "wat", "waar", "speel", "naar", "niet", "maar", "ook", "mijn", "aan", "uit"}


class STT:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.model = self.fast = None
        self.ready = False
        self.getting = False
        self._lock = threading.Lock()
        self.threads = int(cfg.get("threads", 0)) or max(4, min(8, (os.cpu_count() or 8) // 2))

    def load(self):
        with self._lock:
            if self.ready:
                return
            if self.cfg.get("engine", "auto") != "whisper" and all((EARS / f).exists() for f in FILES):
                try:
                    self._load_fast()
                    return
                except Exception as e:
                    print("[ears] the fast one doesn't work here:", type(e).__name__, str(e)[:160])
            from faster_whisper import WhisperModel
            self.model = WhisperModel(self.cfg.get("model", "small"), device=self.cfg.get("device", "cpu"), compute_type=self.cfg.get("compute_type", "int8"), cpu_threads=self.threads)
            self.ready = True
        if self.cfg.get("engine", "auto") != "whisper" and not self.fast:
            self.improve()

    def _load_fast(self):
        import sherpa_onnx
        t = time.time()
        f = lambda n: str(EARS / n)  # noqa: E731
        self.fast = sherpa_onnx.OfflineRecognizer.from_transducer(encoder=f("encoder.int8.onnx"), decoder=f("decoder.int8.onnx"), joiner=f("joiner.int8.onnx"), tokens=f("tokens.txt"),
                                                                  num_threads=self.threads, model_type="nemo_transducer")
        import numpy as np
        self._hear(np.zeros(16000, "float32"))          # the first time is always slow
        self.ready, self.model = True, None
        print(f"[ears] Parakeet ready in {time.time() - t:.1f} s")

    def improve(self):
        """Get the fast model in the background."""
        if self.getting:
            return
        self.getting = True
        threading.Thread(target=self._get, daemon=True).start()

    def _get(self):
        tmp = BASE / "cache" / "ears.tar.bz2"
        try:
            import sherpa_onnx  # noqa: F401 - no use downloading without it
            if shutil.disk_usage(BASE).free < 3e9:
                return print("[ears] not enough disk space for the fast one")
            if not all((EARS / f).exists() for f in FILES):
                import httpx
                print("[ears] getting a faster speech model (490 MB) in the background")
                tmp.parent.mkdir(exist_ok=True)
                h = hashlib.sha256()
                with httpx.stream("GET", URL, follow_redirects=True, timeout=60) as r, open(tmp, "wb") as f:
                    r.raise_for_status()
                    for b in r.iter_bytes(1 << 20):
                        h.update(b)
                        f.write(b)
                if h.hexdigest() != SHA:
                    raise RuntimeError("the download is damaged")
                new = EARS.with_name("ears-new")
                shutil.rmtree(new, ignore_errors=True)
                new.mkdir(parents=True)
                with tarfile.open(tmp, "r:bz2") as t:
                    for m in t:
                        n = os.path.basename(m.name)
                        if m.isfile() and n in FILES:
                            with open(new / n, "wb") as f:
                                shutil.copyfileobj(t.extractfile(m), f)
                shutil.rmtree(EARS, ignore_errors=True)
                new.rename(EARS)
            with self._lock:
                self._load_fast()
        except Exception as e:
            print("[ears] stays with Whisper:", type(e).__name__, str(e)[:160])
        finally:
            tmp.unlink(missing_ok=True)
            self.getting = False

    def _hear(self, audio) -> str:
        s = self.fast.create_stream()
        s.accept_waveform(16000, audio)
        self.fast.decode_stream(s)
        return s.result.text.strip()

    def transcribe(self, audio):
        """audio: float32 mono, 16 kHz. Returns (text, language_code)."""
        if self.fast:
            text = self._hear(audio)
            w = text.lower().replace(".", "").replace(",", "").split()
            return text, "nl" if sum(x in DUTCH for x in w) * 3 >= max(1, len(w)) else "en"
        segments, info = self.model.transcribe(audio, language=self.cfg.get("language"), beam_size=1, vad_filter=True, condition_on_previous_text=False)
        return " ".join(s.text.strip() for s in segments).strip(), info.language
