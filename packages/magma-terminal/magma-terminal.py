#!/usr/bin/env python3
"""Magma Terminal — the Magma Linux terminal emulator (GTK 3 + VTE).

Tabs, the Magma colour scheme, a drop-down (quake) mode, zoom, search,
clickable links and an OPSEC badge that lights up while anonymous mode
(Tor) or the VPN kill switch is active.

Shortcuts:  Ctrl+Shift+T new tab · Ctrl+Shift+W close tab · Ctrl+PgUp/PgDn switch
            Ctrl+Shift+C/V copy/paste · Ctrl+Shift+F search · Ctrl+= / Ctrl+- / Ctrl+0 zoom
            F11 fullscreen · `magma-terminal --quake` toggles a drop-down window
"""
import argparse
import os
import sys

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Vte", "2.91")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk, Pango, Vte  # noqa: E402

APP_ID = "org.magmalinux.Terminal"
FONT = "JetBrainsMono Nerd Font 11"

# Magma palette (same as Konsole/kitty themes)
BG = "#120c0a"
FG = "#f0e6e0"
CURSOR = "#ff9a3c"
PALETTE = ["#231a16", "#ed4034", "#78c85a", "#ffaa1e", "#5a96e6", "#c864be", "#ff6a00", "#d2c6be",
           "#5c4a42", "#ff6e5a", "#a0e678", "#ffd25a", "#82b4ff", "#e68cdc", "#ff9a3c", "#ffffff"]

CSS = b"""
window { background: #120c0a; }
vte-terminal { padding: 8px 10px; }
headerbar { background: #1c1210; border-bottom: 1px solid #3a2a24; min-height: 34px; padding: 0 6px; }
headerbar button { background: transparent; border: none; color: #f0e6e0; box-shadow: none; }
headerbar button:hover { background: #2a1a14; }
notebook header { background: #1c1210; border: none; }
notebook tab { background: transparent; color: #a8968e; padding: 4px 12px; border: none; }
notebook tab:checked { background: #120c0a; color: #f0e6e0; box-shadow: inset 0 -2px #ff6a00; }
notebook tab button { padding: 0; min-height: 16px; min-width: 16px; }
.badge { background: #ff6a00; color: #140d0b; border-radius: 6px; padding: 1px 8px; font-weight: bold; font-size: 9pt; }
.badge.killswitch { background: #5a96e6; }
.title { font-weight: bold; color: #f0e6e0; }
.searchbar { background: #1c1210; border-top: 1px solid #3a2a24; padding: 4px; }
"""

URL_REGEX = r"(https?|ftp|file)://[\w\-.~:/?#\[\]@!$&'()*+,;=%]+"


def rgba(hexstr):
    c = Gdk.RGBA()
    c.parse(hexstr)
    return c


class Term(Gtk.Box):
    """One tab: a VTE terminal with a scrollbar and a search bar."""

    def __init__(self, win, cwd=None, command=None):
        super().__init__(orientation=Gtk.Orientation.VERTICAL)
        self.win = win
        self.vte = Vte.Terminal()
        self.vte.set_font(Pango.FontDescription(FONT))
        self.vte.set_colors(rgba(FG), rgba(BG), [rgba(c) for c in PALETTE])
        self.vte.set_color_cursor(rgba(CURSOR))
        self.vte.set_color_cursor_foreground(rgba(BG))
        self.vte.set_scrollback_lines(20000)
        self.vte.set_cursor_shape(Vte.CursorShape.IBEAM)
        self.vte.set_allow_hyperlink(True)
        self.vte.set_mouse_autohide(True)
        rx = Vte.Regex.new_for_match(URL_REGEX, -1, 0x00000400)  # PCRE2_MULTILINE
        self.vte.match_add_regex(rx, 0)
        self.vte.connect("button-press-event", self.on_click)
        self.vte.connect("child-exited", lambda *_: win.close_tab(self))
        self.vte.connect("window-title-changed", lambda *_: win.update_titles())

        box = Gtk.Box()
        box.pack_start(self.vte, True, True, 0)
        box.pack_start(Gtk.Scrollbar(orientation=Gtk.Orientation.VERTICAL, adjustment=self.vte.get_vadjustment()),
                       False, False, 0)
        self.pack_start(box, True, True, 0)

        self.search = Gtk.SearchEntry(placeholder_text="Search the scrollback…")
        self.search.connect("activate", lambda *_: self.find(True))
        self.search.connect("key-press-event", self.on_search_key)
        sb = Gtk.Box(spacing=6)
        sb.get_style_context().add_class("searchbar")
        sb.pack_start(self.search, True, True, 0)
        for icon, fwd in (("go-up-symbolic", False), ("go-down-symbolic", True)):
            b = Gtk.Button.new_from_icon_name(icon, Gtk.IconSize.BUTTON)
            b.connect("clicked", lambda _b, f=fwd: self.find(f))
            sb.pack_start(b, False, False, 0)
        self.searchbar = Gtk.Revealer(child=sb)
        self.pack_start(self.searchbar, False, False, 0)

        shell = os.environ.get("SHELL", "/bin/bash")
        argv = command or [shell]
        self.vte.spawn_async(Vte.PtyFlags.DEFAULT, cwd or os.environ.get("HOME"), argv,
                             ["TERM=xterm-256color", "COLORTERM=truecolor", "TERM_PROGRAM=magma-terminal"],
                             GLib.SpawnFlags.SEARCH_PATH, None, None, -1, None, None)

    def title(self):
        t = self.vte.get_property("window-title") or ""
        return t or "Terminal"

    def cwd(self):
        uri = self.vte.get_current_directory_uri()
        if uri:
            return Gio.File.new_for_uri(uri).get_path()
        return None

    def on_click(self, _w, ev):
        if ev.button == 1 and ev.state & Gdk.ModifierType.CONTROL_MASK:
            url, _tag = self.vte.match_check_event(ev)
            url = url or self.vte.hyperlink_check_event(ev)
            if url:
                Gtk.show_uri_on_window(self.win, url, Gdk.CURRENT_TIME)
                return True
        if ev.button == 3:
            menu = Gtk.Menu()
            for label, fn in (("Copy", self.copy), ("Paste", self.paste), ("Search…", self.toggle_search),
                              ("New tab", lambda: self.win.new_tab())):
                item = Gtk.MenuItem(label=label)
                item.connect("activate", lambda _i, f=fn: f())
                menu.append(item)
            menu.show_all()
            menu.popup_at_pointer(ev)
            return True
        return False

    def copy(self):
        self.vte.copy_clipboard_format(Vte.Format.TEXT)

    def paste(self):
        self.vte.paste_clipboard()

    def toggle_search(self):
        show = not self.searchbar.get_reveal_child()
        self.searchbar.set_reveal_child(show)
        if show:
            self.search.grab_focus()
        else:
            self.vte.grab_focus()

    def find(self, forward):
        text = self.search.get_text()
        if not text:
            return
        rx = Vte.Regex.new_for_search(GLib.regex_escape_string(text, -1), -1, 0x00000008)  # caseless
        self.vte.search_set_regex(rx, 0)
        self.vte.search_set_wrap_around(True)
        (self.vte.search_find_next if forward else self.vte.search_find_previous)()

    def on_search_key(self, _w, ev):
        if ev.keyval == Gdk.KEY_Escape:
            self.toggle_search()
            return True
        return False


class Window(Gtk.ApplicationWindow):
    def __init__(self, app, quake=False, command=None):
        super().__init__(application=app, title="Magma Terminal")
        self.quake = quake
        self.set_default_size(1000, 620)
        self.set_icon_name("magma-terminal")

        hb = Gtk.HeaderBar(show_close_button=True)
        self.title_label = Gtk.Label(label="Magma Terminal")
        self.title_label.get_style_context().add_class("title")
        hb.set_custom_title(self.title_label)
        add = Gtk.Button.new_from_icon_name("tab-new-symbolic", Gtk.IconSize.BUTTON)
        add.set_tooltip_text("New tab (Ctrl+Shift+T)")
        add.connect("clicked", lambda *_: self.new_tab())
        hb.pack_start(add)
        self.badge = Gtk.Label()
        hb.pack_end(self.badge)
        if not quake:
            self.set_titlebar(hb)
        else:
            self.set_decorated(False)
            self.set_skip_taskbar_hint(True)
            self.set_keep_above(True)

        self.nb = Gtk.Notebook(scrollable=True, show_border=False)
        self.nb.connect("switch-page", lambda *_: GLib.idle_add(self.update_titles))
        self.add(self.nb)
        self.connect("key-press-event", self.on_key)
        self.new_tab(command=command)
        GLib.timeout_add_seconds(3, self.update_badge)
        self.update_badge()

    # -- tabs
    def current(self):
        return self.nb.get_nth_page(self.nb.get_current_page())

    def new_tab(self, command=None):
        cur = self.current() if self.nb.get_n_pages() else None
        term = Term(self, cwd=cur.cwd() if cur else None, command=command)
        label = Gtk.Box(spacing=6)
        label.title = Gtk.Label(label="Terminal")
        close = Gtk.Button.new_from_icon_name("window-close-symbolic", Gtk.IconSize.MENU)
        close.set_relief(Gtk.ReliefStyle.NONE)
        close.connect("clicked", lambda *_: self.close_tab(term))
        label.pack_start(label.title, True, True, 0)
        label.pack_start(close, False, False, 0)
        label.show_all()
        idx = self.nb.append_page(term, label)
        self.nb.set_tab_reorderable(term, True)
        term.show_all()
        self.nb.set_current_page(idx)
        self.nb.set_show_tabs(self.nb.get_n_pages() > 1)
        term.vte.grab_focus()

    def close_tab(self, term):
        idx = self.nb.page_num(term)
        if idx >= 0:
            self.nb.remove_page(idx)
        if self.nb.get_n_pages() == 0:
            self.destroy()
        else:
            self.nb.set_show_tabs(self.nb.get_n_pages() > 1)

    def update_titles(self):
        for i in range(self.nb.get_n_pages()):
            page = self.nb.get_nth_page(i)
            title = page.title()
            self.nb.get_tab_label(page).title.set_text(title[:28])
        cur = self.current()
        if cur:
            self.title_label.set_text(cur.title())
        return False

    # -- OPSEC badge
    def update_badge(self):
        ctx = self.badge.get_style_context()
        ctx.remove_class("killswitch")
        if os.path.exists("/run/magma/anon"):
            self.badge.set_text("TOR")
            self.badge.set_tooltip_text("Anonymous mode: all traffic goes through Tor")
            ctx.add_class("badge")
            self.badge.show()
        elif os.path.exists("/run/magma/killswitch"):
            self.badge.set_text("VPN LOCK")
            self.badge.set_tooltip_text("VPN kill switch is armed")
            ctx.add_class("badge")
            ctx.add_class("killswitch")
            self.badge.show()
        else:
            self.badge.hide()
        return True

    # -- keys
    def on_key(self, _w, ev):
        ctrl = ev.state & Gdk.ModifierType.CONTROL_MASK
        shift = ev.state & Gdk.ModifierType.SHIFT_MASK
        k = Gdk.keyval_to_lower(ev.keyval)
        cur = self.current()
        if ctrl and shift:
            actions = {Gdk.KEY_t: self.new_tab, Gdk.KEY_w: lambda: self.close_tab(cur),
                       Gdk.KEY_c: cur.copy, Gdk.KEY_v: cur.paste, Gdk.KEY_f: cur.toggle_search,
                       Gdk.KEY_n: lambda: Window(self.get_application()).show_all()}
            if k in actions:
                actions[k]()
                return True
        if ctrl and not shift:
            if k in (Gdk.KEY_equal, Gdk.KEY_plus, Gdk.KEY_KP_Add):
                cur.vte.set_font_scale(cur.vte.get_font_scale() * 1.1)
                return True
            if k in (Gdk.KEY_minus, Gdk.KEY_KP_Subtract):
                cur.vte.set_font_scale(cur.vte.get_font_scale() / 1.1)
                return True
            if k == Gdk.KEY_0:
                cur.vte.set_font_scale(1.0)
                return True
            if k == Gdk.KEY_Page_Down:
                self.nb.next_page()
                return True
            if k == Gdk.KEY_Page_Up:
                self.nb.prev_page()
                return True
        if k == Gdk.KEY_F11:
            if self.get_window().get_state() & Gdk.WindowState.FULLSCREEN:
                self.unfullscreen()
            else:
                self.fullscreen()
            return True
        if self.quake and k == Gdk.KEY_Escape and ctrl:
            self.hide()
            return True
        return False

    def place_quake(self):
        mon = self.get_screen().get_display().get_primary_monitor() or \
            self.get_screen().get_display().get_monitor(0)
        geo = mon.get_geometry()
        self.resize(geo.width, int(geo.height * 0.45))
        self.move(geo.x, geo.y)


class App(Gtk.Application):
    def __init__(self):
        flags = Gio.ApplicationFlags.HANDLES_COMMAND_LINE
        if os.environ.get("MAGMA_SCREENSHOT"):
            flags |= Gio.ApplicationFlags.NON_UNIQUE
        super().__init__(application_id=APP_ID, flags=flags)
        self.quake_win = None

    def do_startup(self):
        Gtk.Application.do_startup(self)
        prov = Gtk.CssProvider()
        prov.load_from_data(CSS)
        Gtk.StyleContext.add_provider_for_screen(Gdk.Screen.get_default(), prov,
                                                 Gtk.STYLE_PROVIDER_PRIORITY_APPLICATION)
        Gtk.Settings.get_default().set_property("gtk-application-prefer-dark-theme", True)

    def do_command_line(self, cmdline):
        p = argparse.ArgumentParser(prog="magma-terminal")
        p.add_argument("--quake", action="store_true", help="toggle the drop-down terminal")
        p.add_argument("-e", "--command", nargs=argparse.REMAINDER, help="run a command instead of the shell")
        args = p.parse_args(cmdline.get_arguments()[1:])
        if args.quake:
            if self.quake_win and self.quake_win.get_visible():
                self.quake_win.hide()
            else:
                if not self.quake_win:
                    self.quake_win = Window(self, quake=True)
                self.quake_win.place_quake()
                self.quake_win.show_all()
                self.quake_win.update_badge()
                self.quake_win.present()
            return 0
        cmd = args.command if args.command else None
        if cmd and len(cmd) == 1 and " " in cmd[0]:
            cmd = ["bash", "-c", cmd[0]]
        win = Window(self, command=cmd)
        win.show_all()
        win.update_badge()
        shot = os.environ.get("MAGMA_SCREENSHOT")
        if shot:  # debugging/docs: save the window as PNG, then quit
            def snap():
                gw = win.get_window()
                pb = Gdk.pixbuf_get_from_window(gw, 0, 0, gw.get_width(), gw.get_height())
                pb.savev(shot, "png", [], [])
                self.quit()
                return False
            GLib.timeout_add(int(os.environ.get("MAGMA_SCREENSHOT_DELAY", "2500")), snap)
        return 0


if __name__ == "__main__":
    sys.exit(App().run(sys.argv))
