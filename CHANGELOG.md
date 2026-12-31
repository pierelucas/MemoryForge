# Changelog

All notable changes to this project are documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- Per-scope `autonomous` learning with versioned updates from matching session reports, failure suspension and per-version evaluation counts. Existing modes are preserved.

- `memoryforge project init NAME` registers a non-Git folder and its descendants in one transaction.
- Optional cross-project skill discovery in MCP (`across_scopes=true`), CLI (`--across-scopes`) and the notebook. Active results identify their source and prefer the current context.

- Shared workspaces, repository bindings, folder projects and stable identities across linked worktrees.
- Scoped skill proposals, evidence, human approvals, rollback, failure suspension and an opt-in read-only recipe.
- CLI and notebook review, MCP outcome reporting, versioned JSON interchange and generated skill guides.

### Changed

- Refreshed notebook counters, navigation and skill review controls in both themes.

- HTTP clients must provide a scope. Local clients need a known repository, registered folder or explicit selection. Repository searches include their workspace. Global reads require opt-in.
- Scope deletion includes skill history. Restored paths and pending jobs require confirmation. See the [upgrade and rollback notes](docs/PROJECT_RELEASE.md).

## [0.6.0] - 2026-12-09

### Added

- Light and dark notebook themes, keyboard focus improvements, and browser-based accessibility checks.
- Linux CI for Python 3.10 and 3.12 with package and notebook smoke tests.

### Fixed

- A failed backup leaves the previous archive intact. Restore validates the staged files, checks for competing SQLite connections, and can finish a committed restore after an interruption.
- The notebook reports a failed Markdown projection and points to `memoryforge vault` to rebuild it.
- Delayed model responses no longer replace the list after the provider or endpoint has changed. Memory forms keep the submitted text and show errors beside the field.
- README, CLI and MCP instructions explain how to choose project scopes.

- Saving a persona, dreaming, and other form posts were rejected as cross-site. Browsers send `Origin: null` on a form post when the page uses `Referrer-Policy: no-referrer`. The guard now accepts `Sec-Fetch-Site: same-origin`, and the policy is `same-origin` so a form post carries the real origin. A foreign origin, including a bare `null` without that tag, is still rejected.

## [0.5.0] - 2026-11-23

### Added

- `memoryforge scrub [--apply]` finds secrets that are already stored, including in forgotten rows, dreams, and personas, and redacts them in place. It also overwrites the old copies in free pages, the WAL, and the full-text index.
- `memoryforge doctor --check` checks file permissions, embedding dimensions, the embedder, and stored secrets. It exits with 1 when it finds a problem.
- `memoryforge connect opencode|cursor|claude|http` prints the client config and the agent instructions. It writes no files.
- A logo, favicons, and an Apple touch icon, plus `scripts/build_logo.py`, which rebuilds them.
- The notebook answers `HEAD` requests.
- The SIL OFL 1.1 license texts for the bundled fonts Fraunces and Source Sans 3.
- `./install.sh --minimal` installs without fastembed.

### Changed

- The CLI follows `ui.lang`, like the notebook. When the value is missing or unknown, or the config cannot be read, it falls back to English. **Before 0.5.0 the CLI was always German.**
- fastembed is now the optional `embed` extra (`pip install 'memoryforge[embed]'`). Without it, search uses the hash embedder plus full text. `install.sh` still installs it by default.
- Search drops weak vector-only hits: a hit must clear a similarity floor and stay close to the best hit. Stopwords are ignored in full-text queries. The thresholds are a heuristic and still need checking against real data.
- While you search, the results appear above the composer.
- The Persona and Files pages no longer carry the Reset and Delete buttons; they stay on the scope page.
- Unchanged vault files are no longer rewritten on every read.
- The README has been rewritten in English and German, with screenshots.
- Source Sans 3 ships as the unmodified upstream release 3.052R (Regular and Semibold, about 107 KB each) instead of a renamed subset (about 15 KB each).

### Fixed

- The persona voice field was unreadable (white on white).
- Deleting a scope also removed the vault folder of a nested scope.
- Saving the settings could close the database while requests were still using it.
- The layout scrolled sideways on screens 320 px wide.
- Normalizing old scopes now covers dreams and personas, not only memories. When two spellings of one repository both hold a persona slot, the most recently updated text wins; on a tie, the row already stored under the normalized scope wins.
- Accessibility: added a skip link, `aria-current`, labels for the card controls, and context on the card actions for screen readers.

### Security

- Redaction now covers `*_API_KEY=`/`*_TOKEN=`-style assignments, bearer headers, passwords in URLs, and the token formats of OpenAI, Anthropic, GitHub, GitLab, Slack, AWS, Google, Stripe, Hugging Face, npm, and xAI, as well as JWTs.
- The notebook sends a strict Content-Security-Policy, `X-Frame-Options: DENY`, `nosniff`, `no-referrer`, and COOP, so it cannot be framed (clickjacking).
- The config is written atomically with mode 0600, and backups get mode 0600 too. New data directories are 0700.
- A stored API key is sent only to the saved API base or to the provider's default.
- Status banners (`?msg=`, `?err=`) are shown only when the notebook signed them, so a crafted link cannot put its own text there.
- Old scope strings that held credentials are overwritten on disk when they are migrated.

## [0.4.0]

Earlier releases are not listed here; see the git history up to `28662b8`.

