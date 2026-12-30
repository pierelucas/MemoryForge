# Projektgedächtnis und Skills · Abnahme

Stand 30. Dezember 2026. Diese Änderungen sind für die nächste Version vorgesehen. Die Paketversion bleibt bis zum Release unverändert.

## Reihenfolge

P0 und P1 sind bereits in main. P2 bis P7 wurden als aufeinander aufbauende Pull Requests vorbereitet. In dieser Reihenfolge jeweils den Head prüfen, als Merge-Commit übernehmen und vor dem nächsten Merge dessen Zielbranch auf main prüfen oder umstellen. Den vorherigen Branch bis zum Umstellen beibehalten. Nach einem Basiswechsel die neue CI-Ausführung prüfen.

## Upgrade und Wiederherstellung

1. Vor dem ersten Start der neuen Version das bisherige Programm mit `memoryforge backup -o before-projects.zip` sichern. Das ZIP enthält Datenbank, lokale Pfade und standardmäßig Konfigurationsschlüssel. Geschützt und außerhalb des Repositories aufbewahren. Vorab mit der bisherigen Version in einem isolierten Benutzerprofil wiederherstellen und prüfen.
2. Offene stdio-Clients schließen, den lokalen Dienst stoppen und erst dann aktualisieren. Die Migration behält bestehende Repo-Schlüssel bei. Bei reservierten Schlüsseln unter `workspace:` oder `project:local/` nennt sie Tabelle und Zeilen-ID. Mit der alten Version die betroffenen Daten prüfen und eindeutig zuordnen. Keine Tabellen löschen.
3. `memoryforge doctor --check` und `memoryforge context show` im vorgesehenen Projekt ausführen. HTTP-Clients auf explizite Scopes umstellen. Globale Treffer ausdrücklich anfordern. Neue Ordner und Repos über die lokale CLI bestätigen. Erst danach Agenten wieder starten.
4. Zum Rückweg in den betroffenen Scopes `memoryforge skill mode off` verwenden. Das entfernt offene Lernaufträge. Vorher den neuen Stand separat sichern, falls Aufträge erhalten bleiben sollen. Clients und Dienst stoppen. Mit der alten Version das Vorab-ZIP in einer isolierten Installation wiederherstellen. IDs, Texte, Pins und Suchtreffer vergleichen. Neuere Änderungen separat abgleichen, erst dann umschalten.
5. Beim Restore eines neuen ZIPs sind lokale Pfade erneut zu bestätigen. Pausierte Aufträge je gewünschtem Scope mit `memoryforge skill learn --resume` fortsetzen. `memoryforge vault` ersetzt das generierte Verzeichnis vollständig. Fremde Dateien vorher sichern.

## Abnahme auf synthetischen Daten

Lokal bestanden 236 pytest-Tests und neun Chromium-Tests mit axe. Ruff, Bash-Syntax, Wheel- und sdist-Build waren erfolgreich.

- [Projektablauf](../tests/test_project_release.py) prüft zwei Worktrees, ein zweites Repo, ein gleichnamiges Repository in einem fremden Projekt, einen registrierten Unterlagenordner und ein eigenständiges Ordnerprojekt. Eine Trennung entzieht gemeinsamen Kontext und erhält lokale Skills. Ein zuvor aufgelöster Skill-Kontext wird nach dem Wechsel abgelehnt.
- [Migration](../tests/test_migration.py) vergleicht den 0.6.0-Datenbestand vor und nach zwei Öffnungen, einschließlich FTS, JSON und ZIP. Zusätzlich wird ein synthetisches Format-1-Archiv mit dem alten Schema isoliert wiederhergestellt.
- [Skill-Tests](../tests/test_skill_interfaces.py) prüfen Freigabe, Versionskonflikt, Entwurfsimport, Wiederaufbau, deaktivierte Pfade und Löschung. Die Modelltests verwenden lokale Testantworten. Es wurde kein echter Modellanbieter angesprochen.
- [Browser](../browser_tests/test_notebook.py) prüft Chromium in Deutsch und Englisch, 320 und 1280 CSS-Pixel, Hell- und Dunkelmodus, 200 % Textgröße, axe sowie native Freigabeformulare ohne JavaScript. Keine Aussage über andere Browser oder Betriebssysteme.

## Laufzeitmessung

`python scripts/benchmark_project_search.py /pfad/zum/p1-checkout` aus der Entwicklungsumgebung des Kandidaten ausführen. Nur einen vertrauenswürdigen Vergleichscheckout verwenden. Gemessen wurde unter Linux mit Python 3.14.8 und dem Hash-Embedder gegen P1 (`a813d57`). Beide Prozesse nutzen dieselbe temporäre SQLite-Datenbank mit 10.000 Erinnerungen in zehn Repositories, davon 1.000 im Suchbereich, und 500 aktiven Skills. Zehn Aufwärmabfragen gehen jeweils 100 identischen Suchanfragen voraus. Angegeben ist der 95. aufsteigende Messwert in Millisekunden. P1 besitzt keine Skill-Suche.

| Lauf | P1 Memory | Kandidat Memory | Differenz | Kandidat Skill |
| --- | ---: | ---: | ---: | ---: |
| Vor Optimierung | 20,11 | 24,95 | +24,1 % | 3,07 |
| Mit Scope-Index und optimiertem Skalarprodukt | 19,42 | 12,75 | −34,3 % | 2,90 |
| Abschließende Wiederholung | 22,53 | 24,35 | +8,1 % | 4,06 |

Der erste Lauf überschritt die Grenze von +20 %. SQLite suchte mit `idx_memories_active` nach `forgotten` und `superseded_by` über alle Scopes. Die Vektorsuche verwendet jetzt den partiellen Index `idx_live_scope` mit `scope=?` für aktive Zeilen. Die Volltextsuche nutzt weiterhin FTS5, Zeilen-ID und eine temporäre Sortierung. Ab Python 3.12 berechnet `math.sumprod` die Skalarprodukte. Beide anschließenden Läufe lagen unter der Regressionsgrenze. Die Streuung erlaubt keine Zusage einer bestimmten Beschleunigung.

## Betriebsgrenzen

Der Host muss Ereignisse nach unabhängiger Prüfung melden. MemoryForge kann die Behauptung eines Clients über den Erfolg eines externen Vorgangs nicht selbst prüfen. Ein Scope dient der Organisation innerhalb einer lokalen Installation. Er ersetzt keine Authentifizierung. Der Dienst führt keine Skill-Schritte aus. Automatische Aktivierung ist auf den exakten Katalogeintrag `review-status` beschränkt. Aufträge laufen beim Melden oder über die CLI, ohne zusätzlichen Hintergrunddienst. Die Bereinigung alter Belege erfolgt beim Melden und bei Lernläufen.
