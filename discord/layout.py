"""Blueprint of the Magma Linux Discord server, applied by the Magma bot.

The bot creates whatever is missing and never deletes anything, so running
the setup again is safe (it also fixes permissions that drifted).
"""
ORANGE = 0xFF6A00
GOLD = 0xFFB020

# name: (colour, hoisted, mentionable)
STAFF_ROLES = {
    "Magma Team": (ORANGE, True, False),
    "Moderator": (GOLD, True, True),
}
MEMBER_ROLE = "Member"
SELF_ROLES = {
    # name: (emoji, description)
    "Gamer": ("🎮", "Gaming mode, Steam, Proton, Vesper"),
    "Hacker": ("🛡️", "Cybersecurity, CTFs, OPSEC"),
    "Android & Windows": ("🤖", "Waydroid, Wine, Windows VM"),
    "Ricer": ("🎨", "Desktop customization and wallpapers"),
    "Developer": ("🛠️", "Building Magma and its apps"),
    "Release pings": ("🔔", "Get pinged on new releases"),
}

# Each channel: (name, kind, topic, mode)
#   kind: "text" | "voice" | "announcement"
#   mode: "public"   everyone can read and write (only #verify-style channels)
#         "info"     everyone can read, only staff/bots write
#         "member"   verified members read and write
#         "readonly" members read, staff/bots write
#         "staff"    staff only
CATEGORIES = [
    ("🌋 START HERE", [
        ("welcome", "text", "Welcome to Magma Linux — start here", "info"),
        ("rules", "text", "Server rules", "info"),
        ("verify", "text", "Accept the rules to unlock the server", "public"),
        ("roles", "text", "Pick your roles", "readonly"),
        ("announcements", "announcement", "News about Magma Linux", "readonly"),
        ("releases", "text", "New ISO releases (posted automatically)", "readonly"),
        ("package-updates", "text", "Updates to the signed [magma] repository (automatic)", "readonly"),
    ]),
    ("💬 COMMUNITY", [
        ("general", "text", "Talk about anything Magma", "member"),
        ("introductions", "text", "Say hi and show your setup", "member"),
        ("showcase", "text", "Screenshots, rices and wallpapers — 🔥 the best ones", "member"),
        ("hall-of-lava", "text", "Messages that got 🔥🔥🔥 from the community", "readonly"),
        ("try-magma", "text", "Try Magma Linux right here: /try opens a simulated Magma Terminal", "member"),
        ("off-topic", "text", "Everything else", "member"),
        ("español", "text", "Comunidad hispanohablante", "member"),
    ]),
    ("🛠️ SUPPORT", [
        ("install-help", "text", "Installer, partitions, boot and drivers", "member"),
        ("hardware-and-drivers", "text", "GPUs, Wi-Fi, laptops", "member"),
        ("android-and-windows", "text", "Waydroid, Wine, Proton and the Windows VM", "member"),
        ("gaming", "text", "Steam, Proton, GameMode, Vesper", "member"),
        ("help-desk", "text", "Open a private support ticket — press the button", "readonly"),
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
    ("🔊 VOICE", [
        (CREATE_ROOM := "➕ Create a room", "voice", None, "member"),
        ("Lounge", "voice", None, "member"),
        ("Gaming", "voice", None, "member"),
        ("Support", "voice", None, "member"),
    ]),
    ("🔒 STAFF", [
        ("staff-chat", "text", "Team and moderators", "staff"),
        ("mod-log", "text", "Magma Sentinel logs", "staff"),
    ]),
]

RULES = [
    "**Be kind.** No harassment, hate speech, slurs or personal attacks.",
    "**English in most channels**, Spanish welcome in #español.",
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
]
