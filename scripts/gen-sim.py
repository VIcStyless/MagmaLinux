#!/usr/bin/env python3
"""Generate docs/try/commands.json — the shared script of the Magma simulator.

The simulator (website and Discord bot) is a *simulation*, not an emulator:
it replays outputs modelled on a real Magma Linux install, with a little
state (Tor, kill switch, OPSEC level, modes, installed apps) so commands
react to each other. Outputs use ANSI colours; placeholders in {braces} are
filled by the engine:

  {level} {modes} {summary} {dns} {mac} {anon} {ks} {mark:<mode>} {arg} {user}
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "branding"))
import pixel  # noqa: E402

O, Y, G, R, D, B, N = "\x1b[38;2;255;106;0m", "\x1b[38;2;255;176;32m", "\x1b[32m", "\x1b[31m", "\x1b[2m", "\x1b[1m", "\x1b[0m"

logo = pixel.ansi(0).rstrip("\n").split("\n")
info = [
    f"{O}{{user}}{N}@{O}magma{N}",
    "------------",
    f"{O}OS{N}        Magma Linux x86_64",
    f"{O}Kernel{N}    Linux 7.3.8-1-cachyos",
    f"{O}Modes{N}     {{modes}}",
    f"{O}OPSEC{N}     {{summary}}",
    f"{O}Uptime{N}    12 mins",
    f"{O}Packages{N}  1119 (pacman), 4 (flatpak)",
    f"{O}Shell{N}     zsh 5.9.2",
    f"{O}DE{N}        Magma Desktop (Hyprland 0.57.2)",
    f"{O}Terminal{N}  Magma Terminal",
    f"{O}CPU{N}       AMD Ryzen 7 7800X3D (16) @ 5.05 GHz",
    f"{O}GPU{N}       AMD Radeon RX 7800 XT",
    f"{O}Memory{N}    3.21 GiB / 31.24 GiB (10%)",
    f"{O}Disk{N}      48.12 GiB / 930 GiB (5%) - btrfs",
]
fastfetch = []
for i in range(max(len(logo), len(info))):
    left = logo[i] if i < len(logo) else " " * 16
    right = info[i] if i < len(info) else ""
    fastfetch.append(f"{left}    {right}")
fastfetch = "\n".join(fastfetch)

status = f"""{O}{B}Magma OPSEC{N}  level: {B}{{level}}{N}

  Firewall               {G}●{N} on — incoming denied
  Encrypted DNS          {{dns}}
  MAC address            {{mac}}
  Anonymous (Tor)        {{anon}}
  VPN kill switch        {{ks}}
  AppArmor               {G}●{N} enabled
  Kernel hardening       {G}●{N} 10/10 boot parameters active
  Core dumps             {G}●{N} disabled
  Hostname               magma  {D}(not sent over DHCP){N}"""

modes = f"""{O}{B}Magma modes{N}
  {{mark:daily}} daily    Daily Use          {D}Everything for everyday work, like Linux Mint{N}
  {{mark:compat}} compat   Android & Windows  {D}Run Android and Windows apps natively{N}
  {{mark:cyber}} cyber    Cybersecurity      {D}Penetration testing & forensics toolkit, like Kali{N}
  {{mark:gaming}} gaming   Gaming             {D}Steam, Proton and CachyOS gaming tweaks{N}
  {{mark:winvm}} winvm    Windows VM         {D}Windows 10 LTSC in QEMU/KVM with GPU passthrough{N}
  {{mark:lite}} lite     Lite               {D}Lightweight and fast for older hardware{N}"""

mode_pkgs = {
    "daily": "libreoffice-fresh thunderbird vlc gimp keepassxc signal-desktop",
    "compat": "waydroid wine-staging wine-mono winetricks umu-launcher",
    "cyber": "nmap metasploit wireshark-qt sqlmap hashcat aircrack-ng ghidra john hydra",
    "gaming": "steam lutris heroic-games-launcher gamescope mangohud gamemode",
    "winvm": "qemu-desktop libvirt virt-install virt-manager edk2-ovmf",
    "lite": "btop",
}

help_text = f"""{O}{B}Magma simulator{N} — try these:
  {O}fastfetch{N}                        system summary
  {O}magma-opsec status{N}               privacy & security overview
  {O}sudo magma-opsec anon on{N}         route the whole system through Tor (and {O}off{N})
  {O}sudo magma-opsec killswitch on{N}   VPN kill switch (and {O}off{N})
  {O}sudo magma-opsec level paranoid{N}  standard | strict | paranoid
  {O}magma-mode list{N}                  modes
  {O}sudo magma-mode enable cyber{N}     daily | compat | cyber | gaming | winvm | lite
  {O}magma-android setup{N}              Android apps (Waydroid)
  {O}magma-windows run setup.exe{N}      Windows apps (Wine)
  {O}magma-winvm check{N}                Windows VM / GPU passthrough report
  {O}magma-update{N}                     update everything
  {O}sudo pacman -S <package>{N}         install a package
  {O}nmap -sV scanme.nmap.org{N}         (cyber mode) authorised scan target
  also: ls, uname -a, whoami, date, echo, cat /etc/os-release, clear, history
{D}This is a simulation: nothing runs. Outputs are modelled on a real Magma install.{N}"""

C = {
    "help": {"out": help_text},
    "fastfetch": {"out": fastfetch, "discord_out": "\n".join(info)},
    "neofetch": {"alias": "fastfetch"},
    "magma-opsec": {"alias": "magma-opsec status"},
    "magma-opsec status": {"out": status},
    "magma-opsec summary": {"out": "{summary}"},
    "magma-opsec anon status": {"out": "anonymous mode: {anon}"},
    "sudo magma-opsec anon on": {
        "set": {"anon": True},
        "out": f"{O}::{N} starting Tor...\n{D}Bootstrapped 25% (loading_status): Loading networkstatus consensus\n"
               f"Bootstrapped 75% (enough_dirinfo): Loaded enough directory info to build circuits\n"
               f"Bootstrapped 100% (done): Done{N}\n"
               f"{O}::{N} {G}anonymous mode ON{N} — all TCP and DNS now goes through Tor; UDP/IPv6 blocked\n"
               f"   tip: restart your browser so no old connections survive",
        "delay": 1800},
    "sudo magma-opsec anon off": {"set": {"anon": False}, "out": f"{O}::{N} anonymous mode {B}OFF{N}"},
    "curl https://check.torproject.org/api/ip": {
        "out": '{"IsTor":false,"IP":"203.0.113.42"}',
        "when": [{"if": {"anon": True}, "out": '{"IsTor":true,"IP":"185.220.101.47"}'}]},
    "sudo magma-opsec killswitch on": {
        "set": {"ks": True},
        "out": f"{O}::{N} {G}kill switch ON{N} — only VPN interfaces can reach the internet\n   allowed VPN endpoints: 198.51.100.7:51820"},
    "sudo magma-opsec killswitch off": {"set": {"ks": False}, "out": f"{O}::{N} kill switch {B}OFF{N}"},
    "sudo magma-opsec level {arg}": {
        "args": ["standard", "strict", "paranoid"],
        "set": {"level": "{arg}"},
        "out": f"{O}::{N} OPSEC level set to {B}{{arg}}{N}\n   kernel parameter changes take effect after a reboot"},
    "sudo magma-opsec dns {arg}": {
        "args": ["quad9", "mullvad", "cloudflare"],
        "out": f"{O}::{N} DNS provider: {{arg}}"},
    "sudo magma-opsec mac new": {"out": f"{O}::{N} reconnecting 'Wired connection 1' with a new MAC\n"
                                        f"   new MAC: 7e:3a:91:c4:0b:5f"},
    "magma-mode": {"alias": "magma-mode list"},
    "magma-mode list": {"out": modes},
    "magma-mode current": {"out": "{modes}"},
    "sudo magma-mode enable {arg}": {
        "args": list(mode_pkgs),
        "add_mode": "{arg}",
        "out": f"{O}::{N} enabling {B}{{arg}}{N}\n:: Synchronizing package databases...\n"
               f" magma          2.1 KiB\n cachyos-v3   384.6 KiB\n core         117.2 KiB\n extra          8.1 MiB\n"
               f":: Packages to install: {{pkgs}}\n{D}(downloading and installing…){N}\n"
               f"{O}::{N} {G}{{arg}} enabled{N}",
        "delay": 2200},
    "sudo magma-mode disable {arg}": {
        "args": list(mode_pkgs),
        "remove_mode": "{arg}",
        "out": f"{O}::{N} {{arg}} disabled"},
    "sudo magma-mode blackarch": {"out": f"This adds the third-party BlackArch repository (https://blackarch.org) to pacman.\n"
                                        f"{O}::{N} {G}BlackArch enabled.{N} Examples:\n   sudo pacman -S ffuf nuclei feroxbuster seclists"},
    "magma-android setup": {
        "requires_mode": "compat",
        "out": f"{O}::{N} preparing Android (VANILLA) — this downloads about 1 GB\n"
               f"[Downloading] 100.00% 812.4 MB/812.4 MB  system.img\n[Downloading] 100.00% 196.3 MB/196.3 MB  vendor.img\n"
               f"{O}::{N} {B}Android is ready.{N} Open it from the menu (Android) or run: magma-android show",
        "delay": 2000},
    "magma-android install app.apk": {"requires_mode": "compat",
                                      "out": f"{O}::{N} installing app.apk\nSuccess"},
    "magma-windows run setup.exe": {
        "requires_mode": "compat",
        "out": f"{O}::{N} creating Wine prefix ~/.local/share/magma/wine/default\n"
               f"wine: configuration in L\"/home/{{user}}/.local/share/magma/wine/default\" has been updated.\n"
               f"{D}(the Windows installer window opens on your desktop){N}"},
    "magma-winvm check": {
        "out": f"""{B}Magma Windows VM — host check{N}

  CPU virtualization (AMD-V):  {G}yes{N}
  KVM available:                {G}yes{N}
  IOMMU enabled:                {G}yes{N}  (31 groups)
  libvirt:                      {G}yes{N}

{B}Graphics cards{N}
  0000:0c:00.0  [1002:164e]  AMD Raphael [Radeon Graphics]
      IOMMU group 19: cleanly isolated ✔
  0000:03:00.0  [1002:747e]  AMD Navi 32 [Radeon RX 7800 XT]
      IOMMU group 14: cleanly isolated ✔

Two GPUs found: keep 0000:0c:00.0 (drives your screen) for Magma, give 0000:03:00.0 to Windows:
   sudo magma-winvm passthrough 0000:03:00.0"""},
    "magma-update": {
        "out": f"\n{O}::{N} {B}System packages (Arch + CachyOS + Magma){N}\n"
               f"   a Btrfs snapshot is taken automatically before the update\n"
               f":: Synchronizing package databases...\n:: Starting full system upgrade...\n"
               f"{D}Packages (6) linux-cachyos-7.3.9-1  mesa-26.3.2-1  magma-store-1.0.1-1 ...{N}\n"
               f"\n{O}::{N} {B}Flatpak apps{N}\nNothing to do.\n\n{O}::{N} {B}Firmware{N}\n   no firmware updates\n\n"
               f"{O}::{N} {B}Magma Linux is up to date.{N}",
        "delay": 2000},
    "sudo pacman -Syu": {"alias": "magma-update"},
    "sudo pacman -S {arg}": {
        "install": "{arg}",
        "out": f"resolving dependencies...\nlooking for conflicting packages...\n\nPackages (1) {{arg}}\n\n"
               f":: Proceed with installation? [Y/n] y\n(1/1) checking keys in keyring\n(1/1) checking package integrity\n"
               f"(1/1) installing {{arg}}",
        "delay": 1200},
    "nmap -sV scanme.nmap.org": {
        "requires_mode": "cyber",
        "out": "Starting Nmap 7.993 ( https://nmap.org )\nNmap scan report for scanme.nmap.org (45.33.32.156)\n"
               "PORT      STATE SERVICE    VERSION\n22/tcp    open  ssh        OpenSSH 6.6.1p1 Ubuntu\n"
               "80/tcp    open  http       Apache httpd 2.4.7 ((Ubuntu))\n9929/tcp  open  nping-echo Nping echo\n"
               "Nmap done: 1 IP address (1 host up) scanned in 9.81 seconds",
        "delay": 1800},
    "whoami": {"out": "{user}"},
    "uname -a": {"out": "Linux magma 7.3.8-1-cachyos #1 SMP PREEMPT_DYNAMIC x86_64 GNU/Linux"},
    "ls": {"out": f"{O}Desktop{N}  {O}Documents{N}  {O}Downloads{N}  {O}Music{N}  {O}Pictures{N}  {O}Videos{N}  setup.exe  app.apk"},
    "cat /etc/os-release": {"out": 'NAME="Magma Linux"\nPRETTY_NAME="Magma Linux"\nID=magma\nID_LIKE="arch"\n'
                                   'BUILD_ID=rolling\nANSI_COLOR="38;2;255;106;0"\nLOGO=magma-logo'},
    "magma-wallpaper": {"out": "wallpaper-MagmaEmbers.png\nwallpaper-MagmaLavaFlow.png\nwallpaper-MagmaPixelField.png\n"
                               "wallpaper-MagmaVolcano.png\nwallpaper-magma-minimal.png\nwallpaper-magma.png"},
}

data = {
    "version": 1,
    "notice": "Simulation, not emulation: outputs are modelled on a real Magma Linux install. Nothing is executed.",
    "state": {"anon": False, "ks": False, "level": "strict", "modes": ["daily", "compat"], "installed": []},
    "mode_pkgs": mode_pkgs,
    "texts": {
        "on": f"{G}●{N}", "off": "off",
        "anon_on": f"{G}●{N} on — all traffic through Tor", "anon_off": f"off  {D}(magma-opsec anon on){N}",
        "ks_on": f"{G}●{N} on", "ks_off": f"off  {D}(magma-opsec killswitch on){N}",
        "dns_required": f"{G}●{N} DNS-over-TLS required (quad9)",
        "dns_opportunistic": f"{Y}●{N} DNS-over-TLS when available (quad9)",
        "mac_random": f"{G}●{N} random on every connection", "mac_wifi": f"{G}●{N} random Wi-Fi, per-boot wired",
        "mode_on": f"{G}● enabled{N}", "mode_off": f"{D}○ off    {N}",
        "unknown": f"zsh: command not found: {{cmd}}\n{D}type {O}help{D} to see what the simulator knows{N}",
        "needs_mode": f"{R}{{cmd0}}: not installed{N} — enable the mode first: {O}sudo magma-mode enable {{mode}}{N}",
        "bad_arg": f"{R}unknown value '{{arg}}'{N} — try: {{choices}}",
    },
    "commands": C,
}
out = ROOT / "docs/try/commands.json"
out.parent.mkdir(parents=True, exist_ok=True)
for out in (out, ROOT / "discord/sim_commands.json"):
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1))
    print("wrote", out, len(C), "commands")
