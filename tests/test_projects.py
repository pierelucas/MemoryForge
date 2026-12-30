import sqlite3
from contextlib import closing
from pathlib import Path
from uuid import UUID

import pytest

from memoryforge import db
from memoryforge.backup import create_backup, restore_backup
from memoryforge.service import get_service, reset


@pytest.fixture
def legacy(tmp_path):
    path = tmp_path / "legacy.db"
    with closing(sqlite3.connect(path)) as conn:
        conn.executescript((Path(__file__).parent / "fixtures/schema_060.sql").read_text())
    return path


def test_migration_reports_all_conflicts_without_exposing_scopes(legacy):
    with closing(sqlite3.connect(legacy)) as conn:
        conn.execute("INSERT INTO dreams VALUES (2,'d','workspace:private','rem','x','now')")
        conn.execute("INSERT INTO personas VALUES (4,'p','project:LOCAL/private','soul','x','now')")
        conn.execute("""INSERT INTO memories(id,uuid,scope,text,kind,created_at,updated_at)
                        VALUES (6,'m','https://local/private.git','x','fact','now','now')""")
        conn.commit()
    with pytest.raises(ValueError) as error:
        db.Store(legacy)
    for label in ("dreams#2", "personas#4", "memories#6"):
        assert label in str(error.value)
    assert "private" not in str(error.value)
    with closing(sqlite3.connect(legacy)) as conn:
        assert conn.execute("SELECT scope FROM memories").fetchone()[0] == "https://local/private.git"
        assert not conn.execute("SELECT 1 FROM sqlite_master WHERE name='projects'").fetchone()


def test_migration_rolls_back_ddl_and_retries(legacy, monkeypatch):
    with monkeypatch.context() as patch:
        patch.setattr(db, "_PROJECT_DDL", (*db._PROJECT_DDL[:2], "INVALID SQL"))
        with pytest.raises(sqlite3.OperationalError):
            db.Store(legacy)
    with closing(sqlite3.connect(legacy)) as conn:
        assert not conn.execute(
            "SELECT name FROM sqlite_master WHERE name IN ('projects','project_roots','schema_migrations')"
        ).fetchall()
    for _ in range(2):
        with closing(db.Store(legacy)) as store:
            assert store.list_projects() == []
            assert store.conn.execute("PRAGMA foreign_key_check").fetchall() == []


@pytest.mark.parametrize("table,key", [("repo_bindings", "project:example.org/api"), ("project_roots", "/shop")])
def test_unique_binding_and_foreign_key(table, key):
    store = get_service().store
    first, second = store.create_project("Shop"), store.create_project("Shop")
    sql = f"INSERT INTO {table} VALUES (?, ?)"
    with pytest.raises(sqlite3.IntegrityError), store.conn:
        store.conn.execute(sql, (key, "missing"))
    with store.conn:
        store.conn.execute(sql, (key, first))
    with pytest.raises(sqlite3.IntegrityError), store.conn:
        store.conn.execute(sql, (key, second))


def test_project_lifecycle_and_isolated_restore(tmp_path):
    service = get_service()
    with pytest.raises(ValueError):
        service.create_project("  ")
    first = service.create_project(" Shop ")
    second = service.create_project("Shop")
    assert UUID(first) != UUID(second)
    service.rename_project(first, "API")
    before = service.list_projects()
    assert [(p["id"], p["name"]) for p in before] == [(first, "API"), (second, "Shop")]
    backup = create_backup(tmp_path / "projects.zip", include_secrets=False)
    service.archive_project(first)
    assert service.list_projects() == [before[1]]
    assert service.list_projects(include_archived=True)[0]["archived_at"]
    with pytest.raises(KeyError):
        service.rename_project(first, "Hidden")
    reset()
    restore_backup(backup)
    reset()
    assert get_service().list_projects() == before
