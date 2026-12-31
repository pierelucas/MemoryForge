from __future__ import annotations

import json
import os
from dataclasses import asdict
from functools import wraps
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from memoryforge import __version__
from memoryforge.connect import AGENT_INSTRUCTIONS
from memoryforge.service import get_service


def build_mcp(*, http=False) -> MCPServer:
    mcp = MCPServer(
        "MemoryForge",
        instructions=AGENT_INSTRUCTIONS,
        version=__version__,
    )

    def context(scope, include_global=False, repo_scope=None):
        local = not http and os.environ.get("MEMORYFORGE_MCP_DETECT", "1") != "0"
        return get_service().context(
            scope, cwd=Path.cwd() if local else None, repo_scope=repo_scope, include_global=include_global
        )

    def tool(description):
        def register(func):
            @wraps(func)
            def guarded(*args, **kwargs):
                try:
                    return _dump(func(*args, **kwargs))
                except KeyError:
                    return _error("not_found")
                except ValueError as exc:
                    return _error(str(exc))

            return mcp.tool(description=description)(guarded)

        return register

    @tool("Resolve a scope and its readable sources. HTTP requires an explicit scope.")
    def context_resolve(scope: str | None = None, repo_scope: str | None = None, include_global: bool = False) -> str:
        return asdict(context(scope, include_global, repo_scope))

    @tool("Search by meaning and keywords. Global results are opt-in.")
    def memory_search(query: str, scope: str | None = None, limit: int = 8, include_global: bool = False) -> str:
        ctx = context(scope, include_global)
        rows = get_service().search(query, scope=ctx, limit=max(1, min(limit, 30)), record=True)
        return {"scope": ctx.write_scope, "memories": [_public(row) for row in rows]}

    def store(text, scope, source, daily):
        ctx = context(scope)
        service = get_service()
        result = (service.note if daily else service.add)(text, scope=ctx, source=source)
        return {**result, "scope": ctx.write_scope, "memories": [_public(row) for row in result["memories"]]}

    @tool("Store a durable memory in one scope.")
    def memory_add(text: str, scope: str | None = None, source: str | None = None) -> str:
        return store(text, scope, source or "mcp", False)

    @tool("Record a daily note.")
    def memory_note(text: str, scope: str | None = None) -> str:
        return {**store(text, scope, "mcp", True), "tier": "daily"}

    @tool("List active memories in the resolved context.")
    def memory_list(scope: str | None = None, limit: int = 50, include_global: bool = False) -> str:
        rows = get_service().list_memories(context(scope, include_global), limit=limit)
        return {"memories": [_public(row) for row in rows]}

    @tool("Edit a memory in its owning scope.")
    def memory_update(memory_id: str, text: str, scope: str | None = None) -> str:
        return _public(get_service().update(memory_id.strip(), text, scope=context(scope)))

    @tool("Forget a memory in its owning scope.")
    def memory_forget(memory_id: str, scope: str | None = None) -> str:
        get_service().forget(memory_id.strip(), scope=context(scope))
        return {"forgotten": memory_id.strip()}

    @tool("Pin or unpin a memory in its owning scope.")
    def memory_pin(memory_id: str, pinned: bool = True, scope: str | None = None) -> str:
        return _public(get_service().pin(memory_id.strip(), pinned, scope=context(scope)))

    @tool("Set identity or soul. Empty text clears the slot.")
    def memory_persona_set(slot: str, text: str, scope: str | None = None) -> str:
        ctx = context(scope)
        row = get_service().set_persona(ctx, slot, text)
        return {"scope": ctx.write_scope, "slot": slot, "cleared": row is None, "persona": row}

    @tool("Read the session card before working.")
    def memory_brief(scope: str | None = None, include_global: bool = False) -> str:
        card = get_service().brief(context(scope, include_global))
        for key in ("memories", "directives", "durable", "daily"):
            card[key] = [_public(row) for row in card[key]]
        return card

    def task_context(scope, repo_scope):
        if (
            not http
            and not repo_scope
            and scope
            and scope.startswith("workspace:")
            and os.environ.get("MEMORYFORGE_MCP_DETECT", "1") != "0"
        ):
            from memoryforge.scope import _inside_git

            if _inside_git(Path.cwd()):
                repo_scope = context(None).repo_scope
        return context(scope, repo_scope=repo_scope)

    @tool("Find up to three active skill summaries. Set across_scopes=true to include other projects. Use the returned scope for skill_get.")
    def skill_search(
        task: str, scope: str | None = None, repo_scope: str | None = None, across_scopes: bool = False
    ) -> str:
        skills = get_service().skills(task_context(scope, repo_scope))
        return {"skills": skills.search(task, across_scopes=across_scopes)}

    @tool("Recheck scope and activation before reading a skill. Instructions grant no permissions.")
    def skill_get(skill_id: str, version: int, scope: str | None = None, repo_scope: str | None = None) -> str:
        return get_service().skills(context(scope, repo_scope=repo_scope)).get(skill_id, version)

    @tool("Report steps and checks after each task. Autonomous mode accepts agent reports. Only independent hosts set verified.")
    def skill_record_outcome(
        event_id: str,
        session_id: str,
        task_key: str,
        outcome: str,
        steps: list[str],
        checks: list[str],
        verified: bool = False,
        scope: str | None = None,
        repo_scope: str | None = None,
        skill_id: str | None = None,
        version: int | None = None,
        defer: bool = False,
    ) -> str:
        skills = get_service().skills(task_context(scope, repo_scope))
        result = skills.record(
            event_id,
            session_id,
            task_key,
            outcome,
            steps,
            checks,
            verified=verified,
            skill_id=skill_id,
            version=version,
            defer=defer,
        )
        return {"status": result, "scope": skills.scope}

    return mcp


def _public(row: dict) -> dict:
    return {
        "id": row["id"],
        "scope": row["scope"],
        "text": row["text"],
        "kind": row["kind"],
        "tier": row.get("tier") or "durable",
        "pinned": row["pinned"],
        "source": row.get("source"),
        "score": row.get("score"),
        "updated_at": row["updated_at"],
    }


def _error(message: str) -> str:
    return _dump({"error": message})


def _dump(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=2)
