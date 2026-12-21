# 🔑 SSH Best Practices — Klient, Server, Nøglehåndtering & Drift

En samlet praktisk reference til sikker og professionel brug af **OpenSSH** i både **Linux**- og **Windows**-miljøer (1.–2. level IT-support, serverdrift og DevOps).

---

## 1. 🔐 Nøglehåndtering (Adskillelse pr. enhed & Moderne Algoritmer)

### Anbefalede nøgletyper (prioriteret rækkefølge)
1. **FIDO2 Hardware-nøgle (`ed25519-sk` — Resident Key):** Bedste sikkerhed. Den private nøgle forlader aldrig USB-/NFC-chippen og kræver fysisk berøring ved hvert login.
   ```bash
   ssh-keygen -t ed25519-sk -O resident -O application=ssh:admin-yk1 -f ~/.ssh/id_ed25519_sk_yk1
   ```
2. **Software Ed25519 (`ed25519` med stærk passphrase):** Hurtig, moderne standard når hardware-nøgle ikke er tilgængelig (f.eks. på servere eller mobile enheder).
   ```bash
   ssh-keygen -t ed25519 -a 100 -C "brugernavn@arbejdsstation-2026" -f ~/.ssh/id_ed25519
   ```
3. **Undgå:** `ssh-dss` (DSA) og gamle 1024/2048-bit RSA-nøgler.

### Gyldne regler for nøgler
- **Én unik nøgle pr. enhed:** Del **aldrig** den samme private SSH-nøgle mellem flere computere eller telefoner. Hvis én enhed mistes, fjerner du blot dens ene linje i `authorized_keys` på serverne uden at skulle genudrulle alt.
- **Læg aldrig private SSH-nøgler i sky-synkroniserede mapper** — opbevar dem lokalt i `~/.ssh/` med `chmod 600` (eller som resident keys i en YubiKey).
- **Kopiér offentlige nøgler sikkert:**
  ```bash
  ssh-copy-id -i ~/.ssh/id_ed25519.pub bruger@server.example.com
  ```

### Korrekte filrettigheder (Linux / macOS)
```bash
chmod 700 ~/.ssh
chmod 600 ~/.ssh/id_* ~/.ssh/authorized_keys ~/.ssh/config
chmod 644 ~/.ssh/*.pub
```

---

## 2. ⚙️ Klient-konfiguration (`~/.ssh/config`) & Bastion (`ProxyJump`)

En velstruktureret `~/.ssh/config` gør hverdagen hurtigere, mindsker fejl og beskytter mod utilsigtede nøglelæk:

```sshconfig
# Bastion / Jump-host (eksponeret på LAN eller Tailscale)
Host bastion
  HostName 10.0.10.5
  User admin
  Port 22

# Intern server uden direkte adgang — nås sikkert via ProxyJump (aldrig Agent Forwarding!)
Host app-internal
  HostName 10.0.20.42
  User deploy
  ProxyJump bastion

# Cloud VPS på ikke-standard port
Host cloud-vps
  HostName 203.0.113.10
  User admin
  Port 2222
  IdentityFile ~/.ssh/id_ed25519_sk_yk1

# Globale sikkerhedsstandarder for alle værter
Host *
  IdentityFile ~/.ssh/id_ed25519_sk_yk1
  IdentityFile ~/.ssh/id_ed25519
  IdentitiesOnly yes
  AddKeysToAgent yes
  ForwardAgent no
  HashKnownHosts yes
  ServerAliveInterval 60
  ServerAliveCountMax 3
```

### Hvorfor `ProxyJump` i stedet for `ForwardAgent yes`?
- **`ForwardAgent yes`** giver en evt. kompromitteret mellemserver adgang til at bruge din lokale `ssh-agent` til at logge ind på andre servere.
- **`ProxyJump`** (`ssh -J bastion målserver`) opretter en ren end-to-end krypteret tunnel igennem bastion-værten uden nogensinde at eksponere din lokale agent eller nøgle til bastion-serveren.

---

## 3. 🛡️ Server-hærdning (`/etc/ssh/sshd_config.d/99-hardening.conf`)

Brug altid drop-in filer i `/etc/ssh/sshd_config.d/` i stedet for at redigere hovedfilen direkte, så OS-opdateringer ikke skaber konflikter:

```ini
# Kun nøglebaseret godkendelse — ingen adgangskoder
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitEmptyPasswords no
PermitRootLogin no

# Begræns angrebsflade & login-forsøg
MaxAuthTries 3
MaxSessions 4
LoginGraceTime 30
X11Forwarding no
AllowAgentForwarding no
AllowTcpForwarding local

# Tillad kun specifikke brugere eller grupper
AllowGroups ssh-admins

# Hold inaktive sessioner rene
ClientAliveInterval 300
ClientAliveCountMax 2
```

### Tjek og genindlæs sikkert (undgå at låse dig selv ude!)
```bash
# 1. Validér syntaks før reload
sudo sshd -t

# 2. Inspicér den faktiske effektive konfiguration
sudo sshd -T | grep -E "passwordauthentication|permitrootlogin|maxauthtries|allowgroups"

# 3. Genindlæs uden at afbryde din nuværende session — test login i et NYT terminalvindue!
sudo systemctl reload sshd
```

---

## 4. 🔒 SSH Tunneler (Sikker adgang til interne Web-UI'er)

I stedet for at åbne interne administrationsporte (f.eks. databaser, Portainer eller Nginx Proxy Manager) på WAN, brug en lokal SSH-tunnel:

```bash
# Gør intern port 81 på serveren tilgængelig lokalt på http://127.0.0.1:8081
ssh -N -L 127.0.0.1:8081:127.0.0.1:81 cloud-vps

# SOCKS5-proxy gennem en sikker bastion/server
ssh -N -D 127.0.0.1:1080 cloud-vps
```

---

## 5. 🪟 OpenSSH på Windows 10/11 (PowerShell)

Windows 10/11 har indbygget OpenSSH-klient. Aktivering af `ssh-agent` så du ikke skal indtaste passphrase gentagne gange:

```powershell
# Aktivér Windows OpenSSH Authentication Agent (som Administrator)
Set-Service -Name ssh-agent -StartupType Automatic
Start-Service ssh-agent

# Tilføj din nøgle til agenten
ssh-add "$env:USERPROFILE\.ssh\id_ed25519"
ssh-add -l
```

---

## 6. 🔍 Hurtig Fejlfinding & Sikkerhedsaudit

| Problem | Kommando / Løsning |
| :--- | :--- |
| **Se præcis hvorfor SSH afviser login** | `ssh -vvv bruger@host` *(tjek hvilken nøgle der tilbydes og serverens svar)* |
| **"Too many authentication failures"** | Sæt `IdentitiesOnly yes` i `~/.ssh/config` eller brug `ssh -o IdentitiesOnly=yes -i ~/.ssh/id_ed25519 host` |
| **Verificér serverens host key fingerprint** | På serveren: `ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub` |
| **Fjern gammel host key efter server-geninstallation** | `ssh-keygen -R <hostname-eller-ip>` |
| **Kør automatisk SSH-sikkerhedsaudit** | `sudo ./bash/ssh_security_audit.sh` |
