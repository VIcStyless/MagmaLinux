#!/usr/bin/env bash
# Record a SHORT scene with VirtualBox's own recorder (for sessions wf-recorder can't capture,
# e.g. KDE Plasma):  vrec.sh NAME scene.txt.  Keep scenes short: VirtualBox queues frames in RAM.
set -euo pipefail
VM=${MAGMA_VM:-MagmaLinux-Test}
OUT=${FOOTAGE:-$HOME/Vídeos/MagmaTikTok/footage}
U=${VUSER:-magmat} P=${VPASS:-magmatest123}
HERE=$(cd "$(dirname "$0")" && pwd)
name=$1 scene=$2
g() { VBoxManage guestcontrol "$VM" run --username "$U" --password "$P" --timeout 900000 -- "$@"; }
VBoxManage guestcontrol "$VM" copyto --username "$U" --password "$P" --target-directory /tmp/ \
    "$HERE/vin.py" "$(realpath "$scene")" >/dev/null
g /bin/sh -c "echo '$P' | sudo -S -p '' sh -c 'systemctl is-active -q vin || systemd-run -q --unit=vin python3 /tmp/vin.py --daemon'; mkdir -p /tmp/vinq/done"
CUR=$(VBoxManage showvminfo "$VM" --machinereadable | sed -n 's/^rec_screen_dest_filename="\(.*\)"/\1/p')
[[ -e $CUR ]] && { echo "refusing to overwrite $CUR" >&2; exit 1; }
VBoxManage controlvm "$VM" recording on
VBoxManage controlvm "$VM" recording start >/dev/null
g /bin/sh -c "cp /tmp/$(basename "$scene") /tmp/vinq/$name.tmp && mv /tmp/vinq/$name.tmp /tmp/vinq/$name.txt; while [ ! -e /tmp/vinq/$name.txt.done ]; do sleep 0.3; done; mv -f /tmp/vinq/$name.txt.done /tmp/vinq/done/"
timeout 90 VBoxManage controlvm "$VM" recording stop
timeout 30 VBoxManage controlvm "$VM" recording off
sleep 1
mv -f "$CUR" "$OUT/$name.webm"
echo "recorded $OUT/$name.webm ($(ffprobe -v error -show_entries format=duration -of csv=p=0 "$OUT/$name.webm")s)"
