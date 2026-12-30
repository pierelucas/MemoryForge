#!/usr/bin/env bash
# Run from any directory inside a prepared worktree.
set -euo pipefail
cd "$(dirname "$0")/.."
case "${1:-}" in
  fast)
    shift
    .venv/bin/ruff check src tests scripts browser_tests
    if (( $# == 0 )); then
      set -- tests/test_memory.py tests/test_search.py tests/test_mcp.py tests/test_safety.py
    fi
    exec .venv/bin/python -m pytest -q -x "$@"
    ;;
  full)
    .venv/bin/ruff check src tests scripts browser_tests
    for script in install.sh uninstall.sh scripts/*.sh; do
      bash -n "$script"
    done
    exec .venv/bin/python -m pytest -q
    ;;
  *)
    echo "Usage: scripts/check.sh fast [pytest targets...] | full" >&2
    exit 2
    ;;
esac
