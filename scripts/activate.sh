#!/usr/bin/env bash
# Upgrade an existing Linux uv tool installation from this checkout.
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
apply=0
opencode=0
extra='[embed]'
for arg in "$@"; do
  case "$arg" in
    --apply) apply=1 ;;
    --opencode) opencode=1 ;;
    --minimal) extra='' ;;
    --help|-h) echo "Usage: scripts/activate.sh [--apply] [--opencode] [--minimal] (default: preview)"; exit 0 ;;
    *) echo "Unknown option: $arg" >&2; exit 2 ;;
  esac
done
[[ $(uname -s) == Linux ]] || { echo "Linux only"; exit 1; }
[[ -z "${MEMORYFORGE_CONFIG_DIR:-}${MEMORYFORGE_DATA_DIR:-}" ]] || { echo "Use the default profile"; exit 1; }
tools=$(uv tool dir)
mf="$(uv tool dir --bin)/memoryforge"
py="$tools/memoryforge/bin/python"
[[ -x "$py" && -x "$mf" && "$mf" -ef "$tools/memoryforge/bin/memoryforge" ]] || {
  echo "Expected a MemoryForge uv tool installation. For a new installation use ./install.sh"; exit 1;
}
agents="${XDG_CONFIG_HOME:-$HOME/.config}/opencode/AGENTS.md"
root="${XDG_STATE_HOME:-$HOME/.local/state}/memoryforge/upgrades"
echo "Source $PWD -> $mf (memoryforge$extra)"
echo "Backup directory $root"
if (( opencode )); then
  echo "Update $agents"
  [[ ! -L "$agents" ]] || { echo "Refusing a symlink"; exit 1; }
  if [[ -f "$agents" ]] && grep -qx '# MemoryForge' "$agents" &&
     ! grep -qx '<!-- memoryforge:start -->' "$agents"; then
    echo "Wrap your existing MemoryForge section in <!-- memoryforge:start --> and <!-- memoryforge:end --> on separate lines first."
    exit 1
  fi
fi
if pgrep -u "$UID" -f '(^|[[:space:]])([^[:space:]]*/)?memoryforge[[:space:]]+mcp([[:space:]]|$)'; then
  echo "Close the MCP clients listed above first."; exit 1
fi
if (( ! apply )); then echo "Preview only. Pass --apply to upgrade."; exit 0; fi
mkdir -p "$root"
backup=$(mktemp -d "$root/upgrade.XXXXXXXX")
echo "Keep for rollback: $backup"
stage=$(mktemp -d "$backup/check.XXXXXXXX")
restart=0
cleanup() {
  rm -rf -- "$stage"
  if (( restart )); then systemctl --user start memoryforge.service; fi
}
trap cleanup EXIT
if (( opencode )); then
  if [[ -f "$agents" ]]; then cp "$agents" "$backup/AGENTS.md"; fi
  "$py" - "$agents" "$stage/AGENTS.md" <<'PY'
import pathlib, runpy, sys
p, out = map(pathlib.Path, sys.argv[1:])
text = p.read_text() if p.exists() else ""
start, end = "<!-- memoryforge:start -->", "<!-- memoryforge:end -->"
rules = runpy.run_path("src/memoryforge/connect.py")["AGENT_INSTRUCTIONS"]
block = f"{start}\n# MemoryForge\n\n{rules.strip()}\n{end}"
if start in text or end in text:
    if text.count(start) != 1 or text.count(end) != 1 or text.index(start) >= text.index(end):
        sys.exit("Invalid MemoryForge markers")
    text = text.partition(start)[0] + block + text.partition(end)[2]
else:
    text += ("\n\n" if text else "") + block + "\n"
out.write_text(text)
PY
fi
if systemctl --user is-active --quiet memoryforge.service; then
  systemctl --user stop memoryforge.service
  restart=1
fi
if pgrep -u "$UID" -f '(^|[[:space:]])([^[:space:]]*/)?memoryforge[[:space:]]+(serve|mcp)([[:space:]]|$)'; then
  echo "Stop remaining servers or MCP clients first."; exit 1
fi
"$mf" backup -o "$backup/before.zip"
export MEMORYFORGE_CONFIG_DIR="$stage/config" MEMORYFORGE_DATA_DIR="$stage/data"
"$py" - "$backup/before.zip" <<'PY'
import sys
from pathlib import Path
from memoryforge.backup import restore_backup
restore_backup(Path(sys.argv[1]))
PY
uri=$("$py" -c 'from pathlib import Path; print(Path.cwd().as_uri())')
MEMORYFORGE_EMBED="hash" uv run --isolated --no-project --with "memoryforge @ $uri" memoryforge context show --scope global >/dev/null
unset MEMORYFORGE_CONFIG_DIR MEMORYFORGE_DATA_DIR
uv tool install --force "memoryforge$extra @ $uri"
"$mf" context show --scope global >/dev/null
if (( opencode )); then
  mkdir -p "$(dirname "$agents")"
  tmp=$(mktemp "$agents.XXXXXXXX")
  cat "$stage/AGENTS.md" > "$tmp"
  mv "$tmp" "$agents"
fi
echo "Upgrade complete. Reopen MCP clients after the script exits."
