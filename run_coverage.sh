#!/usr/bin/env bash
# Run the stock tests under coverage (statement + branch, with per-test contexts),
# then print coverage for the in-scope stock quantity-adjustment functions.
#
# Usage (repo root):   ./run_coverage.sh [label]        e.g.  ./run_coverage.sh baseline
# Output: evidence/coverage/<label>.data, <label>_scope.csv, <label>_scope.txt, <label>.log

set -e

ROOT="$(cd "$(dirname "$0")" && pwd)"
LABEL="${1:-baseline}"
source "$ROOT/env.sh"
[ -n "$VIRTUAL_ENV" ] || source "$ROOT/venv/bin/activate"
mkdir -p "$ROOT/evidence/coverage"
export COV_DATA="$ROOT/evidence/coverage/${LABEL}.data"
rm -f "$COV_DATA"

echo "Running stock tests under coverage (slower than normal, a few minutes)..."
if ( cd "$ROOT/inventree/src/backend/InvenTree" && \
  python -m coverage run --rcfile="$ROOT/coverage.rc" manage.py test stock.tests stock.test_api \
    --exclude-tag migration_test --exclude-tag performance_test --noinput ) \
  > "$ROOT/evidence/coverage/${LABEL}.log" 2>&1; then
  TEST_EXIT=0
else
  TEST_EXIT=$?
fi
echo "Test command exit status: $TEST_EXIT. raw log: evidence/coverage/${LABEL}.log"
if ! grep -E "^(Ran|OK|FAILED)" "$ROOT/evidence/coverage/${LABEL}.log"; then
  tail -n 40 "$ROOT/evidence/coverage/${LABEL}.log"
fi

( cd "$ROOT/inventree/src/backend/InvenTree" && \
  python -m coverage json --rcfile="$ROOT/coverage.rc" -o "$ROOT/evidence/coverage/${LABEL}.json" -q )
( cd "$ROOT/inventree/src/backend/InvenTree" && \
  python -m coverage html --rcfile="$ROOT/coverage.rc" -d "$ROOT/evidence/coverage/${LABEL}_html" -q )

python "$ROOT/analysis/scope_coverage.py" "$ROOT/evidence/coverage/${LABEL}.json" \
  "$ROOT/evidence/coverage/${LABEL}_scope.csv" | tee "$ROOT/evidence/coverage/${LABEL}_scope.txt"
echo "HTML report: evidence/coverage/${LABEL}_html/index.html  (open it and take a screenshot)"
if [ "$TEST_EXIT" -ne 0 ]; then
  echo "Tests exited with status $TEST_EXIT; see evidence/coverage/${LABEL}.log." >&2
fi
exit "$TEST_EXIT"