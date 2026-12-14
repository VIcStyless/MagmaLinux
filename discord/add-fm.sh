#!/usr/bin/env bash
# Add the separate "Magma FM" music bot. Without it, the music commands run on the Magma bot.
#  1. https://discord.com/developers/applications -> New Application "Magma FM"
#     (icon: avatars/magma-fm.png, banner: avatars/magma-fm-banner.png) -> Bot -> Reset Token
#  2. run this script and paste the token
set -euo pipefail
FLY=${FLY:-$(command -v flyctl || echo "$HOME/.fly/bin/flyctl")}
read -rsp "Magma FM bot token (input hidden): " TOKEN; echo
app_id() {  # the first part of a bot token is the base64 of the bot's user/application id
    local part=${1%%.*}
    while (( ${#part} % 4 )); do part+="="; done
    printf '%s' "$part" | tr '_-' '/+' | base64 -d 2>/dev/null
}
APP_ID=$(app_id "$TOKEN" || true)
[[ $APP_ID =~ ^[0-9]+$ ]] || { echo "That doesn't look like a bot token."; exit 1; }
printf 'FM_TOKEN=%s\n' "$TOKEN" | "$FLY" secrets import -a magma-discord
# View Channels, Send Messages, Embed Links, Attach Files, Read History, Connect, Speak, Use Voice Activity
echo "Invite Magma FM: https://discord.com/oauth2/authorize?client_id=$APP_ID&scope=bot+applications.commands&permissions=36817920"
