#!/usr/bin/env bash
# Build the Magma Linux ISO.
#
#   ./build.sh            build packages + ISO (rootless, uses user namespaces)
#   ./build.sh --iso-only reuse out/repo, only rebuild the ISO
#   ./build.sh --clean    remove the work directory first (full rebuild)
#
# Output: out/magma-linux-YYYY.MM.DD-x86_64.iso
set -euo pipefail

ROOT=$(cd "$(dirname "$0")" && pwd)
CACHE=$ROOT/.cache
PROFILE=$CACHE/profile
WORK=$CACHE/work
OUT=$ROOT/out
TOOLS=$ROOT/.tools

msg() { printf '\e[38;2;255;106;0m==>\e[0m \e[1m%s\e[0m\n' "$*"; }
die() { printf '\e[31m==> ERROR:\e[0m %s\n' "$*" >&2; exit 1; }

iso_only=0 clean=0
for a in "$@"; do
    case $a in
        --iso-only) iso_only=1 ;;
        --clean) clean=1 ;;
        -h | --help) sed -n '2,9p' "$0"; exit 0 ;;
        *) die "unknown option $a" ;;
    esac
done

# ------------------------------------------------------------------ tools
# Prefer the system archiso; otherwise unpack archiso + helpers into .tools
# (no root needed), so the build works on any Arch-based host.
ensure_tools() {
    local need=()
    command -v mkarchiso >/dev/null || need+=(archiso)
    command -v pacstrap >/dev/null || need+=(arch-install-scripts)
    command -v mksquashfs >/dev/null || need+=(squashfs-tools)
    ((${#need[@]})) || return 0
    if [[ -x $TOOLS/usr/bin/mkarchiso && -x $TOOLS/usr/bin/pacstrap && -x $TOOLS/usr/bin/mksquashfs ]]; then
        export PATH="$TOOLS/usr/bin:$PATH"
        return 0
    fi
    msg "Fetching build tools locally: ${need[*]}"
    mkdir -p "$TOOLS/pkgs"
    local p url
    for p in archiso arch-install-scripts squashfs-tools; do
        url=$(pacman -Sp "$p" 2>/dev/null | tail -1)
        [[ $url == http* ]] || die "cannot resolve a download URL for $p (pacman -Sy first?)"
        curl -fsSL -o "$TOOLS/pkgs/${url##*/}" "$url"
        bsdtar -xf "$TOOLS/pkgs/${url##*/}" -C "$TOOLS" --exclude '.PKGINFO' --exclude '.BUILDINFO' \
            --exclude '.MTREE' --exclude '.INSTALL'
    done
    export PATH="$TOOLS/usr/bin:$PATH"
}

for b in xorriso mkfs.fat mcopy unshare bsdtar makepkg repo-add python3 rsvg-convert magick; do
    command -v "$b" >/dev/null || die "missing host tool: $b (install libisoburn dosfstools mtools util-linux libarchive pacman python librsvg imagemagick)"
done
ensure_tools
grep -q '^\[cachyos\]' /etc/pacman.conf || die "the host needs the CachyOS repositories (and cachyos-keyring)"

# ------------------------------------------------------------------ packages
if ((!iso_only)) || [[ ! -f $OUT/repo/magma.db.tar.gz ]]; then
    "$ROOT/scripts/build-packages.sh"
else
    python3 "$ROOT/scripts/gen-netinstall.py" >/dev/null
fi

# ------------------------------------------------------------------ profile
msg "Preparing the archiso profile"
rm -rf "$PROFILE"
mkdir -p "$PROFILE" "$CACHE/pkg" "$OUT"
# our own packages are rebuilt without version bumps: never reuse cached copies
rm -f "$CACHE"/pkg/magma-* "$CACHE"/pkg/vesper-launcher-*
cp -a "$ROOT/archiso/." "$PROFILE/"

# live package list = base list + everything an installed system gets
{
    sed -e 's/#.*//' -e '/^\s*$/d' "$ROOT/archiso/packages.base"
    python3 - "$ROOT" <<'PY'
import sys, importlib.util
from pathlib import Path
root = Path(sys.argv[1])
spec = importlib.util.spec_from_file_location("g", root / "scripts/gen-netinstall.py")
g = importlib.util.module_from_spec(spec); spec.loader.exec_module(g)
print("\n".join(g.ESSENTIALS + g.MAGMA + g.PLASMA + g.HYPRLAND))
PY
} | sort -u >"$PROFILE/packages.x86_64"
rm -f "$PROFILE/packages.base" "$PROFILE/pinned-packages"
msg "$(wc -l <"$PROFILE/packages.x86_64") packages in the live image"

# the [magma] repo travels on the medium so the installer can pacstrap it
mkdir -p "$PROFILE/airootfs/opt/magma-repo"
cp "$OUT"/repo/*.pkg.tar.zst "$OUT"/repo/*.pkg.tar.zst.sig "$PROFILE/airootfs/opt/magma-repo/"
# optional extras (Magma AI) are never on the medium: they come from the online repo only
rm -f "$PROFILE"/airootfs/opt/magma-repo/magma-ai-*
repo-add -q "$PROFILE/airootfs/opt/magma-repo/magma.db.tar.gz" "$PROFILE"/airootfs/opt/magma-repo/*.pkg.tar.zst

# packages pinned to older versions for the live image (see archiso/pinned-packages)
PIN=$CACHE/pinned
mkdir -p "$PIN"
rm -f "$PIN"/magma-pin.*
pinned=()
while read -r url; do
    [[ -z $url || $url == \#* ]] && continue
    f=$PIN/${url##*/}
    [[ -f $f ]] || curl -fsSL -o "$f" "$url" || die "download failed: $url"
    [[ -f $f.sig ]] || curl -fsSL -o "$f.sig" "$url.sig" || die "download failed: $url.sig"
    pinned+=("$f")
done <"$ROOT/archiso/pinned-packages"
pin_repo=""
if ((${#pinned[@]})); then
    repo-add -q "$PIN/magma-pin.db.tar.gz" "${pinned[@]}"
    pin_repo="[magma-pin]
SigLevel = PackageRequired DatabaseOptional
Server = file://$PIN"
    msg "Pinned for the live image: $(printf '%s ' "${pinned[@]##*/}")"
fi

# a readable copy of the host keyring (rootless pacman can't read root-only files)
if ((EUID != 0)); then
    rm -rf "$CACHE/gnupg"
    mkdir -p "$CACHE/gnupg"
    for f in pubring.kbx pubring.gpg trustdb.gpg gpg.conf tofu.db; do
        [[ -r /etc/pacman.d/gnupg/$f ]] && cp "/etc/pacman.d/gnupg/$f" "$CACHE/gnupg/"
    done
    chmod 700 "$CACHE/gnupg"
    gpgdir="GPGDir = $CACHE/gnupg/"
else
    gpgdir=""
fi

cat >"$PROFILE/pacman.conf" <<EOF
[options]
Architecture = x86_64
CacheDir = $CACHE/pkg/
CacheDir = /var/cache/pacman/pkg/
$gpgdir
ParallelDownloads = 10
SigLevel = Required DatabaseOptional
LocalFileSigLevel = Optional

$pin_repo

[magma]
# our own freshly built files; the signature is verified on the live/installed systems
SigLevel = Never
Server = file://$OUT/repo

[cachyos]
Include = /etc/pacman.d/cachyos-mirrorlist

[core]
Include = /etc/pacman.d/mirrorlist

[extra]
Include = /etc/pacman.d/mirrorlist

[multilib]
Include = /etc/pacman.d/mirrorlist
EOF

# ------------------------------------------------------------------ build
if ((clean)); then
    msg "Removing old work directory"
    if [[ -d $WORK ]]; then unshare --map-auto --map-root-user rm -rf "$WORK" 2>/dev/null || rm -rf "$WORK"; fi
fi
# mkarchiso refuses to reuse a finished work dir; drop its stamps but keep downloads
if [[ -d $WORK ]]; then
    unshare --map-auto --map-root-user rm -rf "$WORK" 2>/dev/null || true
fi

msg "Building the ISO (this takes a while)"
SOURCE_DATE_EPOCH=${SOURCE_DATE_EPOCH:-$(date +%s)} \
    mkarchiso -v -w "$WORK" -o "$OUT" "$PROFILE"

# the work dir is ~10 GB and rebuilt from scratch next time
unshare --map-auto --map-root-user rm -rf "$WORK" 2>/dev/null || true

iso=$(ls -t "$OUT"/magma-linux-*.iso | head -1)
(cd "$OUT" && sha256sum "${iso##*/}" >"${iso##*/}.sha256")
msg "Done: $iso ($(du -h "$iso" | cut -f1))"
