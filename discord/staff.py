"""Server management: ticket types, staff applications, language selector,
custom emojis and the server icon."""
import hashlib
import logging
import os

import discord

import layout
import store
from common import channel, embed, is_staff, role

log = logging.getLogger("magma-discord")
HERE = os.path.dirname(os.path.abspath(__file__))
EMOJI_DIR = os.path.join(HERE, "avatars", "emojis")
ICON = os.path.join(HERE, "avatars", "server-icon.png")
NO_PINGS = discord.AllowedMentions.none()

# ---------------------------------------------------------------- custom emojis
_emoji_cache = {}


def E(guild, name, fallback=""):
    """'<:magma_fire:123>' for a custom emoji of the server, or the fallback."""
    if guild is None:
        return fallback
    key = (guild.id, name)
    if key not in _emoji_cache:
        em = discord.utils.get(guild.emojis, name=name)
        if em is None:
            return fallback
        _emoji_cache[key] = str(em)
    return _emoji_cache[key]


async def sync_emojis(guild):
    if not os.path.isdir(EMOJI_DIR):
        return
    have = {e.name for e in guild.emojis}
    for fn in sorted(os.listdir(EMOJI_DIR)):
        name = fn.rsplit(".", 1)[0]
        if name in have:
            continue
        if len([e for e in guild.emojis if not e.animated]) >= guild.emoji_limit:
            log.warning("emoji limit reached")
            return
        with open(os.path.join(EMOJI_DIR, fn), "rb") as f:
            try:
                await guild.create_custom_emoji(name=name, image=f.read(), reason="Magma emojis")
            except discord.HTTPException as e:
                log.warning("emoji %s: %s", name, e)


async def sync_icon(guild):
    if not os.path.exists(ICON):
        return
    data = open(ICON, "rb").read()
    digest = hashlib.sha256(data).hexdigest()[:16]
    if store.get(f"icon:{guild.id}") == digest:
        return
    try:
        await guild.edit(icon=data, reason="Magma server icon")
        store.put(f"icon:{guild.id}", digest)
    except discord.HTTPException as e:
        log.warning("server icon: %s", e)


# ---------------------------------------------------------------- languages
class LanguageSelect(discord.ui.Select):
    def __init__(self):
        opts = [discord.SelectOption(label=name.split(" ", 1)[1], value=name, emoji=name.split(" ", 1)[0],
                                     description=f"Unlock #{ch}") for name, (ch, _t) in layout.LANGUAGES.items()]
        super().__init__(placeholder="🌍 Choose your languages…", min_values=0, max_values=len(opts), options=opts,
                         custom_id="magma:lang")

    async def callback(self, inter):
        chosen = set(self.values)
        add = [r for n in chosen if (r := role(inter.guild, n)) and r not in inter.user.roles]
        remove = [r for n in layout.LANGUAGES if n not in chosen and (r := role(inter.guild, n)) and r in inter.user.roles]
        if add:
            await inter.user.add_roles(*add, reason="language selector")
        if remove:
            await inter.user.remove_roles(*remove, reason="language selector")
        names = ", ".join(n for n in chosen) or "none"
        await inter.response.send_message(f"🌍 Languages: **{names}** — their channels are now in 🌍 INTERNATIONAL.",
                                          ephemeral=True)


class LanguagePanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(LanguageSelect())


def language_embed():
    return embed("🌍 Languages / Idiomas / Langues",
                 "Pick the languages you speak to unlock their chat channels. You can choose several.\n"
                 "Elige tus idiomas · Choisis tes langues · Wähle deine Sprachen · Escolha seus idiomas · "
                 "Scegli le tue lingue\n\nMagma AI answers in whatever language you write in.")


# ---------------------------------------------------------------- tickets
TICKET_TYPES = {
    "support": ("🛠️", "Technical support", "Installing, drivers, apps, something broken"),
    "report": ("🚩", "Report a member", "Harassment, scams, rule breaking — private to the staff"),
    "partner": ("🤝", "Partnership / collab", "Projects, content creators, communities"),
    "other": ("💬", "Something else", "Questions for the team"),
}


class TicketTypeSelect(discord.ui.Select):
    def __init__(self):
        super().__init__(placeholder="What do you need?", options=[
            discord.SelectOption(label=label, value=k, emoji=e, description=d) for k, (e, label, d) in TICKET_TYPES.items()])

    async def callback(self, inter):
        from features import TicketModal
        await inter.response.send_modal(TicketModal(self.values[0]))


def ticket_type_view():
    v = discord.ui.View(timeout=300)
    v.add_item(TicketTypeSelect())
    return v


# ---------------------------------------------------------------- staff applications
POSITIONS = {"Moderator": "🛡️", "🎧 Helper": "🎧"}


class ApplyModal(discord.ui.Modal):
    availability = discord.ui.TextInput(label="Time zone and hours you're usually online", max_length=120)
    experience = discord.ui.TextInput(label="Experience (moderation, Linux, support…)", style=discord.TextStyle.paragraph,
                                      max_length=800)
    why = discord.ui.TextInput(label="Why do you want to help Magma?", style=discord.TextStyle.paragraph, max_length=800)
    scenario = discord.ui.TextInput(label="Two members start insulting each other. You…",
                                    style=discord.TextStyle.paragraph, max_length=800)
    extra = discord.ui.TextInput(label="Anything else? (optional)", required=False, style=discord.TextStyle.paragraph,
                                 max_length=500)

    def __init__(self, position):
        super().__init__(title=f"Apply: {position}"[:45])
        self.position = position

    async def on_submit(self, inter):
        key = f"apply:{inter.guild.id}:{inter.user.id}"
        if store.get(key) == "pending":
            return await inter.response.send_message("You already have an application waiting — thanks for your "
                                                     "patience!", ephemeral=True)
        ch = channel(inter.guild, "applications")
        if ch is None:
            return await inter.response.send_message("Applications are closed right now.", ephemeral=True)
        days = (discord.utils.utcnow() - inter.user.joined_at).days if inter.user.joined_at else 0
        e = embed(f"{POSITIONS.get(self.position, '📝')} Application · {self.position}")
        e.set_author(name=f"{inter.user.display_name} ({inter.user})", icon_url=inter.user.display_avatar.url)
        e.add_field(name="Member for", value=f"{days} days", inline=True)
        e.add_field(name="Heat", value=str(store.xp_of(inter.guild.id, inter.user.id)), inline=True)
        e.add_field(name="Warnings", value=str(len(store.warns(inter.guild.id, inter.user.id))), inline=True)
        for label, field in [("Availability", self.availability), ("Experience", self.experience),
                             ("Why", self.why), ("Scenario", self.scenario), ("Extra", self.extra)]:
            if field.value:
                e.add_field(name=label, value=field.value[:1024], inline=False)
        e.set_footer(text=f"apply:{inter.user.id}:{self.position}")
        await ch.send(embed=e, view=ApplicationReview())
        store.put(key, "pending")
        await inter.response.send_message("📝 Application sent! The team will get back to you by DM.", ephemeral=True)


class ApplyPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Apply for Moderator", emoji="🛡️", style=discord.ButtonStyle.primary,
                       custom_id="magma:apply:mod")
    async def mod(self, inter, _b):
        await inter.response.send_modal(ApplyModal("Moderator"))

    @discord.ui.button(label="Apply for Helper", emoji="🎧", style=discord.ButtonStyle.success,
                       custom_id="magma:apply:helper")
    async def helper(self, inter, _b):
        await inter.response.send_modal(ApplyModal("🎧 Helper"))


class ApplicationReview(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    async def decide(self, inter, accept):
        if not is_staff(inter.user):
            return await inter.response.send_message("Staff only.", ephemeral=True)
        e = inter.message.embeds[0]
        _, uid, position = (e.footer.text or "apply:0:?").split(":", 2)
        member = inter.guild.get_member(int(uid))
        store.put(f"apply:{inter.guild.id}:{uid}", "accepted" if accept else "rejected")
        note = ""
        if member and accept:
            r = role(inter.guild, position)
            if r:
                try:
                    await member.add_roles(r, reason=f"application accepted by {inter.user}")
                except discord.HTTPException as ex:
                    note = f" (couldn't add the role: {ex})"
        if member:
            try:
                await member.send(f"🎉 Your application for **{position}** in **{inter.guild.name}** was accepted! "
                                  "Welcome to the team." if accept else
                                  f"Thanks for applying for **{position}** in **{inter.guild.name}**. This time we "
                                  "didn't accept it — keep being active and try again later! 🌋")
            except discord.HTTPException:
                note += " (DMs closed)"
        e.colour = discord.Colour.green() if accept else discord.Colour.red()
        e.add_field(name="Decision", value=f"{'✅ Accepted' if accept else '❌ Rejected'} by {inter.user.mention}{note}",
                    inline=False)
        await inter.response.edit_message(embed=e, view=None)

    @discord.ui.button(label="Accept", emoji="✅", style=discord.ButtonStyle.success, custom_id="magma:apply:accept")
    async def accept(self, inter, _b):
        await self.decide(inter, True)

    @discord.ui.button(label="Reject", emoji="❌", style=discord.ButtonStyle.danger, custom_id="magma:apply:reject")
    async def reject(self, inter, _b):
        await self.decide(inter, False)


def apply_embed():
    return embed("📝 Join the Magma team", "We're looking for friendly people to help run the server.\n\n"
                 "🛡️ **Moderator** — keeps the server safe and friendly, handles reports and tickets\n"
                 "🎧 **Helper** — answers support questions and helps new users with Linux and Magma\n\n"
                 "What we look for: kindness, patience, being active, and knowing the rules. Applications are read "
                 "by the team; you get the answer by DM.")


VIEWS = [LanguagePanel, ApplyPanel, ApplicationReview]
