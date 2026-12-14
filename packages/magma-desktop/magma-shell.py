#!/usr/bin/env python3
"""magma-shell — the Magma Desktop shell: top bar, dock, app launcher, wallpaper.

Magma Desktop runs on magma-wm, Magma's own compositor; the shell talks to it
over its IPC socket ($MAGMA_WM_SOCK) and redraws as soon as something changes.
It also works on Hyprland (through hyprctl) and on any other layer-shell
compositor (without workspaces and window list).

    magma-shell              top bar + dock + wallpaper (started by magma-wm)
    magma-shell launcher     full-screen app launcher (tap SUPER)
    magma-shell power        power menu
    magma-shell keys         keyboard shortcut cheat-sheet (SUPER+F1)
    magma-shell clipboard    clipboard history (SUPER+V)
"""
import json
import os
import shutil
import signal
import socket
import subprocess
import sys
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, GdkPixbuf, Gio, GLib, Gtk, GtkLayerShell, Pango  # noqa: E402

CONFIG_DIR = os.path.expanduser("~/.config/magma-desktop")
CONFIG = os.path.join(CONFIG_DIR, "shell.json")
WALLPAPER_FILE = os.path.join(CONFIG_DIR, "wallpaper")
DEFAULT_WALLPAPER = "/usr/share/backgrounds/magma/wallpaper-MagmaEmbers.png"
DEFAULT_PINNED = ["librewolf.desktop", "org.kde.dolphin.desktop", "org.magmalinux.Terminal.desktop",
                  "org.magmalinux.Store.desktop", "Vesper.desktop", "magma-welcome.desktop"]
RUNTIME = os.environ.get("XDG_RUNTIME_DIR", "/tmp")

CSS = b"""
* { font-family: Inter, "Noto Sans", sans-serif; font-size: 10.5pt; color: #f0e6e0; }
.bar { background: rgba(18, 12, 10, 0.86); border-bottom: 1px solid rgba(255, 106, 0, 0.35); }
.bar button { background: transparent; border: none; box-shadow: none; padding: 2px 8px; border-radius: 8px; min-height: 0; }
.bar button:hover { background: rgba(255, 106, 0, 0.18); }
.logo { padding: 0 6px; }
.ws { min-width: 22px; color: #a8968e; font-weight: bold; }
.ws.active { background: linear-gradient(90deg, #ff6a00, #ffb020); color: #140d0b; }
.ws.occupied { color: #f0e6e0; }
.layout { color: #ffb020; font-weight: bold; }
.title { color: #d8cbc4; }
.clock { font-weight: bold; color: #ffb020; }
.chip { background: rgba(255, 106, 0, 0.10); border-radius: 8px; padding: 1px 10px; margin: 4px 3px; }
.chip.tor { background: #ff6a00; color: #140d0b; font-weight: bold; }
.chip.warn { background: #ed4034; color: #fff; }
.power { color: #ed4034; }

window.floating { background: transparent; }
.dock { background: rgba(18, 12, 10, 0.82); border: 1px solid rgba(255, 106, 0, 0.35); border-radius: 18px; padding: 6px 8px; }
.dock button { background: transparent; border: none; box-shadow: none; padding: 6px; border-radius: 12px; }
.dock button:hover { background: rgba(255, 106, 0, 0.20); }
.dot { background: #ff6a00; border-radius: 3px; min-height: 4px; min-width: 4px; margin-top: 2px; }
.dot.focused { min-width: 14px; background: #ffb020; }
.dot.off { background: transparent; }

.launcher { background: rgba(10, 7, 6, 0.93); }
.launcher entry { background: #1c1210; border: 1px solid #ff6a00; border-radius: 14px; padding: 10px 16px; font-size: 14pt; min-width: 560px; caret-color: #ff9a3c; }
.launcher .app { background: transparent; border: none; box-shadow: none; border-radius: 16px; padding: 12px; }
.launcher .app:hover, .launcher .app.selected { background: rgba(255, 106, 0, 0.22); }
.launcher .name { font-size: 10pt; }
.launcher .hint { color: #a8968e; }
.power-menu, .keys { background: rgba(10, 7, 6, 0.93); }
.power-menu button { background: #1c1210; border: 1px solid #3a2a24; border-radius: 18px; padding: 22px 30px; margin: 10px; }
.power-menu button:hover { border-color: #ff6a00; background: #2a1a14; }
.power-menu .big { font-size: 26pt; }
.keys .head { font-size: 18pt; font-weight: bold; color: #ff8a32; }
.keys .combo { font-family: "JetBrainsMono Nerd Font", monospace; color: #ffb020; font-weight: bold; }
"""


def sh(*cmd, timeout=2):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


# ------------------------------------------------------------------ compositor backends

class MagmaWM:
    """magma-wm over its IPC socket: one connection for commands, one subscribed for events."""
    name = "magma-wm"

    def __init__(self, path):
        self.path = path
        self.listeners = []
        self.state = {"workspace": 1, "windows": [], "occupied": [], "tiling": False}
        self._sub = None
        self._buf = b""
        self._connect_events()

    def _connect_events(self):
        try:
            s = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            s.connect(self.path)
            s.sendall(b"subscribe\n")
            s.setblocking(False)
            self._sub = s
            GLib.io_add_watch(s.fileno(), GLib.PRIORITY_DEFAULT, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, self._on_event)
        except OSError as e:
            print("magma-shell: can't subscribe to magma-wm:", e, file=sys.stderr)
            GLib.timeout_add_seconds(2, self._retry)

    def _retry(self):
        self._connect_events()
        return False

    def _on_event(self, _fd, cond):
        if cond & (GLib.IO_HUP | GLib.IO_ERR):
            self._sub.close()
            GLib.timeout_add_seconds(2, self._retry)
            return False
        try:
            data = self._sub.recv(65536)
        except BlockingIOError:
            return True
        if not data:
            self._sub.close()
            GLib.timeout_add_seconds(2, self._retry)
            return False
        self._buf += data
        *lines, self._buf = self._buf.split(b"\n")
        for line in lines[-1:]:          # only the newest state matters
            try:
                self.state = json.loads(line)
            except json.JSONDecodeError:
                continue
            for cb in self.listeners:
                cb()
        return True

    def cmd(self, line):
        try:
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.settimeout(2)
                s.connect(self.path)
                s.sendall(line.encode() + b"\n")
                return json.loads(s.makefile().readline() or "{}")
        except (OSError, json.JSONDecodeError):
            return {}

    def windows(self):
        return [{"id": w["id"], "app_id": w["app_id"], "title": w["title"], "focused": w["focused"],
                 "workspace": w["workspace"], "minimized": w["minimized"]} for w in self.state.get("windows", [])]

    def workspaces(self):
        return self.state.get("workspace", 1), set(self.state.get("occupied", []))

    def active_title(self):
        return next((w["title"] for w in self.state.get("windows", []) if w.get("focused")), "")

    def tiling(self):
        return self.state.get("tiling", False)

    def toggle_tiling(self):
        self.cmd("toggle-tiling")

    def goto(self, n):
        self.cmd(f"workspace {n}")

    def activate(self, wid):
        self.cmd(f"toggle {wid}")

    def logout(self):
        self.cmd("exit")


class Hyprland:
    name = "hyprland"

    def __init__(self):
        self.listeners = []
        GLib.timeout_add(800, self._poll)

    def _poll(self):
        for cb in self.listeners:
            cb()
        return True

    @staticmethod
    def _j(what):
        out = sh("hyprctl", "-j", what)
        try:
            return json.loads(out) if out else None
        except json.JSONDecodeError:
            return None

    @staticmethod
    def _dispatch(lua, legacy):
        r = subprocess.run(["hyprctl", "dispatch", lua], capture_output=True, text=True)
        if r.returncode != 0 or "error" in (r.stdout + r.stderr).lower():
            subprocess.run(["hyprctl", "dispatch", *legacy.split(" ", 1)], capture_output=True)

    def windows(self):
        active = (self._j("activewindow") or {}).get("address")
        return [{"id": c["address"], "app_id": c.get("class") or "", "title": c.get("title") or "",
                 "focused": c["address"] == active, "workspace": c.get("workspace", {}).get("id", 1),
                 "minimized": False} for c in self._j("clients") or []]

    def workspaces(self):
        wss = self._j("workspaces") or []
        active = (self._j("activeworkspace") or {}).get("id", 1)
        return active, {w["id"] for w in wss if w.get("windows", 0) > 0}

    def active_title(self):
        return (self._j("activewindow") or {}).get("title", "") or ""

    def tiling(self):
        return True

    def toggle_tiling(self):
        pass

    def goto(self, n):
        self._dispatch(f"hl.dsp.focus({{ workspace = {n} }})", f"workspace {n}")

    def activate(self, wid):
        self._dispatch(f'hl.dsp.focus({{ window = "address:{wid}" }})', f"focuswindow address:{wid}")

    def logout(self):
        self._dispatch("hl.dsp.exit()", "exit")


class NoWM:
    name = "none"
    listeners = []

    def windows(self): return []
    def workspaces(self): return 1, set()
    def active_title(self): return ""
    def tiling(self): return False
    def toggle_tiling(self): pass
    def goto(self, n): pass
    def activate(self, wid): pass

    def logout(self):
        subprocess.Popen(["loginctl", "terminate-session", os.environ.get("XDG_SESSION_ID", "self")])


def detect_wm():
    path = os.environ.get("MAGMA_WM_SOCK")
    if path and os.path.exists(path):
        return MagmaWM(path)
    if os.environ.get("HYPRLAND_INSTANCE_SIGNATURE") and shutil.which("hyprctl"):
        return Hyprland()
    return NoWM()


# ------------------------------------------------------------------ helpers

def load_config():
    try:
        with open(CONFIG) as fh:
            return json.load(fh)
    except (OSError, json.JSONDecodeError):
        return {}


def app_info(desktop_id):
    try:
        return Gio.DesktopAppInfo.new(desktop_id)
    except TypeError:
        return None


def launch(info):
    try:
        info.launch([], None)
    except GLib.Error as e:
        print("launch failed:", e, file=sys.stderr)


def icon_image(icon, size):
    img = Gtk.Image()
    if icon:
        img.set_from_gicon(icon, Gtk.IconSize.DIALOG)
    else:
        img.set_from_icon_name("application-x-executable", Gtk.IconSize.DIALOG)
    img.set_pixel_size(size)
    return img


def transparent(win):
    visual = win.get_screen().get_rgba_visual()
    if visual:
        win.set_visual(visual)
    win.set_app_paintable(True)
    win.get_style_context().add_class("floating")


def layer(win, layer_kind, anchors, exclusive=None, keyboard=False, margins=None, namespace="magma"):
    GtkLayerShell.init_for_window(win)
    GtkLayerShell.set_namespace(win, namespace)
    GtkLayerShell.set_layer(win, layer_kind)
    for edge in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
        GtkLayerShell.set_anchor(win, edge, edge in anchors)
    if exclusive is True:
        GtkLayerShell.auto_exclusive_zone_enable(win)
    elif exclusive == -1:
        GtkLayerShell.set_exclusive_zone(win, -1)
    if keyboard:
        GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.EXCLUSIVE)
    for edge, m in (margins or {}).items():
        GtkLayerShell.set_margin(win, edge, m)


ALL_EDGES = {GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT}


def single_instance(name):
    """Second launch of the launcher/power menu closes the first (toggle)."""
    pidfile = os.path.join(RUNTIME, f"magma-shell-{name}.pid")
    try:
        pid = int(open(pidfile).read())
        os.kill(pid, signal.SIGTERM)
        os.remove(pidfile)
        return False
    except (OSError, ValueError):
        pass
    with open(pidfile, "w") as fh:
        fh.write(str(os.getpid()))
    import atexit
    atexit.register(lambda: os.path.exists(pidfile) and os.remove(pidfile))
    return True


# ------------------------------------------------------------------ wallpaper

class Wallpaper(Gtk.Window):
    def __init__(self):
        super().__init__(title="magma-wallpaper")
        layer(self, GtkLayerShell.Layer.BACKGROUND, ALL_EDGES, exclusive=-1, namespace="magma-wallpaper")
        self.area = Gtk.DrawingArea()
        self.area.connect("draw", self.on_draw)
        self.add(self.area)
        self.pixbuf = None
        self.scaled = None
        self.reload()

    def reload(self):
        path = DEFAULT_WALLPAPER
        try:
            p = open(WALLPAPER_FILE).read().strip()
            if p and os.path.exists(p):
                path = p
        except OSError:
            pass
        try:
            self.pixbuf = GdkPixbuf.Pixbuf.new_from_file(path)
        except GLib.Error:
            self.pixbuf = None
        self.scaled = None
        self.area.queue_draw()

    def on_draw(self, widget, cr):
        w, h = widget.get_allocated_width(), widget.get_allocated_height()
        cr.set_source_rgb(0.08, 0.05, 0.04)
        cr.paint()
        if not self.pixbuf or w < 2 or h < 2:
            return
        if not self.scaled or self.scaled[0] != (w, h):
            pw, ph = self.pixbuf.get_width(), self.pixbuf.get_height()
            k = max(w / pw, h / ph)                     # fill, keep aspect, crop centre
            sw, sh_ = int(pw * k + 0.5), int(ph * k + 0.5)
            self.scaled = ((w, h), self.pixbuf.scale_simple(sw, sh_, GdkPixbuf.InterpType.BILINEAR))
        pb = self.scaled[1]
        Gdk.cairo_set_source_pixbuf(cr, pb, (w - pb.get_width()) / 2, (h - pb.get_height()) / 2)
        cr.paint()


# ------------------------------------------------------------------ top bar

class Bar(Gtk.Window):
    def __init__(self, wm):
        super().__init__(title="magma-bar")
        self.wm = wm
        layer(self, GtkLayerShell.Layer.TOP,
              {GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT}, exclusive=True,
              namespace="magma-bar")
        self.set_size_request(-1, 34)
        root = Gtk.Box(spacing=4)
        root.get_style_context().add_class("bar")
        self.add(root)

        left = Gtk.Box(spacing=2)
        logo = Gtk.Button()
        img = Gtk.Image.new_from_icon_name("magma-logo", Gtk.IconSize.LARGE_TOOLBAR)
        img.set_pixel_size(20)
        logo.add(img)
        logo.get_style_context().add_class("logo")
        logo.set_tooltip_text("Applications (tap SUPER)")
        logo.connect("clicked", lambda *_: subprocess.Popen([sys.argv[0], "launcher"]))
        left.pack_start(logo, False, False, 4)
        self.ws_box = Gtk.Box(spacing=2)
        left.pack_start(self.ws_box, False, False, 4)
        self.layout_btn = Gtk.Button()
        self.layout_btn.get_style_context().add_class("layout")
        self.layout_btn.connect("clicked", lambda *_: self.wm.toggle_tiling())
        if isinstance(wm, MagmaWM):
            left.pack_start(self.layout_btn, False, False, 0)
        self.title = Gtk.Label(xalign=0)
        self.title.set_ellipsize(Pango.EllipsizeMode.END)
        self.title.set_max_width_chars(48)
        self.title.get_style_context().add_class("title")
        left.pack_start(self.title, False, False, 10)

        self.clock = Gtk.Label()
        self.clock.get_style_context().add_class("clock")

        right = Gtk.Box(spacing=0)
        self.opsec = Gtk.Button()
        self.opsec.connect("clicked", lambda *_: subprocess.Popen(
            ["magma-terminal", "-e", "bash -c 'magma-opsec status; echo; read -p \"Press Enter to close\"'"]))
        self.net = Gtk.Button()
        self.net.connect("clicked", lambda *_: subprocess.Popen(
            ["nm-connection-editor"] if shutil.which("nm-connection-editor") else ["magma-terminal", "-e", "nmtui"]))
        self.vol = Gtk.Button()
        self.vol.connect("clicked", lambda *_: subprocess.Popen(["pavucontrol"]))
        self.vol.connect("scroll-event", self.on_vol_scroll)
        self.bat = Gtk.Label()
        power = Gtk.Button(label="⏻")
        power.get_style_context().add_class("power")
        power.set_tooltip_text("Lock, log out, restart or shut down")
        power.connect("clicked", lambda *_: subprocess.Popen([sys.argv[0], "power"]))
        for w in (self.opsec, self.net, self.vol, self.bat):
            w.get_style_context().add_class("chip")
            right.pack_start(w, False, False, 0)
        right.pack_start(power, False, False, 6)

        root.pack_start(left, True, True, 0)
        root.set_center_widget(self.clock)
        root.pack_end(right, False, False, 0)

        self._ws_sig = None
        wm.listeners.append(self.update_wm)
        self.update_wm()
        self.tick()
        GLib.timeout_add(1000, self.clock_tick)
        GLib.timeout_add_seconds(5, self.tick)
        self.clock_tick()

    def clock_tick(self):
        self.clock.set_text(time.strftime("%a %d %b   %H:%M"))
        return True

    def update_wm(self):
        active, occupied = self.wm.workspaces()
        ids = sorted(occupied | {active} | {1, 2, 3})
        sig = (active, tuple(ids), tuple(sorted(occupied)))
        if sig != self._ws_sig:
            self._ws_sig = sig
            for c in self.ws_box.get_children():
                self.ws_box.remove(c)
            for i in ids:
                b = Gtk.Button(label=str(i))
                ctx = b.get_style_context()
                ctx.add_class("ws")
                if i == active:
                    ctx.add_class("active")
                elif i in occupied:
                    ctx.add_class("occupied")
                b.connect("clicked", lambda _b, n=i: self.wm.goto(n))
                self.ws_box.pack_start(b, False, False, 0)
            self.ws_box.show_all()
        tiling = self.wm.tiling()
        self.layout_btn.set_label("󰕴  tiling" if tiling else "󰖲  floating")
        self.layout_btn.set_tooltip_text("Window layout of this workspace — click or SUPER+T to switch")
        self.title.set_text(self.wm.active_title())

    def tick(self):
        summary = sh("magma-opsec", "summary") or "opsec"
        ctx = self.opsec.get_style_context()
        for c in ("tor", "warn"):
            ctx.remove_class(c)
        if "Tor" in summary:
            ctx.add_class("tor")
        elif "firewall" not in summary:
            ctx.add_class("warn")
        self.opsec.set_label("󰦝  " + summary)
        self.opsec.set_tooltip_text("Magma OPSEC — click for details")

        conn = sh("nmcli", "-t", "-f", "TYPE,NAME", "connection", "show", "--active").splitlines()
        conn = [c for c in conn if not c.startswith(("loopback", "bridge"))]
        if not conn:
            self.net.set_label("󰖪  offline")
        else:
            kind, _, name = conn[0].partition(":")
            self.net.set_label(("  " if "wireless" in kind else "󰈀  ") + name[:18])

        vol = sh("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@")
        try:
            v = int(float(vol.split()[1]) * 100)
            self.vol.set_label(("󰝟  " if "MUTED" in vol else "  ") + f"{v}%")
        except (IndexError, ValueError):
            self.vol.set_label("  –")

        bat = next((p for p in sorted(os.listdir("/sys/class/power_supply")) if p.startswith("BAT")), None) \
            if os.path.isdir("/sys/class/power_supply") else None
        if bat:
            try:
                cap = open(f"/sys/class/power_supply/{bat}/capacity").read().strip()
                status = open(f"/sys/class/power_supply/{bat}/status").read().strip()
                self.bat.set_text(("󰂄 " if status == "Charging" else "󰁹 ") + cap + "%")
                self.bat.show()
            except OSError:
                self.bat.hide()
        else:
            self.bat.hide()
        return True

    def on_vol_scroll(self, _w, ev):
        step = "5%+" if ev.direction == Gdk.ScrollDirection.UP else "5%-"
        subprocess.run(["wpctl", "set-volume", "-l", "1", "@DEFAULT_AUDIO_SINK@", step])
        self.tick()


# ------------------------------------------------------------------ dock

class Dock(Gtk.Window):
    def __init__(self, wm):
        super().__init__(title="magma-dock")
        self.wm = wm
        layer(self, GtkLayerShell.Layer.TOP, {GtkLayerShell.Edge.BOTTOM}, exclusive=True,
              margins={GtkLayerShell.Edge.BOTTOM: 8}, namespace="magma-dock")
        transparent(self)
        self.box = Gtk.Box(spacing=4)
        self.box.get_style_context().add_class("dock")
        self.add(self.box)
        self.pinned = load_config().get("pinned", DEFAULT_PINNED)
        self.signature = None
        self._apps = None
        wm.listeners.append(self.refresh)
        self.refresh()

    def all_apps(self):
        if self._apps is None:
            self._apps = [a for a in Gio.AppInfo.get_all() if isinstance(a, Gio.DesktopAppInfo)]
        return self._apps

    @staticmethod
    def keys(info):
        return {info.get_id().removesuffix(".desktop").lower(),
                (info.get_startup_wm_class() or "").lower(),
                os.path.basename((info.get_executable() or "")).lower()} - {""}

    def info_for(self, app_id):
        a = app_id.lower()
        return app_info(app_id + ".desktop") or app_info(a + ".desktop") or next(
            (i for i in self.all_apps() if a in self.keys(i)), None)

    def refresh(self):
        wins = self.wm.windows()
        by_app = {}
        for w in wins:
            if w["app_id"]:
                by_app.setdefault(w["app_id"].lower(), []).append(w)
        items, used = [], set()
        for did in self.pinned:
            info = app_info(did)
            if not info:
                continue
            k = next((k for k in self.keys(info) if k in by_app), None)
            if k:
                used.add(k)
            items.append((info, by_app.get(k, [])))
        for app, ws in by_app.items():
            if app in used:
                continue
            info = self.info_for(app)
            if info:
                items.append((info, ws))
        sig = [(i.get_id(), tuple(w["id"] for w in ws), any(w["focused"] for w in ws)) for i, ws in items]
        if sig == self.signature:
            return True
        self.signature = sig
        for c in self.box.get_children():
            self.box.remove(c)
        for info, ws in items:
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            b = Gtk.Button()
            b.add(icon_image(info.get_icon(), 40))
            name = info.get_display_name()
            b.set_tooltip_text(name if len(ws) < 2 else f"{name} — {len(ws)} windows")
            b.connect("clicked", lambda _b, i=info, w=ws: self.activate(i, w))
            dot = Gtk.Box()
            dot.set_halign(Gtk.Align.CENTER)
            ctx = dot.get_style_context()
            ctx.add_class("dot")
            if not ws:
                ctx.add_class("off")
            elif any(w["focused"] for w in ws):
                ctx.add_class("focused")
            v.pack_start(b, False, False, 0)
            v.pack_start(dot, False, False, 0)
            self.box.pack_start(v, False, False, 0)
        self.box.show_all()
        return True

    def activate(self, info, wins):
        if not wins:
            launch(info)
            return
        focused = next((w for w in wins if w["focused"]), None)
        if focused and len(wins) > 1:
            # cycle through this app's windows
            nxt = wins[(wins.index(focused) + 1) % len(wins)]["id"]
            if isinstance(self.wm, MagmaWM):
                self.wm.cmd(f"focus {nxt}")
            else:
                self.wm.activate(nxt)
        else:
            self.wm.activate((focused or wins[0])["id"])


# ------------------------------------------------------------------ launcher

class Launcher(Gtk.Window):
    COLS = 7

    def __init__(self):
        super().__init__(title="magma-launcher")
        layer(self, GtkLayerShell.Layer.OVERLAY, ALL_EDGES, keyboard=True, namespace="magma-launcher")
        self.get_style_context().add_class("launcher")
        self.apps = sorted((a for a in Gio.AppInfo.get_all() if a.should_show()),
                           key=lambda a: a.get_display_name().lower())
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=18)
        outer.set_margin_top(70)
        outer.set_margin_start(80)
        outer.set_margin_end(80)
        self.add(outer)
        self.entry = Gtk.SearchEntry(placeholder_text="Search apps…")
        self.entry.set_halign(Gtk.Align.CENTER)
        self.entry.connect("search-changed", lambda *_: self.fill())
        self.entry.connect("activate", lambda *_: self.run_selected())
        outer.pack_start(self.entry, False, False, 0)
        hint = Gtk.Label(label="Enter to open  ·  arrows to move  ·  Esc to close")
        hint.get_style_context().add_class("hint")
        outer.pack_start(hint, False, False, 0)
        scroll = Gtk.ScrolledWindow()
        scroll.set_policy(Gtk.PolicyType.NEVER, Gtk.PolicyType.AUTOMATIC)
        self.grid = Gtk.FlowBox(max_children_per_line=self.COLS, min_children_per_line=self.COLS,
                                selection_mode=Gtk.SelectionMode.SINGLE, homogeneous=True,
                                row_spacing=6, column_spacing=6)
        self.grid.set_valign(Gtk.Align.START)
        self.grid.connect("child-activated", lambda _g, child: self.run(child.app))
        scroll.add(self.grid)
        outer.pack_start(scroll, True, True, 0)
        self.connect("key-press-event", self.on_key)
        self.fill()

    def fill(self):
        q = self.entry.get_text().lower().strip()
        for c in self.grid.get_children():
            self.grid.remove(c)
        for a in self.apps:
            hay = " ".join(filter(None, [a.get_display_name(), a.get_description() or "",
                                         " ".join(a.get_keywords() if hasattr(a, "get_keywords") else [])])).lower()
            if q and q not in hay:
                continue
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=6)
            v.pack_start(icon_image(a.get_icon(), 56), False, False, 0)
            name = Gtk.Label(label=a.get_display_name())
            name.set_ellipsize(Pango.EllipsizeMode.END)
            name.set_max_width_chars(14)
            name.get_style_context().add_class("name")
            v.pack_start(name, False, False, 0)
            child = Gtk.FlowBoxChild()
            child.add(v)
            child.app = a
            child.get_style_context().add_class("app")
            self.grid.add(child)
        self.grid.show_all()
        first = self.grid.get_child_at_index(0)
        if first:
            self.grid.select_child(first)

    def run_selected(self):
        sel = self.grid.get_selected_children()
        if sel:
            self.run(sel[0].app)

    def run(self, app):
        launch(app)
        Gtk.main_quit()

    def on_key(self, _w, ev):
        if ev.keyval == Gdk.KEY_Escape:
            Gtk.main_quit()
            return True
        if ev.keyval in (Gdk.KEY_Down, Gdk.KEY_Up, Gdk.KEY_Left, Gdk.KEY_Right):
            sel = self.grid.get_selected_children()
            idx = sel[0].get_index() if sel else 0
            step = {Gdk.KEY_Down: self.COLS, Gdk.KEY_Up: -self.COLS, Gdk.KEY_Left: -1, Gdk.KEY_Right: 1}[ev.keyval]
            nxt = self.grid.get_child_at_index(max(0, idx + step))
            if nxt:
                self.grid.select_child(nxt)
                nxt.grab_focus()
            return True
        if ev.keyval in (Gdk.KEY_Return, Gdk.KEY_KP_Enter):
            self.run_selected()
            return True
        if not self.entry.has_focus():
            self.entry.grab_focus_without_selecting()
            self.entry.do_key_press_event(self.entry, ev)
            return True
        return False


class PowerMenu(Gtk.Window):
    def __init__(self, wm):
        super().__init__(title="magma-power")
        self.wm = wm
        layer(self, GtkLayerShell.Layer.OVERLAY, ALL_EDGES, keyboard=True, namespace="magma-power")
        self.get_style_context().add_class("power-menu")
        box = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.add(box)
        lock = ["hyprlock"] if isinstance(wm, Hyprland) else ["magma-lock"]
        actions = [("", "Lock", lock),
                   ("󰍃", "Log out", None),
                   ("󰤄", "Suspend", ["systemctl", "suspend"]),
                   ("", "Reboot", ["systemctl", "reboot"]),
                   ("⏻", "Shut down", ["systemctl", "poweroff"])]
        for glyph, label, cmd in actions:
            b = Gtk.Button()
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=8)
            g = Gtk.Label(label=glyph)
            g.get_style_context().add_class("big")
            v.pack_start(g, False, False, 0)
            v.pack_start(Gtk.Label(label=label), False, False, 0)
            b.add(v)
            b.connect("clicked", lambda _b, c=cmd: self.do(c))
            box.pack_start(b, False, False, 0)
        self.connect("key-press-event", lambda _w, ev: ev.keyval == Gdk.KEY_Escape and Gtk.main_quit())

    def do(self, cmd):
        Gtk.main_quit()
        if cmd is None:
            self.wm.logout()
        else:
            subprocess.Popen(cmd)


# ------------------------------------------------------------------ shortcut cheat-sheet

def read_binds():
    paths = [os.environ.get("MAGMA_WM_CONFIG"), os.path.expanduser("~/.config/magma-wm/config"),
             "/etc/xdg/magma-wm/config"]
    for p in paths:
        if p and os.path.exists(p):
            out = []
            for line in open(p):
                line = line.strip()
                if line.startswith("bind "):
                    parts = line.split(None, 2)
                    if len(parts) == 3:
                        out.append((parts[1].replace("+", " + "), parts[2]))
            return out
    return []


class Keys(Gtk.Window):
    def __init__(self):
        super().__init__(title="magma-keys")
        layer(self, GtkLayerShell.Layer.OVERLAY, ALL_EDGES, keyboard=True, namespace="magma-keys")
        self.get_style_context().add_class("keys")
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        outer.set_margin_top(50)
        outer.set_margin_start(90)
        outer.set_margin_end(90)
        self.add(outer)
        head = Gtk.Label(label="Magma Desktop — keyboard shortcuts")
        head.get_style_context().add_class("head")
        outer.pack_start(head, False, False, 0)
        sub = Gtk.Label(label="Edit them in ~/.config/magma-wm/config  ·  Esc to close")
        outer.pack_start(sub, False, False, 0)
        grid = Gtk.FlowBox(max_children_per_line=2, min_children_per_line=2, selection_mode=Gtk.SelectionMode.NONE)
        for combo, action in read_binds():
            row = Gtk.Box(spacing=12)
            c = Gtk.Label(label=combo, xalign=1)
            c.set_size_request(260, -1)
            c.get_style_context().add_class("combo")
            a = Gtk.Label(label=action, xalign=0)
            a.set_ellipsize(Pango.EllipsizeMode.END)
            a.set_max_width_chars(46)
            row.pack_start(c, False, False, 0)
            row.pack_start(a, True, True, 0)
            grid.add(row)
        scroll = Gtk.ScrolledWindow()
        scroll.add(grid)
        outer.pack_start(scroll, True, True, 0)
        self.connect("key-press-event", lambda _w, ev: ev.keyval in (Gdk.KEY_Escape, Gdk.KEY_q) and Gtk.main_quit())


class Clipboard(Gtk.Window):
    """Clipboard history (cliphist): pick an entry to copy it again."""

    def __init__(self):
        super().__init__(title="magma-clipboard")
        layer(self, GtkLayerShell.Layer.OVERLAY, ALL_EDGES, keyboard=True, namespace="magma-clipboard")
        self.get_style_context().add_class("launcher")
        outer = Gtk.Box(orientation=Gtk.Orientation.VERTICAL, spacing=14)
        outer.set_margin_top(70)
        outer.set_margin_start(260)
        outer.set_margin_end(260)
        outer.set_margin_bottom(70)
        self.add(outer)
        self.entry = Gtk.SearchEntry(placeholder_text="Search clipboard history…")
        self.entry.set_halign(Gtk.Align.CENTER)
        self.entry.connect("search-changed", lambda *_: self.fill())
        self.entry.connect("activate", lambda *_: self.pick())
        outer.pack_start(self.entry, False, False, 0)
        hint = Gtk.Label(label="Enter to copy  ·  Esc to close  ·  history stays on this PC")
        hint.get_style_context().add_class("hint")
        outer.pack_start(hint, False, False, 0)
        scroll = Gtk.ScrolledWindow()
        self.list = Gtk.ListBox()
        self.list.connect("row-activated", lambda *_: self.pick())
        scroll.add(self.list)
        outer.pack_start(scroll, True, True, 0)
        self.items = [l for l in sh("cliphist", "list", timeout=4).splitlines() if l.strip()]
        self.connect("key-press-event", self.on_key)
        self.fill()

    def fill(self):
        q = self.entry.get_text().lower()
        for c in self.list.get_children():
            self.list.remove(c)
        for item in self.items:
            text = item.split("\t", 1)[-1]
            if q and q not in text.lower():
                continue
            lab = Gtk.Label(label=text[:200], xalign=0)
            lab.set_ellipsize(Pango.EllipsizeMode.END)
            row = Gtk.ListBoxRow()
            row.add(lab)
            row.item = item
            self.list.add(row)
        if not self.items:
            self.list.add(Gtk.Label(label="The clipboard history is empty."))
        self.list.show_all()
        first = self.list.get_row_at_index(0)
        if first:
            self.list.select_row(first)

    def pick(self):
        row = self.list.get_selected_row()
        if row is not None and hasattr(row, "item"):
            data = subprocess.run(["cliphist", "decode"], input=row.item.encode(), capture_output=True).stdout
            subprocess.run(["wl-copy"], input=data)
        Gtk.main_quit()

    def on_key(self, _w, ev):
        if ev.keyval == Gdk.KEY_Escape:
            Gtk.main_quit()
            return True
        if ev.keyval in (Gdk.KEY_Down, Gdk.KEY_Up):
            row = self.list.get_selected_row()
            idx = (row.get_index() if row else 0) + (1 if ev.keyval == Gdk.KEY_Down else -1)
            nxt = self.list.get_row_at_index(max(0, idx))
            if nxt:
                self.list.select_row(nxt)
            return True
        return False


def main():
    prov = Gtk.CssProvider()
    prov.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                             Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
    Gtk.Settings.get_default().set_property("gtk-icon-theme-name", "Papirus-Dark")
    mode = sys.argv[1] if len(sys.argv) > 1 else "shell"
    if mode in ("launcher", "power", "keys", "clipboard"):
        if not single_instance(mode):
            return
        w = {"launcher": Launcher, "keys": Keys, "clipboard": Clipboard}.get(mode, lambda: PowerMenu(detect_wm()))()
        w.connect("destroy", Gtk.main_quit)
        w.show_all()
    else:
        wm = detect_wm()
        wall = Wallpaper()
        wall.show_all()
        bar, dock = Bar(wm), Dock(wm)
        bar.show_all()
        dock.show_all()
        bar.connect("destroy", Gtk.main_quit)
        # magma-wallpaper sends SIGUSR1 after changing the wallpaper
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGUSR1, lambda *_: (wall.reload(), True)[1])
    Gtk.main()


if __name__ == "__main__":
    main()
