#!/usr/bin/env bash
# ==============================================================================
# Script: cheat_sh.sh
# Beskrivelse: Hurtig CLI-genvej til https://cheat.sh direkte fra terminalen
# Brug:
#   ./cheat_sh.sh docker
#   ./cheat_sh.sh bash for loop
#   ./cheat_sh.sh python read json
#   ./cheat_sh.sh yaml :learn
# ==============================================================================

set -euo pipefail

if [[ $# -eq 0 || "${1:-}" == "-h" || "${1:-}" == "--help" ]]; then
  cat <<'EOF'
Brug: cheat_sh.sh <emne> [spørgsmål...]

Eksempler:
  cheat_sh.sh docker
  cheat_sh.sh tar
  cheat_sh.sh bash for loop
  cheat_sh.sh python read json
  cheat_sh.sh tar~compress
  cheat_sh.sh yaml :learn
EOF
  exit 0
fi

topic="$1"
shift

if [[ $# -eq 0 ]]; then
  query="$topic"
else
  rest=$(IFS=+; echo "$*")
  query="${topic}/${rest}"
fi

exec curl -sS "https://cheat.sh/${query}"
