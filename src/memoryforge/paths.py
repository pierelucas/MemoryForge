from __future__ import annotations

import os
import re
import sqlite3
from contextlib import closing
from pathlib import Path


def config_dir() -> Path:
    env = os.environ.get("MEMORYFORGE_CONFIG_DIR")
    if env:
        return Path(env)
    xdg = os.environ.get("XDG_CONFIG_HOME")
    base = Path(xdg) if xdg else Path.home() / ".config"
    return base / "memoryforge"


def data_dir() -> Path:
    env = os.environ.get("MEMORYFORGE_DATA_DIR")
    if env:
        return Path(env)
    xdg = os.environ.get("XDG_DATA_HOME")
    base = Path(xdg) if xdg else Path.home() / ".local" / "share"
    return base / "memoryforge"


def config_path() -> Path:
    return config_dir() / "config.toml"


def db_path() -> Path:
    return data_dir() / "memory.db"


def vault_dir() -> Path:
    return data_dir() / "vault"


def pid_path() -> Path:
    return data_dir() / "memoryforge.pid"


def log_path() -> Path:
    return data_dir() / "serve.log"


def ensure_dirs() -> None:
    """Create the config and data directories, private to this user.

    The data directory holds the database, its WAL, and the vault, whose
    folder names are repository names. Existing directories keep their mode.
    """
    config_dir().mkdir(parents=True, exist_ok=True, mode=0o700)
    data_dir().mkdir(parents=True, exist_ok=True, mode=0o700)


def sync_directory(path: Path) -> None:
    if os.name == "nt":
        return
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def finish_pending_restore(config: Path) -> None:
    """Install the staged config only if SQLite committed the matching restore."""
    pending = tuple(config.parent.glob(".restore-*.toml"))
    database = db_path()
    if not pending or not database.exists():
        return
    with closing(sqlite3.connect(database.resolve().as_uri() + "?mode=ro", uri=True)) as conn:
        exists = conn.execute(
            "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'restore_commit'"
        ).fetchone()
        row = conn.execute("SELECT token FROM restore_commit").fetchone() if exists else None
    if row and isinstance(row[0], str) and re.fullmatch(r"[a-f0-9]{32}", row[0]):
        path = config.parent / f".restore-{row[0]}.toml"
        if path in pending:
            try:
                path.replace(config)
            except FileNotFoundError:
                # Another process already applied the same committed configuration.
                return
            sync_directory(config.parent)
            (data_dir() / ".vault-repair").touch(mode=0o600)
