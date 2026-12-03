#!/usr/bin/env bash
set -eo pipefail

RUNNERS_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$RUNNERS_DIR/.." && pwd)"

# shellcheck disable=SC1091
source "$PROJECT_ROOT/env.sh"
if [ -z "${VIRTUAL_ENV:-}" ]; then
  # shellcheck disable=SC1091
  source "$PROJECT_ROOT/venv/bin/activate"
fi

mkdir -p "$HOME/it_run"
export INVENTREE_OIDC_PRIVATE_KEY_FILE="$HOME/it_run/oidc.pem"

cd "$PROJECT_ROOT"
mkdir -p "$PROJECT_ROOT/evidence/stock-requirements/mutation"
LOG="$PROJECT_ROOT/evidence/stock-requirements/mutation/$(date +%Y%m%d_%H%M%S)_runner.log"
python "$RUNNERS_DIR/run_mutation.py" "$@" 2>&1 | tee "$LOG"
