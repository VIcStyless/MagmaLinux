#!/usr/bin/env bash
# Switch on Magma AI: store an Anthropic API key as a Fly secret (never on disk, never in chat).
# Get a key at https://console.anthropic.com/settings/keys (Claude Console account; pay-as-you-go).
set -euo pipefail
FLY=${FLY:-$(command -v flyctl || echo "$HOME/.fly/bin/flyctl")}
read -rsp "Anthropic API key (input hidden): " KEY; echo
[[ $KEY == sk-ant-* ]] || { echo "That doesn't look like an Anthropic API key (sk-ant-…)."; exit 1; }
printf 'ANTHROPIC_API_KEY=%s\n' "$KEY" | "$FLY" secrets import -a magma-discord
echo "Done — the bots restart with Magma AI switched on (/ask, @Magma, #ask-ai)."
echo "Limits: 20 questions per member per day, 400 per server per day."
echo "Change them with: $FLY secrets set AI_USER_DAILY=30 AI_SERVER_DAILY=600 -a magma-discord"
