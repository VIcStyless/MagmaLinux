#!/usr/bin/env bash
# Build every magma-* package into the local pacman repo out/repo (no root needed).
set -euo pipefail
ROOT=$(cd "$(dirname "$0")/.." && pwd)
REPO=$ROOT/out/repo
GEN=$ROOT/branding/generated

msg() { printf '\e[38;2;255;106;0m==>\e[0m \e[1m%s\e[0m\n' "$*"; }

msg "Generating brand assets"
python3 "$ROOT/branding/generate.py" >/dev/null

msg "Generating installer package groups from the mode definitions"
python3 "$ROOT/scripts/gen-netinstall.py"

msg "Staging assets"
for p in magma-branding magma-installer magma-terminal magma-store magma-desktop; do
    rm -rf "$ROOT/packages/$p/assets"
    mkdir -p "$ROOT/packages/$p/assets"
    cp "$GEN"/*.png "$GEN"/*.svg "$GEN"/*.gif "$GEN"/*.ansi "$ROOT/packages/$p/assets/"
    cp -r "$GEN/icons" "$ROOT/packages/$p/assets/icons"
done
# desktop previews for the installer's "Desktop" page
rm -f "$ROOT"/packages/magma-installer/assets/desktop-*.png
for d in magma:"Magma Desktop" plasma:"KDE Plasma" hyprland:"Hyprland (Magma preset)" all:"All three desktops"; do
    magick "$GEN/boot-background.png" -resize 640x360 \
        -gravity south -fill '#f0e6e0' -font Inter-Display-Bold -pointsize 34 -annotate +0+36 "${d#*:}" \
        "$ROOT/packages/magma-installer/assets/desktop-${d%%:*}.png" 2>/dev/null ||
    magick "$GEN/boot-background.png" -resize 640x360 \
        "$ROOT/packages/magma-installer/assets/desktop-${d%%:*}.png"
done

for b in limine:"Limine" grub:"GRUB" systemd:"systemd-boot"; do
    magick "$GEN/boot-background.png" -resize 640x360 -fill '#000000a0' -draw 'rectangle 0,0 640,360' \
        -gravity center -fill '#ff8a32' -font Inter-Display-Bold -pointsize 40 -annotate +0+0 "${b#*:}" \
        "$ROOT/packages/magma-installer/assets/boot-${b%%:*}.png" 2>/dev/null ||
    magick "$GEN/boot-background.png" -resize 640x360 "$ROOT/packages/magma-installer/assets/boot-${b%%:*}.png"
done

mkdir -p "$REPO" "$ROOT/.cache/makepkg"
rm -f "$REPO"/*.pkg.tar.* "$REPO"/magma.db* "$REPO"/magma.files*
# sign with the Magma key when it is available (see README: package signing)
SIGN=()
export GNUPGHOME=${MAGMA_GNUPGHOME:-$HOME/.local/share/magma-signing/gnupg}
KEY=${MAGMA_GPGKEY:-3A55D1B6A486E84DA3FA560293F7E8E32CC3EA5E}
if gpg --list-secret-keys "$KEY" >/dev/null 2>&1; then
    SIGN=(--sign)
    export GPGKEY=$KEY
    msg "Signing packages with $KEY"
else
    msg "Signing key not found — packages will be UNSIGNED"
fi

# magma-wm is C: it needs the wlroots 0.20 headers. Use the system ones, or unpack the
# packages into a cache "sysroot" (no root, nothing installed on the host).
if ! pkg-config --exists wlroots-0.20 2>/dev/null || [[ ! -d /usr/share/wlr-protocols ]]; then
    SYSROOT=$ROOT/.cache/wlr-sysroot
    if [[ ! -f $SYSROOT/usr/lib/pkgconfig/wlroots-0.20.pc || ! -d $SYSROOT/usr/share/wlr-protocols ]]; then
        msg "Fetching wlroots 0.20 headers for magma-wm"
        mkdir -p "$SYSROOT" "$ROOT/.cache/wlr-dl"
        for url in $(pacman -Sp wlroots0.20 wlr-protocols 2>/dev/null); do
            f=$ROOT/.cache/wlr-dl/$(basename "$url")
            case $url in file://*) cp "${url#file://}" "$f" ;; *) [[ -f $f ]] || curl -sfL -o "$f" "$url" ;; esac
            bsdtar -xf "$f" -C "$SYSROOT" usr
        done
    fi
    export MAGMA_WLR_SYSROOT=$SYSROOT
fi

for pkg in magma-keyring magma-ai magma-wm magma-branding magma-opsec magma-modes magma-compat magma-terminal magma-desktop magma-store magma-winvm vesper-launcher magma-hyprland magma-welcome magma-installer magma-base; do
    msg "Building $pkg"
    (
        cd "$ROOT/packages/$pkg"
        PKGDEST=$REPO BUILDDIR=$ROOT/.cache/makepkg SRCDEST=$ROOT/.cache/makepkg \
            PKGEXT=.pkg.tar.zst makepkg --force --nodeps --clean --cleanbuild --noconfirm "${SIGN[@]}" >/dev/null
    )
done

msg "Indexing repository"
if ((${#SIGN[@]})); then
    repo-add -q --sign --key "$KEY" "$REPO/magma.db.tar.gz" "$REPO"/*.pkg.tar.zst
else
    repo-add -q "$REPO/magma.db.tar.gz" "$REPO"/*.pkg.tar.zst
fi
ls -1 "$REPO"
