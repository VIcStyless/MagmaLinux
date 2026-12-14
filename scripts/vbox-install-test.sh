#!/usr/bin/env bash
# Automated end-to-end install test in VirtualBox (VM made by test-vbox.sh).
# Boots the ISO, drives Calamares with xdotool (it runs on XWayland) and
# follows the install log. Click coordinates match the default 1280x800
# live desktop. The target disk must be empty (use: test-vbox.sh --fresh).
#
#   scripts/vbox-install-test.sh [modes...]     modes: cyber gaming lite vm
# Daily Use is always selected (installer default) and the desktop is Plasma+Hyprland.
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
VM=${MAGMA_VM:-MagmaLinux-Test}
SHOTS=$ROOT/out/install-test
mkdir -p "$SHOTS"

run() { VBoxManage guestcontrol "$VM" run --username liveuser --password "" --timeout 300000 -- /bin/bash -c "$1"; }
xdo() { run "set -a; . /tmp/sess.env; set +a; xdotool $1" >/dev/null 2>&1 || true; sleep "${2:-2}"; }
shot() { VBoxManage controlvm "$VM" screenshotpng "$SHOTS/$1.png"; }
key() { "$ROOT/scripts/test-vbox.sh" --key "$@"; }
NEXT="mousemove 1069 706 click 1"

echo ":: booting live system"
"$ROOT/scripts/test-vbox.sh" >/dev/null
for _ in $(seq 1 80); do
    VBoxManage guestproperty get "$VM" /VirtualBox/GuestInfo/OS/LoggedInUsers 2>/dev/null | grep -q 'Value: [1-9]' && break
    sleep 3
done
sleep 12
shot 00-live-desktop

echo ":: launching the installer"
run 'pid=$(pgrep -u liveuser -x plasmashell); tr "\0" "\n" </proc/$pid/environ |
       grep -E "^(DISPLAY|WAYLAND_DISPLAY|XAUTHORITY|XDG_RUNTIME_DIR|DBUS_SESSION_BUS_ADDRESS|XDG_SESSION_TYPE)=" >/tmp/sess.env
     sudo pacman -Sy --noconfirm xdotool >/dev/null 2>&1
     set -a; . /tmp/sess.env; set +a; setsid -f magma-install >/tmp/install.log 2>&1 </dev/null; sleep 12'
xdo "$NEXT"
# KDE asks once whether xdotool may control input: tick "always allow" + Allow
key space tab tab space
sleep 2
shot 01-welcome
for _ in 1 2 3; do xdo "$NEXT"; done          # location, keyboard, bootloader (Limine)
shot 02-partitions
xdo "mousemove 403 148 click 1" 3              # Erase disk
xdo "$NEXT" 3
xdo "mousemove 358 140 click 1"                # Plasma + Hyprland
xdo "$NEXT" 3
for m in "$@"; do
    case $m in
        nocompat) xdo "mousemove 321 241 click 1" ;;   # Android & Windows is on by default
        cyber) xdo "mousemove 321 262 click 1" ;;
        gaming) xdo "mousemove 321 283 click 1" ;;
        winvm) xdo "mousemove 321 304 click 1" ;;
        lite) xdo "mousemove 321 325 click 1" ;;
        vm) xdo "mousemove 321 346 click 1" ;;
    esac
done
shot 03-modes
xdo "$NEXT" 3
xdo "mousemove 388 137 click 1 type --delay 40 'Magma Tester'"
xdo "mousemove 388 314 click 1 type --delay 40 'magmatest123'"
xdo "mousemove 594 314 click 1 type --delay 40 'magmatest123'"
shot 04-users
xdo "$NEXT" 3
shot 05-summary
xdo "mousemove 1064 706 click 1" 3              # Install
xdo "mousemove 708 399 click 1" 10              # Install now
shot 06-installing

echo ":: installing (user magmat / password magmatest123)"
for i in $(seq 1 240); do
    log=$(run 'sudo tail -c 3000 /root/.cache/calamares/session.log' 2>/dev/null || true)
    if grep -qE 'Installation failed|completion: failed' <<<"$log"; then
        shot 99-failed
        run 'sudo cat /root/.cache/calamares/session.log' >"$SHOTS/session.log" 2>/dev/null || true
        grep -E 'ERROR|details' <<<"$log" | tail -5
        echo ":: FAILED — full log: sudo less /root/.cache/calamares/session.log (in the VM)"
        exit 1
    fi
    if grep -q 'completion: succeeded' <<<"$log"; then
        sleep 15
        shot 07-finished
        run 'sudo cat /root/.cache/calamares/session.log' >"$SHOTS/session.log" 2>/dev/null || true
        echo ":: installation finished after ~$((i * 15))s"
        exit 0
    fi
    sleep 15
done
echo ":: timed out"
exit 1
