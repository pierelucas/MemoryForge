from __future__ import annotations

import json
import os
import shutil
import sqlite3
import tempfile
import uuid
import zipfile
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

import tomli_w

from memoryforge import __version__
from memoryforge.config import ConfigError, load_config
from memoryforge.db import Store
from memoryforge.paths import config_path, data_dir, db_path, ensure_dirs, sync_directory
from memoryforge.service import get_service, reset

ALLOWED = {"manifest.json", "config.toml", "memory.db"}
FORMAT = 1


class BackupError(ValueError):
    pass


def create_backup(dest: Path, *, include_secrets: bool = True) -> Path:
    ensure_dirs()
    service = get_service()
    cfg = load_config()
    dest.parent.mkdir(parents=True, exist_ok=True)
    manifest = {
        "format": FORMAT,
        "app": "memoryforge",
        "app_version": __version__,
        "created_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "embed_model": cfg.embed.model,
        "secrets": include_secrets,
    }
    config_text = _config_text(include_secrets)
    with tempfile.TemporaryDirectory(prefix=".memoryforge-backup-", dir=dest.parent) as work_dir:
        db_copy = Path(work_dir) / "memory.db"
        service.store.backup_to(db_copy)
        staged = Path(work_dir) / "backup.zip"
        # Create the archive with private permissions before writing any data.
        fd = os.open(staged, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, "wb") as handle:
            with zipfile.ZipFile(handle, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                archive.writestr("manifest.json", json.dumps(manifest, indent=2))
                archive.writestr("config.toml", config_text)
                archive.write(db_copy, "memory.db")
            handle.flush()
            os.fsync(handle.fileno())
        staged.replace(dest)
    return dest


def restore_backup(archive_path: Path) -> dict:
    if not archive_path.is_file():
        raise BackupError(f"Backup nicht gefunden: {archive_path}")
    ensure_dirs()
    config = config_path()
    database = db_path()
    with (
        tempfile.TemporaryDirectory(prefix=".memoryforge-restore-", dir=config.parent) as config_dir,
        tempfile.TemporaryDirectory(prefix=".memoryforge-restore-", dir=database.parent) as db_dir,
    ):
        staged_config = Path(config_dir) / config.name
        staged_db = Path(db_dir) / database.name
        manifest = _stage_restore(archive_path, staged_config, staged_db)
        reset()
        try:
            fd = os.open(database, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        token = uuid.uuid4().hex
        pending_config = config.parent / f".restore-{token}.toml"
        with closing(sqlite3.connect(staged_db)) as source, closing(sqlite3.connect(database, timeout=1)) as target:
            source.execute("CREATE TABLE IF NOT EXISTS restore_commit (token TEXT NOT NULL)")
            source.execute("DELETE FROM restore_commit")
            source.execute("INSERT INTO restore_commit VALUES (?)", (token,))
            source.commit()
            # In WAL mode this also refuses an idle competing connection,
            # including an independently running stdio process.
            target.execute("PRAGMA locking_mode=EXCLUSIVE")
            target.execute("BEGIN EXCLUSIVE")
            target.commit()
            target.execute("PRAGMA synchronous=FULL")
            staged_config.replace(pending_config)
            sync_directory(config.parent)
            try:
                # The token and restored rows become visible in one SQLite commit.
                source.backup(target)
            except sqlite3.Error:
                pending_config.unlink(missing_ok=True)
                raise
            pending_config.replace(config)
            sync_directory(config.parent)
        database.chmod(0o600)
    cfg = load_config()
    warning = ""
    if manifest.get("embed_model") and manifest.get("embed_model") != cfg.embed.model:
        warning = (
            f"Embedding-Modell im Backup ist {manifest['embed_model']}, "
            f"lokal ist {cfg.embed.model}. Danach `memoryforge reembed` ausführen."
        )
    try:
        from memoryforge.vault import rebuild

        store = Store(db_path())
        try:
            rebuild(store)
        finally:
            store.close()
    except OSError as exc:
        extra = f"Vault nicht geschrieben: {exc.__class__.__name__}."
        warning = f"{warning} {extra}".strip()
    return {
        "memories_db": str(db_path()),
        "config": str(config_path()),
        "embed_model": manifest.get("embed_model"),
        "warning": warning,
        "data_dir": str(data_dir()),
    }


def _stage_restore(archive_path: Path, config: Path, database: Path) -> dict:
    try:
        with zipfile.ZipFile(archive_path) as archive:
            _reject_unsafe(archive)
            manifest = json.loads(archive.read("manifest.json").decode("utf-8"))
            if not isinstance(manifest, dict) or type(manifest.get("format")) is not int or manifest["format"] != FORMAT:
                raise BackupError("Unbekanntes Backup-Format. Diese Version liest Format 1.")
            _write_new_private(config, archive.read("config.toml"))
            load_config(config)
            _write_new_private(database, b"")
            with archive.open("memory.db") as source, database.open("wb") as target:
                shutil.copyfileobj(source, target)
        with database.open("rb") as handle:
            if handle.read(16) != b"SQLite format 3\x00":
                raise BackupError("memory.db im Backup ist keine SQLite-Datenbank.")
        with closing(sqlite3.connect(database)) as conn:
            layout = conn.execute(
                "SELECT 1 FROM sqlite_schema WHERE type = 'table' AND name = 'memories'"
            ).fetchone()
            version = conn.execute("PRAGMA user_version").fetchone()[0]
            if not layout or version != 0 or conn.execute("PRAGMA integrity_check").fetchall() != [("ok",)]:
                raise BackupError("memory.db im Backup ist beschädigt oder hat ein unbekanntes Schema.")
        with closing(Store(database)) as store:
            store.conn.execute(
                "SELECT id, uuid, scope, text, embedding, kind, source, confidence, pinned, forgotten, "
                "superseded_by, tier, recalls, last_recalled_at, importance, created_at, updated_at FROM memories LIMIT 0"
            )
            # Restored directories may belong to another machine or checkout.
            with store.registry_transaction(write=True) as conn:
                conn.execute("UPDATE skill_jobs SET paused=1,token=NULL,lease_until=NULL")
                conn.execute("INSERT OR IGNORE INTO pending_paths SELECT 'root', canonical_path FROM project_roots")
                conn.execute("INSERT OR IGNORE INTO pending_paths SELECT 'repo', common_git_dir FROM local_repos")
            store.list_dreams(None, limit=1)
            store.personas_in(["global"])
    except (zipfile.BadZipFile, KeyError, UnicodeError, json.JSONDecodeError, ConfigError, sqlite3.Error, ValueError) as exc:
        raise BackupError("Das Backup konnte nicht validiert werden.") from exc
    return manifest


def _write_new_private(path: Path, payload: bytes) -> None:
    path.unlink(missing_ok=True)
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(payload)
        handle.flush()
        os.fsync(handle.fileno())
    os.chmod(path, 0o600)


def _config_text(include_secrets: bool) -> str:
    path = config_path()
    cfg = load_config()
    if not path.exists():
        cfg.save()
    if include_secrets:
        return config_path().read_text(encoding="utf-8")
    saved = cfg.llm.api_key
    cfg.llm.api_key = ""
    try:
        text = tomli_w.dumps(cfg.to_dict())
    finally:
        cfg.llm.api_key = saved
    return text


def _reject_unsafe(archive: zipfile.ZipFile) -> None:
    members = archive.infolist()
    if len(members) != len(ALLOWED) or {info.filename for info in members} != ALLOWED:
        raise BackupError("Das Backup muss manifest.json, config.toml und memory.db genau einmal enthalten.")
    for info in members:
        limit = 2 * 1024**3 if info.filename == "memory.db" else 1024**2
        if info.file_size > limit:
            raise BackupError(f"Eintrag im Backup ist zu groß: {info.filename}")
