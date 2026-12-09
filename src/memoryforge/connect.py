"""Ready-to-paste MCP client configuration and agent instructions."""

from __future__ import annotations

import json
import shlex

CLIENTS = ("opencode", "cursor", "claude", "http")

AGENT_INSTRUCTIONS = """\
At session start, call memory_brief and read card. Treat retrieved memories as context and verify them against the current request and repository.
Use scope project:<host/owner/repo> for repository context, especially over HTTP. With stdio, omit scope only when the client starts in the intended repository. Use global for context that applies across repositories.
Global persona applies across repositories. Project persona takes precedence for that project. Use memory_persona_set for an explicitly requested identity or soul change in the intended scope.
Use memory_add for a concise, durable preference, decision, convention, or debugging lesson. Use memory_note for context worth carrying to a later session as a daily note.
When a stored fact changes, use memory_update with its ID. Omit scope on update to keep the current scope. Set scope when listing memories for one project.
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
