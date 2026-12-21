#!/usr/bin/env bash
# ==============================================================================
# Script: ssh_fleet_status.sh
# Beskrivelse: Parallel live-status og oppetid på tværs af flere SSH-hosts (~1,5 sek.)
# Brug:
#   ./ssh_fleet_status.sh                       # Bruger SSH_HOSTS eller standardliste
#   ./ssh_fleet_status.sh host1 host2 host3     # Tjekker specifikke SSH-aliaser
#   SSH_HOSTS="pve nas docker vps" ./ssh_fleet_status.sh
# ==============================================================================

set -u

if [ $# -gt 0 ]; then
    hosts=("$@")
elif [ -n "${SSH_HOSTS:-}" ]; then
    read -r -a hosts <<< "$SSH_HOSTS"
else
    # Standard eksempelliste (matcher aliaser i ~/.ssh/config)
    hosts=(router hypervisor nas docker-host app-server cloud-vps)
fi

TIMEOUT="${SSH_TIMEOUT:-3}"
tmpdir=$(mktemp -d)
trap 'rm -rf "$tmpdir"' EXIT

printf "\n\033[1;36m%-16s %-10s %-35s\033[0m\n" "HOST" "STATUS" "UPTIME"
printf "%s\n" "--------------------------------------------------------------"

for h in "${hosts[@]}"; do
    (
        if out=$(ssh -o StrictHostKeyChecking=accept-new -o BatchMode=yes -o ConnectTimeout="$TIMEOUT" "$h" "uptime -p 2>/dev/null || uptime" 2>/dev/null); then
            clean=$(printf '%s' "$out" | sed 's/^up //')
            printf "%-16s \033[1;32m%-10s\033[0m %-35s\n" "$h" "ONLINE" "$clean" > "$tmpdir/$h"
        else
            printf "%-16s \033[1;31m%-10s\033[0m %-35s\n" "$h" "OFFLINE" "-" > "$tmpdir/$h"
        fi
    ) &
done

wait

for h in "${hosts[@]}"; do
    [ -f "$tmpdir/$h" ] && cat "$tmpdir/$h"
done
echo ""
