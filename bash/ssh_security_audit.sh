#!/usr/bin/env bash
# ==============================================================================
# Script: ssh_security_audit.sh
# Beskrivelse: Read-only SSH Best Practice sikkerhedsaudit til Linux-klienter og -servere.
#              Tjekker ~/.ssh filrettigheder, nøgletyper, sshd-konfiguration (sshd -T),
#              Fail2Ban og firewall-status og udskriver en samlet PASS/WARN/FAIL-rapport.
# Brug:
#   ./ssh_security_audit.sh           # Klient- og (hvis tilgængelig) server-audit
#   sudo ./ssh_security_audit.sh      # Fuld server-audit inkl. sshd -T og Fail2Ban
# ==============================================================================

set -u

GREEN='\033[0;32m'
YELLOW='\033[1;33m'
RED='\033[0;31m'
CYAN='\033[1;36m'
RESET='\033[0m'

PASS=0
WARN=0
FAIL=0

ok()   { printf "  ${GREEN}[PASS]${RESET} %s\n" "$1"; PASS=$((PASS + 1)); }
warn() { printf "  ${YELLOW}[WARN]${RESET} %s\n" "$1"; WARN=$((WARN + 1)); }
fail() { printf "  ${RED}[FAIL]${RESET} %s\n" "$1"; FAIL=$((FAIL + 1)); }

echo -e "${CYAN}============================================================${RESET}"
echo -e "${CYAN}   SSH BEST PRACTICE SIKKERHEDSAUDIT                        ${RESET}"
echo -e "${CYAN}============================================================${RESET}"
echo "   Host: $(hostname) | Bruger: $(whoami) | Dato: $(date '+%Y-%m-%d %H:%M')"

# ------------------------------------------------------------------------------
# 1. Klient-tjek: ~/.ssh rettigheder, nøgletyper og ~/.ssh/config
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[1] Klient-konfiguration (~/.ssh)${RESET}"
SSH_DIR="$HOME/.ssh"

if [ -d "$SSH_DIR" ]; then
    DIR_PERM=$(stat -c "%a" "$SSH_DIR")
    if [ "$DIR_PERM" = "700" ]; then
        ok "~/.ssh har korrekte rettigheder (700)"
    else
        fail "~/.ssh har for brede rettigheder ($DIR_PERM — bør være 700: chmod 700 ~/.ssh)"
    fi

    # Tjek private nøglers rettigheder
    BAD_KEYS=0
    for f in "$SSH_DIR"/id_*; do
        [ -e "$f" ] || continue
        [[ "$f" == *.pub ]] && continue
        PERM=$(stat -c "%a" "$f")
        if [ "$PERM" != "600" ] && [ "$PERM" != "400" ]; then
            fail "Privat nøgle $(basename "$f") har rettighed $PERM (bør være 600)"
            BAD_KEYS=$((BAD_KEYS + 1))
        fi
    done
    [ "$BAD_KEYS" -eq 0 ] && ok "Alle private nøgler i ~/.ssh har korrekte rettigheder (600/400)"

    # Tjek nøgletyper i authorized_keys
    if [ -f "$SSH_DIR/authorized_keys" ]; then
        AK_PERM=$(stat -c "%a" "$SSH_DIR/authorized_keys")
        if [ "$AK_PERM" = "600" ] || [ "$AK_PERM" = "644" ]; then
            ok "authorized_keys rettighed OK ($AK_PERM)"
        else
            fail "authorized_keys har usikker rettighed ($AK_PERM — bør være 600)"
        fi
        if grep -qE '^(ssh-dss|ssh-rsa )' "$SSH_DIR/authorized_keys" 2>/dev/null; then
            warn "authorized_keys indeholder ældre RSA/DSA-nøgler — overvej migrering til ed25519 / ed25519-sk"
        else
            ok "authorized_keys bruger moderne nøgletyper (ed25519 / FIDO2 sk)"
        fi
    fi

    # Tjek anbefalede sikkerhedsvalg i ~/.ssh/config
    if [ -f "$SSH_DIR/config" ]; then
        grep -qiE '^\s*IdentitiesOnly\s+yes' "$SSH_DIR/config" \
            && ok "~/.ssh/config: IdentitiesOnly yes er aktiveret" \
            || warn "~/.ssh/config: Overvej 'IdentitiesOnly yes' for at undgå unødig nøgle-eksponering"
        grep -qiE '^\s*ForwardAgent\s+no' "$SSH_DIR/config" \
            && ok "~/.ssh/config: ForwardAgent no er sat som standard" \
            || warn "~/.ssh/config: Overvej 'ForwardAgent no' globalt (brug ProxyJump i stedet)"
        grep -qiE '^\s*HashKnownHosts\s+yes' "$SSH_DIR/config" \
            && ok "~/.ssh/config: HashKnownHosts yes er aktiveret" \
            || warn "~/.ssh/config: Overvej 'HashKnownHosts yes' for at skjule værtsnavne/IP'er i known_hosts"
    else
        warn "Ingen ~/.ssh/config fundet"
    fi
else
    warn "Mappen ~/.ssh findes ikke for brugeren $(whoami)"
fi

# ------------------------------------------------------------------------------
# 2. Server-tjek: Aktiv OpenSSH daemon-konfiguration (sshd -T)
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[2] OpenSSH Server-hærdning (sshd)${RESET}"

if command -v sshd >/dev/null 2>&1; then
    if [ "$(id -u)" -eq 0 ]; then
        SSHD_DUMP=$(sshd -T 2>/dev/null || true)
        if [ -n "$SSHD_DUMP" ]; then
            check_sshd() {
                local key="$1" expected="$2" severity="$3" desc="$4"
                local val
                val=$(printf '%s\n' "$SSHD_DUMP" | awk -v k="$key" '$1 == k {print $2; exit}')
                if [ "$val" = "$expected" ]; then
                    ok "$desc ($key = $val)"
                elif [ "$severity" = "fail" ]; then
                    fail "$desc ($key = ${val:-ukendt}, anbefalet: $expected)"
                else
                    warn "$desc ($key = ${val:-ukendt}, anbefalet: $expected)"
                fi
            }

            check_sshd "passwordauthentication" "no" "fail" "Adgangskode-login slået fra"
            check_sshd "kbdinteractiveauthentication" "no" "warn" "Keyboard-Interactive login slået fra"
            check_sshd "pubkeyauthentication" "yes" "fail" "Nøglebaseret login aktiveret"
            check_sshd "permitemptypasswords" "no" "fail" "Tomme adgangskoder forbudt"
            check_sshd "x11forwarding" "no" "warn" "X11 forwarding deaktiveret"
            check_sshd "allowagentforwarding" "no" "warn" "SSH Agent Forwarding deaktiveret"

            ROOT_VAL=$(printf '%s\n' "$SSHD_DUMP" | awk '$1 == "permitrootlogin" {print $2; exit}')
            if [ "$ROOT_VAL" = "no" ]; then
                ok "Direkte root-login slået helt fra (permitrootlogin = no)"
            elif [ "$ROOT_VAL" = "prohibit-password" ]; then
                warn "Root-login tilladt med nøgle (permitrootlogin = prohibit-password — sæt 'no' på WAN-eksponerede værter)"
            else
                fail "Root-login med adgangskode tilladt (permitrootlogin = ${ROOT_VAL:-ukendt})"
            fi

            MAX_TRIES=$(printf '%s\n' "$SSHD_DUMP" | awk '$1 == "maxauthtries" {print $2; exit}')
            if [ -n "$MAX_TRIES" ] && [ "$MAX_TRIES" -le 4 ] 2>/dev/null; then
                ok "MaxAuthTries begrænset ($MAX_TRIES)"
            else
                warn "MaxAuthTries er høj (${MAX_TRIES:-ukendt} — anbefalet: 3-4)"
            fi
        else
            warn "Kunne ikke udlæse 'sshd -T' — tjek 'sudo sshd -t'"
        fi
    else
        warn "Kør med 'sudo ./ssh_security_audit.sh' for fuld kontrol af aktiv sshd-konfiguration (sshd -T)"
    fi
else
    ok "OpenSSH server (sshd) er ikke installeret (ren klientmaskine)"
fi

# ------------------------------------------------------------------------------
# 3. Brute-force beskyttelse & Firewall
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}[3] Netværksbeskyttelse (Fail2Ban & Firewall)${RESET}"

if command -v fail2ban-client >/dev/null 2>&1; then
    if systemctl is-active --quiet fail2ban 2>/dev/null; then
        ok "Fail2Ban tjenesten kører aktivt"
    else
        warn "Fail2Ban er installeret, men kører ikke"
    fi
else
    warn "Fail2Ban er ikke installeret (anbefales på WAN-eksponerede SSH-værter)"
fi

if systemctl is-active --quiet ufw 2>/dev/null; then
    ok "UFW firewall er aktiv"
elif systemctl is-active --quiet firewalld 2>/dev/null; then
    ok "firewalld er aktiv"
elif systemctl is-active --quiet nftables 2>/dev/null; then
    ok "nftables er aktiv"
else
    warn "Ingen lokal Linux host-firewall (ufw/firewalld/nftables) registreret som aktiv"
fi

# ------------------------------------------------------------------------------
# Opsummering
# ------------------------------------------------------------------------------
echo -e "\n${CYAN}============================================================${RESET}"
printf "   RESULTAT: ${GREEN}%d PASS${RESET} | ${YELLOW}%d WARN${RESET} | ${RED}%d FAIL${RESET}\n" "$PASS" "$WARN" "$FAIL"
echo -e "${CYAN}============================================================${RESET}"

[ "$FAIL" -eq 0 ] && exit 0 || exit 1
