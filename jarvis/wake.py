"""Always-on wake word: say "hey Jarvis" (or just "Jarvis") and it starts listening.

Uses openWakeWord with its built-in hey_jarvis model on the CPU (onnx). Very light.
"""
import threading
import time

import numpy as np


class WakeWord:
    def __init__(self, cfg: dict, on_wake, device_fn, is_idle, on_clap=None):
        self.cfg = cfg.get("wake", {})
        self.on_wake = on_wake
        self.on_clap = on_clap
        cc = cfg.get("clap", {})
        self.clap_on = bool(cc.get("enabled", True)) and on_clap is not None
        self.clap_peak = float(cc.get("peak", 0.45))  # 0..1 of full scale, how loud a clap must be
        self.claps, self._bg, self._loud = [], 0.01, 0
        self._busy_until = 0.0
        self.device_fn = device_fn
        self.is_idle = is_idle
        self.enabled = bool(self.cfg.get("enabled", True))
        self.threshold = float(self.cfg.get("threshold", 0.5))
        self.model = None
        self.err = ""
        self._last = 0.0

    def start(self):
        if not self.enabled:
            return
        threading.Thread(target=self._run, daemon=True).start()

    def _load(self):
        import openwakeword
        from openwakeword.model import Model

        try:
            openwakeword.utils.download_models(model_names=["hey_jarvis"])
        except Exception as e:
            print("[wake] model download skipped:", e)
        self.model = Model(wakeword_models=["hey_jarvis"], inference_framework="onnx")

    def _clap(self, x):
        """Two sharp claps 0.15-0.8 s apart = double clap. A clap is a loud, short spike over the room noise."""
        f = x.astype(np.float32) / 32768.0
        peak, rms = float(np.max(np.abs(f))), float(np.sqrt(np.mean(f * f)))
        now = time.time()
        spike = peak >= self.clap_peak and rms > 5 * self._bg and peak > 4 * rms
        if self.cfg.get("clap_debug") and peak >= 0.12 and now - getattr(self, "_dbg", 0) > 0.05:
            self._dbg = now
            print(f"[clap?] peak {peak:.2f} rms {rms:.3f} crest {peak / max(rms, 1e-6):.1f} "
                  f"room {self._bg:.3f} -> {'SPIKE' if spike else 'no'}")
        if spike:
            self._loud += 1
            self._cpeak = peak
        else:
            if 0 < self._loud <= 2:  # it was short: a clap, not talking or music
                self.claps = [t for t in self.claps if now - t < 1.0] + [now]
                if len(self.claps) >= 2 and 0.15 <= self.claps[-1] - self.claps[-2] <= 0.8 \
                        and now - self._last > 3.0:
                    self._last, self.claps = now, []
                    print(f"[wake] double clap (peak {getattr(self, '_cpeak', 0):.2f})")
                    threading.Thread(target=self.on_clap, daemon=True).start()
            elif self._loud > 2:
                self.claps = []
            self._loud = 0
            self._bg = 0.97 * self._bg + 0.03 * max(rms, 0.002)

    def _run(self):
        try:
            import sounddevice as sd

            self._load()
        except Exception as e:
            self.err = str(e)
            print("[wake] wake word unavailable:", e, "- the hotkey still works.")
            return
        print('[wake] Listening for "hey Jarvis".')
        chunk = 1280  # 80 ms at 16 kHz, what openWakeWord expects
        while True:
            try:
                with sd.InputStream(samplerate=16000, channels=1, dtype="int16", blocksize=chunk,
                                    device=self.device_fn()) as st:
                    while True:
                        data, _ = st.read(chunk)
                        if self.clap_on:
                            if self.is_idle() and time.time() - self._busy_until > 0:
                                self._clap(np.squeeze(data))
                            else:  # Jarvis is talking/playing: his own sound must not count as claps
                                self.claps, self._loud = [], 0
                        if not self.is_idle():
                            self._busy_until = time.time() + 3.0
                        if not self.is_idle():
                            self.model.reset()
                            continue
                        scores = self.model.predict(np.squeeze(data))
                        s = max(scores.values()) if scores else 0.0
                        if s >= self.threshold and time.time() - self._last > 2.0:
                            self._last = time.time()
                            self.model.reset()
                            print(f"[wake] heard the wake word ({s:.2f})")
                            threading.Thread(target=self.on_wake, daemon=True).start()
            except Exception as e:
                print("[wake] microphone error, retrying in 3 s:", e)
                time.sleep(3)
