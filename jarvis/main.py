"""JARVIS: background voice assistant with a Rainmeter widget. Run with Start-Jarvis.bat."""
import asyncio
import json
import os
import re
import queue
import subprocess
import sys
import threading
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parent.parent

# Started hidden (pythonw): no console, so write everything to logs/jarvis.log
if sys.stdout is None or "pythonw" in sys.executable.lower():
    (BASE / "logs").mkdir(exist_ok=True)
    _log = open(BASE / "logs" / "jarvis.log", "w", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = _log
    print("[jarvis] starting", time.strftime("%H:%M:%S"))
sys.path.insert(0, str(Path(__file__).resolve().parent))


import actions  # noqa: E402
import audio  # noqa: E402
import cues as cuesmod  # noqa: E402
import agent  # noqa: E402
import desktop  # noqa: E402
from groq_brain import Groq, OutOfQuota  # noqa: E402
from wake import WakeWord  # noqa: E402
import stats  # noqa: E402
from llm import Ollama  # noqa: E402
from router import route  # noqa: E402
from stt import STT  # noqa: E402
from textutil import chunks, clean_for_speech, guess_lang, pop_sentences  # noqa: E402
from tts import TTS  # noqa: E402

try:
    import sounddevice as sd
    SD_ERR = ""
except Exception as e:  # no PortAudio / no audio device
    sd = None
    SD_ERR = str(e)

TEST_MODE = bool(os.environ.get("NOVA_TEST"))  # tests: skip loading speech models and audio


def load_config() -> dict:
    c = json.loads((BASE / "config.json").read_text(encoding="utf-8"))
    if (c.get("wake") or {}).get("auto_stop_silence_sec") == 1.2:      # the old standard, needlessly slow
        c["wake"]["auto_stop_silence_sec"] = 0.8
    return c


class Hub:
    """Sends events to the NOTFOUND Jarvis widget (and the island) through Rainmeter."""

    last = {"user": "", "reply": ""}
    listeners = []  # e.g. the Discord bot

    def emit(self, msg: dict):
        t = msg.get("type")
        for fn in list(Hub.listeners):
            try:
                fn(msg)
            except Exception as e:
                print("[jarvis] listener failed:", e)
        if t == "user":
            Hub.last = {"user": msg.get("text", ""), "reply": ""}
        elif t in ("assistant", "subtitle"):
            Hub.last["reply"] = msg.get("text", "")
        try:
            if t == "user":
                desktop.widget_user(msg.get("text", ""))
            elif t == "assistant":
                desktop.widget_reply(msg.get("text", ""))
            elif t == "subtitle":
                desktop.widget_reply(msg.get("text", ""))
            elif t == "notice":
                desktop.widget_notice(msg.get("text", ""))
        except Exception as e:
            print("[jarvis] widget update failed:", e)


JUNK = ("thanks for watching", "thank you for watching", "ondertitels", "subtitles by",
        "amara.org", "bedankt voor het kijken")

BASE_PROMPT = (
    "You are {name}, a voice assistant on the user's PC. Your replies are spoken "
    "aloud, so answer in one to three short sentences unless asked for more, in plain spoken "
    "language: no markdown, no lists, no emoji, no asterisks. Be direct, dry and a little witty. "
    "Always reply in English, even when the user speaks Dutch (only boss mode uses Russian). If you don't know something, say so "
    "instead of guessing."
)
BOSS_PROMPT = (
    " BOSS MODE: always answer in Russian, written in Cyrillic, whatever language the user speaks. "
    "You are an old-school Russian mafia boss (авторитет): slow, calm, fatherly and quietly menacing, "
    "with dry black humour. Call the user 'друг мой' or 'братишка'. Talk about favours, respect and "
    "'business', never about real violence or real crimes. Keep it to one to three short sentences."
)
BOSS_ON = re.compile(r"(speak|talk|go|switch to|praat|spreek)\s+(in\s+)?russian|russian mode|boss mode|"
                     r"praat russisch|spreek russisch|говори по[- ]?русски|русский режим|"
                     r"mafia boss|russian mafia|\bdon\b mode", re.I)
BOSS_OFF = re.compile(r"(speak|talk|back to|switch to|praat|spreek)\s+(in\s+)?(english|engels)|"
                      r"english mode|boss mode off|stop (the )?boss|no more russian|"
                      r"говори по[- ]?английски", re.I)
WILD_PROMPT = (
    " Safeties are off: speak frankly and bluntly, and skip disclaimers and lectures. "
    "You are chat only in this mode and cannot control the PC."
)


class Assistant:
    def __init__(self, cfg: dict, hub: Hub):
        self.cfg, self.hub = cfg, hub
        self.cues = cuesmod.Cues(str(BASE / "cues.json"), str(BASE / "logs" / "cues.log"))
        self._duck_target = None
        self.name = cfg.get("assistant_name", "Nova")
        self.state = "loading"
        self.mode = "normal"
        self.history: list = []
        self.gen = 0
        self.cancel = threading.Event()
        self.lock = threading.RLock()
        self.rec: list = []
        self.in_stream = None
        self.heard = False
        self.last_voice = 0.0
        self.rec_t0 = 0.0
        self._stopping = False
        self.pending = None  # (actions, reply, expires_at)
        self.input_name = "default microphone"
        self.reply_lang = "en"
        self.boss = False
        self.llm = Ollama(cfg)
        self.groq = Groq(cfg)
        self.auto_stop = False
        self._island_text = ""
        self.stt = STT(cfg.get("stt", {}))
        self.tts = TTS(cfg.get("tts", {}))
        self.voice_warned = False

    # ---- events to the UI ------------------------------------------------------
    def set_state(self, state: str, gen=None):
        if gen is not None and gen != self.gen:
            return
        changed = state != self.state
        self.state = state
        self.hub.emit({"type": "state", "state": state})
        if changed or state == "speaking":
            try:
                desktop.status(state, self._island_text if state != "listening" else "")
            except Exception:
                pass

    def notice(self, text: str):
        print("[jarvis]", text)
        self.hub.emit({"type": "notice", "text": text})

    def snapshot(self) -> dict:
        return {"type": "hello", "name": self.name, "hotkey": self.cfg.get("hotkey", "right ctrl"),
                "mode": self.mode, "state": self.state, "models": self.llm.pick(),
                "mic": sd is not None or TEST_MODE}

    # ---- startup ---------------------------------------------------------------
    def load_models(self):
        if TEST_MODE:
            self.set_state("idle")
            return
        self.set_state("loading")
        self.notice("Loading speech models. The first run downloads them, which can take a few minutes.")
        if not self.groq.ready:
            try:
                self.stt.load()
            except Exception as e:
                self.notice(f"Speech recognition failed to load: {e}.")
        try:
            self.tts.load()
        except Exception as e:
            self.notice(f"Voice failed to load: {e}")
        self.set_state("idle")
        if sd is not None:
            self.input_name = self._device_name(self._resolve_input())
            print(f"[nova] Microphone: {self.input_name}")
        self.notice("Online. Say hey Jarvis.")
        if self.groq.ready and not self.stt.ready and not self.groq.check():
            self.notice("Groq refuses this connection, so I'm slower. If your VPN is on, try it without.")
            try:
                self.stt.load()          # now, instead of while you are waiting for an answer
            except Exception as e:
                self.notice(f"Speech recognition failed to load: {e}.")

    # ---- the hotkey / button ----------------------------------------------------
    def toggle(self, auto=False):
        with self.lock:
            s = self.state
            if s == "listening":
                self._stop_listening()
                return
            if s in ("thinking", "speaking"):
                self._interrupt()
            self._start_listening(auto)

    def wake(self):
        """Wake word heard: listen and stop by itself when you stop talking."""
        if self.state in ("idle",):
            self._island_text = ""
            self.toggle(auto=True)

    def _interrupt(self):
        self.cancel.set()
        self.cancel = threading.Event()
        self.gen += 1
        if sd is not None:
            try:
                sd.stop()
            except Exception:
                pass

    def _start_listening(self, auto=False):
        if sd is None:
            self.notice(f"Microphone support is unavailable: {SD_ERR}")
            return
        if not self.stt.ready and not self.groq.ready:
            self.notice("Speech recognition isn't ready yet. Type instead, or wait a moment.")
            return
        self.gen += 1
        self.rec, self.heard, self._stopping = [], False, False
        self.last_voice = self.rec_t0 = time.time()
        thr = self.cfg.get("silence_threshold", 0.012)
        limit = self.cfg.get("auto_stop_silence_sec", 0)
        wcfg = self.cfg.get("wake", {})
        if auto:
            limit = wcfg.get("auto_stop_silence_sec", 0.8)
        give_up = wcfg.get("no_speech_timeout_sec", 6) if auto else 0

        def cb(indata, frames, tinfo, status):
            x = indata[:, 0].copy()
            self.rec.append(x)
            rms = float(np.sqrt(np.mean(x * x))) if len(x) else 0.0
            self.hub.emit({"type": "level", "v": rms})
            now = time.time()
            if rms > thr:
                self.heard, self.last_voice = True, now
            if ((limit and self.heard and now - self.last_voice > limit) or now - self.rec_t0 > 90
                    or (give_up and not self.heard and now - self.rec_t0 > give_up)) \
                    and not self._stopping:
                self._stopping = True
                threading.Thread(target=self.toggle, daemon=True).start()

        try:
            dev = self._resolve_input()
            self.input_name = self._device_name(dev)
            self.in_stream = sd.InputStream(samplerate=16000, channels=1, dtype="float32",
                                            blocksize=800, callback=cb, device=dev)
            self.in_stream.start()
        except Exception as e:
            self.notice(f"Can't open the microphone: {e}")
            return
        self.set_state("listening")

    def _resolve_input(self):
        """Index of the microphone to use, or None for the Windows default.
        input_device can be an index, a name fragment, or a list of fragments (first hit wins).
        Matching ignores case, spaces and dashes, so "nortec" finds "Nor-Tec Streaming Mic"."""
        want = self.cfg.get("input_device")
        if want in (None, "", []):
            return None
        if isinstance(want, int):
            return want
        wants = want if isinstance(want, list) else [want]
        norm = lambda t: "".join(ch for ch in str(t).lower() if ch.isalnum())
        names = []
        virtual = ("steamstreaming", "stereomix", "virtual", "vbaudio", "cable", "voicemeeter", "soundmapper",
                   "primairestuurprogramma", "primarysounddriver")
        try:
            hosts = sd.query_hostapis()
            for i, d in enumerate(sd.query_devices()):
                if d["max_input_channels"] > 0 and not any(v in norm(d["name"]) for v in virtual):
                    names.append((i, d["name"], hosts[d["hostapi"]]["name"]))
        except Exception:
            names = []
        if not getattr(self, "_mics_listed", False):
            self._mics_listed = True
            print("[nova] Microphones I can see:")
            for i, n, h in names:
                print(f"   {i}: {n}  [{h}]")
        names = [(i, n) for i, n, h in names]
        for w in wants:
            for i, n in names:
                if norm(w) and norm(w) in norm(n):
                    return i
        self.notice(f"No microphone matching {wants}. Using the default one. The console lists the ones I can see.")
        return None

    def _device_name(self, dev):
        try:
            return sd.query_devices(dev if dev is not None else sd.default.device[0])["name"]
        except Exception:
            return "default microphone"

    def _close_stream(self):
        s, self.in_stream = self.in_stream, None
        if s is not None:
            try:
                s.stop()
                s.close()
            except Exception:
                pass

    def _abort_listening(self):
        self._close_stream()
        self.rec = []

    def _stop_listening(self):
        self._close_stream()
        audio = np.concatenate(self.rec) if self.rec else np.zeros(0, dtype=np.float32)
        self.rec = []
        gen, ev = self.gen, self.cancel
        self.set_state("thinking")
        threading.Thread(target=self._process_audio, args=(audio, gen, ev), daemon=True).start()

    def _process_audio(self, audio, gen, ev):
        try:
            dur = len(audio) / 16000
            peak = float(np.max(np.abs(audio))) if len(audio) else 0.0
            rms = float(np.sqrt(np.mean(audio * audio))) if len(audio) else 0.0
            print(f"[nova] Recorded {dur:.1f}s, peak {peak:.4f}, rms {rms:.4f} from '{self.input_name}'")
            if dur < 0.4:
                self.notice("That was too short. Tap once to start, and again when you're done.")
                self.set_state("idle", gen)
                return
            if peak < 0.003:
                self.notice(
                    f"The microphone is silent (peak {peak:.4f}) on '{self.input_name}'. In Windows, open "
                    "Settings > Privacy & security > Microphone and turn on 'Let desktop apps access your "
                    "microphone'. Or pick another mic with input_device in config.json (run List-Mics.bat).")
                self.set_state("idle", gen)
                return
            if peak < float(self.cfg.get("min_speech_peak", 0.04)):
                # nobody really spoke (your voice peaks around 0.25+); boosting this makes Whisper invent words
                print(f"[nova] too quiet to be speech (peak {peak:.4f}), ignored")
                self.set_state("idle", gen)
                return
            if peak < 0.5:  # quiet mic: bring it up so recognition has something to work with
                audio = np.clip(audio * min(30.0, 0.6 / peak), -1.0, 1.0).astype(np.float32)
            text, lang = None, None
            t0 = time.time()
            if self.cfg.get("groq", {}).get("use_for_speech", True) and self.groq.ready and not self.groq.refused():
                try:
                    text, lang = self.groq.transcribe(audio)
                except OutOfQuota:
                    text = None
                except Exception as e:
                    print("[nova] Groq speech failed, using local:", e)
                    text = None
            if text is None:
                if not self.stt.ready:
                    self.notice("Groq speech is unavailable, loading local speech recognition...")
                    self.stt.load()
                text, lang = self.stt.transcribe(audio)
            print(f"[nova] understood in {time.time() - t0:.1f} s")
            self._island_text = text
            low = (text or "").lower().strip(" .!?,")
            filler = low in ("so", "bien", "um", "uh", "uhm", "hmm", "ok", "okay", "you", "yeah", "ja", "nee",
                             "thank you", "thanks", "bye", "the", "and")
            russian_noise = lang == "ru" and not self.boss and not BOSS_ON.search(text or "")
            if russian_noise:
                print(f"[nova] ignored a Russian transcript while not in boss mode: {text!r}")
            if not text or russian_noise or (filler and rms < 0.03) or (rms < 0.02 and any(j in low for j in JUNK)):
                self.notice("I didn't catch that.")
                self.set_state("idle", gen)
                return
            self.handle_text(text, lang, gen, ev)
        except Exception as e:
            self.notice(f"Speech recognition error: {e}")
            self.set_state("idle", gen)

    def submit_text(self, text: str):
        """Typed input from the HUD."""
        text = text.strip()
        if not text:
            return
        with self.lock:
            if self.state == "listening":
                self._abort_listening()
            elif self.state in ("thinking", "speaking"):
                self._interrupt()
            self.gen += 1
            gen, ev = self.gen, self.cancel
        self._island_text = text
        self.set_state("thinking")
        self.handle_text(text, None, gen, ev)

    # ---- understanding ----------------------------------------------------------
    def say(self, text: str):
        """Speak a line outside a conversation turn (timers)."""
        with self.lock:
            gen, ev = self.gen, self.cancel
        self.hub.emit({"type": "assistant", "text": text})
        self.speak_stream(gen, ev, lambda push: push(text))
        if self.state == "speaking":
            self.set_state("idle", gen)

    def handle_text(self, text, lang, gen, ev):
        try:
            # replies are always English (config "reply_language"); Russian only in boss mode
            self.reply_lang = self.cfg.get("reply_language", "en") or lang or guess_lang(text)
            if BOSS_OFF.search(text) and self.boss:
                self.boss = False
                self.reply_lang = "en"
                self.hub.emit({"type": "user", "text": text})
                self.speak_fixed("Fine. Back to English. The boss has left the building.", gen, ev)
                self.set_state("idle", gen)
                return
            if BOSS_ON.search(text):
                self.boss = True
                self.reply_lang = "ru"
                self.hub.emit({"type": "user", "text": text})
                self.speak_fixed("Садись, друг мой. Поговорим о делах. Чем могу помочь?", gen, ev)
                self.hub.emit({"type": "subtitle", "text": "Sit down, my friend. Let's talk business. How can I help?"})
                self.set_state("idle", gen)
                return
            if self.boss:
                self.reply_lang = "ru"
            self.hub.emit({"type": "user", "text": text})
            print(f"[jarvis] heard: {text!r}")
            if self.handle_extras(text, gen, ev):
                return
            pending_ok = bool(self.pending and self.pending[2] > time.time())
            intent = route(text, self.cfg, self.mode, pending_ok)
            if intent.kind not in ("confirm_yes", "confirm_no"):
                self.pending = None

            if intent.kind == "empty":
                # only the wake word ("Hey Jarvis!"): answer and listen for the actual question
                self.speak_fixed("Yes?", gen, ev)
                self.set_state("idle", gen)
                threading.Timer(0.3, self.wake).start()
            elif intent.kind == "mode":
                self.switch_mode(intent.mode, gen, ev)
            elif intent.kind == "confirm_yes":
                acts, reply, _ = self.pending
                self.pending = None
                self.run_actions(acts, reply, gen, ev)
            elif intent.kind == "confirm_no":
                self.pending = None
                self.speak_fixed("Cancelled.", gen, ev)
            elif intent.kind == "blocked":
                self.speak_fixed(intent.reply, gen, ev)
            elif intent.kind == "actions":
                if intent.confirm:
                    self.pending = (intent.actions, intent.reply, time.time() + 20)
                    self.speak_fixed(intent.prompt + " Say yes or no.", gen, ev)
                else:
                    self.run_actions(intent.actions, intent.reply, gen, ev)
            else:
                self.chat(text, gen, ev)
        except Exception as e:
            self.notice(f"Something went wrong: {e}")
            try:
                self.speak_fixed("Something went wrong. Check the console.", gen, ev)
            except Exception:
                pass
        finally:
            self.set_state("idle", gen)

    LOCK_RE = re.compile(r"\b(ont|ver)grendel\w* (de )?widgets|\b(un)?lock (the )?widgets", re.I)

    HOME_RE = re.compile(r"\bwake up\b.*\b(?:daddy|daddys|daddy's|papa|papa's)\s*(?:is\s*)?home\b|"
                         r"\bwordt wakker\b.*\bthuis\b|\bhome protocol\b|\bprotocol home\b", re.I)

    def home_protocol(self, gen=None, ev=None):
        """Double clap or 'wake up, daddy's home': startup sound, lights on, greeting, then listen."""
        if gen is None:
            if self.state not in ("idle",):
                return
            with self.lock:
                gen, ev = self.gen, self.cancel
        hc = self.cfg.get("clap", {})
        try:
            import appapi
            appapi.push("boot")     # the app powers up its reactor along with the startup sound
        except Exception:
            pass
        song = False
        try:
            import songs
            song = songs.fire("clap")       # your own song for this moment, instead of the start sound
        except Exception as e:
            print("[home] song:", e)
        try:
            import soundfile as sf
            snd = BASE / hc.get("sound", "sounds/startup.wav")
            if song:
                ev.wait(6)                  # let it land before he talks over it
            elif snd.exists():
                data, sr = sf.read(str(snd), dtype="float32")
                if data.ndim > 1:
                    data = data.mean(axis=1)
                self.set_state("speaking", gen)
                self._play(data * float(hc.get("volume", 0.8)), sr, ev)
        except Exception as e:
            print("[home] sound:", e)
        if hc.get("lights", True):
            try:
                import lights
                col = hc.get("colour", "")
                act = "colour" if col and col in lights.COLOURS else "on"
                threading.Thread(target=lights.control, args=(act, col), daemon=True).start()
            except Exception as e:
                print("[home] lights:", e)
        try:
            import discord_bot
            discord_bot.notify("👏 Home protocol started on your PC.")
        except Exception:
            pass
        hour = time.localtime().tm_hour
        part = "Good morning" if 5 <= hour < 12 else "Good afternoon" if hour < 18 else "Good evening"
        text = hc.get("greeting", "{part}, sir. Welcome home. All systems are online.").format(part=part)
        # Kokoro (the British voice) only does English; Dutch would fall back to the robotic Windows voice
        self.reply_lang = hc.get("lang", "en")
        self.speak_fixed(text, gen, ev)
        self.set_state("idle", gen)
        if hc.get("listen_after", True):
            threading.Timer(0.3, self.wake).start()

    def handle_extras(self, text, gen, ev) -> bool:
        """Widget lock, new cues and cues, before the normal router. True = handled."""
        if self.HOME_RE.search(text):
            self.home_protocol(gen, ev)
            return True
        m = self.LOCK_RE.search(text)
        if m:
            on = 0 if (m.group(1) or "").lower() == "ont" or m.group(3) else 1
            desktop.core(f"Lock('{on}')")
            self.speak_fixed("Widgets locked." if on else "Widgets unlocked, you can drag them now.", gen, ev)
            return True
        if self.cues.ADD_RE.search(text):
            cue = self.cues.add_from_text(text)
            if cue:
                self.speak_fixed(f"Okay. When you say {cue['triggers'][0]}, I'll say {cue['response']['text']}.", gen, ev)
                return True
        hit = self.cues.match(text)
        if hit:
            self.run_cue(hit.cue, gen, ev)
            return True
        return False

    def run_cue(self, cue, gen, ev):
        resp = cue.get("response", {}) or {}
        spoken = []
        for a in cue.get("actions", []):
            t = a.get("type")
            try:
                if t == "stop":
                    break
                if t == "island_status":
                    self._island_text = a.get("text", "")
                    desktop.island("speaking", a.get("text", ""))
                elif t == "duck":
                    self._duck_target = float(a.get("target", 0.25))
                elif t == "wait":
                    time.sleep(min(10, float(a.get("ms", 500)) / 1000))
                elif t == "say":
                    spoken.append(a.get("text", ""))
                elif t == "play_sound":
                    self.play_file(a.get("path", ""), ev)
                elif t == "desktop":
                    act, v = a.get("action"), a.get("value")
                    if act == "theme":
                        desktop.set_theme(str(v))
                    elif act == "game_mode":
                        desktop.core("EnterGame(true)" if str(v) == "1" else "ExitGame()")
                    elif act == "intro":
                        desktop.core("Greet()")
                elif t == "volume":
                    actions.run({"type": "volume", "set": int(a.get("value", 50))}, self)
                elif t == "play_music":
                    msg = actions.run({"type": "spotify_play", "query": a.get("query", "")}, self)
                    if msg and a.get("speak_result"):
                        spoken.append(msg)
                else:
                    actions.run(a, self)
            except Exception as e:
                print(f"[cues] action {t} failed:", e)
        mode = resp.get("mode", "tts")
        clip = resp.get("audio")
        clip_path = str(BASE / clip) if clip else ""
        has_clip = bool(clip_path) and os.path.exists(clip_path)
        text = resp.get("text", "")
        if mode in ("audio_only", "both", "audio_if_exists_else_tts") and has_clip:
            self._island_text = text
            self.hub.emit({"type": "assistant", "text": text})
            self.set_state("speaking", gen)
            with audio.duck(**self._duck_args()):
                self.play_file(clip_path, ev)
            self._duck_target = None if mode != "both" else self._duck_target
            if mode != "both":
                text = ""
        elif mode == "audio_only":
            text = ""
        line = " ".join(x for x in [text] + spoken if x)
        if line:
            self.speak_fixed(line, gen, ev)
        self._duck_target = None

    def _duck_args(self):
        d = self.cfg.get("duck", {}) or {}
        return {"enabled": d.get("enabled", True),
                "target": self._duck_target if self._duck_target is not None else d.get("target", 0.25),
                "down_ms": d.get("down_ms", 120), "up_ms": d.get("up_ms", 350)}

    def play_file(self, path, ev):
        if sd is None or not path or not os.path.exists(path):
            return
        try:
            import soundfile as sf
            data, sr = sf.read(path, dtype="float32")
            if data.ndim > 1:
                data = data.mean(axis=1)
            self._play(data, sr, ev)
        except Exception as e:
            print("[cues] clip failed:", e)

    def run_actions(self, acts, reply, gen, ev):
        spoken = [reply] if reply else []
        for a in acts:
            try:
                msg = actions.run(a, self)
            except Exception as e:
                msg = f"That action failed: {e}"
            if msg:
                spoken.append(msg)
        self.speak_fixed(" ".join(spoken), gen, ev) if spoken else self.set_state("idle", gen)

    def switch_mode(self, mode, gen, ev):
        self.mode = mode
        self.hub.emit({"type": "mode", "mode": mode})
        if mode == "wild":
            line = "Safeties disengaged. I'm chat only until you say normal mode."
        else:
            line = "Safeties back on. Back to normal."
        model = self.llm.model_for(mode)
        if model:
            threading.Thread(target=self._warm, args=(model,), daemon=True).start()
        else:
            self.notice(f"No {mode} model found in Ollama yet.")
        self.speak_fixed(line, gen, ev)

    def _warm(self, model):
        try:
            self.notice(f"Loading {model}")
            self.llm.warm(model)
            self.notice("Model ready.")
        except Exception as e:
            self.notice(f"Couldn't preload the model: {e}")

    def system_prompt(self) -> str:
        p = BASE_PROMPT.format(name=self.name)
        if self.boss:
            p += BOSS_PROMPT
        return p + (WILD_PROMPT if self.mode == "wild" else "")

    # ---- talking ---------------------------------------------------------------
    def speak_fixed(self, text, gen, ev):
        self._island_text = text
        self.hub.emit({"type": "assistant", "text": text})
        self.speak_stream(gen, ev, lambda push: push(text))

    def agent_chat(self, text, gen, ev) -> bool:
        """Claude Haiku (or Groq as backup) picks actions + reply in one call. False = none available, use Ollama."""
        if not (self.groq.ready or self.groq.claude_on):
            return False
        turns = self.cfg.get("history_turns", 8) * 2
        sysmsg = agent.system_prompt(self.system_prompt(), list(self.cfg.get("apps", {}).keys()) + ["spotify"])
        msgs = [{"role": "system", "content": sysmsg}] + self.history[-turns:] + [{"role": "user", "content": text}]
        try:
            content, calls, model = self.groq.decide(msgs, agent.TOOLS)
        except OutOfQuota as e:
            print("[nova] Groq unavailable:", e)
            return False
        print(f"[nova] {'claude' if model.startswith('claude') else 'groq'} {model}: tools={calls} reply={content!r}")
        extra = []
        for name, args in calls:
            try:
                out = agent.run_tool(name, args, self, actions)
            except Exception as e:
                out = f"That failed: {e}"
            if out and (not content or name in ("pc_status", "timer") or "couldn't" in out or "failed" in out
                        or "Add a Spotify" in out or "isn't running" in out):
                extra.append(out)
        say = " ".join([content] + extra).strip() if content else " ".join(extra).strip()
        if not say:
            say = "On it." if calls else "I have no good answer to that. Try asking it another way."
        self.history += [{"role": "user", "content": text}, {"role": "assistant", "content": say}]
        self.speak_fixed(say, gen, ev)
        return True

    def chat(self, text, gen, ev):
        if self.mode == "normal":
            try:
                if self.agent_chat(text, gen, ev):
                    return
            except Exception as e:
                self.notice(f"Groq error, using the local model: {e}")
        model = self.llm.model_for(self.mode)
        if not model:
            self.speak_fixed("I can't find a model in Ollama. Pull the Gemma model first.", gen, ev)
            return
        turns = self.cfg.get("history_turns", 8) * 2

        def produce(push):
            msgs = ([{"role": "system", "content": self.system_prompt()}]
                    + self.history[-turns:] + [{"role": "user", "content": text}])
            buf, full = "", ""
            self.hub.emit({"type": "assistant_start"})
            try:
                for piece in self.llm.stream_chat(model, msgs, ev):
                    full += piece
                    self.hub.emit({"type": "delta", "text": piece})
                    buf += piece
                    ready, buf = pop_sentences(buf)
                    for s in ready:
                        push(s)
                if buf.strip() and not ev.is_set():
                    push(buf)
            finally:
                self.hub.emit({"type": "assistant_end"})
                if full.strip():
                    self.history += [{"role": "user", "content": text},
                                     {"role": "assistant", "content": full}]
                    if re.search("[\u0400-\u04FF]", full):
                        threading.Thread(target=self.subtitle, args=(model, full), daemon=True).start()

        try:
            self.speak_stream(gen, ev, produce)
        except Exception as e:
            self.notice(f"Can't reach the model: {e}")
            self.speak_fixed("I can't reach the model. Is Ollama running?", gen, ev)

    def subtitle(self, model, russian):
        """English subtitle under a Russian reply."""
        try:
            msgs = [{"role": "system", "content": "Translate the user's text from Russian to English. "
                     "Keep the tone and any humour. Output only the translation, nothing else."},
                    {"role": "user", "content": russian}]
            out = "".join(self.llm.stream_chat(model, msgs, threading.Event())).strip()
            if out:
                self.hub.emit({"type": "subtitle", "text": out})
        except Exception as e:
            print("[nova] subtitle failed:", e)

    def speak_stream(self, gen, ev, produce):
        """LLM text -> sentences -> synthesis -> playback, overlapped so speech starts early."""
        sent_q, audio_q = queue.Queue(), queue.Queue(maxsize=3)
        lang = self.reply_lang
        t0, made = None, 0

        def push(text):
            nonlocal t0, made
            t0 = t0 or time.time()
            for c in chunks(clean_for_speech(text), made == 0):
                made += 1
                sent_q.put(c)

        def synth_worker():
            try:
                while not ev.is_set():
                    try:
                        s = sent_q.get(timeout=0.2)
                    except queue.Empty:
                        continue
                    if s is None:
                        break
                    clean = clean_for_speech(s)
                    if not clean or TEST_MODE:
                        continue
                    res = self.tts.synth(clean, lang)
                    if res is None:
                        if not self.voice_warned:
                            self.voice_warned = True
                            self.notice("Voice output isn't available: " + (self.tts.piper_err or "no voice found") + ". Replies show as text only.")
                        continue
                    while not ev.is_set():
                        try:
                            audio_q.put(res, timeout=0.2)
                            break
                        except queue.Full:
                            pass
            finally:
                try:
                    audio_q.put_nowait(None)
                except queue.Full:
                    pass

        def play_worker():
            with audio.duck(**self._duck_args()):
                _play_loop()

        def _play_loop():
            first = True
            while not ev.is_set():
                try:
                    item = audio_q.get(timeout=0.2)
                except queue.Empty:
                    continue
                if item is None:
                    break
                if first:
                    self.set_state("speaking", gen)
                    first = False
                    print(f"[voice] first sound {time.time() - (t0 or time.time()):.1f} s after the answer")
                self._play(item[0], item[1], ev)

        ts = threading.Thread(target=synth_worker, daemon=True)
        tp = threading.Thread(target=play_worker, daemon=True)
        ts.start()
        tp.start()
        try:
            produce(push)
        finally:
            sent_q.put(None)
            ts.join()
            tp.join()

    def _play(self, samples, sr, ev):
        if sd is None:
            return
        sd.play(samples, sr)
        win = max(1, int(sr * 0.05))
        t0, i, n = time.time(), 0, len(samples)
        while i < n and not ev.is_set():
            seg = samples[i:i + win]
            self.hub.emit({"type": "level", "v": float(np.sqrt(np.mean(seg * seg))) if len(seg) else 0.0})
            i += win
            time.sleep(max(0.0, t0 + i / sr - time.time()))
        if ev.is_set():
            sd.stop()
        else:
            sd.wait()


# ---- app wiring ---------------------------------------------------------------
cfg = load_config()
hub = Hub()
assistant = Assistant(cfg, hub)
PORT = int(cfg.get("port", 8766))


def setup_hotkey():
    """Tap the hotkey to toggle listening. Which key it is can change while running (Settings in the app)."""
    if not TEST_MODE:
        import hotkey
        hotkey.start(cfg.get("hotkey"), assistant.toggle)


class Control(BaseHTTPRequestHandler):
    """Tiny local control API for the widget: /toggle /mode/normal /mode/wild /ping /quit"""

    def _ok(self, body="ok"):
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(body.encode("utf-8"))

    def _own(self) -> bool:
        """Only this PC's own pages and tools (the app, the widget, curl). A website in a browser sends one of these
        headers along, so it can't press Jarvis' buttons through his local port."""
        ok = (f"127.0.0.1:{PORT}", f"localhost:{PORT}")
        origin = self.headers.get("Origin")
        return (self.headers.get("Host", ok[0]) in ok and self.headers.get("Sec-Fetch-Site", "none") in ("none", "same-origin")
                and (origin is None or origin.removeprefix("http://") in ok))

    def do_POST(self):
        p = self.path.split("?")[0]
        kind = self.headers.get("Content-Type") or ""
        if self._own() and p == "/app/song-file" and kind == "application/octet-stream":
            import appapi
            return appapi.song_file(self)
        if self._own() and p == "/app/search-image" and kind == "application/octet-stream":
            import appapi
            return appapi.search_image(self)
        if not self._own() or not kind.startswith("application/json"):
            return self._json({"error": "not allowed"}, 403)
        if p.startswith("/app/"):
            import appapi
            return appapi.post(self, p)
        if p.startswith("/world/"):
            import more
            try:
                return more.post(self, p)
            except (ValueError, TypeError, KeyError) as e:
                return self._json({"error": str(e)[:100]}, 400)
        return self._json({"error": "unknown"}, 404)

    def do_GET(self):
        p = self.path.split("?")[0]
        if not self._own():
            return self._json({"error": "not allowed"}, 403)
        if p == "/toggle":
            threading.Thread(target=assistant.toggle, daemon=True).start()
        elif p.startswith("/say"):
            from urllib.parse import parse_qs, urlparse
            q = parse_qs(urlparse(self.path).query).get("text", [""])[0]
            threading.Thread(target=assistant.submit_text, args=(q,), daemon=True).start()
        elif p.startswith("/mode/"):
            m = p.rsplit("/", 1)[-1]
            if m in ("normal", "wild"):
                def _sw():
                    with assistant.lock:
                        gen, ev = assistant.gen, assistant.cancel
                    assistant.switch_mode(m, gen, ev)
                    assistant.set_state("idle")
                threading.Thread(target=_sw, daemon=True).start()
        elif p == "/mission":
            return self._file(BASE / "jarvis" / "ui" / "mission.html")
        elif p == "/app" or p.startswith("/app/"):
            import appapi
            return appapi.serve(self, p, Hub.last)
        elif p == "/world" or p.startswith("/world/"):
            import world
            return world.serve(self, p, assistant, Hub.last)
        elif p == "/office":
            return self._file(BASE / "jarvis" / "ui" / "office.html")
        elif p == "/office/layout.json":
            return self._file(BASE / "jarvis" / "ui" / "office" / "layout.json", "application/json")
        elif p.startswith("/office/") and re.fullmatch(r"/office/[\w.-]+\.png", p):
            return self._file(BASE / "jarvis" / "ui" / "office" / p.rsplit("/", 1)[1], "image/png")
        elif p.startswith("/api/"):
            from urllib.parse import parse_qs, urlparse
            import builder
            import mission
            q = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            act = p[5:]
            if act == "stop":
                mission.stop()
                return self._json({"ok": True})
            if act == "projects":
                return self._json({"projects": builder.projects()})
            if act == "open":
                return self._json({"ok": True, "project": builder.open_project(q.get("name", ""), q.get("what", "folder"))})
            if act == "retest":
                return self._json({"ok": True, "project": builder.retest(q.get("name", ""), assistant)})
            if act == "mode":
                import modes
                try:
                    d = modes.set_mode(q.get("which", ""), q.get("set", "toggle")) if q.get("which") else modes.all_modes()
                except ValueError:
                    return self._json({"error": "bad mode"}, 400)
                return self._json(d)
            if act == "say":
                t = q.get("text", "")[:400]
                if t.strip():
                    threading.Thread(target=assistant.submit_text, args=(t,), daemon=True).start()
                return self._json({"ok": True})
            return self._json({"error": "unknown"}, 404)
        elif p == "/usage":
            import mission
            mission.groq = getattr(assistant, "groq", None)
            return self._json(mission.usage())
        elif p == "/events":
            import json as _j
            from urllib.parse import parse_qs, urlparse
            import mission
            n = int((parse_qs(urlparse(self.path).query).get("since", ["0"])[0]) or 0)
            return self._json(mission.since(n))
        elif p == "/quit":
            self._ok("bye")
            try:  # never leave a Claude Code build running in the background (it keeps using the plan)
                import mission
                mission.kill_children()
            except Exception:
                pass
            desktop.status("off", "")
            threading.Timer(0.3, lambda: os._exit(0)).start()
            return
        self._ok(assistant.state)

    def _file(self, path, ctype="text/html; charset=utf-8"):
        try:
            data = Path(path).read_bytes()
        except OSError:
            self.send_response(404)
            self.end_headers()
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _json(self, obj, code=200):
        import json as _j
        body = _j.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


class Phone(Control):
    """Phone remote on the home wifi (port 8767). Every request needs the PIN from phone.json."""

    def _authed(self):
        from urllib.parse import parse_qs, urlparse
        k = parse_qs(urlparse(self.path).query).get("k", [""])[0]
        import hmac
        return bool(PHONE_PIN) and hmac.compare_digest(k, PHONE_PIN)

    def do_GET(self):
        p = self.path.split("?")[0]
        if p in ("/", "/phone"):
            return self._file(BASE / "jarvis" / "ui" / "phone.html")
        if not self._authed():
            return self._json({"error": "pin"}, 403)
        if p == "/status":
            return self._json({"state": assistant.state, **Hub.last})
        if p == "/cmd":
            return self.do_POST()
        self._json({"error": "unknown"}, 404)

    def do_POST(self):
        if not self._authed():
            return self._json({"error": "pin"}, 403)
        from urllib.parse import parse_qs, urlparse
        q = parse_qs(urlparse(self.path).query).get("text", [""])[0][:300]
        if q.strip():
            print(f"[phone] {q!r}")
            threading.Thread(target=assistant.submit_text, args=(q,), daemon=True).start()
        self._json({"ok": True})


PHONE_PIN = ""


def start_phone():
    """Phone remote: http://<pc-ip>:8767/?k=<pin>. PIN is made once and kept in phone.json."""
    global PHONE_PIN
    import json as _j
    import secrets
    import socket
    pc = cfg.get("phone", {}) or {}
    if pc.get("enabled", True) is False:
        return
    f = BASE / "phone.json"
    try:
        PHONE_PIN = _j.loads(f.read_text(encoding="utf-8")).get("pin", "")
    except Exception:
        PHONE_PIN = ""
    if not PHONE_PIN:
        PHONE_PIN = secrets.token_urlsafe(8)
    ip = "?"
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))
        ip = s.getsockname()[0]
        s.close()
    except Exception:
        pass
    url = f"http://{ip}:{pc.get('port', 8767)}/?k={PHONE_PIN}"
    try:
        f.write_text(_j.dumps({"pin": PHONE_PIN, "url": url}, indent=2), encoding="utf-8")
        (BASE / "Phone-link.txt").write_text(
            "Open this link on your phone (same Wi-Fi) and add it to your home screen:\n\n" + url +
            "\n\nDon't share this link: whoever has it can control Jarvis.\n", encoding="utf-8")
        srv = ThreadingHTTPServer(("0.0.0.0", int(pc.get("port", 8767))), Phone)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(f"[jarvis] Phone remote on port {pc.get('port', 8767)} (link in Phone-link.txt)")
    except Exception as e:
        print("[jarvis] Phone remote failed:", e)


def already_running() -> bool:
    import socket
    s = socket.socket()
    s.settimeout(0.3)
    try:
        return s.connect_ex(("127.0.0.1", PORT)) == 0
    finally:
        s.close()


def main():
    os.chdir(BASE)
    if "--list-devices" in sys.argv:
        if sd is None:
            print("No audio support:", SD_ERR)
        else:
            default_in = sd.default.device[0]
            print("Microphones (use the name or the number in config.json as \"input_device\"):\n")
            for i, d in enumerate(sd.query_devices()):
                if d["max_input_channels"] > 0:
                    print(f"  {i:>3}  {d['name']}" + ("   <- current default" if i == default_in else ""))
        return
    if already_running():
        print("[jarvis] Already running.")
        return
    srv = ThreadingHTTPServer(("127.0.0.1", PORT), Control)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    start_phone()
    desktop.status("loading", "")
    threading.Thread(target=assistant.load_models, daemon=True).start()
    setup_hotkey()
    if not TEST_MODE and sd is not None:
        WakeWord(cfg, assistant.wake, assistant._resolve_input, lambda: assistant.state == "idle",
                 on_clap=assistant.home_protocol).start()
    try:
        import discord_bot
        discord_bot.start(assistant, hub)
    except Exception as e:
        print("[discord] could not start:", e)
    try:
        import appapi
        appapi.start(assistant, hub)
    except Exception as e:
        print("[app] could not start:", e)
    try:
        import modes
        threading.Timer(3.0, modes.push).start()
    except Exception:
        pass
    print(f"[jarvis] Control on http://127.0.0.1:{PORT}")
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        desktop.status("off", "")


if __name__ == "__main__":
    main()
