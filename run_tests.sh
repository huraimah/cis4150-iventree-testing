#!/usr/bin/env bash
# Run the InvenTree stock tests and log a simplified result.
#
# Usage (from the repo root, next to env.sh, venv/ and json_runner.py):
#   ./run_tests.sh                      # label "baseline", default stock modules
#   ./run_tests.sh baseline_run1        # custom label (use a new one per run)
#   ./run_tests.sh fault_SF-A stock.tests.StockTest   # label + specific test modules
#
# Output:
#   evidence/logs/<timestamp>_<label>.log    full raw output
#   evidence/logs/<timestamp>_<label>.json   outcome of every single test
#   evidence/results.csv                     one line per run (opens in Excel/Sheets)
#   evidence/summary.txt                     readable summary per run (also printed)

ROOT="$(cd "$(dirname "$0")" && pwd)"
LABEL="${1:-baseline}"
[ $# -gt 0 ] && shift
MODULES="${*:-stock.tests stock.test_api}"

# shellcheck disable=SC1091
source "$ROOT/env.sh"
# shellcheck disable=SC1091
[ -n "$VIRTUAL_ENV" ] || source "$ROOT/venv/bin/activate"

mkdir -p "$ROOT/evidence/logs"
STAMP="$(date +%Y%m%d_%H%M%S)"
RAW="$ROOT/evidence/logs/${STAMP}_${LABEL}.log"
JSON="$ROOT/evidence/logs/${STAMP}_${LABEL}.json"
COMMIT="$(git -C "$ROOT/inventree" log -1 --format=%h 2>/dev/null)"

echo "Running: $MODULES  (label: $LABEL)"
START=$(date +%s)
( cd "$ROOT/inventree/src/backend/InvenTree" && \
  PYTHONPATH="$ROOT" TEST_RESULTS_JSON="$JSON" \
  python manage.py test $MODULES \
    --exclude-tag migration_test --exclude-tag performance_test --noinput \
    --testrunner=json_runner.JsonRunner ) > "$RAW" 2>&1
EXIT=$?
WALL=$(( $(date +%s) - START ))

python - "$ROOT" "$LABEL" "$COMMIT" "$RAW" "$JSON" "$WALL" "$MODULES" <<'PY'
import sys, os, re, json, csv, datetime, collections
root, label, commit, raw, js, wall, modules = sys.argv[1:8]

# Which layer each test module belongs to. Edit/extend as we add our own suites.
LAYERS = [
    ("stock.test_api", "integration (API, in-process test client)"),
    ("stock.tests",    "unit (models/helpers, no HTTP)"),
    ("system_tests",   "system (running server over HTTP)"),
    ("ui_tests",       "UI (Selenium)"),
]
def layer_of(tid):
    for prefix, name in LAYERS:
        if tid.startswith(prefix + ".") or tid.startswith(prefix + " "):
            return name
    m = re.search(r"\(([\w.]+)\)", tid)          # "setUpClass (stock.tests.Foo)"
    if m:
        return layer_of(m.group(1))
    return "other: " + ".".join(tid.split(".")[:2])

text = open(raw, errors="replace").read()
found = re.findall(r"Found (\d+) test", text)
found = int(found[-1]) if found else 0
m = re.findall(r"^Ran (\d+) tests? in ([\d.]+)s", text, re.M)
secs = m[-1][1] if m else "0"

try:
    records = json.load(open(js))
except Exception:
    records = []
ran = len(records)
count = collections.Counter(s for _, s in records)
passed, failed, errors, skipped = (count[k] for k in ("passed", "failed", "error", "skipped"))

if ran == 0:
    status = "CRASHED"
elif ran != found:
    status = "INCOMPLETE"
elif failed == 0 and errors == 0:
    status = "PASS"
else:
    status = "FAIL"

by_layer = collections.OrderedDict()
for tid, s in records:
    by_layer.setdefault(layer_of(tid), collections.Counter())[s] += 1

now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")
layer_csv = "; ".join(
    "%s: %d ran/%d passed/%d failed/%d errors/%d skipped" % (
        n.split(" (")[0], sum(c.values()), c["passed"], c["failed"], c["error"], c["skipped"])
    for n, c in by_layer.items())

csv_path = os.path.join(root, "evidence", "results.csv")
new = not os.path.exists(csv_path)
with open(csv_path, "a", newline="") as f:
    w = csv.writer(f)
    if new:
        w.writerow(["timestamp", "label", "commit", "modules", "found", "ran", "passed",
                    "failed", "errors", "skipped", "test_seconds", "wall_seconds",
                    "status", "by_layer", "raw_log"])
    w.writerow([now, label, commit, modules, found, ran, passed, failed, errors, skipped,
                secs, wall, status, layer_csv, os.path.relpath(raw, root)])

lines = []
lines.append("=== %s  %s  [%s] ===" % (now, label, status))
lines.append("commit %s | modules: %s" % (commit, modules))
lines.append("TOTAL   found %d | ran %d | passed %d | failed %d | errors %d | skipped %d"
             % (found, ran, passed, failed, errors, skipped))
lines.append("time    %ss test time, %ss wall" % (secs, wall))
lines.append("By layer:")
for n, c in by_layer.items():
    lines.append("  %-45s ran %3d | passed %3d | failed %d | errors %d | skipped %d"
                 % (n, sum(c.values()), c["passed"], c["failed"], c["error"], c["skipped"]))
bad = [(t, s) for t, s in records if s in ("failed", "error")]
if bad:
    lines.append("Failing tests:")
    for t, s in bad:
        lines.append("  %-7s %s" % (s.upper(), t))
if status == "INCOMPLETE":
    lines.append("WARNING: only %d of %d tests ran (setup errors). Not a valid result." % (ran, found))
if status == "CRASHED":
    lines.append("WARNING: no tests ran. See the raw log.")
lines.append("raw log: " + os.path.relpath(raw, root))
lines.append("")
out = "\n".join(lines)
print(out)
open(os.path.join(root, "evidence", "summary.txt"), "a").write(out + "\n")
PY

exit $EXIT