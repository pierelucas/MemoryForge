import asyncio
import json

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from memoryforge.backup import create_backup, restore_backup
from memoryforge.cli import app
from memoryforge.mcp_server import build_mcp
from memoryforge.server import create_app
from memoryforge.service import get_service, reset
from memoryforge.vault import projection_dirty, rebuild, scope_dir

API = "project:github.com/acme/api"


def learn(skills, *, defer=False):
    for n in ("one", "two"):
        skills.record(n, n, "inspect", "success", ["Read totals"], ["Verify amount"], verified=True, defer=defer)


def activate(skills):
    learn(skills)
    return skills.decide("inspect", 1, 1, "approve", reason="Verified")


def test_review_and_cross_interface_skill(tmp_path):
    runner = CliRunner()
    skills = get_service().skills(API)
    learn(skills)
    result = runner.invoke(app, ["skill", "review", "--scope", API])
    assert result.exit_code == 0, result.exception
    assert json.loads(result.stdout)[0]["steps"] == ["Read totals"]
    with TestClient(create_app()) as client:
        page = client.get("/skills", params={"scope": API, "slug": "inspect", "version": 1})
        assert "Read totals" in page.text
        fields = dict(scope=API, slug="inspect", version=1, revision=1, action="approve", reason="Verified")
        assert client.post("/skills/decision", data=fields, follow_redirects=False).status_code == 303
        assert client.post("/skills/decision", data=fields).status_code == 409
    server = build_mcp(http=True)

    async def call(tool, **kwargs):
        result = await server.call_tool(tool, dict(scope=API, **kwargs))
        return json.loads(result.content[0].text)

    hit = asyncio.run(call("skill_search", task="inspect"))["skills"][0]
    assert "steps" not in hit
    assert asyncio.run(call("skill_get", skill_id=hit["id"], version=1))["steps"] == ["Read totals"]
    args = dict(
        event_id="three", session_id="three", task_key="inspect", steps=["Check"], checks=["OK"], outcome="success"
    )
    assert asyncio.run(call("skill_record_outcome", **args))["status"] == "unverified"
    path = tmp_path / "skills.json"
    path.write_text(runner.invoke(app, ["skill", "export", "--scope", API]).stdout)
    assert "session_id" not in path.read_text()
    assert runner.invoke(app, ["skill", "import", str(path), "--scope", API]).exit_code == 0
    assert skills.versions()[0]["status"] == "draft"
    with pytest.raises(ValueError):
        skills.import_drafts({"format": "memoryforge.skills.v1", "skills": [{"slug": "../bad", "content": {}}]})


def test_projection_and_evidence_deletion(tmp_path):
    service = get_service()
    skills = service.skills(API)
    activate(skills)
    path = scope_dir(API) / "skills/inspect/SKILL.md"
    original = path.read_text()
    assert original.startswith('---\nname: "inspect"')
    for _ in range(2):
        rebuild(service.store)
        assert path.read_text() == original
    extra = path.with_name("custom.md")
    extra.write_text("keep")
    skills.remove_event("one")
    assert not path.exists() and extra.exists()
    assert not skills.search("inspect")
    assert skills.versions()[0]["disabled_at"]
    service.forget_scope(API)
    with service.store.registry_transaction() as conn:
        for table in ("skills", "skill_versions", "skill_jobs", "skill_decisions", "skill_events", "skill_evidence"):
            assert not conn.execute(f"SELECT * FROM {table}").fetchall()


def test_restore_pauses_jobs_and_preserves_versions(tmp_path):
    service = get_service()
    activate(service.skills(API))
    other = "project:github.com/acme/web"
    learn(service.skills(other), defer=True)
    backup = create_backup(tmp_path / "skills.zip", include_secrets=False)
    reset()
    restore_backup(backup)
    service = get_service()
    assert service.skills(API).search("inspect")
    assert service.skills(other).learn() == {}
    assert service.skills(other).learn(resume=True) == {"inspect": "draft"}


def test_unsafe_projection_preserves_database(tmp_path):
    s = get_service()
    skills = s.skills(API)
    learn(skills)
    base = scope_dir(API)
    base.mkdir(parents=True, exist_ok=True)
    (base / "skills").symlink_to(tmp_path, target_is_directory=True)
    skills.decide("inspect", 1, 1, "approve", reason="Confirmed")
    assert skills.search("inspect") and projection_dirty()
    assert not (tmp_path / "inspect").exists()
    rebuild(s.store)
    assert (base / "skills/inspect/SKILL.md").exists()


def test_delete_project_only_unlinks_repo(scope_tree):
    repo, _, _, git = scope_tree
    git("remote", "add", "origin", "git@github.com:acme/api.git")
    s = get_service()
    project = s.create_project("Shop")
    s.bindings.confirm(s.bindings.preview_repo(repo, project))
    activate(s.skills(API))
    activate(s.skills("workspace:" + project))
    s.forget_scope("workspace:" + project)
    assert s.list_projects() == []
    assert s.bindings.repo(repo).project_id is None
    assert s.skills(API).search("inspect")


def test_folder_init_and_discovery(tmp_path, monkeypatch):
    folder = tmp_path / "Concepts"
    child = folder / "notes"
    child.mkdir(parents=True)
    monkeypatch.chdir(folder)
    runner = CliRunner()
    command = ["project", "init", "Concepts", "--yes"]
    result = runner.invoke(app, command)
    assert result.exit_code == 0, result.exception
    owner = result.stdout.strip()
    assert owner.startswith("workspace:")
    monkeypatch.chdir(child)
    assert runner.invoke(app, command).stdout.strip() == owner
    service = get_service()
    assert len(service.list_projects()) == 1
    assert service.context(cwd=child).skill_scope == owner
    activate(service.skills(API))
    assert not service.skills(owner).search("inspect")
    server = build_mcp()

    async def call(tool, **kwargs):
        result = await server.call_tool(tool, kwargs)
        return json.loads(result.content[0].text)

    hits = asyncio.run(call("skill_search", task="inspect", across_scopes=True))["skills"]
    assert [row["scope"] for row in hits] == [API]
    assert "steps" not in hits[0]
    args = dict(skill_id=hits[0]["id"], version=1)
    assert asyncio.run(call("skill_get", **args))["error"] == "scope_invalid"
    assert asyncio.run(call("skill_get", scope=API, **args))["steps"] == ["Read totals"]
    assert json.loads(runner.invoke(app, ["skill", "search", "inspect", "--across-scopes"]).stdout) == hits
    with TestClient(create_app()) as client:
        page = client.get("/skills", params={"scope": owner, "q": "inspect", "across": True})
        assert "skill-result" in page.text and "Read totals" not in page.text
    activate(service.skills(owner))
    assert [h["scope"] for h in service.skills(owner).search("inspect", across_scopes=True)] == [owner, API]
    service.archive_project(owner[10:])
    assert [h["scope"] for h in service.skills(API).search("inspect", across_scopes=True)] == [API]
    assert runner.invoke(app, command).exit_code != 0
