from typer.testing import CliRunner

import memoryforge.cli as cli
from memoryforge.cli import app


def test_doctor_and_model_list():
    runner = CliRunner()
    doctor = runner.invoke(app, ["doctor"])
    assert doctor.exit_code == 0
    assert "Version" in doctor.stdout
    models = runner.invoke(app, ["config", "models"])
    assert models.exit_code == 0
    assert "deepseek-flash" in models.stdout
    assert "gpt-4.1-nano" in models.stdout
    assert "opencode-go" in models.stdout
    assert "glm-5.3-flash" in models.stdout


def test_restore_refuses_while_the_service_still_runs(monkeypatch, tmp_path):
    monkeypatch.setattr(cli, "_stop", lambda wait=False: False)
    monkeypatch.delenv("MEMORYFORGE_CONFIG_DIR")
    monkeypatch.delenv("MEMORYFORGE_DATA_DIR")
    monkeypatch.setattr("memoryforge.cli_text.cli_lang", lambda: "en")
    monkeypatch.setattr(cli, "_stop_user_service", lambda: False)
    monkeypatch.setattr(cli, "_service_address", lambda: ("127.0.0.1", 4737))
    monkeypatch.setattr(cli, "_wait_stopped", lambda host, port: False)
    restored = []
    monkeypatch.setattr("memoryforge.backup.restore_backup", lambda path: restored.append(path))

    result = CliRunner().invoke(app, ["restore", str(tmp_path / "keep.zip")])
    assert result.exit_code == 1
    assert "still runs" in result.output
    assert restored == []


def test_restore_profile_leaves_registered_service_alone(monkeypatch, tmp_path):
    def unexpected(*args):
        raise AssertionError("Restore of a separate profile must leave the registered service alone")

    monkeypatch.setattr(cli, "_stop_user_service", unexpected)
    monkeypatch.setattr(cli, "_wait_stopped", unexpected)
    from memoryforge.backup import create_backup

    archive = create_backup(tmp_path / "restore.zip")
    result = CliRunner().invoke(app, ["restore", str(archive)])
    assert result.exit_code == 0, result.output
    assert "Restored:" in result.output
