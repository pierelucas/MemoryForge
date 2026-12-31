<p align="center">
  <picture>
    <source media="(prefers-color-scheme: dark)" srcset="docs/assets/logo-dark.svg">
    <img src="docs/assets/logo-light.svg" alt="MemoryForge" width="360">
  </picture>
</p>

<p align="center">
  <strong>Project memory and reusable skills for coding agents</strong><br>
  Share decisions across repositories, keep local conventions in their own repo,<br>
  and review what your agents learn. SQLite stores everything locally.

</p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/license-MIT-ff7a1a"></a>
  <img alt="Python 3.10+" src="https://img.shields.io/badge/python-3.10%2B-3776ab">
  <img alt="MCP: stdio and HTTP" src="https://img.shields.io/badge/MCP-stdio%20%7C%20HTTP-14161b">
</p>

<p align="center"><a href="README.de.md">Deutsche Anleitung</a></p>

![Search results within a project in the dark theme](docs/screenshots/search.png)

> **Development version** · This guide covers the changes since 0.6.0. Before upgrading an existing installation, [back up your data and review the migration steps](docs/PROJECT_RELEASE.md). HTTP clients must now supply a scope. Global results are opt-in.

[Quickstart](#quickstart) · [Project setup](#project-setup) · [Agents and MCP](#agents-and-mcp) · [Skills](#learning-and-reviewing-skills) · [CLI](#cli)

## What belongs where?

Suppose your shop has an API, a storefront and a folder of specifications. Save “All prices use EUR” once for the shop. Both repositories and the specifications folder can find it. Keep the database migration procedure in the API repository. An agent working on the storefront will only see the shared decision.

## Features

- **Project memory.** Link repositories and ordinary folders. Linked Git worktrees share one repository identity.
- **Skill learning.** Two verified successes in distinct sessions can produce a draft. Review the evidence, approve a version or restore a previous one as a draft.
- **Agent access.** OpenCode, Cursor and Claude Code can use 13 MCP tools over stdio or HTTP. The CLI and bilingual notebook use the same local database.
- **Session context.** `memory_brief` collects persona, preferences, pinned facts and recent notes. Hybrid search combines SQLite FTS5 with local embeddings.
- **Data ownership.** Inspect the Markdown vault, export approved skills or back up the full database. Search works without an external model.

## Quickstart

Requirements: Python 3.10+, [uv](https://docs.astral.sh/uv/), Git for repository detection.

```bash
git clone https://github.com/pierelucas/MemoryForge.git
cd MemoryForge
./install.sh                 # installs uv if missing, then memoryforge with local embeddings
memoryforge                  # starts the local service and prints the URL
```

Connect your agent. `connect` prints a ready config and the instructions to paste into your project rules. It writes no files.

```bash
memoryforge connect opencode   # or: cursor, claude, http
```

Store and find a first fact:

```bash
memoryforge add --scope global "Prefer pnpm over npm."
memoryforge search --scope global "pnpm"
```

`./install.sh --minimal` skips fastembed and onnxruntime; search then runs on the hash embedder plus full text. With pip: `pip install 'memoryforge[embed]'` or plain `pip install memoryforge` for the minimal install. Adding the extra later: install it, then run `memoryforge reembed`.

The notebook runs at <http://127.0.0.1:4737/>. `./install.sh --yes --service` also installs a login service (systemd on Linux, launchd on macOS). On Windows, run `memoryforge serve` in the foreground. To keep the Linux service running without a login, run `loginctl enable-linger "$USER"` once.

## How it works

```mermaid
flowchart LR
  A[Agent via MCP<br/>stdio or HTTP] --> S
  C[CLI] --> S
  N[Notebook<br/>FastAPI + Jinja] --> S
  S[MemoryService<br/>redact · scope · rank] --> D[(SQLite<br/>FTS5 + vectors)]
  S -. optional .-> L[OpenAI-compatible model]
  D --> V[Markdown vault<br/>projection, read-only]
```

SQLite is the source of truth. The vault under the data directory is rewritten when a memory changes; editing a file does not change memory.

| Layer | File | Role |
|---|---|---|
| Identity | `IDENTITY.md` | name, vibe, mark. Evergreen. Not a fact. |
| Voice | `SOUL.md` | tone and boundaries. Project wins over global. |
| Profile | `USER.md` | evergreen preferences, written as directives |
| Durable | `MEMORY.md` | evergreen facts, decisions, conventions, lessons |
| Daily | `memory/YYYY-MM-DD.md` | working notes, 30-day half-life |
| Review | `DREAMS.md` | dream diary, not searched, not injected |
| Skills | `skills/<slug>/SKILL.md` | active, approved instructions for this scope |

## Project setup

A scope identifies where a write goes. Reads can also include the linked workspace.

| Current context | Default write target | Default search results |
|---|---|---|
| Linked repository or worktree | `project:host/owner/repo` | Repository and workspace |
| Registered Git repository without an origin | `project:local/<uuid>` | Local repository and linked workspace |
| Registered folder without Git | `workspace:<uuid>` | Workspace only |
| Explicit `global` | `global` | Global only |
| Unknown folder or missing HTTP scope | Selection required | No automatic search |

### Project folder without Git

Confirm once in the project directory. Subfolders inherit the workspace. Repeating the command keeps the existing binding. To separate a nested folder, use `project create` and `project bind-root` explicitly.

```bash
memoryforge project init "Concepts"
memoryforge context show
memoryforge skill search "report" --across-scopes
```

Extended search returns up to three active guides, local matches first. Other projects expose titles, descriptions, triggers and origin. Steps require a separate `skill_get` in the owning scope. Memory visibility, learning mode and write targets stay unchanged. For HTTP, pass the printed workspace scope.

### Link multiple repositories

Run this example in a parent folder containing two Git checkouts, `api` and `web`, and an ordinary directory, `concepts`. Confirm each binding after checking the preview.

```bash
id=$(memoryforge project create Shop)
memoryforge project bind-root "$id" ./concepts
memoryforge project bind-repo "$id" ./api
memoryforge project bind-repo "$id" ./web
memoryforge add --scope "workspace:$id" "All prices use EUR."
(cd api && memoryforge context show)
(cd web && memoryforge search EUR)
(cd concepts && memoryforge search EUR)
```

Both searches should return the shared decision. To include global facts, use `memoryforge search EUR --include-global` or MCP `include_global=true`. Use `memoryforge list --scope all` for a read-only overview.

Search combines cosine similarity (72 %) and BM25 full text (28 %), weighted by importance and, for daily notes, by age. A keyword hit always counts; a hit that only the vector index found must clear a similarity floor and stay close to the best hit. Without `fastembed` (minimal install), a hash embedder plus full text keeps search working with weaker recall; `doctor --check` notes it.

> **To verify with real data:** the vector floor (0.6) and window (0.08) for BGE-small, and 0.35 for the hash embedder, were tuned on a small mixed English/German sample (`SIMILARITY` in `src/memoryforge/embed.py`). They are a heuristic until checked against real memories.

## Agents and MCP

With stdio, the client launches MemoryForge. If the process starts in the project directory, MemoryForge can derive the scope from the Git remote. MCP and the notebook use the same local database.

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

`connect` prints the command with absolute paths, so GUI apps without your shell `PATH` find it. Older OpenCode configs use `"mcp": {"memoryforge": {"type": "local", "command": [...], "enabled": true}}` without `servers`.

Copy this template into your project's agent instructions, for example `AGENTS.md`, `CLAUDE.md`, or a rule in `.cursor/rules`.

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

| Tool | Use |
|---|---|
| `context_resolve` | resolve the write target and readable scopes |
| `skill_search` | find up to three active guides |
| `skill_get` | read an approved version |
| `skill_record_outcome` | submit a structured outcome |
| `memory_brief` | session start: read `card` first. Persona, directives, standing facts, recent notes |
| `memory_persona_set` | set `identity` or `soul` for a scope. Empty text clears it |
| `memory_search` | meaning plus full text |
| `memory_add` | store a durable fact |
| `memory_note` | store a daily note; dreaming may promote it later |
| `memory_update` | update text in its owning scope |
| `memory_list` | active rows |
| `memory_pin` | pin or unpin |
| `memory_forget` | hide a row |

A client that cannot start a process uses HTTP at `http://127.0.0.1:4737/mcp` (`memoryforge connect http`) after `memoryforge serve --detach`.

## Learning and reviewing skills

A skill is a versioned guide. MemoryForge never executes its steps. A host must submit structured outcomes for learning. Use independent checks before setting `verified=true`. The service trusts this flag and cannot verify an external task itself. Never send raw logs, credentials or conversations.

Choose the repository or a registered folder first. A local repository without an origin needs `project bind-repo`. Confirm a changed origin explicitly. Use `project unbind <repo-scope-or-folder>` to detach without removing data. Rename or archive by project ID. The CLI handles local paths. HTTP clients send only scopes. Pass `repo_scope` alongside a shared memory target for repository work. Use the owning scope for version feedback. An unknown context requires an explicit selection. Older clients that relied on global fallback should send `scope="global"` deliberately.

Continue in the same shell so `$id` still identifies Shop. Propose a guide in the API checkout and inspect it in **Skills** or the CLI.

```bash
cd api
memoryforge skill suggest review-report --step "Read totals" --check "Compare with source"
memoryforge skill review
memoryforge skill show review-report 1
# Replace 1 1 with the displayed version and revision.
memoryforge skill approve review-report 1 1 --reason "Checked against source"
guide=$(mktemp)
memoryforge skill export > "$guide"
memoryforge skill import "$guide" --scope "workspace:$id"
rm -- "$guide"
cd ..
```

- `review` is the default. Two verified successes from different sessions within 30 days produce a draft. Two consecutive verified failures in different sessions suspend that version. A human proposal can create a draft immediately.
- `memoryforge skill mode autonomous` trusts reports from connected agents in this scope. Matching successes in two sessions within 30 days activate a new guide or revision. Both updates must identify the active version. Two consecutive failures in distinct sessions suspend it. Conflicts, suspended skills and model proposals require review. `skill_get.evaluation` counts sessions by outcome, separating self-reports from results marked verified. Clients supply session IDs and verification claims. MemoryForge does not run the checks. Return to manual review with `memoryforge skill mode review`.
- `skill mode off` stops collection for that scope. `skill mode auto` only activates an exact built-in read-only recipe for a new skill. The initial catalog contains `review-status`. Free text and generated content require review.
- Use `skill reject`, `disable` or `rollback` with the same slug, version, revision and reason arguments as approval. A rollback is a new draft. Use `skill forget-event EVENT_ID` to remove evidence and suspend dependent active guides.
- Eligible jobs normally run when feedback arrives. For deferred work, run `skill learn`. Use `--use-model` only if the configured provider may receive the sanitized guide. A failed request stays pending. Use `skill assign TASK SLUG` to resolve ambiguous matches.
- Skill JSON carries active guides only. Import creates drafts. ZIP includes versions, local paths and evidence even without API keys. After restore, confirm local bindings and run `skill learn --resume` in each intended scope. Scope deletion also removes skill history. Removing a workspace detaches its repositories and keeps their contents.

## Notebook

The notebook follows the operating system's light or dark theme. Its main forms also work without JavaScript.

![Project notebook with the memory form and a saved entry](docs/screenshots/notebook.png)

| | |
|---|---|
| **Sidebar** | the scope list. **All** shows everything, **Global** only global facts. |
| **Layer tabs** | durable facts, daily notes, and the dream diary. |
| **Remember** | stores one fact in the selected scope. **Other scope** creates a new one; a git URL is normalized. |
| **Pin / Forget / Edit** | pin keeps a fact on the session card; forget hides it (the row stays); edit replaces the text and can move it to another scope. |
| **Skills** | inspect evidence, compare versions and approve or reject drafts. |
| **Persona** | identity and voice per scope, with a live preview of the session card. |
| **Files** | the Markdown projection. Read-only. |
| **Settings** | model, language, connection test, dreaming, backup download. |

Keys: `/` focuses search, Ctrl+Enter or Cmd+Enter submits the note you are typing.

**Delete scope** on a project page removes that scope after a confirmation page: memories (also forgotten ones), dreams, persona, and vault files, from the database and from disk. **All** is a view, **Global** a scope that stays; neither can be deleted. **Reset** on the Global page clears Global. Existing backups are not rewritten.

<p align="center"><img src="docs/screenshots/mobile.png" alt="The notebook on a phone" width="300"></p>

## CLI

```bash
memoryforge                       # start the service if it is down, print the URL
memoryforge ui                    # open the notebook
memoryforge serve [--detach]      # foreground or background
memoryforge stop
memoryforge connect opencode      # client config + agent instructions
memoryforge doctor [--check]      # paths, counts; --check exits 1 on problems

memoryforge add "Prefer pnpm over npm."
memoryforge add --scope global "Answers may be in German."
echo "a fact" | memoryforge add -
memoryforge note "Checked the port today."      # daily note, no model call
memoryforge search "package manager" [--scope global]
memoryforge list [--scope global]
memoryforge pin <id> [--off] [--scope global]
memoryforge forget <id> [--scope global]
memoryforge persona set soul "Be precise. No filler." --scope global

memoryforge dream [--scope global]    # needs the model
memoryforge vault                     # rewrite the Markdown projection
memoryforge reembed                   # after changing the embedding model
memoryforge scrub [--apply]           # find and redact stored secrets
memoryforge export -o memories.json
memoryforge import memories.json
memoryforge backup [--without-secrets] [-o file.zip]
memoryforge restore file.zip
```

The CLI and the notebook follow `ui.lang` (`en` or `de`). Missing, unknown, or unreadable: English.

## Configuration

`~/.config/memoryforge/config.toml` (mode `0600`):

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

`memoryforge config set section.field value`, `memoryforge config show` (masks the key). Booleans: `true`, `false`, `ja`, `nein`, `an`, `aus`. `ui.lang` takes `en` or `de`.

| Path | Default |
|---|---|
| Config | `~/.config/memoryforge/config.toml` |
| Database | `~/.local/share/memoryforge/memory.db` |
| Vault | `~/.local/share/memoryforge/vault/` |
| Service log | `~/.local/share/memoryforge/serve.log` |

| Variable | Effect |
|---|---|
| `XDG_CONFIG_HOME`, `XDG_DATA_HOME` | replace the roots above |
| `MEMORYFORGE_CONFIG_DIR`, `MEMORYFORGE_DATA_DIR` | replace the two directories directly |
| `MEMORYFORGE_EMBED=hash` | use the offline hash embedder |
| `MEMORYFORGE_MCP_DETECT=0` | stdio MCP: do not read the git remote |

### Model

Off is the default; `add` then stores the text as written. On: a short sentence with no close neighbor is still stored as written. Longer notes, and notes that sit next to a similar fact, go to the model. If the API fails, the original text is stored anyway. Search never calls the API.

Providers: DeepSeek, OpenCode Go, OpenAI, OpenRouter, xAI, Groq, Mistral, Gemini, Cerebras, Together, Fireworks, Moonshot, DashScope, GitHub Models, Hugging Face, NVIDIA, Ollama, LM Studio, and any other OpenAI-compatible API. Choosing a provider fills the API base; the model menu loads the provider's ids. OpenCode Go and OpenRouter publish their catalogs without a key, Ollama and LM Studio need none. A stored key is only sent to the saved API base or the provider's default. Leave `thinking` off for extraction.

```bash
memoryforge config models --live
memoryforge config set llm.enabled true
memoryforge config set llm.provider opencode-go
memoryforge config set llm.api_key sk-...
```


Dreaming, with the model on, runs three phases: light (stage near-duplicates), REM (one review sentence, marked as reflection), deep (merge duplicates, promote a qualified daily note verbatim). The diary lands in `DREAMS.md`. With the model off, dreaming changes nothing.

The embedding model is separate from the chat model. After changing `embed.model`, run `memoryforge reembed`; `doctor --check` reports vectors that do not match.

## Security and privacy

- **Local only by default.** The service binds to `127.0.0.1`. There is no authentication on that port; do not bind it to a shared network.
- **Browser guard.** On loopback the notebook rejects foreign `Host` headers (DNS rebinding) and cross-site form posts. Pages send a strict Content-Security-Policy, `frame-ancestors 'none'`, `X-Frame-Options: DENY`, `nosniff`, and a `same-origin` referrer policy (nothing is sent to other sites; `no-referrer` would make browsers send `Origin: null` on form posts).
- **Redaction before storage.** `api_key=…` and `*_TOKEN=…` style assignments, bearer headers, passwords in URLs, private keys, and token shapes of OpenAI, Anthropic, GitHub, GitLab, Slack, AWS, Google, Stripe, Hugging Face, npm, xAI, and JWTs. False positives are accepted on purpose. Do not put secrets in memory anyway.
- **Clean up old data.** `memoryforge scrub` lists stored texts that the current rules would redact (ids only, never the text); `--apply` redacts them in place, including forgotten rows, dreams, and personas, and rewrites the database file so no old copy stays in free pages, the WAL, or the full-text index. Backups and exports made earlier still contain the values: rotate affected keys.
- **Private files.** Config and backups are `0600`, new data directories `0700`. `doctor --check` reports loose permissions.

## Move to another machine

```bash
memoryforge backup                                # includes the API key
memoryforge backup --without-secrets -o ~/merk.zip
```

The zip holds `manifest.json`, `config.toml`, and `memory.db` (an SQLite backup, not a live WAL). Program, model cache, and logs are not included. With the key, the archive holds it in plain text: do not send that file around.

On the new machine:

```bash
./install.sh --restore memoryforge-backup-20261019-1504.zip
# or, with the command already installed:
memoryforge restore memoryforge-backup-20261019-1504.zip
```

Close any MCP clients that are using the database before restoring. The CLI stops the notebook service and validates the archive, configuration and SQLite database before installation. If an interruption occurs after SQLite commits, the next launch finishes installing the matching configuration. Run `memoryforge vault` if a projection repair is reported and `memoryforge reembed` if the embedding model differs. The notebook offers backups under **Settings → Move**.

## Uninstall

```bash
./uninstall.sh            # remove the service and the command, keep the data
./uninstall.sh --purge    # also remove config and database
```

The script leaves `uv` and your agent configs untouched; remove the `memoryforge` entry there yourself. By hand: `memoryforge stop`, `uv tool uninstall memoryforge`, `rm -rf ~/.config/memoryforge ~/.local/share/memoryforge`, and on Linux `systemctl --user disable --now memoryforge`.

## Development

See [Contributing](CONTRIBUTING.md) for the mandatory branch, worktree and pull request workflow. The [project memory and skills plan](docs/PROJECT_MEMORY_SKILLS.md) documents the implementation and acceptance criteria.

```bash
uv venv
source .venv/bin/activate
uv pip install -e ".[dev]"    # add ,embed for local semantic search
pytest                       # forces the hash embedder, never touches your real data
ruff check src tests scripts
uv build
memoryforge serve
```

| Path | Contents |
|---|---|
| `src/memoryforge/` | package: `cli.py`, `service.py`, `db.py`, `server.py`, `mcp_server.py`, `vault.py`, `safety.py`, `health.py`, `connect.py` |
| `src/memoryforge/templates/`, `static/` | notebook (Jinja, plain CSS and JS, no build step) |
| `tests/` | pytest suite |
| `docs/assets/` | logo (SVG, PNG); rebuild the SVGs with `scripts/build_logo.py` |

## Project documentation

- [Architecture](docs/ARCHITECTURE.md) explains the entry points, storage, and data flow.
- [Design](Design.md) defines the notebook's Primer-inspired visual and accessibility standards.
- [Audit](docs/AUDIT.md) records the findings and verification baseline.
- [Build plan](BUILD_PLAN.md) tracks implementation and acceptance.
- [Agent instructions](AGENTS.md) apply to work on this repository.

## Upgrade notes

Review the [release checks and rollback procedure](docs/PROJECT_RELEASE.md) before upgrading. Existing repository scopes keep their keys. Reconfirm local paths after restoring a backup. A backup can contain local paths, private memory and skill evidence even if you exclude API keys.

On Linux with a default uv tool installation, check out the revision you trust and close MCP clients. Run the preview first. The second command installs this checkout and updates OpenCode's AGENTS.md. Omit `--opencode` to leave it untouched. Add `--minimal` to skip local embedding dependencies.

```bash
./scripts/activate.sh
./scripts/activate.sh --apply --opencode
```

The helper stops and restarts an active systemd user service. Stop standalone servers yourself. It tests a restore and migration in a temporary profile before replacing the tool. Keep the private backup printed by the script (under `~/.local/state/memoryforge/upgrades` by default) until you verify the upgrade. Temporary copies are removed on exit. To adopt existing instructions, put `<!-- memoryforge:start -->` and `<!-- memoryforge:end -->` on separate lines around just the MemoryForge section. Other instructions stay intact. Reopen MCP clients afterwards.

## Changelog

See [CHANGELOG.md](CHANGELOG.md).

## License

MIT. See [LICENSE](LICENSE). The bundled fonts Fraunces and Source Sans 3 are under the SIL Open Font License 1.1; see [`src/memoryforge/static/fonts/`](src/memoryforge/static/fonts/README.md).
