# 🧭 Linux, Virtualisering & Sysadmin CLI Cheatsheet

> Praktisk drifts-opslagsværk til daglig administration af **Proxmox VE**, **Docker**, **Systemd**, **Immutable Linux (Fedora Silverblue)**, **Borg Backup** og **SSH/YubiKey-sikkerhed**.  
> Kan søges direkte i terminalen med [`python/cheatsheet_cli.py`](../python/cheatsheet_cli.py) (f.eks. `CHEATSHEET_FILE=./docs/linux_sysadmin_cheatsheet.md ./python/cheatsheet_cli.py docker`).

---

## 1. Proxmox VE 8 (Host CLI — LXC, VM & Backups)
- **LXC-containere (`pct`):**
  - `pct list` — vis alle LXC'er og status
  - `pct enter <ID>` — åbn interaktiv shell direkte i containeren (`exit` for at afslutte)
  - `pct exec <ID> -- <kommando>` — kør én kommando i en LXC uden interaktivt login
  - `pct start <ID>` | `pct shutdown <ID>` | `pct stop <ID>` | `pct reboot <ID>`
  - `pct config <ID>` — vis CPU, RAM, netværk og mountpoints | `pct df <ID>` — diskforbrug
  - `pct snapshot <ID> <navn>` | `pct listsnapshot <ID>` | `pct rollback <ID> <navn>` | `pct delsnapshot <ID> <navn>`
- **Virtuelle maskiner (`qm`):**
  - `qm list` — vis alle VM'er | `qm config <ID>` — vis hardware-konfiguration
  - `qm start <ID>` | `qm shutdown <ID>` *(pæn ACPI)* | `qm stop <ID>` *(hård)* | `qm reboot <ID>`
  - `qm snapshot <ID> <navn>` | `qm listsnapshot <ID>` | `qm rollback <ID> <navn>` | `qm delsnapshot <ID> <navn>`
- **Host, Storage & Backups:**
  - `pvesm status` — ledig plads og status på alle storage pools
  - `vzdump <ID> --storage <pool> --mode snapshot --compress zstd` — manuel snapshot-backup
  - `pveversion` — Proxmox- & kernel-version | `apt update && apt full-upgrade` — opdatér host
  - `systemctl restart pveproxy pvedaemon` — genstart Proxmox Web GUI ved fejl

---

## 2. Docker & Docker Compose (Drift, Fejlfinding & YAML)
- **Containere & ressourcer:**
  - `docker ps` *(kørende)* | `docker ps -a` *(alle inkl. stoppede)* | `docker stats --no-stream` *(CPU/RAM)*
  - `docker start <navn>` | `docker stop <navn>` | `docker restart <navn>` | `docker rm -f <navn>`
  - `docker inspect <navn>` — vis mounts, IP, miljøvariabler og netværk
  - `docker system df` — diskforbrug | `docker image prune -a` | `docker system prune`
- **Logs (`docker logs`):**
  - `docker logs -f <navn>` — følg live-logs (`Ctrl+C` for at stoppe)
  - `docker logs --tail 50 <navn>` | `docker logs --since 1h <navn>`
  - `docker logs --tail 200 <navn> 2>&1 | grep -i error` — hurtig fejlsøgning
- **Fejlfinding inde i container (`docker exec`):**
  - `docker exec -it <navn> sh` *(eller `bash`)* — åbn interaktiv shell
  - `docker exec <navn> <kommando>` — kør enkelt kommando *(f.eks. IP-/netværkstest)*
  - `docker exec -u 0 -it <navn> sh` — åbn shell som `root` i containeren
- **Netværk (`docker network`):**
  - `docker network ls` | `docker network inspect <navn>`
  - `docker network create --driver bridge --subnet 172.25.0.0/16 <navn>`
  - `docker network connect <netværk> <container>` | `docker network disconnect <netværk> <container>`
- **Docker Compose:**
  - `docker compose up -d` — start/opdatér stack i baggrunden
  - `docker compose up -d --no-deps <service>` — genopret kun én service uden at genstarte afhængigheder
  - `docker compose pull && docker compose up -d` — hent nyeste images & rullende opdatering
  - `docker compose down` — stop & fjern containere/netværk *(volumes bevares)*
  - `docker compose logs -f <service>` | `docker compose ps` | `docker compose config --quiet` *(validér YAML)*
- **YAML hurtig-regler:** Kun **mellemrum** (2 pr. niveau, aldrig Tab) | Mellemrum efter kolon (`port: 8080`) | Lister med `- ` | `"..."` omkring værdier med `:` (f.eks. `"8080:8080"`) | Multiline: `|` *(bevar linjeskift)* / `>` *(saml til én linje)*

---

## 3. Systemd — Tjenester, Timers & Logs (`systemctl` / `journalctl`)
- **System vs. Bruger (`--user`):** System-units ligger i `/etc/systemd/system/` (`sudo`), bruger-units i `~/.config/systemd/user/` (tilføj `--user` uden `sudo`).
- **Tjenester (`systemctl`):**
  - `systemctl status <navn>` | `systemctl start/stop/restart <navn>` | `systemctl reload-or-restart <navn>`
  - `systemctl enable --now <navn>` *(start nu + autostart ved boot)* | `systemctl disable --now <navn>`
  - `systemctl list-units --type=service --state=failed` — find fejlede tjenester | `systemctl reset-failed <navn>`
  - `systemctl cat <navn>` — vis unit-fil | `systemctl edit <navn>` — opret sikker drop-in override
  - `systemctl daemon-reload` — **kør altid efter ændringer i `.service`/`.timer`-filer**
- **Timers (moderne erstatning for `cron`):**
  - `systemctl list-timers --all` *(eller `--user`)* — vis aktive timere, sidste & næste kørsel
  - `systemd-analyze calendar "Sun *-*-* 10:00:00"` — validér `OnCalendar`-udtryk (`hourly`, `daily`, `weekly`)
  - `Persistent=true` i `[Timer]` — indhenter en misset kørsel automatisk næste gang maskinen tændes
- **Logs (`journalctl`):**
  - `journalctl -u <navn> -n 50 --no-pager` — vis seneste 50 linjer | `journalctl -u <navn> -f` — følg live
  - `journalctl -p err -b` — vis kun fejl siden sidste boot
  - `journalctl --disk-usage` | `sudo journalctl --vacuum-size=100M` *(permanent grænse: `SystemMaxUse=100M` i `/etc/systemd/journald.conf.d/size-limit.conf`)*

---

## 4. Immutable Linux — Fedora Silverblue, Flatpak, Toolbox & Podman
- **OS-laget (`rpm-ostree` & `ostree`):**
  - `rpm-ostree status` — vis aktivt deployment, ventende opdateringer, pinned deployments og lag-pakker
  - `rpm-ostree upgrade --check` — tjek for nye opdateringer uden at hente dem
  - `rpm-ostree upgrade` *(el. `--reboot`)* | `rpm-ostree rollback` — rul øjeblikkeligt tilbage ved fejl
  - `rpm-ostree install <pakke>` / `rpm-ostree uninstall <pakke>` *(brug `rpm-ostree apply-live` når muligt)*
  - `rpm-ostree cleanup -m` *(cache)* | `-p` *(ventende)* | `-r` *(rollback)*
  - `sudo ostree admin pin 0` — fastgør et kendt stabilt deployment mod overskrivning
- **Flatpak-apps:**
  - `flatpak update -y` | `flatpak list --app` | `flatpak search <ord>` | `flatpak uninstall --unused`
- **Toolbox & `flatpak-spawn --host`:**
  - `toolbox list` | `toolbox create <navn>` | `toolbox enter <navn>` | `toolbox run -c <navn> <kommando>`
  - `flatpak-spawn --host <kommando>` — kør en værtskommando direkte inde fra en Toolbox-container
  - `flatpak-spawn --host pkexec <kommando>` — kør `root`-kommando på værten via polkit
- **Podman (rootless containere):**
  - `podman ps` | `podman ps -a` | `podman stop <navn>` | `podman logs -f <navn>` | `podman system prune`

---

## 5. Borg Backup CLI (Krypteret & Deduplikeret Backup)
- **Miljøvariabel:** `export BORG_REPO="ssh://backupuser@nas.local/storage/backups/workstation"`
- **Daglig drift & gendannelse:**
  - `borg list` — list alle arkiver | `borg info ::<arkiv>` — se deduplikerings- og komprimeringsstatistik
  - `borg mount "$BORG_REPO" ~/mnt/backup` — mount hele backup-historikken som skrivebeskyttet filsystem
  - `borg umount ~/mnt/backup` — afmontér rent efter filgendannelse
- **Integritet & vedligehold:**
  - `borg check --verify-data --progress` — fuld kryptografisk bit-rot verifikation af alle datablokke
  - `borg prune --list --keep-daily=14 --keep-weekly=4 --keep-monthly=12 --keep-yearly=5` — retention-oprydning

---

## 6. Sikkerhed, YubiKey (`ykman`), SSH & Firewall CLI
- **YubiKey CLI (`ykman`) & FIDO2 Hardware SSH (`ed25519-sk`):**
  - `ykman list` *(tilsluttede nøgler)* | `ykman otp info` | `ykman fido info` *(PIN-forsøg & resident-pladser)*
  - `ykman fido access change-pin` — skift FIDO2 PIN sikkert
  - `ssh-keygen -t ed25519-sk -O resident -O application=ssh:admin-yk1 -f ~/.ssh/id_ed25519_sk_yk1` — opret resident hardware SSH-nøgle
  - `cd ~/.ssh && ssh-keygen -K` — gendan SSH key-handles direkte fra YubiKey på en ny PC
- **Server- & Firewall-tjek:**
  - `sudo fail2ban-client status sshd` — vis aktive bans og forsøg i Fail2Ban
  - `sudo ufw status numbered` — vis aktive UFW firewall-regler på Linux-servere
  - `pfctl -sr | grep -E "41641|tailscale0"` — tjek OPNsense WAN/Tailscale-regler via CLI
  - `shred -u <fil>` — sikker, permanent overskrivning og sletning af følsomme midlertidige filer
