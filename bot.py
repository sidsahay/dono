"""
Dono — Discord TTS Bot
Mimics Twitch-style TTS donation alerts in Discord voice channels.

Commands (via @mention):
  @dono join <channel>   - Join a voice channel by name
  @dono leave            - Leave the current voice channel
  @dono say <message>    - Play alert sound + TTS in voice
  @dono vol <0-100>      - Set playback volume (default: 70)
  @dono pitch <0.5-2.0>  - Set pitch multiplier (default: 1.0)

All commands are acknowledged with emoji reactions — no chat spam.
Multiple say commands overlap on top of each other.
"""

import asyncio
import os
import re
import struct
import tempfile
import threading

import discord
import edge_tts
from dotenv import load_dotenv

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

load_dotenv()

TOKEN = os.getenv("DISCORD_BOT_TOKEN")
if not TOKEN:
    raise RuntimeError(
        "DISCORD_BOT_TOKEN not set. Copy .env.example to .env and paste your token."
    )

# Path to the alert sound that plays before every TTS message.
# Swap this file out with any MP3/WAV to customise the sound effect.
ALERT_SOUND_PATH = os.path.join(os.path.dirname(__file__), "sounds", "vine-boom.mp3")

# How long the alert sound plays before TTS starts (in seconds).
# The TTS will begin at this offset, overlapping the tail of the alert.
ALERT_LEAD_SECS = 1.0

# TTS voice — Microsoft Edge TTS male voice
# Other options: en-US-GuyNeural, en-GB-RyanNeural, en-AU-WilliamNeural
TTS_VOICE = "en-US-ChristopherNeural"

DEFAULT_VOLUME = 70  # 0-100, applied to both alert and TTS

# ---------------------------------------------------------------------------
# Bot setup
# ---------------------------------------------------------------------------

intents = discord.Intents.default()
intents.message_content = True
intents.voice_states = True

client = discord.Client(intents=intents)

# Per-guild state ──────────────────────────────────────────────────────────────
# guild_id -> volume (0-100)
guild_volumes: dict[int, int] = {}
# guild_id -> pitch multiplier (0.5-2.0, default 1.0)
guild_pitch: dict[int, float] = {}
# guild_id -> MixingSource for overlapping playback
guild_mixers: dict[int, "MixingSource"] = {}


# ---------------------------------------------------------------------------
# MixingSource — overlaps multiple audio sources at equal volume
# ---------------------------------------------------------------------------

class MixingSource(discord.AudioSource):
    """Audio source that mixes multiple PCM sub-sources together.

    discord.py can only play one source at a time, so this class reads
    PCM data from all active sub-sources, sums the samples, and returns
    the mixed result. New sources can be added at any time from the
    async side — they'll be picked up on the next read() call.
    """

    # 20ms of 48kHz stereo 16-bit PCM = 3840 bytes
    FRAME_SIZE = 3840

    def __init__(self):
        self._sources: list[discord.AudioSource] = []
        self._lock = threading.Lock()

    def add(self, source: discord.AudioSource):
        """Add a new audio source to the mix (thread-safe)."""
        with self._lock:
            self._sources.append(source)

    @property
    def is_empty(self) -> bool:
        with self._lock:
            return len(self._sources) == 0

    def read(self) -> bytes:
        with self._lock:
            if not self._sources:
                return b""  # nothing to play — stop the player

            frames = []
            finished = []

            for i, src in enumerate(self._sources):
                data = src.read()
                if not data or len(data) == 0:
                    finished.append(i)
                    continue
                # Pad short frames
                if len(data) < self.FRAME_SIZE:
                    data += b"\x00" * (self.FRAME_SIZE - len(data))
                frames.append(data)

            # Clean up finished sources
            for i in reversed(finished):
                try:
                    self._sources[i].cleanup()
                except Exception:
                    pass
                self._sources.pop(i)

            if not frames:
                if not self._sources:
                    return b""  # all done
                return b"\x00" * self.FRAME_SIZE  # brief silence while waiting

            if len(frames) == 1:
                return frames[0]

            # Mix: decode int16 samples, sum with clamping
            num_samples = self.FRAME_SIZE // 2
            mixed = [0] * num_samples

            for frame in frames:
                samples = struct.unpack(f"<{num_samples}h", frame)
                for j in range(num_samples):
                    mixed[j] += samples[j]

            # Clamp to int16 range
            for j in range(num_samples):
                if mixed[j] > 32767:
                    mixed[j] = 32767
                elif mixed[j] < -32768:
                    mixed[j] = -32768

            return struct.pack(f"<{num_samples}h", *mixed)

    def is_opus(self):
        return False

    def cleanup(self):
        with self._lock:
            for src in self._sources:
                try:
                    src.cleanup()
                except Exception:
                    pass
            self._sources.clear()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def get_volume(guild_id: int) -> float:
    """Return the volume for a guild as a float 0.0 – 1.0."""
    return guild_volumes.get(guild_id, DEFAULT_VOLUME) / 100.0


async def generate_tts(text: str) -> str:
    """Generate a TTS MP3 file using edge-tts and return its path."""
    tmp = tempfile.NamedTemporaryFile(suffix=".mp3", delete=False)
    tmp.close()
    communicate = edge_tts.Communicate(text, TTS_VOICE)
    await communicate.save(tmp.name)
    return tmp.name


def make_pcm_source(path: str, volume: float) -> discord.PCMVolumeTransformer:
    """Wrap an audio file in an FFmpeg PCM source with volume control."""
    source = discord.FFmpegPCMAudio(path)
    return discord.PCMVolumeTransformer(source, volume=volume)


async def mix_alert_and_tts(alert_path: str, tts_path: str,
                           pitch: float = 1.0) -> str:
    """Mix alert sound with TTS using FFmpeg.

    Takes the first ~1.5s of the alert (with fade-out), delays the TTS
    by ALERT_LEAD_SECS, and mixes them into a single file so the tail
    of the alert overlaps the beginning of the TTS.
    Pitch shift is applied without changing duration (asetrate + atempo).
    """
    output = tempfile.NamedTemporaryFile(suffix=".wav", delete=False)
    output.close()

    lead_ms = int(ALERT_LEAD_SECS * 1000)
    trim_end = ALERT_LEAD_SECS + 0.5  # keep a 0.5s tail for the crossfade
    fade_start = ALERT_LEAD_SECS - 0.2

    # Build TTS filter: normalize to 48kHz, pitch shift + duration fix, flanger
    tts_filters = "aresample=48000"
    if pitch != 1.0:
        tempo = 1.0 / pitch  # compensate duration change from pitch shift
        tts_filters += f",asetrate=48000*{pitch},aresample=48000,atempo={tempo:.4f}"
    tts_filters += ",flanger=depth=3:speed=0.3:width=40"

    filter_complex = (
        f"[0]atrim=0:{trim_end},afade=t=out:st={fade_start}:d=0.7[boom];"
        f"[1]{tts_filters},adelay={lead_ms}|{lead_ms}[tts];"
        f"[boom][tts]amix=inputs=2:duration=longest:normalize=0"
    )

    proc = await asyncio.create_subprocess_exec(
        "ffmpeg", "-y",
        "-i", alert_path,
        "-i", tts_path,
        "-filter_complex", filter_complex,
        "-ar", "48000", "-ac", "2",
        output.name,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    _, stderr = await proc.communicate()

    if proc.returncode != 0:
        print(f"FFmpeg mix error: {stderr.decode()}")
        # Fallback: just return TTS without mixing
        try:
            os.unlink(output.name)
        except OSError:
            pass
        return tts_path

    return output.name


def get_or_create_mixer(guild_id: int) -> "MixingSource":
    """Get (or create) the MixingSource for a guild."""
    if guild_id not in guild_mixers:
        guild_mixers[guild_id] = MixingSource()
    return guild_mixers[guild_id]


async def add_to_mixer(guild_id: int, voice_client: discord.VoiceClient,
                       source: discord.AudioSource):
    """Add a source to the guild mixer, starting playback if needed."""
    mixer = get_or_create_mixer(guild_id)
    mixer.add(source)

    if not voice_client.is_playing():
        # (Re)start the mixer as the voice client's source
        voice_client.play(mixer, after=lambda e: _mixer_done(guild_id, e))


def _mixer_done(guild_id: int, error):
    """Called when the mixer finishes (all sources drained)."""
    if error:
        print(f"Mixer error for guild {guild_id}: {error}")
    # Create a fresh mixer for next time
    if guild_id in guild_mixers:
        guild_mixers[guild_id] = MixingSource()


# ---------------------------------------------------------------------------
# Command handlers — all respond with reactions only, no chat messages
# ---------------------------------------------------------------------------

async def cmd_join(message: discord.Message, channel_name: str):
    """Join a voice channel by name."""
    guild = message.guild
    if not guild:
        await message.add_reaction("❌")
        return

    # Find voice channel by name (case-insensitive)
    channel_name_lower = channel_name.lower().strip()
    voice_channel = discord.utils.find(
        lambda c: c.name.lower() == channel_name_lower and isinstance(c, discord.VoiceChannel),
        guild.channels,
    )

    if voice_channel is None:
        await message.add_reaction("❓")  # channel not found
        return

    # If already connected in this guild, move instead of joining fresh
    if guild.voice_client and guild.voice_client.is_connected():
        await guild.voice_client.move_to(voice_channel)
    else:
        # Clean up stale voice client if present
        if guild.voice_client:
            try:
                await guild.voice_client.disconnect(force=True)
            except Exception:
                pass
        await voice_channel.connect()

    await message.add_reaction("🔊")


async def cmd_leave(message: discord.Message):
    """Leave the current voice channel."""
    guild = message.guild
    if not guild or not guild.voice_client:
        await message.add_reaction("❌")
        return

    # Stop any active playback first
    if guild.voice_client.is_playing():
        guild.voice_client.stop()

    # Clean up the mixer
    if guild.id in guild_mixers:
        guild_mixers[guild.id].cleanup()
        del guild_mixers[guild.id]

    await guild.voice_client.disconnect()
    await message.add_reaction("👋")


async def cmd_say(message: discord.Message, text: str):
    """Generate TTS and add it to the mixer for overlapping playback."""
    guild = message.guild
    if not guild or not guild.voice_client or not guild.voice_client.is_connected():
        await message.add_reaction("❌")  # not in voice
        return

    if not text.strip():
        await message.add_reaction("❓")
        return

    # React to confirm we received the message
    await message.add_reaction("🔊")

    # Generate TTS (edge-tts is async, no need for executor)
    tts_path = await generate_tts(text)

    # Mix alert + TTS into one file
    pitch = guild_pitch.get(guild.id, 1.0)
    if os.path.isfile(ALERT_SOUND_PATH):
        mixed_path = await mix_alert_and_tts(ALERT_SOUND_PATH, tts_path, pitch)
        # Clean up raw TTS if we produced a mix
        if mixed_path != tts_path:
            try:
                os.unlink(tts_path)
            except OSError:
                pass
    else:
        mixed_path = tts_path

    # Create an FFmpeg source from the mixed file
    vol = get_volume(guild.id)
    source = make_pcm_source(mixed_path, vol)

    # Add to the mixer — plays immediately, overlapping any current audio
    await add_to_mixer(guild.id, guild.voice_client, source)


async def cmd_vol(message: discord.Message, vol_str: str):
    """Set the playback volume (0-100)."""
    guild = message.guild
    if not guild:
        await message.add_reaction("❌")
        return

    try:
        vol = int(vol_str.strip())
    except ValueError:
        await message.add_reaction("❌")
        return

    if not (0 <= vol <= 100):
        await message.add_reaction("❌")
        return

    guild_volumes[guild.id] = vol
    await message.add_reaction("🔊")


async def cmd_pitch(message: discord.Message, pitch_str: str):
    """Set the TTS pitch multiplier (0.5-2.0)."""
    guild = message.guild
    if not guild:
        await message.add_reaction("❌")
        return

    try:
        pitch = float(pitch_str.strip())
    except ValueError:
        await message.add_reaction("❌")
        return

    if not (0.5 <= pitch <= 2.0):
        await message.add_reaction("❌")
        return

    guild_pitch[guild.id] = pitch
    # Use arrow reactions to indicate direction
    if pitch < 1.0:
        await message.add_reaction("⬇️")  # pitch down
    elif pitch > 1.0:
        await message.add_reaction("⬆️")  # pitch up
    else:
        await message.add_reaction("➖")  # neutral / reset




# ---------------------------------------------------------------------------
# Event handlers
# ---------------------------------------------------------------------------

@client.event
async def on_ready():
    print(f"✅ Dono is online as {client.user} (ID: {client.user.id})")
    print(f"   Alert sound: {ALERT_SOUND_PATH}")
    print(f"   TTS voice: {TTS_VOICE}")
    print(f"   Default volume: {DEFAULT_VOLUME}%")


@client.event
async def on_message(message: discord.Message):
    # Ignore messages from bots (including ourselves)
    if message.author.bot:
        return

    # Only respond to @mentions of the bot
    if client.user not in message.mentions:
        return

    # Strip the mention to get the raw command text
    # Mentions look like <@1234567890> or <@!1234567890>
    content = re.sub(r"<@!?\d+>", "", message.content).strip()

    if not content:
        await message.add_reaction("👋")  # acknowledge empty mention
        return

    # Parse command
    parts = content.split(maxsplit=1)
    command = parts[0].lower()
    args = parts[1] if len(parts) > 1 else ""

    if command == "join":
        await cmd_join(message, args or "General")

    elif command == "leave":
        await cmd_leave(message)

    elif command == "say":
        if not args:
            await message.add_reaction("❓")
            return
        await cmd_say(message, args)

    elif command == "vol":
        if not args:
            # Show current volume with reaction
            await message.add_reaction("🔊")
            return
        await cmd_vol(message, args)

    elif command == "pitch":
        if not args:
            await message.add_reaction("🎵")
            return
        await cmd_pitch(message, args)

    else:
        await message.add_reaction("❓")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

if __name__ == "__main__":
    client.run(TOKEN)
