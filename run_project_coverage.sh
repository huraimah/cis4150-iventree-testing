#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")" && pwd)"
LABEL="${1:-project_authored}"
if [[ ! "$LABEL" =~ ^[A-Za-z0-9._-]+$ ]]; then
  echo "Coverage label may contain only letters, numbers, dots, underscores, and hyphens." >&2
  exit 2
fi

OUT="$ROOT/evidence/coverage/$LABEL"
for suffix in .data .json .log .xml _scope.csv _scope.txt; do
  if [[ -e "$OUT$suffix" ]]; then
    echo "Refusing to overwrite existing coverage output: $OUT$suffix" >&2
    exit 2
  fi
done

source "$ROOT/env.sh"
if [[ -z "${VIRTUAL_ENV:-}" ]]; then
  source "$ROOT/venv/bin/activate"
fi

cd "$ROOT"
mkdir -p "$ROOT/evidence/coverage"
export COV_DATA="$OUT.data"
export PYTHONPATH="$ROOT:$ROOT/inventree/src/backend/InvenTree"

python -m coverage run --rcfile="$ROOT/coverage.rc" -m pytest \
  -c "$ROOT/pytest.ini" --reuse-db \
  --junitxml="$OUT.xml" \
  "$ROOT/tests/test_stock_unit_requirements.py" \
  "$ROOT/tests/test_stock_api_requirements.py" \
  2>&1 | tee "$OUT.log"

python -m coverage json --rcfile="$ROOT/coverage.rc" \
  -o "$OUT.json" -q
python "$ROOT/analysis/scope_coverage.py" \
  "$OUT.json" "$OUT_scope.csv" | tee "$OUT_scope.txt"
