import os
import stat
import sys

import pytest

from memoryforge import config as config_module
from memoryforge.config import load_config, write_private
from memoryforge.paths import config_path, data_dir, ensure_dirs

pytestmark = pytest.mark.skipif(sys.platform == "win32", reason="POSIX modes")


def _mode(path) -> int:
    return stat.S_IMODE(os.stat(path).st_mode)


def test_new_directories_are_private():
    old = os.umask(0o022)
    try:
        ensure_dirs()
    finally:
        os.umask(old)
    assert _mode(data_dir()) == 0o700
    assert _mode(config_path().parent) == 0o700


def test_config_is_never_written_with_umask_rights(monkeypatch):
    seen: list[int] = []
    real_replace = os.replace

    def spy(src, dst):
        # The temp file must already be private when it is swapped in.
        seen.append(_mode(src))
        return real_replace(src, dst)

    monkeypatch.setattr(config_module.os, "replace", spy)
    old = os.umask(0o022)
    try:
        cfg = load_config()
        cfg.llm.api_key = "not-a-real-key"
        cfg.save()
    finally:
        os.umask(old)
    assert seen == [0o600]
    assert _mode(config_path()) == 0o600
    assert not list(config_path().parent.glob(".*.tmp"))


def test_write_private_replaces_atomically(tmp_path):
    target = tmp_path / "x.toml"
    target.write_text("old", encoding="utf-8")
    os.chmod(target, 0o644)
    write_private(target, "new")
    assert target.read_text(encoding="utf-8") == "new"
    assert _mode(target) == 0o600
