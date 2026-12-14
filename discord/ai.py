"""🤖 Magma AI — answers questions in /ask, @Magma mentions and #ask-ai.

Providers (Fly secrets, see set-ai-key.sh), first one set wins:
  GROQ_API_KEY       free tier, no card (console.groq.com)        -> open models (gpt-oss / Llama)
  GEMINI_API_KEY     free tier, no card (aistudio.google.com)     -> Gemini Flash
  ANTHROPIC_API_KEY  pay-as-you-go (console.anthropic.com)        -> Claude
Without any key the bot falls back to FAQ answers. Daily limits keep usage
inside the free tiers.
"""
import logging
import os
import time
from collections import defaultdict, deque

import aiohttp
import anthropic
import discord

import layout
import store
from common import embed

log = logging.getLogger("magma-discord")
MODEL = "claude-opus-5-5"
USER_DAILY = int(os.environ.get("AI_USER_DAILY", 20))
SERVER_DAILY = int(os.environ.get("AI_SERVER_DAILY", 400))
COOLDOWN = 6
MEMORY = 6                       # messages kept per user (3 exchanges), forgotten after 30 min

# OpenAI-compatible free providers: (env var, base URL, preferred models, label)
FREE = [
    ("GROQ_API_KEY", "https://api.groq.com/openai/v1",
     ["openai/gpt-oss-120b", "llama-3.3-70b-versatile", "openai/gpt-oss-20b", "llama-3.1-8b-instant"], "Groq"),
    ("GEMINI_API_KEY", "https://generativelanguage.googleapis.com/v1beta/openai",
     ["gemini-2.5-flash", "gemini-2.0-flash", "gemini-2.5-flash-lite"], "Gemini"),
]
PROVIDER = None                  # (label, base, key, model) for free providers
for _env, _base, _models, _label in FREE:
    if os.environ.get(_env):
        PROVIDER = [_label, _base, os.environ[_env], os.environ.get("AI_MODEL") or _models[0], _models]
        break
client = anthropic.AsyncAnthropic() if (PROVIDER is None and os.environ.get("ANTHROPIC_API_KEY")) else None
_session = None
_last = {}
_history = defaultdict(lambda: deque(maxlen=MEMORY))
_touched = {}


def _knowledge():
    faq = "\n".join(f"- {q}: {a}" for q, a in layout.FAQ.values())
    tips = "\n".join(f"- {t}" for t in layout.TIPS)
    return f"""You are Magma AI, the assistant of the Magma Linux community Discord server.

About Magma Linux: an Arch-based distribution with CachyOS repositories and kernel, private by default. It has its own
Magma Desktop (its own Wayland compositor magma-wm + magma-shell bar/dock/launcher; `magmactl` controls it), Magma Terminal and Magma Store, plus KDE Plasma and Hyprland (Magma preset). Modes, mixable with
`sudo magma-mode enable <mode>`: daily (office, mail, media, like Linux Mint), compat (Android apps via Waydroid,
Windows apps via Wine/Proton), cyber (penetration-testing toolkit like Kali, plus optional BlackArch), gaming (Steam,
Lutris, Heroic, GameMode, MangoHud), winvm (Windows 10 LTSC VM in QEMU/KVM with GPU passthrough; the user brings their
own ISO and licence), lite (for old PCs). OPSEC tool `magma-opsec`: levels standard/strict/paranoid, firewall (ufw,
deny incoming), DNS-over-TLS to Quad9, MAC randomisation, Tor mode (`anon on`), VPN kill switch, AppArmor, hardened
kernel. Updates: `magma-update`, Btrfs snapshots before each update, Limine boot menu with snapshots. Installer:
Calamares. Optional Magma AI agent for the terminal (NOT installed by default): `sudo pacman -S magma-ai`, then `magma-ai` (setup on
first run: local/offline Ollama, or Groq/Gemini free keys); it asks before every command or file change. Vesper (a Minecraft launcher by the project's author) is preinstalled with Microsoft sign-in. Website:
https://vicstyless.github.io/MagmaLinux/ (with a browser simulator at /try/). Source: github.com/VIcStyless/MagmaLinux.

FAQ:
{faq}

Tips:
{tips}

The server also has: free courses in the 🎓 ACADEMY (/course), games (/trivia /commandle /ctf /typerace), Magma FM
(/radio /podcast /play), support tickets in #help-desk, a Magma Terminal simulator (/try).

How to answer:
- Answer any question people ask — Linux, Magma, programming, security, AI, science, homework help, general knowledge.
- Reply in the language the user writes in.
- Be concise and practical: normally under 250 words, never over 1700 characters. Use Discord markdown and code
  blocks for commands.
- If you are not sure, say so; don't invent Magma features that are not described above.
- Security: help with defence, learning, CTFs and authorised testing; refuse to help attack systems the user doesn't
  own or isn't authorised to test.
- Never ask for passwords, tokens or personal data. You cannot run commands or see the user's computer."""


SYSTEM = _knowledge()


def status():
    if PROVIDER:
        return f"on ({PROVIDER[0]}, {PROVIDER[3]})"
    return f"on (Claude, {MODEL})" if client else "off"


async def _pick_model():
    """Use the first preferred model the provider still serves (model names change over time)."""
    label, base, key, model, prefs = PROVIDER
    try:
        async with _http().get(f"{base}/models", headers={"Authorization": f"Bearer {key}"},
                               timeout=aiohttp.ClientTimeout(total=15)) as r:
            data = await r.json(content_type=None)
        ids = {m.get("id", "").removeprefix("models/") for m in data.get("data", [])}
    except Exception as e:  # noqa: BLE001
        log.warning("Magma AI: can't list %s models: %s", label, e)
        return
    if model in ids or not ids:
        return
    for m in prefs:
        if m in ids:
            PROVIDER[3] = m
            log.info("Magma AI: %s model -> %s", label, m)
            return
    log.warning("Magma AI: none of %s offered by %s", prefs, label)


def _http():
    global _session
    if _session is None or _session.closed:
        _session = aiohttp.ClientSession()
    return _session


_picked = False


async def _ask_free(messages):
    global _picked
    if not _picked:
        _picked = True
        await _pick_model()
    label, base, key, model, _ = PROVIDER
    body = {"model": model, "max_tokens": 1500, "temperature": 0.6,
            "messages": [{"role": "system", "content": SYSTEM}, *messages]}
    try:
        async with _http().post(f"{base}/chat/completions", json=body,
                                headers={"Authorization": f"Bearer {key}"},
                                timeout=aiohttp.ClientTimeout(total=60)) as r:
            data = await r.json(content_type=None)
            code = r.status
    except (aiohttp.ClientError, TimeoutError) as e:
        log.warning("Magma AI: %s unreachable: %s", label, e)
        return None, "Magma AI can't reach its brain right now — try again later."
    if code in (401, 403):
        log.error("Magma AI: the %s API key is invalid", label)
        return None, "Magma AI is misconfigured (invalid API key) — the team has been told."
    if code == 429:
        return None, "Magma AI is busy right now (free-tier limit) — try again in a minute."
    if code != 200:
        log.warning("Magma AI: %s error %s %s", label, code, str(data)[:300])
        return None, "Magma AI couldn't answer right now — try again later."
    try:
        text = data["choices"][0]["message"].get("content") or ""
    except (KeyError, IndexError, TypeError):
        return None, "Magma AI couldn't answer right now — try again later."
    return text.strip() or "…", None


def _limited(user_id):
    now = time.monotonic()
    if now - _last.get(user_id, 0) < COOLDOWN:
        return f"⏳ One question every {COOLDOWN} seconds, please."
    if int(store.get(f"count:{time.strftime('%Y-%m-%d')}:ai:{user_id}", 0)) >= USER_DAILY:
        return f"You've used your {USER_DAILY} questions for today — they reset at midnight UTC. 🌙"
    if int(store.get(f"count:{time.strftime('%Y-%m-%d')}:ai:server", 0)) >= SERVER_DAILY:
        return "Magma AI has answered a lot today and is resting until midnight UTC. Try /faq or #help-desk!"
    return None


def _fallback(question):
    from features import faq_suggestions
    keys = faq_suggestions(question)
    if not keys:
        return ("Magma AI isn't switched on yet. Meanwhile try `/faq`, the 🎓 Academy (`/course`) or open a "
                "ticket in #help-desk.")
    return "Magma AI isn't switched on yet, but the FAQ may help:\n\n" + \
        "\n\n".join(f"**{layout.FAQ[k][0]}**\n{layout.FAQ[k][1]}" for k in keys)


async def answer(user, question, context=""):
    """Returns the reply text for `question` from `user` (a discord.Member/User)."""
    question = question.strip()[:2000]
    if not question:
        return "Ask me anything — Linux, Magma, code, security, homework…"
    if client is None and PROVIDER is None:
        return _fallback(question)
    if (msg := _limited(user.id)):
        return msg
    _last[user.id] = time.monotonic()
    store.count(f"ai:{user.id}")
    store.count("ai:server")
    if time.monotonic() - _touched.get(user.id, 0) > 1800:
        _history[user.id].clear()
    _touched[user.id] = time.monotonic()
    hist = _history[user.id]
    content = (f"[{user.display_name} asks{(' in #' + context) if context else ''}]\n{question}")
    messages = [*hist, {"role": "user", "content": content}]
    if PROVIDER:
        text, err = await _ask_free(messages)
        if err:
            return err
        hist.append({"role": "user", "content": content})
        hist.append({"role": "assistant", "content": text})
        return text
    try:
        resp = await client.beta.messages.create(
            model=MODEL,
            max_tokens=1500,
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            output_config={"effort": "low"},
            system=[{"type": "text", "text": SYSTEM, "cache_control": {"type": "ephemeral"}}],
            messages=messages,
        )
    except anthropic.AuthenticationError:
        log.error("Magma AI: the Anthropic API key is invalid")
        return "Magma AI is misconfigured (invalid API key) — the team has been told."
    except anthropic.RateLimitError:
        return "Magma AI is busy right now — try again in a minute."
    except anthropic.APIStatusError as e:
        log.warning("Magma AI: API error %s %s", e.status_code, e.message)
        return "Magma AI couldn't answer right now — try again later."
    except anthropic.APIConnectionError:
        return "Magma AI can't reach its brain right now — try again later."
    if resp.stop_reason == "refusal":
        return "I can't help with that one. If it's about security, I'm happy to help with defence, learning and CTFs!"
    text = "".join(b.text for b in resp.content if b.type == "text").strip() or "…"
    hist.append({"role": "user", "content": content})
    hist.append({"role": "assistant", "content": text})
    return text


def chunks(text, size=1900):
    out = []
    while len(text) > size:
        cut = text.rfind("\n", 0, size)
        cut = cut if cut > size // 2 else size
        out.append(text[:cut])
        text = text[cut:].lstrip("\n")
    out.append(text)
    return out


async def reply_to(message: discord.Message, client_channel, question):
    """Answer a message (mention or #ask-ai) with the Magma bot."""
    async with client_channel.typing():
        text = await answer(message.author, question, layout.canonical(message.channel.name))
    ref = message.to_reference(fail_if_not_exists=False)
    for i, part in enumerate(chunks(text)):
        await client_channel.send(part, reference=ref if i == 0 else None,
                                  allowed_mentions=discord.AllowedMentions.none())


def intro_embed():
    return embed("🤖 Magma AI", "Ask anything — Linux, Magma, programming, security, AI, homework — in any language.\n\n"
                 "• Just **write your question in this channel**\n• `/ask` works in every channel\n"
                 "• or mention **@Magma** with your question\n\n"
                 f"Each member gets **{USER_DAILY} questions a day**. Magma AI can be wrong: double-check "
                 "important things and never paste passwords or keys.")
