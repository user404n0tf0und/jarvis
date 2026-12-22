"""Jarvis on Discord: DMs you alerts, takes commands from anywhere, and can talk in a voice channel.

Only the bot's owner (the Discord account that made the bot in the Developer Portal) can use it.
Settings live in discord.json next to config.json: {"token": "..."}. Made by Discord-Bot.bat.
"""
import asyncio
import io
import json
import threading
from pathlib import Path

import numpy as np

BASE = Path(__file__).resolve().parent.parent
CFG = BASE / "discord.json"

_bot = None  # the running JarvisBot, if any

HELP = ("**Jarvis on Discord**\n"
        "Just type what you would say to Jarvis, for example `lights red` or "
        "`build a snake game`.\n"
        "`!join`  I join your voice channel and talk there\n"
        "`!leave` I leave the voice channel\n"
        "`!status` what Jarvis is doing\n"
        "`!ping`  check that I'm alive")


def notify(text: str):
    """DM the owner. Safe to call from any thread; does nothing if the bot isn't running."""
    b = _bot
    if b is None or b.loop is None or not b.ready.is_set():
        return
    try:
        asyncio.run_coroutine_threadsafe(b.dm(text), b.loop)
    except Exception as e:
        print("[discord] notify failed:", e)


def start(assistant, hub):
    """Start the bot in its own thread if discord.json and discord.py are there."""
    global _bot
    if not CFG.exists():
        return
    try:
        token = json.loads(CFG.read_text(encoding="utf-8")).get("token", "").strip()
    except Exception as e:
        print("[discord] discord.json unreadable:", e)
        return
    if not token:
        return
    try:
        import discord  # noqa: F401
    except ImportError:
        print("[discord] discord.py is not installed. Run Discord-Bot.bat.")
        return
    _bot = JarvisBot(assistant, hub, token)
    threading.Thread(target=_bot.run, daemon=True, name="discord").start()


def to_discord_pcm(samples, sr: int) -> bytes:
    """float32 mono at any rate -> 48 kHz 16-bit stereo, what Discord voice wants."""
    x = np.asarray(samples, dtype=np.float32)
    if x.ndim > 1:
        x = x.mean(axis=1)
    if sr != 48000 and len(x):
        n = int(len(x) * 48000 / sr)
        x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype(np.float32)
    pcm = (np.clip(x, -1, 1) * 32767).astype("<i2")
    return np.repeat(pcm[:, None], 2, axis=1).tobytes()


class JarvisBot:
    def __init__(self, assistant, hub, token):
        self.assistant, self.hub, self.token = assistant, hub, token
        self.loop = None
        self.client = None
        self.owner = None
        self.ready = threading.Event()
        self.voice = None
        self._collect = None  # list that gathers Jarvis' replies while a Discord command runs
        self.busy = None
        hub.listeners.append(self._on_event)

    # ---- Jarvis -> Discord --------------------------------------------------------
    def _on_event(self, msg):
        if msg.get("type") != "assistant":
            return
        text = (msg.get("text") or "").strip()
        if not text:
            return
        if self._collect is not None:
            self._collect.append(text)
        if self.voice is not None and self.loop is not None:
            asyncio.run_coroutine_threadsafe(self._say_in_voice(text), self.loop)

    async def dm(self, text):
        if self.owner is None:
            return
        try:
            await self.owner.send(text[:1900])
        except Exception as e:
            print("[discord] DM failed:", e)

    async def _say_in_voice(self, text):
        vc = self.voice
        if vc is None or not vc.is_connected():
            return
        import discord

        lang = getattr(self.assistant, "reply_lang", "en") or "en"
        res = await asyncio.to_thread(self.assistant.tts.synth, text, lang)
        if res is None:
            return
        pcm = to_discord_pcm(*res)
        while vc.is_playing():
            await asyncio.sleep(0.1)
        vc.play(discord.PCMAudio(io.BytesIO(pcm)))

    # ---- Discord -> Jarvis --------------------------------------------------------
    def run(self):
        import discord

        intents = discord.Intents.default()
        intents.message_content = True
        intents.voice_states = True
        intents.members = False
        self.client = client = discord.Client(intents=intents)
        self.busy = asyncio.Lock()

        @client.event
        async def on_ready():
            self.loop = asyncio.get_running_loop()
            app = await client.application_info()
            self.owner = app.team.owner if app.team else app.owner
            self.ready.set()
            print(f"[discord] online as {client.user} - only {self.owner} can use me")
            await self.dm("🟢 Jarvis is online. Type `!help` to see what I can do.")

        @client.event
        async def on_message(message):
            if message.author.bot or self.owner is None or message.author.id != self.owner.id:
                return  # strangers get ignored, always
            in_dm = message.guild is None
            if not in_dm and client.user not in message.mentions:
                return
            text = message.content.replace(f"<@{client.user.id}>", "").replace(f"<@!{client.user.id}>", "").strip()
            if not text:
                return
            await self.command(message, text)

        try:
            client.run(self.token, log_handler=None)
        except discord.LoginFailure:
            print("[discord] the bot token is wrong. Run Discord-Bot.bat again.")
        except Exception as e:
            print("[discord] stopped:", e)

    async def command(self, message, text):
        low = text.lower()
        if low in ("!help", "help", "!h"):
            return await message.reply(HELP)
        if low in ("!boot", "!wake", "!aan", "!pc"):
            return await message.reply("🟢 Your PC is already on, I'm running on it. (`!boot` is for the Jarvis Boot bot on your Pi.)")
        if low == "!ping":
            return await message.reply("🏓 pong, I'm alive.")
        if low == "!status":
            st = getattr(self.assistant, "state", "?")
            try:
                import mission
                m = mission.since(10 ** 9)["mission"]
            except Exception:
                m = {}
            extra = f"\nMission: {m.get('title')} ({m.get('state')})" if m.get("title") else ""
            return await message.reply(f"Jarvis is: **{st}**{extra}")
        if low == "!join":
            return await self.join(message)
        if low == "!leave":
            if self.voice is not None:
                await self.voice.disconnect(force=True)
                self.voice = None
            return await message.reply("👋 Left the voice channel.")

        async with self.busy:
            self._collect = []
            try:
                async with message.channel.typing():
                    await asyncio.wait_for(asyncio.to_thread(self.assistant.submit_text, text), timeout=180)
            except asyncio.TimeoutError:
                self._collect.append("(still working, I'll message you when it's done)")
            except Exception as e:
                self._collect.append(f"Something went wrong: {e}")
            replies, self._collect = self._collect, None
        await message.reply("\n".join(replies)[:1900] if replies else "✅ Done.")

    async def join(self, message):
        target = None
        for g in self.client.guilds:
            for ch in list(g.voice_channels) + list(getattr(g, "stage_channels", [])):
                if self.owner.id in getattr(ch, "voice_states", {}):
                    target = ch
                    break
            if target:
                break
        if target is None:
            return await message.reply("Join a voice channel on a server I'm in first, then type `!join`.")
        try:
            if self.voice is not None and self.voice.is_connected():
                await self.voice.move_to(target)
            else:
                self.voice = await target.connect()
        except Exception as e:
            return await message.reply(f"Couldn't join the channel: {e}")
        await message.reply(f"🔊 I'm in **{target.name}**. You'll hear everything I say there.")
        await self._say_in_voice("Jarvis online. Listening through Discord.")
