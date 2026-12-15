#!/usr/bin/env bash
# Record a scene from inside the VM with wf-recorder (wlroots screencopy):  grec.sh NAME scene.txt
# VirtualBox's own recorder queues frames in RAM when the host CPU is busy, so we capture in the guest.
set -euo pipefail
VM=${MAGMA_VM:-MagmaLinux-Test}
OUT=${FOOTAGE:-$HOME/Vídeos/MagmaTikTok/footage}
U=${VUSER:-magmat} P=${VPASS:-magmatest123}
HERE=$(cd "$(dirname "$0")" && pwd)
name=$1 scene=$2
g() { VBoxManage guestcontrol "$VM" run --username "$U" --password "$P" --timeout 900000 -- "$@"; }
VBoxManage guestcontrol "$VM" copyto --username "$U" --password "$P" --target-directory /tmp/ \
    "$HERE/vin.py" "$(realpath "$scene")" >/dev/null
ENV='export XDG_RUNTIME_DIR=/run/user/$(id -u); export WAYLAND_DISPLAY=$(cd $XDG_RUNTIME_DIR && ls wayland-? | head -1)'
g /bin/sh -c "$ENV; rm -f /tmp/rec.mp4; (setsid wf-recorder -y -f /tmp/rec.mp4 -c libx264 --framerate 30 \
    -p preset=ultrafast -p crf=17 -p tune=animation >/tmp/rec.log 2>&1 &) ; sleep 1.5; pgrep -x wf-recorder >/dev/null"
# one persistent director per session (see vin.py --daemon)
g /bin/sh -c "echo '$P' | sudo -S -p '' sh -c 'systemctl is-active -q vin || systemd-run -q --unit=vin python3 /tmp/vin.py --daemon'; sleep 0.3"
g /bin/sh -c "cp /tmp/$(basename "$scene") /tmp/vinq/$name.tmp && mv /tmp/vinq/$name.tmp /tmp/vinq/$name.txt; mkdir -p /tmp/vinq/done; while [ ! -e /tmp/vinq/$name.txt.done ]; do sleep 0.3; done; mv -f /tmp/vinq/$name.txt.done /tmp/vinq/done/"
g /bin/sh -c "pkill -INT -x wf-recorder; for i in \$(seq 40); do pgrep -x wf-recorder >/dev/null || break; sleep 0.5; done; ls -la /tmp/rec.mp4"
VBoxManage guestcontrol "$VM" copyfrom --username "$U" --password "$P" --target-directory "$OUT/" /tmp/rec.mp4 >/dev/null
mv -f "$OUT/rec.mp4" "$OUT/$name.mp4"
echo "recorded $OUT/$name.mp4 ($(ffprobe -v error -show_entries format=duration -of csv=p=0 "$OUT/$name.mp4")s)"
