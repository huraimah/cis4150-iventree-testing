#!/usr/bin/env bash
# Activate the project environment before running the fault-matrix driver.

set -e

PROJECT_ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$PROJECT_ROOT/env.sh"
if [ -z "${VIRTUAL_ENV:-}" ]; then
  # shellcheck disable=SC1091
  source "$PROJECT_ROOT/venv/bin/activate"
fi

cd "$PROJECT_ROOT"
python "$PROJECT_ROOT/runners/run_fault_matrix.py" "$@"
