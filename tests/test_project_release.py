"""Release acceptance on isolated repositories, folders and an upgraded 0.6.0 archive."""

import json
import sqlite3
import subprocess
import zipfile
from contextlib import closing
from pathlib import Path

import pytest

from memoryforge.backup import restore_backup
from memoryforge.service import get_service, reset
from memoryforge.vault import scope_dir


def test_shop_across_worktrees_and_independent_folder(scope_tree, tmp_path):
    api, linked, concepts, git = scope_tree
    git("remote", "add", "origin", "git@github.com:acme/api.git")
    service = get_service()
    b = service.bindings
    shop = service.create_project("Shop")
    other = service.create_project("Shop")
    folder = service.create_project("Notes")
    notes = tmp_path / "notes"
    notes.mkdir()
    b.confirm(b.preview_root(notes, folder))
    b.confirm(b.preview_root(concepts, shop))
    api_key = b.confirm(b.preview_repo(api, shop)).key
    for name, origin, project in [("web", "acme/web", shop), ("foreign", "other/api", other)]:
        path = tmp_path / name
        subprocess.run(["git", "init", "-q", str(path)], check=True)
        subprocess.run(
            ["git", "-C", str(path), "remote", "add", "origin", "https://github.com/" + origin + ".git"], check=True
        )
        b.confirm(b.preview_repo(path, project))

    def ctx(path):
        return service.context(cwd=path)

    def signal(path, n, key="release"):
        return service.skills(ctx(path)).record(
            f"event-{n}", f"session-{n}", key, "success", ["Read version"], ["Compare release"], verified=True
        )

    def approve(path, slug):
        skills = service.skills(ctx(path))
        row = skills.versions()[0]
        skills.decide(slug, row["version"], row["revision"], "approve", reason="Verified")

    service.add("Currency EUR", scope=ctx(concepts))
    for path in (api, linked, tmp_path / "web", concepts):
        assert len(service.search("currency", scope=ctx(path))) == 1
    assert not service.search("currency", scope=ctx(tmp_path / "foreign"))
    assert not service.search("currency", scope=ctx(notes))
    for n, path in enumerate((api, tmp_path / "web", tmp_path / "foreign", notes, concepts)):
        assert signal(path, n) == "recorded"
    assert signal(linked, 10) == "draft"
    approve(api, "release")
    assert signal(concepts, 11) == "draft"
    approve(concepts, "release")
    assert signal(notes, 12) == "draft"
    approve(notes, "release")
    assert service.skills(ctx(linked)).search("release")[0]["scope"] == api_key
    assert service.skills(ctx(tmp_path / "web")).search("release")[0]["scope"] == "workspace:" + shop
    assert not service.skills(ctx(tmp_path / "foreign")).search("release")
    assert (scope_dir(ctx(notes).write_scope) / "skills/release/SKILL.md").exists()
    held = service.skills(ctx(linked))
    b.confirm(b.preview_detach_repo(api_key))
    with pytest.raises(ValueError):
        held.search("release")
    assert service.skills(ctx(linked)).search("release")[0]["scope"] == api_key
    assert not service.search("currency", scope=ctx(linked))
    assert service.search("currency", scope=ctx(tmp_path / "web"))


def test_restore_legacy_archive_and_upgrade(tmp_path):
    database = tmp_path / "legacy.db"
    with closing(sqlite3.connect(database)) as conn:
        conn.executescript((Path(__file__).parent / "fixtures/schema_060.sql").read_text())
        conn.execute("""INSERT INTO memories(uuid,scope,text,kind,pinned,created_at,updated_at)
            VALUES('legacy','global','Legacy policy','fact',1,'2026-01-01','2026-01-01')""")
        conn.commit()
    archive = tmp_path / "legacy.zip"
    with zipfile.ZipFile(archive, "w") as out:
        out.write(database, "memory.db")
        out.writestr("manifest.json", json.dumps(dict(app="memoryforge", format=1, app_version="0.6.0", secrets=False)))
        out.writestr("config.toml", "")
    restore_backup(archive)
    reset()
    service = get_service()
    assert service.store.get("legacy")["pinned"]
    assert service.search("legacy", scope="global")[0]["id"] == "legacy"
    assert service.skills("workspace:" + service.create_project("Shop")).mode() == "review"


@pytest.mark.parametrize(
    "target", ["all", "*", "/tmp/demo", "project:/tmp/demo", "project:../foo", "workspace:missing"]
)
def test_invalid_write_targets(target):
    with pytest.raises(ValueError):
        get_service().context(target)


def test_explicit_mcp_project_keeps_local_learning_in_repo(scope_tree, monkeypatch):
    import asyncio

    from memoryforge.mcp_server import build_mcp

    repo, linked, _, git = scope_tree
    git("remote", "add", "origin", "git@github.com:acme/api.git")
    s = get_service()
    shop = s.create_project("Shop")
    api = s.bindings.confirm(s.bindings.preview_repo(repo, shop))
    monkeypatch.chdir(linked)
    monkeypatch.setenv("MEMORYFORGE_MCP_DETECT", "1")
    server = build_mcp()
    for i in ("1", "2"):
        args = dict(
            scope=api.project_scope,
            event_id=i,
            session_id=i,
            task_key="report",
            outcome="success",
            verified=True,
            steps=["Read totals"],
            checks=["Check amounts"],
        )
        result = asyncio.run(server.call_tool("skill_record_outcome", args))
        assert json.loads(result.content[0].text)["scope"] == api.key
    assert s.skills(api.key).versions()[0]["status"] == "draft"
    assert not s.skills(api.project_scope).versions()


def test_ambiguous_trigger_requires_manual_assignment():
    s = get_service().skills("project:github.com/acme/api")
    for key in ("first", "second"):
        row = s.draft(
            key,
            dict(
                title=key,
                description=key,
                triggers=["review"],
                steps=["Read"],
                checks=["Verify"],
                prerequisites=[],
                pitfalls=[],
            ),
        )
        s.decide(key, 1, row["revision"], "approve", reason="Verified")
    for i in ("1", "2"):
        result = s.record(i, i, "review", "success", ["Read totals"], ["Check amounts"], verified=True)
    assert result == "ambiguous"
    assert s.learn() == {}
    assert s.assign("review", "second") == "draft"
    assert s.show("second", 2)["base_version"] == 1


def test_compaction_retains_links_and_invalidates_drafts():
    s = get_service().skills("project:github.com/acme/api")
    for i in ("1", "2"):
        s.record(i, i, "review", "success", ["Read totals"], ["Check amounts"], verified=True)
    with s.transaction(write=True) as conn:
        conn.execute("UPDATE skill_events SET created_at='2001-01-01'")
    s.compact()
    evidence = s.show("review", 1)["evidence"]
    assert len(evidence) == 2 and not any(e["sanitized_summary"] for e in evidence)
    s.remove_event("1")
    assert s.show("review", 1)["status"] == "invalid"
    with pytest.raises(ValueError):
        s.decide("review", 1, 2, "approve", reason="Stale")
