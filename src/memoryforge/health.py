"""Checks behind `memoryforge doctor --check`. Each returns plain findings."""

from __future__ import annotations

import os
import stat
import sys
from dataclasses import dataclass
from pathlib import Path

from memoryforge.config import Config
from memoryforge.embed import fastembed_installed
from memoryforge.paths import data_dir


@dataclass
class Finding:
    level: str  # "ok", "note" (informational), or "problem" (exit code 1)
    name: str
    message: str


def _loose(path: Path) -> bool:
    """True when group or others can read or write the path."""
    try:
        mode = stat.S_IMODE(os.stat(path).st_mode)
    except OSError:
        return False
    return bool(mode & 0o077)


def check_permissions(cfg: Config) -> list[Finding]:
    if sys.platform == "win32":
        return []
    found: list[Finding] = []
    config = Path(cfg.path) if cfg.path else None
    if config and config.exists() and _loose(config):
        found.append(Finding("problem", "config", f"{config} ist für andere lesbar. Fix: chmod 600 {config}"))
    folder = data_dir()
    if folder.exists() and _loose(folder):
        found.append(Finding("problem", "data", f"{folder} ist für andere lesbar. Fix: chmod 700 {folder}"))
    if not found:
        found.append(Finding("ok", "permissions", "Konfiguration und Daten sind privat."))
    return found


def check_embeddings(service) -> list[Finding]:
    """Mixed vector sizes score 0 against each other, which silently hides rows."""
    probe = service.embedder.embed_many(["memoryforge doctor"])[0]
    current = len(probe)
    wanted = os.environ.get("MEMORYFORGE_EMBED", "fastembed").strip().lower()
    found: list[Finding] = []
    if wanted != "hash" and not fastembed_installed():
        # The minimal install: supported, but search recall is weaker. A note, not a failure.
        found.append(
            Finding(
                "note",
                "embedder",
                "fastembed ist nicht installiert, die Suche nutzt den Hash-Fallback. "
                "Fix: pip install 'memoryforge[embed]', dann memoryforge reembed",
            )
        )
    elif service.embedder.name == "hash" and wanted != "hash":
        found.append(
            Finding(
                "problem",
                "embedder",
                "fastembed konnte nicht laden, die Suche nutzt den Hash-Fallback. Fix: memoryforge reembed nach der Reparatur",
            )
        )
    dims = service.store.embedding_dims()
    stale = sum(count for size, count in dims.items() if size != current)
    if stale:
        sizes = ", ".join(f"{size or '—'}: {count}" for size, count in sorted(dims.items()))
        found.append(
            Finding(
                "problem",
                "vectors",
                f"{stale} Erinnerungen passen nicht zum Embedder ({current} Dimensionen; vorhanden {sizes}). "
                "Fix: memoryforge reembed",
            )
        )
    if not found:
        found.append(Finding("ok", "vectors", f"Alle Vektoren passen zu {service.embedder.name} ({current} Dimensionen)."))
    return found


def check_secrets(service) -> list[Finding]:
    count = service.scrub()["found"]
    if count:
        return [Finding("problem", "secrets", f"{count} gespeicherte Texte enthalten Secrets. Fix: memoryforge scrub --apply")]
    return [Finding("ok", "secrets", "Keine gespeicherten Secrets gefunden.")]


def run_checks(service, cfg: Config) -> list[Finding]:
    return [*check_permissions(cfg), *check_embeddings(service), *check_secrets(service)]
