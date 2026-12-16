#!/usr/bin/env python3
"""Magma Linux Discord bots, run in one process.

  Magma           builds and maintains the server (channels, roles, permissions,
                  icon), welcomes people, posts releases and repository updates,
                  answers /download /status /store /faq /opsec /modes, role picker
  Magma Sentinel  moderation: verification gate, anti-spam, anti-raid, anti-scam,
                  invite filter, mod log, /warn /timeout /purge /lockdown /slowmode

Environment: MAGMA_TOKEN, SENTINEL_TOKEN (Fly secrets). Optional MAGMA_GUILD_ID.
"""
import asyncio
import datetime
import hashlib
import io
import json
import logging
import os
import re
import tarfile
import time
import urllib.request
from collections import defaultdict, deque

import discord
from discord import app_commands
from discord.ext import tasks

import layout

log = logging.getLogger("magma-discord")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")

from common import *  # noqa: F401,F403 — shared constants and helpers
from common import afetch, channel, embed, is_staff, mention, parse_repo, role
import features
import store


# never let user text make the bots ping @everyone/@here (they are administrators)
SAFE_MENTIONS = discord.AllowedMentions(everyone=False, roles=False, users=True, replied_user=False)


# ============================================================== Magma

class RolePicker(discord.ui.View):
    """Persistent self-role buttons (survive restarts thanks to fixed custom_ids)."""

    def __init__(self):
        super().__init__(timeout=None)
        for name, (emoji, _desc) in layout.SELF_ROLES.items():
            btn = discord.ui.Button(label=name, emoji=emoji, style=discord.ButtonStyle.secondary,
                                    custom_id=f"magma:role:{name}")
            btn.callback = self.make_cb(name)
            self.add_item(btn)

    @staticmethod
    def make_cb(name):
        async def cb(inter: discord.Interaction):
            r = role(inter.guild, name)
            if r is None:
                return await inter.response.send_message("That role is missing — ask the team.", ephemeral=True)
            if r in inter.user.roles:
                await inter.user.remove_roles(r, reason="self-role")
                await inter.response.send_message(f"Removed **{name}**.", ephemeral=True)
            else:
                await inter.user.add_roles(r, reason="self-role")
                await inter.response.send_message(f"Added **{name}** {layout.SELF_ROLES[name][0]}", ephemeral=True)
        return cb


class Magma(discord.Client):
    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        super().__init__(intents=intents, allowed_mentions=SAFE_MENTIONS)
        self.tree = app_commands.CommandTree(self)
        self.catalog = {"apps": []}
        self.peer = None                 # Magma Sentinel (reads message content for the Hall of Lava)
        register_magma_commands(self)
        features.register(self, with_music=not os.environ.get("FM_TOKEN"))

    async def setup_hook(self):
        for v in (RolePicker(), features.TryPanel(), features.TicketPanel(), features.TicketControls(),
                  features.BugPanel(), features.IdeaPanel(), features.courses.AcademyPanel(), features.games.CTFView(),
                  *(V() for V in features.staff.VIEWS)):
            self.add_view(v)
        await features.refresh_sim()
        await self.tree.sync()
        self.watch.start()

    async def on_ready(self):
        log.info("Magma ready as %s in %d guild(s)", self.user, len(self.guilds))
        await self.change_presence(activity=discord.Game("Magma Linux · /download"))
        for g in self.guilds:
            await build_server(self, g, sync=True)

    async def on_guild_join(self, guild):
        log.info("joined %s — building the server", guild.name)
        await build_server(self, guild, sync=True)

    async def on_member_join(self, member):
        if member.bot:                # a new bot: give it access to the bot-only channels
            await build_server(self, member.guild, sync=True)
            return
        ch = channel(member.guild, "welcome")
        if ch:
            e = embed(f"Welcome, {member.display_name}! 🌋",
                      f"Glad to have you here. Read {mention(member.guild, 'rules')}, then press **I accept** in "
                      f"{mention(member.guild, 'verify')} to unlock the server.")
            number = sum(not m.bot for m in member.guild.members)
            png = await asyncio.to_thread(features.cards.welcome_card, member.display_name,
                                          await features.avatar_bytes(member), number, member.guild.name)
            e.set_image(url="attachment://welcome.png")
            await ch.send(content=member.mention, embed=e, file=discord.File(png, "welcome.png"),
                          allowed_mentions=discord.AllowedMentions(users=True))

    async def on_message(self, msg):
        await features.on_message_xp(msg)
        # @Magma <question> -> Magma AI (mentions carry their content even without the content intent)
        if (not msg.author.bot and msg.guild and self.user in msg.mentions
                and layout.canonical(msg.channel.name) != "ask-ai"):
            question = re.sub(rf"<@!?{self.user.id}>", "", msg.content).strip()
            await features.ai.reply_to(msg, msg.channel, question)

    async def on_voice_state_update(self, member, before, after):
        try:
            await features.on_voice(member, before, after)
        except discord.HTTPException as e:
            log.warning("temp room: %s", e)

    async def on_raw_reaction_add(self, payload):
        try:
            await features.on_reaction(self, payload)
        except discord.HTTPException as e:
            log.warning("hall of lava: %s", e)

    # ---------------------------------------------------------- watchers
    @tasks.loop(minutes=10)
    async def watch(self):
        for g in self.guilds:
            try:
                await post_new_releases(g)
                await post_package_updates(g)
            except Exception:  # noqa: BLE001 — a network hiccup must not kill the loop
                log.exception("watcher failed for %s", g.name)
        await features.periodic(self)

    @watch.before_loop
    async def before_watch(self):
        await self.wait_until_ready()


def overwrites_for(guild, mode):
    everyone = guild.default_role
    member = role(guild, layout.MEMBER_ROLE)
    staff = [role(guild, n) for n in layout.STAFF_ROLES]
    me = guild.me
    allow_all = discord.PermissionOverwrite(view_channel=True, send_messages=True, connect=True, speak=True)
    read_only = discord.PermissionOverwrite(view_channel=True, send_messages=False, add_reactions=True,
                                            connect=False, create_public_threads=False)
    hidden = discord.PermissionOverwrite(view_channel=False)
    bot_perms = discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_messages=True,
                                            embed_links=True, attach_files=True, read_message_history=True)
    ow = {me: discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_messages=True,
                                          embed_links=True, attach_files=True, manage_channels=True)}
    for m in guild.members:          # every bot (e.g. Magma Sentinel) can post its panels and logs
        if m.bot and m != me:
            ow[m] = bot_perms
    for s in staff:
        if s:
            ow[s] = discord.PermissionOverwrite(view_channel=True, send_messages=True, manage_messages=True,
                                                connect=True, speak=True)
    if mode == "public":
        ow[everyone] = discord.PermissionOverwrite(view_channel=True, send_messages=False, add_reactions=False)
    elif mode == "info":
        ow[everyone] = read_only
    elif mode == "member":
        ow[everyone] = hidden
        if member:
            ow[member] = allow_all
    elif mode == "readonly":
        ow[everyone] = hidden
        if member:
            ow[member] = read_only
    elif mode == "staff":
        ow[everyone] = hidden
        if member:
            ow[member] = hidden
    elif mode.startswith("lang:"):
        ow[everyone] = hidden
        lang = role(guild, mode[5:])
        if lang:
            ow[lang] = allow_all
    return ow


async def build_server(bot, guild, sync=False):
    """Create everything in layout.py that is missing. Never deletes anything.
    With sync=True, also reset the permissions of existing channels."""
    if not guild.me.guild_permissions.administrator:
        log.warning("%s: Magma needs the Administrator permission to build the server", guild.name)
        return
    # roles (staff above member above self roles)
    for name, (colour, hoist, mentionable) in layout.STAFF_ROLES.items():
        if not role(guild, name):
            if name in layout.ADMIN_ROLES:
                perms = discord.Permissions(administrator=True)
            elif name == "Moderator":
                perms = discord.Permissions(manage_messages=True, kick_members=True, ban_members=True,
                                            moderate_members=True, manage_threads=True, mute_members=True,
                                            move_members=True, view_audit_log=True, manage_nicknames=True)
            else:   # Helper
                perms = discord.Permissions(manage_threads=True, mute_members=True, move_members=True)
            await guild.create_role(name=name, colour=discord.Colour(colour), hoist=hoist,
                                    mentionable=mentionable, permissions=perms, reason="Magma setup")
    if not role(guild, layout.MEMBER_ROLE):
        await guild.create_role(name=layout.MEMBER_ROLE, colour=discord.Colour(0xD8CBC4), reason="Magma setup")
    for name in [*layout.SELF_ROLES, *layout.LANGUAGES, *features.courses.GRAD_ROLES]:
        if not role(guild, name):
            await guild.create_role(name=name, mentionable=(name in ("Release pings", "Game night")),
                                    reason="Magma setup")
    # the server owner gets the Owner role
    owner_role = role(guild, "👑 Owner")
    owner = guild.owner or (await guild.fetch_member(guild.owner_id))
    if owner_role and owner and owner_role not in owner.roles:
        try:
            await owner.add_roles(owner_role, reason="server owner")
        except discord.HTTPException as e:
            log.warning("owner role: %s", e)
    # co-owners (layout.CO_OWNERS) get the Co-Owner role
    co_role = role(guild, "👑 Co-Owner")
    for uid in getattr(layout, "CO_OWNERS", ()):
        try:
            m = guild.get_member(uid) or await guild.fetch_member(uid)
            if co_role and co_role not in m.roles:
                await m.add_roles(co_role, reason="co-owner")
        except discord.HTTPException as e:
            log.warning("co-owner role for %s: %s", uid, e)

    # categories and channels (in blueprint order, below the live stats)
    for cat_pos, (cat_name, chans) in enumerate(layout.CATEGORIES, start=1):
        cat = discord.utils.get(guild.categories, name=cat_name)
        if not cat:
            cat = await guild.create_category(cat_name, reason="Magma setup")

        for pos, (name, kind, topic, mode) in enumerate(chans):
            ow = overwrites_for(guild, mode)
            ch = channel(guild, name)
            shown = layout.display(name, kind)
            if ch is None:
                if kind == "voice":
                    ch = await guild.create_voice_channel(shown, category=cat, overwrites=ow, reason="Magma setup")
                else:
                    ch = await guild.create_text_channel(shown, category=cat, topic=topic, overwrites=ow,
                                                         reason="Magma setup")
                    if kind == "announcement" and "NEWS" in guild.features:
                        await ch.edit(type=discord.ChannelType.news)
            elif sync:
                edit = {"category": cat, "overwrites": ow, "position": pos}
                if ch.name != shown and ch.name != shown.lower():
                    edit["name"] = shown
                if kind != "voice" and topic and getattr(ch, "topic", None) != topic:
                    edit["topic"] = topic
                try:
                    await ch.edit(**edit, reason="Magma setup (sync)")
                except discord.HTTPException as e:
                    log.warning("sync #%s: %s", name, e)

    if sync:
        await order_categories(guild)

    # server settings and icon
    edits = {"verification_level": discord.VerificationLevel.medium,
             "explicit_content_filter": discord.ContentFilter.all_members,
             "default_notifications": discord.NotificationLevel.only_mentions,
             "system_channel": channel(guild, "welcome")}
    if guild.icon is None:
        try:
            edits["icon"] = await afetch(ICON_URL)
        except Exception:  # noqa: BLE001
            log.warning("could not download the server icon")
    try:
        await guild.edit(**edits, reason="Magma setup")
    except discord.HTTPException as e:
        log.warning("guild edit: %s", e)

    # keep Member and the self roles at the bottom so both bots can hand them out
    try:
        await features.build_extras(bot, guild)
    except discord.HTTPException as e:
        log.warning("extras: %s", e)
    await order_roles(guild)

    await post_once(guild, "welcome", "magma:welcome", welcome_embed(guild), refresh=True)
    await post_once(guild, "rules", "magma:rules", rules_embed())
    await post_once(guild, "roles", "magma:roles", roles_embed(), view=RolePicker(), refresh=sync)
    await post_once(guild, "faq", "magma:faq", faq_embed())
    log.info("%s: server layout is complete", guild.name)


def desired_role_order(guild):
    """Bottom-up: self roles, languages, graduates, Member, Heat levels, other bots (Sentinel must sit above
    Member to hand it out), then staff from Helper up to Owner. Magma's own role stays on top."""
    names = [*layout.SELF_ROLES, *layout.LANGUAGES, *features.courses.GRAD_ROLES, layout.MEMBER_ROLE,
             *(n for n, _c in layout.LEVEL_ROLES.values())]
    roles = [role(guild, n) for n in names]
    roles += [r for r in guild.roles if r.managed and r.is_bot_managed() and r != guild.me.top_role]
    roles += [role(guild, n) for n in reversed(list(layout.STAFF_ROLES))]
    return [r for r in roles if r]


async def order_categories(guild):
    """Live stats first, then the blueprint's categories, then anything else (e.g. Discord's defaults)."""
    names = [layout.STATS_CATEGORY, *(n for n, _c in layout.CATEGORIES)]
    cats = sorted(guild.categories, key=lambda c: c.position)
    want = [c for n in names for c in cats if c.name == n] + [c for c in cats if c.name not in names]
    if [c.id for c in cats] == [c.id for c in want]:
        return
    try:
        await guild._state.http.bulk_channel_update(
            guild.id, [{"id": c.id, "position": i} for i, c in enumerate(want)], reason="Magma category order")
    except discord.HTTPException as e:
        log.warning("category order: %s", e)


async def order_roles(guild):
    """New roles start tied at position 1 and a bot can't place a role above its own. First (only when there are
    ties) each role is moved just below Magma, lowest first, which makes Discord renumber everything; then the
    whole order is set in one call with fresh positions."""
    fresh = {r.id: r.position for r in await guild.fetch_roles()}
    want = desired_role_order(guild)
    top = fresh.get(guild.me.top_role.id, 0)
    if len({fresh.get(r.id) for r in want}) < len(want) or top <= len(want):
        for r in want:
            try:
                top = {x.id: x.position for x in await guild.fetch_roles()}[guild.me.top_role.id]
                await guild.edit_role_positions({r: max(1, top - 1)}, reason="Magma role order")
            except discord.HTTPException as e:
                log.warning("role order (%s): %s", r.name, e)
                return
        fresh = {r.id: r.position for r in await guild.fetch_roles()}
        top = fresh[guild.me.top_role.id]
    if [r.id for r in sorted(want, key=lambda r: fresh.get(r.id, 0))] == [r.id for r in want]:
        return
    base = top - len(want)          # stack the managed roles right below Magma
    try:
        await guild.edit_role_positions({r: base + i for i, r in enumerate(want)}, reason="Magma role order")
    except discord.HTTPException as e:
        log.warning("role order: %s", e)


async def post_once(guild, chan, marker, e, view=None, refresh=False):
    """Post a pinned message once; the marker in the footer finds it again. refresh=True updates it in place."""
    ch = channel(guild, chan)
    if ch is None:
        return
    async for m in ch.history(limit=50):
        if m.author == guild.me and m.embeds and (m.embeds[0].footer.text or "").endswith(marker):
            if refresh:
                e.set_footer(text=f"Magma Linux · {marker}", icon_url=ICON_URL)
                try:
                    await m.edit(embed=e, view=view)
                except discord.HTTPException as ex:
                    log.warning("refresh %s: %s", marker, ex)
            return
    e.set_footer(text=f"Magma Linux · {marker}", icon_url=ICON_URL)
    msg = await ch.send(embed=e, view=view)
    try:
        await msg.pin()
    except discord.HTTPException:
        pass


def welcome_embed(guild):
    e = embed("Welcome to Magma Linux 🌋",
              "Arch at its core. CachyOS speed in every package. Privacy switched on from the very first boot.\n\n"
              f"1. Read {mention(guild, 'rules')}\n2. Press **I accept** in {mention(guild, 'verify')}\n"
              f"3. Pick your roles in {mention(guild, 'roles')}\n\n"
              f"**Download:** `/download` · **Website:** {SITE}\n**Source:** https://github.com/{REPO}"
              "\n**TikTok:** https://www.tiktok.com/@magma.linux")
    e.set_image(url=f"{SITE}assets/og.png")
    return e


def rules_embed():
    return embed("Server rules", "\n".join(f"**{i}.** {r}" for i, r in enumerate(layout.RULES, 1)))


def roles_embed():
    return embed("Pick your roles",
                 "\n".join(f"{emoji} **{name}** — {desc}" for name, (emoji, desc) in layout.SELF_ROLES.items())
                 + "\n\nPress a button to add or remove a role.")


def faq_embed():
    e = embed("Frequently asked questions", "Use `/faq` in any channel to post an answer.")
    for _key, (q, a) in layout.FAQ.items():
        e.add_field(name=q, value=a[:1024], inline=False)
    return e


async def recent_markers(ch, limit=50):
    found = set()
    async for m in ch.history(limit=limit):
        for e in m.embeds:
            if e.footer and e.footer.text:
                found.add(e.footer.text.rsplit("·", 1)[-1].strip())
    return found


async def post_new_releases(guild):
    ch = channel(guild, "releases")
    if ch is None:
        return
    releases = json.loads(await afetch(RELEASES_API))
    seen = await recent_markers(ch)
    ping = role(guild, "Release pings")
    for rel in reversed(releases[:5]):
        tag = rel["tag_name"]
        if rel.get("draft") or f"release:{tag}" in seen:
            continue
        e = embed(f"🌋 {rel['name'] or tag}", (rel.get("body") or "")[:1800], url=rel["html_url"])
        size = sum(a["size"] for a in rel.get("assets", []) if ".iso.part" in a["name"])
        if size:
            e.add_field(name="ISO", value=f"{size / 1e9:.1f} GB in {sum('.iso.part' in a['name'] for a in rel['assets'])} parts")
        e.set_footer(text=f"Magma Linux · release:{tag}", icon_url=ICON_URL)
        await ch.send(content=ping.mention if ping else None, embed=e,
                      allowed_mentions=discord.AllowedMentions(roles=True))
        ann = channel(guild, "announcements")
        if ann:
            await ann.send(embed=embed(f"Magma Linux {tag} is out!", f"{rel['html_url']}"))


async def post_package_updates(guild):
    ch = channel(guild, "package-updates")
    if ch is None:
        return
    db = await afetch(REPO_DB, 30)
    digest = hashlib.sha256(db).hexdigest()[:16]
    seen = await recent_markers(ch, 20)
    if f"repo:{digest}" in seen:
        return
    pkgs = parse_repo(db)
    # compare with the previous snapshot stored in the last post's fields
    prev = {}
    async for m in ch.history(limit=20):
        if m.author == guild.me and m.embeds and m.embeds[0].description:
            prev = dict(re.findall(r"`([\w.+-]+)` ([\w.:+-]+)", m.embeds[0].description))
            break
    changed = [(n, v, d) for n, (v, d) in sorted(pkgs.items()) if prev.get(n) != v]
    if prev and not changed:
        return
    lines = [f"`{n}` {v}" + (f" — {d[:60]}" if d else "") for n, v, d in (changed or [(n, v, d) for n, (v, d) in sorted(pkgs.items())])]
    title = "📦 Repository updated" if prev else "📦 The signed [magma] repository"
    e = embed(title, "\n".join(lines)[:3900])
    e.add_field(name="Update", value="`magma-update` or `sudo pacman -Syu`")
    e.set_footer(text=f"Magma Linux · repo:{digest}", icon_url=ICON_URL)
    await ch.send(embed=e)


def register_magma_commands(bot):
    tree = bot.tree

    @tree.command(description="Download Magma Linux")
    async def download(inter: discord.Interaction):
        await inter.response.defer()
        try:
            rel = json.loads(await afetch(RELEASES_API))[0]
            parts = [a for a in rel["assets"] if ".iso.part" in a["name"]]
            desc = "\n".join(f"[{a['name']}]({a['browser_download_url']}) — {a['size'] / 1e9:.2f} GB" for a in parts)
            desc += "\n\nJoin the parts:\n```cat magma-linux-*.iso.part-* > magma-linux.iso```"
            e = embed(f"Download {rel['name']}", desc, url=rel["html_url"])
        except Exception:  # noqa: BLE001
            e = embed("Download Magma Linux", f"https://github.com/{REPO}/releases/latest")
        await inter.followup.send(embed=e)

    @tree.command(description="Status of the Magma Linux services")
    async def status(inter: discord.Interaction):
        await inter.response.defer()
        checks = [("Website + signed repo (GitHub Pages)", SITE + "repo/x86_64/magma.db"),
                  ("Magma cloud (Fly.io)", CLOUD + "/health"),
                  ("Repository mirror (Fly.io)", REPO_DB),
                  ("Store catalog", CLOUD + "/api/catalog")]
        e = embed("Magma Linux status")
        for name, url in checks:
            t = time.monotonic()
            try:
                await afetch(url, 20)
                e.add_field(name=name, value=f"🟢 up · {int((time.monotonic() - t) * 1000)} ms", inline=False)
            except Exception:  # noqa: BLE001
                e.add_field(name=name, value="🔴 down", inline=False)
        try:
            v = json.loads(await afetch(CLOUD + "/api/version"))
            e.add_field(name="Latest release", value=v["latest"])
        except Exception:  # noqa: BLE001
            pass
        await inter.followup.send(embed=e)

    @tree.command(description="Search Magma Store")
    @app_commands.describe(query="app name or keyword")
    async def store(inter: discord.Interaction, query: str):
        await inter.response.defer()
        if not bot.catalog["apps"]:
            try:
                bot.catalog = json.loads(await afetch(CLOUD + "/api/catalog"))
            except Exception:  # noqa: BLE001
                return await inter.followup.send("The store catalog is unavailable right now.")
        q = query.lower()
        hits = [a for a in bot.catalog["apps"] if q in (a["name"] + a["summary"] + a["category"]).lower()][:8]
        if not hits:
            return await inter.followup.send(embed=embed(f"No apps for “{query}”",
                                                         "Magma Store also searches all of Arch and Flathub on your PC."))
        src = {"pacman": "Arch · CachyOS · Magma", "flatpak": "Flathub", "android": "Android (F-Droid)",
               "windows": "Windows"}
        e = embed(f"Magma Store · {query}")
        for a in hits:
            e.add_field(name=f"{a['name']} — {src.get(a['source']['type'], '')}", value=a["summary"], inline=False)
        await inter.followup.send(embed=e)

    @tree.command(description="Answers to common questions")
    @app_commands.choices(topic=[app_commands.Choice(name=v[0], value=k) for k, v in layout.FAQ.items()])
    async def faq(inter: discord.Interaction, topic: app_commands.Choice[str]):
        q, a = layout.FAQ[topic.value]
        await inter.response.send_message(embed=embed(q, a))

    @tree.command(description="Magma's modes")
    async def modes(inter: discord.Interaction):
        e = embed("Magma modes", "Mix as many as you like: `sudo magma-mode enable <mode>`")
        for name, desc in [("daily", "Office, mail, media, Flatpak — like Linux Mint"),
                           ("compat", "Android (Waydroid) and Windows (Wine/Proton) apps — on by default"),
                           ("cyber", "Penetration-testing toolkit like Kali, + `magma-mode blackarch`"),
                           ("gaming", "Steam, Proton, Lutris, Heroic, GameMode, MangoHud"),
                           ("winvm", "Windows 10 LTSC VM with GPU passthrough"),
                           ("lite", "No effects or indexing, for older PCs")]:
            e.add_field(name=name, value=desc, inline=False)
        await inter.response.send_message(embed=e)

    @tree.command(description="OPSEC tips for Magma Linux")
    @app_commands.choices(topic=[app_commands.Choice(name=n, value=n) for n in
                                 ("overview", "tor", "killswitch", "dns", "levels", "mac")])
    async def opsec(inter: discord.Interaction, topic: app_commands.Choice[str]):
        text = {
            "overview": "`magma-opsec status` shows firewall, encrypted DNS, MAC randomization, Tor, kill switch, "
                        "AppArmor and kernel hardening at a glance.",
            "tor": "`sudo magma-opsec anon on` sends all TCP and DNS through Tor and blocks everything else. "
                   "`magma-opsec anon status` verifies it with check.torproject.org.",
            "killswitch": "Connect your VPN, then `sudo magma-opsec killswitch on`. If the VPN drops nothing leaks; "
                          "it stays armed across reboots until `killswitch off`.",
            "dns": "DNS-over-TLS to Quad9 by default. Switch with `sudo magma-opsec dns mullvad|cloudflare|quad9`.",
            "levels": "`sudo magma-opsec level standard|strict|paranoid` — strict adds memory zeroing and required "
                      "DoT; paranoid adds SMT off, kernel lockdown and RAM-only logs.",
            "mac": "Wi-Fi gets a new random MAC on every connection. `sudo magma-opsec mac new` reconnects "
                   "everything with a fresh one.",
        }[topic.value]
        await inter.response.send_message(embed=embed(f"OPSEC · {topic.value}", text))

    @tree.command(description="About Magma Linux")
    async def about(inter: discord.Interaction):
        e = embed("Magma Linux", "Arch-based, CachyOS-fast, private by default. Its own desktop, terminal and "
                                 "store; Android and Windows apps; a Windows VM with GPU passthrough; Vesper built in.",
                  url=SITE)
        e.set_thumbnail(url=ICON_URL)
        e.add_field(name="Website", value=SITE)
        e.add_field(name="TikTok", value="https://www.tiktok.com/@magma.linux")
        e.add_field(name="Source", value=f"https://github.com/{REPO}")
        await inter.response.send_message(embed=e)

    @tree.command(description="(Admin) rebuild missing channels, roles and pinned posts")
    @app_commands.default_permissions(administrator=True)
    async def setup(inter: discord.Interaction):
        await inter.response.send_message("Rebuilding the Magma layout…", ephemeral=True)
        await build_server(bot, inter.guild, sync=True)
        await inter.followup.send("Done ✔", ephemeral=True)


# ============================================================== Sentinel

class VerifyView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="I accept the rules", emoji="✅", style=discord.ButtonStyle.success,
                       custom_id="sentinel:verify")
    async def verify(self, inter: discord.Interaction, _btn: discord.ui.Button):
        r = role(inter.guild, layout.MEMBER_ROLE)
        if r is None:
            return await inter.response.send_message("The Member role is missing — ping the team.", ephemeral=True)
        if r in inter.user.roles:
            return await inter.response.send_message("You are already verified 🌋", ephemeral=True)
        wait = CAPTCHA_LOCK.get(inter.user.id, 0) - time.monotonic()
        if wait > 0:
            return await inter.response.send_message(f"Too many wrong answers — try again in {int(wait)} s.",
                                                     ephemeral=True)
        v = CaptchaView(inter.user.id)
        await inter.response.send_message(v.question, view=v, ephemeral=True)


CAPTCHA = [("lava", "🌋"), ("water", "🌊"), ("a tree", "🌲"), ("snow", "❄️"), ("a rocket", "🚀"), ("a cat", "🐱")]
CAPTCHA_LOCK = {}
CAPTCHA_FAILS = defaultdict(int)


class CaptchaView(discord.ui.View):
    """One-click human check: press the picture that matches the word."""

    def __init__(self, user_id):
        super().__init__(timeout=120)
        import random
        options = random.sample(CAPTCHA, 4)
        word, self.answer = random.choice(options)
        self.question = f"Last step: press the picture of **{word}**."
        for _w, emoji in options:
            b = discord.ui.Button(emoji=emoji, style=discord.ButtonStyle.secondary)
            b.callback = self.make_cb(emoji)
            self.add_item(b)

    def make_cb(self, emoji):
        async def cb(inter: discord.Interaction):
            if emoji != self.answer:
                CAPTCHA_FAILS[inter.user.id] += 1
                if CAPTCHA_FAILS[inter.user.id] >= 3:
                    CAPTCHA_LOCK[inter.user.id] = time.monotonic() + 300
                    CAPTCHA_FAILS[inter.user.id] = 0
                    await Sentinel.instance.modlog(inter.guild, "🤖 Failed verification",
                                                   f"{inter.user.mention} failed the check 3 times")
                    return await inter.response.edit_message(content="Wrong again — wait 5 minutes.", view=None)
                v = CaptchaView(inter.user.id)
                return await inter.response.edit_message(content="Not quite. " + v.question, view=v)
            r = role(inter.guild, layout.MEMBER_ROLE)
            age = discord.utils.utcnow() - inter.user.created_at
            if age.total_seconds() < 24 * 3600:
                await Sentinel.instance.modlog(inter.guild, "🆕 Very new account verified",
                                               f"{inter.user.mention} — account is {int(age.total_seconds() // 3600)} h old")
            await inter.user.add_roles(r, reason="accepted the rules + passed the check")
            CAPTCHA_FAILS.pop(inter.user.id, None)
            await inter.response.edit_message(content="Welcome in! 🌋 Pick some roles in #roles and try `/try`.",
                                              view=None)
        return cb


SCAM = re.compile(r"(free\s+nitro|nitro\s+for\s+free|steam\s*gift|discord(?:\.gift|-nitro|nitro\.)|"
                  r"airdrop.*(?:claim|wallet)|claim\s+your\s+(?:prize|reward)|@everyone.*https?://)", re.I)
INVITE = re.compile(r"(discord\.gg|discord(?:app)?\.com/invite)/\w+", re.I)
URL_HOST = re.compile(r"https?://([^/\s:]+)", re.I)
TRUSTED = ["discord.com", "discord.gg", "discordapp.com", "discord.gift", "steamcommunity.com", "steampowered.com",
           "github.com", "archlinux.org", "microsoft.com", "minecraft.net", "paypal.com", "google.com"]


def lookalike(text):
    """A domain that imitates a trusted one (dlscord.com, steamcomunity.ru, xn--…) -> the domain."""
    import difflib
    for host in URL_HOST.findall(text):
        host = host.lower().rstrip(".")
        if host.startswith("xn--") or ".xn--" in host:
            return host
        base = ".".join(host.split(".")[-2:])
        if base in TRUSTED:
            continue
        for t in TRUSTED:
            name, tname = base.split(".")[0], t.split(".")[0]
            if difflib.SequenceMatcher(None, base, t).ratio() >= 0.8 or (
                    len(tname) > 4 and name != tname and difflib.SequenceMatcher(None, name, tname).ratio() >= 0.85):
                return host
    return None


class Sentinel(discord.Client):
    instance = None

    def __init__(self):
        intents = discord.Intents.default()
        intents.members = True
        intents.message_content = True
        super().__init__(intents=intents, allowed_mentions=SAFE_MENTIONS)
        Sentinel.instance = self
        self.peer = None                 # the Magma bot (answers #ask-ai)
        self.tree = app_commands.CommandTree(self)
        self.msgs = defaultdict(lambda: deque(maxlen=8))
        self.joins = defaultdict(lambda: deque(maxlen=20))
        register_sentinel_commands(self)

    async def setup_hook(self):
        self.add_view(VerifyView())
        self.tree.add_command(app_commands.ContextMenu(name="Report to moderators", callback=self.report))
        await self.tree.sync()
        self.verify_watch.start()

    @tasks.loop(minutes=3)
    async def verify_watch(self):
        """Post the verification panel as soon as Magma has given us access."""
        for g in self.guilds:
            try:
                await self.ensure_verify_post(g)
            except discord.HTTPException as e:
                log.info("verify panel not posted yet in %s: %s", g.name, e)

    @verify_watch.before_loop
    async def before_verify(self):
        await self.wait_until_ready()

    async def on_ready(self):
        log.info("Sentinel ready as %s", self.user)
        await self.change_presence(activity=discord.Activity(type=discord.ActivityType.watching, name="over Magma"))
        # verify_watch posts the panel once Magma has set the permissions

    async def on_guild_join(self, guild):
        await asyncio.sleep(30)          # let Magma create #verify and grant access first
        try:
            await self.ensure_verify_post(guild)
        except discord.HTTPException:
            pass                         # verify_watch retries

    async def ensure_verify_post(self, guild):
        ch = channel(guild, "verify")
        if ch is None:
            return
        async for m in ch.history(limit=30):
            if m.author == guild.me and m.components:
                return
        e = embed("Verify", "Read the rules, then press the button to unlock the server. "
                            "This keeps spam bots out.")
        await ch.send(embed=e, view=VerifyView())

    async def modlog(self, guild, title, text, colour=ORANGE):
        ch = channel(guild, "mod-log")
        if ch:
            e = discord.Embed(title=title, description=text[:4000], colour=colour, timestamp=discord.utils.utcnow())
            await ch.send(embed=e)

    # ---------------------------------------------------------- joins / raids
    async def on_member_join(self, member):
        g = member.guild
        now = time.monotonic()
        q = self.joins[g.id]
        q.append(now)
        age_h = (discord.utils.utcnow() - member.created_at).total_seconds() / 3600
        await self.modlog(g, "➡️ Member joined", f"{member.mention} `{member}` · account {age_h:.0f} h old")
        recent = [t for t in q if now - t < 60]
        if len(recent) >= 10 and g.verification_level < discord.VerificationLevel.highest:
            await g.edit(verification_level=discord.VerificationLevel.highest, reason="raid protection")
            await self.modlog(g, "🚨 Raid protection", f"{len(recent)} joins in 60 s — verification set to highest. "
                                                       "Use `/lockdown off` when it is over.", discord.Colour.red())

    async def on_member_remove(self, member):
        await self.modlog(member.guild, "⬅️ Member left", f"`{member}`")

    # ---------------------------------------------------------- messages
    async def report(self, inter: discord.Interaction, message: discord.Message):
        await inter.response.send_modal(ReportModal(message))

    async def on_message(self, msg: discord.Message):
        if msg.author.bot or not msg.guild:
            return
        name = layout.canonical(getattr(msg.channel, "name", ""))
        if name == "counting":
            await features.games.on_counting(msg)
        elif name == "ask-ai" and self.peer and not lookalike(msg.content) and not SCAM.search(msg.content):
            magma_channel = self.peer.get_channel(msg.channel.id)
            if magma_channel:
                asyncio.create_task(features.ai.reply_to(msg, magma_channel, msg.content))
        if layout.canonical(msg.channel.name) == "showcase" and any((a.content_type or "").startswith(("image/", "video/"))
                                                   for a in msg.attachments):
            try:
                await msg.add_reaction("🔥")
            except discord.HTTPException:
                pass
        if is_staff(msg.author):
            return
        a = msg.author
        reason = None
        fake = lookalike(msg.content)
        if SCAM.search(msg.content):
            reason, mins = "scam/phishing pattern", 60
        elif fake:
            reason, mins = f"lookalike domain `{fake}`", 60
        elif INVITE.search(msg.content):
            reason, mins = "invite link", 0
        elif len(msg.mentions) + len(msg.role_mentions) >= 5:
            reason, mins = "mass mention", 30
        else:
            q = self.msgs[(msg.guild.id, a.id)]
            q.append((time.monotonic(), msg.content))
            recent = [c for t, c in q if time.monotonic() - t < 8]
            if len(recent) >= 6 or (len(recent) >= 4 and len(set(recent)) == 1):
                reason, mins = "spam", 5
        if not reason:
            return
        try:
            await msg.delete()
        except discord.HTTPException:
            pass
        if mins:
            try:
                await a.timeout(datetime.timedelta(minutes=mins), reason=f"Sentinel: {reason}")
            except discord.HTTPException:
                pass
        await msg.channel.send(f"{a.mention} your message was removed ({reason}).", delete_after=10)
        await self.modlog(msg.guild, f"🛡️ Auto-mod: {reason}",
                          f"{a.mention} in {msg.channel.mention}" + (f" · timed out {mins} min" if mins else "")
                          + f"\n```{msg.content[:900]}```")

    async def on_message_delete(self, msg):
        if msg.guild and not msg.author.bot:
            pinged = [m for m in msg.mentions if not m.bot and m != msg.author] + list(msg.role_mentions)
            if pinged and (discord.utils.utcnow() - msg.created_at).total_seconds() < 120:
                try:
                    await msg.channel.send(embed=discord.Embed(
                        title="👻 Ghost ping", colour=discord.Colour.dark_grey(),
                        description=f"{msg.author.mention} mentioned {', '.join(p.mention for p in pinged)} "
                                    f"and deleted the message:\n> {(msg.content or '')[:300]}"),
                        allowed_mentions=discord.AllowedMentions.none())
                except discord.HTTPException:
                    pass
            await self.modlog(msg.guild, "🗑️ Message deleted",
                              f"{msg.author.mention} in {msg.channel.mention}\n```{(msg.content or '(no text)')[:900]}```")

    async def on_message_edit(self, before, after):
        if before.guild and not before.author.bot and before.content != after.content:
            await self.modlog(before.guild, "✏️ Message edited",
                              f"{before.author.mention} in {before.channel.mention} [jump]({after.jump_url})\n"
                              f"**Before:** {before.content[:700]}\n**After:** {after.content[:700]}")

    async def on_member_ban(self, guild, user):
        await self.modlog(guild, "🔨 Banned", f"`{user}`", discord.Colour.red())


def register_sentinel_commands(bot):
    tree = bot.tree
    staff_only = app_commands.default_permissions(moderate_members=True)

    @tree.command(description="Warn a member")
    @staff_only
    async def warn(inter: discord.Interaction, member: discord.Member, reason: str):
        n = store.add_warn(inter.guild.id, member.id, inter.user.id, reason)
        try:
            await member.send(f"You were warned in **{inter.guild.name}**: {reason}")
        except discord.HTTPException:
            pass
        await inter.response.send_message(f"⚠️ Warned {member.mention} ({n} warning(s)).", ephemeral=True)
        await bot.modlog(inter.guild, "⚠️ Warning", f"{member.mention} by {inter.user.mention}: {reason} (#{n})")
        if n >= 3:
            await member.timeout(datetime.timedelta(hours=1), reason="3 warnings")
            await bot.modlog(inter.guild, "⏳ Auto timeout", f"{member.mention} reached 3 warnings — 1 h timeout")

    @tree.command(description="List a member's warnings")
    @staff_only
    async def warnings(inter: discord.Interaction, member: discord.Member):
        rows = store.warns(inter.guild.id, member.id)
        text = "\n".join(f"**{i}.** <t:{int(ts)}:R> by <@{mod}> — {reason}" for i, (mod, reason, ts) in
                         enumerate(rows, 1)) or "No warnings 🎉"
        await inter.response.send_message(embed=embed(f"Warnings · {member.display_name}", text[:4000]),
                                          ephemeral=True)

    @tree.command(description="Clear a member's warnings")
    @app_commands.default_permissions(administrator=True)
    async def clearwarns(inter: discord.Interaction, member: discord.Member):
        store.clear_warns(inter.guild.id, member.id)
        await inter.response.send_message(f"Cleared the warnings of {member.mention}.", ephemeral=True)
        await bot.modlog(inter.guild, "🧽 Warnings cleared", f"{member.mention} by {inter.user.mention}")

    @tree.command(description="Time out a member")
    @staff_only
    async def timeout(inter: discord.Interaction, member: discord.Member, minutes: app_commands.Range[int, 1, 40320],
                      reason: str = "no reason given"):
        await member.timeout(datetime.timedelta(minutes=minutes), reason=reason)
        await inter.response.send_message(f"⏳ {member.mention} timed out for {minutes} min.", ephemeral=True)
        await bot.modlog(inter.guild, "⏳ Timeout", f"{member.mention} {minutes} min by {inter.user.mention}: {reason}")

    @tree.command(description="Delete the last N messages in this channel")
    @app_commands.default_permissions(manage_messages=True)
    async def purge(inter: discord.Interaction, count: app_commands.Range[int, 1, 200]):
        await inter.response.defer(ephemeral=True)
        deleted = await inter.channel.purge(limit=count)
        await inter.followup.send(f"🧹 Deleted {len(deleted)} messages.", ephemeral=True)
        await bot.modlog(inter.guild, "🧹 Purge", f"{len(deleted)} messages in {inter.channel.mention} by {inter.user.mention}")

    @tree.command(description="Lock or unlock all member channels (raids)")
    @app_commands.default_permissions(manage_channels=True)
    @app_commands.choices(state=[app_commands.Choice(name="on", value="on"), app_commands.Choice(name="off", value="off")])
    async def lockdown(inter: discord.Interaction, state: app_commands.Choice[str]):
        await inter.response.defer(ephemeral=True)
        member = role(inter.guild, layout.MEMBER_ROLE)
        lock = state.value == "on"
        n = 0
        member_channels = {name for _cat, chans in layout.CATEGORIES for name, kind, _t, mode in chans
                           if mode == "member" and kind != "voice"}
        for ch in inter.guild.text_channels:
            if layout.canonical(ch.name) not in member_channels:
                continue
            ow = ch.overwrites_for(member)
            ow.send_messages = not lock
            await ch.set_permissions(member, overwrite=ow, reason=f"lockdown {state.value}")
            n += 1
        if not lock:
            await inter.guild.edit(verification_level=discord.VerificationLevel.medium, reason="lockdown off")
        await inter.followup.send(f"🔒 Lockdown {state.value} ({n} channels).", ephemeral=True)
        await bot.modlog(inter.guild, f"🔒 Lockdown {state.value}", f"by {inter.user.mention}", discord.Colour.red())

    @tree.command(description="Set slowmode for this channel (seconds, 0 = off)")
    @app_commands.default_permissions(manage_channels=True)
    async def slowmode(inter: discord.Interaction, seconds: app_commands.Range[int, 0, 21600]):
        await inter.channel.edit(slowmode_delay=seconds)
        await inter.response.send_message(f"🐢 Slowmode: {seconds}s", ephemeral=True)


class ReportModal(discord.ui.Modal, title="Report to moderators"):
    reason = discord.ui.TextInput(label="What is wrong with this message?", style=discord.TextStyle.paragraph,
                                  max_length=500)

    def __init__(self, message):
        super().__init__()
        self.message = message

    async def on_submit(self, inter: discord.Interaction):
        m = self.message
        await Sentinel.instance.modlog(
            inter.guild, "🚩 Message reported",
            f"**Reporter:** {inter.user.mention}\n**Author:** {m.author.mention} in {m.channel.mention} "
            f"[jump]({m.jump_url})\n**Reason:** {self.reason.value}\n```{(m.content or '(no text)')[:1200]}```",
            discord.Colour.red())
        await inter.response.send_message("Thanks — the moderators have been told. 🛡️", ephemeral=True)


# ============================================================== main

async def main():
    magma_token = os.environ.get("MAGMA_TOKEN")
    sentinel_token = os.environ.get("SENTINEL_TOKEN")
    if not magma_token or not sentinel_token:
        raise SystemExit("set MAGMA_TOKEN and SENTINEL_TOKEN")
    magma, sentinel = Magma(), Sentinel()
    magma.peer, sentinel.peer = sentinel, magma
    bots = [magma.start(magma_token), sentinel.start(sentinel_token)]
    if os.environ.get("FM_TOKEN"):
        from music import MagmaFM
        bots.append(MagmaFM().start(os.environ["FM_TOKEN"]))
    log.info("Magma AI: %s", features.ai.status())
    await asyncio.gather(*bots)


if __name__ == "__main__":
    asyncio.run(main())
