import json
import zipfile
from contextlib import closing

import pytest

from memoryforge.backup import BackupError, create_backup, restore_backup
from memoryforge.config import load_config
from memoryforge.service import MemoryService, reset


def test_backup_roundtrip_strips_secrets(tmp_path):
    cfg = load_config()
    cfg.llm.api_key = "secret-key-value"
    cfg.llm.model = "deepseek-flash"
    cfg.save()
    service = MemoryService(load_config())
    service.add("Umzugstest merken.", scope="global")
    service.close()
    dest = tmp_path / "move.zip"
    create_backup(dest, include_secrets=False)
    with zipfile.ZipFile(dest) as archive:
        text = archive.read("config.toml").decode()
        manifest = json.loads(archive.read("manifest.json"))
    assert "secret-key-value" not in text
    assert manifest["format"] == 1
    assert manifest["secrets"] is False

    cfg.llm.api_key = "changed"
    cfg.save()
    reset()
    info = restore_backup(dest)
    restored = load_config()
    assert restored.llm.api_key == ""
    assert restored.llm.model == "deepseek-flash"
    assert info["warning"] == ""
    reset()
    found = MemoryService(load_config()).search("Umzugstest", scope="global", include_global=False)
    assert found and "Umzugstest" in found[0]["text"]


def test_backup_file_is_private(tmp_path):
    service = MemoryService(load_config())
    service.add("Privater Umzug.", scope="global")
    dest = tmp_path / "private.zip"
    create_backup(dest, include_secrets=True)
    assert (dest.stat().st_mode & 0o777) == 0o600


def test_restore_rejects_path_traversal(tmp_path):
    archive = tmp_path / "evil.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("../evil.txt", "nope")
        handle.writestr("manifest.json", json.dumps({"format": 1}))
    with pytest.raises(BackupError):
        restore_backup(archive)


def test_restore_rejects_unknown_format(tmp_path):
    archive = tmp_path / "old.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("manifest.json", json.dumps({"format": 99}))
        handle.writestr("config.toml", "x")
        handle.writestr("memory.db", "x")
    with pytest.raises(BackupError):
        restore_backup(archive)


def test_failed_backup_preserves_previous_archive(tmp_path, monkeypatch):
    dest = tmp_path / "backups" / "move.zip"
    create_backup(dest)
    original = dest.read_bytes()

    def fail_write(*args, **kwargs):
        raise OSError("simulated write failure")

    with monkeypatch.context() as patch:
        patch.setattr(zipfile.ZipFile, "write", fail_write)
        with pytest.raises(OSError, match="simulated write failure"):
            create_backup(dest)

    assert dest.read_bytes() == original
    assert list(dest.parent.iterdir()) == [dest]

    create_backup(dest, include_secrets=False)
    with zipfile.ZipFile(dest) as archive:
        assert archive.testzip() is None
        assert json.loads(archive.read("manifest.json"))["secrets"] is False
    assert list(dest.parent.iterdir()) == [dest]


def test_restore_rejects_bad_config_before_updating_installation(tmp_path):
    from memoryforge.paths import config_path, db_path

    cfg = load_config()
    cfg.save()
    archive = create_backup(tmp_path / "good.zip")
    invalid = tmp_path / "invalid.zip"
    with zipfile.ZipFile(archive) as source, zipfile.ZipFile(invalid, "w") as target:
        target.writestr("manifest.json", source.read("manifest.json"))
        target.writestr("memory.db", source.read("memory.db"))
        target.writestr("config.toml", "[server\n")
    reset()
    original_config = config_path().read_bytes()
    original_db = db_path().read_bytes()
    with pytest.raises(BackupError, match="validiert"):
        restore_backup(invalid)
    assert config_path().read_bytes() == original_config
    assert db_path().read_bytes() == original_db


def test_restore_refuses_active_store(tmp_path):
    import sqlite3

    archive = create_backup(tmp_path / "move.zip")
    with closing(MemoryService(load_config())) as other:
        other.add("Keep the active store.", scope="global")
        with pytest.raises(sqlite3.OperationalError, match="locked"):
            restore_backup(archive)
        assert other.store.count_active() == 1


def test_restore_recovers_config_after_database_commit(tmp_path, monkeypatch):
    from pathlib import Path

    from memoryforge.paths import config_path

    cfg = load_config()
    cfg.llm.model = "backup-model"
    cfg.save()
    with closing(MemoryService(cfg)) as service:
        service.add("Saved with the backup.", scope="global")
        forgotten = service.add("Historical, hidden row.", scope="global")["memories"][0]
        service.forget(forgotten["id"])
        service.set_persona("global", "soul", "Use concise sentences.")
    archive = create_backup(tmp_path / "move.zip")
    cfg.llm.model = "current-model"
    cfg.save()
    with closing(MemoryService(load_config())) as service:
        service.add("Only in the pre-restore installation.", scope="global")
    original_replace = Path.replace

    def interrupt_config_replace(path, target):
        if path.name.startswith(".restore-") and target == config_path():
            raise OSError("interrupted config commit")
        return original_replace(path, target)

    with monkeypatch.context() as patch:
        patch.setattr(Path, "replace", interrupt_config_replace)
        with pytest.raises(OSError, match="interrupted config commit"):
            restore_backup(archive)

    assert load_config().llm.model == "backup-model"
    with closing(MemoryService(load_config())) as service:
        assert service.store.count_active() == 1
        assert service.store.get(forgotten["id"])["forgotten"]
        assert service.store.personas_in(["global"])["global"]["soul"] == "Use concise sentences."
    assert not list(config_path().parent.glob(".restore-*.toml"))
