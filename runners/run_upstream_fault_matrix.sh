#!/usr/bin/env bash
set -e

PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
source "$PROJECT_ROOT/env.sh"
if [[ -z "${VIRTUAL_ENV:-}" ]]; then
  source "$PROJECT_ROOT/venv/bin/activate"
fi

cd "$PROJECT_ROOT"
python "$PROJECT_ROOT/runners/run_upstream_fault_matrix.py" "$@"
