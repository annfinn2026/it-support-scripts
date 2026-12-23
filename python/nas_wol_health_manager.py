#!/usr/bin/env python3
"""
nas_wol_health_manager.py — CLI-værktøj til Wake-on-LAN, sundhedstjek, OS-backup og drift af Linux/OMV NAS.
Kræver kun Python 3 standardbiblioteket + ssh/rsync.

Konfiguration via miljøvariabler (eller standardværdier):
  NAS_IP          IP-adresse på NAS (default: 192.0.2.50 — RFC 5737 eksempel-IP)
  NAS_USER        SSH-bruger (default: root)
  NAS_MAC         MAC-adresse til Wake-on-LAN (default: 00:11:22:33:44:55)
  BROADCAST_IP    Subnet broadcast-adresse (default: 192.0.2.255)
  NAS_NIC         Netværksinterface til WoL-tjek (default: eth0)
  NAS_OS_DISK     OS-disk til partitionstabel/MBR-backup (default: /dev/sda)
  NAS_OS_PART     OS-partition til fsarchiver (default: /dev/sda1)
  BACKUP_ROOT     Backup-sti på NAS (default: /storage/backups)
  HYPERVISOR_HOST SSH-alias på evt. Proxmox-host til backup-sync (default: proxmox)
"""

import argparse
import datetime
import os
import socket
import subprocess
import sys
import time

NAS_IP = os.environ.get("NAS_IP", "192.0.2.50")
NAS_USER = os.environ.get("NAS_USER", "root")
NAS_MAC = os.environ.get("NAS_MAC", "00:11:22:33:44:55")
BROADCAST_IP = os.environ.get("BROADCAST_IP", "192.0.2.255")
WOL_PORT = int(os.environ.get("WOL_PORT", "9"))
NAS_NIC = os.environ.get("NAS_NIC", "eth0")
NAS_OS_DISK = os.environ.get("NAS_OS_DISK", "/dev/sda")
NAS_OS_PART = os.environ.get("NAS_OS_PART", "/dev/sda1")
BACKUP_ROOT = os.environ.get("BACKUP_ROOT", "/storage/backups")
HYPERVISOR_HOST = os.environ.get("HYPERVISOR_HOST", "proxmox")
DEFAULT_BOOT_TIMEOUT = 300


def send_wol(mac: str = NAS_MAC, broadcast: str = BROADCAST_IP, port: int = WOL_PORT) -> None:
    """Sender et standard Wake-on-LAN magic packet over UDP."""
    mac_clean = mac.replace(":", "").replace("-", "")
    if len(mac_clean) != 12:
        raise ValueError(f"Ugyldig MAC-adresse: {mac}")
    magic_packet = b"\xff" * 6 + bytes.fromhex(mac_clean) * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(magic_packet, (broadcast, port))
    print(f"📡 Sendte Wake-on-LAN magic packet til {mac} via {broadcast}:{port}")


def ssh_nas(remote_cmd: str, timeout: int = 10, capture: bool = False) -> subprocess.CompletedProcess:
    """Kører en kommando på NAS over SSH (nøglebaseret BatchMode)."""
    cmd = [
        "ssh",
        "-o", "BatchMode=yes",
        "-o", f"ConnectTimeout={timeout}",
        f"{NAS_USER}@{NAS_IP}",
        remote_cmd,
    ]
    return subprocess.run(cmd, text=True, capture_output=capture)


def cmd_wake(args: argparse.Namespace) -> int:
    """Vækker NAS via WoL og venter til SSH er klar."""
    check = ssh_nas("uptime", timeout=3, capture=True)
    if check.returncode == 0:
        print(f"✅ NAS ({NAS_IP}) er allerede online: {check.stdout.strip()}")
        return 0

    send_wol(NAS_MAC, BROADCAST_IP, WOL_PORT)
    if args.no_wait:
        return 0

    print(f"⏳ Venter på at NAS starter op (op til {args.timeout} sek.)...")
    start = time.monotonic()
    while True:
        res = ssh_nas("uname -r", timeout=3, capture=True)
        elapsed = int(time.monotonic() - start)
        if res.returncode == 0:
            print(f"✅ NAS er online og klar på SSH efter {elapsed} sek. (kerne: {res.stdout.strip()})")
            return 0
        if elapsed >= args.timeout:
            print(f"❌ TIMEOUT efter {elapsed} sek.: NAS svarede ikke på SSH ({NAS_IP}).", file=sys.stderr)
            return 1
        time.sleep(5)


def cmd_status(_args: argparse.Namespace) -> int:
    """Henter samlet sundhedstjek (kerne, pakker, ZFS/DKMS, WoL, diskplads og OS-backups)."""
    script = f"""
echo "=== KERNE & OPPETID ==="
uname -r && uptime
echo "=== DPKG AUDIT ==="
if command -v dpkg >/dev/null 2>&1; then
    AUDIT=$(dpkg --audit)
    [ -z "$AUDIT" ] && echo "OK (0 fejl)" || echo "$AUDIT"
fi
echo "=== DKMS (ZFS) ==="
command -v dkms >/dev/null 2>&1 && dkms status || echo "dkms ikke installeret"
echo "=== ZFS PULJE ==="
command -v zpool >/dev/null 2>&1 && (zpool status -x && zpool list) || echo "ZFS ikke installeret"
echo "=== WAKE-ON-LAN ({NAS_NIC}) ==="
command -v ethtool >/dev/null 2>&1 && (ethtool {NAS_NIC} 2>/dev/null | grep -i wake || true)
echo "=== OS-DISK ({NAS_OS_PART}) ==="
df -h /
command -v tune2fs >/dev/null 2>&1 && (tune2fs -l {NAS_OS_PART} 2>/dev/null | grep -iE "Filesystem state|Lifetime writes|Mount count" || true)
echo "=== SENESTE OS-BACKUPS ==="
ls -lhd {BACKUP_ROOT}/nas-os/nas-os-* 2>/dev/null || echo "Ingen fundet"
"""
    res = ssh_nas(script, timeout=8, capture=False)
    return res.returncode


def cmd_backup_os(args: argparse.Namespace) -> int:
    """Laver live fsarchiver OS-backup samt partitionstabel/MBR og henter evt. lokal kopi."""
    today = datetime.date.today().isoformat()
    remote_dir = f"{BACKUP_ROOT}/nas-os/nas-os-{today}"
    script = f"""set -euo pipefail
BACKUP_DIR="{remote_dir}"
mkdir -p "$BACKUP_DIR"
echo "💾 Gemmer partitionstabel, MBR og systemkonfiguration..."
sfdisk -d {NAS_OS_DISK} > "$BACKUP_DIR/partition-table.sfdisk"
blkid > "$BACKUP_DIR/blkid.txt"
lsblk -f > "$BACKUP_DIR/lsblk.txt"
dd if={NAS_OS_DISK} of="$BACKUP_DIR/mbr-bootloader.img" bs=512 count=2048 status=none
tar -czf "$BACKUP_DIR/etc-config.tar.gz" \
  /etc/openmediavault/config.xml /etc/fstab /etc/cron.d \
  /etc/apt/preferences.d /etc/apt/sources.list /etc/apt/sources.list.d 2>/dev/null || true
echo "📦 Kører fsarchiver live-backup af {NAS_OS_PART}..."
fsarchiver -A -j2 -Z 3 -o savefs "$BACKUP_DIR/os-root.fsa" {NAS_OS_PART}
echo "🔍 Verificerer arkiv..."
fsarchiver archinfo "$BACKUP_DIR/os-root.fsa"
ls -lh "$BACKUP_DIR"
"""
    res = ssh_nas(script, timeout=10, capture=False)
    if res.returncode != 0:
        return res.returncode

    if args.pull:
        local_dir = os.path.expanduser(f"~/nas-os-backups/nas-os-{today}/")
        os.makedirs(local_dir, exist_ok=True)
        print(f"⬇️  Henter lokal kopi til {local_dir} ...")
        pull_cmd = [
            "rsync", "-avP",
            f"{NAS_USER}@{NAS_IP}:{remote_dir}/",
            local_dir,
        ]
        return subprocess.run(pull_cmd).returncode

    return 0


def cmd_sync_backups(args: argparse.Namespace) -> int:
    """Synkroniserer hypervisor-backups fra Proxmox til NAS over hurtig LAN SSH-cipher."""
    src_path = args.source_dir.rstrip("/") + "/"
    dst_path = f"{BACKUP_ROOT}/hypervisor/"
    print(f"🖥️  Synkroniserer backups fra {HYPERVISOR_HOST}:{src_path} til {NAS_IP}:{dst_path} ...")
    pve_cmd = (
        f'rsync -av --delete --exclude="lost+found" '
        f'-e "ssh -T -c chacha20-poly1305@openssh.com -o Compression=no" '
        f'"{src_path}" "{NAS_USER}@{NAS_IP}:{dst_path}"'
    )
    res = subprocess.run(["ssh", "-o", "BatchMode=yes", HYPERVISOR_HOST, pve_cmd])
    return res.returncode


def cmd_poweroff(_args: argparse.Namespace) -> int:
    """Slukker NAS pænt ned via systemctl poweroff."""
    print(f"🛑 Sender pænt poweroff til NAS ({NAS_IP})...")
    res = ssh_nas("nohup sh -c 'sleep 1; systemctl poweroff' >/dev/null 2>&1 &", timeout=8)
    if res.returncode == 0:
        print("✅ NAS lukker nu ned.")
    return res.returncode


def main() -> int:
    parser = argparse.ArgumentParser(
        description="NAS Wake-on-LAN, sundhedstjek, OS-backup og drift (Python stdlib)."
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_wake = sub.add_parser("wake", help="Væk NAS via Wake-on-LAN og vent på SSH")
    p_wake.add_argument("--timeout", type=int, default=DEFAULT_BOOT_TIMEOUT, help="Max ventetid i sek. (default: 300)")
    p_wake.add_argument("--no-wait", action="store_true", help="Send kun WoL-pakken uden at vente")
    p_wake.set_defaults(func=cmd_wake)

    p_status = sub.add_parser("status", help="Vis samlet sundhedstjek fra NAS")
    p_status.set_defaults(func=cmd_status)

    p_bak = sub.add_parser("backup-os", help="Lav verificeret fsarchiver OS-backup")
    p_bak.add_argument("--pull", action="store_true", help="Hent også lokal kopi til ~/nas-os-backups/")
    p_bak.set_defaults(func=cmd_backup_os)

    p_sync = sub.add_parser("sync-backups", help="Synkronisér hypervisor-backups til NAS")
    p_sync.add_argument("--source-dir", default="/mnt/backups", help="Kildemappe på hypervisor (default: /mnt/backups)")
    p_sync.set_defaults(func=cmd_sync_backups)

    p_off = sub.add_parser("poweroff", help="Sluk NAS pænt ned")
    p_off.set_defaults(func=cmd_poweroff)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())
