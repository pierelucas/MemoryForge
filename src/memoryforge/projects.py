"""Local project registry. No implicit registration and no changes to memory rows."""

from __future__ import annotations

import os
import sqlite3
import subprocess
import uuid
from dataclasses import dataclass
from pathlib import Path

from memoryforge.db import Store, utc_now
from memoryforge.scope import normalize_remote, normalize_scope


@dataclass(frozen=True)
class Binding:
    key: str
    project_id: str | None
    archived: bool = False

    @property
    def project_scope(self) -> str | None:
        return "workspace:" + self.project_id if self.project_id else None


@dataclass(frozen=True)
class Change:
    kind: str
    path: str
    target: str | None
    current: Binding
    previous: Binding | None
    counts: dict[str, dict[str, int]]
    common_dir: str | None
    pending: bool


def _directory(path: Path) -> Path:
    resolved = path.resolve(strict=True)
    if not resolved.is_dir():
        raise NotADirectoryError(path)
    return resolved


def _repository(path: Path) -> tuple[str, str | None]:
    # An inherited Git hook environment must not select a different checkout.
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_") or k == "GIT_CEILING_DIRECTORIES"}

    def git(*args: str) -> str:
        try:
            return subprocess.run(
                ["git", "-C", str(path), *args],
                env=env,
                capture_output=True,
                text=True,
                timeout=3,
                check=True,
            ).stdout.rstrip("\n")
        except (OSError, subprocess.SubprocessError) as exc:
            raise ValueError("Cannot determine repository identity") from exc

    common = git("rev-parse", "--path-format=absolute", "--git-common-dir")
    if not common or not Path(common).is_absolute():
        raise ValueError("Missing common Git directory")
    key = str(_directory(Path(common)))
    if "origin" not in git("remote").splitlines():
        return key, None
    raw = git("remote", "get-url", "origin")
    if "://" in raw and raw.split("://", 1)[0].lower() not in {"https", "http", "ssh", "git", "git+ssh"}:
        raise ValueError("Unsupported Git origin")
    remote = normalize_remote(raw)
    scope = normalize_scope("project:" + remote)
    if (
        not remote
        or "/" not in remote
        or remote.casefold().startswith("local/")
        or any(c in remote for c in "@?#\r\n")
        or any(part in {".", ".."} for part in remote.split("/"))
        or "://" in remote
        or scope.casefold().startswith("project:local/")
    ):
        raise ValueError("Invalid or reserved Git origin")
    return key, scope


def _binding(conn: sqlite3.Connection, key: str, *, root: bool) -> Binding:
    table, column = ("project_roots", "canonical_path") if root else ("repo_bindings", "repo_scope")
    row = conn.execute(
        f"SELECT project_id, archived_at FROM {table} JOIN projects ON id=project_id WHERE {column}=?",
        (key,),
    ).fetchone()
    return Binding(key, row[0], row[1] is not None) if row else Binding(key, None)


def _pending(conn: sqlite3.Connection, kind: str, path: str) -> bool:
    return conn.execute("SELECT 1 FROM pending_paths WHERE kind=? AND path=?", (kind, path)).fetchone() is not None


def _active(binding: Binding) -> Binding:
    if binding.archived:
        raise ValueError("Archived project requires explicit reassignment or detachment")
    return binding


class ProjectBindings:
    """Preview and confirm each local operation. A None root target removes an exact binding.

    Changing a checkout's origin never detaches the old scope globally. Other clones
    may still use it. Use preview_detach_repo for that separate operation.
    """

    def __init__(self, store: Store):
        self.store = store

    def init_folder(self, path: Path, name: str) -> str:
        """Create both records atomically. Never replace or shadow an existing binding."""
        from memoryforge.scope import ScopeError, _inside_git

        directory = _directory(path)
        if _inside_git(directory):
            raise ScopeError("scope_conflict")
        with self.store.registry_transaction(write=True) as conn:
            for parent in (directory, *directory.parents):
                key = str(parent)
                binding = _binding(conn, key, root=True)
                if _pending(conn, "root", key) or binding.archived:
                    raise ScopeError("scope_conflict")
                if binding.project_scope:
                    return binding.project_scope
            project_id = str(uuid.uuid4())
            conn.execute("INSERT INTO projects(id,name,created_at) VALUES (?,?,?)", (project_id, name, utc_now()))
            conn.execute("INSERT INTO project_roots(canonical_path,project_id) VALUES (?,?)", (str(directory), project_id))
            return "workspace:" + project_id

    def active(self, project_id: str) -> bool:
        with self.store.registry_transaction() as conn:
            return conn.execute("SELECT 1 FROM projects WHERE id=? AND archived_at IS NULL", (project_id,)).fetchone() is not None

    def by_scope(self, key: str) -> Binding:
        with self.store.registry_transaction() as conn:
            if key.startswith("project:local/") and not conn.execute(
                "SELECT 1 FROM local_repos WHERE id=?", (key.split("/", 1)[1],)
            ).fetchone():
                raise ValueError("Unregistered local repository")
            return _active(_binding(conn, key, root=False))

    def root(self, path: Path) -> Binding | None:
        directory = _directory(path)
        with self.store.registry_transaction() as conn:
            for parent in (directory, *directory.parents):
                binding = _binding(conn, str(parent), root=True)
                if binding.project_id:
                    if _pending(conn, "root", str(parent)):
                        raise ValueError("Restored root requires confirmation")
                    return _active(binding)
        return None

    def repo(self, path: Path) -> Binding | None:
        common, origin = _repository(_directory(path))
        with self.store.registry_transaction() as conn:
            row = conn.execute(
                "SELECT id, confirmed_scope FROM local_repos WHERE common_git_dir=?", (common,)
            ).fetchone()
            if _pending(conn, "repo", common):
                raise ValueError("Restored repository requires confirmation")
            if row:
                origin = origin or "project:local/" + row["id"]
                if origin != row["confirmed_scope"]:
                    raise ValueError("Origin changed. Confirm the new repository identity")
            return _active(_binding(conn, origin, root=False)) if origin else None

    def preview_root(self, path: Path, project_id: str | None) -> Change:
        # A moved folder must still be detachable by its old canonical key.
        key = str(_directory(path)) if project_id is not None else str(path.resolve(strict=False))
        return self._change("root", key, project_id)

    def preview_repo(self, path: Path, project_id: str) -> Change:
        if not project_id:
            raise ValueError("Missing target project")
        return self._change("repo", str(_directory(path)), project_id)

    def preview_detach_repo(self, repo_scope: str) -> Change:
        # Detach by scope even when the checkout was removed or its origin changed.
        return self._change("detach", repo_scope, None)

    def confirm(self, preview: Change) -> Binding:
        return self._change(preview.kind, preview.path, preview.target, preview)

    def _change(self, kind: str, path: str, target: str | None, expected: Change | None = None):
        root = kind == "root"
        common = None
        if kind == "repo" and target:
            common, origin = _repository(_directory(Path(path)))
        elif root:
            if target is not None and str(_directory(Path(path))) != path:
                raise ValueError("Root path changed")
        elif kind != "detach" or target is not None:
            raise ValueError("Invalid binding operation")

        with self.store.registry_transaction(write=expected is not None) as conn:
            if (
                target is not None
                and not conn.execute("SELECT 1 FROM projects WHERE id=? AND archived_at IS NULL", (target,)).fetchone()
            ):
                raise KeyError(target)

            previous = None
            key = path
            if kind == "repo":
                row = conn.execute(
                    "SELECT id, confirmed_scope FROM local_repos WHERE common_git_dir=?", (common,)
                ).fetchone()
                if row:
                    previous = _binding(conn, row["confirmed_scope"], root=False)
                # Allocate a new local ID only after explicit confirmation.
                key = origin or ("project:local/" + row["id"] if row else "")
            current = _binding(conn, key, root=root)
            if target is None and not current.project_id:
                raise KeyError(key)

            scopes = {"workspace:" + target} if target else set()
            for binding in (current, previous):
                if binding is not None:
                    if binding.project_scope:
                        scopes.add(binding.project_scope)
                    if not root and binding.key:
                        scopes.add(binding.key)
            counts = {scope: self.store.count_rows(conn, scope) for scope in sorted(scopes)}
            pending = _pending(conn, kind, common or path)
            change = Change(kind, path, target, current, previous, counts, common, pending)
            if expected is None:
                return change
            if expected != change:
                raise ValueError("Stale binding preview")

            if kind == "repo":
                local_id = row["id"] if row else str(uuid.uuid4())
                key = origin or "project:local/" + local_id
                conn.execute(
                    """INSERT INTO local_repos(common_git_dir,id,confirmed_scope) VALUES (?,?,?)
                       ON CONFLICT(common_git_dir) DO UPDATE SET confirmed_scope=excluded.confirmed_scope""",
                    (common, local_id, key),
                )
            table, column = ("project_roots", "canonical_path") if root else ("repo_bindings", "repo_scope")
            if target is None:
                conn.execute(f"DELETE FROM {table} WHERE {column}=?", (key,))
            else:
                conn.execute(
                    f"""INSERT INTO {table}({column},project_id) VALUES (?,?)
                        ON CONFLICT({column}) DO UPDATE SET project_id=excluded.project_id""",
                    (key, target),
                )
            if pending:
                conn.execute("DELETE FROM pending_paths WHERE kind=? AND path=?", (kind, common or path))
            return Binding(key, target)
