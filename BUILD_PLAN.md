# Build-Plan

Ausbau nach 0.6.0 — [Projektgedächtnis und selbstlernende Skills](docs/PROJECT_MEMORY_SKILLS.md) und [Abnahme](docs/PROJECT_RELEASE.md). Die folgenden Abschnitte dokumentieren den bisherigen Plan.

Der Plan setzt die Befunde aus dem [Audit](docs/AUDIT.md) und das Zielbild aus [Design.md](Design.md) in prüfbare Arbeitspakete um. MF-01 bis MF-07 sind umgesetzt und lokal abgenommen. MF-06 wurde bereits beim Abgleich von README, CLI-Ausgabe und MCP-Anweisungen behoben.

## 1. Baseline und CI · MF-07

- [x] Linux-CI für Python 3.10 und 3.12 mindestens mit Ruff, pytest sowie Wheel- und sdist-Build einrichten. Weitere unterstützte Python-Versionen nach erfolgreicher Abhängigkeitsauflösung in die Matrix aufnehmen. Installationsskripte mit Bash-Syntaxprüfung und ShellCheck prüfen.
- [x] Browserprüfungen mit synthetischen Daten und isolierter Konfiguration einrichten. Einen Desktop- und Mobile-Stand für Notizbuch, Suche und Einstellungen erfassen. Browserwerkzeuge bleiben Entwicklungsabhängigkeiten.
- [x] Abnahme. Ein frischer Checkout liefert reproduzierbare Prüfergebnisse. Das gepackte Wheel enthält Templates, Browser-Assets und Schriftlizenzen.

## 2. Sicherung und Restore · MF-01, MF-02

Dieses Paket priorisiert Datensicherheit und kann parallel zur CI-Baseline beginnen.

- [x] Backups werden in privaten, getrennten Arbeitsverzeichnissen im Ziel-Dateisystem erstellt. Erst das vollständig geschriebene ZIP ersetzt das Ziel atomar. Bei gleichzeitigen Sicherungen gewinnt der letzte erfolgreiche Austausch.
- [x] Restore zunächst in isolierten Staging-Pfaden prüfen. Konfiguration parsen, den Datenbankzustand und das unterstützte Schema prüfen und Migrationen vorbereiten. Archivformat, bestehende Format-1-Backups und Größenlimits berücksichtigen.
- [x] Gemeinsame Koordination für aktive CLI-, Web- und stdio-Store-Nutzer vor dem Austausch umsetzen. Abbruch und Wiederanlauf so gestalten, dass Konfiguration und Datenbank nach Fehler oder Neustart konsistent zusammenpassen. Vault genau einmal nach erfolgreichem Austausch aktualisieren.
- [x] Abnahme. Roundtrip mit Erinnerungen, Persona und Historie. Unvollständige Archive, Schreibfehler und konkurrierende SQLite-Nutzung lassen das vorige gültige Archiv beziehungsweise den bisherigen lokalen Stand verwendbar. Das Testen erfolgt mit temporären Daten.

## 3. Projektion und Modellwahl · MF-03, MF-04

- [x] Abweichungen zwischen gespeichertem Stand und fehlgeschlagener Vault-Aktualisierung sichtbar machen. Wiederaufbau über einen klaren Reparaturpfad ermöglichen. Fehlerfälle beim Schreiben, Ausblenden und Scope-Löschen mit Regressionstests abdecken.
- [x] Modellkatalog-Anfragen an einen Snapshot aus Provider und Eingaben binden. Beim Wechsel auch dann die vorherige Anfrage entwerten, wenn keine neue gestartet wird. Die UI hält eine manuelle Modelleingabe verfügbar.
- [x] Abnahme. Bei simuliertem Projektionsfehler sind Speicherausgang und Reparaturstatus erkennbar. Verspätete Modellantworten überschreiben weder den aktiven Provider noch seine Auswahl.

## 4. Notebook nach Primer-Prinzipien · MF-05

Die Grundkomponenten können nach der Baseline beginnen. Einstellungen und Statusanzeigen bauen auf den Ergebnissen aus Paket 3 auf.

- [x] Semantische Tokens, Themes, Typografieskala und Fokusstile in `app.css` umsetzen. Gemeinsame Navigation, Eingabefelder, Banner, Buttons und Bestätigungsseiten über vorhandene Templates konsistent gestalten.
- [x] Notizbuch und Dateien auf Scope-Orientierung, lange Namen, Treffer, Leerzustände und Mobilansicht prüfen. Persona und Einstellungen auf verständliche Labels, Fehler und Fortschrittsmeldungen umstellen.
- [x] Globale Zeichenkürzel gemäß Designrichtlinie behandeln und Fokus, Reflow, reduzierte Bewegung sowie Kontrast prüfen. Archivaktionen und Löschbestätigungen mit dem tatsächlichen Datenumfang beschriften.
- [x] Abnahme. Desktop und Mobil, hell und dunkel, Deutsch und Englisch abdecken. Suche, Anlegen, Bearbeiten, Pinning, Persona, Dateien und Downloads per Tastatur und in den vorgesehenen Abläufen ohne JavaScript prüfen. Automatisierte Accessibility-Prüfung um eine manuelle Screenreader-Stichprobe ergänzen.

## 5. Release-Abnahme

- [x] Änderungen über die normalen Einstiegspunkte prüfen. CLI, MCP über stdio und HTTP sowie Notebook verwenden dieselben Testdaten und zeigen die erwarteten Ergebnisse für Global und Projektscope.
- [x] Build aus einem frischen Checkout wiederholen. Installation aus dem Wheel und Restore eines älteren unterstützten Backups in einer isolierten Umgebung prüfen. Bekannte Plattformgrenzen in der Release-Notiz festhalten.
- [x] Screenshots, README-Beispiele und Changelog mit der ausgelieferten Version abgleichen. Abnahmebefunde im Repository festhalten.

## Abnahme am 9. Dezember 2026

| Bereich | Ergebnis |
| --- | --- |
| Linux und Paket | 175 Tests unter Python 3.10 und 3.12. Ruff, ShellCheck, Bash- und JavaScript-Syntax bestanden. Wheel und sdist aus einer sauberen Kopie gebaut und die Assets im installierten Wheel geprüft. |
| Restore | Schreibfehler, ungültige Konfiguration, aktive SQLite-Verbindung und Unterbrechung nach Datenbank-Commit getestet. Format-1-Archiv aus dem Audit-Commit in eine isolierte Installation aus dem Wheel zurückgespielt. Beim wiederholten Smoke-Test behielt der reguläre systemd-Dienst seine Invocation-ID. |
| Notebook | Sieben Chromium-Tests mit 320 und 1280 CSS-Pixeln, hell/dunkel, Deutsch/Englisch, 200 % Textgröße, axe, Formularen ohne JavaScript sowie verzögerter Modellantwort. Die Browserprüfungen verwenden synthetische Daten. |
| Assistive Technik | Orca 46.1 mit Chromium in einem isolierten Display geprüft. Die Sprachausgabe enthielt Suchfeld, Suchbutton, Formularfehler, Löschüberschrift und Abbrechen-Link. |
| Einstiegspunkte | CLI, MCP über stdio und Streamable HTTP sowie das Notebook griffen auf dieselben globalen und projektbezogenen Testdaten zu. |

Der [CI-Workflow](.github/workflows/ci.yml) führt die Tests bei Push auf main, Pull Request, Merge-Gruppe und manuellem Start aus. Die aktuelle Abnahme stammt aus lokalen Linux-Läufen. macOS, Windows, weitere Browser und weitere Screenreader bleiben außerhalb dieser Stichprobe.
