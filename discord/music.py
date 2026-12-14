"""🎧 Magma FM — internet radio, podcasts and your own audio files in voice channels.

Runs as its own bot when FM_TOKEN is set (the "Magma FM" application), otherwise
the commands are added to the Magma bot. Sources are things that are meant to be
streamed by any player: internet radio stations, podcast RSS feeds, and audio
files people upload. No YouTube/Spotify ripping (their terms forbid it).
"""
import asyncio
import json
import logging
import re
import urllib.parse
import xml.etree.ElementTree as ET

import discord
from discord import app_commands

from common import afetch, embed

log = logging.getLogger("magma-discord")
FFMPEG_BEFORE = "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5 -nostdin"
FFMPEG_OPTS = "-vn"
BLOCKED_HOSTS = re.compile(r"(youtube\.com|youtu\.be|spotify\.com|soundcloud\.com|deezer\.com|music\.apple\.com|tidal\.com)", re.I)
AUDIO_EXT = re.compile(r"\.(mp3|ogg|oga|opus|flac|wav|m4a|aac)(\?|$)", re.I)

STATIONS = {
    "groove-salad": ("🌴 Groove Salad (SomaFM)", "Ambient/downtempo beats", "https://ice2.somafm.com/groovesalad-128-mp3"),
    "defcon": ("💀 DEF CON Radio (SomaFM)", "Music for hacking", "https://ice2.somafm.com/defcon-128-mp3"),
    "deep-space": ("🌌 Deep Space One (SomaFM)", "Deep ambient electronic", "https://ice2.somafm.com/deepspaceone-128-mp3"),
    "synphaera": ("🛸 Synphaera (SomaFM)", "Modern space music", "https://ice2.somafm.com/synphaera-128-mp3"),
    "secret-agent": ("🕶️ Secret Agent (SomaFM)", "Spy lounge soundtrack", "https://ice2.somafm.com/secretagent-128-mp3"),
    "radio-paradise": ("🏝️ Radio Paradise", "Eclectic rock, world, electronica", "https://stream.radioparadise.com/mp3-192"),
    "nightwave": ("🌆 Nightwave Plaza", "Vaporwave & future funk", "https://radio.plaza.one/mp3"),
}
FEATURED_PODCASTS = ["Darknet Diaries", "Linux Unplugged", "Security Now", "Late Night Linux", "Lex Fridman Podcast",
                     "Talk Python To Me", "Hard Fork", "Risky Business"]


class Track:
    def __init__(self, title, url, by, kind="track"):
        self.title, self.url, self.by, self.kind = title, url, by, kind


class Player:
    def __init__(self, bot, guild):
        self.bot, self.guild = bot, guild
        self.queue: list[Track] = []
        self.current: Track | None = None
        self.volume = 0.5
        self.text_channel = None
        self.idle_task = None

    @property
    def vc(self) -> discord.VoiceClient | None:
        return self.guild.voice_client

    async def connect(self, channel):
        if self.vc and self.vc.channel != channel:
            await self.vc.move_to(channel)
        elif not self.vc:
            await channel.connect(self_deaf=True)

    def play_next(self, error=None):
        if error:
            log.warning("FM playback error: %s", error)
        if not self.queue:
            self.current = None
            self.idle_task = self.bot.loop.create_task(self.leave_when_idle())
            return
        self.current = self.queue.pop(0)
        src = discord.PCMVolumeTransformer(
            discord.FFmpegPCMAudio(self.current.url, before_options=FFMPEG_BEFORE, options=FFMPEG_OPTS), self.volume)
        self.vc.play(src, after=lambda e: self.bot.loop.call_soon_threadsafe(self.play_next, e))
        if self.text_channel:
            self.bot.loop.create_task(self.text_channel.send(embed=now_embed(self.current),
                                                             allowed_mentions=discord.AllowedMentions.none()))

    async def leave_when_idle(self):
        await asyncio.sleep(300)
        if self.vc and not self.vc.is_playing() and not self.queue:
            await self.vc.disconnect()

    async def add(self, track, interrupt=False):
        if self.idle_task:
            self.idle_task.cancel()
            self.idle_task = None
        if interrupt:
            self.queue.insert(0, track)
            if self.vc.is_playing() or self.vc.is_paused():
                self.vc.stop()            # play_next starts the new one
                return
        else:
            self.queue.append(track)
        if not (self.vc.is_playing() or self.vc.is_paused()):
            self.play_next()


def now_embed(t: Track):
    e = embed("🎧 Now playing", f"**{t.title}**")
    e.set_footer(text=f"Magma FM · requested by {t.by}")
    return e


def players(bot):
    if not hasattr(bot, "fm_players"):
        bot.fm_players = {}
    return bot.fm_players


def player_for(bot, guild):
    p = players(bot)
    if guild.id not in p:
        p[guild.id] = Player(bot, guild)
    return p[guild.id]


async def ensure_voice(inter):
    """Call after the interaction was deferred; connects to the user's voice channel."""
    if not isinstance(inter.user, discord.Member) or not inter.user.voice or not inter.user.voice.channel:
        await inter.followup.send("Join a voice channel first (🎧 MAGMA FM → Radio or Podcasts).", ephemeral=True)
        return None
    p = player_for(inter.client, inter.guild)
    p.text_channel = inter.channel
    await p.connect(inter.user.voice.channel)
    return p


# ---------------------------------------------------------------- podcasts
async def search_podcasts(term):
    url = "https://itunes.apple.com/search?" + urllib.parse.urlencode(
        {"media": "podcast", "term": term, "limit": 8})
    data = json.loads(await afetch(url))
    return [(r["collectionName"], r.get("artistName", ""), r["feedUrl"]) for r in data.get("results", [])
            if r.get("feedUrl")]


async def episodes(feed_url, n=15):
    xml = await afetch(feed_url, 30)
    root = ET.fromstring(xml)
    out = []
    for item in root.iter("item"):
        enc = item.find("enclosure")
        if enc is None or not enc.get("url"):
            continue
        title = (item.findtext("title") or "Episode").strip()
        out.append((title, enc.get("url"), (item.findtext("pubDate") or "")[:16]))
        if len(out) >= n:
            break
    return out


class EpisodeSelect(discord.ui.Select):
    def __init__(self, show, eps):
        self.show, self.eps = show, eps
        super().__init__(placeholder="Pick an episode…", options=[
            discord.SelectOption(label=t[:100], value=str(i), description=d or None) for i, (t, _u, d) in enumerate(eps)])

    async def callback(self, inter):
        await inter.response.defer(ephemeral=True)
        p = await ensure_voice(inter)
        if not p:
            return
        title, url, _d = self.eps[int(self.values[0])]
        await p.add(Track(f"{self.show} — {title}", url, inter.user.display_name, "podcast"))
        await inter.edit_original_response(content=f"🎙️ Queued **{title}**", view=None)


class ShowSelect(discord.ui.Select):
    def __init__(self, shows):
        self.shows = shows
        super().__init__(placeholder="Pick a podcast…", options=[
            discord.SelectOption(label=n[:100], value=str(i), description=(a or None) and a[:100])
            for i, (n, a, _f) in enumerate(shows)])

    async def callback(self, inter):
        name, _a, feed = self.shows[int(self.values[0])]
        await inter.response.defer(ephemeral=True, thinking=True)
        try:
            eps = await episodes(feed)
        except Exception:  # noqa: BLE001
            return await inter.followup.send("Couldn't read that podcast's feed.", ephemeral=True)
        if not eps:
            return await inter.followup.send("No playable episodes found.", ephemeral=True)
        v = discord.ui.View(timeout=600)
        v.add_item(EpisodeSelect(name, eps))
        await inter.followup.send(f"🎙️ **{name}** — latest episodes:", view=v, ephemeral=True)


# ---------------------------------------------------------------- commands
def register(bot):
    tree = bot.tree

    @tree.command(description="Play an internet radio station in your voice channel")
    @app_commands.choices(station=[app_commands.Choice(name=v[0], value=k) for k, v in STATIONS.items()])
    async def radio(inter: discord.Interaction, station: app_commands.Choice[str]):
        await inter.response.defer()
        p = await ensure_voice(inter)
        if not p:
            return
        name, desc, url = STATIONS[station.value]
        await p.add(Track(f"{name} — {desc}", url, inter.user.display_name, "radio"), interrupt=True)
        await inter.followup.send(f"📻 Tuning in to **{name}**…")

    @tree.command(description="Find a podcast and play an episode")
    @app_commands.describe(search="podcast name or topic, e.g. Darknet Diaries")
    async def podcast(inter: discord.Interaction, search: str = None):
        await inter.response.defer(ephemeral=True, thinking=True)
        term = search or FEATURED_PODCASTS[0]
        try:
            shows = await search_podcasts(term)
        except Exception:  # noqa: BLE001
            return await inter.followup.send("Podcast search is unavailable right now.", ephemeral=True)
        if not shows:
            return await inter.followup.send(f"No podcasts found for “{term}”. Try: " + ", ".join(FEATURED_PODCASTS),
                                             ephemeral=True)
        v = discord.ui.View(timeout=600)
        v.add_item(ShowSelect(shows))
        await inter.followup.send("🎙️ Choose a show:", view=v, ephemeral=True)

    @tree.command(description="Play an audio file you upload, or a direct link to an audio file")
    @app_commands.describe(file="an mp3/ogg/flac/wav/m4a file", url="a direct https link to an audio file")
    async def play(inter: discord.Interaction, file: discord.Attachment = None, url: str = None):
        if file is None and not url:
            return await inter.response.send_message("Attach an audio file or give a direct link.", ephemeral=True)
        if file is not None:
            if not ((file.content_type or "").startswith("audio/") or AUDIO_EXT.search(file.filename)):
                return await inter.response.send_message("That isn't an audio file.", ephemeral=True)
            src, title = file.url, file.filename
        else:
            if BLOCKED_HOSTS.search(url) or not url.startswith("https://"):
                return await inter.response.send_message(
                    "Only direct https links to audio files (YouTube/Spotify/SoundCloud can't be streamed by bots "
                    "under their terms). Try `/radio` or `/podcast`!", ephemeral=True)
            src, title = url, urllib.parse.unquote(url.rsplit("/", 1)[-1].split("?")[0])[:80] or url
        await inter.response.defer()
        p = await ensure_voice(inter)
        if not p:
            return
        await p.add(Track(title, src, inter.user.display_name))
        await inter.followup.send(f"🎵 Queued **{title}**")

    @tree.command(description="Show the Magma FM queue")
    async def queue(inter: discord.Interaction):
        p = player_for(inter.client, inter.guild)
        lines = [f"▶️ **{p.current.title}**"] if p.current else []
        lines += [f"`{i + 1}.` {t.title}" for i, t in enumerate(p.queue[:15])]
        await inter.response.send_message(embed=embed("🎧 Magma FM queue", "\n".join(lines) or "Nothing playing. "
                                                      "Try `/radio`, `/podcast` or `/play`."), ephemeral=True)

    async def control(inter, action):
        p = player_for(inter.client, inter.guild)
        vc = p.vc
        if not vc:
            return await inter.response.send_message("Magma FM isn't playing.", ephemeral=True)
        if action == "skip":
            vc.stop()
            msg = "⏭️ Skipped"
        elif action == "pause":
            vc.pause()
            msg = "⏸️ Paused"
        elif action == "resume":
            vc.resume()
            msg = "▶️ Resumed"
        else:
            p.queue.clear()
            await vc.disconnect()
            msg = "⏹️ Stopped — bye!"
        await inter.response.send_message(msg)

    @tree.command(description="Skip the current track")
    async def skip(inter: discord.Interaction):
        await control(inter, "skip")

    @tree.command(description="Pause Magma FM")
    async def pause(inter: discord.Interaction):
        await control(inter, "pause")

    @tree.command(description="Resume Magma FM")
    async def resume(inter: discord.Interaction):
        await control(inter, "resume")

    @tree.command(description="Stop and leave the voice channel")
    async def stop(inter: discord.Interaction):
        await control(inter, "stop")

    @tree.command(description="Magma FM volume (1-100)")
    async def volume(inter: discord.Interaction, percent: app_commands.Range[int, 1, 100]):
        p = player_for(inter.client, inter.guild)
        p.volume = percent / 100
        if p.vc and isinstance(p.vc.source, discord.PCMVolumeTransformer):
            p.vc.source.volume = p.volume
        await inter.response.send_message(f"🔊 Volume {percent}%")

    @tree.command(name="nowplaying", description="What is Magma FM playing?")
    async def nowplaying(inter: discord.Interaction):
        p = player_for(inter.client, inter.guild)
        if not p.current:
            return await inter.response.send_message("Nothing playing.", ephemeral=True)
        await inter.response.send_message(embed=now_embed(p.current))


def music_embed():
    stations = "\n".join(f"{v[0]} — {v[1]}" for v in STATIONS.values())
    return embed("🎧 Magma FM", "Join **📻 Radio** or **🎙️ Podcasts**, then:\n\n"
                 "• `/radio` — 24/7 internet radio:\n" + stations + "\n\n"
                 "• `/podcast` — search any podcast and pick an episode (try *Darknet Diaries*, *Linux Unplugged*)\n"
                 "• `/play` — upload an audio file or give a direct link\n"
                 "• `/queue` `/skip` `/pause` `/resume` `/volume` `/stop`")


class MagmaFM(discord.Client):
    """The separate Magma FM bot (only when FM_TOKEN is set)."""

    def __init__(self):
        intents = discord.Intents.default()
        super().__init__(intents=intents, allowed_mentions=discord.AllowedMentions.none())
        self.tree = app_commands.CommandTree(self)
        register(self)

    async def setup_hook(self):
        await self.tree.sync()

    async def on_ready(self):
        log.info("Magma FM ready as %s", self.user)
        await self.change_presence(activity=discord.Activity(type=discord.ActivityType.listening, name="/radio"))

    async def on_voice_state_update(self, member, before, after):
        vc = member.guild.voice_client
        if vc and before.channel == vc.channel and len([m for m in vc.channel.members if not m.bot]) == 0:
            player_for(self, member.guild).queue.clear()
            await vc.disconnect()
