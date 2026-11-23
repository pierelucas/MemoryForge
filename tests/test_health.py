import os
import sys

import pytest
from typer.testing import CliRunner

from memoryforge.cli import app
from memoryforge.config import load_config
from memoryforge.health import check_embeddings, check_permissions, run_checks
from memoryforge.paths import data_dir, ensure_dirs
from memoryforge.service import get_service


def _problems(findings):
    return [item.name for item in findings if item.level != "ok"]


def test_a_fresh_install_is_healthy():
    service = get_service()
    service.add("Port ist 4737.", scope="global")
    load_config().save()
    assert _problems(run_checks(service, load_config())) == []
    result = CliRunner().invoke(app, ["doctor", "--check"])
    assert result.exit_code == 0, result.stdout
    assert "PROBLEM" not in result.stdout


def test_mixed_vector_sizes_are_reported():
    service = get_service()
    service.add("Port ist 4737.", scope="global")
    # A row written while another embedder was active.
    service.store.insert(text="Alt.", scope="global", kind="fact", source="old", embedding=[0.1] * 384)
    findings = check_embeddings(service)
    assert _problems(findings) == ["vectors"]
    assert "reembed" in findings[0].message
    service.reembed()
    assert _problems(check_embeddings(service)) == []


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX modes")
def test_loose_permissions_are_reported():
    cfg = load_config()
    cfg.save()
    ensure_dirs()
    os.chmod(cfg.path, 0o644)
    os.chmod(data_dir(), 0o755)
    assert sorted(_problems(check_permissions(cfg))) == ["config", "data"]


def test_doctor_check_fails_on_a_stored_secret():
    service = get_service()
    token = "gh" + "p_" + "abcdefghijklmnopqrstuvwx1234"
    service.store.insert(text=f"t {token}", scope="global", kind="fact", source="old", embedding=None)
    result = CliRunner().invoke(app, ["doctor", "--check"])
    assert result.exit_code == 1
    assert "scrub --apply" in result.stdout
    assert token not in result.stdout
    plain = CliRunner().invoke(app, ["doctor"])
    assert plain.exit_code == 0
