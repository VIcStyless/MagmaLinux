"""Blueprint of the Magma Linux Discord server, applied by the Magma bot.

The bot creates whatever is missing and never deletes anything, so running
the setup again is safe (it also fixes permissions and names that drifted).
Channels are looked up by their plain name ("general"); the emoji prefix
("💬・general") is only decoration, see canonical().
"""
import re

ORANGE = 0xFF6A00
GOLD = 0xFFB020

# name: (colour, hoisted, mentionable) — highest first
STAFF_ROLES = {
    "👑 Owner": (0xFFD24A, True, False),
    "👑 Co-Owner": (0xFFC23A, True, False),
    "🛠️ Admin": (0xFF3B3B, True, False),
    "Magma Team": (ORANGE, True, False),
    "Moderator": (GOLD, True, True),
    "🎧 Helper": (0x5FD35F, True, True),
}
ADMIN_ROLES = {"👑 Owner", "👑 Co-Owner", "🛠️ Admin", "Magma Team"}       # get the Administrator permission
MOD_ROLES = {"Moderator", "🎧 Helper"}                      # pinged on tickets
MEMBER_ROLE = "Member"
# Discord user IDs that always get the Co-Owner role
CO_OWNERS = {1193259840676560896}
SELF_ROLES = {
    # name: (emoji, description)
    "Gamer": ("🎮", "Gaming mode, Steam, Proton, Vesper"),
    "Hacker": ("🛡️", "Cybersecurity, CTFs, OPSEC"),
    "Android & Windows": ("🤖", "Waydroid, Wine, Windows VM"),
    "Ricer": ("🎨", "Desktop customization and wallpapers"),
    "Developer": ("🛠️", "Building Magma and its apps"),
    "Release pings": ("🔔", "Get pinged on new releases"),
    "Game night": ("🕹️", "Get pinged for trivia and game events"),
}
# language roles unlock the matching channel in 🌍 INTERNATIONAL
LANGUAGES = {
    "🇬🇧 English": ("english", "English chat"),
    "🇪🇸 Español": ("español", "Comunidad hispanohablante"),
    "🇫🇷 Français": ("français", "Communauté francophone"),
    "🇩🇪 Deutsch": ("deutsch", "Deutschsprachige Community"),
    "🇧🇷 Português": ("português", "Comunidade lusófona"),
    "🇮🇹 Italiano": ("italiano", "Comunità italiana"),
}

# Each channel: (name, kind, topic, mode)
#   kind: "text" | "voice" | "announcement"
#   mode: "public"   everyone can read and write (only #verify-style channels)
#         "info"     everyone can read, only staff/bots write
#         "member"   verified members read and write
#         "readonly" members read, staff/bots write
#         "staff"    staff only
#         "lang:<role>" members with that language role
CREATE_ROOM = "Create a room"
CATEGORIES = [
    ("🌋 START HERE", [
        ("welcome", "text", "Welcome to Magma Linux — start here", "info"),
        ("rules", "text", "Server rules", "info"),
        ("verify", "text", "Accept the rules to unlock the server", "public"),
        ("roles", "text", "Pick your roles and languages", "readonly"),
        ("announcements", "announcement", "News about Magma Linux", "readonly"),
        ("releases", "text", "New ISO releases (posted automatically)", "readonly"),
        ("package-updates", "text", "Updates to the signed [magma] repository (automatic)", "readonly"),
    ]),
    ("💬 COMMUNITY", [
        ("general", "text", "Talk about anything Magma", "member"),
        ("introductions", "text", "Say hi and show your setup", "member"),
        ("showcase", "text", "Screenshots, rices and wallpapers — 🔥 the best ones", "member"),
        ("memes", "text", "Linux memes (keep them kind)", "member"),
        ("off-topic", "text", "Everything else", "member"),
        ("hall-of-lava", "text", "Messages that got 🔥🔥🔥 from the community", "readonly"),
        ("try-magma", "text", "Try Magma Linux right here: /try opens a simulated Magma Terminal", "member"),
    ]),
    ("🌍 INTERNATIONAL", [(ch, "text", topic, f"lang:{role}") for role, (ch, topic) in LANGUAGES.items()]),
    ("🤖 MAGMA AI", [
        ("ask-ai", "text", "Ask Magma AI anything — just type your question here, or use /ask anywhere", "member"),
    ]),
    ("🎓 ACADEMY", [
        ("academy", "text", "Free interactive courses — pick one below", "readonly"),
        ("linux-course", "text", "Linux Basics — questions and help", "member"),
        ("cybersecurity-course", "text", "Ethical Cybersecurity — questions and help", "member"),
        ("programming-course", "text", "Programming with Python — questions and help", "member"),
        ("ai-course", "text", "AI Fundamentals — questions and help", "member"),
        ("networking-course", "text", "Networking Essentials — questions and help", "member"),
        ("graduates", "text", "Certificates of everyone who finished a course 🎓", "readonly"),
    ]),
    ("🎮 GAMES", [
        ("games", "text", "Trivia, Commandle, daily CTF, type races — /trivia /commandle /ctf /typerace", "member"),
        ("counting", "text", "Count up one by one. Same person twice or a wrong number resets it!", "member"),
    ]),
    ("🛠️ SUPPORT", [
        ("install-help", "text", "Installer, partitions, boot and drivers", "member"),
        ("hardware-and-drivers", "text", "GPUs, Wi-Fi, laptops", "member"),
        ("android-and-windows", "text", "Waydroid, Wine, Proton and the Windows VM", "member"),
        ("gaming", "text", "Steam, Proton, GameMode, Vesper", "member"),
        ("help-desk", "text", "Open a private ticket — support, reports, partnerships", "readonly"),
        ("apply-for-staff", "text", "Want to help run Magma? Apply here", "readonly"),
        ("faq", "text", "Answers to common questions — try /faq", "readonly"),
    ]),
    ("🛡️ SECURITY", [
        ("opsec-privacy", "text", "magma-opsec, Tor, VPNs, privacy", "member"),
        ("cybersecurity", "text", "Legal & ethical security only: your own systems, CTFs, authorised tests", "member"),
        ("ctf", "text", "Capture-the-flag teams and writeups", "member"),
    ]),
    ("🧪 DEVELOPMENT", [
        ("magma-dev", "text", "Building Magma Linux — github.com/VIcStyless/MagmaLinux", "member"),
        ("bug-reports", "text", "Found a bug? Version, hardware and steps please", "member"),
        ("feature-requests", "text", "Ideas for Magma", "member"),
    ]),
    ("⛏️ VESPER", [
        ("vesper-minecraft", "text", "The Vesper Minecraft launcher", "member"),
    ]),
    ("🎧 MAGMA FM", [
        ("music", "text", "Music & podcasts: /radio /podcast /play — join a room below first", "member"),
        ("Radio", "voice", None, "member"),
        ("Podcasts", "voice", None, "member"),
    ]),
    ("🔊 VOICE", [
        (CREATE_ROOM, "voice", None, "member"),
        ("Lounge", "voice", None, "member"),
        ("Gaming", "voice", None, "member"),
        ("Support", "voice", None, "member"),
    ]),
    ("🔒 STAFF", [
        ("staff-chat", "text", "Team and moderators", "staff"),
        ("applications", "text", "Staff applications — accept or reject", "staff"),
        ("mod-log", "text", "Magma Sentinel logs", "staff"),
    ]),
]

# decoration shown in front of each channel name
EMOJI = {
    "welcome": "👋", "rules": "📜", "verify": "✅", "roles": "🎭", "announcements": "📢", "releases": "🚀",
    "package-updates": "📦", "general": "💬", "introductions": "🙋", "showcase": "📸", "memes": "😂",
    "off-topic": "🎲", "hall-of-lava": "🏆", "try-magma": "🖥️", "english": "🇬🇧", "español": "🇪🇸",
    "français": "🇫🇷", "deutsch": "🇩🇪", "português": "🇧🇷", "italiano": "🇮🇹", "ask-ai": "🤖",
    "academy": "🎓", "linux-course": "🐧", "cybersecurity-course": "🛡️", "programming-course": "🐍",
    "ai-course": "🧠", "networking-course": "🌐", "graduates": "📜", "games": "🎮", "counting": "🔢",
    "install-help": "💿", "hardware-and-drivers": "🔧", "android-and-windows": "🤖", "gaming": "🕹️",
    "help-desk": "🎫", "apply-for-staff": "📝", "faq": "❓", "opsec-privacy": "🕵️", "cybersecurity": "🛡️",
    "ctf": "🚩", "magma-dev": "🧪", "bug-reports": "🐞", "feature-requests": "💡", "vesper-minecraft": "⛏️",
    "music": "🎧", "Radio": "📻", "Podcasts": "🎙️", CREATE_ROOM: "➕", "Lounge": "🛋️", "Gaming": "🎮",
    "Support": "🆘", "staff-chat": "💼", "applications": "📥", "mod-log": "📋",
}


def display(name, kind):
    e = EMOJI.get(name)
    if not e:
        return name
    return f"{e} {name}" if kind == "voice" else f"{e}・{name}"


def canonical(name):
    """'💬・general' -> 'general', '➕ Create a room' -> 'Create a room'."""
    if "・" in name:
        return name.split("・", 1)[1]
    return re.sub(r"^[^\w]+\s+", "", name)


RULES = [
    "**Be kind.** No harassment, hate speech, slurs or personal attacks.",
    "**English in most channels**; other languages in 🌍 INTERNATIONAL (pick yours in #roles).",
    "**Stay legal and ethical.** Security talk is about your own systems, CTFs and authorised tests only. "
    "No malware, no doxxing, no attacks on others.",
    "**No piracy.** No cracked software, keys or paid content.",
    "**No spam or self-promotion** without asking the team. Invite links are removed automatically.",
    "**Use the right channel** and give details when asking for help (hardware, what you did, what happened).",
    "**Protect yourself.** Never share passwords, tokens or personal data. Staff will never DM you first for them.",
    "**Discord's Terms of Service and Community Guidelines apply.**",
]

FAQ = {
    "download": ("Where do I download Magma?",
                 "From **GitHub Releases** — get both `.part-aa` and `.part-ab` and join them:\n"
                 "```cat magma-linux-*.iso.part-* > magma-linux.iso```\nOr run `/download`."),
    "requirements": ("System requirements",
                     "x86-64 CPU, 4 GB RAM (8 GB recommended), 25 GB disk, internet during installation."),
    "usb": ("How do I make a USB stick?",
            "Ventoy, balenaEtcher, Rufus (DD mode) or `sudo dd if=magma-linux.iso of=/dev/sdX bs=4M status=progress`."),
    "nvidia": ("NVIDIA GPUs",
               "The installer detects GPUs with CachyOS `chwd` and installs the right driver. "
               "After installing you can re-run it with `sudo chwd -a`."),
    "android": ("Android apps",
                "`magma-android setup` once (add `--gapps` for Google Play), then double-click any `.apk` "
                "or install F-Droid apps from Magma Store."),
    "windows": ("Windows apps",
                "Double-click an `.exe` (Wine) or use `magma-windows proton game.exe`. "
                "For a full Windows: `magma-winvm` (bring your own ISO and licence)."),
    "tor": ("Route everything through Tor",
            "`sudo magma-opsec anon on` — UDP and IPv6 are blocked while it is on. "
            "Check with `magma-opsec anon status`. Tor Browser is still best for browsing."),
    "update": ("How do I update?", "`magma-update` (packages, Flatpaks and firmware) or the Update button in Magma Store."),
    "modes": ("Switch modes", "`magma-mode list`, then `sudo magma-mode enable gaming` (or cyber, lite, compat, winvm, daily)."),
    "vesper": ("Vesper and Microsoft sign-in",
               "Vesper comes preinstalled. Sign in with your Microsoft account under Accounts; "
               "offline play needs a licensed account."),
}

# Live statistics shown as locked voice channels at the top of the server
STATS_CATEGORY = "📊 MAGMA LIVE"

# Heat levels: chatting earns Heat (XP); these roles are handed out automatically
LEVEL_ROLES = {
    5: ("🔥 Ember", 0xFF8A32),
    10: ("🌋 Lava", 0xFF6A00),
    20: ("🪨 Obsidian", 0x9B6BFF),
    35: ("☄️ Volcano", 0xFF3B3B),
}

# words in a support ticket -> FAQ entries to suggest straight away
FAQ_KEYWORDS = {
    "download": ["download", "iso", "part-aa", "part-ab", "join the parts"],
    "requirements": ["requirement", "ram", "how much disk", "minimum"],
    "usb": ["usb", "ventoy", "etcher", "rufus", "flash", "bootable"],
    "nvidia": ["nvidia", "gpu", "driver", "geforce", "black screen", "chwd"],
    "android": ["android", "waydroid", "apk", "play store", "gapps"],
    "windows": ["windows", "wine", ".exe", "proton", "winvm", "exe"],
    "tor": ["tor", "anonymous", "anon", "onion"],
    "update": ["update", "upgrade", "pacman -syu", "outdated"],
    "modes": ["mode", "gaming", "cyber", "lite", "kali"],
    "vesper": ["vesper", "minecraft", "microsoft login", "launcher"],
}

TIPS = [
    "`magma-opsec status` shows your whole privacy setup at a glance — firewall, DNS, MAC, Tor and kill switch.",
    "Going somewhere sketchy? `sudo magma-opsec anon on` routes *everything* through Tor and blocks leaks.",
    "Every `magma-update` takes a Btrfs snapshot first. Broke something? Pick an older snapshot in the boot menu.",
    "Double-click any `.apk` to install it in Android (after `magma-android setup` once).",
    "Windows game? `magma-windows proton game.exe` runs it with Proton and GameMode.",
    "Press **Super + Space** in Magma Desktop to open the launcher; type to search apps.",
    "`sudo magma-mode enable gaming` adds Steam, Lutris, Heroic, MangoHud and GameMode in one go.",
    "Magma Store installs Arch, Flathub, Android and Windows apps from one place.",
    "`magma-winvm check` tells you if your PC can give a GPU straight to a Windows VM.",
    "On a VPN? `sudo magma-opsec killswitch on` — if the VPN drops, nothing leaks.",
    "The paranoid level disables SMT, locks down the kernel and keeps logs in RAM only: `sudo magma-opsec level paranoid`.",
    "Want BlackArch's 2800+ tools on top of the cyber mode? `sudo magma-mode blackarch`.",
    "Wi-Fi gets a new random MAC on every connection. Need one right now? `sudo magma-opsec mac new`.",
    "Change the wallpaper with `magma-wallpaper <file>` — six originals ship in /usr/share/backgrounds/magma.",
    "Vesper comes with GameMode and tuned Java flags for Minecraft — just sign in and play.",
    "Try Magma without installing anything: /try here, or the simulator on the website.",
    "The hostname is always `magma` on purpose: it never leaks your name to the network.",
    "`fastfetch` in Magma Terminal shows the lava block logo. Show off your setup in #showcase!",
    "Old laptop? `sudo magma-mode enable lite` turns off effects and indexing.",
    "Magma's repo is GPG-signed and mirrored on Fly.io — updates keep working if GitHub is down.",
    "Learn something new: the 🎓 ACADEMY has free Linux, security, Python, AI and networking courses.",
    "Stuck? `/ask` gets you an answer from Magma AI in seconds.",
]
