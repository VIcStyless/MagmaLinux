#!/usr/bin/env python3
"""Guest-side input director for screen recordings (runs inside the VM as root).

Creates a virtual keyboard and an absolute pointer (like VirtualBox's USB tablet) with
uinput and plays a scene script, so recorded footage shows smooth, human-like mouse moves
and typing. Usage:  sudo python3 vin.py scene.txt   (or '-' for stdin)

Script lines:
  move X Y [secs]        glide the pointer (eased) to X,Y (screen pixels)
  click [left|right|middle] | dclick | down | up
  drag X Y [secs]        press, glide, release
  scroll N               wheel clicks (negative = down)
  type TEXT              type with a natural rhythm (\\n = Enter)
  fast TEXT              type quickly
  key COMBO              e.g. super, super+Return, ctrl+alt+t, Escape, shift+super+e
  hold KEY / release KEY
  run CMD                start CMD in the user's graphical session (no wait)
  sleep SECS
  waitcmd SECS CMD       poll a shell command (as root) until it succeeds
  # comment
"""
import os
import random
import subprocess
import sys
import time

from evdev import AbsInfo, UInput
from evdev import ecodes as e

W, H = int(os.environ.get("VW", 1280)), int(os.environ.get("VH", 800))
USER = os.environ.get("VUSER", "magmat")
UID = int(subprocess.run(["id", "-u", USER], capture_output=True, text=True).stdout.strip() or 1000)

SHIFTED = {'_': '-', '+': '=', '{': '[', '}': ']', ':': ';', '"': "'", '<': ',', '>': '.',
           '?': '/', '|': '\\', '~': '`', '!': '1', '@': '2', '#': '3', '$': '4', '%': '5',
           '^': '6', '&': '7', '*': '8', '(': '9', ')': '0'}
PLAIN = {'-': e.KEY_MINUS, '=': e.KEY_EQUAL, '[': e.KEY_LEFTBRACE, ']': e.KEY_RIGHTBRACE,
         ';': e.KEY_SEMICOLON, "'": e.KEY_APOSTROPHE, ',': e.KEY_COMMA, '.': e.KEY_DOT,
         '/': e.KEY_SLASH, '\\': e.KEY_BACKSLASH, '`': e.KEY_GRAVE, ' ': e.KEY_SPACE,
         '\n': e.KEY_ENTER, '\t': e.KEY_TAB}
NAMES = {"super": e.KEY_LEFTMETA, "ctrl": e.KEY_LEFTCTRL, "alt": e.KEY_LEFTALT, "shift": e.KEY_LEFTSHIFT,
         "return": e.KEY_ENTER, "enter": e.KEY_ENTER, "escape": e.KEY_ESC, "esc": e.KEY_ESC,
         "tab": e.KEY_TAB, "space": e.KEY_SPACE, "backspace": e.KEY_BACKSPACE, "delete": e.KEY_DELETE,
         "up": e.KEY_UP, "down": e.KEY_DOWN, "left": e.KEY_LEFT, "right": e.KEY_RIGHT,
         "home": e.KEY_HOME, "end": e.KEY_END, "pageup": e.KEY_PAGEUP, "pagedown": e.KEY_PAGEDOWN,
         "print": e.KEY_SYSRQ}


def keycode(ch):
    if ch.isalpha():
        return getattr(e, "KEY_" + ch.upper()), ch.isupper()
    if ch.isdigit():
        return getattr(e, "KEY_" + ch), False
    if ch in SHIFTED:
        return keycode(SHIFTED[ch])[0], True
    return PLAIN[ch], False


def name_code(n):
    n = n.lower()
    if n in NAMES:
        return NAMES[n]
    if n.startswith("f") and n[1:].isdigit():
        return getattr(e, "KEY_" + n.upper())
    if len(n) == 1:
        return keycode(n)[0]
    return getattr(e, "KEY_" + n.upper())


class Director:
    def __init__(self):
        keys = [c for c in e.keys if isinstance(c, int) and 1 <= c < 0x100]
        self.kbd = UInput({e.EV_KEY: keys}, name="magma-director-kbd")
        self.ptr = UInput({e.EV_KEY: [e.BTN_LEFT, e.BTN_RIGHT, e.BTN_MIDDLE],
                           e.EV_ABS: [(e.ABS_X, AbsInfo(0, 0, W - 1, 0, 0, 0)),
                                      (e.ABS_Y, AbsInfo(0, 0, H - 1, 0, 0, 0))],
                           e.EV_REL: [e.REL_WHEEL]},
                          name="magma-director-tablet")
        self.x, self.y = W // 2, H // 2
        time.sleep(1.2)                       # let the compositor pick the devices up

    # pointer
    def _abs(self, x, y):
        self.ptr.write(e.EV_ABS, e.ABS_X, int(max(0, min(W - 1, x))))
        self.ptr.write(e.EV_ABS, e.ABS_Y, int(max(0, min(H - 1, y))))
        self.ptr.syn()

    def move(self, x, y, secs=0.55):
        x0, y0 = self.x, self.y
        steps = max(2, int(secs * 90))
        # slight arc, like a real hand
        bend = random.uniform(-0.12, 0.12)
        for i in range(1, steps + 1):
            u = i / steps
            s = 3 * u * u - 2 * u * u * u
            px = x0 + (x - x0) * s - (y - y0) * bend * s * (1 - s) * 2
            py = y0 + (y - y0) * s + (x - x0) * bend * s * (1 - s) * 2
            self._abs(px, py)
            time.sleep(secs / steps)
        self.x, self.y = x, y
        self._abs(x, y)

    def button(self, btn="left", value=None):
        code = {"left": e.BTN_LEFT, "right": e.BTN_RIGHT, "middle": e.BTN_MIDDLE}[btn]
        vals = [1, 0] if value is None else [value]
        for v in vals:
            self.ptr.write(e.EV_KEY, code, v)
            self.ptr.syn()
            time.sleep(0.07)

    def scroll(self, n):
        for _ in range(abs(n)):
            self.ptr.write(e.EV_REL, e.REL_WHEEL, 1 if n > 0 else -1)
            self.ptr.syn()
            time.sleep(0.09)

    # keyboard
    def press(self, code, v):
        self.kbd.write(e.EV_KEY, code, v)
        self.kbd.syn()

    def combo(self, spec):
        codes = [name_code(k) for k in spec.split("+")]
        for c in codes:
            self.press(c, 1)
            time.sleep(0.03)
        time.sleep(0.06)
        for c in reversed(codes):
            self.press(c, 0)
            time.sleep(0.03)

    def type(self, text, cps=13.0):
        for ch in text:
            code, shift = keycode(ch)
            if shift:
                self.press(e.KEY_LEFTSHIFT, 1)
            self.press(code, 1)
            time.sleep(0.012)
            self.press(code, 0)
            if shift:
                self.press(e.KEY_LEFTSHIFT, 0)
            d = 1 / cps * random.uniform(0.55, 1.5)
            if ch == " ":
                d *= 1.3
            time.sleep(d)

    def run(self, cmd):
        rt = f"/run/user/{UID}"
        wl = sorted(f for f in os.listdir(rt) if f.startswith("wayland-") and not f.endswith(".lock"))
        env = (f"XDG_RUNTIME_DIR=/run/user/{UID} WAYLAND_DISPLAY={wl[0] if wl else 'wayland-0'} "
               f"DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/{UID}/bus")
        sock = [f for f in os.listdir(f"/run/user/{UID}") if f.startswith("magma-wm.") and f.endswith(".sock")]
        if sock:
            env += f" MAGMA_WM_SOCK=/run/user/{UID}/{sock[0]}"
        hypr = f"/run/user/{UID}/hypr"
        if os.path.isdir(hypr) and os.listdir(hypr):
            env += f" HYPRLAND_INSTANCE_SIGNATURE={sorted(os.listdir(hypr))[-1]}"
        subprocess.Popen(["runuser", "-u", USER, "--", "sh", "-c", f"env {env} {cmd} >/dev/null 2>&1 &"])

    def play(self, lines):
        for raw in lines:
            line = raw.rstrip("\n")
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            cmd, _, arg = line.strip().partition(" ")
            a = arg.split()
            if cmd == "move":
                self.move(float(a[0]), float(a[1]), float(a[2]) if len(a) > 2 else 0.55)
            elif cmd == "click":
                self.button(a[0] if a else "left")
            elif cmd == "dclick":
                self.button()
                time.sleep(0.05)
                self.button()
            elif cmd == "down":
                self.button(a[0] if a else "left", 1)
            elif cmd == "up":
                self.button(a[0] if a else "left", 0)
            elif cmd == "drag":
                self.button("left", 1)
                self.move(float(a[0]), float(a[1]), float(a[2]) if len(a) > 2 else 0.7)
                self.button("left", 0)
            elif cmd == "scroll":
                self.scroll(int(a[0]))
            elif cmd == "type":
                self.type(arg.replace("\\n", "\n"))
            elif cmd == "fast":
                self.type(arg.replace("\\n", "\n"), cps=30)
            elif cmd == "key":
                self.combo(arg.strip())
            elif cmd == "hold":
                self.press(name_code(arg.strip()), 1)
            elif cmd == "release":
                self.press(name_code(arg.strip()), 0)
            elif cmd == "run":
                self.run(arg)
            elif cmd == "sleep":
                time.sleep(float(a[0]))
            elif cmd == "waitcmd":          # waitcmd SECS SHELL...: poll until it succeeds
                limit = time.time() + float(a[0])
                sh = arg.split(None, 1)[1]
                while time.time() < limit and subprocess.run(["sh", "-c", sh]).returncode:
                    time.sleep(0.5)
            else:
                print("unknown:", line, file=sys.stderr)


def daemon(queue="/tmp/vinq"):
    """Keep one set of virtual devices for a whole session: play every QUEUE/*.txt, then
    rename it to *.done (adding and removing uinput devices for each scene upsets libseat)."""
    import glob
    os.makedirs(queue, exist_ok=True)
    os.chmod(queue, 0o777)
    d = Director()
    while True:
        for f in sorted(glob.glob(os.path.join(queue, "*.txt"))):
            try:
                d.play(open(f).readlines())
            except Exception as ex:          # keep the daemon alive
                print("scene failed:", f, ex, file=sys.stderr)
            os.rename(f, f + ".done")
        time.sleep(0.1)


if __name__ == "__main__":
    if len(sys.argv) > 1 and sys.argv[1] == "--daemon":
        daemon()
    src = sys.stdin if len(sys.argv) < 2 or sys.argv[1] == "-" else open(sys.argv[1])
    Director().play(src.readlines())
