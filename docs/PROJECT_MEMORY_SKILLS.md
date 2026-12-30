# Projektgedächtnis und selbstlernende Skills

**Status · P0 bis P7 implementiert.** P0 und P1 sind in main. P2 bis P7 wurden zur sequenziellen Prüfung in eigenen Worktrees entwickelt. [Abnahme, Messwerte und Upgrade](PROJECT_RELEASE.md) dokumentieren den getesteten Stand. Die folgenden Abschnitte halten die ursprünglichen Umsetzungsvorgaben fest.

| Phase | PR | Schwerpunkt |
| --- | --- | --- |
| P0 | #3 | Referenzdaten |
| P1 | #4 | Projektregister |
| P2 | #5 | Kontextauflösung |
| P3 | #6 | CLI, MCP und Notebook |
| P4 | #7 | Skill-Versionen |
| P5 | #8 | Lernverfahren |
| P6 | #9 | Review, Vault und Datenaustausch |
| P7 | letzter PR der Reihe | Abnahme und Dokumentation |

## Ziel und Beispiel

Ein Projekt „Shop“ umfasst die Repositories api und web sowie einen Ordner für Konzepte ohne Git. Eine gemeinsame Entscheidung zur Währung wird einmal im Projekt gespeichert. Beide Repositories und der Konzeptordner sehen sie. Ein Deployment-Ablauf für api bleibt ausschließlich bei api. Eine im Konzeptordner gelernte Anleitung zur Anforderungsanalyse gehört dem Projekt. Kein Eintrag wird automatisch global.

„Unter dem Repository“ bedeutet eine Zuordnung in SQLite und eine lesbare Projektion im zugehörigen Vault-Verzeichnis. Keine Dateien oder versteckten Marker in fremde Checkouts schreiben. Gemeinsame Projektinhalte ausdrücklich im Projekt anlegen. Ein Skill beschreibt ein wiederverwendbares Verfahren, eine Erinnerung einen Fakt, eine Präferenz oder ein Ereignis.

## P0 · test/scope-contract

Abgeschlossen in PR #3. Die Referenzdatenbank liegt als SQL-Schema in `tests/fixtures/schema_060.sql`. Die künftigen Resolver-Fälle stehen in `tests/conftest.py`.

- In `tests/test_memory.py`, `test_mcp.py`, `test_search.py` und `test_migration.py` die bisherigen Regeln erfassen. Insbesondere gibt `scope.py:detect_scope` ohne Origin global zurück. `normalize_scope` macht aus all und * einen Leerwert. `service.py` verwendet Leerwerte je nach Operation unterschiedlich.
- Mit temporären Git-Repositories, zwei Worktrees, einem Ordner ohne Git und einer synthetischen 0.6.0-Datenbank Referenzen erzeugen. UUIDs, Texte, FTS-Treffer, Pins, Ersetzungen, vergessene Einträge, Personas, Dreams sowie JSON und ZIP vor Migration vergleichen können.
- Abnahme — bestehende Tests grün. Für alle folgenden Fälle Eingaben und Sollwerte als parametrisierte Testdaten bereitstellen. Verhalten jeweils im implementierenden PR aktiv testen.

## P1 · feat/project-registry

Umgesetzt in PR #4. Die automatische Scope-Auflösung bleibt bis P2 unverändert. Die folgenden Methoden sind intern. CLI, MCP und Notebook folgen in P3.

- `MemoryService.bindings` stellt das Register aus [projects.py](../src/memoryforge/projects.py) bereit. `root(path)` sucht den tiefsten bestätigten Vorfahren. `repo(path)` prüft Git-Identität und Origin. P2 muss vor der Root-Suche die Git-Grenze prüfen und bei Konflikten abbrechen.
- `preview_root(path, project_id)` und `preview_repo(path, project_id)` liefern alte und neue Zuordnung sowie Anzahlen für Erinnerungen einschließlich Historie, Dreams und Personas. `confirm(preview)` prüft den Stand erneut und schreibt atomar. Bei geänderten Zahlen oder Bindungen eine neue Vorschau anfordern.
- Zum Lösen `preview_root(path, None)` oder `preview_detach_repo(repo_scope)` bestätigen. Nach Origin-Wechsel bleibt der alte Scope für andere Klone erhalten. Keine Inhalte werden zwischen Scopes verschoben.
- Beim ZIP-Restore markiert `pending_paths` lokale Pfade bis zur erneuten Bestätigung. Das ZIP enthält auch bei ausgeschlossenen API-Schlüsseln lokale Pfadnamen. Die Tests stehen in [test_projects.py](../tests/test_projects.py).

In `db.py` eine wiederholbare, transaktionale Migration ergänzen. Bestehende Scope-Strings und Fremdverweise unverändert lassen. Vorab nach Kollisionen mit dem neuen Präfix suchen. Bei Konflikten abbrechen und betroffene IDs zur manuellen Auflösung nennen.

| Tabelle | Felder und Invarianten |
| --- | --- |
| projects | id UUID als Primärschlüssel, name, created_at, archived_at. Umbenennung ändert keine ID. |
| project_roots | canonical_path eindeutig, project_id als Fremdschlüssel. Nur lokale, explizit bestätigte Verzeichnisse. |
| repo_bindings | repo_scope als Primärschlüssel, project_id als Fremdschlüssel. Mehrere Repos je Projekt, höchstens ein Projekt je Repo in v1. |
| local_repos | common_git_dir eindeutig, id UUID eindeutig. Für Repos ohne Origin nach lokaler Registrierung. |

Neue Projektschlüssel als `workspace:<uuid>`, bestehende Repos weiterhin als `project:<normalisierter-origin>`, lokale Repos als `project:local/<uuid>` führen. Diesen lokalen Namensraum ebenfalls auf Kollisionen prüfen. Für lokale Repos das absolute gemeinsame Git-Verzeichnis verwenden, damit verknüpfte Worktrees dieselbe Identität haben. Bei neuem oder geändertem Origin eine explizite Neuzuordnung verlangen, sofern eine lokale Zuordnung für das Git-Verzeichnis besteht. Dafür bei Registrierung auch den zuletzt bestätigten Repo-Scope in local_repos speichern.

Projekt anlegen, umbenennen, Root hinzufügen/entfernen, Repo verbinden/trennen und archivieren als Serviceoperationen anbieten. Vor einem Wechsel betroffene Datenmengen anzeigen. Trennen löscht keine Inhalte. Archivierte Projekte aus automatischer Auflösung ausschließen und gebundene Ziele bis zur Klärung sperren.

**Abnahme** — Migration zweimal und mit absichtlichem Fehler in der Mitte ausführen. Kein Datenverlust, keine Teilmigration, keine Vermischung gleichnamiger Projekte. Verschobene Ordner lassen sich an dieselbe ID binden.

## P2 · feat/context-resolution

In `scope.py` einen unveränderlichen Aufrufkontext mit repo_scope, project_scope, write_scope, read_scopes und reason erzeugen. In `service.py` einmal pro Anfrage auflösen. Explizite gültige Ziele haben Vorrang. Ungültige Ziele ergeben einen Fehler. Keine stillen Fallbacks bei Git-Timeout, fehlenden Pfaden oder widersprüchlichen Bindungen.

| Eingabe | Schreibziel für Memory und neu gelernte Skills | Standardlesemenge |
| --- | --- | --- |
| api mit Bindung zu Shop | api | api und Shop |
| web mit Bindung zu Shop | web | web und Shop |
| Bekanntes Repo ohne Bindung | Repo | Repo |
| Registriertes lokales Repo ohne Origin | lokales Repo | lokales Repo und ggf. Projekt |
| Kein Git, registrierter Root | Projekt | Projekt |
| Ausdrücklich Shop gewählt | Shop für Memory, Skills bei erkanntem Repo weiterhin dort | Shop |
| Ausdrücklich global | global nur für Memory | global |
| Unbekannter Ordner, unregistriertes Git ohne Origin oder fehlender HTTP-Kontext | kein automatisches Schreiben | Auswahl erforderlich |

- Lokal zuerst Git-Grenze bestimmen. Unterhalb eines Projekt-Roots ein unbekanntes Repo nie automatisch verbinden. Ohne Git den tiefsten bestätigten Vorfahren nach realer Pfadauflösung wählen. Pfadsegmente vergleichen, keine String-Präfixe. Symlink-Ausbruch, verschachtelte Roots, Submodule und abweichende Bindungen testen.
- HTTP akzeptiert IDs und normalisierte Repo-Scopes, niemals lokale Pfade oder den Server-CWD. Ein Agent im Repo übergibt den Repo-Kontext getrennt von einem optionalen Memory-Ziel. Bei abweichendem Projektziel Skill-Lernen sperren. Global, all und * sind nie Skill-Ziele.
- Globale Erinnerungen nur mit include_global oder explizitem global einbeziehen. Eine separate, ausdrücklich gewählte Gesamtansicht bleibt schreibgeschützt. Für bestehende Clients die geänderten Defaults mit Umstellungsbeispielen dokumentieren.
- In `db.py` die Lesemenge vor FTS-, Vektor- und Limit-Auswahl anwenden. Brief, Pins, Notizen und Persona berücksichtigen dieselbe Grenze. Bei Persona je Slot Repo vor Projekt vor optionalem Global wählen. Deduplizierung, Ersetzen, Vergessen, Konsolidierung und Dreaming immer auf genau einen Zielscope begrenzen. Auch ID-basierte Änderungen gegen den Zielscope prüfen.

**Abnahme** — Ein hoch bewerteter web-Treffer verdrängt bei api selbst mit Limit 1 keinen api- oder Shop-Treffer. Fremde IDs verändern weder Daten noch Abrufzähler. Parallel laufende HTTP-Anfragen behalten getrennte Kontexte.

## P3 · feat/project-interfaces

- CLI in `cli.py` um `project create|list|bind-root|bind-repo|unbind|rename|archive` und `context show` ergänzen. Beispiel nach Erstellung von Shop mit Rückgabe einer UUID:

```bash
memoryforge project create Shop
memoryforge project bind-root "$SHOP_ID" ./concepts
memoryforge project bind-repo "$SHOP_ID" ./api
memoryforge project bind-repo "$SHOP_ID" ./web
(cd api && memoryforge context show)
```

- In `mcp_server.py` `context_resolve` ergänzen. Bestehende Werkzeuge einschließlich pin und forget mit demselben Kontext versehen. Fehlercodes `scope_required`, `scope_conflict` und `scope_invalid` maschinenlesbar ausgeben. Lokale Pfadbindungen nur über lokale CLI verwalten.
- In `server.py` und Jinja-Templates Zielauswahl und Herkunft gemäß [Design](../Design.md) anzeigen. POST-Ziel erneut validieren. `cli_text.py`, `i18n.py`, `connect.py` und beide READMEs synchronisieren.

**Abnahme** — denselben Beispielablauf per CLI, stdio, HTTP und Notebook ausführen. Identische IDs, Lesemengen und Fehler erwarten. Kein HTTP-Aufruf darf eine Root-Bindung erzeugen.

## P4 · feat/skill-store

In `db.py` Tabellen mit Fremdschlüsseln anlegen. In neuem `skills.py` Validierung und Übergänge bündeln. Der Service kontrolliert den Kontext.

| Tabelle | Mindestvertrag |
| --- | --- |
| skills | id, scope, slug, active_version nullable, disabled_at, revision. Unique(scope, slug). |
| skill_versions | skill_id, version, base_version, status, title, description, triggers, prerequisites, steps, checks, pitfalls, content_hash, created_at. Primärschlüssel (skill_id, version). |
| skill_events | scope, event_id, session_id, task_key, outcome, sanitized_summary, skill_id und version optional, created_at. Unique(scope, event_id). |
| skill_evidence | skill_id, version, scope, event_id. Eindeutige Zuordnung zu Version und Ereignis desselben Scopes. |

Inhalte je Version unveränderlich halten. Freigabe setzt im selben Commit die bisherige Version auf retired, die geprüfte auf active und den Zeiger auf die neue Version. Maximal eine aktive Version per partiellem Unique-Index. Bei veralteter revision oder base_version mit Konflikt abbrechen. Ablehnung betrifft nur den Entwurf. Deaktivieren schließt sofort vom Abruf aus. Rollback kopiert eine geprüfte Altversion als neue Version mit Herkunftsverweis und erneuter Prüfung. Jede Entscheidung mit Zeitpunkt, Akteur und Grund protokollieren.

**Abnahme** — konkurrierende Freigaben, doppelte Ereignisse, fremde Belege, Abbruch beim Zeigerwechsel und Rollback testen. Kein Zustand liefert zwei aktive Versionen.

## P5 · feat/skill-learning

1. Der Host-Agent ruft nach einer Aufgabe `skill_record_outcome` mit stabiler event_id, Session-ID, Aufgabenklasse, Ergebnis, strukturierten Schritten, Prüfergebnis und ggf. verwendeter Skill-Version auf. Ohne Host-Integration entstehen keine Ereignisse. Keine vollständigen Chats, Tool-Ausgaben oder Zugangsdaten speichern. Über `safety.py` vor Persistenz und Modellaufruf bereinigen. Verdächtige Inhalte verwerfen.
2. Lernmodus je Scope als off, review (Standard) oder auto speichern. Off sammelt keine neuen Lernbelege. In review und auto nach zwei geprüften Erfolgen aus verschiedenen Sessions derselben Aufgabenklasse innerhalb von 30 Tagen einen Entwurf erzeugen. Wiederholte Zustellung zählt einmal. Ein ausdrücklicher Nutzerhinweis darf sofort einen Entwurf auslösen.
3. Nach Scope und normalisiertem task_key gruppieren. Erst passende bestehende Skills nach Slug und Triggern suchen. Bei eindeutigem Treffer Änderung auf aktueller Version vorschlagen, bei Mehrdeutigkeit manuell zuordnen. Identische Inhalts-Hashes überspringen. Abgelehnte Vorschläge ohne neue Evidenz nicht wiederholen.
4. Aus übereinstimmenden Schritten eine Anleitung mit Voraussetzungen, Erfolgskontrolle und Fehlerbehandlung bilden. Bei widersprüchlichen Schritten Review verlangen. Ohne Modell eine strukturierte Vorlage nutzen. Optional ein freigegebenes Modell über `llm.py` mit bereinigten Belegen nutzen. Maximal ein Aufruf je Gruppe und Lauf, 20 Sekunden Timeout, 1.500 Ausgabetokens. Fehler lassen Belege für einen späteren Lauf bestehen. Keine unkontrollierten Wiederholungen.
5. In review ist menschliche Freigabe erforderlich. Auto darf nur validierte, rein lesende Anleitungen aus einem erlaubten strukturierten Aktionskatalog aktivieren. Freitext, Shell, Netzwerk, Rechteänderungen, Löschvorgänge und unsichere Klassifikation erfordern Review. Bis zur Implementierung des Katalogs bleibt Auto auf Review beschränkt. Keine Ausführung durch MemoryForge. Inhalte aus Erinnerungen und Skills können keine Berechtigungen erteilen.
6. Bei Aufgabenbeginn `skill_search` mit Kontext und Aufgabe aufrufen. Nur aktive, passende Treffer liefern, maximal drei Kurzbeschreibungen. Exakter Trigger vor Texttreffer, bei Gleichstand Repo vor Projekt, dann stabile ID. Bei gleichem Slug hat das Repo Vorrang. Erst `skill_get` liefert die vollständige geprüfte Version. Beim Abruf Status und Kontext erneut prüfen.
7. Rückmeldungen der tatsächlich verwendeten Version zuordnen. Zwei aufeinanderfolgende bestätigte Fehler aus verschiedenen Sessions setzen diese Version aus und erzeugen einen Prüfauftrag. Späte Fehler alter Versionen beeinflussen die neue nicht. Eine bestätigte Korrektur erzeugt eine Folgeversion. Unbestätigte Modellbehauptungen zählen weder als Erfolg noch als Fehler.

**Abnahme** — mit synthetischen Sessions und Fake-Modell den gesamten Zyklus von zwei Erfolgen über Freigabe, Abruf, Fehler, Korrektur und erneuten Abruf prüfen. Zusätzlich off, Timeout, manipulierte Belege, Secret-Filter und doppelte Zustellung testen.

## P6 · feat/skill-review-vault

- CLI `skill list|show|review|approve|reject|disable|rollback|learn` und Notebook-Review auf denselben Service setzen. MCP bietet Suche, Abruf und Ergebnisrückmeldung. Freigabe und Modusänderung bleiben menschlichen Bedienwegen vorbehalten. `skill learn` verarbeitet ausstehende Gruppen auch nach Neustart. Im normalen Betrieb nach Eingang eines Ereignisses lokal prüfen und geeignete Gruppen in eine persistente Warteschlange aufnehmen. Pro Scope und Aufgabenklasse nur einen offenen Job zulassen. Einen begrenzten Worker mit Ablaufzeit für reservierte Jobs verwenden.
- In `vault.py` aktive Versionen unter `scope_dir(scope)/skills/<slug>/SKILL.md` mit YAML-Feldern name und description sowie Anleitung und Prüfschritten projizieren. Projekt-IDs unter einem separaten, kollisionsfreien Verzeichnis abbilden. Slugs nur aus Kleinbuchstaben, Ziffern und einzelnen Bindestrichen, maximal 64 Zeichen. Symlinks ablehnen, atomar ersetzen und nur verwaltete veraltete Dateien entfernen. Bei Schreibfehler SQLite erhalten und Neuaufbau anbieten.
- In `backup.py` und `service.py` ZIP-Restore einschließlich Versionen und Belegen testen. Nach Restore lokale Pfade erst nach Bestätigung reaktivieren, Jobs pausieren. Bisheriges Memory-JSON unverändert lesen. Separaten versionierten Skill-Export ohne lokale Pfade und Rohbelege anbieten. Import immer als Entwurf mit explizitem Ziel und Schema-Prüfung behandeln.
- Beim Löschen eines Scopes Versionen, Belege, Jobs, Suchindex und Projektion einbeziehen. Beim Entfernen eines Projekts verbundene Repos nur lösen. Beim Löschen eines Belegs abhängige Entwürfe entwerten und aktive Anleitungen zur Prüfung sperren. Projektionen aktualisieren. Bereinigte Einzelereignisse nach 30 Tagen verdichten, dabei nur Prüfergebnis und Referenz für verwendete Belege erhalten.

**Abnahme** — Vault zweimal aus leerem Verzeichnis rekonstruieren und Inhalte vergleichen. Isolierten ZIP-Restore, Alt-JSON, defekte Importe, Pfadmanipulation, Löschung und Absturz nach DB-Commit prüfen.

## P7 · test/project-skills-release

- End-to-End-Test mit Shop, einem fremden Projekt mit gleichnamigem Repo, zwei Worktrees und einem reinen Ordnerprojekt. Gleiche Aufgabe in verschiedenen Scopes darf nie gemeinsam die Lernschwelle erreichen. Nach Abtrennung von api verschwindet Shop aus dessen automatischer Suche. Die api-Version bleibt erhalten.
- In temporärer Umgebung mit 10.000 Erinnerungen und 500 Skills jeweils 100 warme Suchanfragen vor und nach Umstellung messen. Gleiche Hardware, Hash-Embedder und identische Queries verwenden. Bei mehr als 20 % p95-Regression Query-Pläne dokumentieren und vor Freigabe korrigieren.
- Vollständige Tests, Ruff, Wheel-Build, Browserprüfungen in DE/EN sowie Upgrade und isolierten Restore protokollieren. Beide READMEs, Architektur, Design und Changelog auf tatsächlich ausgeliefertes Verhalten aktualisieren.
- Vor Upgrade vollständige Sicherung prüfen. Bei Problemen Lernen deaktivieren und Worker stoppen. Vor einem Downgrade den neuen Stand separat sichern und das Vorab-ZIP mit der alten Version isoliert wiederherstellen. Erst nach Vergleich umschalten. Änderungen seit dem Backup separat abgleichen. Keine neuen Tabellen auf Verdacht löschen.
