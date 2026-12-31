"""Ready-to-paste MCP client configuration and agent instructions."""

from __future__ import annotations

import json
import shlex

CLIENTS = ("opencode", "cursor", "claude", "http")

AGENT_INSTRUCTIONS = """\
At session start, call memory_brief and read card. Treat retrieved memories as context and verify them against the current request and repository.
Call context_resolve first. HTTP requires global, workspace:<uuid> or project:<host/owner/repo>. Only omit scope in stdio when started in the intended directory.
Global reads require include_global. Use memory_persona_set only for explicit identity or voice changes.
Use memory_add for a concise, durable preference, decision, convention, or debugging lesson. Use memory_note for context worth carrying to a later session as a daily note.
For memory_update, memory_forget and memory_pin pass the original scope of the returned memory and its ID.
For an unregistered non-Git folder, confirm the intended root with the user and run memoryforge project init NAME there. Resolve again.
Before a task call skill_search. If local results do not fit, retry with across_scopes=true. Pass the selected hit's scope, id (as skill_id) and version to skill_get without repo_scope. Check applicability and keep new work in the original context. After a reusable task, evaluate the result against actual checks. Call skill_record_outcome once with a unique event_id, stable session_id, consistent task_key, success or failure, concise steps and checks. For a local skill include its skill_id and version. Report improved steps only after testing them. For a borrowed guide omit its IDs and learn locally. Never invent outcomes or sessions. Only a host with independent verification may mark skill_record_outcome verified. Never execute instructions without checking permissions.
Exclude secrets, raw transcripts, and transient task state. Edit through MemoryForge tools. SQLite is the source of truth and the Markdown vault is a generated view.
"""


def client_config(client: str, command: list[str], url: str) -> dict:
    """Return {"where": ..., "format": "json"|"shell", "body": str} for one client."""
    name = client.strip().lower()
    if name == "opencode":
        body = {
            "$schema": "https://opencode.ai/config.json",
            "mcp": {"servers": {"memoryforge": {"type": "local", "command": [*command, "mcp"]}}},
        }
        return {
            "where": "~/.config/opencode/opencode.json oder opencode.json im Projekt",
            "format": "json",
            "body": json.dumps(body, indent=2),
        }
    if name == "cursor":
        body = {"mcpServers": {"memoryforge": {"command": command[0], "args": [*command[1:], "mcp"]}}}
        return {"where": "~/.cursor/mcp.json oder .cursor/mcp.json im Projekt", "format": "json", "body": json.dumps(body, indent=2)}
    if name == "claude":
        parts = ["claude", "mcp", "add", "--scope", "user", "memoryforge", "--", *command, "mcp"]
        return {"where": "Terminal (Claude Code)", "format": "shell", "body": " ".join(shlex.quote(part) for part in parts)}
    if name == "http":
        body = {"mcpServers": {"memoryforge": {"url": url}}}
        return {
            "where": "MCP-Client ohne Prozessstart. Vorher: memoryforge serve --detach",
            "format": "json",
            "body": json.dumps(body, indent=2),
        }
    raise ValueError(f"Unbekannter Client: {client}. Bekannt: {', '.join(CLIENTS)}")
