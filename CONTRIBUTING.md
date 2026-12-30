# Contributing to MemoryForge

Use one branch, one dedicated Git worktree and one pull request per independent change. This applies to people and agents, including documentation changes. Keep the tests and documentation for a change together. Never push directly to main.

| Prefix | Purpose |
| --- | --- |
| `feat/` | New behavior |
| `fix/` | Bug fix |
| `security/` | Security hardening |
| `docs/` | Documentation |
| `refactor/` | Internal restructuring |
| `test/` | Test coverage |
| `ci/`, `build/`, `chore/` | Automation, packaging or maintenance |

Use a short lowercase kebab-case description. Replace the example name throughout. Run the first block from the original checkout.

```bash
git status --short --branch
git worktree list
git fetch origin main
git worktree add --no-track -b feat/project-registry ../mf-project-registry origin/main
cd ../mf-project-registry
uv venv
source .venv/bin/activate
uv pip install -e ".[dev]"
```

Read [AGENTS.md](AGENTS.md) and the related tests before editing. Keep shared rules in the service or store. Use temporary data and synthetic examples. Never commit real vaults, credentials, database files or backups. Report sensitive vulnerabilities privately before publishing details.

## Verify and submit

Run these checks in the new worktree. Also run `uv build` for package changes. For notebook changes follow the browser setup in [CI](.github/workflows/ci.yml) and the [design checks](Design.md). For schema changes test an upgrade and isolated restore.

```bash
python -m pytest -q
ruff check src tests scripts browser_tests
git status --short
git add -p
# Stage intended new files individually with git add -- <path>.
git diff --cached --check
git diff --cached
git commit -m "feat: register project roots"
git push -u origin HEAD
gh pr create --base main --head feat/project-registry --web
gh pr view --json url,baseRefName,headRefName,state
```

Submit the browser form before verifying the PR. Agents can pass `--title` and `--body` instead of `--web`. Describe the problem, behavior, test results, compatibility and rollback. Include screenshots for visible changes. Keep review fixes on the same branch. After merge, check for uncommitted files and remove only your clean worktree from the original checkout with `git worktree remove ../mf-project-registry`.
