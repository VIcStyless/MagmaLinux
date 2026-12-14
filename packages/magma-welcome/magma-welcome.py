#!/usr/bin/env python3
"""Magma Welcome — first-run hub for Magma Linux (install, modes, OPSEC, help)."""
import os
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

from PySide6.QtCore import QProcess, QSize, Qt
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QFrame, QGridLayout,
    QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMessageBox, QPlainTextEdit,
    QPushButton, QRadioButton, QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)

VERSION = "1.1.0"
DISCORD = "https://discord.gg/7Z6QDQkqsU"
WEBSITE = "https://vicstyless.github.io/MagmaLinux/"
MODES_DIR = Path("/usr/share/magma/modes")
MODES_STATE = Path("/etc/magma/modes/enabled")
BRAND = Path("/usr/share/magma/branding")
CONFIG = Path.home() / ".config/magma/welcome.conf"

ACCENT = "#ff6a00"
QSS = f"""
QWidget {{ background: #140d0b; color: #f0e6e0; font-family: Inter, 'Noto Sans', sans-serif; font-size: 10.5pt; }}
#sidebar {{ background: #1c1210; border: none; outline: 0; padding-top: 8px; }}
#sidebar::item {{ padding: 12px 18px; border-radius: 8px; margin: 2px 8px; }}
#sidebar::item:selected {{ background: {ACCENT}; color: #140d0b; font-weight: bold; }}
#sidebar::item:hover:!selected {{ background: #2a1a14; }}
QLabel#h1 {{ font-size: 24pt; font-weight: 800; }}
QLabel#h2 {{ font-size: 14pt; font-weight: 700; color: #ff9a3c; }}
QLabel#muted {{ color: #a0918a; }}
QFrame#card {{ background: #1e1411; border: 1px solid #3a2a24; border-radius: 12px; }}
QFrame#card[on="true"] {{ border: 1px solid {ACCENT}; }}
QFrame#card QLabel {{ background: transparent; }}
QPushButton {{ background: #2a1a14; border: 1px solid #4a342c; border-radius: 8px; padding: 8px 16px; }}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton#primary {{ background: {ACCENT}; color: #140d0b; font-weight: bold; border: none; }}
QPushButton#primary:hover {{ background: #ff8a32; }}
QPushButton#discord {{ background: #5865f2; color: #ffffff; font-weight: bold; border: none; padding: 10px 20px; }}
QPushButton#discord:hover {{ background: #6d78f5; }}
QPushButton#big {{ background: {ACCENT}; color: #140d0b; font-weight: 800; font-size: 13pt; padding: 14px 28px; border: none; border-radius: 10px; }}
QPlainTextEdit {{ background: #0e0807; border: 1px solid #3a2a24; border-radius: 8px; font-family: 'JetBrainsMono Nerd Font', monospace; font-size: 9.5pt; }}
QRadioButton::indicator, QCheckBox::indicator {{ width: 12px; height: 12px; border: 2px solid #6a5248; border-radius: 7px; background: #140d0b; }}
QRadioButton::indicator:checked, QCheckBox::indicator:checked {{ background: {ACCENT}; border: 2px solid #ffb020; border-radius: 6px; }}
QScrollArea {{ border: none; }}
QComboBox {{ background: #2a1a14; border: 1px solid #4a342c; border-radius: 8px; padding: 6px 10px; }}
"""


def is_live() -> bool:
    try:
        return Path("/run/archiso").exists() or "archisobasedir" in Path("/proc/cmdline").read_text()
    except OSError:
        return False


def which_terminal() -> list[str]:
    for term in (os.environ.get("TERMINAL"), "konsole", "kitty", "foot", "alacritty", "xterm"):
        if term and shutil.which(term):
            return [term, "-e"]
    return ["xterm", "-e"]


def run_in_terminal(command: str) -> None:
    """Run a (possibly sudo) command in a visible terminal so the user sees progress."""
    script = (f"printf '\\033[38;2;255;106;0m:: %s\\033[0m\\n\\n' {shlex.quote(command)}; {command}; "
              "echo; read -r -p 'Done — press Enter to close.' _")
    subprocess.Popen(which_terminal() + ["bash", "-c", script], start_new_session=True)


def open_url(url: str) -> None:
    subprocess.Popen(["xdg-open", url], start_new_session=True)


def read_mode(path: Path) -> dict:
    data = {"id": path.stem}
    for line in path.read_text().splitlines():
        if "=" in line and not line.lstrip().startswith("#"):
            k, v = line.split("=", 1)
            data[k.strip()] = v.strip()
    return data


def enabled_modes() -> set[str]:
    try:
        return set(MODES_STATE.read_text().split())
    except OSError:
        return set()


def capture(cmd: list[str]) -> str:
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=30).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def heading(text: str, name="h1") -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName(name)
    lbl.setWordWrap(True)
    return lbl


def muted(text: str) -> QLabel:
    lbl = QLabel(text)
    lbl.setObjectName("muted")
    lbl.setWordWrap(True)
    return lbl


def button(text: str, slot, primary=False, name=None) -> QPushButton:
    b = QPushButton(text)
    if primary:
        b.setObjectName("primary")
    if name:
        b.setObjectName(name)
    b.setCursor(Qt.PointingHandCursor)
    b.clicked.connect(slot)
    return b


class OutputDialog(QDialog):
    """Runs a privileged command through pkexec and shows its output live."""

    def __init__(self, parent, title: str, args: list[str]):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(680, 380)
        lay = QVBoxLayout(self)
        lay.addWidget(heading(title, "h2"))
        self.out = QPlainTextEdit(readOnly=True)
        lay.addWidget(self.out)
        self.close_btn = button("Close", self.accept, primary=True)
        self.close_btn.setEnabled(False)
        lay.addWidget(self.close_btn, alignment=Qt.AlignRight)
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(self._read)
        self.proc.finished.connect(self._done)
        self.proc.start("pkexec", args)

    def _read(self):
        text = bytes(self.proc.readAllStandardOutput()).decode(errors="replace")
        import re
        self.out.insertPlainText(re.sub(r"\x1b\[[0-9;]*m", "", text))
        self.out.ensureCursorVisible()

    def _done(self, code, _status):
        self.out.appendPlainText("\n✔ finished" if code == 0 else f"\n✘ failed (exit {code})")
        self.close_btn.setEnabled(True)


# ---------------------------------------------------------------- pages

class WelcomePage(QWidget):
    def __init__(self, win):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 30, 40, 30)
        top = QHBoxLayout()
        logo = QLabel()
        pix = QPixmap(str(BRAND / "magma-logo-512.png"))
        if not pix.isNull():
            logo.setPixmap(pix.scaled(150, 150, Qt.KeepAspectRatio, Qt.SmoothTransformation))
        top.addWidget(logo)
        txt = QVBoxLayout()
        txt.addWidget(heading("Welcome to Magma Linux"))
        txt.addWidget(muted("Arch-based, CachyOS-fast and private by default. "
                            "Pick the modes you need — daily use, cybersecurity, gaming or lite — "
                            "and switch any time."))
        top.addLayout(txt, 1)
        lay.addLayout(top)
        lay.addSpacing(20)

        if is_live():
            lay.addWidget(heading("You are running the live system", "h2"))
            lay.addWidget(muted("Nothing is saved to disk in live mode: everything you do disappears "
                                "at shutdown. When you are ready, install Magma Linux. The installer "
                                "lets you choose your desktop (Magma Desktop, KDE Plasma and/or Hyprland), your "
                                "modes and full-disk encryption."))
            lay.addSpacing(10)
            row = QHBoxLayout()
            row.addWidget(button("  Install Magma Linux", win.launch_installer, name="big"))
            row.addWidget(button("  Join our Discord", lambda: open_url(DISCORD), name="discord"))
            row.addStretch(1)
            lay.addLayout(row)
        else:
            lay.addWidget(heading("First steps", "h2"))
            grid = QGridLayout()
            steps = [
                ("Update the system", "Packages, Flatpaks and firmware.", lambda: run_in_terminal("magma-update")),
                ("Choose your modes", "Daily, Cybersecurity, Gaming, Lite.", lambda: win.go("Modes")),
                ("Privacy & security", "OPSEC level, Tor, kill switch.", lambda: win.go("Privacy")),
                ("Hardware drivers", "Detect and install GPU drivers.", lambda: run_in_terminal("sudo chwd -a")),
                ("Flatpak apps", "Enable the Flathub app store.",
                 lambda: run_in_terminal("flatpak remote-add --user --if-not-exists flathub https://dl.flathub.org/repo/flathub.flatpakrepo && echo Flathub enabled")),
                ("Magma Store", "Apps from Arch, Flathub, Android and Windows.",
                 lambda: subprocess.Popen(["magma-store"])),
                ("Android apps", "Set up Android, then double-click any .apk.",
                 lambda: run_in_terminal("magma-android setup")),
                ("Windows apps", "Wine + Proton: double-click any .exe.",
                 lambda: run_in_terminal("magma-windows setup")),
                ("Community", "Join the Magma Linux Discord for help and news.",
                 lambda: open_url(DISCORD)),
                ("Snapshots", "Back up your system with Btrfs snapshots.",
                 lambda: subprocess.Popen(["btrfs-assistant-launcher"]) if shutil.which("btrfs-assistant-launcher")
                 else run_in_terminal("sudo pacman -S --needed btrfs-assistant snapper")),
            ]
            for i, (title, desc, fn) in enumerate(steps):
                card = QFrame(objectName="card")
                card.setMinimumHeight(122)
                cl = QVBoxLayout(card)
                cl.addWidget(QLabel(f"<b>{title}</b>"))
                cl.addWidget(muted(desc))
                cl.addWidget(button("Open", fn), alignment=Qt.AlignLeft)
                grid.addWidget(card, i // 3, i % 3)
            holder = QWidget()
            holder.setLayout(grid)
            scroll = QScrollArea(widgetResizable=True)
            scroll.setWidget(holder)
            lay.addWidget(scroll, 1)
        if is_live():
            lay.addStretch(1)


class ModesPage(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        outer = QVBoxLayout(self)
        outer.setContentsMargins(40, 30, 40, 30)
        outer.addWidget(heading("Modes"))
        outer.addWidget(muted("Modes add software and tune the system for a purpose. They are additive: "
                              "you can enable several at once. Changes run in a terminal so you can see "
                              "exactly what gets installed."))
        self.grid = QGridLayout()
        outer.addSpacing(10)
        outer.addLayout(self.grid)
        outer.addStretch(1)
        self.refresh()

    def refresh(self):
        while self.grid.count():
            w = self.grid.takeAt(0).widget()
            if w:
                w.deleteLater()
        on = enabled_modes()
        modes = [read_mode(p) for p in sorted(MODES_DIR.glob("*.conf"))]
        order = {"daily": 0, "compat": 1, "cyber": 2, "gaming": 3, "winvm": 4, "lite": 5}
        modes.sort(key=lambda m: order.get(m["id"], 9))
        for i, m in enumerate(modes):
            enabled = m["id"] in on
            card = QFrame(objectName="card")
            card.setProperty("on", "true" if enabled else "false")
            cl = QVBoxLayout(card)
            title = QHBoxLayout()
            icon = QLabel()
            icon.setPixmap(QIcon.fromTheme(m.get("icon", "")).pixmap(32, 32))
            title.addWidget(icon)
            title.addWidget(QLabel(f"<b style='font-size:13pt'>{m.get('name', m['id'])}</b>"), 1)
            title.addWidget(QLabel("<span style='color:#78c85a'>● enabled</span>" if enabled else
                                   "<span style='color:#a0918a'>○ off</span>"))
            cl.addLayout(title)
            cl.addWidget(muted(m.get("description", "")))
            if is_live():
                cl.addWidget(muted("Choose modes in the installer."))
            elif enabled:
                cl.addWidget(button("Disable", lambda _=False, i=m["id"]: self.toggle(i, False)), alignment=Qt.AlignLeft)
            else:
                cl.addWidget(button("Enable", lambda _=False, i=m["id"]: self.toggle(i, True), primary=True),
                             alignment=Qt.AlignLeft)
            self.grid.addWidget(card, i // 2, i % 2)

    def toggle(self, mode, enable):
        verb = "enable" if enable else "disable"
        run_in_terminal(f"sudo magma-mode {verb} {mode}")
        QMessageBox.information(self, "Magma modes",
                                f"A terminal is running “magma-mode {verb} {mode}”.\n"
                                "Come back to this page when it finishes.")

    def showEvent(self, e):
        self.refresh()
        super().showEvent(e)


class PrivacyPage(QWidget):
    LEVELS = [
        ("standard", "Standard", "Kernel & network hardening, random Wi-Fi MAC, encrypted DNS when available, firewall."),
        ("strict", "Strict (recommended)", "Adds memory zeroing, random wired MAC, encrypted DNS required, no TCP timestamps."),
        ("paranoid", "Paranoid", "Adds SMT off, kernel lockdown, RAM-only logs, Bluetooth off. Some features stop working."),
    ]

    def __init__(self, win):
        super().__init__()
        self.win = win
        area = QScrollArea(widgetResizable=True)
        inner = QWidget()
        area.setWidget(inner)
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.addWidget(area)
        lay = QVBoxLayout(inner)
        lay.setContentsMargins(40, 30, 40, 30)
        lay.addWidget(heading("Privacy & Security"))
        lay.addWidget(muted("Magma OPSEC. Everything here is also available from the terminal with "
                            "magma-opsec (try: magma-opsec status)."))

        lay.addWidget(heading("Hardening level", "h2"))
        self.group = QButtonGroup(self)
        current = capture(["magma-opsec", "level"]) or "standard"
        for key, name, desc in self.LEVELS:
            rb = QRadioButton(name)
            rb.setProperty("level", key)
            rb.setChecked(key == current)
            self.group.addButton(rb)
            lay.addWidget(rb)
            d = muted(desc)
            d.setContentsMargins(26, 0, 0, 6)
            lay.addWidget(d)
        lay.addWidget(button("Apply level", self.apply_level, primary=True), alignment=Qt.AlignLeft)

        lay.addWidget(heading("Network anonymity", "h2"))
        row = QHBoxLayout()
        row.addWidget(button("Anonymous mode ON (Tor)", lambda: self.priv("Anonymous mode", ["magma-opsec", "anon", "on"])))
        row.addWidget(button("Anonymous mode OFF", lambda: self.priv("Anonymous mode", ["magma-opsec", "anon", "off"])))
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(muted("Routes every connection of the whole system through Tor and blocks everything "
                            "else (UDP, IPv6, direct connections). For browsing, Tor Browser is still the "
                            "safest choice."))
        row = QHBoxLayout()
        row.addWidget(button("VPN kill switch ON", lambda: self.priv("Kill switch", ["magma-opsec", "killswitch", "on", "--allow-lan"])))
        row.addWidget(button("Kill switch OFF", lambda: self.priv("Kill switch", ["magma-opsec", "killswitch", "off"])))
        row.addStretch(1)
        lay.addLayout(row)
        lay.addWidget(muted("Connect your VPN first, then turn the kill switch on: if the VPN drops, "
                            "nothing leaks. It stays armed across reboots until you turn it off."))

        lay.addWidget(heading("Encrypted DNS provider", "h2"))
        row = QHBoxLayout()
        self.dns = QComboBox()
        self.dns.addItems(["quad9", "mullvad", "cloudflare", "isp"])
        self.dns.setCurrentText(capture(["magma-opsec", "dns"]) or "quad9")
        row.addWidget(self.dns)
        row.addWidget(button("Apply DNS", lambda: self.priv("DNS", ["magma-opsec", "dns", self.dns.currentText()])))
        row.addStretch(1)
        lay.addLayout(row)

        lay.addWidget(heading("Status", "h2"))
        self.status = QPlainTextEdit(readOnly=True)
        self.status.setMinimumHeight(220)
        lay.addWidget(self.status)
        lay.addWidget(button("Refresh status", self.refresh), alignment=Qt.AlignLeft)
        lay.addStretch(1)

    def apply_level(self):
        b = self.group.checkedButton()
        if b:
            self.priv("OPSEC level", ["magma-opsec", "level", b.property("level")])

    def priv(self, title, args):
        OutputDialog(self, title, args).exec()
        self.refresh()

    def refresh(self):
        import re
        self.status.setPlainText(re.sub(r"\x1b\[[0-9;]*m", "", capture(["magma-opsec", "status"])))

    def showEvent(self, e):
        self.refresh()
        super().showEvent(e)


class DesktopPage(QWidget):
    def __init__(self, win):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 30, 40, 30)
        lay.addWidget(heading("Desktops"))
        lay.addWidget(muted("Pick your desktop on the login screen (session menu in the bottom-left corner)."))
        for title, desc in [
            ("Magma Desktop", "Magma's own desktop: our own compositor (magma-wm) with Magma title bars, "
                              "9 workspaces and one-key tiling (SUPER+T), plus the magma-shell top bar, dock and "
                              "launcher. Tap SUPER for apps, SUPER+F1 shows every shortcut."),
            ("KDE Plasma", "A complete, familiar desktop: taskbar, start menu, settings app. "
                           "Best for daily use and gaming."),
            ("Hyprland (Magma preset)", "Stock Hyprland with Magma's preset: waybar, rofi, kitty and Magma "
                                        "colours. Keyboard-driven tiling."),
        ]:
            card = QFrame(objectName="card")
            cl = QVBoxLayout(card)
            cl.addWidget(QLabel(f"<b style='font-size:13pt'>{title}</b>"))
            cl.addWidget(muted(desc))
            lay.addWidget(card)
        row = QHBoxLayout()
        row.addWidget(button("Reset Magma Desktop shortcuts",
                             lambda: run_in_terminal("cp -i /etc/xdg/magma-wm/config ~/.config/magma-wm/config "
                                                     "&& magmactl reload")))
        row.addWidget(button("Reset Hyprland to the Magma preset",
                             lambda: run_in_terminal("magma-hypr-setup")))
        row.addStretch(1)
        lay.addLayout(row)
        lay.addStretch(1)


class AboutPage(QWidget):
    def __init__(self, win):
        super().__init__()
        lay = QVBoxLayout(self)
        lay.setContentsMargins(40, 30, 40, 30)
        lay.addWidget(heading("About Magma Linux"))
        lay.addWidget(muted(f"Magma Welcome {VERSION}"))
        lay.addWidget(QLabel(
            "<p>Magma Linux is a rolling-release distribution built on <b>Arch Linux</b>, "
            "using <b>CachyOS</b> optimized kernels and packages.</p>"
            "<p><b>Useful commands</b><br>"
            "<code>magma-mode list</code> — modes<br>"
            "<code>magma-opsec status</code> — privacy & security overview<br>"
            "<code>magma-opsec anon on</code> — route everything through Tor<br>"
            "<code>magma-mode blackarch</code> — add 2,800+ security tools<br>"
            "<code>fastfetch</code> — system summary</p>"
            "<p>Help: the Arch Wiki (wiki.archlinux.org) covers almost everything.</p>"))
        links = QHBoxLayout()
        links.addWidget(button("Discord", lambda: open_url(DISCORD), name="discord"))
        links.addWidget(button("Website", lambda: open_url(WEBSITE)))
        links.addWidget(button("Source code", lambda: open_url("https://github.com/VIcStyless/MagmaLinux")))
        links.addStretch(1)
        lay.addLayout(links)
        info = QPlainTextEdit(readOnly=True)
        import re
        info.setPlainText(re.sub(r"\x1b\[[0-9;?]*[a-zA-Z]", "", capture(["fastfetch", "--logo", "none", "--pipe"])))
        lay.addWidget(info, 1)


# ---------------------------------------------------------------- window

class Welcome(QWidget):
    PAGES = [("Welcome", "go-home", WelcomePage), ("Modes", "view-list-icons", ModesPage),
             ("Privacy", "security-high", PrivacyPage), ("Desktops", "preferences-desktop", DesktopPage),
             ("About", "help-about", AboutPage)]

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Welcome to Magma Linux")
        self.setWindowIcon(QIcon.fromTheme("magma-logo", QIcon(str(BRAND / "magma-logo-512.png"))))
        self.resize(1040, 680)
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QVBoxLayout()
        side.setContentsMargins(0, 0, 0, 0)
        brand = QLabel()
        pix = QPixmap(str(BRAND / "magma-wordmark.png"))
        if not pix.isNull():
            brand.setPixmap(pix.scaledToWidth(190, Qt.SmoothTransformation))
        brand.setContentsMargins(16, 18, 16, 10)
        brand.setStyleSheet("background:#1c1210")
        side.addWidget(brand)
        self.nav = QListWidget(objectName="sidebar")
        self.nav.setFixedWidth(222)
        self.nav.setIconSize(QSize(20, 20))
        side.addWidget(self.nav, 1)
        self.startup = QCheckBox("Show at startup")
        self.startup.setChecked(not self._autostart_disabled())
        self.startup.toggled.connect(self._set_autostart)
        self.startup.setStyleSheet("background:#1c1210; padding: 12px 18px;")
        side.addWidget(self.startup)
        root.addLayout(side)

        self.stack = QStackedWidget()
        for name, icon, cls in self.PAGES:
            QListWidgetItem(QIcon.fromTheme(icon), name, self.nav)
            self.stack.addWidget(cls(self))
        root.addWidget(self.stack, 1)
        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)

    def go(self, name):
        for i, (n, _, _) in enumerate(self.PAGES):
            if n == name:
                self.nav.setCurrentRow(i)

    def launch_installer(self):
        subprocess.Popen(["magma-install"], start_new_session=True)

    @staticmethod
    def _autostart_disabled() -> bool:
        return CONFIG.exists() and "autostart=false" in CONFIG.read_text()

    @staticmethod
    def _set_autostart(on: bool):
        CONFIG.parent.mkdir(parents=True, exist_ok=True)
        CONFIG.write_text(f"autostart={'true' if on else 'false'}\n")


def main():
    if "--autostart" in sys.argv and Welcome._autostart_disabled() and not is_live():
        return 0
    app = QApplication(sys.argv)
    app.setApplicationName("magma-welcome")
    app.setDesktopFileName("magma-welcome")
    app.setStyleSheet(QSS)
    w = Welcome()
    w.show()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
