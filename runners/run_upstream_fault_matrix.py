#!/usr/bin/env python3
"""Run InvenTree's prewritten stock Django tests against each seeded fault."""

import csv
import json
import os
import re
import signal
import subprocess
import sys
import tempfile
import time
from collections import Counter
from pathlib import Path

import run_fault_matrix as common


PROJECT_ROOT = common.PROJECT_ROOT
INVENTREE_ROOT = common.INVENTREE_ROOT
BACKEND_ROOT = INVENTREE_ROOT / "src" / "backend" / "InvenTree"
EVIDENCE_DIR = (
    PROJECT_ROOT / "evidence" / "stock-requirements" / "upstream_fault_matrix"
)
RESULTS_CSV = PROJECT_ROOT / "evidence" / "results.csv"
EXPECTED_COUNTS = {"passed": 183, "error": 2, "skipped": 5}
EXPECTED_ERRORS = {
    "stock.tests.StockBarcodeTest.test_location_barcode_basics",
    "stock.tests.StockBarcodeTest.test_stock_item_barcode_basics",
}
TEST_HEADER = re.compile(r"^\s*(test_[A-Za-z0-9_]+)\s+\(([^)]+)\)\s*$")
INLINE_TEST_RESULT = re.compile(
    r"^\s*(test_[A-Za-z0-9_]+)\s+\(([^)]+)\)\s+\.\.\.\s+"
    r"(ok|FAIL|ERROR|skipped(?:\s+.*)?)\s*$"
)
TEST_STATUS = re.compile(r"^(?:.*\.\.\.\s*)?(ok|FAIL|ERROR|skipped(?:\s+.*)?)$")


def load_reference_baseline():
    with RESULTS_CSV.open(newline="") as stream:
        rows = list(csv.DictReader(stream))
    candidates = [
        row
        for row in rows
        if row["commit"] == common.PINNED_INVENTREE_COMMIT[:9]
        and row["modules"] == "stock.tests stock.test_api"
        and row["found"] == "190"
        and row["passed"] == "183"
        and row["errors"] == "2"
        and row["skipped"] == "5"
    ]
    for row in reversed(candidates):
        log_path = PROJECT_ROOT / row["raw_log"]
        json_path = log_path.with_suffix(".json")
        if json_path.is_file():
            outcomes = dict(json.loads(json_path.read_text(encoding="utf-8")))
            counts = Counter(outcomes.values())
            if (
                len(outcomes) == 190
                and dict(counts) == EXPECTED_COUNTS
                and {test_id for test_id, status in outcomes.items() if status == "error"}
                == EXPECTED_ERRORS
            ):
                return row, outcomes, json_path
    raise RuntimeError(
        "No matching clean upstream baseline with per-test outcomes was found "
        "for the pinned InvenTree commit."
    )


def parse_outcomes(output):
    outcomes = {}
    duplicates = []
    pending_test_id = None
    status_map = {
        "ok": "passed",
        "FAIL": "failure",
        "ERROR": "error",
    }
    for line in output.splitlines():
        inline_match = INLINE_TEST_RESULT.match(line)
        if inline_match:
            _method, test_id, raw_status = inline_match.groups()
        else:
            header_match = TEST_HEADER.match(line)
            if header_match:
                _method, pending_test_id = header_match.groups()
                continue
            if pending_test_id is None:
                continue
            status_match = TEST_STATUS.match(line.strip())
            if not status_match:
                continue
            test_id = pending_test_id
            pending_test_id = None
            raw_status = status_match.group(1)
        if test_id in outcomes:
            duplicates.append(test_id)
        status = "skipped" if raw_status.startswith("skipped") else status_map[raw_status]
        outcomes[test_id] = status
    return outcomes, duplicates


def run_upstream_suite(env, label, db_dir):
    log_path = EVIDENCE_DIR / f"{label}.log"
    command = [
        sys.executable,
        "-u",
        str(BACKEND_ROOT / "manage.py"),
        "test",
        "stock.tests",
        "stock.test_api",
        "--exclude-tag",
        "migration_test",
        "--exclude-tag",
        "performance_test",
        "--noinput",
        "--verbosity=2",
        "--keepdb",
    ]
    run_env = env.copy()
    run_env.update(
        {
            "INVENTREE_DB_ENGINE": "sqlite3",
            "INVENTREE_DB_NAME": str(db_dir / "db.sqlite3"),
            "INVENTREE_MEDIA_ROOT": str(db_dir / "media"),
            "INVENTREE_STATIC_ROOT": str(db_dir / "static"),
            "INVENTREE_BACKUP_DIR": str(db_dir / "backup"),
            "NO_COLOR": "1",
        }
    )
    for name in ("media", "static", "backup"):
        (db_dir / name).mkdir(parents=True, exist_ok=True)

    start = time.monotonic()
    result = subprocess.run(
        command,
        cwd=BACKEND_ROOT,
        env=run_env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    elapsed = time.monotonic() - start
    output = result.stdout or ""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_path.write_text(output, encoding="utf-8")
    outcomes, duplicates = parse_outcomes(output)
    return {
        "return_code": result.returncode,
        "elapsed_seconds": f"{elapsed:.2f}",
        "outcomes": outcomes,
        "duplicates": duplicates,
        "log": log_path,
    }


def compare_to_baseline(baseline, run):
    observed = run["outcomes"]
    missing = sorted(set(baseline) - set(observed))
    unexpected = sorted(set(observed) - set(baseline))
    changed = sorted(
        test_id for test_id in set(baseline) & set(observed)
        if baseline[test_id] != observed[test_id]
    )
    new_failures = sorted(
        test_id
        for test_id in set(baseline) & set(observed)
        if baseline[test_id] == "passed"
        and observed[test_id] in {"failure", "error"}
    )
    if len(observed) != len(baseline) or missing or unexpected or run["duplicates"]:
        status = "ERROR"
    elif new_failures:
        status = "KILLED"
    else:
        status = "SURVIVED"
    return {
        "status": status,
        "new_failures": new_failures,
        "changed": changed,
        "missing": missing,
        "unexpected": unexpected,
    }


def write_outcomes(path, outcomes):
    with path.open("w", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["test_id", "outcome"])
        writer.writerows(sorted(outcomes.items()))


def main():
    signal.signal(signal.SIGTERM, handle_termination)
    common.fail_if_unprepared()
    reference, baseline, baseline_json = load_reference_baseline()
    with (common.FAULT_DIR / "fault_catalog.csv").open(newline="") as stream:
        faults = list(csv.DictReader(stream))
    if len(faults) != 12:
        raise RuntimeError(f"Expected 12 catalog faults, found {len(faults)}")

    targets = {}
    for fault in faults:
        patch_path = common.FAULT_DIR / fault["patch"]
        if not patch_path.is_file():
            raise FileNotFoundError(patch_path)
        target = common.patch_target(patch_path)
        common.ensure_source_clean(target)
        checked = common.run(
            ["git", "apply", "--check", str(patch_path)],
            cwd=PROJECT_ROOT,
        )
        if checked.returncode:
            raise RuntimeError(f"{fault['id']} patch check failed: {checked.stdout}")
        targets[fault["id"]] = target

    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    write_outcomes(EVIDENCE_DIR / "reference_baseline_outcomes.csv", baseline)
    env = common.pytest_environment()
    rows = []

    with tempfile.TemporaryDirectory(prefix="iventree-upstream-faults-") as temp:
        db_dir = Path(temp).resolve()
        for fault in faults:
            patch_path = common.FAULT_DIR / fault["patch"]
            applied = False
            try:
                applied_result = common.run(
                    ["git", "apply", str(patch_path)],
                    cwd=PROJECT_ROOT,
                )
                if applied_result.returncode:
                    raise RuntimeError(
                        f"Patch failed to apply: {applied_result.stdout}"
                    )
                applied = True
                run = run_upstream_suite(env, fault["id"], db_dir)
                write_outcomes(
                    EVIDENCE_DIR / f"{fault['id']}_outcomes.csv",
                    run["outcomes"],
                )
                comparison = compare_to_baseline(baseline, run)
                if comparison["status"] == "ERROR":
                    raise RuntimeError(
                        f"Could not compare {fault['id']} outcomes "
                        f"({len(run['outcomes'])}/190 tests parsed); see {run['log']}"
                    )
                row = {
                    "id": fault["id"],
                    "requirement": fault["requirement"],
                    "origin_layer": fault["origin_layer"],
                    "category": fault["category"],
                    "status": comparison["status"],
                    "baseline_tests": len(baseline),
                    "mutated_tests": len(run["outcomes"]),
                    "baseline_errors": EXPECTED_COUNTS["error"],
                    "new_failures_or_errors": len(comparison["new_failures"]),
                    "changed_test_count": len(comparison["changed"]),
                    "new_failure_test_ids": ";".join(comparison["new_failures"]),
                    "changed_test_ids": ";".join(comparison["changed"]),
                    "missing_test_ids": ";".join(comparison["missing"]),
                    "unexpected_test_ids": ";".join(comparison["unexpected"]),
                    "elapsed_seconds": run["elapsed_seconds"],
                    "return_code": run["return_code"],
                    "log": run["log"].name,
                    "baseline_reference": str(
                        baseline_json.relative_to(PROJECT_ROOT)
                    ),
                    "notes": "",
                }
            finally:
                if applied:
                    reverted = common.run(
                        ["git", "apply", "--reverse", str(patch_path)],
                        cwd=PROJECT_ROOT,
                    )
                    if reverted.returncode:
                        raise RuntimeError(
                            f"Could not reverse {fault['id']}; inspect source immediately"
                        )
                    common.ensure_source_clean(targets[fault["id"]])

            rows.append(row)
            print(
                f"{fault['id']}: {row['status']} "
                f"(new failing tests={row['new_failures_or_errors']}, "
                f"changed={row['changed_test_count']}, "
                f"elapsed={row['elapsed_seconds']}s)",
                flush=True,
            )

    fields = list(rows[0])
    output_path = EVIDENCE_DIR / "upstream_django_detection_matrix.csv"
    with output_path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)

    summary = [
        f"InvenTree commit: {common.PINNED_INVENTREE_COMMIT}",
        f"Clean reference: {reference['label']} ({baseline_json.relative_to(PROJECT_ROOT)})",
        "Clean outcomes: 190 tests; 183 passed, 2 errors, 5 skipped.",
        "A fault is KILLED only when a test that passed in the clean reference "
        "fails or errors under that fault.",
        f"Matrix: {output_path.relative_to(PROJECT_ROOT)}",
        "",
    ]
    (EVIDENCE_DIR / "summary.txt").write_text("\n".join(summary), encoding="utf-8")
    print(f"Upstream Django matrix: {output_path}")
    return 0 if all(row["status"] in {"KILLED", "SURVIVED"} for row in rows) else 1


def handle_termination(_signum, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print(
            "Interrupted; active fault patch is restored in its cleanup path.",
            file=sys.stderr,
        )
        raise SystemExit(130)
