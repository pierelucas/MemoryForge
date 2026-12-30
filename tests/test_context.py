import subprocess

import pytest

from memoryforge.scope import ScopeError
from memoryforge.service import get_service


def test_context_matrix(resolution_case, scope_tree, monkeypatch):
    case, write, reads = resolution_case
    repo, linked, docs, git = scope_tree
    service = get_service()
    b = service.bindings
    shop = service.create_project("Shop")
    keys = {"shop": "workspace:" + shop, "global": "global", "repo": "project:github.com/acme/free"}
    args = {"cwd": linked}
    if case.startswith("bound-"):
        name = case.split("-")[1]
        git("remote", "add", "origin", f"git@github.com:acme/{name}.git")
        keys[name] = b.confirm(b.preview_repo(repo, shop)).key
    elif case == "unbound":
        args = {"scope": keys["repo"]}
    elif case == "registered-local":
        keys["local"] = b.confirm(b.preview_repo(repo, shop)).key
    elif case in ("registered-root", "unknown-root"):
        if case == "registered-root":
            b.confirm(b.preview_root(docs, shop))
        args = {"cwd": docs}
    elif case.startswith("explicit-"):
        args = {"scope": keys[write]}
    elif case == "http-no-context":
        args = {}
    elif case == "conflicting-bindings":
        b.confirm(b.preview_repo(repo, shop))
        b.confirm(b.preview_root(linked, service.create_project("Other")))
    elif case == "git-timeout":

        def timeout(*args, **kwargs):
            raise subprocess.TimeoutExpired("git", 3)

        monkeypatch.setattr(subprocess, "run", timeout)
    if write is None:
        with pytest.raises(ScopeError):
            service.context(**args)
    else:
        ctx = service.context(**args)
        assert ctx.write_scope == keys[write]
        assert ctx.read_scopes == tuple(keys[key] for key in reads)


def test_shared_search_and_write_isolation(scope_tree):
    repo, _, _, git = scope_tree
    git("remote", "add", "origin", "git@github.com:acme/api.git")
    s = get_service()
    b = s.bindings
    shop = s.create_project("Shop")
    api = b.confirm(b.preview_repo(repo, shop)).key
    shared = "workspace:" + shop
    web = "project:github.com/acme/web"
    other = s.add("Currency", scope=web)["memories"][0]["id"]
    s.pin(other)
    s.add("Currency EUR", scope=shared)
    s.note("Shared notes", scope=shared)
    s.set_persona(shared, "identity", "Shop")
    s.set_persona(api, "soul", "Brief")
    s.set_persona("global", "soul", "Hidden")
    ctx = s.context(cwd=repo)
    assert s.search("Currency", scope=ctx, record=True, limit=1)[0]["scope"] == shared
    assert s.store.get(other)["recalls"] == 0
    brief = s.brief(ctx)
    assert brief["persona"]["project"] == {"identity": "Shop", "soul": "Brief"}
    assert "Hidden" not in brief["card"]
    assert brief["daily"][0]["scope"] == shared
    for action in (
        lambda: s.update(other, "X", ctx),
        lambda: s.forget(other, scope=ctx),
        lambda: s.pin(other, False, scope=ctx),
    ):
        with pytest.raises(KeyError):
            action()
    assert s.store.get(other)["pinned"]
    assert s.add("Currency EUR", scope=ctx)["memories"][0]["scope"] == api
    assert s.context(shared, repo_scope=api).skill_scope == api
    with pytest.raises(ScopeError):
        s.context("workspace:" + s.create_project("Foreign"), repo_scope=api)


def test_unbound_git_boundary_and_symlinks(scope_tree, tmp_path):
    repo, _, docs, git = scope_tree
    s = get_service()
    b = s.bindings
    b.confirm(b.preview_root(tmp_path, s.create_project("Parent")))
    with pytest.raises(ScopeError):
        s.context(cwd=repo)
    git("remote", "add", "origin", "git@github.com:acme/api.git")
    assert s.context(cwd=repo).project_scope is None
    child = s.create_project("Child")
    b.confirm(b.preview_root(docs, child))
    link = docs / "out"
    link.symlink_to(repo, target_is_directory=True)
    assert s.context(cwd=link).project_scope is None
