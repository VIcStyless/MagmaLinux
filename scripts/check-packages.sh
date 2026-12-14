#!/usr/bin/env bash
# Report every package name (args, or files given with -f) that the
# configured repos do not provide. Exit 1 if anything is missing.
#   scripts/check-packages.sh nmap foo bar
#   scripts/check-packages.sh -f archiso/packages.x86_64
set -euo pipefail
pkgs=()
while (($#)); do
    if [[ $1 == -f ]]; then
        shift
        mapfile -t -O "${#pkgs[@]}" pkgs < <(sed -e 's/#.*//' -e '/^\s*$/d' "$1" | tr -s ' ' '\n' | sed '/^$/d')
    else
        pkgs+=("$1")
    fi
    shift
done
# local magma-* packages are built by us, skip them
mapfile -t pkgs < <(printf '%s\n' "${pkgs[@]}" | grep -v '^magma-' | sort -u)
missing=()
for p in "${pkgs[@]}"; do
    LANG=C pacman -Sp --print-format '%n' "$p" &>/dev/null || missing+=("$p")
done
if ((${#missing[@]})); then
    printf 'MISSING: %s\n' "${missing[@]}"
    exit 1
fi
echo "all ${#pkgs[@]} packages found"
