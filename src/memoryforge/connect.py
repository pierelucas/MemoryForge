"""Ready-to-paste MCP client configuration and agent instructions."""

from __future__ import annotations

import json
import shlex

CLIENTS = ("opencode", "cursor", "claude", "http")

AGENT_INSTRUCTIONS = """\
At session start call memory_brief. Read card first. Pass scope project:<host/owner/repo> when you know the git remote, otherwise omit it.
Global persona applies in every repo. Project persona wins if they conflict.
Call memory_persona_set when the user states a name, vibe, or voice. slot is identity or soul.
Call memory_add for a durable preference, decision, convention, or debug lesson, one or a few sentences. Preferences land in USER.md. Other durable facts land in MEMORY.md.
Call memory_note for a working note that should stay in memory/YYYY-MM-DD.md until dreaming promotes it.
When a stored fact changed and you know its id, call memory_update instead of adding a second copy.
Do not store secrets, tokens, or ephemeral task state.
Do not edit the vault files. They are a projection. SQLite is the source of truth. DREAMS.md is review only.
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
