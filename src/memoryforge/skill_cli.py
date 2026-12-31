"""Human review commands for scoped skill versions."""

from __future__ import annotations

import json
from pathlib import Path

import typer

from memoryforge.service import get_service

app = typer.Typer(no_args_is_help=True)


def _skills(scope):
    service = get_service()
    return service.skills(service.context(scope, cwd=Path.cwd()))


@app.command()
def search(task: str, scope: str | None = None, across_scopes: bool = False):
    _print(_skills(scope).search(task, across_scopes=across_scopes))


def _print(value):
    typer.echo(json.dumps(value, ensure_ascii=False, indent=2))


@app.command("list")
def versions(scope: str | None = None):
    rows = _skills(scope).versions()
    _print([{k: r[k] for k in ("slug", "title", "status", "version", "revision", "disabled_at")} for r in rows])


@app.command()
def show(slug: str, version: int, scope: str | None = None):
    _print(_skills(scope).show(slug, version))


@app.command()
def review(scope: str | None = None):
    skills = _skills(scope)
    _print(
        [
            skills.show(r["slug"], r["version"])
            for r in skills.versions()
            if r["status"] == "draft" or (r["status"] == "active" and r["disabled_at"])
        ]
    )


def _decision(action):
    def decide(slug: str, version: int, revision: int, reason: str = typer.Option(...), scope: str | None = None):
        _print(_skills(scope).decide(slug, version, revision, action, reason=reason))

    app.command(action)(decide)


for action in ("approve", "reject", "disable", "rollback"):
    _decision(action)


@app.command()
def mode(value: str | None = typer.Argument(None), scope: str | None = None):
    _print(_skills(scope).mode(value))


@app.command()
def learn(scope: str | None = None, use_model: bool = False, resume: bool = False):
    _print(_skills(scope).learn(use_model=use_model, resume=resume))


@app.command()
def assign(task_key: str, slug: str, scope: str | None = None):
    _print(_skills(scope).assign(task_key, slug))


@app.command()
def suggest(
    task_key: str, step: list[str] = typer.Option(...), check: list[str] = typer.Option(...), scope: str | None = None
):
    from uuid import uuid4

    _print(_skills(scope).record(str(uuid4()), "user", task_key, "success", step, check, hint=True))


@app.command("forget-event")
def forget_event(event_id: str, scope: str | None = None):
    _skills(scope).remove_event(event_id)


@app.command("export")
def export_skills(scope: str | None = None):
    _print(_skills(scope).export())


@app.command("import")
def import_skills(path: Path, scope: str = typer.Option(...)):
    _print(_skills(scope).import_drafts(json.loads(path.read_text(encoding="utf-8"))))
