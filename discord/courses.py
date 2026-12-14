"""🎓 Magma Academy — free interactive courses inside Discord.

Each lesson: a short explanation, something to try, and a quiz question.
Pass the quiz to unlock the next lesson; finish a course for a role, Heat and
a certificate in #graduates.
"""
import asyncio
import datetime
import urllib.parse

import discord

import cards
import store
from common import SITE, channel, embed, role

L = lambda title, body, quiz, options, answer, why, try_=None: {  # noqa: E731
    "title": title, "body": body, "quiz": quiz, "options": options, "answer": answer, "why": why, "try": try_}

COURSES = {
    "linux": {
        "name": "Linux Basics", "emoji": "🐧", "role": "🎓 Linux Graduate", "channel": "linux-course",
        "lessons": [
            L("The shell",
              "The **shell** is a program that reads commands and runs them. In Magma it is `zsh` inside Magma "
              "Terminal. A command is a name followed by arguments: `ls -l /etc` runs `ls` with the option `-l` "
              "on the folder `/etc`.\n\n• `pwd` — where am I?\n• `ls` — what is here?\n• `cd folder` — go there\n"
              "• `cd ..` — one level up, `cd ~` — home\n\nPress **Tab** to complete names and **↑** for history.",
              "Which command shows the folder you are in?", ["ls", "pwd", "cd", "whoami"], 1,
              "`pwd` = *print working directory*. `whoami` prints your user name.", "uname -a"),
            L("Files and folders",
              "Everything in Linux is a file in one tree that starts at `/`. Your files live in `/home/you` (`~`).\n\n"
              "• `mkdir notes` — new folder\n• `touch a.txt` — empty file\n• `cp a.txt b.txt` — copy\n"
              "• `mv b.txt notes/` — move or rename\n• `rm a.txt` — delete (no recycle bin!)\n"
              "• `cat file` / `less file` — read a file\n\nPaths starting with `/` are *absolute*; others are "
              "*relative* to where you are.",
              "What does `mv report.txt old/` do?",
              ["Copies the file", "Deletes the file", "Moves the file into old/", "Renames old/ to report.txt"], 2,
              "`mv` moves (and renames). `cp` would copy and keep the original.", "ls"),
            L("Users, sudo and permissions",
              "Each file has an owner, a group and permissions for **r**ead, **w**rite and e**x**ecute, shown by "
              "`ls -l` as `-rwxr-x---` (owner · group · others).\n\n• `chmod +x script.sh` — make it executable\n"
              "• `chmod 600 secret` — only you can read/write\n• `chown you:you file` — change owner\n\n"
              "Admin work uses `sudo command`: it runs one command as root after asking *your* password. "
              "In Magma, root itself is locked on purpose.",
              "Which permission lets you run a file as a program?", ["r", "w", "x", "s"], 2,
              "`x` is execute. Without it, `./script.sh` says *Permission denied*.",
              "whoami"),
            L("Installing software",
              "Magma is Arch-based, so the package manager is **pacman**:\n\n• `sudo pacman -Syu` — update "
              "everything (or `magma-update`)\n• `sudo pacman -S htop` — install\n• `sudo pacman -Rns htop` — "
              "remove with unused dependencies\n• `pacman -Ss editor` — search\n\nMagma Store does the same with "
              "buttons, plus Flathub, Android and Windows apps. Never mix half-updates: always update fully "
              "before installing.",
              "Which command updates the whole system?", ["pacman -Ss", "sudo pacman -Syu", "sudo pacman -S", "pacman -Q"],
              1, "`-Syu` = sync databases (**y**) and upgrade (**u**) everything.", "sudo pacman -S htop"),
            L("Pipes and processes",
              "Small tools combine with the **pipe** `|`: the output of one is the input of the next.\n\n"
              "• `ls /usr/bin | wc -l` — count programs\n• `journalctl -b | grep -i error` — errors this boot\n"
              "• `cmd > file` saves output, `>>` appends\n\nRunning programs are **processes**: `btop` shows "
              "them, `kill PID` stops one, `systemctl status NetworkManager` shows a service.",
              "In `dmesg | grep usb`, what does `|` do?",
              ["Runs both at the same time in separate windows", "Sends dmesg's output into grep",
               "Saves dmesg's output to a file called grep", "Runs grep only if dmesg fails"], 1,
              "The pipe connects stdout of the left command to stdin of the right one.", "fastfetch"),
        ]},
    "cyber": {
        "name": "Ethical Cybersecurity", "emoji": "🛡️", "role": "🎓 Security Graduate", "channel": "cybersecurity-course",
        "lessons": [
            L("Ethics and the law",
              "Security skills are only legal with **permission**. Testing a system you do not own, without written "
              "authorisation, is a crime in most countries — even \"just looking\".\n\nWhere to practise legally:\n"
              "• your own machines and VMs\n• CTFs and labs (OverTheWire, TryHackMe, Hack The Box, PicoCTF)\n"
              "• bug-bounty programs, **inside their scope**\n\nGood hackers write down scope, get it in writing, "
              "and report what they find responsibly.",
              "You find a login page on a random company's site. What may you test?",
              ["Anything, it's public", "Only default passwords", "Nothing without written permission",
               "Only if you don't change data"], 2,
              "No permission = no testing. Check if they run a bug-bounty program and follow its rules."),
            L("The CIA triad and threat models",
              "Security protects three things:\n• **Confidentiality** — only the right people can read it\n"
              "• **Integrity** — nobody can change it unnoticed\n• **Availability** — it works when needed\n\n"
              "A **threat model** asks: what do I protect, from whom, what happens if it fails, and what is it "
              "worth to protect? A journalist and a gamer need different setups — that is why Magma has "
              "standard, strict and paranoid levels.",
              "Ransomware encrypts a hospital's records so nobody can open them. Which property is hit first?",
              ["Confidentiality", "Integrity", "Availability", "Authentication"], 2,
              "The data can't be used: availability. Many gangs also steal it, hitting confidentiality too."),
            L("Passwords and 2FA",
              "Most breaches start with stolen or reused passwords.\n\n• Use a **password manager** "
              "(KeePassXC ships with Magma's daily mode) and a unique password per site\n• Long beats complex: "
              "`correct-horse-battery-staple` style passphrases\n• Turn on **2FA**, preferably an app or a security "
              "key — SMS is weakest\n• Check leaks at haveibeenpwned.com\n\nServers store **hashes**, not passwords; "
              "slow hashes like Argon2 or bcrypt make cracking expensive.",
              "Which 2FA method is the strongest?", ["SMS codes", "E-mail codes", "Hardware security key", "Security questions"],
              2, "Security keys (FIDO2) resist phishing because they check the site's real domain."),
            L("Reconnaissance with nmap",
              "Before defending (or testing, with permission) you map what is exposed. **nmap** finds hosts, open "
              "ports and service versions:\n\n• `nmap -sV scanme.nmap.org` — the nmap project allows scans of "
              "this host\n• `nmap 192.168.1.0/24` — your own home network\n\nAn open port is a door: each one "
              "should be needed, updated and protected. Magma's firewall denies all incoming connections by "
              "default.",
              "What does `-sV` add to an nmap scan?", ["Stealth mode", "Service and version detection",
                                                      "Scan all 65535 ports", "Save to a file"], 1,
              "`-sV` probes open ports to identify the software and version behind them.",
              "nmap -sV scanme.nmap.org"),
            L("Web vulnerabilities",
              "The **OWASP Top 10** lists the most common web flaws. Two classics:\n\n• **SQL injection** — user "
              "input becomes part of a database query: `' OR 1=1 --`. Fix: parameterised queries.\n"
              "• **XSS** — user input becomes part of a page and runs as JavaScript. Fix: escape output, "
              "Content-Security-Policy.\n\nThe root cause is the same: **never trust input**. Practise on "
              "deliberately vulnerable apps like DVWA or Juice Shop in your own VM.",
              "What is the proper fix for SQL injection?",
              ["Hide error messages", "Block the word SELECT", "Parameterised queries", "Use HTTPS"], 2,
              "Parameters keep data and code separate; filtering keywords is easy to bypass."),
        ]},
    "python": {
        "name": "Programming with Python", "emoji": "🐍", "role": "🎓 Python Graduate", "channel": "programming-course",
        "lessons": [
            L("Your first program",
              "Python is installed in Magma. Open Magma Terminal and type `python` for an interactive prompt, or "
              "save code in `hello.py` and run `python hello.py`.\n\n```python\nname = input(\"Your name? \")\n"
              "print(f\"Hello, {name}!\")\n```\n`name` is a **variable**: a label for a value. `print` shows it; "
              "`f\"...{name}\"` puts values inside text.",
              "What does `print(2 + 3 * 2)` show?", ["10", "8", "7", "232"], 1,
              "Multiplication first, like in maths: 3 × 2 = 6, plus 2 = 8."),
            L("Types and decisions",
              "Values have **types**: `int` (3), `float` (3.5), `str` (\"lava\"), `bool` (True/False), `list` "
              "([1, 2, 3]), `dict` ({\"mode\": \"gaming\"}).\n\n```python\ntemp = 1200\nif temp > 1000:\n    "
              "print(\"molten\")\nelif temp > 700:\n    print(\"glowing\")\nelse:\n    print(\"rock\")\n```\n"
              "Indentation (4 spaces) is part of the syntax: it marks what belongs to the `if`.",
              "What is the type of `\"42\"`?", ["int", "str", "float", "bool"], 1,
              "Quotes make it text. `int(\"42\")` converts it to a number."),
            L("Loops",
              "Loops repeat work.\n\n```python\nfor mode in [\"daily\", \"gaming\", \"cyber\"]:\n    "
              "print(\"sudo magma-mode enable\", mode)\n\nn = 3\nwhile n > 0:\n    print(n)\n    n -= 1\n```\n"
              "`range(5)` gives 0,1,2,3,4. `break` leaves a loop, `continue` skips to the next round.",
              "How many times does `for i in range(2, 6):` run?", ["4", "5", "6", "3"], 0,
              "range(2, 6) is 2, 3, 4, 5 — the end is not included."),
            L("Functions",
              "Functions give a name to a piece of code so you can reuse it.\n\n```python\ndef heat_level(xp):\n"
              "    level = 0\n    while xp >= 100:\n        xp -= 100\n        level += 1\n    return level\n\n"
              "print(heat_level(350))  # 3\n```\n`def` defines, the parameters go in brackets, `return` sends "
              "the result back. Small functions with clear names make programs readable.",
              "What does a function return if it has no `return`?", ["0", "An empty string", "None", "An error"], 2,
              "Python returns `None` by default."),
            L("Files and libraries",
              "Read and write files with `with open(...)`, which closes them for you:\n\n```python\nwith "
              "open(\"notes.txt\", \"w\") as f:\n    f.write(\"Magma rocks\\n\")\n```\n\nPython's power is its "
              "libraries: `import json`, `import pathlib`, and thousands more from PyPI. Use a **virtual "
              "environment** per project:\n```\npython -m venv .venv && source .venv/bin/activate\npip install "
              "requests\n```",
              "Why use `with open(...) as f`?", ["It is faster", "It closes the file automatically",
                                                 "It encrypts the file", "It is required for reading"], 1,
              "`with` closes the file even if an error happens inside the block."),
        ]},
    "ai": {
        "name": "AI Fundamentals", "emoji": "🧠", "role": "🎓 AI Graduate", "channel": "ai-course",
        "lessons": [
            L("What is AI?",
              "**Artificial intelligence** is software that does tasks we used to think needed human intelligence. "
              "**Machine learning** is the most common way to build it: instead of writing rules, you show the "
              "program many examples and it *learns* the rules.\n\n• Rules: `if 'free nitro' in msg: spam`\n"
              "• ML: show 10 000 spam and normal messages, let the model find the patterns\n\nMagma Sentinel "
              "uses rules; Magma AI uses a large learned model.",
              "What is the key idea of machine learning?", ["Writing more if-statements", "Learning patterns from examples",
                                                           "Using bigger computers", "Copying the internet"], 1,
              "ML generalises from data instead of hand-written rules."),
            L("Training, data and bias",
              "A model is trained on a **dataset**, tested on data it never saw, and then used. If the data is "
              "unbalanced or wrong, the model is too: that is **bias**. A face detector trained mostly on one group "
              "of people works worse for others.\n\n**Overfitting** is memorising the training data instead of "
              "learning — great test scores on old data, bad results on new data. That is why we keep a separate "
              "test set.",
              "A model scores 99% on training data but 60% on new data. This is…",
              ["Underfitting", "Overfitting", "Bias-free", "Perfect"], 1,
              "It memorised the training set instead of learning general patterns."),
            L("Neural networks",
              "A **neural network** is layers of simple units. Each unit multiplies its inputs by **weights**, adds "
              "them and passes the result on. Training nudges millions or billions of weights so the output gets "
              "closer to the right answer — repeated over the whole dataset many times (gradient descent).\n\n"
              "Deep learning = many layers. It powers image recognition, speech, translation and language models.",
              "What does training change inside a neural network?", ["The number of layers", "The weights",
                                                                    "The input data", "The programming language"], 1,
              "Training adjusts weights; the architecture usually stays the same."),
            L("Large language models",
              "A **large language model** (LLM) like the one behind Magma AI is trained on huge amounts of text to "
              "predict the next piece of text (a **token**). From that simple goal come surprising skills: "
              "explaining, translating, coding.\n\nLimits to remember:\n• it can be confidently **wrong** "
              "(hallucination) — check important facts\n• it only knows what was in its training data plus what "
              "you give it\n• your prompt matters: be specific, give context and examples",
              "Magma AI gives you a command you've never seen. What should you do before running it with sudo?",
              ["Run it right away", "Check what it does first", "Ask it again until it agrees", "Nothing, AI is never wrong"],
              1, "Always understand a command before giving it root — from any source."),
            L("Using AI well",
              "Good prompts are clear tasks with context: *\"I'm on Magma Linux with an NVIDIA GTX 1050; after "
              "updating I get a black screen. What logs should I check?\"* beats *\"screen broken\"*.\n\n"
              "Responsible use:\n• don't paste passwords, keys or private data\n• say when work was AI-assisted\n"
              "• AI is a tool to learn faster, not a replacement for understanding\n\nTry it: `/ask` in any channel "
              "or write in #ask-ai.",
              "Which prompt will get the most useful answer?",
              ["help linux", "my pc broke", "Wi-Fi (Intel AX200) drops every 10 min since today's update — what to check?",
               "fix it"], 2, "Specific details (hardware, symptoms, timing) let the model reason about causes."),
        ]},
    "net": {
        "name": "Networking Essentials", "emoji": "🌐", "role": "🎓 Network Graduate", "channel": "networking-course",
        "lessons": [
            L("IP addresses",
              "Every device on a network has an **IP address**. IPv4 looks like `192.168.1.20`; IPv6 like "
              "`fe80::1c2b:...`. Private ranges (`192.168.x.x`, `10.x.x.x`) are used at home; your router shares "
              "one public IP for all of them (NAT).\n\n`ip a` shows your addresses, `ip route` your gateway (the "
              "router).",
              "Which address is private?", ["8.8.8.8", "192.168.0.15", "1.1.1.1", "185.220.101.47"], 1,
              "192.168.0.0/16 is reserved for private networks."),
            L("Ports and protocols",
              "An IP finds the machine; a **port** finds the program. Web servers listen on 443 (HTTPS), SSH on "
              "22, DNS on 53.\n\n• **TCP** — reliable, ordered (web, SSH, e-mail)\n• **UDP** — fast, no "
              "guarantees (games, voice, DNS)\n\n`ss -tulpn` lists what is listening on your machine.",
              "Voice chat and online games usually use…", ["TCP", "UDP", "FTP", "SMTP"], 1,
              "UDP's low latency matters more than resending lost packets."),
            L("DNS",
              "**DNS** turns names into IPs: `github.com → 140.82.121.4`. Every lookup tells the DNS server which "
              "sites you visit — that's why Magma uses **DNS-over-TLS** to Quad9 by default, so your ISP can't "
              "read or change the answers.\n\n`resolvectl query github.com` asks the resolver; "
              "`resolvectl status` shows which server and whether TLS is on.",
              "What does DNS-over-TLS protect?", ["Your IP address", "Which names you look up",
                                                  "Your passwords", "Your MAC address"], 1,
              "It encrypts the DNS queries themselves; your IP is still visible to the sites you visit."),
            L("Routers, NAT and firewalls",
              "A **router** forwards packets between networks. **NAT** lets many private devices share one public "
              "IP — and as a side effect, outsiders can't reach your devices unless you forward a port.\n\nA "
              "**firewall** decides which traffic is allowed. Magma runs `ufw` with *deny incoming, allow "
              "outgoing*: check it with `sudo ufw status verbose`.",
              "With Magma's default firewall, can someone on the internet open a connection to your PC?",
              ["Yes, always", "No, incoming connections are denied", "Only on port 80", "Only over IPv6"], 1,
              "Default deny-incoming blocks unsolicited connections; replies to your own traffic still work."),
            L("VPNs and Tor",
              "A **VPN** sends all traffic through an encrypted tunnel to a provider: your ISP sees only the tunnel, "
              "the sites see the VPN's IP — but the VPN provider can see everything you'd otherwise expose.\n\n"
              "**Tor** bounces traffic through three volunteer relays so no single one knows both who you are and "
              "where you go. Slower, but far more anonymous.\n\nMagma: `sudo magma-opsec killswitch on` for VPNs, "
              "`sudo magma-opsec anon on` for Tor.",
              "Who can see your traffic's destination when using a single VPN?",
              ["Nobody", "Your ISP", "The VPN provider", "Only the website"], 2,
              "You move trust from your ISP to the VPN provider. Tor splits that trust across relays.",
              "sudo magma-opsec anon on"),
        ]},
}
GRAD_ROLES = [c["role"] for c in COURSES.values()]
XP_LESSON = 40
XP_COURSE = 250


def lesson_embed(cid, i, done):
    c = COURSES[cid]
    les = c["lessons"][i]
    e = embed(f"{c['emoji']} {c['name']} · Lesson {i + 1}/{len(c['lessons'])}: {les['title']}", les["body"])
    bar = "".join("🟧" if k < done else ("🔥" if k == i else "⬛") for k in range(len(c["lessons"])))
    e.add_field(name="Progress", value=bar, inline=False)
    if les.get("try"):
        e.add_field(name="Try it", value=f"`{les['try']}` — in `/try`, or in Magma Terminal", inline=False)
    return e


class LessonView(discord.ui.View):
    def __init__(self, cid, i):
        super().__init__(timeout=1800)
        self.cid, self.i = cid, i
        les = COURSES[cid]["lessons"][i]
        q = discord.ui.Button(label="Take the quiz", emoji="📝", style=discord.ButtonStyle.primary)
        q.callback = self.quiz
        self.add_item(q)
        if i > 0:
            b = discord.ui.Button(label="Previous", emoji="◀️", style=discord.ButtonStyle.secondary)
            b.callback = self.prev
            self.add_item(b)
        if les.get("try"):
            url = SITE + "try/#run=" + urllib.parse.quote(les["try"])
            self.add_item(discord.ui.Button(label="Try in the simulator", emoji="🖥️", url=url))

    async def quiz(self, inter):
        les = COURSES[self.cid]["lessons"][self.i]
        await inter.response.edit_message(content=f"**Quiz:** {les['quiz']}", embed=None, view=QuizView(self.cid, self.i))

    async def prev(self, inter):
        done = store.course_progress(inter.guild.id, inter.user.id, self.cid)
        await inter.response.edit_message(embed=lesson_embed(self.cid, self.i - 1, done),
                                          view=LessonView(self.cid, self.i - 1), content=None)


class QuizView(discord.ui.View):
    def __init__(self, cid, i):
        super().__init__(timeout=1800)
        self.cid, self.i = cid, i
        for k, opt in enumerate(COURSES[cid]["lessons"][i]["options"]):
            b = discord.ui.Button(label=opt[:80], style=discord.ButtonStyle.secondary, row=k // 2)
            b.callback = self.make_cb(k)
            self.add_item(b)

    def make_cb(self, k):
        async def cb(inter):
            c = COURSES[self.cid]
            les = c["lessons"][self.i]
            if k != les["answer"]:
                v = discord.ui.View(timeout=1800)
                again = discord.ui.Button(label="Read the lesson again", emoji="📖")
                again.callback = self.reread
                v.add_item(again)
                retry = discord.ui.Button(label="Try again", emoji="🔁", style=discord.ButtonStyle.primary)
                retry.callback = self.retry
                v.add_item(retry)
                return await inter.response.edit_message(content=f"❌ Not quite. **Quiz:** {les['quiz']}", view=v)
            before = store.course_progress(inter.guild.id, inter.user.id, self.cid)
            store.set_course_progress(inter.guild.id, inter.user.id, self.cid, max(before, self.i + 1))
            if before <= self.i:
                store.add_xp(inter.guild.id, inter.user.id, XP_LESSON, cooldown=0)
            text = f"✅ Correct! {les['why']}"
            if self.i + 1 < len(c["lessons"]):
                v = discord.ui.View(timeout=1800)
                nxt = discord.ui.Button(label="Next lesson", emoji="▶️", style=discord.ButtonStyle.success)
                nxt.callback = self.next
                v.add_item(nxt)
                return await inter.response.edit_message(content=text + f"\n+{XP_LESSON} Heat 🔥", view=v)
            await inter.response.edit_message(content=text + f"\n\n🎓 **You finished {c['name']}!** "
                                              f"+{XP_COURSE} Heat and the **{c['role']}** role.", view=None)
            if before < len(c["lessons"]):
                await graduate(inter, self.cid)
        return cb

    async def reread(self, inter):
        done = store.course_progress(inter.guild.id, inter.user.id, self.cid)
        await inter.response.edit_message(content=None, embed=lesson_embed(self.cid, self.i, done),
                                          view=LessonView(self.cid, self.i))

    async def retry(self, inter):
        les = COURSES[self.cid]["lessons"][self.i]
        await inter.response.edit_message(content=f"**Quiz:** {les['quiz']}", view=QuizView(self.cid, self.i))

    async def next(self, inter):
        done = store.course_progress(inter.guild.id, inter.user.id, self.cid)
        await inter.response.edit_message(content=None, embed=lesson_embed(self.cid, self.i + 1, done),
                                          view=LessonView(self.cid, self.i + 1))


async def graduate(inter, cid):
    c = COURSES[cid]
    store.add_xp(inter.guild.id, inter.user.id, XP_COURSE, cooldown=0)
    r = role(inter.guild, c["role"])
    if r:
        try:
            await inter.user.add_roles(r, reason=f"finished {c['name']}")
        except discord.HTTPException:
            pass
    ch = channel(inter.guild, "graduates")
    if ch:
        png = await asyncio.to_thread(cards.certificate, inter.user.display_name, c["name"], c["emoji"],
                                      datetime.date.today().strftime("%d %B %Y"))
        await ch.send(content=f"🎓 {inter.user.mention} graduated from **{c['name']}**!",
                      file=discord.File(png, "certificate.png"))


async def open_course(inter, cid, edit=False):
    done = store.course_progress(inter.guild.id, inter.user.id, cid)
    total = len(COURSES[cid]["lessons"])
    i = min(done, total - 1)
    send = inter.response.edit_message if edit else inter.response.send_message
    kwargs = {} if edit else {"ephemeral": True}
    await send(content=None if done < total else "✅ You already finished this course — review any lesson.",
               embed=lesson_embed(cid, i, done), view=LessonView(cid, i), **kwargs)


class CourseSelect(discord.ui.Select):
    def __init__(self, custom_id=None):
        opts = [discord.SelectOption(label=c["name"], value=cid, emoji=c["emoji"],
                                     description=f"{len(c['lessons'])} lessons · {c['role']}")
                for cid, c in COURSES.items()]
        super().__init__(placeholder="Choose a course…", options=opts, custom_id=custom_id)

    async def callback(self, inter):
        await open_course(inter, self.values[0])


class AcademyPanel(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(CourseSelect(custom_id="magma:academy:pick"))


def academy_embed():
    lines = [f"{c['emoji']} **{c['name']}** — {len(c['lessons'])} lessons · finish for **{c['role']}**"
             for c in COURSES.values()]
    e = embed("🎓 Magma Academy — free courses",
              "Learn at your own pace, right here. Each lesson is short, has something to try and a quiz; "
              f"pass it to unlock the next. Every lesson gives **{XP_LESSON} Heat**, every course "
              f"**{XP_COURSE} Heat**, a role and a certificate in #graduates.\n\n" + "\n".join(lines) +
              "\n\nPick a course below or use `/course`. Progress is saved. Questions? Each course has its own "
              "channel, and `/ask` can explain anything.")
    return e


def progress_embed(guild, member):
    e = embed(f"🎓 {member.display_name}'s progress")
    for cid, c in COURSES.items():
        done = store.course_progress(guild.id, member.id, cid)
        total = len(c["lessons"])
        bar = "🟧" * done + "⬛" * (total - done)
        e.add_field(name=f"{c['emoji']} {c['name']}", value=f"{bar} {done}/{total}" + (" 🎓" if done >= total else ""),
                    inline=False)
    return e
