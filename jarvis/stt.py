"""Speech to text with faster-whisper, on the CPU so the GPU stays free for the LLM."""


class STT:
    def __init__(self, cfg: dict):
        self.cfg = cfg
        self.model = None
        self.ready = False

    def load(self):
        from faster_whisper import WhisperModel

        self.model = WhisperModel(
            self.cfg.get("model", "small"),
            device=self.cfg.get("device", "cpu"),
            compute_type=self.cfg.get("compute_type", "int8"),
        )
        self.ready = True

    def transcribe(self, audio):
        """audio: float32 mono, 16 kHz. Returns (text, language_code)."""
        segments, info = self.model.transcribe(
            audio,
            language=self.cfg.get("language"),
            beam_size=1,
            vad_filter=True,
            condition_on_previous_text=False,
        )
        text = " ".join(s.text.strip() for s in segments).strip()
        return text, info.language
