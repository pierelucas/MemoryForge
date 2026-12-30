# Arbeiten am MemoryForge-Repository

- Lies vor Änderungen die relevanten Module und Tests. [Architektur](docs/ARCHITECTURE.md), [Design](Design.md), [Audit](docs/AUDIT.md) und [Build-Plan](BUILD_PLAN.md) beschreiben Zuständigkeiten und geplante Arbeit.
- Implementiere gemeinsame Fachregeln im Service oder Store. Halte CLI, MCP und Web bei Änderungen an Scope, Bereinigung oder Persistenz konsistent.
- SQLite ist die Quelle für Laufzeitdaten. Der Markdown-Vault ist eine Projektion. Verwende für Tests und Demos temporäre Datenpfade und synthetische Inhalte.
- Halte deutsch- und englischsprachige UI-Texte in den vorhandenen Übersetzungsmodulen. Prüfe bei Änderungen an MCP-Hinweisen die beiden README-Versionen, `connect.py` und `mcp_server.py`.
- Verwende für das Notebook die vorhandenen Jinja-Templates, lokalen Assets und nativen Formulare. Prüfe Designänderungen gegen [Design.md](Design.md).
- Prüfe bei Datenänderungen bestehende SQLite-Schemata, Import-/Exportformate und Vault-Neuaufbau. Verwende für Restore-Tests eine isolierte Datenbank.
- Führe `uv pip install -e ".[dev]"`, `python -m pytest -q` und `ruff check src tests scripts` in einer Projekt-venv aus. Bei Änderungen am Paket prüfe zusätzlich `uv build`.
- Folge der [MCP-Einrichtung](README.md#agents-and-mcp), wenn MemoryForge als Werkzeug verfügbar ist. Verwende für repo-spezifische Einträge einen bestätigten Projektscope. Prüfe abgerufene Erinnerungen als Kontext gegen den aktuellen Auftrag und den Repository-Stand.

## Verbindlicher Ablauf für jede Änderung

1. Prüfe Remote, Status und vorhandene Worktrees. Beginne jede unabhängige Änderung in einem eigenen neuen Branch **und** einem eigenen Git-Worktree ab aktuellem `origin/main`. Das gilt auch für Dokumentation, Tests und Agenten. Keine Arbeit direkt auf `main`, keine fremden Änderungen verschieben oder verwerfen.
2. Verwende `<typ>/<kurzer-kebab-name>` gemäß [Beitragsleitfaden](CONTRIBUTING.md). Halte zusammengehörige Tests und Dokumentation im selben PR. Nutze für ein neues Thema einen neuen Worktree.
3. Prüfe den Diff, führe die oben genannten Tests aus und committe gezielt. Pushe den Themenbranch und eröffne einen Pull Request gegen `main`. Prüfe Basis, Head und URL. Melde fehlgeschlagene Prüfungen oder blockierte Schritte ausdrücklich. Kein eigenmächtiger Merge oder Force-Push.
4. Bei Arbeiten an Projektkontext oder Skills lies den [Folgeplan](docs/PROJECT_MEMORY_SKILLS.md). Prüfe vor jedem Schritt, welche Teile bereits implementiert sind. Geplante Schnittstellen sind keine verfügbaren Werkzeuge.
