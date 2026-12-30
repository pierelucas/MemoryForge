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


def test_roots_move_and_reassignment(scope_tree, tmp_path):
    _, _, docs, _ = scope_tree
    service = get_service()
    bindings = service.bindings
    first = service.create_project("Shop")
    second = service.create_project("Shop")
    alias = tmp_path / "alias"
    alias.symlink_to(docs, target_is_directory=True)
    preview = bindings.preview_root(alias, first)
    assert bindings.root(docs) is None
    assert bindings.confirm(preview).key == str(docs.resolve())
    assert bindings.root(alias).project_id == first
    nested = docs / "plans"
    nested.mkdir()
    assert bindings.root(nested).project_id == first
    bindings.confirm(bindings.preview_root(nested, second))
    assert bindings.root(nested).project_id == second
    bindings.confirm(bindings.preview_root(nested, None))
    moved = docs.rename(tmp_path / "moved")
    bindings.confirm(bindings.preview_root(docs, None))
    bindings.confirm(bindings.preview_root(moved, first))
    service.archive_project(first)
    with pytest.raises(ValueError, match="Archived"):
        bindings.root(moved)
    with pytest.raises(KeyError):
        bindings.preview_root(moved, first)
    bindings.confirm(bindings.preview_root(moved, second))
    assert bindings.root(moved).project_id == second
    with pytest.raises(FileNotFoundError):
        bindings.preview_root(docs, second)


def test_local_identity_and_changed_origin(scope_tree):
    repo, linked, _, git = scope_tree
    service = get_service()
    bindings = service.bindings
    shop = service.create_project("Shop")
    assert bindings.repo(linked) is None
    local = bindings.confirm(bindings.preview_repo(repo, shop))
    assert local.key.startswith("project:local/")
    assert UUID(local.key.split("/")[-1])
    reset()
    bindings = get_service().bindings
    assert bindings.repo(linked) == local
    git("remote", "add", "origin", "https://user:secret@github.com/acme/api.git")
    with pytest.raises(ValueError, match="Origin changed"):
        bindings.repo(repo)
    preview = bindings.preview_repo(linked, shop)
    assert preview.previous == local
    assert "secret" not in repr(preview)
    git("remote", "set-url", "origin", "git@github.com:acme/web.git")
    with pytest.raises(ValueError, match="Stale"):
        bindings.confirm(preview)
    remote = bindings.confirm(bindings.preview_repo(repo, shop))
    assert remote.key == "project:github.com/acme/web"
    assert bindings.repo(linked) == remote
    git("remote", "remove", "origin")
    with pytest.raises(ValueError, match="Origin changed"):
        bindings.repo(linked)
    assert bindings.confirm(bindings.preview_repo(repo, shop)) == local


def test_binding_switch_is_atomic_and_never_moves_data(scope_tree):
    repo, linked, _, git = scope_tree
    git("remote", "add", "origin", "git@github.com:acme/api.git")
    service = get_service()
    bindings = service.bindings
    first, second = service.create_project("Shop"), service.create_project("Shop")
    original = bindings.confirm(bindings.preview_repo(repo, first))
    service.add("Api billing", scope=original.key)
    service.add("Old policy", scope="workspace:" + first)
    preview = bindings.preview_repo(linked, second)
    assert preview.counts[original.key]["memories"] == 1
    assert preview.counts["workspace:" + first]["memories"] == 1
    assert preview.counts["workspace:" + second]["memories"] == 0
    service.store.insert_dream(original.key, "rem", "Review")
    with pytest.raises(ValueError, match="Stale"):
        bindings.confirm(preview)
    assert bindings.repo(repo) == original
    snapshot = service.export_rows()
    detach = bindings.preview_detach_repo(original.key)
    bindings.confirm(bindings.preview_repo(repo, second))
    with pytest.raises(ValueError, match="Stale"):
        bindings.confirm(detach)
    assert bindings.repo(linked).project_id == second
    service.archive_project(second)
    with pytest.raises(ValueError, match="Archived"):
        bindings.repo(linked)
    bindings.confirm(bindings.preview_detach_repo(original.key))
    assert bindings.repo(repo).project_id is None
    assert service.export_rows() == snapshot
    assert service.store.scope_counts(original.key)["dreams"] == 1


def test_restore_requires_local_confirmation(scope_tree, tmp_path):
    repo, _, docs, _ = scope_tree
    service = get_service()
    shop = service.create_project("Shop")
    bindings = service.bindings
    local = bindings.confirm(bindings.preview_repo(repo, shop))
    root = bindings.confirm(bindings.preview_root(docs, shop))
    backup = create_backup(tmp_path / "bindings.zip", include_secrets=False)
    reset()
    restore_backup(backup)
    bindings = get_service().bindings
    with pytest.raises(ValueError, match="Restored"):
        bindings.root(docs)
    with pytest.raises(ValueError, match="Restored"):
        bindings.repo(repo)
    assert bindings.confirm(bindings.preview_repo(repo, shop)) == local
    assert bindings.confirm(bindings.preview_root(docs, shop)) == root
    assert bindings.repo(repo) == local
    assert bindings.root(docs) == root


def test_registry_rejects_non_repo_and_reserved_origin(scope_tree):
    repo, _, docs, git = scope_tree
    service = get_service()
    project = service.create_project("Shop")
    with pytest.raises(ValueError, match="identity"):
        service.bindings.preview_repo(docs, project)
    git("remote", "add", "origin", "https://local/other.git")
    with pytest.raises(ValueError, match="reserved"):
        service.bindings.preview_repo(repo, project)


def test_multiple_repositories_share_project_but_keep_distinct_scopes(scope_tree, tmp_path):
    import subprocess

    repo, _, _, git = scope_tree
    git("remote", "add", "origin", "git@github.com:acme/api.git")
    web = tmp_path / "web"
    subprocess.run(["git", "init", "-q", str(web)], check=True)
    subprocess.run(["git", "-C", str(web), "remote", "add", "origin", "https://github.com/acme/web.git"], check=True)
    service = get_service()
    project = service.create_project("Shop")
    bindings = service.bindings
    api_binding = bindings.confirm(bindings.preview_repo(repo, project))
    web_binding = bindings.confirm(bindings.preview_repo(web, project))
    assert api_binding.project_scope == web_binding.project_scope == "workspace:" + project
    assert api_binding.key != web_binding.key
    bindings.confirm(bindings.preview_detach_repo(web_binding.key))
    assert bindings.repo(repo) == api_binding


def test_git_timeout_does_not_create_local_identity(scope_tree, monkeypatch):
    import subprocess

    repo, _, _, _ = scope_tree
    service = get_service()
    shop = service.create_project("Shop")

    def timeout(*args, **kwargs):
        raise subprocess.TimeoutExpired("git", 3)

    monkeypatch.setattr(subprocess, "run", timeout)
    with pytest.raises(ValueError, match="identity"):
        service.bindings.preview_repo(repo, shop)
    assert service.store.conn.execute("SELECT COUNT(*) FROM local_repos").fetchone()[0] == 0
