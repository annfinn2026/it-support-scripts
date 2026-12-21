#!/usr/bin/env python3
"""
ventoy-update — Opdatér Ventoy-bootloader og Linux ISO-images på en Ventoy-USB.

Virker både på Fedora Silverblue-værten og inde fra en Toolbox-container.
Konfiguration: ~/.config/ventoy-update/images.json
"""

from __future__ import annotations

import argparse
import concurrent.futures
import email.utils
import fnmatch
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

# Hvis vi kører inde i en toolbox/container på Silverblue, genstart på værten
if (
    (os.path.exists("/run/.containerenv") or os.path.exists("/run/.toolboxenv"))
    and shutil.which("flatpak-spawn")
    and os.environ.get("VENTOY_UPDATE_ON_HOST") != "1"
):
    env_cmd = [
        "flatpak-spawn",
        "--host",
        "env",
        "VENTOY_UPDATE_ON_HOST=1",
        sys.executable,
        os.path.abspath(__file__),
        *sys.argv[1:],
    ]
    os.execvp("flatpak-spawn", env_cmd)

CONFIG_DIR = Path.home() / ".config" / "ventoy-update"
CONFIG_FILE = CONFIG_DIR / "images.json"
CACHE_DIR = Path.home() / ".cache" / "ventoy-update"
HASH_CACHE_FILE = CACHE_DIR / "hash_cache.json"
STATE_FILE = CACHE_DIR / "state.json"

UA_BROWSER = "Mozilla/5.0 (X11; Linux x86_64) ventoy-update/1.0"
UA_CURL = "curl/8.0"

# Farver (deaktiveres hvis ikke TTY)
USE_COLOR = sys.stdout.isatty()
C_CYAN = "\033[1;36m" if USE_COLOR else ""
C_GREEN = "\033[1;32m" if USE_COLOR else ""
C_YELLOW = "\033[1;33m" if USE_COLOR else ""
C_RED = "\033[1;31m" if USE_COLOR else ""
C_DIM = "\033[2m" if USE_COLOR else ""
C_BOLD = "\033[1m" if USE_COLOR else ""
C_RESET = "\033[0m" if USE_COLOR else ""

_http_cache: dict[tuple[str, str], tuple[str, str]] = {}
_http_lock = threading.Lock()


def header(text: str) -> None:
    print(f"\n{C_CYAN}==> {text}{C_RESET}")


def human_size(num_bytes: int | None) -> str:
    if num_bytes is None:
        return "?"
    size = float(num_bytes)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if size < 1024 or unit == "TB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{int(size)} B"
        size /= 1024
    return f"{size:.1f} TB"


def ver_tuple(text: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", text)]
    return tuple(nums)


def http_get(url: str, ua: str = UA_BROWSER, timeout: int = 20) -> tuple[str, str]:
    key = (url, ua)
    with _http_lock:
        if key in _http_cache:
            return _http_cache[key]
    req = urllib.request.Request(url, headers={"User-Agent": ua})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = resp.read().decode("utf-8", errors="replace")
        final_url = resp.geturl()
    with _http_lock:
        _http_cache[key] = (data, final_url)
    return data, final_url


def http_head_meta(url: str, ua: str = UA_CURL, timeout: int = 15) -> tuple[int | None, float | None]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": ua}, method="HEAD")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            cl = resp.headers.get("Content-Length")
            size = int(cl) if cl and cl.isdigit() else None
            lm = resp.headers.get("Last-Modified")
            mtime = email.utils.parsedate_to_datetime(lm).timestamp() if lm else None
            return size, mtime
    except Exception:
        return None, None


def http_content_length(url: str, ua: str = UA_CURL, timeout: int = 15) -> int | None:
    size, _ = http_head_meta(url, ua=ua, timeout=timeout)
    return size


def parse_checksum_text(
    text: str, filename: str | None = None
) -> tuple[str | None, str]:
    """Udtrækker (hash, algo) fra SHA256SUMS / DIGESTS / allsums-filer."""
    sha256_match: str | None = None
    sha512_match: str | None = None
    fallback_256: str | None = None
    fallback_512: str | None = None

    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or line.startswith("-----"):
            continue
        # Format 1: "<hex>  [*]<filename>" eller bare "<hex>"
        m = re.match(r"^([0-9a-fA-F]{64}|[0-9a-fA-F]{128})(?:\s+\*?(.+))?$", line)
        if m:
            digest = m.group(1).lower()
            fname = (m.group(2) or "").strip()
            algo = "sha256" if len(digest) == 64 else "sha512"
            if filename and fname:
                if os.path.basename(fname) == filename:
                    if algo == "sha256":
                        sha256_match = digest
                    else:
                        sha512_match = digest
            elif not fname:
                if algo == "sha256" and not fallback_256:
                    fallback_256 = digest
                elif algo == "sha512" and not fallback_512:
                    fallback_512 = digest
            else:
                if algo == "sha256" and not fallback_256:
                    fallback_256 = digest
                elif algo == "sha512" and not fallback_512:
                    fallback_512 = digest
            continue
        # Format 2: "SHA256 (filename) = <hex>"
        m2 = re.match(
            r"^(SHA256|SHA512)\s*\(([^)]+)\)\s*=\s*([0-9a-fA-F]{64,128})$",
            line,
            re.IGNORECASE,
        )
        if m2:
            algo = m2.group(1).lower()
            fname = os.path.basename(m2.group(2).strip())
            digest = m2.group(3).lower()
            if not filename or fname == filename:
                if algo == "sha256":
                    sha256_match = digest
                else:
                    sha512_match = digest

    if sha256_match:
        return sha256_match, "sha256"
    if sha512_match:
        return sha512_match, "sha512"
    if fallback_256:
        return fallback_256, "sha256"
    if fallback_512:
        return fallback_512, "sha512"
    return None, "sha256"


@dataclass
class RemoteRelease:
    filename: str
    url: str
    checksum: str | None = None
    checksum_algo: str = "sha256"
    version: str = ""
    note: str = ""


@dataclass
class ImageCheckResult:
    cfg: dict[str, Any]
    local_files: list[Path] = field(default_factory=list)
    remote: RemoteRelease | None = None
    status: str = "unknown"  # ok | update | missing | error
    detail: str = ""


# --- Hash-cache (gør rullende ISO'er som Bazzite lynhurtige ved gentagne tjek) ---
def load_json_file(path: Path) -> dict[str, Any]:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_json_file(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def file_hash(path: Path, algo: str = "sha256", show_progress: bool = False) -> str:
    h = hashlib.new(algo)
    total = path.stat().st_size
    done = 0
    chunk_size = 4 * 1024 * 1024
    with path.open("rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            h.update(chunk)
            done += len(chunk)
            if show_progress and total > 0 and USE_COLOR:
                pct = done * 100 // total
                print(
                    f"\r  Verificerer {algo.upper()}: {pct:3d}% ({human_size(done)}/{human_size(total)})",
                    end="",
                    flush=True,
                )
    if show_progress and USE_COLOR:
        print()
    return h.hexdigest()


def cached_file_hash(path: Path, algo: str, cache: dict[str, Any], lock: threading.Lock) -> str:
    st = path.stat()
    key = f"{path.name}:{st.st_size}:{st.st_mtime_ns}:{algo}"
    with lock:
        if key in cache:
            return cache[key]
    digest = file_hash(path, algo=algo, show_progress=False)
    with lock:
        cache[key] = digest
    return digest


# --- Upstream-resolvers for hver distro-provider ---
def resolve_fedora(cfg: dict[str, Any]) -> RemoteRelease:
    body, _ = http_get("https://fedoraproject.org/releases.json")
    data = json.loads(body)
    variant = cfg["variant"]
    arch = cfg.get("arch", "x86_64")
    matches = [
        item
        for item in data
        if item.get("variant") == variant
        and item.get("arch") == arch
        and str(item.get("version", "")).isdigit()
        and str(item.get("link", "")).endswith(".iso")
    ]
    if not matches:
        raise RuntimeError(f"Ingen stabil Fedora {variant} ({arch}) fundet i releases.json")
    matches.sort(key=lambda x: int(x["version"]), reverse=True)
    best = matches[0]
    url = best["link"]
    return RemoteRelease(
        filename=os.path.basename(urllib.parse.urlparse(url).path),
        url=url,
        checksum=best.get("sha256"),
        checksum_algo="sha256",
        version=str(best["version"]),
    )


def resolve_debian_live(cfg: dict[str, Any]) -> RemoteRelease:
    arch = cfg.get("arch", "amd64")
    desktop = cfg.get("desktop", "gnome")
    base = f"https://cdimage.debian.org/debian-cd/current-live/{arch}/iso-hybrid/"
    body, _ = http_get(base + "SHA256SUMS")
    pat = re.compile(rf"^([0-9a-fA-F]{{64}})\s+\*?(debian-live-([\d\.]+)-{re.escape(arch)}-{re.escape(desktop)}\.iso)$")
    hits = []
    for line in body.splitlines():
        m = pat.match(line.strip())
        if m:
            hits.append((m.group(3), m.group(2), m.group(1).lower()))
    if not hits:
        raise RuntimeError(f"Ingen Debian Live {desktop} ISO fundet i SHA256SUMS")
    hits.sort(key=lambda x: ver_tuple(x[0]), reverse=True)
    _, fname, sha = hits[0]
    return RemoteRelease(filename=fname, url=base + fname, checksum=sha, checksum_algo="sha256")


def resolve_ubuntu_lts(cfg: dict[str, Any]) -> RemoteRelease:
    variant = cfg.get("variant", "live-server-amd64")
    track = cfg.get("track", "lts")
    body, _ = http_get("https://releases.ubuntu.com/")
    vers = sorted(
        set(re.findall(r'href="(\d+\.\d+)/"', body)),
        key=ver_tuple,
        reverse=True,
    )
    if track == "lts":
        candidates = [v for v in vers if int(v.split(".")[0]) % 2 == 0 and int(v.split(".")[1]) == 4]
    else:
        candidates = [track]
    for v in candidates:
        base = f"https://releases.ubuntu.com/{v}/"
        try:
            sb, _ = http_get(base + "SHA256SUMS")
        except Exception:
            continue
        pat = re.compile(rf"^([0-9a-fA-F]{{64}})\s+\*?(ubuntu-([\d\.]+)-{re.escape(variant)}\.iso)$")
        hits = []
        for line in sb.splitlines():
            m = pat.match(line.strip())
            if m:
                hits.append((m.group(3), m.group(2), m.group(1).lower()))
        if hits:
            hits.sort(key=lambda x: ver_tuple(x[0]), reverse=True)
            _, fname, sha = hits[0]
            return RemoteRelease(filename=fname, url=base + fname, checksum=sha, checksum_algo="sha256", version=v)
    raise RuntimeError(f"Ingen Ubuntu ({track} / {variant}) ISO fundet")


def resolve_ubuntu_studio(cfg: dict[str, Any]) -> RemoteRelease:
    root_url = "https://cdimage.ubuntu.com/ubuntustudio/releases/"
    body, _ = http_get(root_url)
    vers = sorted(
        set(re.findall(r'href="(\d+\.\d+(?:\.\d+)?)/"', body)),
        key=ver_tuple,
        reverse=True,
    )
    for v in vers[:6]:
        base = f"{root_url}{v}/release/"
        try:
            sb, _ = http_get(base + "SHA256SUMS")
        except Exception:
            continue
        pat = re.compile(r"^([0-9a-fA-F]{64})\s+\*?(ubuntustudio-([\d\.]+)-desktop-amd64\.iso)$")
        hits = []
        for line in sb.splitlines():
            m = pat.match(line.strip())
            if m:
                hits.append((m.group(3), m.group(2), m.group(1).lower()))
        if hits:
            hits.sort(key=lambda x: ver_tuple(x[0]), reverse=True)
            _, fname, sha = hits[0]
            return RemoteRelease(filename=fname, url=base + fname, checksum=sha, checksum_algo="sha256", version=v)
    raise RuntimeError("Ingen Ubuntu Studio release fundet")


def resolve_fixed_checksum(cfg: dict[str, Any]) -> RemoteRelease:
    iso_url = cfg["iso_url"]
    filename = cfg.get("filename") or os.path.basename(urllib.parse.urlparse(iso_url).path)
    checksum = None
    algo = "sha256"
    if cfg.get("checksum_url"):
        body, _ = http_get(cfg["checksum_url"])
        checksum, algo = parse_checksum_text(body, filename)
    return RemoteRelease(filename=filename, url=iso_url, checksum=checksum, checksum_algo=algo)


def resolve_cachyos(cfg: dict[str, Any]) -> RemoteRelease:
    edition = cfg.get("edition", "desktop")
    base = f"https://mirror.cachyos.org/ISO/{edition}/"
    body, _ = http_get(base)
    dirs = sorted(set(re.findall(r'href="(\d{6})/"', body)), reverse=True)
    if not dirs:
        raise RuntimeError(f"Ingen CachyOS {edition}-mapper fundet")
    latest = dirs[0]
    fname = f"cachyos-{edition}-linux-{latest}.iso"
    iso_url = f"https://iso.cachyos.org/{edition}/{latest}/{fname}"
    sha = None
    algo = "sha256"
    try:
        sb, _ = http_get(f"{base}{latest}/{fname}.sha256")
        sha, algo = parse_checksum_text(sb, fname)
    except Exception:
        try:
            sb, _ = http_get(iso_url + ".sha256")
            sha, algo = parse_checksum_text(sb, fname)
        except Exception:
            pass
    return RemoteRelease(filename=fname, url=iso_url, checksum=sha, checksum_algo=algo, version=latest)


def resolve_kde_neon(cfg: dict[str, Any]) -> RemoteRelease:
    edition = cfg.get("edition", "user")
    base = f"https://files.kde.org/neon/images/desk/{edition}/"
    body, _ = http_get(base)
    dirs = sorted(set(re.findall(r'href="(\d{8}-\d{4})/"', body)), reverse=True)
    if not dirs:
        raise RuntimeError(f"Ingen KDE neon {edition}-builds fundet")
    latest = dirs[0]
    dir_url = f"{base}{latest}/"
    b2, _ = http_get(dir_url)
    isos = sorted(set(re.findall(rf'href="(neon-{re.escape(edition)}-[^"]*{re.escape(latest)}\.iso)"', b2)))
    if not isos:
        raise RuntimeError(f"Ingen ISO fundet i {dir_url}")
    fname = isos[0]
    sha = None
    algo = "sha256"
    try:
        sb, _ = http_get(dir_url + fname.replace(".iso", ".sha256sum"))
        sha, algo = parse_checksum_text(sb, fname)
    except Exception:
        pass
    return RemoteRelease(filename=fname, url=dir_url + fname, checksum=sha, checksum_algo=algo, version=latest)


def resolve_qubes(cfg: dict[str, Any]) -> RemoteRelease:
    base = "https://ftp.qubes-os.org/iso/"
    body, _ = http_get(base)
    # Kun stabile releases (udelukker -rc/-alpha/-beta)
    isos = sorted(
        set(re.findall(r'href="(Qubes-R(\d+\.\d+(?:\.\d+)?)-x86_64\.iso)"', body)),
        key=lambda x: ver_tuple(x[1]),
        reverse=True,
    )
    if not isos:
        raise RuntimeError("Ingen stabil Qubes OS ISO fundet")
    fname = isos[0][0]
    sha = None
    algo = "sha256"
    try:
        sb, _ = http_get(base + fname + ".DIGESTS")
        sha, algo = parse_checksum_text(sb, fname)
    except Exception:
        pass
    return RemoteRelease(filename=fname, url=base + fname, checksum=sha, checksum_algo=algo)


def resolve_zorin(cfg: dict[str, Any]) -> RemoteRelease:
    edition = cfg.get("edition", "Core")
    root_url = "https://mirrors.edge.kernel.org/zorinos-isos/"
    body, _ = http_get(root_url)
    majors = sorted(set(re.findall(r'href="(\d+)/"', body)), key=int, reverse=True)
    for maj in majors:
        dir_url = f"{root_url}{maj}/"
        b2, _ = http_get(dir_url)
        pat = rf'href="(Zorin-OS-{re.escape(maj)}(?:\.\d+)?-{re.escape(edition)}-64-bit(?:-r\d+)?\.iso)"'
        isos = set(re.findall(pat, b2))
        if not isos:
            continue

        def zorin_key(name: str) -> tuple[int, int, int]:
            m = re.match(r"Zorin-OS-(\d+)(?:\.(\d+))?-.*?(?:-r(\d+))?\.iso$", name)
            if not m:
                return (0, 0, 0)
            return (int(m.group(1)), int(m.group(2) or 0), int(m.group(3) or 0))

        fname = sorted(isos, key=zorin_key, reverse=True)[0]
        sha = None
        algo = "sha256"
        try:
            sb, _ = http_get(dir_url + "SHA256SUMS.txt")
            sha, algo = parse_checksum_text(sb, fname)
        except Exception:
            pass
        return RemoteRelease(filename=fname, url=dir_url + fname, checksum=sha, checksum_algo=algo)
    raise RuntimeError(f"Ingen Zorin OS {edition} ISO fundet")


def resolve_kazeta(cfg: dict[str, Any]) -> RemoteRelease:
    body, _ = http_get("https://kazeta.org/")
    urls = sorted(set(re.findall(r'https://installer\.kazeta\.org/kazeta-[^"\s<>]+\.iso', body)), reverse=True)
    if not urls:
        raise RuntimeError("Ingen Kazeta installer-ISO fundet på kazeta.org")
    url = urls[0]
    fname = os.path.basename(urllib.parse.urlparse(url).path)
    return RemoteRelease(filename=fname, url=url, checksum=None, note="ingen upstream tjeksum")


def resolve_avlinux(cfg: dict[str, Any]) -> RemoteRelease:
    root_url = "https://downloads.bandshed.net/"
    body, _ = http_get(root_url)
    dirs = sorted(set(re.findall(r'href="(AVL_MX[eE]_\d+/)"', body)), key=ver_tuple, reverse=True)
    if not dirs:
        raise RuntimeError("Ingen AVL_MXe-mappe fundet på downloads.bandshed.net")
    dir_url = root_url + dirs[0]
    b2, _ = http_get(dir_url)
    isos = sorted(set(re.findall(r'href="(AVL_MX[^"]+\.iso)"', b2)), key=ver_tuple, reverse=True)
    if not isos:
        raise RuntimeError(f"Ingen ISO fundet i {dir_url}")
    fname = isos[0]
    sha = None
    algo = "sha256"
    try:
        sb, _ = http_get(dir_url + fname + ".sha256")
        sha, algo = parse_checksum_text(sb, fname)
    except Exception:
        pass
    return RemoteRelease(filename=fname, url=dir_url + fname, checksum=sha, checksum_algo=algo)


def resolve_sparky(cfg: dict[str, Any]) -> RemoteRelease:
    desktop = cfg["desktop"]
    channel = cfg.get("channel", "stable")  # "stable" (fx 8.4) eller "rolling" (fx 2026.09)
    rss_url = f"https://sourceforge.net/projects/sparkylinux/rss?path=/{desktop}"
    body, _ = http_get(rss_url)
    links = re.findall(
        rf"<link>(https://sourceforge\.net/projects/sparkylinux/files/{re.escape(desktop)}/(sparkylinux-([\d\.]+)-x86_64-{re.escape(desktop)}\.iso)/download)</link>",
        body,
    )
    filtered = []
    for url, fname, ver in links:
        major = int(ver.split(".")[0])
        if channel == "stable" and major < 100:
            filtered.append((ver, fname, url))
        elif channel == "rolling" and major >= 2000:
            filtered.append((ver, fname, url))
    if not filtered:
        raise RuntimeError(f"Ingen SparkyLinux {desktop} ({channel}) ISO fundet")
    filtered.sort(key=lambda x: ver_tuple(x[0]), reverse=True)
    ver, fname, url = filtered[0]
    sha = None
    algo = "sha256"
    try:
        allsums_url = f"https://sourceforge.net/projects/sparkylinux/files/{desktop}/{fname}.allsums.txt/download"
        sb, _ = http_get(allsums_url, ua=UA_CURL)
        sha, algo = parse_checksum_text(sb, fname)
    except Exception:
        pass
    return RemoteRelease(filename=fname, url=url, checksum=sha, checksum_algo=algo, version=ver)


def resolve_github_release(cfg: dict[str, Any]) -> RemoteRelease:
    repo = cfg["repo"]
    asset_re = re.compile(cfg["asset_regex"])
    checksum_re = re.compile(cfg["checksum_regex"]) if cfg.get("checksum_regex") else None
    body, _ = http_get(f"https://api.github.com/repos/{repo}/releases/latest")
    data = json.loads(body)
    iso_asset = None
    chk_asset = None
    for a in data.get("assets", []):
        if not iso_asset and asset_re.search(a["name"]):
            iso_asset = a
        if checksum_re and not chk_asset and checksum_re.search(a["name"]):
            chk_asset = a
    if not iso_asset:
        raise RuntimeError(f"Ingen asset matchede {cfg['asset_regex']} i {repo}")
    sha = None
    algo = "sha256"
    if chk_asset:
        try:
            sb, _ = http_get(chk_asset["browser_download_url"])
            sha, algo = parse_checksum_text(sb, iso_asset["name"])
        except Exception:
            pass
    return RemoteRelease(
        filename=iso_asset["name"],
        url=iso_asset["browser_download_url"],
        checksum=sha,
        checksum_algo=algo,
        version=data.get("tag_name", ""),
    )


PROVIDERS = {
    "fedora": resolve_fedora,
    "debian_live": resolve_debian_live,
    "ubuntu_lts": resolve_ubuntu_lts,
    "ubuntu_studio": resolve_ubuntu_studio,
    "fixed_checksum": resolve_fixed_checksum,
    "cachyos": resolve_cachyos,
    "kde_neon": resolve_kde_neon,
    "qubes": resolve_qubes,
    "zorin": resolve_zorin,
    "kazeta": resolve_kazeta,
    "avlinux": resolve_avlinux,
    "sparky": resolve_sparky,
    "github_release": resolve_github_release,
}


# --- Ventoy USB-detektion & bootloader-opdatering ---
@dataclass
class VentoyDevice:
    disk_path: str | None
    data_part: str | None
    mount_point: Path | None
    model: str = ""
    size_bytes: int | None = None


def detect_ventoy_device(mount_override: str | None, device_override: str | None) -> VentoyDevice:
    out = subprocess.check_output(
        ["lsblk", "-J", "-b", "-o", "NAME,PATH,PKNAME,TYPE,LABEL,MOUNTPOINT,TRAN,SIZE,MODEL"],
        text=True,
    )
    devs = json.loads(out).get("blockdevices", [])

    def inspect_disk(d: dict[str, Any]) -> VentoyDevice | None:
        children = d.get("children") or []
        has_vtoyefi = any((c.get("label") or "").upper() == "VTOYEFI" for c in children)
        ventoy_part = next(
            (c for c in children if (c.get("label") or "").lower() == "ventoy"),
            None,
        )
        if not has_vtoyefi and not ventoy_part:
            return None
        data_part = ventoy_part or next(
            (c for c in children if (c.get("label") or "").upper() != "VTOYEFI"),
            None,
        )
        mp = Path(data_part["mountpoint"]) if data_part and data_part.get("mountpoint") else None
        return VentoyDevice(
            disk_path=d.get("path"),
            data_part=data_part.get("path") if data_part else None,
            mount_point=mp,
            model=(d.get("model") or "").strip(),
            size_bytes=d.get("size"),
        )

    found: VentoyDevice | None = None
    for d in devs:
        if d.get("type") != "disk":
            continue
        if device_override and d.get("path") != device_override:
            continue
        cand = inspect_disk(d)
        if cand:
            found = cand
            break

    if mount_override:
        mp = Path(mount_override)
        if not mp.is_dir():
            raise RuntimeError(f"Mount-sti findes ikke: {mp}")
        if found:
            found.mount_point = mp
            return found
        return VentoyDevice(disk_path=device_override, data_part=None, mount_point=mp)

    if not found:
        default_mp = Path(f"/run/media/{os.environ.get('USER', '')}/Ventoy")
        if default_mp.is_dir():
            return VentoyDevice(disk_path=device_override, data_part=None, mount_point=default_mp)
        raise RuntimeError(
            "Ingen Ventoy-USB fundet. Tilslut din Ventoy-USB (eller angiv --mount / --device)."
        )

    if not found.mount_point and found.data_part:
        print(f"Monterer {found.data_part} via udisksctl...")
        res = subprocess.run(
            ["udisksctl", "mount", "-b", found.data_part],
            capture_output=True,
            text=True,
        )
        if res.returncode != 0:
            raise RuntimeError(f"Kunne ikke montere {found.data_part}: {res.stderr.strip()}")
        m = re.search(r"at\s+(.+?)\.?\s*$", res.stdout)
        if m:
            found.mount_point = Path(m.group(1).strip())
        else:
            # Genindlæs mountpoint via lsblk
            return detect_ventoy_device(None, found.disk_path)

    return found


def fetch_latest_ventoy() -> tuple[str, str, str, str | None]:
    """Returnerer (version, filename, tarball_url, sha256)."""
    body, _ = http_get("https://api.github.com/repos/ventoy/Ventoy/releases/latest")
    data = json.loads(body)
    version = data["tag_name"].lstrip("v")
    tar_asset = next(
        (a for a in data.get("assets", []) if a["name"].endswith("-linux.tar.gz")),
        None,
    )
    sha_asset = next(
        (a for a in data.get("assets", []) if a["name"].lower() == "sha256.txt"),
        None,
    )
    if not tar_asset:
        raise RuntimeError("Kunne ikke finde Ventoy linux.tar.gz i seneste GitHub release")
    sha = None
    if sha_asset:
        sb, _ = http_get(sha_asset["browser_download_url"])
        sha, _ = parse_checksum_text(sb, tar_asset["name"])
    return version, tar_asset["name"], tar_asset["browser_download_url"], sha


def update_ventoy_bootloader(dev: VentoyDevice, check_only: bool, auto_yes: bool) -> bool:
    header("Ventoy Bootloader")
    try:
        latest_ver, tar_name, tar_url, tar_sha = fetch_latest_ventoy()
    except Exception as e:
        print(f"  {C_RED}✗ Kunne ikke tjekke seneste Ventoy-version: {e}{C_RESET}")
        return False

    state = load_json_file(STATE_FILE)
    recorded_ver = state.get("ventoy_version")
    disk_desc = f"{dev.disk_path} ({dev.model}, {human_size(dev.size_bytes)})" if dev.disk_path else "ukendt disk"
    print(f"  Enhed:            {disk_desc}")
    print(f"  Seneste på GitHub: {C_BOLD}v{latest_ver}{C_RESET}")
    if recorded_ver:
        status_str = (
            f"{C_GREEN}✓ Opdateret{C_RESET}"
            if recorded_ver == latest_ver
            else f"{C_YELLOW}↑ Opdatering tilgængelig (registreret: v{recorded_ver}){C_RESET}"
        )
        print(f"  Status:           {status_str}")
    else:
        print(f"  Status:           {C_DIM}Installeret version vises når Ventoy2Disk.sh -u køres med sudo{C_RESET}")

    if check_only:
        return True

    if recorded_ver == latest_ver and not auto_yes:
        ans = input(f"  Ventoy v{latest_ver} er allerede registreret. Kør Ventoy2Disk.sh -u alligevel? [j/N] ").strip().lower()
        if ans not in ("j", "ja", "y", "yes"):
            return True
    elif recorded_ver == latest_ver and auto_yes:
        print(f"  {C_GREEN}✓ Ventoy v{latest_ver} er allerede opdateret (springer over).{C_RESET}")
        return True

    if not dev.disk_path:
        print(f"  {C_RED}✗ Kan ikke opdatere Ventoy bootloader uden fysisk enhedssti (brug --device /dev/sdX).{C_RESET}")
        return False

    if not auto_yes:
        ans = input(
            f"  Opdatér Ventoy bootloader på {dev.disk_path} til v{latest_ver} (ikke-destruktiv, bevarer alle ISO'er)? [J/n] "
        ).strip().lower()
        if ans in ("n", "nej", "no"):
            print("  Springer Ventoy bootloader over.")
            return True

    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    tar_path = CACHE_DIR / tar_name
    need_dl = True
    if tar_path.exists() and tar_sha:
        if file_hash(tar_path, "sha256") == tar_sha:
            need_dl = False
            print(f"  Bruger cachet {tar_name} (SHA-256 OK).")

    if need_dl:
        print(f"  Henter {tar_name}...")
        subprocess.run(
            ["curl", "-fL", "--progress-bar", "-o", str(tar_path), tar_url],
            check=True,
        )
        if tar_sha:
            got = file_hash(tar_path, "sha256")
            if got != tar_sha:
                tar_path.unlink(missing_ok=True)
                raise RuntimeError(f"SHA-256 fejl for {tar_name}! Forventede {tar_sha}, fik {got}")
            print(f"  {C_GREEN}✓ SHA-256 verificeret.{C_RESET}")

    with tempfile.TemporaryDirectory(prefix="ventoy-update-") as tmpdir:
        with tarfile.open(tar_path, "r:gz") as tf:
            tf.extractall(tmpdir, filter="data")
        extracted = next(Path(tmpdir).glob("ventoy-*"))
        script = extracted / "Ventoy2Disk.sh"
        print(f"  Kører: sudo {script.name} -u {dev.disk_path}")
        proc = subprocess.run(
            ["sudo", str(script), "-u", dev.disk_path],
            cwd=str(extracted),
        )
        if proc.returncode == 0:
            state["ventoy_version"] = latest_ver
            save_json_file(STATE_FILE, state)
            print(f"  {C_GREEN}✓ Ventoy bootloader opdateret til v{latest_ver}!{C_RESET}")
            return True
        else:
            print(f"  {C_RED}✗ Ventoy2Disk.sh afsluttede med fejlkode {proc.returncode}.{C_RESET}")
            return False


# --- ISO-tjek & download ---
def find_local_matches(mount_point: Path, globs: list[str]) -> list[Path]:
    matches: list[Path] = []
    try:
        entries = list(mount_point.iterdir())
    except OSError:
        return []
    for entry in entries:
        if not entry.is_file():
            continue
        if entry.name.startswith("."):
            continue
        for g in globs:
            if fnmatch.fnmatch(entry.name, g):
                matches.append(entry)
                break
    return sorted(matches)


def check_one_image(
    cfg: dict[str, Any],
    mount_point: Path,
    hash_cache: dict[str, Any],
    cache_lock: threading.Lock,
    verify_local: bool = False,
) -> ImageCheckResult:
    res = ImageCheckResult(cfg=cfg)
    globs = cfg.get("local_glob") or []
    res.local_files = find_local_matches(mount_point, globs)

    provider_name = cfg.get("provider")
    resolver = PROVIDERS.get(provider_name or "")
    if not resolver:
        res.status = "error"
        res.detail = f"Ukendt provider: {provider_name}"
        return res

    try:
        remote = resolver(cfg)
        res.remote = remote
    except Exception as e:
        res.status = "error"
        res.detail = str(e)
        return res

    local_names = [p.name for p in res.local_files]
    if not res.local_files:
        res.status = "missing"
        res.detail = f"Mangler -> {remote.filename}"
        return res

    if remote.filename in local_names:
        target = mount_point / remote.filename
        if remote.checksum and cfg.get("provider") == "fixed_checksum":
            # Rullende samme-filnavn ISO (fx Bazzite): tjek cache først, ellers hurtig HTTP HEAD
            st = target.stat()
            cache_key = f"{target.name}:{st.st_size}:{st.st_mtime_ns}:{remote.checksum_algo}"
            with cache_lock:
                cached_digest = hash_cache.get(cache_key)
            if cached_digest:
                if cached_digest == remote.checksum:
                    res.status = "ok"
                    res.detail = f"{remote.filename} (SHA OK)"
                else:
                    res.status = "update"
                    res.detail = f"{remote.filename} (ny build tilgængelig)"
            elif not verify_local:
                r_size, r_mtime = http_head_meta(remote.url)
                if r_size is not None and r_size != st.st_size:
                    res.status = "update"
                    res.detail = f"{remote.filename} (ny build: {human_size(st.st_size)} -> {human_size(r_size)})"
                elif r_mtime is not None and (st.st_mtime + 3600) < r_mtime:
                    res.status = "update"
                    res.detail = f"{remote.filename} (nyere build på server)"
                else:
                    local_digest = cached_file_hash(target, remote.checksum_algo, hash_cache, cache_lock)
                    if local_digest == remote.checksum:
                        res.status = "ok"
                        res.detail = f"{remote.filename} (SHA OK)"
                    else:
                        res.status = "update"
                        res.detail = f"{remote.filename} (ny build tilgængelig)"
            else:
                local_digest = cached_file_hash(target, remote.checksum_algo, hash_cache, cache_lock)
                if local_digest == remote.checksum:
                    res.status = "ok"
                    res.detail = f"{remote.filename} (SHA OK)"
                else:
                    res.status = "update"
                    res.detail = f"{remote.filename} (ny build tilgængelig)"
        else:
            res.status = "ok"
            res.detail = remote.filename
    else:
        old_str = ", ".join(local_names)
        res.status = "update"
        res.detail = f"{old_str} -> {remote.filename}"

    return res


def download_and_replace_iso(
    res: ImageCheckResult,
    mount_point: Path,
    keep_old: bool,
    hash_cache: dict[str, Any],
) -> bool:
    assert res.remote is not None
    remote = res.remote
    final_path = mount_point / remote.filename
    part_path = mount_point / f".ventoy-update.{remote.filename}.part"

    print(f"\n{C_BOLD}[{res.cfg['id']}] {res.cfg['name']}{C_RESET}")
    print(f"  Kilde: {remote.url}")

    # Tjek ledig plads
    remote_size = http_content_length(remote.url)
    free_bytes = shutil.disk_usage(mount_point).free
    part_existing = part_path.stat().st_size if part_path.exists() else 0
    if remote_size is not None:
        needed = max(0, remote_size - part_existing) + 256 * 1024 * 1024
        print(f"  Størrelse: {human_size(remote_size)} | Ledig plads på USB: {human_size(free_bytes)}")
        if free_bytes < needed:
            print(
                f"  {C_RED}✗ Ikke nok ledig plads på {mount_point} "
                f"(kræver {human_size(needed)}, har {human_size(free_bytes)}).{C_RESET}"
            )
            return False

    cmd = [
        "curl",
        "-fL",
        "--progress-bar",
        "-C",
        "-",
        "-A",
        UA_CURL,
        "-o",
        str(part_path),
        remote.url,
    ]
    proc = subprocess.run(cmd)
    if proc.returncode != 0:
        print(f"  {C_RED}✗ Download fejlede (curl kode {proc.returncode}). Delvis fil gemt til resume.{C_RESET}")
        return False

    if remote.checksum:
        got = file_hash(part_path, algo=remote.checksum_algo, show_progress=True)
        if got != remote.checksum:
            print(f"  {C_RED}✗ {remote.checksum_algo.upper()}-fejl!{C_RESET}")
            print(f"    Forventet: {remote.checksum}")
            print(f"    Faktisk:   {got}")
            part_path.unlink(missing_ok=True)
            return False
        print(f"  {C_GREEN}✓ {remote.checksum_algo.upper()} verificeret.{C_RESET}")
    else:
        print(f"  {C_YELLOW}⚠ Ingen upstream tjeksum tilgængelig — gemmer uden tjeksum-kontrol.{C_RESET}")

    os.replace(part_path, final_path)

    # Opdatér hash-cache
    if remote.checksum:
        st = final_path.stat()
        key = f"{final_path.name}:{st.st_size}:{st.st_mtime_ns}:{remote.checksum_algo}"
        hash_cache[key] = remote.checksum

    # Slet gamle versioner hvis ikke --keep-old
    if not keep_old:
        for old_p in res.local_files:
            if old_p.resolve() != final_path.resolve() and old_p.exists():
                old_sz = human_size(old_p.stat().st_size)
                old_p.unlink()
                print(f"  {C_DIM}Slettede gammel version: {old_p.name} ({old_sz}){C_RESET}")

    print(f"  {C_GREEN}✓ Klar: {final_path.name}{C_RESET}")
    return True


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="ventoy-update",
        description="Opdatér Ventoy-bootloader og Linux ISO-images på en Ventoy-USB.",
    )
    parser.add_argument(
        "targets",
        nargs="*",
        help="Valgfrie distro-ID'er der skal tjekkes/opdateres (tom = alle aktiverede)",
    )
    parser.add_argument("-c", "--check", action="store_true", help="Kun tjek status (dry-run, ingen ændringer)")
    parser.add_argument("--ventoy-only", action="store_true", help="Opdatér kun selve Ventoy-bootloaderen")
    parser.add_argument("--isos-only", action="store_true", help="Opdatér kun ISO-images (spring Ventoy over)")
    parser.add_argument("--keep-old", action="store_true", help="Behold gamle ISO-filer efter opdatering")
    parser.add_argument("--verify-local", action="store_true", help="Tving fuld SHA-256-hash af lokale rullende ISO'er")
    parser.add_argument("-y", "--yes", action="store_true", help="Bekræft automatisk uden spørgsmål")
    parser.add_argument("--list", action="store_true", help="Vis alle konfigurerede distroer og config-sti")
    parser.add_argument("--edit", action="store_true", help="Åbn images.json i editor")
    parser.add_argument("--mount", help="Angiv Ventoy mount-mappe manuelt")
    parser.add_argument("--device", help="Angiv Ventoy blok-enhed manuelt (f.eks. /dev/sda)")
    args = parser.parse_args()

    if not CONFIG_FILE.exists():
        print(f"{C_RED}Fejl: Konfigurationsfil mangler: {CONFIG_FILE}{C_RESET}", file=sys.stderr)
        return 1

    if args.edit:
        editor = os.environ.get("EDITOR") or shutil.which("nano") or shutil.which("vi") or "vi"
        return subprocess.call([editor, str(CONFIG_FILE)])

    cfg_data = load_json_file(CONFIG_FILE)
    images: list[dict[str, Any]] = cfg_data.get("images", [])

    if args.list:
        print(f"Konfigurationsfil: {CONFIG_FILE}\n")
        for img in images:
            flag = f"{C_GREEN}aktiv{C_RESET}" if img.get("enabled", True) else f"{C_DIM}deakt.{C_RESET}"
            print(f"  {img['id']:20s} [{flag}]  {img['name']}  ({img['provider']})")
        return 0

    try:
        dev = detect_ventoy_device(args.mount, args.device)
    except Exception as e:
        print(f"{C_RED}✗ {e}{C_RESET}", file=sys.stderr)
        return 1

    errors = 0

    # 1. Ventoy bootloader
    if not args.isos_only and not args.targets:
        if not update_ventoy_bootloader(dev, check_only=args.check, auto_yes=args.yes):
            errors += 1

    if args.ventoy_only:
        return 1 if errors else 0

    if not dev.mount_point or not dev.mount_point.is_dir():
        print(f"{C_RED}✗ Ventoy data-partition er ikke monteret.{C_RESET}", file=sys.stderr)
        return 1

    # Filtrér mål-images
    if args.targets:
        by_id = {img["id"]: img for img in images}
        selected = []
        for t in args.targets:
            if t not in by_id:
                print(f"{C_RED}✗ Ukendt distro-ID: '{t}' (kør 'ventoy-update --list'){C_RESET}", file=sys.stderr)
                return 1
            selected.append(by_id[t])
    else:
        selected = [img for img in images if img.get("enabled", True)]

    usage = shutil.disk_usage(dev.mount_point)
    header(
        f"ISO-Images på {dev.mount_point} "
        f"({human_size(usage.used)} / {human_size(usage.total)} brugt, {human_size(usage.free)} ledig)"
    )
    print(f"  Tjekker {len(selected)} distroer mod upstream...")

    hash_cache = load_json_file(HASH_CACHE_FILE)
    cache_lock = threading.Lock()

    results_map: dict[str, ImageCheckResult] = {}
    with concurrent.futures.ThreadPoolExecutor(max_workers=8) as pool:
        futs = {
            pool.submit(check_one_image, img, dev.mount_point, hash_cache, cache_lock, args.verify_local): img["id"]
            for img in selected
        }
        for fut in concurrent.futures.as_completed(futs):
            img_id = futs[fut]
            results_map[img_id] = fut.result()

    save_json_file(HASH_CACHE_FILE, hash_cache)

    ordered_results = [results_map[img["id"]] for img in selected]
    to_update: list[ImageCheckResult] = []

    print()
    for r in ordered_results:
        img_id = r.cfg["id"]
        if r.status == "ok":
            badge = f"{C_GREEN}✓ Opdateret {C_RESET}"
        elif r.status == "update":
            badge = f"{C_YELLOW}↑ Opdatering{C_RESET}"
            to_update.append(r)
        elif r.status == "missing":
            badge = f"{C_CYAN}+ Mangler   {C_RESET}"
            to_update.append(r)
        else:
            badge = f"{C_RED}✗ Fejl      {C_RESET}"
            errors += 1
        print(f"  {badge}  {img_id:20s}  {r.detail}")

    print(
        f"\nOpsummering: {sum(1 for r in ordered_results if r.status == 'ok')} opdateret, "
        f"{len(to_update)} klar til download, {sum(1 for r in ordered_results if r.status == 'error')} fejl."
    )

    if args.check or not to_update:
        if not to_update and errors == 0:
            print(f"{C_GREEN}✓ Alle valgte ISO-images er helt opdaterede!{C_RESET}")
        return 1 if errors else 0

    if not args.yes:
        names = ", ".join(r.cfg["id"] for r in to_update)
        ans = input(f"\nHent & opdatér {len(to_update)} ISO(er) ({names})? [J/n] ").strip().lower()
        if ans in ("n", "nej", "no"):
            print("Afbrudt — ingen ISO'er ændret.")
            return 0

    header(f"Downloader {len(to_update)} ISO-image(s)")
    for r in to_update:
        ok = download_and_replace_iso(r, dev.mount_point, args.keep_old, hash_cache)
        save_json_file(HASH_CACHE_FILE, hash_cache)
        if not ok:
            errors += 1

    print("\nSynkroniserer filsystem (sync)...")
    os.sync()

    if errors == 0:
        print(f"{C_GREEN}✓ Færdig! USB-nøglen kan nu skubbes sikkert ud.{C_RESET}")
    else:
        print(f"{C_RED}⚠ Færdig med {errors} fejl — tjek outputtet ovenfor.{C_RESET}")

    return 1 if errors else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print(f"\n{C_YELLOW}Afbrudt af bruger (delvise downloads kan genoptages ved næste kørsel).{C_RESET}")
        sys.exit(130)
