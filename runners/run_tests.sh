#!/usr/bin/env bash
# Run the installed Hamza pytest-django suites from the project root.

set -o pipefail

RUNNERS_DIR="$(cd "$(dirname "$0")" && pwd)"
PROJECT_ROOT="$(cd "$RUNNERS_DIR/.." && pwd)"
LABEL="${1:-stock_requirements}"
if [ "$#" -gt 0 ]; then
  shift
fi

if [ "$#" -eq 0 ]; then
  set -- "$PROJECT_ROOT/tests/test_stock_unit_requirements.py" \
    "$PROJECT_ROOT/tests/test_stock_api_requirements.py"
fi

# shellcheck disable=SC1091
source "$PROJECT_ROOT/env.sh"
if [ -z "${VIRTUAL_ENV:-}" ]; then
  # shellcheck disable=SC1091
  source "$PROJECT_ROOT/venv/bin/activate"
fi

BACKEND="$PROJECT_ROOT/inventree/src/backend/InvenTree"
LOG_DIR="$PROJECT_ROOT/evidence/stock-requirements/logs"
mkdir -p "$LOG_DIR"
STAMP="$(date +%Y%m%d_%H%M%S)"
RAW="$LOG_DIR/${STAMP}_${LABEL}.log"
JUNIT="$LOG_DIR/${STAMP}_${LABEL}.xml"

if (
  cd "$PROJECT_ROOT" &&
  PYTHONPATH="$PROJECT_ROOT:$BACKEND${PYTHONPATH:+:$PYTHONPATH}" \
    python -m pytest -c "$PROJECT_ROOT/pytest.ini" --reuse-db \
    --junitxml="$JUNIT" "$@"
) >"$RAW" 2>&1; then
  EXIT=0
else
  EXIT=$?
fi

echo "Pytest exit status: $EXIT"
echo "Raw log: ${RAW#"$PROJECT_ROOT/"}"
echo "JUnit report: ${JUNIT#"$PROJECT_ROOT/"}"
tail -n 40 "$RAW"
exit "$EXIT"
