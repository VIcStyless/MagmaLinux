#!/usr/bin/env bash
# Store the two bot tokens as Fly secrets (typed hidden, never written to disk),
# deploy the bots and print the invite links.
#   discord/setup.sh
set -euo pipefail
cd "$(dirname "$0")"
FLY=${FLY:-$(command -v flyctl || echo "$HOME/.fly/bin/flyctl")}
O=$'\e[38;2;255;106;0m' B=$'\e[1m' N=$'\e[0m'

app_id() {  # the first part of a bot token is the base64 of the bot's user/application id
    local part=${1%%.*}
    while (( ${#part} % 4 )); do part+="="; done
    printf '%s' "$part" | tr '_-' '/+' | base64 -d 2>/dev/null
}

echo "${B}Magma Linux Discord bots${N}"
echo "Paste each token (input is hidden). Get them in https://discord.com/developers/applications → your app → Bot → Reset Token."
read -rsp "  Token of the ${O}Magma${N} bot: " MAGMA_TOKEN; echo
read -rsp "  Token of the ${O}Magma Sentinel${N} bot: " SENTINEL_TOKEN; echo
MAGMA_ID=$(app_id "$MAGMA_TOKEN"); SENTINEL_ID=$(app_id "$SENTINEL_TOKEN")
[[ $MAGMA_ID =~ ^[0-9]{15,22}$ && $SENTINEL_ID =~ ^[0-9]{15,22}$ ]] || { echo "Those don't look like bot tokens." >&2; exit 1; }

if ! "$FLY" apps list 2>/dev/null | grep -q '^ *magma-discord '; then
    "$FLY" apps create magma-discord
fi
printf 'MAGMA_TOKEN=%s\nSENTINEL_TOKEN=%s\n' "$MAGMA_TOKEN" "$SENTINEL_TOKEN" | "$FLY" secrets import --app magma-discord --stage
unset MAGMA_TOKEN SENTINEL_TOKEN
"$FLY" deploy --app magma-discord --ha=false

echo
echo "${B}Invite both bots to your server (open each link and pick the Magma Linux server):${N}"
echo "  1. Magma (builds the server):  https://discord.com/oauth2/authorize?client_id=${MAGMA_ID}&scope=bot%20applications.commands&permissions=8"
echo "  2. Magma Sentinel:             https://discord.com/oauth2/authorize?client_id=${SENTINEL_ID}&scope=bot%20applications.commands&permissions=1099780156598"
echo
echo "Invite Magma first: it creates all channels and roles within a minute."
