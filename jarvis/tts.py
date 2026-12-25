"""Text to speech: Kokoro (English, local, CPU) with the Windows built-in voices for Dutch/other."""
import os
import re
import tempfile
from pathlib import Path

import numpy as np

_CYR = re.compile("[\u0400-\u04FF]")

BASE = Path(__file__).resolve().parent.parent


class TTS:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.kokoro = None
        self.ready = False
        self.warned = False
        self.piper = None
        self.piper_err = None

    def _load_piper(self):
        """Russian voice (Piper). Loaded on first use so English start-up stays fast."""
        if self.piper is not None or self.piper_err:
            return self.piper
        try:
            from piper import PiperVoice

            f = self.cfg.get("russian_model", "models/ru_RU-dmitri-medium.onnx")
            path = BASE / f
            if not path.exists():
                raise FileNotFoundError(f"{f} is missing. Run Setup-Nova.bat again.")
            self.piper = PiperVoice.load(str(path), config_path=str(path) + ".json")
        except Exception as e:
            self.piper_err = str(e)
            print("Russian voice (Piper) not available:", e)
        return self.piper

    def _piper_synth(self, text: str):
        v = self._load_piper()
        if v is None:
            return None
        try:
            sr = int(v.config.sample_rate)
            scale = float(self.cfg.get("russian_length_scale", 1.12))
            if hasattr(v, "synthesize_stream_raw"):  # piper-tts 1.2
                raw = b"".join(v.synthesize_stream_raw(text, length_scale=scale))
                data = np.frombuffer(raw, dtype=np.int16).astype(np.float32) / 32768.0
            else:  # piper-tts 1.3+
                from piper import SynthesisConfig

                chunks = v.synthesize(text, syn_config=SynthesisConfig(length_scale=scale))
                data = np.concatenate([c.audio_float_array for c in chunks]).astype(np.float32)
            # Playing slightly slower than recorded drops the pitch: deeper, rougher, more menace.
            sr = int(sr * float(self.cfg.get("russian_pitch", 0.9)))
            pad = np.zeros(int(sr * 0.1), dtype=np.float32)
            return np.concatenate([data, pad]), sr
        except Exception as e:
            print("Piper synth error:", e)
            return None

    def load(self):
        try:
            from kokoro_onnx import Kokoro

            model = BASE / self.cfg.get("model_file", "models/kokoro-v1.0.int8.onnx")
            voices = BASE / self.cfg.get("voices_file", "models/voices-v1.0.bin")
            if model.exists() and voices.exists():
                self.kokoro = Kokoro(str(model), str(voices))
        except Exception as e:  # keep going with the Windows voice
            print("Kokoro failed to load:", e)
        if self.kokoro is not None:
            try:                            # the first sentence is always slow, so get that over with
                self.kokoro.create("Systems online.", voice=self.cfg.get("voice", "bm_george"), lang="en-gb")
            except Exception as e:
                print("Voice warm-up:", e)
        self.ready = True  # SAPI fallback is always attempted

    # short lines come back all the time ("Yes?", "Opening Spotify."): keep their sound, so the next time is instant
    def _kept(self, text):
        if len(text) > 60:
            return None
        import hashlib
        k = f"{self.cfg.get('voice', 'bm_george')}|{self.cfg.get('speed', 1.05)}|{self.cfg.get('model_file', '')}|{text}"
        return BASE / "cache" / "voice" / (hashlib.sha1(k.encode()).hexdigest() + ".npy")

    def _keep(self, text, samples, sr):
        f = self._kept(text)
        if not f or sr != 24000:
            return
        try:
            f.parent.mkdir(parents=True, exist_ok=True)
            tmp = f.with_name(f.stem + ".tmp.npy")
            np.save(tmp, (np.clip(samples, -1, 1) * 32767).astype(np.int16))
            tmp.replace(f)
            old = sorted(f.parent.glob("*.npy"), key=lambda p: p.stat().st_mtime)
            for p in old[:-400]:
                p.unlink(missing_ok=True)
        except OSError as e:
            print("Voice cache:", e)

    def synth(self, text: str, lang: str):
        """Returns (float32 samples, sample_rate) or None."""
        if lang == "ru" or _CYR.search(text):
            res = self._piper_synth(text)
            return res if res is not None else self._sapi(text, "ru")
        use_kokoro = self.kokoro is not None and (lang == "en" or not self.cfg.get("dutch_fallback", True))
        if use_kokoro:
            try:
                f = self._kept(text)
                if f and f.exists():
                    d = np.load(f)
                    os.utime(f)
                    return d.astype(np.float32) / 32767, 24000
            except Exception as e:
                print("Voice cache:", e)
            try:
                voice = self.cfg.get("voice", "bm_george")
                accent = "en-gb" if voice.startswith("b") else "en-us"
                samples, sr = self.kokoro.create(
                    text, voice=voice, speed=float(self.cfg.get("speed", 1.05)), lang=accent
                )
                pad = np.zeros(int(sr * 0.08), dtype=np.float32)
                out = np.concatenate([np.asarray(samples, dtype=np.float32), pad])
                self._keep(text, out, sr)
                return out, sr
            except Exception as e:
                print("Kokoro synth error:", e)
        res = self._sapi(text, lang)
        if res is None and self.kokoro is not None and not use_kokoro:
            # no Windows voice for this language: rather an accent than silence
            try:
                samples, sr = self.kokoro.create(text, voice=self.cfg.get("voice", "bm_george"),
                                                 speed=float(self.cfg.get("speed", 1.05)), lang="en-gb")
                return np.asarray(samples, dtype=np.float32), sr
            except Exception as e:
                print("Kokoro fallback error:", e)
        return res

    def _ps_sapi(self, text: str, lang: str):
        """Windows' own voices through PowerShell (System.Speech): works without pyttsx3."""
        import subprocess
        import soundfile as sf

        culture = {"nl": "nl-NL", "en": "en-GB", "ru": "ru-RU"}.get(lang, "en-US")
        fd, wav = tempfile.mkstemp(suffix=".wav")
        os.close(fd)
        fd, txt = tempfile.mkstemp(suffix=".txt")
        os.close(fd)
        try:
            Path(txt).write_text(text, encoding="utf-8")
            ps = ("Add-Type -AssemblyName System.Speech; $s = New-Object System.Speech.Synthesis.SpeechSynthesizer; "
                  f"$v = $s.GetInstalledVoices() | Where-Object {{ $_.VoiceInfo.Culture.Name -eq '{culture}' }} | "
                  "Select-Object -First 1; if ($v) { $s.SelectVoice($v.VoiceInfo.Name) }; $s.Rate = 1; "
                  f"$s.SetOutputToWaveFile('{wav}'); $s.Speak([IO.File]::ReadAllText('{txt}')); $s.Dispose()")
            subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", ps], timeout=30,
                           capture_output=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
            data, sr = sf.read(wav, dtype="float32")
            if data.ndim > 1:
                data = data.mean(axis=1)
            return (data, sr) if len(data) else None
        finally:
            for f in (wav, txt):
                try:
                    os.remove(f)
                except Exception:
                    pass

    def _sapi(self, text: str, lang: str):
        try:
            import pyttsx3  # noqa: F401
        except ImportError:
            try:
                return self._ps_sapi(text, lang)
            except Exception as e:
                if not self.warned:
                    print("No voice available:", e)
                    self.warned = True
                return None
        try:
            import pyttsx3
            import soundfile as sf

            eng = pyttsx3.init()
            want = {"nl": ("dutch", "nederlands", "nl-nl", "nl-be"), "en": ("english", "en-gb", "en-us"), "ru": ("russian", "pavel", "irina", "ru-ru")}.get(
                lang, ()
            )
            for v in eng.getProperty("voices"):
                blob = (v.name + " " + str(getattr(v, "languages", "")) + " " + v.id).lower()
                if any(w in blob for w in want):
                    eng.setProperty("voice", v.id)
                    break
            eng.setProperty("rate", 185)
            fd, path = tempfile.mkstemp(suffix=".wav")
            os.close(fd)
            try:
                eng.save_to_file(text, path)
                eng.runAndWait()
                data, sr = sf.read(path, dtype="float32")
            finally:
                try:
                    eng.stop()
                    os.remove(path)
                except Exception:
                    pass
            if data.ndim > 1:
                data = data.mean(axis=1)
            return data, sr
        except Exception as e:
            if not self.warned:
                print("No voice available:", e)
                self.warned = True
            return None
