#!/usr/bin/env python3
"""Magma Store — install apps from Arch/CachyOS, Flathub, F-Droid (Android) and Windows.

The curated catalog comes from the Magma cloud (magma-linux.fly.dev), then the
GitHub Pages mirror, then the copy bundled with the package — so the store
works offline too. No telemetry: anonymous install counts are opt-in.
"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import urllib.request
from pathlib import Path

from PySide6.QtCore import QObject, QProcess, QSize, Qt, QTimer, Signal
from PySide6.QtGui import QIcon, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit,
    QListWidget, QListWidgetItem, QPlainTextEdit, QPushButton, QScrollArea, QVBoxLayout, QWidget,
)

VERSION = "1.0.0"
SOURCES = [
    "https://magma-linux.fly.dev/api/catalog",
    "https://vicstyless.github.io/MagmaLinux/store/catalog.json",
]
STATS_URL = "https://magma-linux.fly.dev/api/stats/install"
POPULAR_URL = "https://magma-linux.fly.dev/api/popular"
BUNDLED = Path("/usr/share/magma/store/catalog.json")
CACHE = Path.home() / ".cache/magma-store"
CONFIG = Path.home() / ".config/magma/store.json"
ACCENT = "#ff6a00"
BADGES = {"pacman": ("Magma · Arch · CachyOS", "#5a96e6"), "flatpak": ("Flathub", "#78c85a"),
          "android": ("Android", "#a4c639"), "windows": ("Windows", "#00a4ef")}

QSS = f"""
QWidget {{ background: #140d0b; color: #f0e6e0; font-family: Inter, 'Noto Sans', sans-serif; font-size: 10.5pt; }}
#side {{ background: #1c1210; border: none; outline: 0; padding-top: 6px; }}
#side::item {{ padding: 9px 16px; border-radius: 8px; margin: 1px 8px; }}
#side::item:selected {{ background: {ACCENT}; color: #140d0b; font-weight: bold; }}
#side::item:hover:!selected {{ background: #2a1a14; }}
QLineEdit {{ background: #1e1411; border: 1px solid #3a2a24; border-radius: 10px; padding: 8px 14px; font-size: 11pt; }}
QLineEdit:focus {{ border-color: {ACCENT}; }}
QFrame#card {{ background: #1e1411; border: 1px solid #3a2a24; border-radius: 14px; }}
QFrame#card:hover {{ border-color: {ACCENT}; }}
QFrame#card QLabel {{ background: transparent; }}
QLabel#h1 {{ font-size: 20pt; font-weight: 800; }}
QLabel#name {{ font-size: 11.5pt; font-weight: 700; }}
QLabel#muted {{ color: #a8968e; }}
QPushButton {{ background: #2a1a14; border: 1px solid #4a342c; border-radius: 8px; padding: 6px 14px; }}
QPushButton:hover {{ border-color: {ACCENT}; }}
QPushButton#primary {{ background: {ACCENT}; color: #140d0b; font-weight: bold; border: none; }}
QPushButton#danger {{ color: #ff8a7a; }}
QPlainTextEdit {{ background: #0e0807; border: 1px solid #3a2a24; border-radius: 8px; font-family: monospace; }}
QScrollArea {{ border: none; }}
QCheckBox::indicator {{ width: 12px; height: 12px; border: 2px solid #6a5248; border-radius: 3px; }}
QCheckBox::indicator:checked {{ background: {ACCENT}; }}
"""


def config():
    try:
        return json.loads(CONFIG.read_text())
    except (OSError, ValueError):
        return {}


def save_config(cfg):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    CONFIG.write_text(json.dumps(cfg, indent=1))


def fetch(url, timeout=6):
    req = urllib.request.Request(url, headers={"User-Agent": f"magma-store/{VERSION}"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def load_catalog():
    CACHE.mkdir(parents=True, exist_ok=True)
    for url in SOURCES:
        try:
            data = json.loads(fetch(url))
            (CACHE / "catalog.json").write_text(json.dumps(data))
            return data, url
        except Exception:  # noqa: BLE001 — offline or server asleep: try the next source
            continue
    for p in (CACHE / "catalog.json", BUNDLED, Path(__file__).with_name("catalog.json")):
        if p.exists():
            return json.loads(p.read_text()), str(p)
    return {"categories": [], "apps": []}, "none"


def run(cmd, timeout=20):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout
    except (OSError, subprocess.TimeoutExpired):
        return ""


class State(QObject):
    """What is installed right now, per source."""
    changed = Signal()

    def __init__(self):
        super().__init__()
        self.pacman, self.flatpak, self.android = set(), set(), set()

    def refresh(self):
        def work():
            self.pacman = set(run(["pacman", "-Qq"]).split())
            if shutil.which("flatpak"):
                self.flatpak = set(run(["flatpak", "list", "--app", "--columns=application"]).split())
            if shutil.which("waydroid") and os.path.exists("/var/lib/waydroid/waydroid.cfg"):
                self.android = set(re.findall(r"packageName: (\S+)", run(["waydroid", "app", "list"], 8)))
            self.changed.emit()
        threading.Thread(target=work, daemon=True).start()

    def installed(self, app):
        t, i = app["source"]["type"], app["source"]["id"]
        return (t == "pacman" and i in self.pacman) or (t == "flatpak" and i in self.flatpak) or \
               (t == "android" and i in self.android)


def install_command(app, remove=False):
    """Return (argv, needs_terminal_title) for installing or removing an app."""
    t, i = app["source"]["type"], app["source"]["id"]
    if t == "pacman":
        return ["pkexec", "pacman", "-Rns" if remove else "-S", "--noconfirm", *([] if remove else ["--needed"]), i]
    if t == "flatpak":
        if remove:
            return ["flatpak", "uninstall", "-y", "--noninteractive", i]
        return ["sh", "-c", "flatpak remote-add --user --if-not-exists flathub "
                "https://dl.flathub.org/repo/flathub.flatpakrepo && "
                f"flatpak install --user -y --noninteractive flathub {i}"]
    if t == "android":
        if remove:
            return ["magma-android", "remove", i]
        return [sys.executable, os.path.abspath(__file__), "--fdroid-install", i]
    return None


def fdroid_install(pkg):
    """Download the current F-Droid build of `pkg` and install it into Waydroid."""
    meta = json.loads(fetch(f"https://f-droid.org/api/v1/packages/{pkg}", 15))
    code = meta["suggestedVersionCode"]
    url = f"https://f-droid.org/repo/{pkg}_{code}.apk"
    print(f"downloading {url}", flush=True)
    dest = Path(tempfile.gettempdir()) / f"{pkg}_{code}.apk"
    dest.write_bytes(fetch(url, 120))
    print("installing into Android (Waydroid)...", flush=True)
    return subprocess.call(["magma-android", "install", str(dest)])


class RunDialog(QDialog):
    def __init__(self, parent, title, argv, done):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.resize(640, 360)
        lay = QVBoxLayout(self)
        head = QLabel(title)
        head.setObjectName("name")
        lay.addWidget(head)
        self.out = QPlainTextEdit(readOnly=True)
        lay.addWidget(self.out)
        self.btn = QPushButton("Close")
        self.btn.setObjectName("primary")
        self.btn.setEnabled(False)
        self.btn.clicked.connect(self.accept)
        lay.addWidget(self.btn, alignment=Qt.AlignRight)
        self.done_cb = done
        self.proc = QProcess(self)
        self.proc.setProcessChannelMode(QProcess.MergedChannels)
        self.proc.readyReadStandardOutput.connect(
            lambda: self.out.insertPlainText(bytes(self.proc.readAllStandardOutput()).decode(errors="replace")))
        self.proc.finished.connect(self.finished_)
        self.proc.start(argv[0], argv[1:])

    def finished_(self, code, _status):
        self.out.appendPlainText("\n✔ done" if code == 0 else f"\n✘ failed (exit {code})")
        self.btn.setEnabled(True)
        self.done_cb(code == 0)


def app_icon(name, size=48):
    for candidate in (name, name.split(".")[-1].lower(), "application-x-executable", "applications-other"):
        icon = QIcon.fromTheme(candidate)
        if not icon.isNull():
            return icon.pixmap(size, size)
    return QIcon.fromTheme("magma-store", QIcon("/usr/share/icons/hicolor/scalable/apps/magma-store.svg")).pixmap(size, size)


class Card(QFrame):
    def __init__(self, store, app):
        super().__init__(objectName="card")
        self.store, self.app = store, app
        self.setFixedHeight(150)
        lay = QVBoxLayout(self)
        top = QHBoxLayout()
        icon = QLabel()
        icon.setPixmap(app_icon(app["icon"]))
        top.addWidget(icon)
        names = QVBoxLayout()
        name = QLabel(app["name"])
        name.setObjectName("name")
        names.addWidget(name)
        label, colour = BADGES.get(app["source"]["type"], ("?", "#888"))
        badge = QLabel(f"<span style='color:{colour}'>●</span> {label}")
        badge.setObjectName("muted")
        names.addWidget(badge)
        top.addLayout(names, 1)
        lay.addLayout(top)
        summary = QLabel(app["summary"])
        summary.setWordWrap(True)
        summary.setObjectName("muted")
        lay.addWidget(summary, 1)
        row = QHBoxLayout()
        row.addStretch(1)
        if store.state.installed(app):
            rm = QPushButton("Remove")
            rm.setObjectName("danger")
            rm.clicked.connect(lambda: store.act(app, remove=True))
            row.addWidget(rm)
            if app["source"]["type"] == "android":
                op = QPushButton("Open")
                op.clicked.connect(lambda: subprocess.Popen(["magma-android", "launch", app["source"]["id"]]))
                row.addWidget(op)
        else:
            inst = QPushButton("Install")
            inst.setObjectName("primary")
            inst.clicked.connect(lambda: store.act(app))
            row.addWidget(inst)
        lay.addLayout(row)


class Store(QWidget):
    PAGES = ["Featured", "Popular", "Installed", "Updates"]

    def __init__(self):
        super().__init__()
        self.setWindowTitle("Magma Store")
        self.setWindowIcon(QIcon.fromTheme("magma-store"))
        self.resize(1180, 760)
        self.catalog, self.source = load_catalog()
        self.popular = []
        self.state = State()
        self.state.changed.connect(lambda: QTimer.singleShot(0, self.render))
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        side = QVBoxLayout()
        brand = QLabel("  Magma Store")
        brand.setStyleSheet(f"background:#1c1210; font-size:15pt; font-weight:800; color:{ACCENT}; padding:18px 10px;")
        side.addWidget(brand)
        self.nav = QListWidget(objectName="side")
        self.nav.setFixedWidth(210)
        for p in self.PAGES + self.catalog.get("categories", []):
            QListWidgetItem(p, self.nav)
        self.nav.currentRowChanged.connect(lambda *_: self.render())
        side.addWidget(self.nav, 1)
        self.share = QCheckBox("Share anonymous install counts")
        self.share.setChecked(bool(config().get("share_stats")))
        self.share.setToolTip("Off by default. Sends only the app id — no IP log, no user id.")
        self.share.toggled.connect(lambda v: save_config({**config(), "share_stats": v}))
        self.share.setStyleSheet("background:#1c1210; padding:10px 14px; color:#a8968e;")
        side.addWidget(self.share)
        root.addLayout(side)

        main = QVBoxLayout()
        main.setContentsMargins(26, 20, 26, 12)
        head = QHBoxLayout()
        self.title = QLabel(objectName="h1")
        head.addWidget(self.title, 1)
        self.search = QLineEdit(placeholderText="Search apps — or any Arch / Flathub package")
        self.search.setFixedWidth(420)
        self.search.returnPressed.connect(self.render)
        self.search.textChanged.connect(lambda t: self.render() if not t else None)
        head.addWidget(self.search)
        main.addLayout(head)
        self.info = QLabel(objectName="muted")
        main.addWidget(self.info)
        self.scroll = QScrollArea(widgetResizable=True)
        main.addWidget(self.scroll, 1)
        foot = QHBoxLayout()
        exe = QPushButton("Run a Windows .exe…")
        exe.clicked.connect(self.run_exe)
        apk = QPushButton("Install an Android .apk…")
        apk.clicked.connect(self.install_apk)
        foot.addWidget(exe)
        foot.addWidget(apk)
        foot.addStretch(1)
        self.src = QLabel(objectName="muted")
        foot.addWidget(self.src)
        main.addLayout(foot)
        root.addLayout(main, 1)

        self.src.setText(f"catalog: {self.source.replace('https://', '')}")
        self.nav.setCurrentRow(0)
        self.state.refresh()
        threading.Thread(target=self.load_popular, daemon=True).start()

    def load_popular(self):
        try:
            self.popular = json.loads(fetch(POPULAR_URL)).get("apps", [])
        except Exception:  # noqa: BLE001
            self.popular = []

    # ---------------------------------------------------------- rendering
    def page(self):
        item = self.nav.currentItem()
        return item.text() if item else "Featured"

    def apps_for(self, page):
        apps = self.catalog.get("apps", [])
        q = self.search.text().strip().lower()
        if q:
            return [a for a in apps if q in (a["name"] + " " + a["summary"] + " " + a["category"]).lower()]
        if page == "Featured":
            return [a for a in apps if a.get("featured")]
        if page == "Popular":
            order = {aid: i for i, aid in enumerate(self.popular)}
            ranked = sorted((a for a in apps if a["id"] in order), key=lambda a: order[a["id"]])
            return ranked or [a for a in apps if a.get("featured")]
        if page == "Installed":
            return [a for a in apps if self.state.installed(a)]
        return [a for a in apps if a["category"] == page]

    def render(self):
        page = self.page()
        q = self.search.text().strip()
        self.title.setText(f"Results for “{q}”" if q else page)
        holder = QWidget()
        grid = QGridLayout(holder)
        grid.setSpacing(14)
        if page == "Updates" and not q:
            self.render_updates(grid)
        else:
            apps = self.apps_for(page)
            self.info.setText(f"{len(apps)} apps" + ("  ·  press Enter to also search Arch and Flathub" if q else ""))
            for n, app in enumerate(apps):
                grid.addWidget(Card(self, app), n // 3, n % 3)
            if q and self.sender() is self.search:
                self.extra_search(grid, q, len(apps))
        grid.setRowStretch(grid.rowCount(), 1)
        self.scroll.setWidget(holder)

    def extra_search(self, grid, q, start):
        """Search the whole Arch/CachyOS repos and Flathub, beyond the curated catalog."""
        found = []
        out = run(["pacman", "-Ss", q], 10)
        for m in re.finditer(r"^(\S+)/(\S+) (\S+).*\n\s+(.*)$", out, re.M):
            found.append({"id": m.group(2), "name": m.group(2), "category": "Search", "icon": m.group(2),
                          "summary": m.group(4)[:140], "source": {"type": "pacman", "id": m.group(2)}})
        if shutil.which("flatpak"):
            for line in run(["flatpak", "search", "--columns=name,description,application", q], 15).splitlines():
                parts = line.split("\t")
                if len(parts) == 3:
                    found.append({"id": parts[2], "name": parts[0], "category": "Search", "icon": parts[2],
                                  "summary": parts[1][:140], "source": {"type": "flatpak", "id": parts[2]}})
        known = {a["source"]["id"] for a in self.catalog.get("apps", [])}
        found = [f for f in found if f["source"]["id"] not in known][:30]
        for n, app in enumerate(found, start):
            grid.addWidget(Card(self, app), n // 3, n % 3)
        self.info.setText(f"{start} catalog apps + {len(found)} more from Arch and Flathub")

    def render_updates(self, grid):
        out = run(["checkupdates"], 40) if shutil.which("checkupdates") else ""
        pkgs = [l for l in out.splitlines() if l.strip()]
        self.info.setText(f"{len(pkgs)} package updates available" if pkgs else "Everything is up to date")
        box = QFrame(objectName="card")
        lay = QVBoxLayout(box)
        txt = QPlainTextEdit(readOnly=True)
        txt.setPlainText("\n".join(pkgs) or "No updates. Magma, Arch and CachyOS packages are current.")
        lay.addWidget(txt)
        btn = QPushButton("Update everything (packages, Flatpaks, firmware)")
        btn.setObjectName("primary")
        btn.clicked.connect(lambda: subprocess.Popen(["magma-terminal", "-e", "bash -c 'magma-update; read -p Done'"]))
        lay.addWidget(btn, alignment=Qt.AlignLeft)
        box.setFixedHeight(420)
        grid.addWidget(box, 0, 0, 1, 3)

    # ---------------------------------------------------------- actions
    def act(self, app, remove=False):
        if app["source"]["type"] == "android" and not shutil.which("waydroid"):
            return self.notice("Android apps need the “Android & Windows apps” mode:\n  sudo magma-mode enable compat")
        argv = install_command(app, remove)
        if not argv:
            return
        verb = "Removing" if remove else "Installing"
        RunDialog(self, f"{verb} {app['name']}", argv, lambda ok: self.after(app, ok, remove)).exec()

    def after(self, app, ok, removed):
        if ok and not removed and config().get("share_stats"):
            def send():
                try:
                    req = urllib.request.Request(STATS_URL, data=json.dumps({"app": app["id"]}).encode(),
                                                 headers={"Content-Type": "application/json"}, method="POST")
                    urllib.request.urlopen(req, timeout=5)
                except Exception:  # noqa: BLE001
                    pass
            threading.Thread(target=send, daemon=True).start()
        self.state.refresh()

    def notice(self, text):
        d = QDialog(self)
        d.setWindowTitle("Magma Store")
        lay = QVBoxLayout(d)
        lay.addWidget(QLabel(text))
        b = QPushButton("OK", objectName="primary")
        b.clicked.connect(d.accept)
        lay.addWidget(b, alignment=Qt.AlignRight)
        d.exec()

    def pick(self, title, pattern):
        from PySide6.QtWidgets import QFileDialog
        f, _ = QFileDialog.getOpenFileName(self, title, str(Path.home() / "Downloads"), pattern)
        return f

    def run_exe(self):
        f = self.pick("Windows program", "Windows programs (*.exe *.msi)")
        if f:
            subprocess.Popen(["magma-windows", "run", f])

    def install_apk(self):
        f = self.pick("Android app", "Android apps (*.apk)")
        if f:
            RunDialog(self, "Installing Android app", ["magma-android", "install", f], lambda ok: self.state.refresh()).exec()


def main():
    if len(sys.argv) == 3 and sys.argv[1] == "--fdroid-install":
        sys.exit(fdroid_install(sys.argv[2]))
    app = QApplication(sys.argv)
    app.setApplicationName("Magma Store")
    app.setDesktopFileName("org.magmalinux.Store")
    app.setStyleSheet(QSS)
    w = Store()
    w.show()
    shot = os.environ.get("MAGMA_SCREENSHOT")
    if shot:
        QTimer.singleShot(int(os.environ.get("MAGMA_SCREENSHOT_DELAY", "2500")),
                          lambda: (w.grab().save(shot), app.quit()))
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
