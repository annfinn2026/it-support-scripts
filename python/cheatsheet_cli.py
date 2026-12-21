#!/usr/bin/env python3
"""
cheatsheet_cli.py — Terminal-baseret Markdown-opslagsværk med sektion-søgning,
farvet visning og SHA-256/mtime synkronisering på tværs af enheder via SSH/SCP.

Konfiguration via miljøvariabler (eller standardværdier):
  CHEATSHEET_FILE         Sti til Markdown-cheatsheet (default: ~/CHEATSHEET.md eller repoets docs/linux_sysadmin_cheatsheet.md)
  CHEATSHEET_REMOTE_HOST  SSH-alias til synkroniseringsserver (default: vps)
  CHEATSHEET_REMOTE_DIR   Mappe på remote-server (default: cheatsheet)

Brug:
  ./cheatsheet_cli.py                 Vis hele cheatsheetet
  ./cheatsheet_cli.py <søgeord>       Vis sektion(er) hvor overskriften matcher (ellers fuldtekstsøgning)
  ./cheatsheet_cli.py -a <søgeord>    Vis ALLE sektioner hvor søgeordet nævnes (inkl. brødtekst)
  ./cheatsheet_cli.py <nr>            Vis en bestemt sektion efter nummer (f.eks. 2)
  ./cheatsheet_cli.py list            Vis indholdsfortegnelse over sektioner
  ./cheatsheet_cli.py edit            Hent nyeste fra remote, redigér og upload kun ved ændringer (SHA-256)
  ./cheatsheet_cli.py sync            Smart tovejs-synk baseret på SHA-256 + mtime
  ./cheatsheet_cli.py pull            Hent altid fra remote
  ./cheatsheet_cli.py push            Send altid til remote
"""

import hashlib
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path


def resolve_cheatsheet_path() -> Path:
    env_path = os.environ.get("CHEATSHEET_FILE")
    if env_path:
        return Path(env_path).expanduser()
    home_default = Path.home() / "CHEATSHEET.md"
    if home_default.exists():
        return home_default
    repo_fallback = Path(__file__).resolve().parent.parent / "docs" / "linux_sysadmin_cheatsheet.md"
    if repo_fallback.exists():
        return repo_fallback
    return home_default


CHEATSHEET = resolve_cheatsheet_path()
REMOTE_HOST = os.environ.get("CHEATSHEET_REMOTE_HOST", "vps")
REMOTE_DIR = os.environ.get("CHEATSHEET_REMOTE_DIR", "cheatsheet")
REMOTE_FILE = f"{REMOTE_DIR}/{CHEATSHEET.name}"
SSH_OPTS = ["-o", "BatchMode=yes", "-o", "ConnectTimeout=5"]

USE_COLOR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None
BOLD = "\033[1m" if USE_COLOR else ""
CYAN = "\033[36m" if USE_COLOR else ""
YELLOW = "\033[33m" if USE_COLOR else ""
GREEN = "\033[32m" if USE_COLOR else ""
DIM = "\033[2m" if USE_COLOR else ""
RESET = "\033[0m" if USE_COLOR else ""


def format_line(line: str) -> str:
    if line.startswith("# "):
        return f"{BOLD}{CYAN}{line[2:]}{RESET}"
    if line.startswith("## "):
        return f"\n{BOLD}{YELLOW}{line[3:]}{RESET}"
    if line.strip() == "---":
        return f"{DIM}{'─' * 60}{RESET}"
    if line.startswith("> "):
        return f"{DIM}{line[2:]}{RESET}"

    formatted = re.sub(r"`([^`]+)`", lambda m: f"{GREEN}{m.group(1)}{RESET}", line)
    formatted = re.sub(r"\*\*([^*]+)\*\*", lambda m: f"{BOLD}{m.group(1)}{RESET}", formatted)
    return formatted


def parse_sections(text: str):
    lines = text.splitlines()
    header = []
    sections = []
    current_title = None
    current_lines = []

    for line in lines:
        if line.startswith("## "):
            if current_title is not None:
                sections.append((current_title, current_lines))
            current_title = line[3:].strip()
            current_lines = [line]
        elif current_title is None:
            header.append(line)
        else:
            current_lines.append(line)

    if current_title is not None:
        sections.append((current_title, current_lines))

    return header, sections


def local_sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def remote_meta():
    """Returnerer (mtime_int, sha256) for filen på remote-værten, eller (None, None)."""
    cmd = [
        "ssh", *SSH_OPTS, REMOTE_HOST,
        f"if [ -f ~/{REMOTE_FILE} ]; then stat -c %Y ~/{REMOTE_FILE}; sha256sum ~/{REMOTE_FILE} | awk '{{print $1}}'; else echo MISSING; fi",
    ]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(res.stderr.strip() or f"Kunne ikke forbinde til {REMOTE_HOST}")
    lines = [line.strip() for line in res.stdout.splitlines() if line.strip()]
    if not lines or lines[0] == "MISSING":
        return None, None
    return int(lines[0]), lines[1]


def sync_pull(quiet: bool = False) -> int:
    res = subprocess.run(
        ["scp", "-q", "-p", *SSH_OPTS, f"{REMOTE_HOST}:{REMOTE_FILE}", str(CHEATSHEET)],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        print(f"❌ Kunne ikke hente fra {REMOTE_HOST}: {res.stderr.strip()}", file=sys.stderr)
        return 1
    if not quiet:
        print(f"⬇️  Hentede nyeste {CHEATSHEET.name} fra {REMOTE_HOST}.")
    return 0


def sync_push(quiet: bool = False) -> int:
    if not CHEATSHEET.exists():
        print(f"❌ Lokal fil findes ikke: {CHEATSHEET}", file=sys.stderr)
        return 1
    mk = subprocess.run(["ssh", *SSH_OPTS, REMOTE_HOST, f"mkdir -p ~/{REMOTE_DIR}"], capture_output=True, text=True)
    if mk.returncode != 0:
        print(f"❌ Kunne ikke forbinde til {REMOTE_HOST}: {mk.stderr.strip()}", file=sys.stderr)
        return 1
    res = subprocess.run(
        ["scp", "-q", "-p", *SSH_OPTS, str(CHEATSHEET), f"{REMOTE_HOST}:{REMOTE_FILE}"],
        capture_output=True, text=True,
    )
    if res.returncode != 0:
        print(f"❌ Kunne ikke uploade til {REMOTE_HOST}: {res.stderr.strip()}", file=sys.stderr)
        return 1
    if not quiet:
        print(f"⬆️  Sendte nyeste {CHEATSHEET.name} til {REMOTE_HOST}.")
    return 0


def sync_smart(quiet_if_equal: bool = False) -> int:
    try:
        r_mtime, r_hash = remote_meta()
    except RuntimeError as exc:
        print(f"⚠️  Synk sprang over ({exc})", file=sys.stderr)
        return 1

    if not CHEATSHEET.exists():
        if r_mtime is None:
            print(f"❌ Hverken lokal eller remote {CHEATSHEET.name} findes.", file=sys.stderr)
            return 1
        return sync_pull()

    l_mtime = int(CHEATSHEET.stat().st_mtime)
    l_hash = local_sha256(CHEATSHEET)

    if r_mtime is None:
        return sync_push()
    if l_hash == r_hash:
        if not quiet_if_equal:
            print(f"✅ {CHEATSHEET.name} er allerede synkroniseret med {REMOTE_HOST}.")
        return 0
    if r_mtime >= l_mtime:
        return sync_pull()
    return sync_push()


def open_editor() -> int:
    try:
        r_mtime, r_hash = remote_meta()
        if r_mtime is not None:
            if not CHEATSHEET.exists() or (r_hash != local_sha256(CHEATSHEET) and r_mtime > int(CHEATSHEET.stat().st_mtime)):
                sync_pull()
    except RuntimeError:
        pass

    before_hash = local_sha256(CHEATSHEET) if CHEATSHEET.exists() else None

    editor = os.environ.get("EDITOR")
    rc = 1
    if editor:
        rc = subprocess.call([editor, str(CHEATSHEET)])
    else:
        for candidate in ("nano", "micro", "vim", "vi", "code"):
            if shutil.which(candidate):
                rc = subprocess.call([candidate, str(CHEATSHEET)])
                break
        else:
            print(f"Ingen editor fundet. Redigér manuelt: {CHEATSHEET}")
            return 1

    after_hash = local_sha256(CHEATSHEET) if CHEATSHEET.exists() else None
    if rc == 0 and after_hash and after_hash != before_hash:
        sync_push()
    return rc


def main() -> int:
    args = sys.argv[1:]
    if args:
        cmd = args[0].casefold()
        if cmd in ("-h", "--help", "help"):
            print(__doc__.strip())
            return 0
        if cmd in ("-e", "edit", "ret"):
            return open_editor()
        if cmd in ("sync", "synk"):
            return sync_smart()
        if cmd == "pull":
            return sync_pull()
        if cmd == "push":
            return sync_push()

    if not CHEATSHEET.exists():
        print(f"Fandt ikke {CHEATSHEET} — angiv CHEATSHEET_FILE eller prøv 'pull'.")
        return 1

    text = CHEATSHEET.read_text(encoding="utf-8")
    header, sections = parse_sections(text)

    if args and args[0].casefold() in ("-l", "list", "liste"):
        print(f"{BOLD}{CYAN}Sektioner i {CHEATSHEET}:{RESET}\n")
        for title, _ in sections:
            print(f"  • {title}")
        print(f"\n{DIM}Tip: Brug '<søgeord>', '-a <søgeord>', '<nr>', 'sync' eller 'edit'.{RESET}")
        return 0

    search_all = False
    if args and args[0].casefold() in ("-a", "--all", "alle"):
        search_all = True
        args = args[1:]

    if not args:
        for line in header:
            if line.strip() != "---":
                print(format_line(line))
        for _, sec_lines in sections:
            for line in sec_lines:
                if line.strip() != "---":
                    print(format_line(line))
        return 0

    query = " ".join(args).casefold()

    if not search_all and query.isdigit():
        num_prefix = f"{query}."
        title_matches = [
            (title, sec_lines)
            for title, sec_lines in sections
            if title.startswith(num_prefix)
        ]
    else:
        title_matches = [
            (title, sec_lines)
            for title, sec_lines in sections
            if query in title.casefold()
        ]

    body_only_matches = [
        (title, sec_lines)
        for title, sec_lines in sections
        if (title, sec_lines) not in title_matches
        and any(query in line.casefold() for line in sec_lines)
    ]

    if search_all or not title_matches:
        matches = title_matches + body_only_matches
        extra_note = None
    else:
        matches = title_matches
        extra_note = body_only_matches

    if not matches:
        print(f"Ingen match på '{' '.join(args)}' i {CHEATSHEET}.\n")
        print("Tilgængelige sektioner:")
        for title, _ in sections:
            print(f"  • {title}")
        return 1

    for _, sec_lines in matches:
        for line in sec_lines:
            if line.strip() != "---":
                print(format_line(line))

    if extra_note:
        others = ", ".join(t.split(".")[0] for t, _ in extra_note)
        print(f"\n{DIM}Tip: '{' '.join(args)}' nævnes også i sektion {others} — brug '-a {' '.join(args)}' for at se alle.{RESET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
