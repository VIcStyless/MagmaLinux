#!/usr/bin/env bash
# Boot the newest Magma Linux ISO in a VirtualBox VM.
#
#   scripts/test-vbox.sh [--bios] [--headless] [--fresh] [iso]
#   scripts/test-vbox.sh --shot file.png      screenshot of the running VM
#   scripts/test-vbox.sh --type "text"        type text into the VM
#   scripts/test-vbox.sh --key enter|tab|esc|super ...
#   scripts/test-vbox.sh --stop               power the VM off
#   scripts/test-vbox.sh --boot-disk          eject the ISO (boot the installed system)
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
VM=${MAGMA_VM:-MagmaLinux-Test}
DISK_GB=${MAGMA_DISK_GB:-40}
RAM_MB=${MAGMA_RAM_MB:-6144}
CPUS=${MAGMA_CPUS:-3}

firmware=efi type=gui fresh=0 iso=""

key() {
    # make/break scancodes for a few useful keys
    case $1 in
        enter) echo "1c 9c" ;;
        tab) echo "0f 8f" ;;
        esc) echo "01 81" ;;
        space) echo "39 b9" ;;
        down) echo "e0 50 e0 d0" ;;
        up) echo "e0 48 e0 c8" ;;
        left) echo "e0 4b e0 cb" ;;
        right) echo "e0 4d e0 cd" ;;
        super) echo "e0 5b e0 db" ;;
        alt-n) echo "38 31 b1 b8" ;;
        alt-i) echo "38 17 97 b8" ;;
        alt-f4) echo "38 3e be b8" ;;
        ctrl-alt-t) echo "1d 38 14 94 b8 9d" ;;
        super-enter) echo "e0 5b 1c 9c e0 db" ;;
        super-t) echo "e0 5b 14 94 e0 db" ;;
        super-f1) echo "e0 5b 3b bb e0 db" ;;
        super-2) echo "e0 5b 03 83 e0 db" ;;
        super-1) echo "e0 5b 02 82 e0 db" ;;
        *) echo "unknown key $1" >&2; exit 2 ;;
    esac
}

case ${1:-} in
    --shot) VBoxManage controlvm "$VM" screenshotpng "${2:-$ROOT/out/vm-shot.png}"; exit ;;
    --type) VBoxManage controlvm "$VM" keyboardputstring "$2"; exit ;;
    --key) shift; for k in "$@"; do VBoxManage controlvm "$VM" keyboardputscancode $(key "$k"); sleep 0.3; done; exit ;;
    --stop) VBoxManage controlvm "$VM" poweroff 2>/dev/null || true; exit ;;
    --boot-disk)
        VBoxManage storageattach "$VM" --storagectl SATA --port 1 --device 0 --type dvddrive --medium emptydrive
        exit ;;
esac

while (($#)); do
    case $1 in
        --bios) firmware=bios ;;
        --headless) type=headless ;;
        --fresh) fresh=1 ;;
        *.iso) iso=$1 ;;
        *) echo "unknown option $1" >&2; exit 2 ;;
    esac
    shift
done
[[ -n $iso ]] || iso=$(ls -t "$ROOT"/out/magma-linux-*.iso 2>/dev/null | head -1)
[[ -f $iso ]] || { echo "no ISO found — run ./build.sh first" >&2; exit 1; }

if VBoxManage showvminfo "$VM" >/dev/null 2>&1; then
    VBoxManage controlvm "$VM" poweroff >/dev/null 2>&1 || true
    sleep 2
    if ((fresh)); then
        VBoxManage unregistervm "$VM" --delete
    fi
fi

if ! VBoxManage showvminfo "$VM" >/dev/null 2>&1; then
    echo ":: creating VM $VM ($RAM_MB MB RAM, $CPUS CPUs, $DISK_GB GB disk, $firmware)"
    VBoxManage createvm --name "$VM" --ostype ArchLinux_64 --register >/dev/null
    VBoxManage modifyvm "$VM" --memory "$RAM_MB" --cpus "$CPUS" --firmware "$firmware" \
        --graphicscontroller vmsvga --vram 128 --accelerate-3d on \
        --nic1 nat --mouse usbtablet --usb-xhci on --rtc-use-utc on \
        --clipboard-mode bidirectional --audio-enabled off --boot1 dvd --boot2 disk
    dir=$(dirname "$(VBoxManage showvminfo "$VM" --machinereadable | sed -n 's/^CfgFile="\(.*\)"/\1/p')")
    VBoxManage createmedium disk --filename "$dir/$VM.vdi" --size $((DISK_GB * 1024)) --format VDI >/dev/null
    VBoxManage storagectl "$VM" --name SATA --add sata --controller IntelAhci --portcount 2
    VBoxManage storageattach "$VM" --storagectl SATA --port 0 --device 0 --type hdd --medium "$dir/$VM.vdi" --nonrotational on --discard on
fi

VBoxManage storageattach "$VM" --storagectl SATA --port 1 --device 0 --type dvddrive --medium "$iso"
echo ":: booting $(basename "$iso")"
VBoxManage startvm "$VM" --type "$type"
