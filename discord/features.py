"""Community features of the Magma bot.

  /try /run        Magma Terminal simulator inside Discord (same engine as the website)
  Heat levels      XP for chatting, /rank cards, /leaderboard, level roles
  Welcome cards    image card for every new member
  Temp rooms       join "➕ Create a room" to get your own voice channel
  Live stats       locked channels showing members, latest release, repo packages
  Tickets          private support threads with instant FAQ suggestions
  Bug reports      form -> post + discussion thread + prefilled GitHub issue
  Ideas            form -> post with votes + thread
  Hall of Lava     messages with 3 🔥 get reposted
  Commit feed      new commits on main in #magma-dev
  Tip of the day   daily tip in #general, /tip
  /whichmode       quiz that recommends modes and an OPSEC level
  /pkg /wallpaper  package lookup (Arch + Magma + Store), wallpapers
"""
import asyncio
import datetime
import json
import logging
import os
import random
import re
import time
import urllib.parse

import discord
from discord import app_commands

import ai
import cards
import courses
import games
import layout
import music
import staff
import store
from common import CLOUD, ICON_URL, ORANGE, REPO, REPO_DB, SITE, afetch, channel, embed, is_staff, mention, \
    parse_repo, role
from simengine import MagmaSim, to_discord_ansi

log = logging.getLogger("magma-discord")
HERE = os.path.dirname(os.path.abspath(__file__))
COMMITS_API = f"https://api.github.com/repos/{REPO}/commits?per_page=10"
STAR = "🔥"
STAR_MIN = 3
NO_XP_CATEGORIES = {"🌋 START HERE", "🔒 STAFF"}
NO_PINGS = discord.AllowedMentions.none()
WALLPAPERS = {"Embers": "MagmaEmbers", "Magma": "magma", "Minimal": "magma-minimal",
              "Pixel Field": "MagmaPixelField", "Lava Flow": "MagmaLavaFlow", "Volcano Dusk": "MagmaVolcano"}

# ================================================================= simulator

SIM_DATA = json.load(open(os.path.join(HERE, "sim_commands.json"), encoding="utf-8"))


async def refresh_sim():
    """Use the website's commands.json, so the website and Discord stay identical."""
    global SIM_DATA
    try:
        SIM_DATA = json.loads(await afetch(SITE + "try/commands.json"))
    except Exception:  # noqa: BLE001
        log.info("simulator: using the bundled commands")


def safe_name(name):
    return re.sub(r"[^a-z0-9_-]", "", name.lower())[:16] or "you"


def clean_cmd(cmd):
    return re.sub(r"[`\x00-\x1f]", "", cmd).strip()[:120]


class TermSession:
    def __init__(self, user):
        self.sim = MagmaSim(SIM_DATA, safe_name(user.name))
        self.log = []
        self.history = []

    def prompt(self):
        tor = " [tor]" if self.sim.s["anon"] else ""
        return f"\x1b[33m┌──({self.sim.user}@magma)-[~]{tor}\n└─❯\x1b[0m "

    def run(self, cmd):
        cmd = clean_cmd(cmd)
        if not cmd:
            return ""
        self.history.append(cmd)
        if cmd == "clear":
            self.log = []
            return ""
        out = self.sim.run(cmd, discord=True)["out"]
        self.log.append(self.prompt() + cmd + ("\n" + out if out else ""))
        return out

    def message(self):
        body = to_discord_ansi("\n".join(self.log) + ("\n" if self.log else "") + self.prompt())
        body = body.replace("```", "ˋˋˋ")
        lines = body.split("\n")
        while len("\n".join(lines)) > 1780 and len(lines) > 3:
            lines.pop(0)
        return ("**Magma Terminal** · simulated · type `help` · "
                f"OPSEC: {self.sim.summary()}\n```ansi\n" + "\n".join(lines) + "\n```")

    def browser_url(self):
        cmds = [c for c in self.history if c != "clear"][-6:]
        url = SITE + "try/" + ("#run=" + urllib.parse.quote(";".join(cmds)) if cmds else "")
        return url if len(url) <= 512 else SITE + "try/"


SESSIONS = {}


def session_for(user):
    if user.id not in SESSIONS:
        SESSIONS[user.id] = TermSession(user)
    return SESSIONS[user.id]


class CommandModal(discord.ui.Modal, title="Magma Terminal"):
    command = discord.ui.TextInput(label="Command", placeholder="magma-opsec status", max_length=120)

    def __init__(self, view):
        super().__init__()
        self.view = view

    async def on_submit(self, inter: discord.Interaction):
        self.view.session.run(self.command.value)
        self.view.refresh()
        await inter.response.edit_message(content=self.view.session.message(), view=self.view)


class TermView(discord.ui.View):
    def __init__(self, session, owner_id):
        super().__init__(timeout=1800)
        self.session = session
        self.owner_id = owner_id
        self.refresh()

    def suggestions(self):
        s = self.session.sim.s
        return [
            "magma-opsec status",
            "sudo magma-opsec anon off" if s["anon"] else "sudo magma-opsec anon on",
            "nmap -sV scanme.nmap.org" if "cyber" in s["modes"] else "sudo magma-mode enable cyber",
            "fastfetch",
        ]

    def refresh(self):
        self.clear_items()
        for cmd in self.suggestions():
            b = discord.ui.Button(label=cmd[:80], style=discord.ButtonStyle.secondary, row=0)
            b.callback = self.make_run(cmd)
            self.add_item(b)
        t = discord.ui.Button(label="Type a command", emoji="⌨️", style=discord.ButtonStyle.primary, row=1)
        t.callback = self.type_cmd
        r = discord.ui.Button(label="Reset", emoji="🔄", style=discord.ButtonStyle.danger, row=1)
        r.callback = self.reset
        self.add_item(t)
        self.add_item(r)
        self.add_item(discord.ui.Button(label="Open in browser", emoji="🌐", url=self.session.browser_url(), row=1))

    async def interaction_check(self, inter):
        if inter.user.id != self.owner_id:
            await inter.response.send_message("This is someone else's terminal — start yours with `/try`.",
                                              ephemeral=True)
            return False
        return True

    def make_run(self, cmd):
        async def cb(inter):
            self.session.run(cmd)
            self.refresh()
            await inter.response.edit_message(content=self.session.message(), view=self)
        return cb

    async def type_cmd(self, inter):
        await inter.response.send_modal(CommandModal(self))

    async def reset(self, inter):
        self.session.sim.reset()
        self.session.log = []
        self.session.history = []
        self.refresh()
        await inter.response.edit_message(content=self.session.message(), view=self)


async def open_terminal(inter, public=False):
    s = session_for(inter.user)
    if not s.log:
        s.run("fastfetch")
    await inter.response.send_message(s.message(), view=TermView(s, inter.user.id), ephemeral=not public)


class TryPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(discord.ui.Button(label="Full desktop in your browser", emoji="🌐", url=SITE + "try/"))

    @discord.ui.button(label="Open Magma Terminal", emoji="🖥️", style=discord.ButtonStyle.primary,
                       custom_id="magma:try:start")
    async def start(self, inter, _b):
        await open_terminal(inter)


def try_embed():
    e = embed("Try Magma Linux — right here",
              "A **simulated** Magma Terminal (not a VM): every output is modelled on a real Magma install, "
              "and commands affect each other — switch on Tor, enable the cyber mode, then run nmap.\n\n"
              "• Press the button, or use `/try` anywhere (only you see it)\n"
              "• `/run <command>` shows one command to everyone\n"
              f"• The full desktop, store and installer: {SITE}try/")
    e.set_image(url=SITE + "assets/screens/simulator.png")
    return e


# ================================================================= Heat levels

def level_title(member):
    for lvl in sorted(layout.LEVEL_ROLES, reverse=True):
        name = layout.LEVEL_ROLES[lvl][0]
        if any(r.name == name for r in member.roles):
            return name
    return None


async def on_message_xp(msg):
    if msg.author.bot or not msg.guild or msg.type not in (discord.MessageType.default, discord.MessageType.reply):
        return
    cat = getattr(msg.channel, "category", None)
    if cat and cat.name in NO_XP_CATEGORIES:
        return
    r = store.add_xp(msg.guild.id, msg.author.id, random.randint(15, 25))
    if not r or r[1] <= r[0]:
        return
    new = r[1]
    text = f"{staff.E(msg.guild, 'magma_fire', '🔥')} {msg.author.mention} reached **Heat {new}**!"
    if new in layout.LEVEL_ROLES:
        name = layout.LEVEL_ROLES[new][0]
        reward = role(msg.guild, name)
        if reward:
            old = [role(msg.guild, n) for n, _c in layout.LEVEL_ROLES.values() if n != name]
            try:
                await msg.author.remove_roles(*[x for x in old if x and x in msg.author.roles], reason="Heat level")
                await msg.author.add_roles(reward, reason=f"Heat {new}")
                text += f" New role: **{name}**"
            except discord.HTTPException as e:
                log.warning("level role: %s", e)
    try:
        await msg.channel.send(text, allowed_mentions=NO_PINGS)
    except discord.HTTPException:
        pass


async def avatar_bytes(member):
    try:
        return await member.display_avatar.replace(size=256, format="png").read()
    except Exception:  # noqa: BLE001
        return b""


# ================================================================= server extras

async def build_extras(bot, guild):
    """Level roles, live stats and the feature panels (called from build_server)."""
    for lvl, (name, colour) in layout.LEVEL_ROLES.items():
        if not role(guild, name):
            await guild.create_role(name=name, colour=discord.Colour(colour), reason="Magma Heat levels")
    await build_stats(guild)
    from bot import post_once   # late import: bot imports this module
    await post_once(guild, "try-magma", "magma:try", try_embed(), view=TryPanel())
    await post_once(guild, "help-desk", "magma:tickets", ticket_embed(), view=TicketPanel())
    await post_once(guild, "bug-reports", "magma:bugs", embed(
        "Report a bug 🐞", "Press the button and fill in the form. You get a discussion thread here and a "
                          "one-click link to file it on GitHub."), view=BugPanel())
    await post_once(guild, "feature-requests", "magma:ideas", embed(
        "Suggest a feature 💡", "Press the button, describe your idea, and the community votes with 👍 / 👎."),
        view=IdeaPanel())
    await post_once(guild, "announcements", "magma:features-2", features_embed(guild))
    await post_once(guild, "roles", "magma:languages", staff.language_embed(), view=staff.LanguagePanel())
    await post_once(guild, "apply-for-staff", "magma:apply", staff.apply_embed(), view=staff.ApplyPanel())
    await post_once(guild, "academy", "magma:academy", courses.academy_embed(), view=courses.AcademyPanel())
    await post_once(guild, "games", "magma:games", games.games_embed())
    await post_once(guild, "counting", "magma:counting", embed(
        "🔢 Counting", "Count up together: **1, 2, 3…** One number per message, never twice in a row. "
                      "A wrong number resets the chain to 0. How far can Magma go?"))
    await post_once(guild, "ask-ai", "magma:ai", ai.intro_embed())
    await post_once(guild, "music", "magma:fm", music.music_embed())
    await post_once(guild, "announcements", "magma:features-3", features3_embed(guild))
    await staff.sync_emojis(guild)
    await staff.sync_icon(guild)
    await cleanup_rooms(guild)


def features3_embed(guild):
    fire = staff.E(guild, "magma_fire", "🔥")
    return embed(f"{fire} Magma server 3.0", "\n".join([
        f"🤖 **Magma AI** — ask anything with `/ask`, in {mention(guild, 'ask-ai')} or by mentioning @Magma",
        f"🎓 **Magma Academy** — free courses: Linux, Ethical Cybersecurity, Python, AI and Networking · "
        f"{mention(guild, 'academy')}",
        f"🎮 **Games** — `/trivia`, `/commandle`, daily `/ctf`, `/typerace` and {mention(guild, 'counting')}",
        f"🎧 **Magma FM** — radio, podcasts and your files: `/radio` `/podcast` `/play` · {mention(guild, 'music')}",
        f"🌍 **Languages** — pick yours in {mention(guild, 'roles')} to unlock 🌍 INTERNATIONAL",
        f"🎫 **Tickets** for support, reports and partnerships · {mention(guild, 'help-desk')}",
        f"📝 **Join the team** — apply for Moderator or Helper in {mention(guild, 'apply-for-staff')}",
        "😎 **Our own emojis** — " + " ".join(str(e) for e in guild.emojis[:12]),
    ]))


def features_embed(guild):
    return embed("New on the Magma server 🌋", "\n".join([
        f"🖥️ **Try Magma in Discord** — `/try` opens a simulated Magma Terminal · {mention(guild, 'try-magma')}",
        "🔥 **Heat levels** — chat to level up, `/rank` for your card, `/leaderboard`; roles at 5, 10, 20 and 35",
        f"🎫 **Private support tickets** with instant answers · {mention(guild, 'help-desk')}",
        f"🐞 **Bug report form** with one-click GitHub issues · {mention(guild, 'bug-reports')}",
        f"💡 **Ideas with votes** · {mention(guild, 'feature-requests')}",
        f"🏆 **Hall of Lava** — 3 {STAR} on a message puts it in {mention(guild, 'hall-of-lava')}",
        f"🎙️ **Your own voice room** — join **{layout.CREATE_ROOM}**",
        "📊 **Live stats** at the top of the server",
        "🧭 `/whichmode` quiz · 📦 `/pkg` package lookup · 🖼️ `/wallpaper` · 💡 `/tip`",
        f"🛡️ Sentinel: captcha verification, phishing-lookalike detection, ghost-ping alerts, "
        "and right-click → Apps → **Report to moderators**",
    ]))


# ---------------------------------------------------------------- live stats
async def stat_values(guild):
    vals = {"members": f"👥 Members: {sum(not m.bot for m in guild.members)}"}
    try:
        vals["release"] = "🌋 Latest: " + json.loads(await afetch(CLOUD + "/api/version"))["latest"]
    except Exception:  # noqa: BLE001
        pass
    try:
        vals["packages"] = f"📦 Repo: {len(parse_repo(await afetch(REPO_DB, 30)))} packages"
    except Exception:  # noqa: BLE001
        pass
    return vals


async def build_stats(guild):
    cat = discord.utils.get(guild.categories, name=layout.STATS_CATEGORY)
    ow = {guild.default_role: discord.PermissionOverwrite(view_channel=True, connect=False),
          guild.me: discord.PermissionOverwrite(view_channel=True, connect=True, manage_channels=True)}
    if cat is None:
        cat = await guild.create_category(layout.STATS_CATEGORY, overwrites=ow, position=0, reason="Magma live stats")
    for key, name in (await stat_values(guild)).items():
        cid = store.get(f"stat:{guild.id}:{key}")
        ch = guild.get_channel(int(cid)) if cid else None
        if ch is None:
            ch = await guild.create_voice_channel(name, category=cat, overwrites=ow, reason="Magma live stats")
            store.put(f"stat:{guild.id}:{key}", ch.id)


async def update_stats(guild):
    for key, name in (await stat_values(guild)).items():
        cid = store.get(f"stat:{guild.id}:{key}")
        ch = guild.get_channel(int(cid)) if cid else None
        if ch and ch.name != name:
            try:
                await ch.edit(name=name, reason="Magma live stats")
            except discord.HTTPException as e:   # renames are rate-limited to 2 per 10 min
                log.info("stats rename later: %s", e)


# ---------------------------------------------------------------- temp voice rooms
async def on_voice(member, before, after):
    if after.channel and layout.canonical(after.channel.name) == layout.CREATE_ROOM:
        ow = dict(after.channel.overwrites)
        ow[member] = discord.PermissionOverwrite(view_channel=True, connect=True, speak=True, manage_channels=True,
                                                 move_members=True, mute_members=True)
        room = await member.guild.create_voice_channel(f"🔥 {member.display_name}'s room"[:100],
                                                       category=after.channel.category, overwrites=ow,
                                                       reason="temporary room")
        store.add_room(room.id, member.id)
        try:
            await member.move_to(room)
        except discord.HTTPException:
            pass
    if before.channel and store.is_room(before.channel.id) and not before.channel.members:
        store.drop_room(before.channel.id)
        try:
            await before.channel.delete(reason="temporary room is empty")
        except discord.HTTPException:
            pass


async def cleanup_rooms(guild):
    for cid in store.rooms():
        ch = guild.get_channel(cid)
        if ch is None:
            store.drop_room(cid)
        elif isinstance(ch, discord.VoiceChannel) and not ch.members:
            store.drop_room(cid)
            await ch.delete(reason="temporary room is empty")


# ---------------------------------------------------------------- tickets
def ticket_embed():
    return embed("Need help? Open a private ticket 🎫",
                 "Press the button, choose the type and describe it. A private thread opens where only you and the "
                 "team can see it.\n\n" + "\n".join(f"{e} **{l}** — {d}" for e, l, d in staff.TICKET_TYPES.values()) +
                 "\n\nFor quick questions, `/ask` or #install-help are faster.")


def faq_suggestions(text):
    text = text.lower()
    scores = {k: sum(w in text for w in words) for k, words in layout.FAQ_KEYWORDS.items()}
    return [k for k, s in sorted(scores.items(), key=lambda kv: -kv[1]) if s][:3]


class TicketModal(discord.ui.Modal):
    topic = discord.ui.TextInput(label="Topic", placeholder="Wi-Fi does not work after installing", max_length=80)
    details = discord.ui.TextInput(label="Details", style=discord.TextStyle.paragraph, max_length=1500,
                                   placeholder="What happened, what you expected, links or message IDs")
    hardware = discord.ui.TextInput(label="Hardware (for technical problems, optional)", required=False,
                                    max_length=200, placeholder="Laptop model / CPU / GPU / Wi-Fi card")

    def __init__(self, kind="support"):
        self.kind = kind
        emoji, label, _d = staff.TICKET_TYPES[kind]
        super().__init__(title=f"{emoji} {label}"[:45])
        if kind != "support":
            self.remove_item(self.hardware)

    async def on_submit(self, inter: discord.Interaction):
        ch = channel(inter.guild, "help-desk")
        emoji = staff.TICKET_TYPES[self.kind][0]
        thread = await ch.create_thread(name=f"{emoji} {inter.user.display_name} — {self.topic.value}"[:100],
                                        type=discord.ChannelType.private_thread, invitable=False,
                                        reason="support ticket")
        await thread.add_user(inter.user)
        e = embed(f"🎫 {self.topic.value}", self.details.value)
        e.set_author(name=inter.user.display_name, icon_url=inter.user.display_avatar.url)
        if self.kind == "support" and self.hardware.value:
            e.add_field(name="Hardware", value=self.hardware.value, inline=False)
        e.add_field(name="Type", value=" ".join(staff.TICKET_TYPES[self.kind][:2]), inline=False)
        if self.kind == "support":
            for k in faq_suggestions(f"{self.topic.value} {self.details.value} {self.hardware.value}"):
                q, a = layout.FAQ[k]
                e.add_field(name=f"💡 Maybe this helps: {q}", value=a[:1024], inline=False)
        team = layout.MOD_ROLES if self.kind == "support" else {"Moderator", "Magma Team"}
        pings = " ".join(r.mention for r in (role(inter.guild, n) for n in team) if r)
        await thread.send(content=f"{inter.user.mention} {pings}", embed=e, view=TicketControls(),
                          allowed_mentions=discord.AllowedMentions(users=True, roles=True))
        await inter.response.send_message(f"Your ticket is open: {thread.mention}", ephemeral=True)


class TicketPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Open a support ticket", emoji="🎫", style=discord.ButtonStyle.primary,
                       custom_id="magma:ticket:open")
    async def open(self, inter, _b):
        await inter.response.send_message("What is your ticket about?", view=staff.ticket_type_view(), ephemeral=True)


class TicketControls(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Close ticket", emoji="✅", style=discord.ButtonStyle.success,
                       custom_id="magma:ticket:close")
    async def close(self, inter, _b):
        if not isinstance(inter.channel, discord.Thread):
            return await inter.response.send_message("Not a ticket.", ephemeral=True)
        await inter.response.send_message(f"Ticket closed by {inter.user.mention}. Thanks! 🌋",
                                          allowed_mentions=NO_PINGS)
        await inter.channel.edit(archived=True, locked=True, reason="ticket closed")


# ---------------------------------------------------------------- bug reports & ideas
class BugModal(discord.ui.Modal, title="Report a bug"):
    summary = discord.ui.TextInput(label="Short summary", max_length=90, placeholder="Store crashes when …")
    version = discord.ui.TextInput(label="Magma version / ISO date", max_length=40, placeholder="2026.12.14")
    hardware = discord.ui.TextInput(label="Hardware", max_length=200, required=False,
                                    placeholder="CPU, GPU, laptop model, VM?")
    steps = discord.ui.TextInput(label="Steps to reproduce", style=discord.TextStyle.paragraph, max_length=1000)
    result = discord.ui.TextInput(label="What did you expect, what happened?", style=discord.TextStyle.paragraph,
                                  max_length=800)

    async def on_submit(self, inter: discord.Interaction):
        e = embed(f"🐞 {self.summary.value}", colour=discord.Colour.red())
        e.set_author(name=inter.user.display_name, icon_url=inter.user.display_avatar.url)
        e.add_field(name="Version", value=self.version.value)
        if self.hardware.value:
            e.add_field(name="Hardware", value=self.hardware.value)
        e.add_field(name="Steps", value=self.steps.value[:1024], inline=False)
        e.add_field(name="Expected / actual", value=self.result.value[:1024], inline=False)
        body = (f"**Version:** {self.version.value}\n**Hardware:** {self.hardware.value or '-'}\n\n"
                f"### Steps\n{self.steps.value}\n\n### Expected / actual\n{self.result.value}\n\n"
                "_Reported from the Magma Linux Discord_")
        url = f"https://github.com/{REPO}/issues/new?" + urllib.parse.urlencode(
            {"title": self.summary.value, "body": body})
        while len(url) > 512:              # Discord's limit for link buttons
            body = body[: int(len(body) * 0.8)] + "…"
            url = f"https://github.com/{REPO}/issues/new?" + urllib.parse.urlencode(
                {"title": self.summary.value, "body": body})
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="File it on GitHub", emoji="🐙", url=url))
        ch = channel(inter.guild, "bug-reports")
        msg = await ch.send(embed=e, view=view)
        await msg.create_thread(name=f"🐞 {self.summary.value}"[:100])
        await inter.response.send_message(f"Thanks! Your report: {msg.jump_url}", ephemeral=True)


class IdeaModal(discord.ui.Modal, title="Suggest a feature"):
    idea = discord.ui.TextInput(label="Your idea in one line", max_length=90)
    details = discord.ui.TextInput(label="Details", style=discord.TextStyle.paragraph, max_length=1500,
                                   required=False)

    async def on_submit(self, inter: discord.Interaction):
        e = embed(f"💡 {self.idea.value}", self.details.value or None, colour=discord.Colour(layout.GOLD))
        e.set_author(name=inter.user.display_name, icon_url=inter.user.display_avatar.url)
        msg = await channel(inter.guild, "feature-requests").send(embed=e)
        for r in ("👍", "👎"):
            await msg.add_reaction(r)
        await msg.create_thread(name=f"💡 {self.idea.value}"[:100])
        await inter.response.send_message(f"Posted! {msg.jump_url}", ephemeral=True)


class BugPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Report a bug", emoji="🐞", style=discord.ButtonStyle.danger, custom_id="magma:bug")
    async def bug(self, inter, _b):
        await inter.response.send_modal(BugModal())


class IdeaPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Suggest a feature", emoji="💡", style=discord.ButtonStyle.primary,
                       custom_id="magma:idea")
    async def idea(self, inter, _b):
        await inter.response.send_modal(IdeaModal())


# ---------------------------------------------------------------- Hall of Lava
async def on_reaction(bot, payload):
    if str(payload.emoji) != STAR or not payload.guild_id or store.starred(payload.message_id):
        return
    guild = bot.get_guild(payload.guild_id)
    src = guild and guild.get_channel_or_thread(payload.channel_id)
    hall = guild and channel(guild, "hall-of-lava")
    if not src or not hall or src.id == hall.id:
        return
    cat = getattr(src, "category", None) or getattr(getattr(src, "parent", None), "category", None)
    if cat and cat.name in NO_XP_CATEGORIES:
        return
    # read through Sentinel, which has the message-content intent
    reader = getattr(bot, "peer", None) or bot
    rch = reader.get_channel(src.id) or src
    try:
        msg = await rch.fetch_message(payload.message_id)
    except discord.HTTPException:
        return
    count = next((r.count for r in msg.reactions if str(r.emoji) == STAR), 0)
    if count < STAR_MIN or msg.author.bot:
        return
    store.star(msg.id, 0)
    e = discord.Embed(description=msg.content[:3500] or None, colour=ORANGE, timestamp=msg.created_at)
    e.set_author(name=msg.author.display_name, icon_url=msg.author.display_avatar.url)
    img = next((a.url for a in msg.attachments if (a.content_type or "").startswith("image/")), None)
    if img:
        e.set_image(url=img)
    e.set_footer(text=f"{STAR} {count} · #{src.name}")
    view = discord.ui.View()
    view.add_item(discord.ui.Button(label="Jump to message", url=msg.jump_url))
    posted = await hall.send(embed=e, view=view)
    store.star(msg.id, posted.id)


# ---------------------------------------------------------------- feeds
async def post_commits(guild):
    ch = channel(guild, "magma-dev")
    if ch is None:
        return
    commits = json.loads(await afetch(COMMITS_API))
    key = f"commits:{guild.id}"
    last = store.get(key)
    new = []
    for c in commits:
        if c["sha"] == last:
            break
        new.append(c)
    if last is None:
        new = new[:3]
    if not new:
        return
    store.put(key, commits[0]["sha"])
    lines = [f"[`{c['sha'][:7]}`]({c['html_url']}) {c['commit']['message'].splitlines()[0][:90]}"
             for c in reversed(new)]
    e = embed(f"🔨 {len(new)} new commit{'s' if len(new) > 1 else ''} on main", "\n".join(lines),
              url=f"https://github.com/{REPO}/commits/main")
    await ch.send(embed=e)


def tip_of_today():
    return layout.TIPS[datetime.date.today().toordinal() % len(layout.TIPS)]


async def post_tip(guild):
    ch = channel(guild, "general")
    now = datetime.datetime.now(datetime.timezone.utc)
    key = f"tip:{guild.id}"
    if ch is None or now.hour < 10 or store.get(key) == now.date().isoformat():
        return
    store.put(key, now.date().isoformat())
    await ch.send(embed=embed("💡 Magma tip of the day", tip_of_today()))


async def post_daily_ctf(guild):
    ch = channel(guild, "ctf")
    key = f"ctfpost:{guild.id}"
    today = datetime.date.today().isoformat()
    if ch is None or store.get(key) == today:
        return
    store.put(key, today)
    await ch.send(embed=games.ctf_embed(), view=games.CTFView())


async def periodic(bot):
    """Called from the Magma bot's 10-minute loop."""
    await refresh_sim()
    for g in bot.guilds:
        for job in (post_commits, post_tip, update_stats, post_daily_ctf):
            try:
                await job(g)
            except Exception:  # noqa: BLE001
                log.exception("%s failed for %s", job.__name__, g.name)


# ================================================================= quiz

QUIZ = [
    ("What will you mostly do on Magma?", [
        ("Everyday stuff", "🏠", {"modes": ["daily"]}),
        ("Gaming", "🎮", {"modes": ["daily", "gaming"], "role": "Gamer"}),
        ("Security / CTFs", "🛡️", {"modes": ["daily", "cyber"], "role": "Hacker"}),
        ("Revive an old PC", "🐢", {"modes": ["lite"]}),
    ]),
    ("Do you need Android or Windows apps?", [
        ("Yes, apps", "🤖", {"modes": ["compat"], "role": "Android & Windows"}),
        ("A full Windows with my GPU", "🪟", {"modes": ["compat", "winvm"], "role": "Android & Windows"}),
        ("No", "🚫", {}),
    ]),
    ("How private do you need to be?", [
        ("Normal", "🙂", {"level": "standard"}),
        ("Private", "🔒", {"level": "strict"}),
        ("Paranoid", "🕵️", {"level": "paranoid"}),
    ]),
]


class QuizView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=600)
        self.step = 0
        self.modes, self.roles, self.level = [], [], "strict"
        self.show()

    def show(self):
        self.clear_items()
        for label, emoji, result in QUIZ[self.step][1]:
            b = discord.ui.Button(label=label, emoji=emoji, style=discord.ButtonStyle.secondary)
            b.callback = self.make_cb(result)
            self.add_item(b)

    def text(self):
        return f"**Which Magma mode fits you?** ({self.step + 1}/{len(QUIZ)})\n{QUIZ[self.step][0]}"

    def make_cb(self, result):
        async def cb(inter):
            for m in result.get("modes", []):
                if m not in self.modes:
                    self.modes.append(m)
            if result.get("role") and result["role"] not in self.roles:
                self.roles.append(result["role"])
            self.level = result.get("level", self.level)
            self.step += 1
            if self.step < len(QUIZ):
                self.show()
                return await inter.response.edit_message(content=self.text(), view=self)
            await inter.response.edit_message(content=None, embed=self.result_embed(), view=self.result_view())
        return cb

    def result_embed(self):
        modes = self.modes or ["daily"]
        cmds = [f"sudo magma-mode enable {m}" for m in modes] + [f"sudo magma-opsec level {self.level}"]
        e = embed("Your Magma setup 🌋", f"**Modes:** {', '.join(modes)}\n**OPSEC level:** {self.level}\n\n"
                  "Pick them in the installer, or later:\n```\n" + "\n".join(cmds) + "\n```")
        self.try_cmds = [f"sudo magma-mode enable {m}" for m in modes if m != "daily"][:3] + \
                        [f"sudo magma-opsec level {self.level}", "magma-opsec status"]
        return e

    def result_view(self):
        v = discord.ui.View(timeout=600)
        url = SITE + "try/#run=" + urllib.parse.quote(";".join(self.try_cmds))
        v.add_item(discord.ui.Button(label="Try this setup in the simulator", emoji="🌐", url=url[:512]))
        for name in self.roles:
            b = discord.ui.Button(label=f"Get the {name} role", emoji=layout.SELF_ROLES[name][0],
                                  style=discord.ButtonStyle.primary)

            async def cb(inter, name=name):
                r = role(inter.guild, name)
                if r:
                    await inter.user.add_roles(r, reason="quiz")
                await inter.response.send_message(f"Added **{name}**", ephemeral=True)
            b.callback = cb
            v.add_item(b)
        return v


# ================================================================= commands

def register(bot, with_music=True):
    tree = bot.tree
    games.register(bot)
    if with_music:
        music.register(bot)

    @tree.command(description="Ask Magma AI anything")
    @app_commands.describe(question="your question, in any language")
    async def ask(inter: discord.Interaction, question: str):
        await inter.response.defer(thinking=True)
        text = await ai.answer(inter.user, question, getattr(inter.channel, "name", ""))
        parts = ai.chunks(f"> {question[:300]}\n\n{text}")
        await inter.followup.send(parts[0])
        for p in parts[1:]:
            await inter.followup.send(p)

    @tree.command(description="Magma Academy: open a free course")
    async def course(inter: discord.Interaction):
        v = discord.ui.View(timeout=600)
        v.add_item(courses.CourseSelect())
        await inter.response.send_message(embed=courses.academy_embed(), view=v, ephemeral=True)

    @tree.command(description="Your progress in Magma Academy")
    async def progress(inter: discord.Interaction, member: discord.Member = None):
        await inter.response.send_message(embed=courses.progress_embed(inter.guild, member or inter.user),
                                          ephemeral=member is None)

    @tree.command(name="try", description="Try Magma Linux: a simulated Magma Terminal (only you see it)")
    @app_commands.describe(public="Show it to everyone in this channel")
    async def try_(inter: discord.Interaction, public: bool = False):
        await open_terminal(inter, public)

    async def run_complete(_inter, current: str):
        sim = MagmaSim(SIM_DATA)
        return [app_commands.Choice(name=c, value=c) for c in sim.completions(current)[:25]]

    @tree.command(description="Run a command in the Magma simulator and show the output")
    @app_commands.describe(command="e.g. magma-opsec status")
    @app_commands.autocomplete(command=run_complete)
    async def run(inter: discord.Interaction, command: str):
        s = session_for(inter.user)
        cmd = clean_cmd(command)
        out = s.sim.run(cmd, discord=True)["out"] if cmd else ""
        s.history.append(cmd)
        body = to_discord_ansi(f"{s.prompt()}{cmd}\n{out}").replace("```", "ˋˋˋ")
        if len(body) > 1850:
            body = body[:1850] + "\n…"
        view = discord.ui.View()
        view.add_item(discord.ui.Button(label="Open in browser", emoji="🌐", url=s.browser_url()))
        await inter.response.send_message(f"```ansi\n{body}\n```", view=view)

    @tree.command(description="Your Heat level card")
    async def rank(inter: discord.Interaction, member: discord.Member = None):
        member = member or inter.user
        await inter.response.defer()
        total = store.xp_of(inter.guild.id, member.id)
        level, xp_in, xp_need = store.level_for(total)
        title = level_title(member)
        png = await asyncio.to_thread(cards.rank_card, member.display_name, await avatar_bytes(member), level,
                                      xp_in, xp_need, store.rank_of(inter.guild.id, member.id), total,
                                      title.split(" ", 1)[-1] if title else None)
        await inter.followup.send(file=discord.File(png, "rank.png"))

    @tree.command(description="The hottest members of the server")
    async def leaderboard(inter: discord.Interaction):
        rows = store.top(inter.guild.id, 10)
        medals = ["🥇", "🥈", "🥉"]
        lines = []
        for i, (uid, xp) in enumerate(rows):
            m = inter.guild.get_member(uid)
            lvl = store.level_for(xp)[0]
            lines.append(f"{medals[i] if i < 3 else f'`#{i + 1}`'} **{m.display_name if m else 'someone'}** — "
                         f"Heat {lvl} · {xp:,}")
        await inter.response.send_message(embed=embed("🔥 Heat leaderboard", "\n".join(lines) or
                                                      "Nobody has any Heat yet — start chatting!"))

    @tree.command(description="A Magma Linux tip")
    async def tip(inter: discord.Interaction):
        await inter.response.send_message(embed=embed("💡 Magma tip", random.choice(layout.TIPS)))

    @tree.command(description="Which Magma mode fits you? A 3-question quiz")
    async def whichmode(inter: discord.Interaction):
        v = QuizView()
        await inter.response.send_message(v.text(), view=v, ephemeral=True)

    @tree.command(description="Post a Magma Linux wallpaper")
    @app_commands.choices(name=[app_commands.Choice(name=k, value=v) for k, v in WALLPAPERS.items()])
    async def wallpaper(inter: discord.Interaction, name: app_commands.Choice[str] = None):
        file = name.value if name else random.choice(list(WALLPAPERS.values()))
        label = name.name if name else next(k for k, v in WALLPAPERS.items() if v == file)
        e = embed(f"🖼️ {label}", f"`magma-wallpaper /usr/share/backgrounds/magma/wallpaper-{file}.png`",
                  url=f"{SITE}assets/wallpapers/wallpaper-{file}.jpg")
        e.set_image(url=f"{SITE}assets/wallpapers/wallpaper-{file}.jpg")
        await inter.response.send_message(embed=e)

    @tree.command(description="Look up a package (Arch, Magma repo and Magma Store)")
    @app_commands.describe(name="exact package name, e.g. nmap")
    async def pkg(inter: discord.Interaction, name: str):
        await inter.response.defer()
        name = re.sub(r"[^a-z0-9@._+-]", "", name.lower())[:60]
        e = embed(f"📦 {name}")
        found = False
        try:
            magma = parse_repo(await afetch(REPO_DB, 30))
            if name in magma:
                v, d = magma[name]
                e.add_field(name="[magma] (signed Magma repo)", value=f"{v} — {d}", inline=False)
                found = True
        except Exception:  # noqa: BLE001
            pass
        try:
            res = json.loads(await afetch("https://archlinux.org/packages/search/json/?name="
                                          + urllib.parse.quote(name)))["results"]
            for p in res[:2]:
                e.add_field(name=f"[{p['repo']}] Arch Linux", value=f"{p['pkgver']}-{p['pkgrel']} — {p['pkgdesc']}"
                            f"\n{p.get('url') or ''}"[:1024], inline=False)
                found = True
        except Exception:  # noqa: BLE001
            pass
        if not bot.catalog["apps"]:
            try:
                bot.catalog = json.loads(await afetch(CLOUD + "/api/catalog"))
            except Exception:  # noqa: BLE001
                pass
        for a in bot.catalog["apps"]:
            if a["source"].get("id") == name or a["name"].lower() == name:
                e.add_field(name="Magma Store", value=f"**{a['name']}** — {a['summary']}", inline=False)
                found = True
        if found:
            e.add_field(name="Install", value=f"`sudo pacman -S {name}` or Magma Store", inline=False)
        else:
            e.description = ("Not in the official repos or the Magma repo. Try Flathub in Magma Store, "
                             "or the AUR: `paru -S " + name + "`")
        await inter.followup.send(embed=e)
