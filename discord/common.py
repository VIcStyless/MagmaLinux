"""Constants and helpers shared by bot.py and features.py."""
import asyncio
import io
import re
import tarfile
import urllib.error
import urllib.request

import discord

import layout

REPO = "VIcStyless/MagmaLinux"
SITE = "https://vicstyless.github.io/MagmaLinux/"
CLOUD = "https://magma-linux.fly.dev"
RELEASES_API = f"https://api.github.com/repos/{REPO}/releases"
REPO_DB = f"{CLOUD}/repo/x86_64/magma.db"
ICON_URL = f"{SITE}assets/magma-logo-512.png"
ORANGE = discord.Colour(layout.ORANGE)


_etags = {}


def fetch(url, timeout=15):
    """GET with ETag caching: GitHub answers 304 for unchanged data, which does not use up the rate limit."""
    headers = {"User-Agent": "magma-discord-bot", "Accept": "application/json"}
    cached = _etags.get(url)
    if cached:
        headers["If-None-Match"] = cached[0]
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            body = r.read()
            if r.headers.get("ETag"):
                _etags[url] = (r.headers["ETag"], body)
            return body
    except urllib.error.HTTPError as e:
        if e.code == 304 and cached:
            return cached[1]
        raise


async def afetch(url, timeout=15):
    return await asyncio.to_thread(fetch, url, timeout)


def embed(title, description=None, colour=ORANGE, url=None):
    e = discord.Embed(title=title, description=description, colour=colour, url=url)
    e.set_footer(text="Magma Linux", icon_url=ICON_URL)
    return e


def channel(guild, name):
    """Find a channel by its plain name, ignoring the emoji decoration ('💬・general')."""
    want = layout.canonical(name)
    for c in guild.channels:
        if not isinstance(c, discord.CategoryChannel) and layout.canonical(c.name) == want:
            return c
    return None


def role(guild, name):
    return discord.utils.get(guild.roles, name=name)


def is_staff(member):
    return isinstance(member, discord.Member) and (
        member.guild_permissions.administrator
        or any(r.name in layout.STAFF_ROLES for r in member.roles))


def mention(guild, name):
    ch = channel(guild, name)
    return ch.mention if ch else f"#{name}"


def parse_repo(db_bytes):
    pkgs = {}
    with tarfile.open(fileobj=io.BytesIO(db_bytes)) as tf:
        for m in tf.getmembers():
            if m.name.endswith("/desc"):
                text = tf.extractfile(m).read().decode()
                fields = dict(re.findall(r"%(\w+)%\n([^\n]*)", text))
                pkgs[fields.get("NAME")] = (fields.get("VERSION"), fields.get("DESC", ""))
    return pkgs
