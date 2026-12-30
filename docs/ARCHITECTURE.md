# Architektur

MemoryForge ist eine lokale Python-Anwendung. CLI, MCP und Notebook verwenden denselben Service und SQLite als maßgeblichen Datenspeicher.

| Schicht | Einstieg | Verantwortung |
| --- | --- | --- |
| CLI | [cli.py](../src/memoryforge/cli.py) | Typer-Kommandos, Start/Stop, Datenverwaltung und Diagnose |
| MCP | [mcp_server.py](../src/memoryforge/mcp_server.py), [connect.py](../src/memoryforge/connect.py) | 13 Werkzeuge, stdio und Client-Konfiguration. Der Webserver mountet Streamable HTTP unter `/mcp`. |
| Notebook | [server.py](../src/memoryforge/server.py), [templates](../src/memoryforge/templates), [static](../src/memoryforge/static) | FastAPI-Routen, Jinja-Formulare, Browser-Schutz und lokale Assets |
| Fachlogik | [service.py](../src/memoryforge/service.py) | Scopes, Bereinigung, Suche und Ranking, Notizen, Persona, Konsolidierung |
| Persistenz | [db.py](../src/memoryforge/db.py), [vault.py](../src/memoryforge/vault.py) | SQLite mit FTS und Vektoren, Migrationen und regenerierbare Markdown-Projektion |
| Konfiguration | [config.py](../src/memoryforge/config.py), [paths.py](../src/memoryforge/paths.py) | TOML und benutzerspezifische Pfade |
| Modelle | [embed.py](../src/memoryforge/embed.py), [llm.py](../src/memoryforge/llm.py), [providers.py](../src/memoryforge/providers.py) | Hash- oder optionale lokale Embeddings, optionale Chat- und Provideranfragen |
| Umzug | [backup.py](../src/memoryforge/backup.py), [service.py](../src/memoryforge/service.py) | ZIP mit Konfiguration und SQLite, JSON-Austausch aktiver Einträge |

## Datenfluss

1. Der Einstieg bestimmt den Scope. Projektkontext nutzt einen normalisierten Git-Remote, z. B. `project:github.com/acme/app`. Bei MCP über HTTP gibt der Client den Projektscope explizit mit. Die lokale stdio-Erkennung hängt vom Arbeitsverzeichnis des gestarteten Prozesses ab.
2. Der Service bereinigt Eingabetext, nutzt bei Bedarf Embeddings oder das konfigurierte LLM und schreibt in SQLite. Der Store kapselt Schema und Migrationen. Projektsuchen können globale Einträge einbeziehen.
3. Der Vault projiziert SQLite-Daten in `IDENTITY.md`, `SOUL.md`, `USER.md`, `MEMORY.md`, `DREAMS.md` und datierte Notizen. Der Dateibrowser liest diese Projektion. Änderungen erfolgen über Notebook, CLI oder MCP.
4. JSON-Export überträgt aktive Einträge mit Metadaten. ZIP sichert zusätzlich Historie, Persona, Dream-Daten und Konfiguration über die Datenbank und TOML. Der wesentliche Unterschied für die Wiederherstellung ist die vollständige Datenbank im ZIP.

## Betriebsgrenzen

Notebook und HTTP-MCP verwenden standardmäßig Loopback. Die Browser-Schutzlogik und der MCP-Transportschutz haben getrennte Zuständigkeiten. Projekt- und Globalkontext strukturieren lokale Daten. Beim Aktivieren eines externen LLM-Providers können ausgewählte Inhalte den Rechner verlassen. Lokal gespeicherte Erinnerungen und ZIPs können sensible Inhalte enthalten. Konfigurationsschlüssel können auf Wunsch ins ZIP übernommen werden.

Die Test-Fixtures isolieren Daten- und Konfigurationspfade und verwenden den Hash-Embedder. [Test-Fixtures](../tests/conftest.py) · [Entwicklung](../README.md#development)

## Projekte und Skills

Der [Umsetzungsplan](PROJECT_MEMORY_SKILLS.md) erweitert den Stand 0.6.0. CLI und stdio nutzen den lokalen Resolver in [scope.py](../src/memoryforge/scope.py). HTTP verlangt eine explizite Auswahl. Die frühere Hilfsfunktion `detect_scope()` dient nur der Kompatibilität. [projects.py](../src/memoryforge/projects.py) verwaltet kanonische Ordner, gemeinsame Git-Verzeichnisse und Repo-Zuordnungen. Eine Vorschau wird innerhalb einer SQLite-Schreibtransaktion erneut geprüft. Nach Restore bleiben lokale Pfade bis zur Bestätigung gesperrt. [skills.py](../src/memoryforge/skills.py) verwaltet unveränderliche Fassungen, Freigaben, Herkunft und Belege. [learning.py](../src/memoryforge/learning.py) nimmt strukturierte Resultate entgegen. Ein deduplizierter SQLite-Auftrag reserviert die betreffende Gruppe für 60 Sekunden. Der aufrufende Prozess bearbeitet sie direkt oder über einen späteren begrenzten Lauf. Externe Modellaufrufe laufen außerhalb der Schreibtransaktion. Vor Abschluss werden Reservierung und Revision erneut geprüft.

Die aktive Version steht in SQLite. Der Vault schreibt `skills/<slug>/SKILL.md` je Scope. Arbeitsbereiche liegen unter `workspace/<uuid>`. Verwaiste verwaltete Anleitungen verschwinden beim nächsten Abgleich. Ein kompletter Vault-Neuaufbau ersetzt das gesamte generierte Verzeichnis. Fremde Dateien gehören außerhalb des Vaults.

| Grenze | Verantwortung |
| --- | --- |
| Adapter → Service | Explizites Ziel oder vertrauenswürdiges lokales Arbeitsverzeichnis übergeben. HTTP kennt kein lokales Client-Verzeichnis. |
| Resolver → Store | Projekt, Repository, Schreibziel und erlaubte Lese-Scopes aus lokalen Zuordnungen ermitteln. Die Entscheidung gilt für genau einen Aufruf. |
| Store → Suche | Vor Ranking und Limit nach Scope filtern. Änderungen an Belegen, Versionen und Aktivstatus atomar speichern. |
| Agent → Lernservice | Bereinigte Ergebnisse melden. Der Agent führt Arbeit aus, MemoryForge verwaltet Anleitungen und Rückmeldungen. |
| Store → Vault | Markdown nach Commit erneuern. Projektionen bleiben rekonstruierbar und werden nie automatisch als Anweisungen importiert. |

Ein Projekt kann mehrere Repositories verbinden. Eine Repository-Erinnerung bleibt an ihren ursprünglichen Scope gebunden. Die Zuordnung steuert die Sichtbarkeit gemeinsamer Projektinhalte. Sie ersetzt keine Benutzerautorisierung.
