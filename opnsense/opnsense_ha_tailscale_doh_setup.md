# 🛡️ OPNsense, Home Assistant, ESPHome & Tailscale Setup Guide

En komplet teknisk guide til opsætning af **OPNsense DNS-kryptering (DoH / DoT)**, **Tailscale Subnet Router & Exit Node**, **Home Assistant Studio Code Server** samt **ESPHome Noise API Encryption**.

---

## 📋 Systemoversigt *(eksempelværdier — RFC 5737)*

| Enhed / Komponent | IP-adresse *(eksempel)* | Beskrivelse / Rolle |
| :--- | :--- | :--- |
| **OPNsense Router** | `192.0.2.1` | Hovedgateway, DoH/DoT DNS-resolver, Tailscale Subnet Router & Exit Node |
| **Home Assistant** | `192.0.2.10:8123` | Smart Home Controller, Studio Code Server, Voice Assistant |
| **ESPHome (`esp_sensor`)** | `192.0.2.x` | ESP32 Dev Board + DHT22 (Temp/Fugtighed) m. Noise API Encryption |
| **M5Stack Atom Echo** | `192.0.2.20` | ESP32 Voice Assist Smart Speaker |

---

## 1. ⚙️ ESPHome Konfiguration (`esp_sensor`)

Sikr altid, at ESPHome YAML indeholder en 32-byte base64 Noise Encryption Key under `api:`, så advarsler om usikker forbindelse undgås i Home Assistant.

```yaml
substitutions:
  name: "esp-sensor"
  friendly_name_sensor: "esp_sensor"
  location: "office"

esphome:
  name: ${name}
  name_add_mac_suffix: false
  friendly_name: ${friendly_name_sensor}

esp32:
  board: esp32dev
  framework:
    type: esp-idf

packages:
  esphome.bluetooth-proxy: "github://esphome/bluetooth-proxies/esp32-generic/esp32-generic.yaml@main"

api:
  encryption:
    key: "!secret api_encryption_key"  # 32-byte base64 Noise key (gem i secrets.yaml)

ota:
  - platform: esphome

wifi:
  ssid: "!secret wifi_ssid"
  password: "!secret wifi_password"

sensor:
  - platform: dht
    pin: GPIO26
    temperature:
      name: "Temperatur"
      device_class: temperature
      state_class: measurement
    humidity:
      name: "Luftfugtighed"
      device_class: humidity
      state_class: measurement
    model: DHT22
    update_interval: 30s
```

---

## 2. 🔐 DNS-kryptering på OPNsense (DoT & DoH)

### DNSCrypt-Proxy Server Opsætning (`Services > DNSCrypt-Proxy`)

1. **Cloudflare DoH**: `sdns://AgcAAAAAAAAABzEuMS4xLjEAE2Nsb3VkZmxhcmUtZG5zLmNvbQAvZG5zLXF1ZXJ5`
2. **Quad9 DoH**: `sdns://AgcAAAAAAAAACTkuOS45LjkuOAAZZG5zLnF1YWQ5Lm5ldDo0NDMAL2Rucy1xdWVyeQ`
3. **Google DoH**: `sdns://AgcAAAAAAAAADzguOC44LjggOC44LjQuNAAZZG5zLmdvb2dsZS5jb20AL2Rucy1xdWVyeQ`
4. **AdGuard DoH**: `sdns://AgMAAAAAAAAADTk0LjE0MC4xNAAPZG5zLmFkZ3VhcmQuY29tAC9kbnMtcXVlcnk`

### Unbound Query Forwarding
* I **Services** > **Unbound DNS** > **Query Forwarding**, tilføj en regel der videresender alt domænetrafik (`*`) til `127.0.0.1:5353`.

---

## 3. 🚀 Tailscale Mesh VPN på OPNsense

### Aktivering og Automatisk Opstart ved Reboot
Kør følgende kommandoer via SSH på OPNsense for at sikre, at `tailscaled` starter automatisk ved boot:

```bash
sysrc tailscaled_enable="YES"
mkdir -p /var/run/tailscale
service tailscaled onestart
tailscale up --advertise-routes=192.0.2.0/24 --advertise-exit-node
```

### OPNsense Web UI Synkronisering
* Gå til **VPN** > **Tailscale** > **Settings**:
  - `Enabled` = checked `[x]`
  - `Advertise Exit Node` = checked `[x]`
  - `Advertised Routes` = `192.0.2.0/24` *(erstat med dit eget LAN-subnet)*

### Fordele:
* **Subnet Router (`192.0.2.0/24`)**: Få direkte adgang til alle interne enheder (`192.0.2.x`) fra mobil 5G uden at installere Tailscale på hver enkelt enhed.
* **Exit Node**: Beskyt trafik på offentlige Wi-Fi netværk ved at route mobiltrafik igennem hjemmets OPNsense router.
* **Ingen konflikter med Firma-VPN**: Da Tailscale kører på routeren, påvirkes arbejdslaptops med Cisco AnyConnect / GlobalProtect overhovedet ikke.

---

## 4. 💾 Borg Backup CLI & Integritetstjek

### Repository Mål & Konfiguration
* **Mål-URI**: `ssh://backupuser@192.0.2.50/storage/backups/workstation/backup` *(erstat med din NAS-adresse)*
* **Kryptering**: `repokey-blake2` (Gemt i GNOME Keyring / `BORG_PASSPHRASE`)
* **Miljø**: Fedora Silverblue Toolbox Container (`sudo dnf install -y borgbackup`)

### Manuel Backup Kommando
```bash
export BORG_REPO="ssh://backupuser@192.0.2.50/storage/backups/workstation/backup"

borg create \
    --stats \
    --progress \
    --compression zstd \
    --exclude-caches \
    --exclude "$HOME/Downloads" \
    --exclude "$HOME/.cache" \
    --exclude "$HOME/.local/share/Trash" \
    --exclude "$HOME/.var/app" \
    ::"workstation-{now:%Y-%m-%d_%H:%M:%S}" \
    "$HOME"
```

### Oprydning af Arkiver (Retention Policy)
```bash
borg prune \
    --list \
    --keep-daily=14 \
    --keep-weekly=4 \
    --keep-monthly=12 \
    --keep-yearly=10 \
    "$BORG_REPO"
```

### Integritetstjek (Integrity Check) & Låse-oprydning
* **Hurtigt Integritetstjek** (Indeks & Arkivstruktur):
  ```bash
  borg check --progress "$BORG_REPO"
  ```
* **Dybdegående Data-Integritetstjek** (SHA-256 Bit-rot verifikation af alle datablokke):
  ```bash
  borg check --verify-data --progress "$BORG_REPO"
  ```
* **Fjern Forældet Lås (Break Lock)**:
  ```bash
  borg break-lock "$BORG_REPO"
  ```

