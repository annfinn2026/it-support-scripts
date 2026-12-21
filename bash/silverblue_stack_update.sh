#!/usr/bin/env bash
# Samlet opdatering af Fedora Silverblue (OS), Flatpak-apps og Toolbox-containere.
# Virker både fra værtssystemet og inde fra en toolbox.

set -u

# Hvis scriptet køres inde i en toolbox/container (eller uden flatpak/rpm-ostree), kør det på værten
if command -v flatpak-spawn >/dev/null 2>&1 && {
    [ -f /run/.containerenv ] || [ -f /run/.toolboxenv ] || { ! command -v flatpak >/dev/null 2>&1 && ! command -v rpm-ostree >/dev/null 2>&1; }
}; then
    exec flatpak-spawn --host "$0" "$@"
fi

AUTO_YES=1
DO_OS=1
DO_FLATPAK=1
DO_TOOLBOX=1
TOOLBOX_FILTER=""

usage() {
    cat <<'EOF'
Brug: opdater [FLAG]

Opdaterer Fedora Silverblue (rpm-ostree), Flatpak-apps og Toolbox-containere.

Flag:
  -i, --interactive      Spørg før installation (f.eks. ved nye Flatpak-rettigheder)
  --no-os                Spring rpm-ostree (OS) over
  --no-flatpak           Spring Flatpak over
  --no-toolbox           Spring Toolbox-containere over
  -c, --toolbox NAVN     Opdatér kun én bestemt toolbox (f.eks. ai-lab)
  -h, --help             Vis denne hjælp
EOF
}

while [ $# -gt 0 ]; do
    case "$1" in
        -i|--interactive) AUTO_YES=0 ;;
        --no-os)          DO_OS=0 ;;
        --no-flatpak)     DO_FLATPAK=0 ;;
        --no-toolbox)     DO_TOOLBOX=0 ;;
        -c|--toolbox)
            shift
            TOOLBOX_FILTER="${1:-}"
            if [ -z "$TOOLBOX_FILTER" ]; then
                echo "Fejl: --toolbox kræver et container-navn." >&2
                exit 1
            fi
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            echo "Ukendt flag: $1 (brug --help)" >&2
            exit 1
            ;;
    esac
    shift
done

CYAN='\033[1;36m'
GREEN='\033[1;32m'
YELLOW='\033[1;33m'
RED='\033[1;31m'
RESET='\033[0m'

header() {
    printf "\n${CYAN}==> %s${RESET}\n" "$1"
}

ERRORS=0
OS_UPDATED=0

# 1. Flatpak-apps
if [ "$DO_FLATPAK" -eq 1 ] && command -v flatpak >/dev/null 2>&1; then
    header "1/3 Opdaterer Flatpak-apps"
    if [ "$AUTO_YES" -eq 1 ]; then
        flatpak update -y || ERRORS=$((ERRORS + 1))
        flatpak uninstall --unused -y || true
    else
        flatpak update || ERRORS=$((ERRORS + 1))
        flatpak uninstall --unused || true
    fi
fi

# 2. Fedora Silverblue (OS)
if [ "$DO_OS" -eq 1 ] && command -v rpm-ostree >/dev/null 2>&1; then
    header "2/3 Opdaterer Fedora Silverblue (OS)"
    OSTREE_OUT=$(mktemp)
    rpm-ostree upgrade 2>&1 | tee "$OSTREE_OUT"
    if [ "${PIPESTATUS[0]}" -eq 0 ]; then
        if grep -qiE 'Run "systemctl reboot"|Upgraded:|Added:|Removed:' "$OSTREE_OUT"; then
            OS_UPDATED=1
        fi
    else
        ERRORS=$((ERRORS + 1))
    fi
    rm -f "$OSTREE_OUT"
fi

# 3. Toolbox-containere
if [ "$DO_TOOLBOX" -eq 1 ] && command -v toolbox >/dev/null 2>&1; then
    header "3/3 Opdaterer Toolbox-containere"
    if [ -n "$TOOLBOX_FILTER" ]; then
        CONTAINERS="$TOOLBOX_FILTER"
    else
        CONTAINERS=$(toolbox list -c 2>/dev/null | awk 'NR>1 && $2 != "" {print $2}')
    fi

    if [ -z "$CONTAINERS" ]; then
        echo "Ingen toolbox-containere fundet."
    else
        for tb in $CONTAINERS; do
            printf "\n${YELLOW}--> Toolbox: %s${RESET}\n" "$tb"
            if [ "$AUTO_YES" -eq 1 ]; then
                toolbox run -c "$tb" sudo dnf upgrade -y --refresh || ERRORS=$((ERRORS + 1))
            else
                toolbox run -c "$tb" sudo dnf upgrade --refresh || ERRORS=$((ERRORS + 1))
            fi
        done
    fi
fi

printf "\n"
if [ "$ERRORS" -eq 0 ]; then
    printf "${GREEN}✓ Alle opdateringer er gennemført!${RESET}\n"
else
    printf "${RED}⚠ Færdig med %d fejl — tjek outputtet ovenfor.${RESET}\n" "$ERRORS"
fi

if [ "$OS_UPDATED" -eq 1 ]; then
    printf "${YELLOW}💡 En ny Fedora Silverblue OS-opdatering er klar — genstart for at aktivere den.${RESET}\n"
fi

exit "$ERRORS"
