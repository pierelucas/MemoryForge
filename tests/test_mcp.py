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


def test_legacy_mcp_detection_switch(scope_tree, monkeypatch):
    from memoryforge.mcp_server import _scope_or_detect

    _, linked, _, git = scope_tree
    git("remote", "add", "origin", "git@github.com:acme/api.git")
    monkeypatch.chdir(linked)
    monkeypatch.setenv("MEMORYFORGE_MCP_DETECT", "1")
    assert _scope_or_detect(None) == "project:github.com/acme/api"
    monkeypatch.setenv("MEMORYFORGE_MCP_DETECT", "0")
    assert _scope_or_detect(None) == "global"
    assert _scope_or_detect("*") == ""
    assert _scope_or_detect("git@github.com:acme/web.git") == "project:github.com/acme/web"
