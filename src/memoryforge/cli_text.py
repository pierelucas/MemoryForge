"""CLI language. German is the source text, English the translation.

The CLI follows ``ui.lang`` like the notebook. Fallback order:

1. ``ui.lang`` from the config file, when it is ``en`` or ``de``;
2. English, when the value is missing or unknown, or the config cannot be read
   (a broken config must still print a readable error, and ``restore`` must
   work without one).

Messages the CLI writes itself go through :func:`tr` with named parameters.
Messages from other modules (errors, warnings, health findings) arrive as
finished German text; :func:`tr_message` matches them against the templates
below and keeps unknown text unchanged.
"""

from __future__ import annotations

import re
from functools import lru_cache

from memoryforge.i18n import DEFAULT_LANG, normalize_lang

EN: dict[str, str] = {
    "Zuordnung bestätigen?": "Confirm binding?",
    "Sucht im Kontext. Global nur mit --include-global.": "Search the current context. Use --include-global to add global memories.",
    # App and command help
    "Lokales Gedächtnis für Coding-Agenten.": "Local memory for coding agents.",
    "Konfiguration lesen und setzen.": "Read and change the configuration.",
    "Ohne Befehl: lokalen Dienst sicherstellen und die Adresse anzeigen.": "Without a command: make sure the local service runs and print its address.",
    "Legt die Standard-Konfiguration an, falls sie noch fehlt.": "Write the default config if it does not exist yet.",
    "Startet Web-Oberfläche und HTTP-MCP.": "Start the notebook and HTTP MCP.",
    "Stoppt den Hintergrunddienst.": "Stop the background service.",
    "Öffnet die Notiz-Oberfläche im Browser.": "Open the notebook in the browser.",
    "MCP über stdio. Der Client startet das im Projektordner.": "MCP over stdio. The client starts it in the project directory.",
    "Speichert eine Erinnerung. Im Git-Repo wird der Remote zum Scope, wenn --scope fehlt.": "Store a memory. Inside a git repo the remote becomes the scope when --scope is missing.",
    "Sucht per Bedeutung und Volltext. Ohne --scope im Repo: Projekt plus global.": "Search by meaning and full text. Without --scope inside a repo: project plus global.",
    "Listet aktive Erinnerungen.": "List active memories.",
    "Blendet eine Erinnerung aus.": "Hide a memory.",
    "Heftet eine Erinnerung an die Session-Karte.": "Pin a memory to the session card.",
    "Speichert eine Tagesnotiz. Dreaming kann sie später wörtlich befördern.": "Store a daily note. Dreaming may promote it verbatim later.",
    "Fasst Duplikate zusammen und befördert Tagesnotizen, wenn eine KI an ist.": "Merge duplicates and promote daily notes when the model is on.",
    "Zeigt oder setzt Identität und Stimme. Global gilt überall, Projekt gewinnt.": "Show or set identity and voice. Global applies everywhere, project wins.",
    "Schreibt die Markdown-Projektion neu und zeigt den Ordner.": "Rewrite the Markdown projection and print its folder.",
    "Rechnet alle Vektoren mit dem lokalen Embedding-Modell neu.": "Recompute all vectors with the local embedding model.",
    "Sucht gespeicherte Secrets (auch in vergessenen Zeilen). Ohne --apply ändert es nichts.": "Find stored secrets, forgotten rows included. Without --apply nothing changes.",
    "Schreibt aktive Erinnerungen als JSON. Ohne Konfiguration und ohne Key.": "Write active memories as JSON. No config, no key.",
    "Übernimmt Erinnerungen aus einem JSON-Export. Dubletten bleiben liegen.": "Import memories from a JSON export. Duplicates are skipped.",
    "Zeigt Pfade, Zähler und ob die KI an ist. --check prüft zusätzlich die Gesundheit.": "Show paths, counts, and whether the model is on. --check also runs health checks.",
    "Schreibt ein ZIP für den Umzug auf einen anderen Rechner.": "Write a zip for moving to another machine.",
    "Ersetzt lokale Konfiguration und Datenbank durch ein Backup.": "Replace the local config and database with a backup.",
    "Zeigt die Konfiguration. Der API-Key ist maskiert.": "Show the config. The API key is masked.",
    "Setzt ein Feld, zum Beispiel llm.model deepseek-v4-pro oder llm.enabled true.": "Set a field, for example llm.model deepseek-v4-pro or llm.enabled true.",
    "Listet Modellnamen. --live lädt die aktuelle Liste des Anbieters.": "List model names. --live loads the provider's current list.",
    "Druckt die MCP-Konfiguration für einen Client. Schreibt keine Dateien.": "Print the MCP config for a client. Writes no files.",
    "Richtet einen Benutzerdienst ein (systemd oder launchd).": "Install a user service (systemd or launchd).",
    # Option help
    "Bind-Adresse, Standard 127.0.0.1": "Bind address, default 127.0.0.1",
    "Port, Standard 4737": "Port, default 4737",
    "Im Hintergrund starten": "Start in the background",
    "Der Fakt. '-' liest von stdin.": "The fact. '-' reads stdin.",
    "global oder project:host/owner/repo": "global or project:host/owner/repo",
    "Anheftung lösen": "Unpin",
    "Arbeitsnotiz. '-' liest von stdin.": "Working note. '-' reads stdin.",
    "show oder set": "show or set",
    "identity oder soul, nur bei set": "identity or soul, only with set",
    "Text. Leer löscht den Slot.": "Text. Empty clears the slot.",
    "Gefundene Stellen wirklich schwärzen": "Redact what was found",
    "Rechte, Vektoren und gespeicherte Secrets prüfen; Exit-Code 1 bei Problemen": "Check permissions, vectors, and stored secrets; exit code 1 on problems",
    "API-Key nicht mitpacken": "Leave the API key out",
    "Modell-IDs vom gespeicherten Anbieter laden": "Load model ids from the saved provider",
    "opencode, cursor, claude oder http": "opencode, cursor, claude, or http",
    "Agent-Anweisungen mit ausgeben": "Also print the agent instructions",
    # CLI output
    "Konfiguration bleibt: {path}": "Config kept: {path}",
    "Konfiguration geschrieben: {path}": "Config written: {path}",
    "Datenbank: {path}": "Database: {path}",
    "Gestoppt.": "Stopped.",
    "Es läuft kein MemoryForge-Dienst.": "No MemoryForge service is running.",
    "Unverändert, das steht schon drin.": "Unchanged, that is already stored.",
    "Nichts gefunden.": "Nothing found.",
    "Keine Erinnerungen.": "No memories.",
    "Unbekannte Id.": "Unknown id.",
    "Vergessen: {id}": "Forgotten: {id}",
    "{id} angeheftet.": "{id} pinned.",
    "{id} gelöst.": "{id} unpinned.",
    "War schon gespeichert.": "Already stored.",
    "Nichts gespeichert.": "Nothing stored.",
    "Verwendung: memoryforge persona set identity|soul TEXT [--scope ...]": "Usage: memoryforge persona set identity|soul TEXT [--scope ...]",
    "{slot} in {scope} gelöscht.": "{slot} in {scope} cleared.",
    "{slot} in {scope} gesetzt.": "{slot} in {scope} set.",
    "{count} Erinnerungen neu eingebettet.": "{count} memories re-embedded.",
    "Keine Secrets gefunden.": "No secrets found.",
    "{count} Texte geschwärzt, Vault neu geschrieben.": "{count} texts redacted, vault rewritten.",
    "Ältere Backups und Exporte enthalten die Werte weiterhin. Betroffene Keys rotieren.": "Older backups and exports still contain the values. Rotate the affected keys.",
    "{count} Texte enthalten Secrets. Schwärzen mit: memoryforge scrub --apply": "{count} texts contain secrets. Redact with: memoryforge scrub --apply",
    "Datei nicht gefunden: {path}": "File not found: {path}",
    "Die Datei ist größer als 2 MB.": "The file is larger than 2 MB.",
    "{added} übernommen, {skipped} übersprungen.": "{added} imported, {skipped} skipped.",
    "Konfiguration": "Config",
    "Datenbank": "Database",
    "Erinnerungen": "Memories",
    "KI": "Model",
    "API-Basis": "API base",
    "Dienst": "Service",
    "gesetzt": "set",
    "leer": "empty",
    "fehlt": "missing",
    "an": "on",
    "aus": "off",
    "läuft": "running",
    "Das ZIP enthält den API-Key im Klartext.": "The zip holds the API key in plain text.",
    "Der Dienst läuft noch auf {address}. Vor dem Restore stoppen: memoryforge stop, dann erneut versuchen.": "The service still runs on {address}. Stop it before restoring: memoryforge stop, then try again.",
    "Wiederhergestellt: {path}": "Restored: {path}",
    "Dienst neu gestartet.": "Service restarted.",
    "Starte neu mit: memoryforge": "Start again with: memoryforge",
    "Datei {path}": "File {path}",
    "{count} Modelle von {provider}.": "{count} models from {provider}.",
    "Aktuelle Liste: memoryforge config models --live": "Current list: memoryforge config models --live",
    "# Projekt-Anweisungen für den Agenten (AGENTS.md, CLAUDE.md, .cursor/rules):": "# Project instructions for the agent (AGENTS.md, CLAUDE.md, .cursor/rules):",
    "Unit geschrieben: {path}": "Unit written: {path}",
    "LaunchAgent geschrieben: {path}": "LaunchAgent written: {path}",
    "Automatischer Start ist hier nicht eingerichtet. Starte mit: memoryforge serve": "Autostart is not set up on this system. Start with: memoryforge serve",
    "Dienst nicht erreichbar. Log: {path}": "Service not reachable. Log: {path}",
    "nur dieser Rechner": "this machine only",
    "im Netz erreichbar, ohne Login": "reachable on the network, no login",
    "MCP über HTTP ({reach}): {url}": "MCP over HTTP ({reach}): {url}",
    "MCP über stdio: memoryforge mcp  (erkennt das Git-Repo). Einrichten: memoryforge connect <client>": "MCP over stdio: memoryforge mcp  (detects the git repo). Set up: memoryforge connect <client>",
    # connect.py
    "~/.config/opencode/opencode.json oder opencode.json im Projekt": "~/.config/opencode/opencode.json or opencode.json in the project",
    "~/.cursor/mcp.json oder .cursor/mcp.json im Projekt": "~/.cursor/mcp.json or .cursor/mcp.json in the project",
    "MCP-Client ohne Prozessstart. Vorher: memoryforge serve --detach": "MCP client without process start. First: memoryforge serve --detach",
    "Unbekannter Client: {client}. Bekannt: {known}": "Unknown client: {client}. Known: {known}",
    # service.py, persona.py
    "Extraktion fehlgeschlagen, Text wörtlich gespeichert.": "Extraction failed, text stored as written.",
    "Alle und Global können nicht gelöscht werden.": "All and Global cannot be deleted.",
    "Nur Global kann zurückgesetzt werden.": "Only Global can be reset.",
    "Ungültiger Scope.": "Invalid scope.",
    "KI ist aus. Dreaming hat nichts geändert.": "The model is off. Dreaming changed nothing.",
    "Zu wenige Erinnerungen zum Träumen.": "Too few memories to dream.",
    "{changed} Erinnerungen angepasst, {promoted} befördert, {reviewed} geprüft.": "{changed} memories changed, {promoted} promoted, {reviewed} reviewed.",
    "Unbekanntes Importformat.": "Unknown import format.",
    "Die Datei enthält keine Erinnerungen.": "The file contains no memories.",
    "Höchstens 5000 Erinnerungen auf einmal.": "At most 5000 memories at once.",
    "Höchstens {limit} Zeichen.": "At most {limit} characters.",
    # config.py
    "Konfiguration {path} ist nicht lesbar: {reason}": "Config {path} cannot be read: {reason}",
    "Konfiguration {path} enthält keine Tabelle.": "Config {path} contains no table.",
    "Konfiguration {path} enthält einen ungültigen Abschnitt.": "Config {path} contains an invalid section.",
    "server.port in {path} ist keine Zahl.": "server.port in {path} is not a number.",
    "server.port in {path} liegt außerhalb von 1 bis 65535.": "server.port in {path} is outside 1 to 65535.",
    "Schlüssel muss wie llm.model aussehen.": "The key must look like llm.model.",
    "Unbekanntes Feld: {key}": "Unknown field: {key}",
    "ui.lang muss en oder de sein.": "ui.lang must be en or de.",
    "Unbekannter Anbieter: {value}. Bekannt: {known}": "Unknown provider: {value}. Known: {known}",
    "{key} erwartet eine Zahl, nicht {value}.": "{key} expects a number, not {value}.",
    "server.port muss zwischen 1 und 65535 liegen.": "server.port must be between 1 and 65535.",
    "server.host darf nicht leer sein.": "server.host must not be empty.",
    # backup.py
    "Backup nicht gefunden: {path}": "Backup not found: {path}",
    "manifest.json fehlt oder ist kein JSON.": "manifest.json is missing or not JSON.",
    "manifest.json ist kein Objekt.": "manifest.json is not an object.",
    "Unbekanntes Backup-Format {found}. Diese Version liest Format {format}.": "Unknown backup format {found}. This version reads format {format}.",
    "Das Backup enthält nicht config.toml und memory.db.": "The backup does not contain config.toml and memory.db.",
    "Das Backup ist kein gültiges ZIP.": "The backup is not a valid zip.",
    "memory.db im Backup ist keine SQLite-Datenbank.": "memory.db in the backup is not an SQLite database.",
    "Unerwarteter Ordner im Backup: {name}": "Unexpected folder in the backup: {name}",
    "Unerwarteter Eintrag im Backup: {name}": "Unexpected entry in the backup: {name}",
    "Embedding-Modell im Backup ist {backup}, lokal ist {local}. Danach `memoryforge reembed` ausführen.": "The backup's embedding model is {backup}, this machine uses {local}. Run `memoryforge reembed` afterwards.",
    # providers.py
    "Keine API-Basis hinterlegt.": "No API base stored.",
    "Modellliste nicht erreichbar: {reason}": "Model list not reachable: {reason}",
    "Modellliste {status}: {detail}": "Model list {status}: {detail}",
    "Die Modellliste ist zu groß.": "The model list is too large.",
    "Die Modellliste ist kein JSON.": "The model list is not JSON.",
    "Die API hat keine Chat-Modelle geliefert.": "The API returned no chat models.",
    "Die Modell-URL ist ungültig.": "The model URL is invalid.",
    "Die Modell-URL muss http oder https sein.": "The model URL must be http or https.",
    "Die Modell-URL darf keine Zugangsdaten enthalten.": "The model URL must not contain credentials.",
    # health.py
    "{path} ist für andere lesbar. Fix: chmod {mode} {path2}": "{path} is readable by others. Fix: chmod {mode} {path2}",
    "Konfiguration und Daten sind privat.": "Config and data are private.",
    "fastembed ist nicht installiert, die Suche nutzt den Hash-Fallback. Fix: pip install 'memoryforge[embed]', dann memoryforge reembed": "fastembed is not installed, search uses the hash fallback. Fix: pip install 'memoryforge[embed]', then memoryforge reembed",
    "fastembed konnte nicht laden, die Suche nutzt den Hash-Fallback. Fix: memoryforge reembed nach der Reparatur": "fastembed failed to load, search uses the hash fallback. Fix: memoryforge reembed once it is repaired",
    "Hinweis": "note",
    "{stale} Erinnerungen passen nicht zum Embedder ({current} Dimensionen; vorhanden {sizes}). Fix: memoryforge reembed": "{stale} memories do not match the embedder ({current} dimensions; stored {sizes}). Fix: memoryforge reembed",
    "Alle Vektoren passen zu {name} ({current} Dimensionen).": "All vectors match {name} ({current} dimensions).",
    "{count} gespeicherte Texte enthalten Secrets. Fix: memoryforge scrub --apply": "{count} stored texts contain secrets. Fix: memoryforge scrub --apply",
    "Keine gespeicherten Secrets gefunden.": "No stored secrets found.",
    # embed.py
    "MemoryForge: fastembed ist nicht installiert, die Suche nutzt den Hash-Fallback. Für semantische Suche: pip install 'memoryforge[embed]', danach memoryforge reembed.": "MemoryForge: fastembed is not installed, search uses the hash fallback. For semantic search: pip install 'memoryforge[embed]', then memoryforge reembed.",
    "MemoryForge: fastembed konnte nicht laden ({reason}), die Suche nutzt den Hash-Fallback.": "MemoryForge: fastembed failed to load ({reason}), search uses the hash fallback.",
}

_PLACEHOLDER = re.compile(r"\{(\w+)\}")


def cli_lang() -> str:
    """``ui.lang`` from the config, English when it is missing or unreadable."""
    try:
        from memoryforge.config import load_config

        return normalize_lang(load_config().ui.lang)
    except Exception:  # a broken config must not break the error message about it
        return DEFAULT_LANG


def tr(text: str, lang: str | None = None, **params) -> str:
    """Translate one CLI template and fill its named parameters."""
    chosen = normalize_lang(lang) if lang else cli_lang()
    template = EN.get(text, text) if chosen == "en" else text
    return template.format(**params) if params else template


@lru_cache(maxsize=1)
def _patterns() -> list[tuple[re.Pattern[str], str]]:
    found = []
    for source, target in EN.items():
        if "{" not in source:
            continue
        pattern = "".join(
            f"(?P<{part}>.+?)" if index % 2 else re.escape(part)
            for index, part in enumerate(_PLACEHOLDER.split(source))
        )
        found.append((re.compile(pattern + r"\Z", re.S), target))
    return found


def tr_message(text: str, lang: str | None = None) -> str:
    """Translate finished German text from another module; unknown text stays."""
    chosen = normalize_lang(lang) if lang else cli_lang()
    if chosen != "en" or not text:
        return text
    if text in EN:
        return EN[text]
    for pattern, target in _patterns():
        match = pattern.match(text)
        if match:
            return target.format(**match.groupdict())
    return text
