#!/usr/bin/env python3
"""magma-shell — the Magma Desktop shell (top bar, dock and app launcher).

Runs on any wlr-layer-shell compositor; Magma Desktop uses Hyprland for
window management and talks to it through `hyprctl`.

    magma-shell              top bar + dock (started by the Magma Desktop session)
    magma-shell launcher     full-screen app launcher (SUPER)
    magma-shell power        power menu
"""
import json
import os
import shutil
import subprocess
import sys
import time

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
gi.require_version("GtkLayerShell", "0.1")
from gi.repository import Gdk, Gio, GLib, Gtk, GtkLayerShell, Pango  # noqa: E402

CONFIG = os.path.expanduser("~/.config/magma-desktop/shell.json")
DEFAULT_PINNED = ["librewolf.desktop", "org.kde.dolphin.desktop", "org.magmalinux.Terminal.desktop",
                  "org.magmalinux.Store.desktop", "Vesper.desktop", "magma-welcome.desktop"]

CSS = b"""
* { font-family: Inter, "Noto Sans", sans-serif; font-size: 10.5pt; color: #f0e6e0; }
.bar { background: rgba(18, 12, 10, 0.86); border-bottom: 1px solid rgba(255, 106, 0, 0.35); }
.bar button { background: transparent; border: none; box-shadow: none; padding: 2px 8px; border-radius: 8px; min-height: 0; }
.bar button:hover { background: rgba(255, 106, 0, 0.18); }
.logo { padding: 0 6px; }
.ws { min-width: 22px; color: #a8968e; font-weight: bold; }
.ws.active { background: linear-gradient(90deg, #ff6a00, #ffb020); color: #140d0b; }
.ws.occupied { color: #f0e6e0; }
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
.dot.off { background: transparent; }

.launcher { background: rgba(10, 7, 6, 0.93); }
.launcher entry { background: #1c1210; border: 1px solid #ff6a00; border-radius: 14px; padding: 10px 16px; font-size: 14pt; min-width: 560px; caret-color: #ff9a3c; }
.launcher .app { background: transparent; border: none; box-shadow: none; border-radius: 16px; padding: 12px; }
.launcher .app:hover, .launcher .app.selected { background: rgba(255, 106, 0, 0.22); }
.launcher .name { font-size: 10pt; }
.launcher .hint { color: #a8968e; }
.power-menu { background: rgba(10, 7, 6, 0.93); }
.power-menu button { background: #1c1210; border: 1px solid #3a2a24; border-radius: 18px; padding: 22px 30px; margin: 10px; }
.power-menu button:hover { border-color: #ff6a00; background: #2a1a14; }
.power-menu .big { font-size: 26pt; }
"""


def sh(*cmd, timeout=2):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=timeout).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ""


def hypr(what):
    if not shutil.which("hyprctl"):
        return None
    out = sh("hyprctl", "-j", what)
    try:
        return json.loads(out) if out else None
    except json.JSONDecodeError:
        return None


def hypr_dispatch(lua, legacy):
    """Hyprland >= 0.57 takes Lua dispatchers; fall back to the classic syntax."""
    r = subprocess.run(["hyprctl", "dispatch", lua], capture_output=True, text=True)
    if r.returncode != 0 or "error" in (r.stdout + r.stderr).lower():
        subprocess.run(["hyprctl", "dispatch", *legacy.split(" ", 1)], capture_output=True)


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
    """Let rounded widgets float: no opaque window background behind them."""
    visual = win.get_screen().get_rgba_visual()
    if visual:
        win.set_visual(visual)
    win.set_app_paintable(True)
    win.get_style_context().add_class("floating")


def layer(win, layer_kind, anchors, exclusive=None, keyboard=False, margins=None):
    GtkLayerShell.init_for_window(win)
    GtkLayerShell.set_layer(win, layer_kind)
    for edge in (GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT):
        GtkLayerShell.set_anchor(win, edge, edge in anchors)
    if exclusive is True:
        GtkLayerShell.auto_exclusive_zone_enable(win)
    if keyboard:
        GtkLayerShell.set_keyboard_mode(win, GtkLayerShell.KeyboardMode.EXCLUSIVE)
    for edge, m in (margins or {}).items():
        GtkLayerShell.set_margin(win, edge, m)


# ------------------------------------------------------------------ top bar

class Bar(Gtk.Window):
    def __init__(self):
        super().__init__(title="magma-bar")
        layer(self, GtkLayerShell.Layer.TOP,
              {GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT}, exclusive=True)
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
        logo.set_tooltip_text("Applications (SUPER)")
        logo.connect("clicked", lambda *_: subprocess.Popen([sys.argv[0], "launcher"]))
        left.pack_start(logo, False, False, 4)
        self.ws_box = Gtk.Box(spacing=2)
        left.pack_start(self.ws_box, False, False, 4)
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
        self.net = Gtk.Label()
        self.vol = Gtk.Button()
        self.vol.connect("clicked", lambda *_: subprocess.Popen(["pavucontrol"]))
        self.vol.connect("scroll-event", self.on_vol_scroll)
        self.bat = Gtk.Label()
        power = Gtk.Button(label="⏻")
        power.get_style_context().add_class("power")
        power.connect("clicked", lambda *_: subprocess.Popen([sys.argv[0], "power"]))
        for w in (self.opsec, self.net, self.vol, self.bat):
            w.get_style_context().add_class("chip")
            right.pack_start(w, False, False, 0)
        right.pack_start(power, False, False, 6)

        root.pack_start(left, True, True, 0)
        root.set_center_widget(self.clock)
        root.pack_end(right, False, False, 0)

        self.tick()
        GLib.timeout_add(700, self.fast_tick)
        GLib.timeout_add_seconds(5, self.tick)
        self.fast_tick()

    def fast_tick(self):
        self.clock.set_text(time.strftime("%a %d %b   %H:%M"))
        self.update_workspaces()
        win = hypr("activewindow") or {}
        self.title.set_text(win.get("title", "") or "")
        return True

    def update_workspaces(self):
        wss = hypr("workspaces") or []
        active = (hypr("activeworkspace") or {}).get("id", 1)
        ids = sorted({w["id"] for w in wss if w.get("id", 0) > 0} | {active} | {1, 2, 3})
        for c in self.ws_box.get_children():
            self.ws_box.remove(c)
        occupied = {w["id"] for w in wss if w.get("windows", 0) > 0}
        for i in ids:
            b = Gtk.Button(label=str(i))
            ctx = b.get_style_context()
            ctx.add_class("ws")
            if i == active:
                ctx.add_class("active")
            elif i in occupied:
                ctx.add_class("occupied")
            b.connect("clicked", lambda _b, n=i: hypr_dispatch(f"hl.dsp.focus({{ workspace = {n} }})", f"workspace {n}"))
            self.ws_box.pack_start(b, False, False, 0)
        self.ws_box.show_all()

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
            self.net.set_text("󰖪  offline")
        else:
            kind, _, name = conn[0].partition(":")
            self.net.set_text(("\uf1eb  " if "wireless" in kind else "󰈀  ") + name[:18])

        vol = sh("wpctl", "get-volume", "@DEFAULT_AUDIO_SINK@")
        if vol:
            try:
                v = int(float(vol.split()[1]) * 100)
                self.vol.set_label(("󰝟  " if "MUTED" in vol else "\uf028  ") + f"{v}%")
            except (IndexError, ValueError):
                self.vol.set_label("\uf028  –")
        else:
            self.vol.set_label("\uf028  –")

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
    def __init__(self):
        super().__init__(title="magma-dock")
        layer(self, GtkLayerShell.Layer.TOP, {GtkLayerShell.Edge.BOTTOM}, exclusive=True,
              margins={GtkLayerShell.Edge.BOTTOM: 8})
        transparent(self)
        self.box = Gtk.Box(spacing=4)
        self.box.get_style_context().add_class("dock")
        self.add(self.box)
        self.pinned = load_config().get("pinned", DEFAULT_PINNED)
        self.signature = None
        self.refresh()
        GLib.timeout_add(1500, self.refresh)

    def running(self):
        clients = hypr("clients") or []
        by_class = {}
        for c in clients:
            cls = (c.get("class") or "").lower()
            if cls:
                by_class.setdefault(cls, []).append(c)
        return by_class

    @staticmethod
    def match(info, classes):
        keys = {info.get_id().removesuffix(".desktop").lower(),
                (info.get_startup_wm_class() or "").lower(),
                os.path.basename((info.get_executable() or "")).lower()}
        for k in keys:
            if k and k in classes:
                return k
        return None

    def refresh(self):
        classes = self.running()
        items = []
        for did in self.pinned:
            info = app_info(did)
            if info:
                items.append((info, self.match(info, classes)))
        pinned_keys = {k for _i, k in items if k}
        for cls in classes:
            if cls in pinned_keys:
                continue
            info = app_info(cls + ".desktop") or next(
                (a for a in Gio.AppInfo.get_all() if isinstance(a, Gio.DesktopAppInfo)
                 and (a.get_startup_wm_class() or "").lower() == cls), None)
            if info:
                items.append((info, cls))
        sig = [(i.get_id(), bool(k)) for i, k in items]
        if sig == self.signature:
            return True
        self.signature = sig
        for c in self.box.get_children():
            self.box.remove(c)
        for info, cls in items:
            v = Gtk.Box(orientation=Gtk.Orientation.VERTICAL)
            b = Gtk.Button()
            b.add(icon_image(info.get_icon(), 40))
            b.set_tooltip_text(info.get_display_name())
            b.connect("clicked", lambda _b, i=info, c=cls: self.activate(i, c))
            dot = Gtk.Box()
            dot.set_halign(Gtk.Align.CENTER)
            dot.get_style_context().add_class("dot")
            if not cls:
                dot.get_style_context().add_class("off")
            v.pack_start(b, False, False, 0)
            v.pack_start(dot, False, False, 0)
            self.box.pack_start(v, False, False, 0)
        self.box.show_all()
        return True

    def activate(self, info, cls):
        if cls:
            win = next((c for c in hypr("clients") or [] if (c.get("class") or "").lower() == cls), None)
            if win:
                addr = win["address"]
                hypr_dispatch(f'hl.dsp.focus({{ window = "address:{addr}" }})', f"focuswindow address:{addr}")
                return
        launch(info)


# ------------------------------------------------------------------ launcher

class Launcher(Gtk.Window):
    COLS = 7

    def __init__(self):
        super().__init__(title="magma-launcher")
        layer(self, GtkLayerShell.Layer.OVERLAY,
              {GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT},
              keyboard=True)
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
        shown = []
        for a in self.apps:
            hay = " ".join(filter(None, [a.get_display_name(), a.get_description() or "",
                                         " ".join(a.get_keywords() if hasattr(a, "get_keywords") else [])])).lower()
            if q and q not in hay:
                continue
            shown.append(a)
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
    def __init__(self):
        super().__init__(title="magma-power")
        layer(self, GtkLayerShell.Layer.OVERLAY,
              {GtkLayerShell.Edge.TOP, GtkLayerShell.Edge.BOTTOM, GtkLayerShell.Edge.LEFT, GtkLayerShell.Edge.RIGHT},
              keyboard=True)
        self.get_style_context().add_class("power-menu")
        box = Gtk.Box(spacing=10, halign=Gtk.Align.CENTER, valign=Gtk.Align.CENTER)
        self.add(box)
        actions = [("\uf023", "Lock", ["hyprlock"]),
                   ("󰍃", "Log out", None),
                   ("󰤄", "Suspend", ["systemctl", "suspend"]),
                   ("\uf2f9", "Reboot", ["systemctl", "reboot"]),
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
            hypr_dispatch("hl.dsp.exit()", "exit")
        else:
            subprocess.Popen(cmd)


def main():
    prov = Gtk.CssProvider()
    prov.load_from_data(CSS)
    Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                             Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
    Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)
    Gtk.Settings.get_default().set_property("gtk-icon-theme-name", "Papirus-Dark")
    mode = sys.argv[1] if len(sys.argv) > 1 else "shell"
    if mode == "launcher":
        w = Launcher()
        w.connect("destroy", Gtk.main_quit)
        w.show_all()
    elif mode == "power":
        w = PowerMenu()
        w.show_all()
    else:
        bar, dock = Bar(), Dock()
        bar.show_all()
        dock.show_all()
        bar.connect("destroy", Gtk.main_quit)
    Gtk.main()


if __name__ == "__main__":
    main()
