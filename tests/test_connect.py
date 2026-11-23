import json
import shlex

import pytest
from typer.testing import CliRunner

from memoryforge import cli
from memoryforge.connect import AGENT_INSTRUCTIONS, CLIENTS, client_config

COMMAND = ["/opt/bin/memoryforge"]
URL = "http://127.0.0.1:4737/mcp"


def test_opencode_uses_the_servers_format():
    body = json.loads(client_config("opencode", COMMAND, URL)["body"])
    server = body["mcp"]["servers"]["memoryforge"]
    assert server == {"type": "local", "command": ["/opt/bin/memoryforge", "mcp"]}


def test_cursor_splits_command_and_args():
    body = json.loads(client_config("cursor", ["/usr/bin/python3", "-m", "memoryforge"], URL)["body"])
    assert body["mcpServers"]["memoryforge"] == {"command": "/usr/bin/python3", "args": ["-m", "memoryforge", "mcp"]}


def test_claude_is_a_quoted_shell_command():
    line = client_config("claude", ["/path with space/memoryforge"], URL)["body"]
    assert shlex.split(line) == ["claude", "mcp", "add", "--scope", "user", "memoryforge", "--", "/path with space/memoryforge", "mcp"]


def test_http_points_at_the_local_endpoint():
    body = json.loads(client_config("http", COMMAND, URL)["body"])
    assert body["mcpServers"]["memoryforge"]["url"] == URL


def test_unknown_client_is_rejected():
    with pytest.raises(ValueError):
        client_config("emacs", COMMAND, URL)


@pytest.mark.parametrize("client", CLIENTS)
def test_cli_prints_snippet_and_instructions(client, monkeypatch):
    monkeypatch.setattr(cli, "_executable_args", lambda: COMMAND)
    result = CliRunner().invoke(cli.app, ["connect", client])
    assert result.exit_code == 0, result.stdout
    assert "memory_brief" in result.stdout
    quiet = CliRunner().invoke(cli.app, ["connect", client, "--no-instructions"])
    assert "memory_brief" not in quiet.stdout


def test_readme_instructions_match_the_cli():
    from pathlib import Path

    readme = (Path(__file__).resolve().parents[1] / "README.md").read_text(encoding="utf-8")
    for line in AGENT_INSTRUCTIONS.strip().splitlines():
        assert line in readme


def test_ready_line_says_who_can_reach_the_port(capsys):
    cli._print_ready("127.0.0.1", 4737)
    assert "nur dieser Rechner" in capsys.readouterr().out
    cli._print_ready("0.0.0.0", 4737)
    assert "ohne Login" in capsys.readouterr().out
