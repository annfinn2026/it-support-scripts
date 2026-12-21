# 🔐 Zero-Trust, Hardware SSH (FIDO2/YubiKey) & Firewall Hardening Guide

En praktisk sikkerhedsguide til hærdning af Linux-servere, SSH-adgang med **FIDO2 hardware-nøgler (`ed25519-sk`)**, **Fail2Ban** samt **OPNsense WAN/Tailscale firewall-isolation** efter *Least Privilege*-princippet.

---

## 1. 🔑 Hardware-baseret SSH med FIDO2 Resident Keys (`ed25519-sk`)

Ved at lagre SSH-nøgler som *Resident Keys* direkte i en FIDO2-sikkerhedsnøgle (f.eks. YubiKey 5 / Security Key NFC) kan den private nøgle aldrig kopieres fra disken, og hver login kræver fysisk berøring.

### Opret resident hardware-nøgle (primær + backup-nøgle)
```bash
# Primær sikkerhedsnøgle
ssh-keygen -t ed25519-sk -O resident -O application=ssh:admin-yk1 -f ~/.ssh/id_ed25519_sk_yk1

# Backup sikkerhedsnøgle (anbefales altid for redundans)
ssh-keygen -t ed25519-sk -O resident -O application=ssh:admin-yk2 -f ~/.ssh/id_ed25519_sk_yk2
```

### Gendan key-handles på en ny arbejdsstation
Da nøglen ligger fysisk i FIDO2-chippen, kan man på en ny maskine blot hente key-handle-filerne ud direkte fra USB-nøglen:
```bash
cd ~/.ssh && ssh-keygen -K
```

### Anbefalet `~/.ssh/config` struktur
```sshconfig
Host *
  IdentityFile ~/.ssh/id_ed25519_sk_yk1
  IdentityFile ~/.ssh/id_ed25519_sk_yk2
  IdentitiesOnly yes
  AddKeysToAgent yes
  ForwardAgent no
  ServerAliveInterval 60
  ServerAliveCountMax 3
  HashKnownHosts yes
```

---

## 2. 🛡️ Hærdning af OpenSSH Server (`/etc/ssh/sshd_config.d/99-hardening.conf`)

```ini
# Deaktivér adgangskode-login og direkte root-login over WAN
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
PubkeyAuthentication yes

# Begræns overflade & sessioner
MaxAuthTries 3
LoginGraceTime 30
X11Forwarding no
AllowAgentForwarding no
```

Validér altid konfigurationen inden genstart af `sshd`:
```bash
sudo sshd -t && sudo systemctl reload sshd
```

---

## 3. 🚫 Fail2Ban på eksponerede VPS-værter

Eksempel på `/etc/fail2ban/jail.d/sshd-custom.local` (med hvidlistning af loopback og privat Tailscale CGNAT-range):

```ini
[sshd]
enabled   = true
port      = ssh
filter    = sshd
backend   = systemd
maxretry  = 4
findtime  = 10m
bantime   = 24h
ignoreip  = 127.0.0.1/8 ::1 100.64.0.0/10
```

Tjek aktiv status og blokerede IP'er:
```bash
sudo fail2ban-client status sshd
```

---

## 4. 🧱 OPNsense & Cloud VPS Firewall — Least Privilege

### Principper for WAN-hærdning (OPNsense + Tailscale)
1. **Ingen bred floating WAN-regel:** Undgå generelle `pass in quick any` regler på WAN.
2. **Isolér Tailscale til eget interface (`tailscale0`):** Opret et dedikeret OPT-interface til `tailscale0` og læg adgangsreglerne dér — aldrig på WAN.
3. **Minimal WAN-eksponering:** Tillad kun **UDP port `41641`** på WAN (for direkte peer-to-peer WireGuard/Tailscale uden DERP-relay).
4. **Bind administrationsflader internt:** Bind både Web GUI (`lighttpd`) og SSH (`sshd`) udelukkende til **LAN** og **Tailscale**-interfacet.

### Verificér aktive regler på OPNsense via CLI
```bash
pfctl -sr | grep -E "41641|tailscale0"
```

### Principper for Cloud VPS med Docker + Reverse Proxy
- Eksponér **kun** port `80`/`443` (Reverse Proxy / HTTPS) og SSH på den offentlige IP.
- Hold alle interne container-porte (f.eks. admin-paneler, databaser og backend-services) utilgængelige på WAN via firewall (`ufw` / `DOCKER-USER` / Cloud Firewall) og tilgå dem udelukkende via Reverse Proxy eller privat Mesh VPN (Tailscale).

---

## 5. 💾 Sikker Backup & Makulering af Midlertidige Filer
- Brug altid **krypterede backup-repositories** (`borg` med `repokey-blake2` + off-site og offline/air-gapped kopi — **3-2-1-princippet**).
- Slå browserens indbyggede kodeordshukommelse fra og saml både adgangskoder og TOTP/2FA i en hardware-beskyttet password manager (f.eks. KeePassXC + YubiKey HMAC-SHA1).
- Slet altid midlertidige eksportfiler (CSV/nøglefiler) sikkert med `shred -u <fil>`.
