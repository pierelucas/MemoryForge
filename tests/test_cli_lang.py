"""The CLI follows ui.lang; English when it is missing, unknown, or unreadable."""

import pytest
from typer.testing import CliRunner

from memoryforge import cli_text
from memoryforge.cli import app, localize_help
from memoryforge.cli_text import EN, cli_lang, tr, tr_message
from memoryforge.config import load_config, set_value
from memoryforge.paths import config_path


def _lang(value: str) -> None:
    cfg = load_config()
    set_value(cfg, "ui.lang", value)


@pytest.fixture(autouse=True)
def german_help_after():
    yield
    localize_help("de")  # Typer keeps help on module objects; leave the source text behind


def test_default_is_english():
    assert cli_lang() == "en"
    result = CliRunner().invoke(app, ["search", "nothing at all"])
    assert result.output.strip() == "Nothing found."


def test_german_when_ui_lang_is_de():
    _lang("de")
    assert cli_lang() == "de"
    result = CliRunner().invoke(app, ["search", "nothing at all"])
    assert result.output.strip() == "Nichts gefunden."


def test_unknown_value_falls_back_to_english():
    config_path().parent.mkdir(parents=True, exist_ok=True)
    config_path().write_text('[ui]\nlang = "fr"\n', encoding="utf-8")
    assert cli_lang() == "en"


def test_broken_config_reports_in_english():
    config_path().parent.mkdir(parents=True, exist_ok=True)
    config_path().write_text("[server]\nport = 99999\n", encoding="utf-8")
    result = CliRunner().invoke(app, ["list"])
    assert result.exit_code == 1
    assert "is outside 1 to 65535" in result.output


def test_library_errors_are_translated_with_their_values():
    result = CliRunner().invoke(app, ["config", "set", "llm.nope", "1"])
    assert result.exit_code == 1
    assert result.output.strip() == "Unknown field: llm.nope"
    _lang("de")
    result = CliRunner().invoke(app, ["config", "set", "llm.nope", "1"])
    assert result.output.strip() == "Unbekanntes Feld: llm.nope"


def test_help_follows_the_language():
    localize_help("en")
    english = CliRunner().invoke(app, ["pin", "--help"]).output
    assert "Pin a memory to the session card." in english
    assert "Unpin" in english
    localize_help("de")
    german = CliRunner().invoke(app, ["pin", "--help"]).output
    assert "Heftet eine Erinnerung an die Session-Karte." in german
    assert "Anheftung lösen" in german


def test_doctor_labels_and_findings_follow_the_language():
    assert "Memories" in CliRunner().invoke(app, ["doctor"]).output
    _lang("de")
    output = CliRunner().invoke(app, ["doctor", "--check"]).output
    assert "Erinnerungen" in output
    assert "Keine gespeicherten Secrets gefunden." in output


def test_every_template_formats_and_every_help_text_is_covered():
    for source, target in EN.items():
        names = set(cli_text._PLACEHOLDER.findall(source))
        assert names == set(cli_text._PLACEHOLDER.findall(target)), source
    localize_help("de")
    import inspect

    import typer

    from memoryforge.cli import config_app

    for typer_app in (app, config_app):
        for command in typer_app.registered_commands:
            assert command.help in EN, command.help
            for parameter in inspect.signature(command.callback).parameters.values():
                default = parameter.default
                is_param = isinstance(default, (typer.models.OptionInfo, typer.models.ArgumentInfo))
                if is_param and default.help and not default.help.startswith("memoryforge-"):
                    assert default.help in EN, default.help


def test_tr_and_tr_message():
    assert tr("{count} Modelle von {provider}.", lang="en", count=3, provider="x") == "3 models from x."
    assert tr("{count} Modelle von {provider}.", lang="de", count=3, provider="x") == "3 Modelle von x."
    assert tr_message("Unbekannter Anbieter: foo. Bekannt: a, b", lang="en") == "Unknown provider: foo. Known: a, b"
    assert tr_message("Etwas ganz anderes.", lang="en") == "Etwas ganz anderes."
    assert tr_message("Ungültiger Scope.", lang="de") == "Ungültiger Scope."
