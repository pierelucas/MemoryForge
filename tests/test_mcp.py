import asyncio

from fastapi.testclient import TestClient

from memoryforge.mcp_server import build_mcp
from memoryforge.server import create_app


def test_mcp_exposes_the_tools():
    mcp = build_mcp()
    tools = asyncio.run(mcp.list_tools())
    names = {tool.name for tool in tools}
    assert names == {
        "memory_search",
        "context_resolve",
        "skill_search",
        "skill_get",
        "skill_record_outcome",
        "memory_add",
        "memory_note",
        "memory_update",
        "memory_list",
        "memory_forget",
        "memory_pin",
        "memory_brief",
        "memory_persona_set",
    }


def test_mcp_http_does_not_redirect(monkeypatch):
    monkeypatch.setenv("MEMORYFORGE_BIND_HOST", "0.0.0.0")
    app = create_app()
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "test", "version": "0"},
        },
    }
    with TestClient(app) as client:
        response = client.post(
            "/mcp",
            json=body,
            headers={"Accept": "application/json, text/event-stream"},
        )
    assert response.status_code != 307
    assert response.status_code < 500


def test_cli_mcp_and_http_contexts(scope_tree, monkeypatch):
    import json

    from typer.testing import CliRunner

    from memoryforge.cli import app

    repo, linked, docs, git = scope_tree
    git("remote", "add", "origin", "git@github.com:acme/api.git")
    runner = CliRunner()
    project = runner.invoke(app, ["project", "create", "Shop"]).stdout.strip()
    shared = "workspace:" + project
    for cmd, folder in (("bind-repo", repo), ("bind-root", docs)):
        result = runner.invoke(app, ["project", cmd, project, str(folder), "--yes"])
        assert result.exit_code == 0, result.exception
    monkeypatch.chdir(linked)
    monkeypatch.setenv("MEMORYFORGE_MCP_DETECT", "1")
    expected = json.loads(runner.invoke(app, ["context", "show"]).stdout)
    assert expected["read_scopes"] == ["project:github.com/acme/api", shared]
    assert runner.invoke(app, ["add", "Shared policy", "--scope", shared]).exit_code == 0

    async def call(server, name, args):
        result = await server.call_tool(name, args)
        content = result[1] if isinstance(result, tuple) else result
        return json.loads(getattr(content, "content", content)[0].text)

    async def check():
        assert await call(build_mcp(), "context_resolve", {}) == expected
        http = build_mcp(http=True)
        assert (await call(http, "memory_list", {}))["error"] == "scope_required"
        assert (await call(http, "memory_add", {"scope": str(repo), "text": "x"}))["error"] == "scope_invalid"
        api, web = await asyncio.gather(
            *(call(http, "memory_list", {"scope": "project:github.com/acme/" + key}) for key in ("api", "web"))
        )
        assert api["memories"][0]["scope"] == shared and not web["memories"]
        args = {"scope": expected["write_scope"], "memory_id": api["memories"][0]["id"]}
        assert (await call(http, "memory_pin", args))["error"] == "not_found"

    asyncio.run(check())
    with TestClient(create_app()) as client:
        assert "Shared policy" in client.get("/", params={"scope": expected["write_scope"]}).text
        assert client.get("/api/memories").json()["error"] == "scope_required"
        assert client.post("/api/memories", json={"text": "Missing"}).status_code == 400
