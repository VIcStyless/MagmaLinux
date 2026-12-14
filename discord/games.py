"""🎮 Games: /trivia, /commandle, /ctf, /typerace and the #counting channel."""
import asyncio
import base64
import codecs
import datetime
import hashlib
import io
import random
import time

import discord
from discord import app_commands
from PIL import Image, ImageDraw

import cards
import store
from common import embed, ORANGE

WIN_XP = 30
NO_PINGS = discord.AllowedMentions.none()

# ---------------------------------------------------------------- trivia
TRIVIA = [
    ("linux", "Which command lists files in a folder?", ["ls", "cd", "cat", "rm"], 0),
    ("linux", "What does `sudo` do?", ["Shuts down", "Runs a command as another user (root)", "Updates", "Deletes"], 1),
    ("linux", "Which file system does Magma use by default?", ["ext4", "NTFS", "Btrfs", "FAT32"], 2),
    ("linux", "Which signal does `kill -9` send?", ["SIGTERM", "SIGKILL", "SIGHUP", "SIGINT"], 1),
    ("linux", "Where do system-wide config files usually live?", ["/etc", "/bin", "/home", "/tmp"], 0),
    ("linux", "Which distro is Magma based on?", ["Debian", "Fedora", "Arch Linux", "Gentoo"], 2),
    ("linux", "Who started the Linux kernel in 1991?", ["Richard Stallman", "Linus Torvalds", "Ken Thompson", "Dennis Ritchie"], 1),
    ("linux", "What does `chmod 755` give the owner?", ["read only", "read+write", "read+write+execute", "nothing"], 2),
    ("linux", "Which package manager does Magma use?", ["apt", "dnf", "pacman", "zypper"], 2),
    ("linux", "What is PID 1 on Magma?", ["bash", "systemd", "init.d", "kernel"], 1),
    ("security", "What does 2FA stand for?", ["Two-factor authentication", "Two-file access", "Second firewall agent", "Two-frame audio"], 0),
    ("security", "Which port does HTTPS use by default?", ["80", "22", "443", "8080"], 2),
    ("security", "Phishing is…", ["A port scan", "Tricking people into giving secrets", "A firewall rule", "A Linux distro"], 1),
    ("security", "What does a VPN kill switch do?", ["Speeds up the VPN", "Blocks traffic if the VPN drops", "Kills malware", "Deletes logs"], 1),
    ("security", "Which is the strongest password?", ["P@ssw0rd!", "magma2026", "correct-horse-battery-staple-lava", "12345678"], 2),
    ("security", "What does XSS inject into a web page?", ["SQL", "JavaScript", "CSS only", "Images"], 1),
    ("security", "How many relays does a Tor circuit use?", ["1", "2", "3", "10"], 2),
    ("security", "Which of these is a hashing algorithm for passwords?", ["AES", "Argon2", "RSA", "TLS"], 1),
    ("programming", "What does `len([1, 2, 3])` return in Python?", ["2", "3", "4", "[1,2,3]"], 1),
    ("programming", "Which keyword defines a function in Python?", ["func", "def", "function", "fn"], 1),
    ("programming", "What is Git used for?", ["Version control", "Compiling", "Hosting games", "Encrypting disks"], 0),
    ("programming", "Which data format looks like `{\"key\": \"value\"}`?", ["XML", "YAML", "JSON", "CSV"], 2),
    ("programming", "In most languages, arrays start at index…", ["0", "1", "-1", "it depends on the day"], 0),
    ("programming", "Which language is the Linux kernel mostly written in?", ["C++", "Rust", "C", "Go"], 2),
    ("programming", "What does HTML stand for?", ["HyperText Markup Language", "High Transfer Machine Language", "Home Tool Markup Language", "Hyperlink Text Mode Layout"], 0),
    ("ai", "What does LLM stand for?", ["Large Language Model", "Linear Logic Machine", "Long Learning Memory", "Low Latency Mode"], 0),
    ("ai", "Training a model mostly changes its…", ["weights", "screen", "kernel", "file names"], 0),
    ("ai", "A model inventing a fact confidently is called…", ["overclocking", "hallucination", "compilation", "encryption"], 1),
    ("ai", "Overfitting means the model…", ["is too small", "memorised training data", "runs too fast", "has no data"], 1),
    ("networking", "Which protocol turns names into IP addresses?", ["DHCP", "DNS", "FTP", "SSH"], 1),
    ("networking", "Which address range is private?", ["8.8.8.0/24", "192.168.0.0/16", "1.1.1.0/24", "100.0.0.0/8"], 1),
    ("networking", "SSH listens on port…", ["21", "22", "25", "53"], 1),
    ("networking", "Which is faster but unreliable?", ["TCP", "UDP", "HTTP", "TLS"], 1),
    ("networking", "What does DHCP give your device?", ["An IP address", "A password", "A MAC address", "A domain"], 0),
    ("magma", "Which command switches on Tor mode in Magma?", ["magma-tor", "sudo magma-opsec anon on", "tor --all", "magma-mode tor"], 1),
    ("magma", "Which Magma mode adds Steam and MangoHud?", ["cyber", "lite", "gaming", "compat"], 2),
    ("magma", "Which tool runs Android apps on Magma?", ["Wine", "Waydroid", "QEMU", "Proton"], 1),
    ("magma", "What is Magma's own Minecraft launcher called?", ["Vesper", "Lunar", "Ember", "Prism"], 0),
    ("magma", "What is the hostname of every Magma install?", ["localhost", "magma", "arch", "your name"], 1),
]


class TriviaView(discord.ui.View):
    def __init__(self, q, seconds):
        super().__init__(timeout=seconds + 5)
        self.q = q
        self.answered = {}
        self.winner = None
        self.message = None
        letters = "🇦🇧🇨🇩"
        for k, opt in enumerate(q[2]):
            b = discord.ui.Button(label=opt[:80], emoji=letters[k], style=discord.ButtonStyle.secondary, row=k // 2)
            b.callback = self.make_cb(k)
            self.add_item(b)

    def make_cb(self, k):
        async def cb(inter):
            if self.winner or inter.user.id in self.answered:
                return await inter.response.send_message("You already answered this one!", ephemeral=True)
            self.answered[inter.user.id] = k
            if k == self.q[3]:
                self.winner = inter.user
                store.add_xp(inter.guild.id, inter.user.id, WIN_XP, cooldown=0)
                store.put(f"trivia:{inter.guild.id}:{inter.user.id}",
                          int(store.get(f"trivia:{inter.guild.id}:{inter.user.id}", 0)) + 1)
                self.stop()
                await inter.response.edit_message(embed=self.result(), view=None)
            else:
                await inter.response.send_message("❌ Wrong — you're out for this round.", ephemeral=True)
        return cb

    def question_embed(self, seconds):
        e = embed(f"🧠 Trivia · {self.q[0]}", f"**{self.q[1]}**\n\nFirst correct answer wins **{WIN_XP} Heat**. "
                  f"One try each · ends <t:{int(time.time()) + seconds}:R>")
        return e

    def result(self):
        right = self.q[2][self.q[3]]
        if self.winner:
            e = embed("🏆 Trivia", f"**{self.q[1]}**\n✅ **{right}**\n\n{self.winner.mention} got it first! "
                      f"+{WIN_XP} Heat · {len(self.answered)} player(s)")
        else:
            e = embed("⌛ Trivia", f"**{self.q[1]}**\nNobody got it. The answer was **{right}**.")
        return e

    async def on_timeout(self):
        if not self.winner and self.message:
            try:
                await self.message.edit(embed=self.result(), view=None)
            except discord.HTTPException:
                pass


# ---------------------------------------------------------------- commandle
WORDS = ["chmod", "chown", "mkdir", "rmdir", "touch", "mount", "umask", "which", "uname", "sleep", "rsync",
         "clear", "xargs", "cksum", "fdisk", "lsblk", "lsusb", "lspci", "unzip", "shred", "split", "paste",
         "whois", "dmesg", "nproc", "nmcli", "egrep", "fgrep", "lsmod", "iconv", "users", "chgrp", "pkill",
         "pgrep", "patch", "unset", "alias", "tsort"]
WORDS = sorted({w for w in WORDS if len(w) == 5 and w.isalpha()})


def word_of_day(day=None):
    day = day or datetime.date.today()
    return WORDS[int(hashlib.sha256(f"commandle{day}".encode()).hexdigest(), 16) % len(WORDS)]


def score(guess, answer):
    res = ["⬛"] * 5
    left = list(answer)
    for i, ch in enumerate(guess):
        if answer[i] == ch:
            res[i] = "🟧"
            left.remove(ch)
    for i, ch in enumerate(guess):
        if res[i] == "⬛" and ch in left:
            res[i] = "🟨"
            left.remove(ch)
    return "".join(res)


class GuessModal(discord.ui.Modal, title="Commandle"):
    guess = discord.ui.TextInput(label="Your guess (a 5-letter Linux command)", min_length=5, max_length=5)

    def __init__(self, view):
        super().__init__()
        self.view = view

    async def on_submit(self, inter):
        g = self.guess.value.lower().strip()
        if not g.isalpha() or len(g) != 5:
            return await inter.response.send_message("Five letters, please.", ephemeral=True)
        self.view.guesses.append(g)
        self.view.save()
        await inter.response.edit_message(content=self.view.board(), view=self.view.refresh())


class CommandleView(discord.ui.View):
    def __init__(self, user):
        super().__init__(timeout=1800)
        self.user = user
        self.key = f"commandle:{datetime.date.today()}:{user.id}"
        saved = store.get(self.key)
        self.guesses = saved.split(",") if saved else []
        self.answer = word_of_day()

    def save(self):
        store.put(self.key, ",".join(self.guesses))

    @property
    def won(self):
        return self.answer in self.guesses

    def board(self):
        rows = [f"{score(g, self.answer)}  `{g}`" for g in self.guesses]
        rows += ["⬜⬜⬜⬜⬜"] * (6 - len(self.guesses))
        head = "**Commandle** — guess today's 5-letter Linux command in 6 tries.\n🟧 right spot · 🟨 wrong spot · ⬛ not in it\n\n"
        tail = ""
        if self.won:
            tail = f"\n\n🎉 Solved in {len(self.guesses)}/6! +{WIN_XP} Heat"
        elif len(self.guesses) >= 6:
            tail = f"\n\nOut of tries — it was `{self.answer}`. `man {self.answer}` to learn it! New word tomorrow."
        return head + "\n".join(rows) + tail

    def refresh(self):
        self.clear_items()
        done = self.won or len(self.guesses) >= 6
        if not done:
            b = discord.ui.Button(label="Guess", emoji="⌨️", style=discord.ButtonStyle.primary)
            b.callback = self.ask
            self.add_item(b)
        else:
            if self.won and not store.get(self.key + ":paid"):
                store.put(self.key + ":paid", 1)
                store.add_xp(self.user.guild.id, self.user.id, WIN_XP, cooldown=0)
            s = discord.ui.Button(label="Share result", emoji="📣", style=discord.ButtonStyle.success)
            s.callback = self.share
            self.add_item(s)
        return self

    async def ask(self, inter):
        await inter.response.send_modal(GuessModal(self))

    async def share(self, inter):
        grid = "\n".join(score(g, self.answer) for g in self.guesses)
        n = f"{len(self.guesses)}/6" if self.won else "X/6"
        await inter.response.send_message(f"**Commandle {datetime.date.today():%d %b}** {n} — {inter.user.mention}\n{grid}",
                                          allowed_mentions=NO_PINGS)


# ---------------------------------------------------------------- daily CTF
CTF_WORDS = ["obsidian", "basalt", "caldera", "pumice", "fumarole", "pyroclast", "magmachamber", "lavatube",
             "tephra", "andesite", "rhyolite", "scoria", "geyser", "solfatara", "kernelpanic", "rootshell"]
LAYERS = {
    "base64": lambda s: base64.b64encode(s.encode()).decode(),
    "hex": lambda s: s.encode().hex(),
    "rot13": lambda s: codecs.encode(s, "rot13"),
    "reverse": lambda s: s[::-1],
    "base32": lambda s: base64.b32encode(s.encode()).decode(),
}


def ctf_of_day(day=None):
    day = day or datetime.date.today()
    rnd = random.Random(f"magma-ctf-{day}")
    flag = f"magma{{{rnd.choice(CTF_WORDS)}_{rnd.randint(100, 999)}}}"
    chain = rnd.sample(list(LAYERS), k=3)
    data = flag
    for layer in chain:
        data = LAYERS[layer](data)
    return flag, chain, data


class FlagModal(discord.ui.Modal, title="Submit the flag"):
    flag = discord.ui.TextInput(label="Flag", placeholder="magma{...}", max_length=80)

    async def on_submit(self, inter):
        real, _chain, _data = ctf_of_day()
        key = f"ctf:{datetime.date.today()}:{inter.guild.id}"
        solvers = [s for s in (store.get(key) or "").split(",") if s]
        if self.flag.value.strip() != real:
            return await inter.response.send_message("❌ Wrong flag. Keep decoding!", ephemeral=True)
        if str(inter.user.id) in solvers:
            return await inter.response.send_message("You already solved today's challenge ✔", ephemeral=True)
        solvers.append(str(inter.user.id))
        store.put(key, ",".join(solvers))
        bonus = max(10, 60 - 10 * (len(solvers) - 1))
        store.add_xp(inter.guild.id, inter.user.id, bonus, cooldown=0)
        await inter.response.send_message(f"🚩 Correct! You are solver **#{len(solvers)}** today. +{bonus} Heat",
                                          ephemeral=True)
        await inter.channel.send(f"🚩 {inter.user.mention} solved today's CTF (#{len(solvers)})!",
                                 allowed_mentions=NO_PINGS)


class CTFView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)

    @discord.ui.button(label="Submit flag", emoji="🚩", style=discord.ButtonStyle.danger, custom_id="magma:ctf:submit")
    async def submit(self, inter, _b):
        await inter.response.send_modal(FlagModal())


def ctf_embed():
    _flag, chain, data = ctf_of_day()
    e = embed(f"🚩 Daily CTF · {datetime.date.today():%d %b %Y}",
              "Decode the message to find the flag (`magma{...}`). It went through **3 layers**, "
              f"in this order: {' → '.join(f'`{c}`' for c in chain)}. Undo them in reverse!\n\n"
              f"```\n{data}\n```\nTools that help: `base64 -d`, `xxd -r -p`, `tr 'A-Za-z' 'N-ZA-Mn-za-m'`, `rev`, "
              "or CyberChef. First solvers get more Heat. New challenge every day.")
    return e


# ---------------------------------------------------------------- type race
RACE_LINES = [
    "sudo pacman -Syu --noconfirm",
    "sudo magma-opsec anon on",
    "nmap -sV -p 1-1000 scanme.nmap.org",
    "find ~ -name '*.png' -size +2M",
    "grep -rn 'TODO' src/ | wc -l",
    "tar -czf backup.tar.gz ~/Documents",
    "systemctl status NetworkManager",
    "journalctl -b -p err --no-pager",
    "chmod 600 ~/.ssh/id_ed25519",
    "git commit -m 'fix: lava overflow'",
    "python -m venv .venv && source .venv/bin/activate",
    "sudo magma-mode enable gaming",
]


def race_image(text):
    from cards import font
    f = font(34)
    w = int(ImageDraw.Draw(Image.new("RGB", (1, 1))).textlength(text, font=f)) + 80
    img = Image.new("RGB", (max(600, w), 110), (18, 12, 10))
    d = ImageDraw.Draw(img)
    d.rectangle([0, 0, img.width, 28], fill=(40, 24, 20))
    for i, c in enumerate([(237, 64, 52), (255, 170, 30), (120, 200, 90)]):
        d.ellipse([14 + i * 22, 8, 26 + i * 22, 20], fill=c)
    d.text((24, 44), "$", font=f, fill=(255, 106, 0))
    d.text((60, 44), text, font=f, fill=(240, 230, 224))
    out = io.BytesIO()
    img.save(out, "PNG")
    out.seek(0)
    return out


class RaceModal(discord.ui.Modal, title="Type race"):
    typed = discord.ui.TextInput(label="Type the command exactly", max_length=120)

    def __init__(self, view):
        super().__init__()
        self.view = view

    async def on_submit(self, inter):
        took = time.monotonic() - self.view.started
        ok = self.typed.value.strip() == self.view.text
        if not ok:
            return await inter.response.send_message("❌ Typo! Try again.", ephemeral=True)
        cps = len(self.view.text) / took
        self.view.results.append((took, inter.user))
        await inter.response.send_message(f"✅ {took:.2f} s · {cps * 12:.0f} WPM", ephemeral=True)
        if len(self.view.results) == 1:
            store.add_xp(inter.guild.id, inter.user.id, WIN_XP, cooldown=0)


class RaceView(discord.ui.View):
    def __init__(self, text):
        super().__init__(timeout=60)
        self.text = text
        self.started = time.monotonic()
        self.results = []
        self.message = None

    @discord.ui.button(label="Type it!", emoji="⌨️", style=discord.ButtonStyle.success)
    async def go(self, inter, _b):
        await inter.response.send_modal(RaceModal(self))

    async def on_timeout(self):
        if not self.message:
            return
        rows = sorted(self.results, key=lambda r: r[0])
        medals = ["🥇", "🥈", "🥉"]
        text = "\n".join(f"{medals[i] if i < 3 else '▫️'} {u.mention} — {t:.2f} s ({len(self.text) / t * 12:.0f} WPM)"
                         for i, (t, u) in enumerate(rows)) or "Nobody finished!"
        try:
            await self.message.edit(content=f"🏁 **Type race finished**\n{text}", view=None, allowed_mentions=NO_PINGS)
        except discord.HTTPException:
            pass


# ---------------------------------------------------------------- counting (run by Sentinel)
async def on_counting(msg):
    """Called by Sentinel (which can read message content) for messages in #counting."""
    content = msg.content.strip().split()[0] if msg.content.strip() else ""
    key = f"counting:{msg.guild.id}"
    last, last_user = (store.get(key) or "0:0").split(":")
    last = int(last)
    try:
        n = int(content)
    except ValueError:
        return                                       # chatting between numbers is fine
    if n == last + 1 and str(msg.author.id) != last_user:
        store.put(key, f"{n}:{msg.author.id}")
        best = int(store.get(key + ":best", 0))
        if n > best:
            store.put(key + ":best", n)
        await msg.add_reaction("🔥" if n % 100 == 0 else "✅")
        return
    store.put(key, "0:0")
    await msg.add_reaction("💥")
    why = "you can't count twice in a row" if str(msg.author.id) == last_user else f"the next number was **{last + 1}**"
    await msg.channel.send(f"💥 {msg.author.mention} broke the chain at **{last}** — {why}. Start again from **1**! "
                           f"(record: {store.get(key + ':best', 0)})", allowed_mentions=NO_PINGS)


# ---------------------------------------------------------------- commands
def games_embed():
    return embed("🎮 Magma games", "\n".join([
        "🧠 `/trivia` — first correct answer wins Heat (Linux, security, code, AI, networking, Magma)",
        "🟧 `/commandle` — Wordle with Linux commands, a new one every day",
        "🚩 `/ctf` — daily decoding challenge, first solvers get the most Heat",
        "⌨️ `/typerace` — type the command fastest",
        "🔢 #counting — count together without breaking the chain",
        "🏆 `/leaderboard` — the hottest members",
    ]))


def register(bot):
    tree = bot.tree

    @tree.command(description="Start a trivia question in this channel")
    @app_commands.choices(topic=[app_commands.Choice(name=t, value=t) for t in
                                 ("any", "linux", "security", "programming", "ai", "networking", "magma")])
    async def trivia(inter: discord.Interaction, topic: app_commands.Choice[str] = None):
        pool = [q for q in TRIVIA if not topic or topic.value == "any" or q[0] == topic.value]
        q = random.choice(pool)
        v = TriviaView(q, 30)
        await inter.response.send_message(embed=v.question_embed(30), view=v)
        v.message = await inter.original_response()

    @tree.command(description="Today's Commandle: guess the 5-letter Linux command")
    async def commandle(inter: discord.Interaction):
        v = CommandleView(inter.user)
        await inter.response.send_message(v.board(), view=v.refresh(), ephemeral=True)

    @tree.command(description="Today's CTF decoding challenge")
    async def ctf(inter: discord.Interaction):
        await inter.response.send_message(embed=ctf_embed(), view=CTFView())

    @tree.command(description="Race: who types the command fastest? (60 s)")
    async def typerace(inter: discord.Interaction):
        text = random.choice(RACE_LINES)
        v = RaceView(text)
        await inter.response.send_message("⌨️ **Type race!** Press the button and type this command exactly "
                                          "(it's an image, no copy-paste 😉):",
                                          file=discord.File(race_image(text), "race.png"), view=v)
        v.message = await inter.original_response()
        v.started = time.monotonic()
