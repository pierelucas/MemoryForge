import pytest


@pytest.fixture(autouse=True)
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("MEMORYFORGE_CONFIG_DIR", str(tmp_path / "config"))
    monkeypatch.setenv("MEMORYFORGE_DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("MEMORYFORGE_EMBED", "hash")
    monkeypatch.delenv("MEMORYFORGE_DEMO", raising=False)
    from memoryforge.service import reset

    reset()
    yield
    reset()


@pytest.fixture
def scope_tree(tmp_path, monkeypatch):
    import subprocess

    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    repo = tmp_path / "api"
    linked = tmp_path / "linked"
    docs = tmp_path / "concepts"
    docs.mkdir()
    subprocess.run(["git", "init", "-q", str(repo)], check=True)

    def git(*args):
        subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "-c",
                "user.name=Test",
                "-c",
                "user.email=test@example.org",
                "-c",
                "commit.gpgsign=false",
                *args,
            ],
            check=True,
        )

    git("commit", "-q", "--allow-empty", "-m", "fixture")
    git("worktree", "add", "-q", "--detach", str(linked))
    return repo, linked, docs, git


# P2 will consume these cases against the resolver. None means selection required.
@pytest.fixture(
    params=[
        ("bound-api", "api", ("api", "shop")),
        ("bound-web", "web", ("web", "shop")),
        ("unbound", "repo", ("repo",)),
        ("registered-local", "local", ("local", "shop")),
        ("registered-root", "shop", ("shop",)),
        ("explicit-project", "shop", ("shop",)),
        ("explicit-global", "global", ("global",)),
        ("unknown-root", None, ()),
        ("unregistered-local", None, ()),
        ("http-no-context", None, ()),
        ("conflicting-bindings", None, ()),
        ("git-timeout", None, ()),
    ]
)
def resolution_case(request):
    return request.param
