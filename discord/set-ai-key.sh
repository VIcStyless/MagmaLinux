#!/usr/bin/env bash
# Switch on Magma AI: store an AI provider key as a Fly secret (never on disk, never in chat).
#   1) Groq    — FREE, no card:  https://console.groq.com/keys          (recommended)
#   2) Gemini  — FREE, no card:  https://aistudio.google.com/apikey
#   3) Claude  — pay-as-you-go:  https://console.anthropic.com/settings/keys
set -euo pipefail
FLY=${FLY:-$(command -v flyctl || echo "$HOME/.fly/bin/flyctl")}
echo "Which AI?  1) Groq (free)   2) Gemini (free)   3) Claude (paid)"
read -rp "Choice [1]: " C; C=${C:-1}
case $C in
  1) VAR=GROQ_API_KEY;      PRE=gsk_ ;;
  2) VAR=GEMINI_API_KEY;    PRE=AIza ;;
  3) VAR=ANTHROPIC_API_KEY; PRE=sk-ant- ;;
  *) echo "Pick 1, 2 or 3."; exit 1 ;;
esac
read -rsp "API key (input hidden): " KEY; echo
[[ $KEY == "$PRE"* ]] || { echo "That doesn't look like a $VAR (should start with $PRE)."; exit 1; }
# only one provider at a time: drop the others so the choice is unambiguous
for V in GROQ_API_KEY GEMINI_API_KEY ANTHROPIC_API_KEY; do
  [[ $V == "$VAR" ]] && continue
  "$FLY" secrets list -a magma-discord 2>/dev/null | grep -q "^$V " && "$FLY" secrets unset "$V" -a magma-discord --stage >/dev/null
done
printf '%s=%s\n' "$VAR" "$KEY" | "$FLY" secrets import -a magma-discord
echo "Done — the bots restart with Magma AI switched on (/ask, @Magma, #ask-ai)."
echo "Limits: 20 questions per member per day, 400 per server per day (fits the free tiers)."
echo "Change them with: $FLY secrets set AI_USER_DAILY=30 AI_SERVER_DAILY=600 -a magma-discord"
