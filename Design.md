# MemoryForge Design

Diese Richtlinie beschreibt das Zielbild für das lokale Notizbuch. Die Umsetzung und ihre Abnahme stehen im [Build-Plan](BUILD_PLAN.md).

## Oberfläche und Orientierung

MemoryForge verwendet GitHubs Primer als Referenz für semantische Tokens, Aktionshierarchie, Navigation und zugängliche Zustände. Die Oberfläche behält das MemoryForge-Logo, den warmen orangefarbenen Akzent und die lokal ausgelieferten Schriften Source Sans 3 und Fraunces. Jinja rendert die Seiten, CSS definiert das System und JavaScript ergänzt einzelne Interaktionen. [Primer Foundations](https://primer.style/product/getting-started/foundations/) · [Primer Color Considerations](https://primer.style/accessibility/design-guidance/color-considerations/)

| Ansicht | Primärer Ablauf | Zustände |
| --- | --- | --- |
| Notizbuch | Scope wählen, suchen, Erinnerungen erfassen und bearbeiten | Erstnutzung, leerer Scope, keine Treffer, Treffer, gespeichert, Eingabefehler |
| Persona | Globale oder projektbezogene Identität und Stimme ansehen und speichern | Geerbt, projektspezifisch, leer, gespeichert, Fehler |
| Dateien | Scope, Datei und Markdown-Vorschau auswählen | Kein Inhalt, Vorschau, Lesefehler |
| Einstellungen | Sprache und Modell konfigurieren, Verbindung prüfen, Daten exportieren | Lädt, keine Modelle, Fehler mit Wiederholung, gespeichert, Download |
| Bestätigung | Ziel und Auswirkung prüfen, abbrechen oder bestätigen | Einzelne Erinnerung ausblenden, Projekt löschen, Global zurücksetzen |

Die Desktop-Navigation gruppiert Alle, Global und Projekte. Persona, Dateien und Einstellungen bilden einen eigenen Navigationsbereich. Der aktive Scope ist im Seitenkopf lesbar. Auf schmalen Ansichten bleibt er über eine kompakte Navigation erreichbar. Lange Scope-Namen umbrechen im Inhalt. Suchergebnisse stehen vor dem Eingabeformular, während eine Suche aktiv ist. Dauerhafte Erinnerungen und Tagesnotizen erhalten verständliche Textlabels.

## Gestaltungssystem

| Bereich | Vorgabe |
| --- | --- |
| Farben | Semantische CSS-Variablen für Canvas, Oberfläche, Rand, Standardtext, Sekundärtext, Akzent, Fokus, Erfolg und Gefahr. Zustände zusätzlich mit Text oder Symbol kenntlich machen. |
| Themen | Dunkles und helles Farbschema mit denselben Token-Rollen. Standard ist die Systemeinstellung über `prefers-color-scheme`. Formulare und Browser-Controls übernehmen das passende `color-scheme`. |
| Typografie | Source Sans 3 für UI und Inhalte, Fraunces für Seitentitel, System-Monospace für Pfade und technische Werte. Grundtext 16 CSS-Pixel mit etwa 1,5 Zeilenhöhe. Relative Einheiten für Schriftgrößen. |
| Abstände | Raster mit 4, 8, 12, 16, 24 und 32 CSS-Pixeln. Schwerpunkt auf lesbaren Abständen zwischen Formularfeldern, Listenzeilen und Abschnitten. |
| Aktionen | Eine hervorgehobene Aktion pro Aufgabenbereich. Sekundäre Aktionen erhalten einen ruhigeren Stil. Destruktive Bestätigungen benennen Ziel und Auswirkung. |
| Formulare | Sichtbare Labels, Hinweise und feldbezogene Fehler. Fehler über `aria-describedby` zuordnen und Eingaben bei Validierungsfehlern erhalten. Zugangsdaten bei Rückmeldungen auslassen. |
| Feedback | Für dynamische Statusänderungen eine bestehende Live-Region aktualisieren. Nach dem Öffnen einer Bestätigung den Fokus sinnvoll setzen. Beim Abbrechen zum Auslöser zurückführen, soweit der Seitenablauf es zulässt. |
| Bewegung | Kurze, optionale Übergänge. `prefers-reduced-motion` und `forced-colors` berücksichtigen. |

Suche, Navigation, CRUD, Persona-Speichern sowie Downloads bleiben als Links und HTML-Formulare verwendbar. JavaScript verbessert Modellauswahl und Statusmeldungen. Beim Modellwechsel gehören Provider, URL, Auswahl und Rückmeldung stets zur gleichen Anfrage. Modellendpunkte bleiben serverseitig angebunden. Statische Ressourcen bleiben lokal, passend zur bestehenden Content Security Policy.

## Barrierefreiheit und Abnahme

Ziel ist WCAG 2.2 AA. Für normalen Text gelten mindestens 4,5:1 Kontrast, für großen Text mindestens 3:1. Relevante visuelle Grenzen von Bedienelementen und Zustandsindikatoren erreichen mindestens 3:1 gemäß dem jeweiligen Kriterium. Aktionsflächen sollen im Notizbuch 44 × 44 CSS-Pixel erreichen. Für kleinere Ziele gelten die Anforderungen und Ausnahmen von WCAG 2.5.8. [WCAG 2.2](https://www.w3.org/TR/WCAG22/)

- Tastaturreihenfolge folgt der Seite. Skip-Link, sichtbare Fokusringe, eindeutig benannte Bedienelemente und `aria-current` unterstützen die Orientierung. Fixierte Navigation lässt den Fokus sichtbar.
- Zeichenbasierte Kürzel sind auf den fokussierten Bereich begrenzt oder können deaktiviert beziehungsweise umbelegt werden. Alle Aktionen sind regulär per Tastatur erreichbar.
- Bei 320 CSS-Pixel Breite, 200 % Textvergrößerung und 400 % Browserzoom bleiben Inhalt und Aktionen erreichbar. Unvermeidbar zweidimensionale Inhalte wie breite Codeblöcke scrollen innerhalb ihres Containers.
- Deutsch und Englisch abdecken, einschließlich langer Projektnamen, leerer Zustände, Fehlertexte und Statusmeldungen.
- Primäre Abläufe im hellen und dunklen Thema mit Tastatur testen. Zusätzlich automatisierte Accessibility-Prüfung und einen manuellen Screenreader-Durchlauf für Suche, Formularfehler und Löschbestätigungen einplanen.

## Datenauswirkungen im UI

Einzelnes Vergessen blendet einen Eintrag aus. Projekt entfernen und Global zurücksetzen betreffen jeweils den ausdrücklich benannten Scope und seine Daten. JSON-Export und vollständiges ZIP erhalten getrennte Beschreibungen. Ein ZIP ohne Konfigurationsschlüssel enthält weiterhin die Datenbank. Die Oberfläche stellt den Download mit API-Schlüssel als bewusste Auswahl dar.

## Geplant · Projektkontext und Skills

- Zeige über Suche und Schreibformular den wirksamen Kontext als Text, etwa „Shop → api“ oder „Shop · ohne Git“. Bei Namensgleichheit ergänze Host und Besitzer oder eine kurze Projekt-ID. „Global“ bleibt eine eigene, bewusst wählbare Option.
- Zeige beim Wechsel die eingeschlossenen Quellen an. Markiere jeden Treffer mit seinem Ursprung. Verwirf bei einem Wechsel keine Entwürfe. Binde den Entwurf an das ursprüngliche Ziel und lasse eine Übertragung ausdrücklich bestätigen.
- Bei unklarem Ziel bleibt Speichern gesperrt. Biete „Projekt auswählen“ und „Ordner zuordnen“ an. Ein leeres Projekt zeigt den nächsten möglichen Schritt. Ein Ladefehler erhält eine eigene Meldung.
- Die Skill-Liste zeigt Auslöser, Status und Version. Die Detailseite zeigt bereinigte Belege, Schritte, Prüfkriterien und Änderungen zur aktiven Version. Freigeben, Ablehnen, Deaktivieren und Wiederherstellen sind getrennte Formularaktionen. Eine veraltete Version verlangt erneutes Prüfen.
- Prüfe den Ablauf ohne JavaScript in beiden Sprachen mit Tastatur und schmalem Viewport. Nach Ablehnung bleibt der Fokus in der Liste, nach Konflikten am Fehlerhinweis. Status ist auch ohne Farbe eindeutig.
