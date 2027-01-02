"""Backups of the database (Phase 14): pg_dump / pg_restore, the tools that come with PostgreSQL.

- backup(): one file per backup in backups/ (PostgreSQL's own compressed format), checked right after it is
  written (pg_restore --list), keeping the newest `keep` files. `if_older_than_hours` makes it a no-op when a
  recent backup exists (run.ps1 uses this, so a backup is made at most once a day, by itself).
- restore(): makes a backup of the current data first, then replaces the database with the file's contents in one
  transaction (all or nothing). Migrations and the seed run afterwards, so an older backup works with newer code.

Only the database is in a backup. .env (passwords and keys) is not: keep a copy of it somewhere safe.
"""

from __future__ import annotations

import glob
import os
import re
import shutil
import subprocess
import time
from datetime import datetime
from pathlib import Path

from sqlalchemy.engine import make_url

from app.core.config import ROOT_DIR

BACKUP_DIR = ROOT_DIR / "backups"
NAME = re.compile(r"^primebitweb-(\d{8}-\d{6})(-[a-z]+)?\.dump$")


class BackupError(Exception):
    pass


def tool(name: str) -> str:
    """pg_dump / pg_restore: on PATH, or in PostgreSQL's folder on Windows (newest version first)."""
    found = shutil.which(name)
    if found:
        return found
    cands = glob.glob(rf"C:\Program Files\PostgreSQL\*\bin\{name}.exe")

    def version(p: str) -> float:
        m = re.search(r"PostgreSQL\\(\d+(?:\.\d+)?)\\", p)
        return float(m.group(1)) if m else 0.0

    if cands:
        return sorted(cands, key=version, reverse=True)[0]
    raise BackupError(f"{name} was not found. It comes with PostgreSQL (C:\\Program Files\\PostgreSQL\\<version>\\bin).")


def _conn(database_url: str) -> tuple[list[str], dict[str, str], str]:
    u = make_url(database_url)
    if not u.database:
        raise BackupError("DATABASE_URL has no database name")
    args = ["-h", u.host or "localhost", "-p", str(u.port or 5432), "-U", u.username or "postgres"]
    env = {**os.environ, "PGPASSWORD": u.password or "", "PGCONNECT_TIMEOUT": "10"}
    return args, env, u.database


def _run(cmd: list[str], env: dict[str, str], what: str) -> subprocess.CompletedProcess:
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=3600)
    if r.returncode != 0:
        msg = (r.stderr or r.stdout or "").strip().splitlines()
        raise BackupError(f"{what} failed: {msg[-1] if msg else 'exit code ' + str(r.returncode)}")
    return r


def backups(folder: Path = BACKUP_DIR) -> list[Path]:
    """Newest first."""
    if not folder.exists():
        return []
    return sorted((p for p in folder.iterdir() if NAME.match(p.name)), key=lambda p: p.name, reverse=True)


def backup(database_url: str, *, folder: Path = BACKUP_DIR, keep: int = 14, if_older_than_hours: float = 0,
           label: str = "") -> Path | None:
    """Returns the new file, or None when a recent enough backup exists."""
    folder.mkdir(parents=True, exist_ok=True)
    if if_older_than_hours > 0:
        last = backups(folder)
        if last and time.time() - last[0].stat().st_mtime < if_older_than_hours * 3600:
            return None
    args, env, db = _conn(database_url)
    while True:   # never overwrite a backup made in the same second (e.g. the safety copy of a restore)
        final = folder / f"primebitweb-{datetime.now():%Y%m%d-%H%M%S}{'-' + label if label else ''}.dump"
        if not final.exists():
            break
        time.sleep(0.5)
    part = final.with_suffix(".part")
    try:
        _run([tool("pg_dump"), *args, "-d", db, "-Fc", "--no-owner", "--no-privileges", "-f", str(part)], env, "pg_dump")
        _run([tool("pg_restore"), "--list", str(part)], env, "Checking the backup")   # readable, not cut short
        part.replace(final)
    finally:
        if part.exists():
            part.unlink()
    for old in [p for p in backups(folder) if not NAME.match(p.name).group(2)][keep:]:   # labelled ones (pre-restore) are kept
        old.unlink()
    return final


def restore(database_url: str, file: Path, *, folder: Path = BACKUP_DIR) -> Path:
    """Replace the database with the backup. Returns the safety backup made first."""
    file = Path(file)
    if not file.is_file():
        raise BackupError(f"No such file: {file}")
    args, env, db = _conn(database_url)
    _run([tool("pg_restore"), "--list", str(file)], env, "Checking the backup")
    safety = backup(database_url, folder=folder, label="before-restore")
    _run([tool("pg_restore"), *args, "-d", db, "--clean", "--if-exists", "--no-owner", "--no-privileges", "--single-transaction",
          str(file)], env, "pg_restore")
    return safety
