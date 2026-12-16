<p align="center"><img src="docs/assets/magma-logo-anim.gif" width="140" alt="Magma Linux"></p>

<h1 align="center">Magma Linux</h1>

<p align="center"><b>Arch at its core. CachyOS speed in every package. Privacy switched on from the very first boot.</b><br>
<a href="https://vicstyless.github.io/MagmaLinux/">Website</a> · <a href="https://github.com/VIcStyless/MagmaLinux/releases/latest">Download</a> · <a href="https://vicstyless.github.io/MagmaLinux/#trailer">Trailer</a> · <a href="https://discord.gg/7Z6QDQkqsU">Discord</a> · <a href="https://www.tiktok.com/@magma.linux">TikTok</a></p>

![Magma Desktop](docs/assets/screens/magma-desktop.png)

Magma Linux is an Arch-based distribution that mixes the speed of CachyOS, the
friendliness of Linux Mint and the security toolkit of Kali — with its own
desktop, terminal and app store, privacy on by default, native Android and
Windows apps and a Windows VM with GPU passthrough.

## Highlights

| | |
|---|---|
| **Base** | Arch Linux + CachyOS kernel and x86-64-v3/v4 optimized repos (auto-detected), rolling release |
| **Magma Desktop** | our own desktop: **magma-wm**, Magma's own Wayland compositor (C, wlroots; not a fork) with Magma title bars, 9 workspaces, one-key tiling, session lock and a JSON IPC (`magmactl`), plus **magma-shell** (top bar, dock, launcher, wallpaper, clipboard history). Also: KDE Plasma (Magma Dark) and **Hyprland (Magma preset)** |
| **Magma Terminal** | our own terminal (GTK + VTE): tabs, drop-down mode, search, OPSEC badge |
| **Magma Store** | Arch/CachyOS, Flathub, Android (F-Droid) and Windows apps in one place |
| **Modes** (`magma-mode`) | Daily Use, Android & Windows apps, Cybersecurity, Gaming, Windows VM, Lite — additive, switchable any time |
| **OPSEC** (`magma-opsec`) | DNS-over-TLS, random MAC, firewall, AppArmor, hardened kernel, no core dumps, root locked, Tor anonymous mode, VPN kill switch, 3 levels |
| **Android** (`magma-android`) | Waydroid on the CachyOS kernel's binder; double-click an `.apk` |
| **Windows** (`magma-windows`) | Wine Staging + Proton (umu); double-click an `.exe` |
| **Windows VM** (`magma-winvm`) | Windows 10 LTSC unattended, de-bloated install in QEMU/KVM, VFIO GPU passthrough helper |
| **Magma AI** (optional) | not installed by default: `sudo pacman -S magma-ai`. Terminal AI agent — offline with Ollama, or Groq/Gemini free tiers; asks before every command or file change |
| **Vesper** | the Vesper Minecraft launcher, preinstalled with GameMode and tuned JVM flags |
| **Installer** | Calamares: desktop, modes, bootloader (Limine/GRUB/systemd-boot), LUKS2 encryption, Btrfs snapshots |
| **Updates** | GPG-signed `[magma]` repo on GitHub Pages + mirror on Fly.io |
| **Branding** | original pixel-art magma block logo, 6 wallpapers |

## Commands

```sh
magma-mode list                         # modes
sudo magma-mode enable cyber            # Kali-style toolkit
sudo magma-mode blackarch               # + 2,800 BlackArch tools
magma-opsec status                      # privacy & security overview
sudo magma-opsec level strict           # standard | strict | paranoid
sudo magma-opsec anon on                # whole system through Tor
sudo magma-opsec killswitch on          # block traffic outside the VPN
magma-android setup && magma-android install app.apk
magma-windows run setup.exe             # or: magma-windows proton game.exe
magma-winvm check                       # GPU / IOMMU report
magma-winvm create --iso Win10-LTSC.iso # unattended Windows VM
magma-update                            # packages + Flatpaks + firmware
magma-wallpaper wallpaper-MagmaVolcano.png
sudo pacman -S magma-ai && magma-ai     # optional AI agent (setup on first run)
```

## Repository layout

```
archiso/       live ISO profile (archiso, rootless build)
branding/      logo, wallpapers, slides (generate.py, pixel.py)
packages/      PKGBUILDs: magma-{base,branding,opsec,modes,compat,desktop,terminal,store,
               welcome,installer,winvm,hyprland,keyring,wm,ai}, vesper-launcher
cloud/         magma-cloud server (Fly.io): store catalog, repo mirror, opt-in stats
discord/       Discord bots: Magma (builds the server, releases, /download /status /store)
               and Magma Sentinel (verification, anti-spam/raid/scam, mod log) — setup.sh
docs/          website (GitHub Pages) + signed pacman repo + store catalog
scripts/       build, test and release helpers
```

## Building

Requirements: an Arch-based host with the CachyOS repositories, ~35 GB free disk.

```sh
./build.sh                         # packages + ISO -> out/magma-linux-YYYY.MM.DD-x86_64.iso (no root)
./scripts/test-vbox.sh --fresh     # boot it in VirtualBox
./scripts/vbox-install-test.sh vm  # unattended end-to-end install test
python3 scripts/make-trailer.py    # render the trailer
./scripts/deploy-cloud.sh          # deploy magma-cloud to Fly.io
```

Packages are signed with the Magma key (kept outside the repository, see
`scripts/build-packages.sh`). `archiso/pinned-packages` pins `kpmcore` for the
live image until CachyOS rebuilds `cachyos-calamares`.

## Status

Tested end to end in VirtualBox (UEFI): live session, installer, Magma Desktop,
Plasma, Store, Terminal, Vesper, OPSEC (Tor mode verified with
check.torproject.org, kill switch), signed updates through the Fly mirror,
Waydroid container and Wine. Not yet tested: GPU passthrough on real hardware,
a full Windows VM installation, BIOS boot, LUKS installs, Gaming/Cybersecurity
modes on real hardware.

## Legal

Magma Linux is an independent project, not affiliated with Arch Linux, CachyOS,
Kali Linux, Linux Mint, Microsoft or Mojang. Windows is never distributed; the
Windows VM tooling installs your own licensed copy. Licensed GPL-3.0-or-later;
artwork CC-BY-SA-4.0.
