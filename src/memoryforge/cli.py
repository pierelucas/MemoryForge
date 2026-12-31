from __future__ import annotations

import inspect
import json
import os
import shlex
import signal
import sqlite3
import subprocess
import sys
import time
import webbrowser
import xml.sax.saxutils
from dataclasses import asdict
from datetime import datetime
from pathlib import Path

import httpx
import typer

from memoryforge import __version__
from memoryforge.cli_text import tr, tr_message
from memoryforge.config import ConfigError, load_config, model_catalog, set_value
from memoryforge.paths import ensure_dirs, log_path, pid_path
from memoryforge.providers import ProviderError, fetch_models
from memoryforge.service import get_service, reset
from memoryforge.skill_cli import app as skill_app

app = typer.Typer(add_completion=False, help="Lokales Gedächtnis für Coding-Agenten.", no_args_is_help=False)
config_app = typer.Typer(help="Konfiguration lesen und setzen.")
app.add_typer(config_app, name="config")
app.add_typer(skill_app, name="skill")


project_app = typer.Typer(no_args_is_help=True)
context_app = typer.Typer(no_args_is_help=True)
app.add_typer(project_app, name="project")
app.add_typer(context_app, name="context")


def _local(scope=None, include_global=False):
    try:
        return get_service().context(scope, cwd=Path.cwd(), include_global=include_global)
    except ValueError as exc:
        raise typer.BadParameter(tr_message(str(exc))) from exc


@context_app.command("show")
def show_context(scope: str | None = None, include_global: bool = False):
    typer.echo(json.dumps(asdict(_local(scope, include_global)), indent=2))


@project_app.command("init")
def project_init(name: str = typer.Argument(...), yes: bool = False):
    path = Path.cwd().resolve()
    if not yes:
        typer.echo(f"{path} → {name}")
        typer.confirm(tr("Zuordnung bestätigen?"), abort=True)
    try:
        typer.echo(get_service().init_folder(path, name))
    except ValueError as exc:
        raise typer.BadParameter(tr_message(str(exc))) from exc


@project_app.command("create")
def project_create(name: str):
    typer.echo(get_service().create_project(name))


@project_app.command("list")
def project_list(archived: bool = False):
    typer.echo(json.dumps(get_service().list_projects(include_archived=archived), ensure_ascii=False, indent=2))


@project_app.command("rename")
def project_rename(project_id: str, name: str):
    get_service().rename_project(project_id, name)


@project_app.command("archive")
def project_archive(project_id: str):
    get_service().archive_project(project_id)


def _confirm_binding(preview, yes):
    typer.echo(json.dumps(asdict(preview), indent=2))
    if not yes:
        typer.confirm(tr("Zuordnung bestätigen?"), abort=True)
    typer.echo(json.dumps(asdict(get_service().bindings.confirm(preview))))


@project_app.command("bind-root")
def bind_root(project_id: str, path: Path, yes: bool = False):
    _confirm_binding(get_service().bindings.preview_root(path, project_id), yes)


@project_app.command("bind-repo")
def bind_repo(project_id: str, path: Path, yes: bool = False):
    _confirm_binding(get_service().bindings.preview_repo(path, project_id), yes)


@project_app.command("unbind")
def unbind(key: str, yes: bool = False):
    bindings = get_service().bindings
    preview = bindings.preview_detach_repo(key) if key.startswith("project:") else bindings.preview_root(Path(key), None)
    _confirm_binding(preview, yes)


@app.callback(invoke_without_command=True)
def main(ctx: typer.Context) -> None:
    """Ohne Befehl: lokalen Dienst sicherstellen und die Adresse anzeigen."""
    # restore must stay available even when the current config is broken;
    # its whole purpose is to replace that file.
    if ctx.invoked_subcommand == "restore":
        return
    try:
        cfg = load_config()
    except ConfigError as exc:
        typer.echo(tr_message(str(exc)), err=True)
        raise typer.Exit(code=1) from exc
    if ctx.invoked_subcommand is None:
        if not _healthy(cfg.server.host, cfg.server.port):
            _spawn(cfg.server.host, cfg.server.port)
            if not _wait_healthy(cfg.server.host, cfg.server.port):
                raise typer.Exit(code=1)
        _print_ready(cfg.server.host, cfg.server.port)
        if cfg.server.open_browser:
            webbrowser.open(f"http://{_connect_host(cfg.server.host)}:{cfg.server.port}/")


@app.command()
def init() -> None:
    """Legt die Standard-Konfiguration an, falls sie noch fehlt."""
    cfg = load_config()
    if cfg.path and Path(cfg.path).exists():
        typer.echo(tr("Konfiguration bleibt: {path}", path=cfg.path))
    else:
        cfg.save()
        typer.echo(tr("Konfiguration geschrieben: {path}", path=cfg.path))
    ensure_dirs()
    typer.echo(tr("Datenbank: {path}", path=get_service().store.path))


@app.command()
def serve(
    host: str | None = typer.Option(None, help="Bind-Adresse, Standard 127.0.0.1"),
    port: int | None = typer.Option(None, help="Port, Standard 4737"),
    detach: bool = typer.Option(False, "--detach", help="Im Hintergrund starten"),
) -> None:
    """Startet Web-Oberfläche und HTTP-MCP."""
    cfg = load_config()
    bind = host or cfg.server.host
    chosen = port or cfg.server.port
    if detach:
        if _healthy(bind, chosen):
            _print_ready(bind, chosen)
            return
        _spawn(bind, chosen)
        if not _wait_healthy(bind, chosen):
            raise typer.Exit(code=1)
        _print_ready(bind, chosen)
        return
    os.environ["MEMORYFORGE_BIND_HOST"] = bind
    os.environ.setdefault("MEMORYFORGE_MCP_DETECT", "0")
    import uvicorn

    from memoryforge.server import create_app

    uvicorn.run(create_app(), host=bind, port=chosen, log_level="info")


@app.command()
def stop() -> None:
    """Stoppt den Hintergrunddienst."""
    if _stop(wait=True):
        typer.echo(tr("Gestoppt."))
    else:
        typer.echo(tr("Es läuft kein MemoryForge-Dienst."))


@app.command()
def ui() -> None:
    """Öffnet die Notiz-Oberfläche im Browser."""
    cfg = load_config()
    if not _healthy(cfg.server.host, cfg.server.port):
        _spawn(cfg.server.host, cfg.server.port)
        if not _wait_healthy(cfg.server.host, cfg.server.port):
            raise typer.Exit(code=1)
    webbrowser.open(f"http://{_connect_host(cfg.server.host)}:{cfg.server.port}/")


@app.command()
def mcp() -> None:
    """MCP über stdio. Der Client startet das im Projektordner."""
    from memoryforge.mcp_server import build_mcp

    build_mcp().run(transport="stdio")


@app.command()
def add(
    text: str = typer.Argument(..., help="Der Fakt. '-' liest von stdin."),
    scope: str | None = typer.Option(None, "--scope", help="global oder project:host/owner/repo"),
    source: str = typer.Option("cli", "--source"),
) -> None:
    """Speichert eine Erinnerung. Im Git-Repo wird der Remote zum Scope, wenn --scope fehlt."""
    if text == "-":
        text = sys.stdin.read()
    try:
        result = get_service().add(text, scope=scope, source=source, detect=scope is None)
    except ValueError as exc:
        typer.echo(tr_message(str(exc)), err=True)
        raise typer.Exit(code=1) from exc
    if result.get("warning"):
        typer.echo(tr_message(result["warning"]), err=True)
    if result["noop"]:
        typer.echo(tr("Unverändert, das steht schon drin."))
    for row in result["memories"]:
        typer.echo(f"{row['id']}  [{row['scope']}]  {row['text']}")


@app.command()
def search(
    query: str = typer.Argument(...),
    scope: str | None = typer.Option(None, "--scope"),
    limit: int = typer.Option(8, "--limit"),
    include_global: bool = False,
) -> None:
    """Sucht im Kontext. Global nur mit --include-global."""
    resolved = _local(scope, include_global)
    rows = get_service().search(query, scope=resolved, limit=limit, record=True)
    if not rows:
        typer.echo(tr("Nichts gefunden."))
        return
    for row in rows:
        score = row.get("score", 0)
        typer.echo(f"{score:0.2f}  {row['id']}  [{row['scope']}]  {row['text']}")


@app.command("list")
def list_memories(
    scope: str | None = typer.Option(None, "--scope"),
    limit: int = typer.Option(50, "--limit"),
) -> None:
    """Listet aktive Erinnerungen."""
    rows = get_service().list_memories(None if scope == "all" else _local(scope), limit=limit)
    if not rows:
        typer.echo(tr("Keine Erinnerungen."))
        return
    for row in rows:
        mark = "*" if row["pinned"] else " "
        typer.echo(f"{mark} {row['id']}  [{row['scope']}]  {row['text']}")


@app.command()
def forget(memory_id: str = typer.Argument(...), scope: str | None = None) -> None:
    """Blendet eine Erinnerung aus."""
    try:
        get_service().forget(memory_id, scope=_local(scope))
    except KeyError:
        typer.echo(tr("Unbekannte Id."), err=True)
        raise typer.Exit(code=1) from None
    typer.echo(tr("Vergessen: {id}", id=memory_id))


@app.command()
def pin(
    memory_id: str = typer.Argument(...),
    off: bool = typer.Option(False, "--off", help="Anheftung lösen"),
    scope: str | None = None,
) -> None:
    """Heftet eine Erinnerung an die Session-Karte."""
    try:
        row = get_service().pin(memory_id, not off, scope=_local(scope))
    except KeyError:
        typer.echo(tr("Unbekannte Id."), err=True)
        raise typer.Exit(code=1) from None
    typer.echo(tr("{id} angeheftet." if row["pinned"] else "{id} gelöst.", id=memory_id))


@app.command()
def note(
    text: str = typer.Argument(..., help="Arbeitsnotiz. '-' liest von stdin."),
    scope: str | None = typer.Option(None, "--scope"),
) -> None:
    """Speichert eine Tagesnotiz. Dreaming kann sie später wörtlich befördern."""
    if text == "-":
        text = sys.stdin.read()
    body = text
    try:
        result = get_service().note(body, scope=scope, source="cli", detect=scope is None)
    except ValueError as exc:
        typer.echo(tr_message(str(exc)), err=True)
        raise typer.Exit(code=1) from exc
    row = result["memories"][0] if result["memories"] else None
    if result["noop"]:
        typer.echo(tr("War schon gespeichert."))
    elif row:
        typer.echo(f"{row['id']}  daily  {row['scope']}")
    else:
        typer.echo(tr("Nichts gespeichert."))


@app.command()
def dream(scope: str | None = typer.Option(None, "--scope")) -> None:
    """Fasst Duplikate zusammen und befördert Tagesnotizen, wenn eine KI an ist."""
    result = get_service().dream(_local(scope).write_scope)
    typer.echo(tr_message(result["message"]))
    if not result["ok"]:
        raise typer.Exit(code=1)


@app.command()
def persona(
    action: str = typer.Argument("show", help="show oder set"),
    slot: str = typer.Argument("", help="identity oder soul, nur bei set"),
    text: str = typer.Argument("", help="Text. Leer löscht den Slot."),
    scope: str | None = typer.Option(None, "--scope"),
) -> None:
    """Zeigt oder setzt Identität und Stimme. Global gilt überall, Projekt gewinnt."""
    service = get_service()
    resolved = _local(scope)
    if action == "show":
        typer.echo(service.brief(resolved).get("card") or "")
        return
    if action != "set" or not slot:
        typer.echo(tr("Verwendung: memoryforge persona set identity|soul TEXT [--scope ...]"), err=True)
        raise typer.Exit(code=1)
    try:
        row = service.set_persona(resolved, slot, text)
    except ValueError as exc:
        typer.echo(tr_message(str(exc)), err=True)
        raise typer.Exit(code=1) from exc
    if row is None:
        typer.echo(tr("{slot} in {scope} gelöscht.", slot=slot, scope=resolved.write_scope))
    else:
        typer.echo(tr("{slot} in {scope} gesetzt.", slot=slot, scope=resolved.write_scope))


@app.command()
def vault() -> None:
    """Schreibt die Markdown-Projektion neu und zeigt den Ordner."""
    from memoryforge.vault import rebuild

    path = rebuild(get_service().store)
    typer.echo(f"Vault: {path}")


@app.command()
def reembed() -> None:
    """Rechnet alle Vektoren mit dem lokalen Embedding-Modell neu."""
    count = get_service().reembed()
    typer.echo(tr("{count} Erinnerungen neu eingebettet.", count=count))


@app.command()
def scrub(
    apply: bool = typer.Option(False, "--apply", help="Gefundene Stellen wirklich schwärzen"),
) -> None:
    """Sucht gespeicherte Secrets (auch in vergessenen Zeilen). Ohne --apply ändert es nichts."""
    result = get_service().scrub(apply=apply)
    if not result["found"]:
        typer.echo(tr("Keine Secrets gefunden."))
        return
    for item in result["items"]:
        where = item["table"] if "slot" not in item else f"{item['table']}:{item['slot']}"
        typer.echo(f"{item['id']}  [{item['scope']}]  {where}")
    if apply:
        typer.echo(tr("{count} Texte geschwärzt, Vault neu geschrieben.", count=result["changed"]))
        typer.echo(tr("Ältere Backups und Exporte enthalten die Werte weiterhin. Betroffene Keys rotieren."))
    else:
        typer.echo(tr("{count} Texte enthalten Secrets. Schwärzen mit: memoryforge scrub --apply", count=result["found"]))
        raise typer.Exit(code=1)


@app.command()
def export(
    output: Path | None = typer.Option(None, "--output", "-o"),
    scope: str | None = typer.Option(None, "--scope"),
) -> None:
    """Schreibt aktive Erinnerungen als JSON. Ohne Konfiguration und ohne Key."""
    dest = output or Path.cwd() / f"memoryforge-memories-{datetime.now().strftime('%Y%m%d-%H%M')}.json"
    payload = {"format": 1, "memories": get_service().export_rows(scope)}
    dest.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.chmod(dest, 0o600)
    typer.echo(f"Export: {dest.resolve()} ({len(payload['memories'])})")


@app.command("import")
def import_memories(path: Path = typer.Argument(..., help="memoryforge-memories.json")) -> None:
    """Übernimmt Erinnerungen aus einem JSON-Export. Dubletten bleiben liegen."""
    from memoryforge.service import MemoryError

    if not path.is_file():
        typer.echo(tr("Datei nicht gefunden: {path}", path=path), err=True)
        raise typer.Exit(code=1)
    raw = path.read_bytes()
    if len(raw) > 2_000_000:
        typer.echo(tr("Die Datei ist größer als 2 MB."), err=True)
        raise typer.Exit(code=1)
    try:
        payload = json.loads(raw.decode("utf-8"))
        result = get_service().import_rows(payload)
    except (UnicodeError, json.JSONDecodeError, MemoryError) as exc:
        typer.echo(tr_message(str(exc)), err=True)
        raise typer.Exit(code=1) from exc
    reset()
    typer.echo(tr("{added} übernommen, {skipped} übersprungen.", added=result["added"], skipped=result["skipped"]))


@app.command()
def doctor(
    check: bool = typer.Option(
        False, "--check", help="Rechte, Vektoren und gespeicherte Secrets prüfen; Exit-Code 1 bei Problemen"
    ),
) -> None:
    """Zeigt Pfade, Zähler und ob die KI an ist. --check prüft zusätzlich die Gesundheit."""
    cfg = load_config()
    service = get_service()
    host = _connect_host(cfg.server.host)
    persona = service.persona_view("global")["global"]
    running = _healthy(cfg.server.host, cfg.server.port)
    rows = [
        ("Version", __version__),
        (tr("Konfiguration"), cfg.path),
        (tr("Datenbank"), service.store.path),
        ("Vault", service.store.path.parent / "vault"),
        (tr("Erinnerungen"), service.store.count_active()),
        ("Persona", "global " + tr("gesetzt" if (persona.get("soul") or persona.get("identity")) else "leer")),
        ("Embeddings", service.embedder.name),
        (tr("KI"), f"{tr('an' if cfg.llm.enabled else 'aus')}  {cfg.llm.provider}  {cfg.llm.model}"),
        (tr("API-Basis"), cfg.llm.base_url or "—"),
        ("Key", tr("gesetzt" if cfg.llm.api_key else "fehlt")),
        (tr("Dienst"), f"{tr('läuft' if running else 'aus')}  http://{host}:{cfg.server.port}/"),
    ]
    for label, value in rows:
        typer.echo(f"{label:13} {value}")
    if not check:
        return
    from memoryforge.health import run_checks

    findings = run_checks(service, cfg)
    typer.echo("")
    for item in findings:
        mark = {"ok": "ok", "note": tr("Hinweis")}.get(item.level, "PROBLEM")
        mark = f"{mark:7}"
        typer.echo(f"{mark} {item.name:12} {tr_message(item.message)}")
    if any(item.level == "problem" for item in findings):
        raise typer.Exit(code=1)


@app.command()
def backup(
    output: Path | None = typer.Option(None, "--output", "-o"),
    without_secrets: bool = typer.Option(False, "--without-secrets", help="API-Key nicht mitpacken"),
) -> None:
    """Schreibt ein ZIP für den Umzug auf einen anderen Rechner."""
    from memoryforge.backup import create_backup

    dest = output or Path.cwd() / f"memoryforge-backup-{datetime.now().strftime('%Y%m%d-%H%M')}.zip"
    create_backup(dest, include_secrets=not without_secrets)
    typer.echo(f"Backup: {dest.resolve()}")
    if not without_secrets and load_config().llm.api_key:
        typer.echo(tr("Das ZIP enthält den API-Key im Klartext."))


@app.command()
def restore(archive: Path = typer.Argument(..., help="memoryforge-backup-....zip")) -> None:
    """Ersetzt lokale Konfiguration und Datenbank durch ein Backup."""
    from memoryforge.backup import BackupError, restore_backup

    _stop(wait=True)
    managed_installation = not (os.environ.get("MEMORYFORGE_CONFIG_DIR") or os.environ.get("MEMORYFORGE_DATA_DIR"))
    had_service = managed_installation and _stop_user_service()
    try:
        # Only the standard installation uses the registered service. For
        # alternate profiles SQLite checks for other users of that database.
        if managed_installation:
            host, port = _service_address()
            if not _wait_stopped(host, port):
                typer.echo(
                    tr(
                        "Der Dienst läuft noch auf {address}. Vor dem Restore stoppen: memoryforge stop, dann erneut versuchen.",
                        address=f"{_connect_host(host)}:{port}",
                    ),
                    err=True,
                )
                raise typer.Exit(code=1)
        info = restore_backup(archive)
    except (BackupError, ConfigError, OSError, sqlite3.Error) as exc:
        typer.echo(tr_message(str(exc)), err=True)
        raise typer.Exit(code=1) from exc
    finally:
        if had_service:
            _start_user_service()
    typer.echo(tr("Wiederhergestellt: {path}", path=info["config"]))
    typer.echo(tr("Datenbank: {path}", path=info["memories_db"]))
    if info.get("warning"):
        typer.echo(tr_message(info["warning"]))
    if had_service:
        typer.echo(tr("Dienst neu gestartet."))
    else:
        typer.echo(tr("Starte neu mit: memoryforge"))


@config_app.command("show")
def config_show() -> None:
    """Zeigt die Konfiguration. Der API-Key ist maskiert."""
    cfg = load_config()
    data = cfg.masked()
    typer.echo(tr("Datei {path}", path=cfg.path))
    for section, values in data.items():
        typer.echo(f"[{section}]")
        for key, value in values.items():
            typer.echo(f"  {key} = {value}")


@config_app.command("set")
def config_set(key: str = typer.Argument(...), value: str = typer.Argument(...)) -> None:
    """Setzt ein Feld, zum Beispiel llm.model deepseek-v4-pro oder llm.enabled true."""
    cfg = load_config()
    try:
        set_value(cfg, key, value)
    except ValueError as exc:
        typer.echo(tr_message(str(exc)), err=True)
        raise typer.Exit(code=1) from exc
    reset()
    shown = value
    if key == "llm.api_key" and value.strip():
        shown = "****" + value.strip()[-4:]
    typer.echo(f"{key} = {shown}")


@config_app.command("models")
def config_models(
    live: bool = typer.Option(False, "--live", help="Modell-IDs vom gespeicherten Anbieter laden"),
) -> None:
    """Listet Modellnamen. --live lädt die aktuelle Liste des Anbieters."""
    if live:
        cfg = load_config()
        try:
            rows = fetch_models(cfg.llm.provider, cfg.llm.base_url, cfg.llm.api_key)
        except ProviderError as exc:
            typer.echo(tr_message(str(exc)), err=True)
            raise typer.Exit(code=1) from exc
        for row in rows:
            typer.echo(f"{row['id']:36}  {row['label']}")
        typer.echo(tr("{count} Modelle von {provider}.", count=len(rows), provider=cfg.llm.provider))
        return
    for row in model_catalog():
        typer.echo(f"{row['provider']:14}  {row['id']:36}  {row['label']}")
    typer.echo(tr("Aktuelle Liste: memoryforge config models --live"))


@app.command()
def connect(
    client: str = typer.Argument(..., help="opencode, cursor, claude oder http"),
    instructions: bool = typer.Option(True, "--instructions/--no-instructions", help="Agent-Anweisungen mit ausgeben"),
) -> None:
    """Druckt die MCP-Konfiguration für einen Client. Schreibt keine Dateien."""
    from memoryforge.connect import AGENT_INSTRUCTIONS, client_config

    cfg = load_config()
    url = f"http://{_connect_host(cfg.server.host)}:{cfg.server.port}/mcp"
    try:
        snippet = client_config(client, _executable_args(), url)
    except ValueError as exc:
        typer.echo(tr_message(str(exc)), err=True)
        raise typer.Exit(code=1) from exc
    typer.echo(f"# {tr_message(snippet['where'])}")
    typer.echo(snippet["body"])
    if instructions:
        typer.echo("")
        typer.echo(tr("# Projekt-Anweisungen für den Agenten (AGENTS.md, CLAUDE.md, .cursor/rules):"))
        typer.echo(AGENT_INSTRUCTIONS.rstrip())


@app.command("install-service")
def install_service() -> None:
    """Richtet einen Benutzerdienst ein (systemd oder launchd)."""
    command = _executable_args()
    if sys.platform.startswith("linux"):
        unit_dir = Path.home() / ".config" / "systemd" / "user"
        unit_dir.mkdir(parents=True, exist_ok=True)
        unit = unit_dir / "memoryforge.service"
        unit.write_text(
            "\n".join(
                [
                    "[Unit]",
                    "Description=MemoryForge local memory",
                    "After=default.target",
                    "",
                    "[Service]",
                    "ExecStart=" + " ".join(shlex.quote(part) for part in [*command, "serve"]),
                    "Restart=on-failure",
                    "",
                    "[Install]",
                    "WantedBy=default.target",
                    "",
                ]
            ),
            encoding="utf-8",
        )
        typer.echo(tr("Unit geschrieben: {path}", path=unit))
        subprocess.run(["systemctl", "--user", "daemon-reload"], check=False)
        subprocess.run(["systemctl", "--user", "enable", "--now", "memoryforge"], check=False)
        return
    if sys.platform == "darwin":
        plist_dir = Path.home() / "Library" / "LaunchAgents"
        plist_dir.mkdir(parents=True, exist_ok=True)
        plist = plist_dir / "com.memoryforge.plist"
        arguments = "".join(
            f"<string>{xml.sax.saxutils.escape(part)}</string>" for part in [*command, "serve"]
        )
        plist.write_text(
            f"""<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>com.memoryforge</string>
  <key>ProgramArguments</key>
  <array>{arguments}</array>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
</dict></plist>
""",
            encoding="utf-8",
        )
        subprocess.run(["launchctl", "unload", str(plist)], check=False)
        subprocess.run(["launchctl", "load", str(plist)], check=False)
        typer.echo(tr("LaunchAgent geschrieben: {path}", path=plist))
        return
    typer.echo(tr("Automatischer Start ist hier nicht eingerichtet. Starte mit: memoryforge serve"))


def _executable_args() -> list[str]:
    found = shutil_which("memoryforge")
    if found:
        return [found]
    # systemd and launchd run each array element as one argv entry. A single
    # "python -m memoryforge" string was looked up as a program name.
    return [sys.executable, "-m", "memoryforge"]


def shutil_which(name: str) -> str | None:
    from shutil import which

    return which(name)


def _connect_host(host: str) -> str:
    if host in {"0.0.0.0", "::"}:
        return "127.0.0.1"
    if ":" in host and not host.startswith("["):
        return f"[{host}]"
    return host


def _healthy(host: str, port: int) -> bool:
    try:
        response = httpx.get(f"http://{_connect_host(host)}:{port}/api/health", timeout=1.0)
    except httpx.HTTPError:
        return False
    if response.status_code != 200:
        return False
    try:
        data = response.json()
    except ValueError:
        return False
    # A different local service may also answer {"status": "ok"}.
    return data.get("status") == "ok" and "version" in data


def _wait_healthy(host: str, port: int) -> bool:
    for _ in range(40):
        if _healthy(host, port):
            return True
        time.sleep(0.25)
    typer.echo(tr("Dienst nicht erreichbar. Log: {path}", path=log_path()), err=True)
    return False


def _spawn(host: str, port: int) -> None:
    ensure_dirs()
    cmd = [sys.executable, "-m", "memoryforge", "serve", "--host", host, "--port", str(port)]
    kwargs: dict = {
        "stdin": subprocess.DEVNULL,
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
    else:
        kwargs["start_new_session"] = True
    with open(log_path(), "ab") as log:
        proc = subprocess.Popen(cmd, stdout=log, stderr=log, **kwargs)
    pid_path().write_text(str(proc.pid), encoding="utf-8")


def _is_memoryforge(pid: int) -> bool:
    """A stale pid file must never kill an unrelated process."""
    if not sys.platform.startswith("linux"):
        return True
    try:
        cmdline = Path(f"/proc/{pid}/cmdline").read_bytes()
    except OSError:
        return False
    return b"memoryforge" in cmdline


def _stop(wait: bool = False) -> bool:
    path = pid_path()
    if not path.exists():
        return False
    raw = path.read_text(encoding="utf-8").strip()
    path.unlink(missing_ok=True)
    if not raw.isdigit():
        return False
    pid = int(raw)
    if not _is_memoryforge(pid):
        return False
    try:
        os.kill(pid, signal.SIGTERM)
    except OSError:
        return False
    if wait:
        deadline = time.time() + 10
        while time.time() < deadline:
            try:
                os.kill(pid, 0)
            except OSError:
                return True
            time.sleep(0.1)
        try:
            os.kill(pid, signal.SIGKILL)
        except OSError:
            pass
    return True


def _systemd_unit() -> Path:
    return Path.home() / ".config" / "systemd" / "user" / "memoryforge.service"


def _launchd_plist() -> Path:
    return Path.home() / "Library" / "LaunchAgents" / "com.memoryforge.plist"


def _stop_user_service() -> bool:
    """Stop a service started by install-service, not only a PID file."""
    stopped = False
    if _systemd_unit().exists() and subprocess.run(
        ["systemctl", "--user", "is-active", "--quiet", "memoryforge"], check=False
    ).returncode == 0:
        subprocess.run(["systemctl", "--user", "stop", "memoryforge"], check=False)
        stopped = True
    plist = _launchd_plist()
    if plist.exists() and subprocess.run(
        ["launchctl", "list", "com.memoryforge"], capture_output=True, check=False
    ).returncode == 0:
        subprocess.run(["launchctl", "unload", str(plist)], check=False)
        stopped = True
    return stopped


def _start_user_service() -> None:
    if _systemd_unit().exists():
        subprocess.run(["systemctl", "--user", "start", "memoryforge"], check=False)
    plist = _launchd_plist()
    if plist.exists():
        subprocess.run(["launchctl", "load", str(plist)], check=False)


def _service_address() -> tuple[str, int]:
    try:
        cfg = load_config()
    except ConfigError:
        return "127.0.0.1", 4737
    return cfg.server.host, cfg.server.port


def _wait_stopped(host: str, port: int) -> bool:
    for _ in range(10):
        if not _healthy(host, port):
            return True
        time.sleep(0.2)
    return False


def _print_ready(host: str, port: int) -> None:
    shown = _connect_host(host)
    typer.echo(f"MemoryForge {__version__}  http://{shown}:{port}/")
    reach = tr("nur dieser Rechner" if host in {"127.0.0.1", "localhost", "::1"} else "im Netz erreichbar, ohne Login")
    typer.echo(tr("MCP über HTTP ({reach}): {url}", reach=reach, url=f"http://{shown}:{port}/mcp"))
    typer.echo(tr("MCP über stdio: memoryforge mcp  (erkennt das Git-Repo). Einrichten: memoryforge connect <client>"))


def localize_help(lang: str | None = None) -> None:
    """Swap command and option help to ``lang`` (default: ``ui.lang``) before Typer builds the parser."""
    from memoryforge.cli_text import EN, cli_lang

    chosen = lang or cli_lang()

    def pick(source: str | None) -> str | None:
        if not source:
            return source
        return EN.get(source, source) if chosen == "en" else source

    for typer_app in (app, config_app):
        info = typer_app.info
        source = getattr(info, "_mf_source_help", None) or info.help
        info._mf_source_help = source
        info.help = pick(source)
        for command in typer_app.registered_commands:
            source = getattr(command, "_mf_source_help", None) or command.help or (command.callback.__doc__ or "").strip()
            command._mf_source_help = source
            command.help = pick(source)
            for parameter in inspect.signature(command.callback).parameters.values():
                default = parameter.default
                if isinstance(default, (typer.models.OptionInfo, typer.models.ArgumentInfo)) and default.help:
                    source = getattr(default, "_mf_source_help", None) or default.help
                    default._mf_source_help = source
                    default.help = pick(source)
    for group in app.registered_groups:
        if group.typer_instance is config_app:
            group.help = config_app.info.help



def run() -> None:
    """Console entry point: help in the configured language, then the CLI."""
    localize_help()
    try:
        app()
    except (KeyError, ValueError, OSError) as exc:
        typer.echo(tr_message(str(exc)), err=True)
        raise SystemExit(1) from exc
