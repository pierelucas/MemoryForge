# Projektaudit

## 31. Dezember 2026 · Projektordner und Skills

Gezieltes Review auf Basis von `4feb75c`. Geprüft wurden Registry, Kontextauflösung, Skill-Suche, Abruf und Notebook. Der ältere Gesamtaudit folgt unten.

- **Ordner ohne Git.** Eine Root-Bindung war bereits möglich. Zwischen Projektanlage und Zuordnung konnte ein ungebundenes Projekt zurückbleiben. Der neue Einrichtungsbefehl schreibt beide Datensätze in einer Transaktion und verwendet bestehende Zuordnungen erneut. Archivierte und nach Restore unbestätigte Wurzeln bleiben gesperrt.
- **Suche.** Die bisherige Suche reduzierte Treffer nach Slug und kannte nur den eigenen Lesekontext. Die optionale Erweiterung unterscheidet IDs, prüft fremde Scopes vor der Ausgabe und liefert nur aktive Zusammenfassungen. Der Versionsabruf prüft die Aktivierung erneut. Der Schreibkontext wird nicht erweitert.
- **Vertrauensgrenze.** Ein angeschlossener Agent kann die erweiterte Suche selbst anfordern und einen bekannten Scope explizit auswählen. Scopes sind keine Benutzerberechtigungen. Keine vertraulichen Projektinhalte in Titel, Beschreibungen oder Trigger übernehmen. Die erweiterte Suche durchsucht aktive Zusammenfassungen linear. Bei großen Beständen bleibt die Laufzeit zu messen.

- **Autonomes Lernen.** Der bisherige Automatikmodus aktiviert nur fest hinterlegte Vorlagen. Der zusätzliche Modus `autonomous` akzeptiert ausdrücklich Eigenberichte. Sitzungs-IDs und Verifikationsangaben stammen vom Client. Zwei Sitzungen belegen daher keine unabhängige Prüfung. Für nicht vertrauenswürdige Clients den Standard `review` beibehalten. Die Migration übernimmt vorhandene Modi ohne automatische Aktivierung.

## Historischer Gesamtaudit

Geprüft am 9. Dezember 2026 auf Basis von Commit `d89613d`, MemoryForge 0.5.0. Der Review umfasst CLI, MCP, Web, Service, SQLite, Vault, Sicherung und Wiederherstellung sowie Test- und Release-Setup.

## Befunde zum Auditstand

Die Befunde wurden mit dem [Build-Plan](../BUILD_PLAN.md) abgearbeitet. Dort stehen der aktuelle Umsetzungsstatus und die Abnahmeergebnisse. Die Testbaseline unten bezieht sich auf den ursprünglichen Audit.

P1 steht für Datenverlust oder Wiederherstellbarkeit, P2 für funktionale Fehler und Produktionsrisiken, P3 für Wartbarkeit und Prüfabdeckung. Statisch bestätigte Befunde beschreiben unmittelbar sichtbare Codepfade. Mögliche Laufzeiteffekte und offene Prüfungen sind als solche gekennzeichnet.

| ID | Priorität | Befund | Beleg |
| --- | --- | --- | --- |
| MF-01 | P1 | Ein simulierter Schreibfehler ersetzte vor der Korrektur ein lesbares ZIP durch ein leeres Archiv. Im ersten Build-Schritt behoben. Jede Sicherung arbeitet in einem eigenen privaten Verzeichnis und veröffentlicht erst das vollständig geschriebene Archiv. | [Backup-Erstellung](../src/memoryforge/backup.py#L25-L51) · [Regressionstest](../tests/test_backup.py#L67) |
| MF-02 | P1 | Restore prüft den SQLite-Dateikopf und ersetzt danach TOML und Datenbank getrennt. Das Parsen der Konfiguration und das Öffnen des Stores erfolgen erst nach dem Austausch. Ein Fehler kann das Installationspaar teilweise ersetzt hinterlassen. Die CLI wartet auf den HTTP-Dienst. Ein separat gestarteter stdio-Prozess wird durch diese Prüfung nicht erfasst. | [backup.py, Zeilen 59–116](../src/memoryforge/backup.py#L59-L116) · [cli.py, Zeilen 393–427](../src/memoryforge/cli.py#L393-L427) |
| MF-03 | P2 | Ein Fehler beim Schreiben der Vault-Projektion wird bei regulären Änderungen verschluckt. SQLite kann den neuen Stand liefern, während der Dateibrowser veraltete Inhalte anzeigt. Die Folge betrifft auch das Ausblenden einzelner Einträge. | [service.py, Zeilen 350–354](../src/memoryforge/service.py#L350-L354) · [service.py, Zeilen 533–539](../src/memoryforge/service.py#L533-L539) · [server.py, Dateiansicht](../src/memoryforge/server.py#L518) |
| MF-04 | P2 | Die Modellabfrage entwertet laufende Requests erst nach den frühen Rückgaben von `loadModels()`. Wechselt die Auswahl zu einem Anbieter, für den der erforderliche Schlüssel fehlt, kann eine frühere Antwort noch die Modellliste oder Meldung aktualisieren. Der Antwort-Handler verwendet dabei den aktuellen Providerwert. | [app.js, Zeilen 92–159](../src/memoryforge/static/app.js#L92-L159) |
| MF-05 | P2 | Das Notebook registriert `/` außerhalb von Eingabefeldern auf Dokumentebene ohne Einstellung zum Abschalten oder Umbelegen. Das kollidiert mit WCAG 2.2, Kriterium 2.1.4. Die mobile Sticky-Navigation erfordert zusätzlich einen manuellen Fokus- und Reflow-Test. | [app.js, Zeilen 1–16](../src/memoryforge/static/app.js#L1-L16) · [app.css, Zeilen 436–460](../src/memoryforge/static/app.css#L436-L460) · [WCAG 2.2](https://www.w3.org/TR/WCAG22/#character-key-shortcuts) |
| MF-06 | P3 | Beide READMEs und die Ausgabe von `connect` verwenden dieselbe Vorlage mit einer pauschalen Scope-Empfehlung. HTTP verwendet typischerweise Global bei fehlendem Scope, und `memory_list` listet ohne Scope alle aktiven Einträge. In dieser Änderung behoben. Beide READMEs erläutern die Unterschiede und der MCP-Handshake verwendet denselben Text wie `connect`. | [connect.py, Zeilen 10–19](../src/memoryforge/connect.py#L10-L19) · [cli.py, Zeile 86](../src/memoryforge/cli.py#L86) · [mcp_server.py, Zeilen 77–82 und 151–156](../src/memoryforge/mcp_server.py#L77-L82) |
| MF-07 | P3 | Für den geprüften Commit gibt es keinen eingecheckten CI-Workflow. Die Projektmetadaten unterstützen Python ab 3.10, die lokale Prüfung lief auf 3.12. Desktop- und Mobil-Referenzbilder sind vorhanden. Die pytest-Webtests prüfen Routen und Markup, browserbasierte Interaktion und Accessibility bleiben eigene Prüfschritte. | [pyproject.toml](../pyproject.toml) · [Webtests](../tests/test_web.py) · [Screenshots](screenshots) |

## Bestehende Schutzmaßnahmen und offene Prüfungen

Loopback ist der Standard. Das Notebook hat Host-/Origin-Schutz und CSP. Der HTTP-MCP-Transport konfiguriert eigene Schutzregeln für Loopback. Backup-Dateien werden mit privaten Dateirechten angelegt. Der Store migriert alte Scope-Namen bereits für Erinnerungen, Dreams und Personas. Diese Migration ist deshalb aus der offenen README-Roadmap entfernt. [Server](../src/memoryforge/server.py#L63-L150) · [MCP-Transport](../src/memoryforge/server.py#L220-L238) · [Scope-Migration](../src/memoryforge/db.py#L705-L735)

Die UI hat bereits einen Skip-Link, Fokusstile, sichtbare Statusmeldungen und eine Regel für reduzierte Bewegung. Helles Thema, Kontraste aller Zustände, Screenreader-Verhalten und Browser-Layout waren keine dynamischen Checks dieses Audits. Externe Modellanbieter, echte MCP-Clients sowie weitere Betriebssysteme und Python-Versionen bleiben in der Abnahmematrix.

## Verifikation

| Prüfung | Ergebnis |
| --- | --- |
| `.venv/bin/python -m pytest -q` | 167 Tests bestanden unter Python 3.12.3, einschließlich Wheel-/sdist-Test |
| `.venv/bin/python -m ruff check .` | Bestanden |
| `node --check src/memoryforge/static/app.js` | Bestanden |
| `bash -n install.sh` und `bash -n uninstall.sh` | Bestanden |
| ShellCheck | Lokal nicht installiert |

Priorisierung, Abhängigkeiten und Abnahme stehen im [Build-Plan](../BUILD_PLAN.md).
