from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

_REMOTE_SCHEMES = {"http", "https", "ssh", "git", "git+ssh"}


def _clean_path(path: str) -> str:
    cleaned = re.sub(r"/+", "/", path.strip()).strip("/")
    if cleaned.lower().endswith(".git"):
        cleaned = cleaned[: -len(".git")].rstrip("/")
    return cleaned


def _join(host: str, path: str) -> str:
    host = host.strip().lower()
    cleaned = _clean_path(path)
    return f"{host}/{cleaned}" if cleaned else host


def normalize_remote(url: str) -> str:
    text = url.strip()
    if not text:
        return ""
    if "://" not in text:
        # git@host:path and user:secret@host/path both carry credentials.
        if "@" in text:
            text = text.rsplit("@", 1)[1]
        scp = re.match(r"^([^:/\s]+):(.+)$", text)
        if scp:
            return _join(scp.group(1), scp.group(2))
        return _clean_path(text)
    try:
        parsed = urlsplit(text)
    except ValueError:
        return _clean_path(text)
    if parsed.scheme.lower() in _REMOTE_SCHEMES:
        return _join(parsed.hostname or "", parsed.path)
    return _clean_path(text)


def _lower_host(path: str) -> str:
    """Hosts are case-insensitive. GitHub.com and github.com are one scope."""
    head, sep, tail = path.partition("/")
    return head.lower() + sep + tail


def _looks_remote(text: str) -> bool:
    lowered = text.lower()
    if lowered.startswith(("git@", "http://", "https://", "ssh://", "git://", "git+ssh://")):
        return True
    return False


def normalize_scope(scope: str | None) -> str:
    if scope is None:
        return ""
    text = scope.strip()
    if text.lower() in {"", "all", "*"}:
        return ""
    if text.lower() == "global":
        return "global"
    if text.lower().startswith("project:"):
        rest = text.split(":", 1)[1].strip()
        if _looks_remote(rest) or "@" in rest:
            rest = normalize_remote(rest)
        cleaned = _lower_host(_clean_path(rest))
        return "project:" + cleaned if cleaned else ""
    if _looks_remote(text):
        return "project:" + normalize_remote(text)
    return text


def detect_scope(cwd: Path | None = None) -> str:
    folder = cwd or Path.cwd()
    try:
        out = subprocess.run(
            ["git", "-C", str(folder), "remote", "get-url", "origin"],
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "global"
    remote = (out.stdout or "").strip()
    if out.returncode != 0 or not remote:
        return "global"
    return "project:" + normalize_remote(remote)


def scope_label(scope: str) -> str:
    if scope == "global":
        return "Global"
    if scope.startswith("project:"):
        rest = scope.split(":", 1)[1]
        name = rest.rstrip("/").split("/")[-1] or rest
        return name
    return scope


def scope_path_label(scope: str) -> str:
    """Full path without the host, so equal repository names stay distinct."""
    if scope == "global":
        return "Global"
    if scope.startswith("project:"):
        rest = scope.split(":", 1)[1].strip("/")
        parts = rest.split("/", 1)
        return parts[1] if len(parts) == 2 and parts[1] else rest
    return scope


class ScopeError(ValueError):
    def __init__(self, code: str):
        self.code = code
        super().__init__(code)


@dataclass(frozen=True)
class Context:
    repo_scope: str | None
    project_scope: str | None
    write_scope: str
    read_scopes: tuple[str, ...]
    reason: str

    @property
    def skill_scope(self) -> str:
        if self.write_scope == "global":
            raise ScopeError("scope_invalid")
        return self.repo_scope or self.write_scope


def _inside_git(path: Path) -> bool:
    ceilings = set(os.environ.get("GIT_CEILING_DIRECTORIES", "").split(os.pathsep))
    for parent in (path, *path.parents):
        if parent != path and str(parent) in ceilings:
            break
        marker = parent / ".git"
        if marker.is_file() or marker.is_symlink() or (marker / "HEAD").exists():
            return True
    return False


def resolve(bindings, scope=None, *, cwd=None, repo_scope=None, include_global=False) -> Context:
    """Only trusted local callers supply cwd. A missing HTTP target has no fallback."""
    if isinstance(scope, Context):
        return scope
    if (scope is not None and not isinstance(scope, str)) or (repo_scope is not None and not isinstance(repo_scope, str)):
        raise ScopeError("scope_invalid")
    if repo_scope is not None and not normalize_scope(repo_scope):
        raise ScopeError("scope_invalid")
    target = normalize_scope(scope)
    if scope is not None and not target:
        raise ScopeError("scope_invalid")
    if any(re.match(r"^project:\s*(?:[/\\]|[a-z]:)", value.strip(), re.I)
           for value in (scope, repo_scope) if value):
        raise ScopeError("scope_invalid")
    repo = normalize_scope(repo_scope) or None
    project = None
    reason = "explicit"
    try:
        if cwd is not None and not target and not repo:
            path = Path(cwd).resolve(strict=True)
            root = bindings.root(path)
            if _inside_git(path):
                binding = bindings.repo(path)
                if not binding:
                    raise ScopeError("scope_required")
                if root and binding.project_id and root.project_id != binding.project_id:
                    raise ScopeError("scope_conflict")
                repo = binding.key
                reason = "git"
            elif root:
                target = root.project_scope
                reason = "root"
        if target.startswith("project:"):
            if repo and repo != target:
                raise ScopeError("scope_conflict")
            repo = target
        if repo:
            if not re.fullmatch(r"project:[^/\s\\?#@]+(?:/[^/\s\\?#@]+)+", repo) or any(
                part in (".", "..") for part in repo[8:].split("/")
            ):
                raise ScopeError("scope_invalid")
            project = bindings.by_scope(repo).project_scope
            target = target or repo
        if not target:
            raise ScopeError("scope_required")
        if target.startswith("workspace:"):
            if repo and project != target:
                raise ScopeError("scope_conflict")
            if not bindings.active(target[10:]):
                raise ScopeError("scope_invalid")
            project = target
        elif target not in (repo, "global"):
            raise ScopeError("scope_invalid")
    except ScopeError:
        raise
    except (OSError, ValueError, RuntimeError) as exc:
        raise ScopeError("scope_conflict") from exc
    reads = [target]
    if target == repo and project:
        reads.append(project)
    if include_global and target != "global":
        reads.append("global")
    return Context(repo, project, target, tuple(reads), reason)
