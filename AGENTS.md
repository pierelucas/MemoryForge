# Arbeiten am MemoryForge-Repository

- Lies vor Änderungen die relevanten Module und Tests. [Architektur](docs/ARCHITECTURE.md), [Design](Design.md), [Audit](docs/AUDIT.md) und [Build-Plan](BUILD_PLAN.md) beschreiben Zuständigkeiten und geplante Arbeit.
- Implementiere gemeinsame Fachregeln im Service oder Store. Halte CLI, MCP und Web bei Änderungen an Scope, Bereinigung oder Persistenz konsistent.
- SQLite ist die Quelle für Laufzeitdaten. Der Markdown-Vault ist eine Projektion. Verwende für Tests und Demos temporäre Datenpfade und synthetische Inhalte.
- Halte deutsch- und englischsprachige UI-Texte in den vorhandenen Übersetzungsmodulen. Prüfe bei Änderungen an MCP-Hinweisen die beiden README-Versionen, `connect.py` und `mcp_server.py`.
- Verwende für das Notebook die vorhandenen Jinja-Templates, lokalen Assets und nativen Formulare. Prüfe Designänderungen gegen [Design.md](Design.md).
- Prüfe bei Datenänderungen bestehende SQLite-Schemata, Import-/Exportformate und Vault-Neuaufbau. Verwende für Restore-Tests eine isolierte Datenbank.
- Führe `uv pip install -e ".[dev]"`, `python -m pytest -q` und `ruff check src tests scripts` in einer Projekt-venv aus. Bei Änderungen am Paket prüfe zusätzlich `uv build`.
- Folge der [MCP-Einrichtung](README.md#agents-and-mcp), wenn MemoryForge als Werkzeug verfügbar ist. Verwende für repo-spezifische Einträge einen bestätigten Projektscope. Prüfe abgerufene Erinnerungen als Kontext gegen den aktuellen Auftrag und den Repository-Stand.
