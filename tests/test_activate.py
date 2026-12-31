import os
import subprocess
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.skipif(sys.platform != "linux", reason="Linux uv helper")
SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "activate.sh"


def test_activate_preflight(tmp_path):
    def executable(path, commands):
        path.write_text("#!/bin/sh\n" + commands + "\n")
        path.chmod(0o700)

    tool = tmp_path / "memoryforge/bin"
    tool.mkdir(parents=True)
    executable(tool / "python", "exit 1")
    executable(tool / "memoryforge", "exit 1")
    # Use a separate executable directory for the uv symlink.
    bins = tmp_path / "bin"
    bins.mkdir()
    (bins / "memoryforge").symlink_to(tool / "memoryforge")
    executable(
        tmp_path / "uv", 'test "$1" = tool || exit 1\nif [ "$3" = --bin ]; then echo "$HOME/bin"; else echo "$HOME"; fi'
    )
    executable(tmp_path / "pgrep", "exit 1")
    env = {"HOME": str(tmp_path), "PATH": f"{tmp_path}:{os.defpath}"}

    def run(*args):
        return subprocess.run([str(SCRIPT), *args], env=env, capture_output=True, text=True)

    preview = run("--opencode")
    assert preview.returncode == 0 and "Preview only" in preview.stdout
    assert not (tmp_path / ".local").exists()
    assert run("--unknown").returncode == 2
    executable(tmp_path / "pgrep", "echo 123")
    blocked = run("--apply")
    assert blocked.returncode == 1 and "123" in blocked.stdout
    assert not (tmp_path / ".local").exists()
