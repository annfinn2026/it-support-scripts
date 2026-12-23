# 🛠 IT Support, Drift & Automation Scripts

En praktisk portefølje af **PowerShell**, **Python**, **Bash**, **Docker Compose** og **sikkerheds-/netværksguides** udviklet til 1.–2. level IT-support, klientklargøring, Windows/Microsoft 365-drift, Linux-serveradministration og Zero-Trust sikkerhed.

> **Sikkerhedsprincip:** Samtlige scripts og eksempler i dette repository er renset for rigtige adgangskoder, API-nøgler og produktions-IP'er og anvender miljøvariabler eller standard-eksempelværdier.

---

## 🎯 Kernekompetencer dækket i dette repository

| Område | Teknologier & Praksis |
| :--- | :--- |
| **Windows Klient & Microsoft 365** | PowerShell, Active Directory (RSAT), Entra ID / Hybrid Join, Intune Autopilot, TPM/BitLocker, Teams/Outlook/OneDrive fejlsøgning, Winget, Print Spooler, Event Log/BSOD-triage |
| **Linux & Automatisering** | Python 3 (stdlib), Bash, `systemd`, Fedora Silverblue (`rpm-ostree` / Flatpak / Toolbox), Wake-on-LAN, ZFS, `fsarchiver`, `borgbackup`, Ventoy OS-deployment |
| **Netværk & Sikkerhed** | OPNsense, DNS-over-HTTPS/TLS (DoH/DoT), Tailscale Mesh VPN (Subnet Router & Exit Node), FIDO2/YubiKey hardware SSH (`ed25519-sk`), OpenSSH-hærdning, Fail2Ban, Docker Compose |

---

## 📂 Indhold

### 🔹 1. PowerShell — Windows, Active Directory, Intune & M365 (`/powershell`)

| Script | Formål |
| :--- | :--- |
| [`Intune_Autopilot_HardwareHash.ps1`](powershell/Intune_Autopilot_HardwareHash.ps1) | Eksporterer Windows Autopilot Hardware Hash (Intune-klar CSV + valgfrit Group Tag) og validerer TPM 2.0, Secure Boot og BitLocker |
| [`AD_Account_Lockout_Troubleshooter.ps1`](powershell/AD_Account_Lockout_Troubleshooter.ps1) | Undersøger låste/udløbne AD-konti, slår lockout-kilde op på PDC Emulator (**Event ID 4740**) og kan låse kontoen op (`-Unlock`) |
| [`M365_Teams_Outlook_CacheReset.ps1`](powershell/M365_Teams_Outlook_CacheReset.ps1) | Sikker cache-nulstilling for New/Classic Teams, Outlook (`RoamCache`/WebView) og OneDrive (`/reset`) med `-WhatIf`-understøttelse |
| [`Windows_EventLog_Analyzer.ps1`](powershell/Windows_EventLog_Analyzer.ps1) | Dedikeret Windows Event Log-analyzer (lokalt & remote) med filtrering på Log/Level/Event ID/Provider/søgeord, top-10 fejlkilder, automatiske support-tips til kendte Event IDs samt CSV- & HTML-rapporteksport |
| [`Windows_Disk_EventLog_Triage.ps1`](powershell/Windows_Disk_EventLog_Triage.ps1) | Hurtig klient-triage: oppetid, pending reboot, diskplads, fysisk disk-sundhed, BSOD Minidumps og kritiske System/Application Event Logs m. rapporteksport |
| [`Domain_Entra_Health_Check.ps1`](powershell/Domain_Entra_Health_Check.ps1) | Tjekker Hybrid Entra ID (Azure AD) & Active Directory domæne-status, SSO og Primary Refresh Tokens (PRT) |
| [`DNS_Troubleshooter.ps1`](powershell/DNS_Troubleshooter.ps1) | Dedikeret DNS-fejlsøgning: svartider, navneopløsning, DNS/NetBIOS flush og port 53-test |
| [`Network_Diagnostic_Tool.ps1`](powershell/Network_Diagnostic_Tool.ps1) | Automatiseret netværksdiagnostik for Windows-endpoints (IP, gateway, DNS, port-tjek og fejlfindingsrapport) |
| [`PC_Provisioning_Cleanup.ps1`](powershell/PC_Provisioning_Cleanup.ps1) | PC-klargøring, oprydning af temp-filer, Windows Update/BITS-tjek og standardsoftware via Microsoft Winget |
| [`Printer_Search_Tool.ps1`](powershell/Printer_Search_Tool.ps1) | Søgning efter lokale/netværksprintere, Print Spooler-tjek/genstart og RAW port 9100-test |
| [`Search-AVAndMedia.ps1`](powershell/Search-AVAndMedia.ps1) | AV-hardware, lyd/video-enheder, aktive møde-/streaming-processer og CSV-eksport |
| [`User_Onboarding_Helper.ps1`](powershell/User_Onboarding_Helper.ps1) | Hjælpescript til kontrol af brugerstatus, miljøvariabler og rettigheder |

---

### 🐍 2. Python — Infrastruktur, OS-Deployment & Overvågning (`/python`)

| Script | Formål |
| :--- | :--- |
| [`ventoy_usb_updater.py`](python/ventoy_usb_updater.py) | Fuldautomatisk CLI til teknikernes **Ventoy boot-USB**: auto-detektering af USB, parallel upstream-versionskontrol, SHA-256 verifikation, genoptagelig download og ikke-destruktiv bootloader-opdatering (kun Python stdlib) |
| [`nas_wol_health_manager.py`](python/nas_wol_health_manager.py) | CLI-værktøj til Linux/OMV NAS-drift: Wake-on-LAN med SSH-venteloop, ZFS/DKMS/disk-sundhedstjek, verificeret live `fsarchiver` OS-backup, hypervisor backup-sync og sikker nedlukning |
| [`cheatsheet_cli.py`](python/cheatsheet_cli.py) | Terminal-baseret Markdown-opslagsværk med farvet visning, sektion-/fuldtekstsøgning og SHA-256 + mtime SSH/SCP-synkronisering på tværs af enheder (kun Python stdlib) |
| [`log_analyzer_and_monitor.py`](python/log_analyzer_and_monitor.py) | Endpoint HTTP-overvågning (statuskode & svartid i ms) samt automatisk log-parser til `ERROR`/`WARNING`/`CRITICAL` statistik og eksport |

---

### 🐧 3. Bash / Linux Drift (`/bash`)

| Script | Formål |
| :--- | :--- |
| [`ssh_fleet_status.sh`](bash/ssh_fleet_status.sh) | Parallelt live-dashboard der tjekker SSH-tilgængelighed og oppetid på tværs af en hel serverflåde på ~1,5 sek. |
| [`ssh_security_audit.sh`](bash/ssh_security_audit.sh) | Read-only SSH Best Practice sikkerhedsaudit (tjekker `~/.ssh`-rettigheder, nøgletyper, `sshd -T`, Fail2Ban & firewall med samlet PASS/WARN/FAIL-score) |
| [`silverblue_stack_update.sh`](bash/silverblue_stack_update.sh) | Samlet opdateringsscript til Fedora Silverblue (`rpm-ostree`), Flatpak-apps og Toolbox-containere (virker både på værten og inde fra containere) |
| [`system_health_check.sh`](bash/system_health_check.sh) | Hurtigt sundhedstjek af Linux-servere: RAM, diskplads, ZFS pool-status, Docker-containere og netværksforbindelse |
| [`esphome_ha_backup.sh`](bash/esphome_ha_backup.sh) | Komprimeret `.tar.gz`-backup af Home Assistant & ESPHome-konfigurationer med automatisk retention-rotation |
| [`cheat_sh.sh`](bash/cheat_sh.sh) | Hurtig terminal-wrapper til `https://cheat.sh` for øjeblikkelige CLI-eksempler i terminalen |

---

### 🔐 4. Dokumentation, Sikkerhed, Netværk & Docker (`/docs`, `/security`, `/opnsense`, `/docker`)

| Fil | Formål |
| :--- | :--- |
| [`docs/linux_sysadmin_cheatsheet.md`](docs/linux_sysadmin_cheatsheet.md) | Komplet CLI-opslagsværk til Proxmox VE 8, Docker/Compose, Systemd/Timers, Fedora Silverblue/Toolbox, Borg Backup og YubiKey/SSH — klar til søgning med `cheatsheet_cli.py` |
| [`security/ssh_best_practices.md`](security/ssh_best_practices.md) | Komplet SSH Best Practice guide: nøgleadskillelse pr. enhed (`ed25519`/`ed25519-sk`), `ProxyJump` vs. Agent Forwarding, `sshd_config.d`-hærdning, SSH-tunneler, Windows OpenSSH & fejlfinding |
| [`security/yubikey_fido2_ssh_hardening.md`](security/yubikey_fido2_ssh_hardening.md) | Zero-Trust praksisguide: FIDO2 Resident SSH-nøgler (`ed25519-sk`), OpenSSH-hærdning, Fail2Ban, OPNsense WAN/Tailscale *Least Privilege* og 3-2-1 backup |
| [`opnsense/opnsense_ha_tailscale_doh_setup.md`](opnsense/opnsense_ha_tailscale_doh_setup.md) | Teknisk dokumentation for OPNsense DoH/DoT krypteret DNS, Tailscale Subnet Router & Exit Node, ESPHome Noise API Encryption og Borg Backup CLI |
| [`docker/docker-compose.homelab.yml`](docker/docker-compose.homelab.yml) | Eksempel på containeriseret homelab-stack (Samba fildeling via miljøvariabler + WireGuard VPN) |

---

## 💻 Hurtig anvendelse

```powershell
# Intune Autopilot Hardware Hash & TPM/BitLocker-tjek (som Administrator)
.\powershell\Intune_Autopilot_HardwareHash.ps1 -GroupTag "DK-Standard-Laptop"

# Active Directory lockout-fejlsøgning (Event ID 4740 på PDC)
.\powershell\AD_Account_Lockout_Troubleshooter.ps1 -Username "jdoe" -HoursBack 24

# Sikker Teams/Outlook cache-nulstilling (test først med -WhatIf)
.\powershell\M365_Teams_Outlook_CacheReset.ps1 -Target Teams -WhatIf

# Windows Event Log analyse & HTML/CSV-eksport (lokalt eller remote)
.\powershell\Windows_EventLog_Analyzer.ps1 -LogName System,Application -HoursBack 48 -ExportHtml -ExportCsv

# Windows klient-triage (Disk, BSOD & kritiske Event Logs)
.\powershell\Windows_Disk_EventLog_Triage.ps1 -HoursBack 48 -ExportReport
```

```bash
# Parallelt server-dashboard via SSH
./bash/ssh_fleet_status.sh host1 host2 host3

# Kør read-only SSH Best Practice sikkerhedsaudit
sudo ./bash/ssh_security_audit.sh

# Tjek Ventoy USB & Linux ISO-images (dry-run)
python3 ./python/ventoy_usb_updater.py --check

# NAS Wake-on-LAN & sundhedstjek (konfigureres via miljøvariabler — RFC 5737 eksempel-IP)
NAS_IP=192.0.2.50 NAS_MAC=00:11:22:33:44:55 python3 ./python/nas_wol_health_manager.py status

# Søg direkte i CLI-opslagsværket i terminalen (f.eks. Proxmox, Docker eller Systemd)
CHEATSHEET_FILE=./docs/linux_sysadmin_cheatsheet.md python3 ./python/cheatsheet_cli.py docker
```

---

*Udviklet og vedligeholdt af Hans A. Johannesen (2026)*
