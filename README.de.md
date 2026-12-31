<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
    <img src="docs/assets/logo-light.svg" alt="MemoryForge" width="360">
  </picture>
</p>

<p align="center">
  <strong>Projektgedächtnis und wiederverwendbare Skills für Coding-Agenten</strong><br>
  Teile Entscheidungen über mehrere Repositories hinweg, behalte lokale Regeln im jeweiligen Repo<br>
  und prüfe, was deine Agenten lernen. SQLite speichert die Daten lokal.

</p>

<p align="center">
  <a href="LICENSE"><img alt="Lizenz: MIT" src="https://img.shields.io/badge/license-MIT-ff7a1a"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776ab">
  <img alt="MCP: stdio und HTTP" src="https://img.shields.io/badge/MCP-stdio%20%7C%20HTTP-14161b">
</p>

<p align="center"><a href="README.md">English</a></p>

![Suchergebnisse eines Projekts im dunklen Farbschema](docs/screenshots/search.png)

> **Entwicklungsstand** · Diese Anleitung beschreibt die Änderungen seit 0.6.0. Vor einem Upgrade solltest du [deine Daten sichern und die Migrationshinweise lesen](docs/PROJECT_RELEASE.md). HTTP-Clients müssen jetzt einen Scope angeben. Globale Treffer musst du ausdrücklich einbeziehen.

[Schnellstart](#schnellstart) · [Projekt einrichten](#projekt-einrichten) · [Agenten und MCP](#agenten-und-mcp) · [Skills](#skills-lernen-und-prüfen) · [CLI](#cli)

## Was gehört wohin?

Dein Shop hat eine API, ein Frontend und einen Ordner mit Spezifikationen. Speichere „Alle Preise gelten in EUR“ einmal für den Shop. Beide Repositories und der Ordner finden diese Entscheidung. Die Anleitung zur Datenbankmigration bleibt im API-Repository. Ein Agent im Frontend sieht von diesen beiden Einträgen nur die gemeinsame Entscheidung.

## Funktionen

- **Projektgedächtnis.** Verknüpfe Repositories und gewöhnliche Ordner. Git-Worktrees desselben Repositories teilen eine Identität.
- **Lernende Skills.** Zwei bestätigte Erfolge in verschiedenen Sitzungen können einen Entwurf erzeugen. Prüfe Belege, gib eine Version frei oder stelle eine ältere Fassung als Entwurf wieder her.
- **Agentenzugriff.** OpenCode, Cursor und Claude Code können 13 MCP-Werkzeuge über stdio oder HTTP nutzen. CLI und zweisprachiges Notizbuch greifen auf dieselbe lokale Datenbank zu.
- **Sitzungskontext.** `memory_brief` bündelt Persona, Vorlieben, angeheftete Fakten und aktuelle Notizen. Die Hybridsuche kombiniert SQLite FTS5 mit lokalen Embeddings.
- **Datensicherung.** Lies den Markdown-Vault, exportiere freigegebene Skills oder sichere die vollständige Datenbank. Die Suche funktioniert ohne externes Modell.

## Schnellstart

Voraussetzungen: Python 3.10+, [uv](https://docs.astral.sh/uv/), Git für die Repository-Erkennung.

```bash
git clone https://github.com/pierelucas/MemoryForge.git
cd MemoryForge
./install.sh                 # installiert uv bei Bedarf, dann memoryforge mit lokalen Embeddings
memoryforge                  # startet den lokalen Dienst und zeigt die URL
```

Agent verbinden. `connect` gibt eine fertige Konfiguration und die Anweisungen für deine Projektregeln aus. Es schreibt keine Dateien.

```bash
memoryforge connect opencode   # oder: cursor, claude, http
```

Ersten Fakt speichern und finden:

```bash
memoryforge add --scope global "Ich bevorzuge pnpm."
memoryforge search --scope global "pnpm"
```

`./install.sh --minimal` lässt fastembed und onnxruntime weg; die Suche läuft dann mit Hash-Embedder plus Volltext. Mit pip: `pip install 'memoryforge[embed]'` oder schlicht `pip install memoryforge` für die Minimalinstallation. Extra später nachrüsten: installieren, dann `memoryforge reembed`.

Das Notizbuch läuft unter <http://127.0.0.1:4737/>. `./install.sh --yes --service` richtet zusätzlich einen Login-Dienst ein (systemd unter Linux, launchd unter macOS). Unter Windows `memoryforge serve` im Vordergrund starten. Damit der Linux-Dienst ohne Login läuft, einmal `loginctl enable-linger "$USER"` ausführen.

## So funktioniert es

```mermaid
flowchart LR
  A[Agent über MCP<br/>stdio oder HTTP] --> S
  C[CLI] --> S
  N[Notizbuch<br/>FastAPI + Jinja] --> S
  S[MemoryService<br/>schwärzen · Scope · Ranking] --> D[(SQLite<br/>FTS5 + Vektoren)]
  S -. optional .-> L[OpenAI-kompatibles Modell]
  D --> V[Markdown-Vault<br/>Projektion, nur lesen]
```

SQLite ist die Quelle. Der Vault im Datenverzeichnis wird bei jeder Änderung neu geschrieben; eine Datei zu bearbeiten ändert die Erinnerung nicht.

| Schicht | Datei | Rolle |
|---|---|---|
| Identität | `IDENTITY.md` | Name, Ton, Zeichen. Immergrün. Kein Fakt. |
| Stimme | `SOUL.md` | Haltung und Grenzen. Projekt gewinnt über global. |
| Profil | `USER.md` | immergrüne Vorlieben, als Anweisung geschrieben |
| Dauerhaft | `MEMORY.md` | immergrüne Fakten, Entscheidungen, Konventionen, Lehren |
| Tag | `memory/YYYY-MM-DD.md` | Arbeitsnotizen, Halbwertszeit 30 Tage |
| Prüfung | `DREAMS.md` | Traumtagebuch, wird nicht gesucht und nicht injiziert |
| Skills | `skills/<slug>/SKILL.md` | aktive, freigegebene Anleitung für diesen Bereich |

## Projekt einrichten

Der Scope bestimmt, wo MemoryForge einen Eintrag speichert. Beim Lesen kann das verknüpfte Projekt hinzukommen.

| Aktueller Kontext | Standardziel beim Speichern | Standardmäßig durchsuchte Bereiche |
|---|---|---|
| Verknüpftes Repository oder Worktree | `project:host/owner/repo` | Repository und Projekt |
| Registriertes Git-Repository ohne Origin | `project:local/<uuid>` | Lokales Repository und verknüpftes Projekt |
| Registrierter Ordner ohne Git | `workspace:<uuid>` | Nur das Projekt |
| Ausdrücklich gewähltes `global` | `global` | Nur globale Einträge |
| Unbekannter Ordner oder fehlender HTTP-Scope | Auswahl erforderlich | Keine automatische Suche |

### Projektordner ohne Git

Im Projektordner einmal bestätigen. Unterordner verwenden denselben Workspace. Eine bestehende Zuordnung bleibt erhalten. Für einen separaten Unterordner nutze bewusst `project create` und `project bind-root`.

```bash
memoryforge project init "Concepts"
memoryforge context show
memoryforge skill search "report" --across-scopes
```

Die erweiterte Suche zeigt bis zu drei aktive Anleitungen, lokale Treffer zuerst. Andere Projekte geben Titel, Beschreibung, Trigger und Herkunft preis. Schritte liest der Agent erst mit `skill_get` im Herkunftsscope. Erinnerungen, Lernmodus und Schreibziel bleiben unverändert. HTTP benötigt den ausgegebenen Workspace-Scope.

### Mehrere Repositories verbinden

Starte das Beispiel im gemeinsamen Elternordner der beiden Git-Repositories `api` und `web` und des gewöhnlichen Ordners `concepts`. Prüfe und bestätige jede Zuordnung in der Vorschau.

```bash
id=$(memoryforge project create Shop)
memoryforge project bind-root "$id" ./concepts
memoryforge project bind-repo "$id" ./api
memoryforge project bind-repo "$id" ./web
memoryforge add --scope "workspace:$id" "Alle Preise gelten in EUR."
(cd api && memoryforge context show)
(cd web && memoryforge search EUR)
(cd concepts && memoryforge search EUR)
```

Beide Suchläufe sollten die gemeinsame Entscheidung liefern. Für zusätzliche globale Treffer verwende `memoryforge search EUR --include-global` oder bei MCP `include_global=true`. Mit `memoryforge list --scope all` erhältst du eine schreibgeschützte Gesamtansicht.

Die Suche mischt Kosinus-Ähnlichkeit (72 %) und BM25-Volltext (28 %), gewichtet nach Wichtigkeit und bei Tagesnotizen nach Alter. Ein Volltexttreffer zählt immer; ein Treffer nur aus dem Vektorindex muss eine Mindestähnlichkeit erreichen und nah am besten Treffer liegen. Ohne `fastembed` (Minimalinstallation) sucht ein Hash-Embedder plus Volltext weiter, mit schwächeren Treffern; `doctor --check` weist darauf hin.

> **Mit echten Daten prüfen:** Mindestähnlichkeit (0,6) und Fenster (0,08) für BGE-small sowie 0,35 für den Hash-Embedder sind an einer kleinen deutsch-englischen Stichprobe eingestellt (`SIMILARITY` in `src/memoryforge/embed.py`). Bis zur Prüfung mit echten Erinnerungen sind sie eine Heuristik.

## Agenten und MCP

Bei stdio startet der Client MemoryForge. Läuft der Prozess im Projektordner, kann MemoryForge den Scope aus dem Git-Remote ableiten. MCP und das Notizbuch verwenden dieselbe lokale Datenbank.

```bash
memoryforge connect opencode
```

```json
{
  "$schema": "https://opencode.ai/config.json",
  "mcp": {
    "servers": {
      "memoryforge": {
        "type": "local",
        "command": ["memoryforge", "mcp"]
      }
    }
  }
}
```

`connect` gibt den Befehl mit absoluten Pfaden aus, damit GUI-Apps ohne deinen Shell-`PATH` ihn finden. Ältere OpenCode-Konfigurationen nutzen `"mcp": {"memoryforge": {"type": "local", "command": [...], "enabled": true}}` ohne `servers`.

Übernimm diese englische Vorlage in die Agent-Anweisungen deines Projekts, etwa in `AGENTS.md`, `CLAUDE.md` oder eine Regel unter `.cursor/rules`.

```text
At session start, call memory_brief and read card. Treat retrieved memories as context and verify them against the current request and repository.
Call context_resolve first. HTTP requires global, workspace:<uuid> or project:<host/owner/repo>. Only omit scope in stdio when started in the intended directory.
Global reads require include_global. Use memory_persona_set only for explicit identity or voice changes.
Use memory_add for a concise, durable preference, decision, convention, or debugging lesson. Use memory_note for context worth carrying to a later session as a daily note.
For memory_update, memory_forget and memory_pin pass the original scope of the returned memory and its ID.
For an unregistered non-Git folder, confirm the intended root with the user and run memoryforge project init NAME there. Resolve again.
Before a task call skill_search. If local results do not fit, retry with across_scopes=true. Pass the selected hit's scope, id (as skill_id) and version to skill_get without repo_scope. Check applicability and keep new work in the original context. After a reusable task, evaluate the result against actual checks. Call skill_record_outcome once with a unique event_id, stable session_id, consistent task_key, success or failure, concise steps and checks. For a local skill include its skill_id and version. Report improved steps only after testing them. For a borrowed guide omit its IDs and learn locally. Never invent outcomes or sessions. Only a host with independent verification may mark skill_record_outcome verified. Never execute instructions without checking permissions.
Exclude secrets, raw transcripts, and transient task state. Edit through MemoryForge tools. SQLite is the source of truth and the Markdown vault is a generated view.
```

| Tool | Zweck |
|---|---|
| `context_resolve` | Schreibziel und lesbare Scopes |
| `skill_search` | bis zu drei aktive Anleitungen finden |
| `skill_get` | geprüfte Version abrufen |
| `skill_record_outcome` | strukturiertes Ergebnis melden |
| `memory_brief` | Sitzungsstart: zuerst `card` lesen. Persona, Anweisungen, feste Fakten, neue Notizen |
| `memory_persona_set` | `identity` oder `soul` für einen Scope setzen. Leerer Text löscht |
| `memory_search` | Bedeutung plus Volltext |
| `memory_add` | dauerhaften Fakt speichern |
| `memory_note` | Tagesnotiz speichern; Träumen kann sie später befördern |
| `memory_update` | Text im ursprünglichen Bereich ersetzen |
| `memory_list` | aktive Zeilen |
| `memory_pin` | anheften oder lösen |
| `memory_forget` | eine Zeile ausblenden |

Ein Client, der keinen Prozess starten kann, nutzt HTTP unter `http://127.0.0.1:4737/mcp` (`memoryforge connect http`), nach `memoryforge serve --detach`.

## Skills lernen und prüfen

Ein Skill ist eine versionierte Anleitung. MemoryForge führt ihre Schritte nie aus. Der Host muss strukturierte Ergebnisse melden. Setze `verified=true` nur nach unabhängiger Prüfung. Der Dienst vertraut diesem Feld und kann die externe Aufgabe nicht selbst verifizieren. Sende keine Rohprotokolle, Zugangsdaten oder Gespräche.

Wähle zuerst ein Repository oder einen registrierten Ordner. Ein lokales Repo ohne Origin benötigt `project bind-repo`. Bestätige einen geänderten Origin erneut. Mit `project unbind <Repo-Scope-oder-Ordner>` trennst du die Zuordnung ohne Datenverlust. Umbenennen und Archivieren erfolgen per Projekt-ID. Lokale Pfade verwaltet die CLI. HTTP-Clients senden nur Scopes. Übergib bei Repo-Arbeit neben einem gemeinsamen Memory-Ziel auch `repo_scope`. Versionsfeedback gehört in den ursprünglichen Scope. Fehlt der Kontext, ist eine Auswahl nötig. Ältere Clients mit globalem Fallback müssen `scope="global"` bewusst setzen.

Bleibe in derselben Shell, damit `$id` weiterhin den Shop bezeichnet. Erstelle im API-Repository einen Vorschlag und prüfe ihn im Notizbuch unter **Skills** oder über die CLI.

```bash
cd api
memoryforge skill suggest bericht --step "Summen lesen" --check "Mit Quelle vergleichen"
memoryforge skill review
memoryforge skill show bericht 1
# Die beiden Zahlen durch die angezeigte Version und Revision ersetzen.
memoryforge skill approve bericht 1 1 --reason "Mit Quelle geprüft"
guide=$(mktemp)
memoryforge skill export > "$guide"
memoryforge skill import "$guide" --scope "workspace:$id"
rm -- "$guide"
cd ..
```

- `review` ist voreingestellt. Zwei bestätigte Erfolge aus verschiedenen Sitzungen innerhalb von 30 Tagen erzeugen einen Entwurf. Zwei aufeinanderfolgende bestätigte Fehler in unterschiedlichen Sitzungen sperren die Version. Ein menschlicher Vorschlag kann sofort einen Entwurf erzeugen.
- Mit `memoryforge skill mode autonomous` vertraust du in diesem Scope den Berichten verbundener Agenten. Zwei übereinstimmende Erfolge aus verschiedenen Sitzungen innerhalb von 30 Tagen aktivieren eine neue Anleitung oder eine neue Version. Für Updates müssen beide Meldungen die aktive Version benennen. Zwei aufeinanderfolgende Fehlschläge aus verschiedenen Sitzungen sperren sie. Widersprüche, gesperrte Skills und Modellvorschläge erfordern Prüfung. `skill_get.evaluation` zählt Sitzungen je Ergebnis separat für Eigenberichte und als verifiziert gemeldete Ergebnisse. Der Client liefert Sitzungs-IDs und Prüfangaben. MemoryForge führt die Prüfungen nicht selbst aus. Mit `memoryforge skill mode review` kehrst du zur manuellen Freigabe zurück.
- `skill mode off` stoppt die Erfassung im gewählten Bereich. `skill mode auto` aktiviert nur eine exakt passende, eingebaute Leseanleitung für einen neuen Skill. Der Katalog enthält zunächst `review-status`. Freitext und generierte Inhalte benötigen eine Prüfung.
- `skill reject`, `disable` und `rollback` erwarten wie die Freigabe Slug, Version, Revision und Grund. Ein Rollback wird zum neuen Entwurf. `skill forget-event EVENT_ID` entfernt einen Beleg und sperrt abhängige aktive Anleitungen.
- Geeignete Aufträge laufen normalerweise beim Eingang der Rückmeldung. Für zurückgestellte Arbeit dient `skill learn`. Nutze `--use-model` nur, wenn der konfigurierte Anbieter die bereinigte Anleitung erhalten darf. Fehler lassen den Auftrag offen. Bei mehreren passenden Skills hilft `skill assign TASK SLUG`.
- Skill-JSON enthält aktive Anleitungen. Der Import erstellt Entwürfe. ZIP enthält auch ohne API-Schlüssel Versionen, lokale Pfade und Belege. Bestätige nach Restore lokale Zuordnungen und starte je gewünschtem Scope `skill learn --resume`. Beim Löschen eines Scopes entfällt auch die Skill-Historie. Das Löschen eines Projekts trennt verbundene Repositories und erhält deren Inhalte.

## Notizbuch

Das Notizbuch übernimmt das helle oder dunkle Farbschema des Betriebssystems. Seine zentralen Formulare funktionieren auch ohne JavaScript.

![Projektnotizbuch mit Eingabefeld und gespeichertem Eintrag](docs/screenshots/notebook.png)

| | |
|---|---|
| **Leiste** | die Scopes. **Alle** zeigt alles, **Global** nur globale Fakten. |
| **Schicht-Tabs** | dauerhafte Fakten, Tagesnotizen und das Traumtagebuch. |
| **Merken** | speichert einen Fakt im gewählten Scope. **Anderer Scope** legt einen neuen an; eine Git-URL wird umgeschrieben. |
| **Anheften / Vergessen / Bearbeiten** | Angeheftet bleibt ein Fakt auf der Sitzungskarte; Vergessen blendet ihn aus (die Zeile bleibt); Bearbeiten ersetzt den Text und kann ihn in einen anderen Scope verschieben. |
| **Skills** | Belege prüfen, Versionen vergleichen und Entwürfe freigeben oder ablehnen. |
| **Persona** | Identität und Stimme pro Scope, mit Live-Vorschau der Sitzungskarte. |
| **Dateien** | die Markdown-Projektion. Nur lesen. |
| **Einstellungen** | Modell, Sprache, Verbindungstest, Träumen, Backup-Download. |

Tasten: `/` setzt den Fokus in die Suche, Strg+Enter oder Cmd+Enter speichert die Notiz, in der du tippst.

**Scope löschen** auf einer Projektseite entfernt den Scope nach einer Bestätigung: Erinnerungen (auch vergessene), Träume, Persona und Vault-Dateien, aus der Datenbank und vom Datenträger. **Alle** ist eine Ansicht, **Global** ein Scope, der bleibt; beide lassen sich nicht löschen. **Zurücksetzen** auf der Global-Seite leert Global. Vorhandene Backups werden nicht umgeschrieben.

<p align="center"><img src="docs/screenshots/mobile.png" alt="Das Notizbuch auf dem Handy" width="300"></p>

## CLI

```bash
memoryforge                       # Dienst starten, falls aus, URL zeigen
memoryforge ui                    # Notizbuch öffnen
memoryforge serve [--detach]      # Vordergrund oder Hintergrund
memoryforge stop
memoryforge connect opencode      # Client-Konfiguration + Agenten-Anweisungen
memoryforge doctor [--check]      # Pfade, Zahlen; --check endet bei Problemen mit 1

memoryforge add "Prefer pnpm over npm."
memoryforge add --scope global "Antworten dürfen deutsch sein."
echo "ein Fakt" | memoryforge add -
memoryforge note "Heute den Port geprüft."      # Tagesnotiz, kein Modellaufruf
memoryforge search "package manager" [--scope global]
memoryforge list [--scope global]
memoryforge pin <id> [--off] [--scope global]
memoryforge forget <id> [--scope global]
memoryforge persona set soul "Präzise. Kein Füllstoff." --scope global

memoryforge dream [--scope global]    # braucht das Modell
memoryforge vault                     # Markdown-Projektion neu schreiben
memoryforge reembed                   # nach einem Wechsel des Embedding-Modells
memoryforge scrub [--apply]           # gespeicherte Secrets finden und schwärzen
memoryforge export -o memories.json
memoryforge import memories.json
memoryforge backup [--without-secrets] [-o datei.zip]
memoryforge restore datei.zip
```

CLI und Notizbuch folgen `ui.lang` (`en` oder `de`). Fehlt der Wert, ist er unbekannt oder die Konfiguration unlesbar: Englisch.

## Konfiguration

`~/.config/memoryforge/config.toml` (Modus `0600`):

```toml
[server]
autostart = false
host = "127.0.0.1"
port = 4737
open_browser = false

[llm]
enabled = false
provider = "deepseek"
base_url = "https://api.deepseek.com"
model = "deepseek-flash"
thinking = false
api_key = ""

[embed]
model = "BAAI/bge-small-en-v1.5"

[ui]
lang = "en"
```

`memoryforge config set abschnitt.feld wert`, `memoryforge config show` (maskiert den Key). Wahrheitswerte: `true`, `false`, `ja`, `nein`, `an`, `aus`. `ui.lang` nimmt `en` oder `de`.

| Pfad | Standard |
|---|---|
| Konfiguration | `~/.config/memoryforge/config.toml` |
| Datenbank | `~/.local/share/memoryforge/memory.db` |
| Vault | `~/.local/share/memoryforge/vault/` |
| Dienst-Log | `~/.local/share/memoryforge/serve.log` |

| Variable | Wirkung |
|---|---|
| `XDG_CONFIG_HOME`, `XDG_DATA_HOME` | ersetzen die Wurzeln oben |
| `MEMORYFORGE_CONFIG_DIR`, `MEMORYFORGE_DATA_DIR` | ersetzen die beiden Ordner direkt |
| `MEMORYFORGE_EMBED=hash` | Offline-Hash-Embedder nutzen |
| `MEMORYFORGE_MCP_DETECT=0` | stdio-MCP: Git-Remote nicht lesen |

### Modell

Standard ist aus; `add` speichert den Text dann wörtlich. Ist es an, bleibt ein kurzer Satz ohne nahen Nachbarn ebenfalls wörtlich. Längere Notizen und Notizen neben einem ähnlichen Fakt gehen ans Modell. Scheitert die API, wird der Originaltext trotzdem gespeichert. Die Suche ruft die API nie.

Anbieter: DeepSeek, OpenCode Go, OpenAI, OpenRouter, xAI, Groq, Mistral, Gemini, Cerebras, Together, Fireworks, Moonshot, DashScope, GitHub Models, Hugging Face, NVIDIA, Ollama, LM Studio und jede andere OpenAI-kompatible API. Die Anbieterwahl füllt die API-Basis; das Modellmenü lädt die IDs des Anbieters. OpenCode Go und OpenRouter veröffentlichen ihre Kataloge ohne Key, Ollama und LM Studio brauchen keinen. Ein gespeicherter Key geht nur an die gespeicherte API-Basis oder an die Standardadresse des Anbieters. `thinking` für die Extraktion aus lassen.

```bash
memoryforge config models --live
memoryforge config set llm.enabled true
memoryforge config set llm.provider opencode-go
memoryforge config set llm.api_key sk-...
```


Träumen läuft mit Modell in drei Phasen: Light (nahe Dubletten vormerken), REM (ein Prüfungssatz, als Reflexion markiert), Deep (Dubletten zusammenführen, eine geeignete Tagesnotiz wörtlich befördern). Das Tagebuch landet in `DREAMS.md`. Ohne Modell ändert Träumen nichts.

Das Embedding-Modell ist vom Chatmodell getrennt. Nach einem Wechsel von `embed.model` `memoryforge reembed` ausführen; `doctor --check` meldet Vektoren, die nicht passen.

## Sicherheit und Datenschutz

- **Standardmäßig nur lokal.** Der Dienst bindet an `127.0.0.1`. Der Port hat keine Anmeldung; nicht an ein geteiltes Netz binden.
- **Browser-Schutz.** Auf Loopback lehnt das Notizbuch fremde `Host`-Header (DNS-Rebinding) und Formulare von fremden Seiten ab. Seiten senden eine strenge Content-Security-Policy, `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `nosniff` und eine `same-origin`-Referrer-Policy (an andere Seiten geht nichts; `no-referrer` ließe Browser bei Formularen `Origin: null` senden).
- **Schwärzen vor dem Speichern.** Zuweisungen wie `api_key=…` und `*_TOKEN=…`, Bearer-Header, Passwörter in URLs, private Keys sowie Token-Formate von OpenAI, Anthropic, GitHub, GitLab, Slack, AWS, Google, Stripe, Hugging Face, npm, xAI und JWTs. Falsche Treffer sind gewollt. Trotzdem keine Secrets hineingeben.
- **Alte Daten bereinigen.** `memoryforge scrub` listet gespeicherte Texte, die die aktuellen Regeln schwärzen würden (nur IDs, nie den Text); `--apply` schwärzt sie an Ort und Stelle, auch vergessene Zeilen, Träume und Personas, und schreibt die Datenbankdatei neu, damit keine alte Kopie in freien Seiten, im WAL oder im Volltextindex bleibt. Frühere Backups und Exporte enthalten die Werte weiter: betroffene Keys rotieren.
- **Private Dateien.** Konfiguration und Backups haben `0600`, neue Datenordner `0700`. `doctor --check` meldet zu offene Rechte.

## Umzug auf einen anderen Rechner

```bash
memoryforge backup                                # mit API-Key
memoryforge backup --without-secrets -o ~/merk.zip
```

Die Zip-Datei enthält `manifest.json`, `config.toml` und `memory.db` (ein SQLite-Backup, kein laufendes WAL). Programm, Modell-Cache und Logs sind nicht dabei. Mit Key liegt er im Archiv im Klartext: die Datei nicht herumschicken.

Auf dem neuen Rechner:

```bash
./install.sh --restore memoryforge-backup-20261019-1504.zip
# oder, wenn der Befehl schon installiert ist:
memoryforge restore memoryforge-backup-20261019-1504.zip
```

Beende vor dem Restore alle MCP-Clients, die auf die Datenbank zugreifen. Die CLI stoppt das Notizbuch und prüft Archiv, Konfiguration und SQLite-Datenbank vor dem Austausch. Bei einer Unterbrechung nach dem SQLite-Commit installiert der nächste Start die zugehörige Konfiguration. Meldet der Vault einen Reparaturbedarf, führe `memoryforge vault` aus. Bei abweichendem Embedding-Modell verwende `memoryforge reembed`. Im Notizbuch liegen die Backups unter **Einstellungen → Umzug**.

## Deinstallieren

```bash
./uninstall.sh            # Dienst und Befehl entfernen, Daten behalten
./uninstall.sh --purge    # auch Konfiguration und Datenbank löschen
```

Das Skript lässt `uv` und deine Agenten-Konfigurationen in Ruhe; den Eintrag `memoryforge` dort selbst entfernen. Von Hand: `memoryforge stop`, `uv tool uninstall memoryforge`, `rm -rf ~/.config/memoryforge ~/.local/share/memoryforge`, unter Linux `systemctl --user disable --now memoryforge`.

## Entwicklung

Der [Beitragsleitfaden](CONTRIBUTING.md) beschreibt den verbindlichen Ablauf mit Branch, Worktree und Pull Request. Der [Plan für Projektgedächtnis und Skills](docs/PROJECT_MEMORY_SKILLS.md) dokumentiert Umsetzung und Abnahmekriterien.

```bash
uv venv
source .venv/bin/activate
uv pip install -e ".[dev]"    # ,embed ergänzen für lokale semantische Suche
pytest                       # erzwingt den Hash-Embedder, fasst echte Daten nie an
ruff check src tests scripts
uv build
memoryforge serve
```

| Pfad | Inhalt |
|---|---|
| `src/memoryforge/` | Paket: `cli.py`, `service.py`, `db.py`, `server.py`, `mcp_server.py`, `vault.py`, `safety.py`, `health.py`, `connect.py` |
| `src/memoryforge/templates/`, `static/` | Notizbuch (Jinja, schlichtes CSS und JS, kein Build-Schritt) |
| `tests/` | pytest-Suite |
| `docs/assets/` | Logo (SVG, PNG); die SVGs baut `scripts/build_logo.py` neu |

## Projektdokumentation

- [Architektur](docs/ARCHITECTURE.md) beschreibt Einstiegspunkte, Speicherung und Datenfluss.
- [Design](Design.md) beschreibt Gestaltung und Barrierefreiheit anhand von GitHubs Primer.
- [Audit](docs/AUDIT.md) dokumentiert Befunde und Prüfstand.
- [Build-Plan](BUILD_PLAN.md) beschreibt Umsetzung und Abnahme.
- [Agent-Anweisungen](AGENTS.md) gelten für die Arbeit an diesem Repository.

## Hinweise zum Upgrade

Lies vor dem Upgrade die [Abnahme und Anleitung zur Wiederherstellung](docs/PROJECT_RELEASE.md). Bestehende Repository-Scopes behalten ihre Schlüssel. Bestätige lokale Pfade nach dem Wiederherstellen eines Backups erneut. Auch ohne API-Schlüssel kann ein Backup lokale Pfade, private Erinnerungen und Skill-Belege enthalten.

Unter Linux mit einer uv-Standardinstallation zuerst den gewünschten vertrauenswürdigen Stand auschecken und die MCP-Clients schließen. Der erste Befehl zeigt die Vorschau. Der zweite installiert den lokalen Stand und aktualisiert die AGENTS.md von OpenCode. Ohne `--opencode` bleibt sie unverändert. Mit `--minimal` entfallen die Abhängigkeiten für lokale Embeddings.

```bash
./scripts/activate.sh
./scripts/activate.sh --apply --opencode
```

Das Skript stoppt einen aktiven systemd-Benutzerdienst und startet ihn anschließend wieder. Separat gestartete Server vorher beenden. Vor dem Austausch testet das Skript Wiederherstellung und Migration in einem temporären Profil. Bewahre die private Sicherung im angezeigten Verzeichnis (standardmäßig `~/.local/state/memoryforge/upgrades`) bis zur erfolgreichen Prüfung auf. Temporäre Kopien werden beim Beenden entfernt. Bei bestehenden Anweisungen die Markierungen `<!-- memoryforge:start -->` und `<!-- memoryforge:end -->` jeweils auf einer eigenen Zeile um den MemoryForge-Abschnitt setzen. Andere Anweisungen bleiben erhalten. Danach MCP-Clients wieder öffnen.

## Änderungen

Siehe [CHANGELOG.md](CHANGELOG.md) (englisch).

## Lizenz

MIT. Siehe [LICENSE](LICENSE). Die mitgelieferten Schriften Fraunces und Source Sans 3 stehen unter der SIL Open Font License 1.1; siehe [`src/memoryforge/static/fonts/`](src/memoryforge/static/fonts/README.md).
