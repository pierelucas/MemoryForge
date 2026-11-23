"""fastembed is the optional `embed` extra. The minimal install must work without it."""

import sys

from typer.testing import CliRunner

from memoryforge import embed
from memoryforge.cli import app
from memoryforge.embed import FastEmbedder, HashEmbedder, get_embedder


def test_without_fastembed_the_hash_embedder_is_used_quietly(monkeypatch, capsys):
    monkeypatch.delenv("MEMORYFORGE_EMBED")
    monkeypatch.setattr(embed, "fastembed_installed", lambda: False)
    chosen = get_embedder("BAAI/bge-small-en-v1.5")
    assert isinstance(chosen, HashEmbedder)
    assert capsys.readouterr().err == ""


def test_with_fastembed_the_model_is_used(monkeypatch):
    monkeypatch.delenv("MEMORYFORGE_EMBED")
    monkeypatch.setattr(embed, "fastembed_installed", lambda: True)
    assert isinstance(get_embedder("BAAI/bge-small-en-v1.5"), FastEmbedder)


def test_missing_package_names_the_extra(monkeypatch, capsys):
    monkeypatch.setitem(sys.modules, "fastembed", None)  # import raises ImportError
    vector = FastEmbedder("BAAI/bge-small-en-v1.5").embed_many(["hello"])[0]
    assert len(vector) == HashEmbedder.dim
    assert "memoryforge[embed]" in capsys.readouterr().err


def test_doctor_check_notes_the_minimal_install_without_failing(monkeypatch):
    monkeypatch.delenv("MEMORYFORGE_EMBED")
    monkeypatch.setattr(embed, "fastembed_installed", lambda: False)
    monkeypatch.setattr("memoryforge.health.fastembed_installed", lambda: False)
    result = CliRunner().invoke(app, ["doctor", "--check"])
    assert result.exit_code == 0, result.output
    assert "note" in result.output
    assert "memoryforge[embed]" in result.output


def test_core_modules_import_without_fastembed():
    import importlib

    for name in ("memoryforge.service", "memoryforge.server", "memoryforge.mcp_server", "memoryforge.cli"):
        module = importlib.import_module(name)
        assert "fastembed" not in getattr(module, "__dict__", {})
