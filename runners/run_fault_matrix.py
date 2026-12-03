#!/usr/bin/env python3
"""Applies one seeded fault at a time, run its oracle, and always restore source."""

import csv
import os
import re
import signal
import subprocess
import sys
from pathlib import Path


RUNNERS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUNNERS_DIR.parent
INVENTREE_ROOT = PROJECT_ROOT / "inventree"
FAULT_DIR = PROJECT_ROOT / "patches" / "stock-requirements"
EVIDENCE_DIR = PROJECT_ROOT / "evidence" / "stock-requirements" / "fault_matrix"
PINNED_INVENTREE_COMMIT = "a8a867400dc8cba936c1435ff5814245b3b33f90"
SYSTEM_ENVIRONMENT = (
    "INVENTREE_SYSTEM_BASE_URL",
    "INVENTREE_SYSTEM_USERNAME",
    "INVENTREE_SYSTEM_PASSWORD",
    "INVENTREE_SYSTEM_PART_ID",
    "INVENTREE_SYSTEM_SOURCE_LOCATION_ID",
    "INVENTREE_SYSTEM_DESTINATION_LOCATION_ID",
    "INVENTREE_SYSTEM_STRUCTURAL_LOCATION_ID",
)


def run(command, *, cwd, env=None, capture=True):
    return subprocess.run(
        command,
        cwd=cwd,
        env=env,
        check=False,
        text=True,
        stdout=subprocess.PIPE if capture else None,
        stderr=subprocess.STDOUT if capture else None,
    )


def patch_target(patch_path):
    first_line = patch_path.read_text().splitlines()[0]
    match = re.fullmatch(r"diff --git a/(.+) b/(.+)", first_line)
    if not match or match.group(1) != match.group(2):
        raise ValueError(f"Unexpected patch header: {first_line}")
    path = Path(match.group(1))
    if path.parts[0] != "inventree":
        raise ValueError(f"Patch target is outside vendored source: {path}")
    return Path(*path.parts[1:])


def ensure_source_clean(relative_path):
    for args in (
        ["diff", "--quiet", "HEAD", "--", str(relative_path)],
        ["diff", "--cached", "--quiet", "--", str(relative_path)],
    ):
        result = run(["git", *args], cwd=INVENTREE_ROOT)
        if result.returncode != 0:
            raise RuntimeError(
                f"Refusing to patch a dirty InvenTree source file: {relative_path}"
            )


def pytest_environment():
    backend = PROJECT_ROOT / "inventree" / "src" / "backend" / "InvenTree"
    env = os.environ.copy()
    extra = [str(PROJECT_ROOT), str(backend)]
    env["PYTHONPATH"] = os.pathsep.join(
        extra + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
    )
    return env


def pytest_command(test_path=None):
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-c",
        str(PROJECT_ROOT / "pytest.ini"),
        "--reuse-db",
        "-q",
    ]
    if test_path:
        command.append(str(PROJECT_ROOT / test_path))
    else:
        command.extend(
            [
                str(PROJECT_ROOT / "tests" / "test_stock_unit_requirements.py"),
                str(PROJECT_ROOT / "tests" / "test_stock_api_requirements.py"),
            ]
        )
    return command


def save_log(name, text):
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    (EVIDENCE_DIR / f"{name}.log").write_text(text)


def handle_termination(_signum, _frame):
    raise KeyboardInterrupt


def fail_if_unprepared():
    required = [
        PROJECT_ROOT / "pytest.ini",
        PROJECT_ROOT / "tests" / "test_stock_unit_requirements.py",
        PROJECT_ROOT / "tests" / "test_stock_api_requirements.py",
    ]
    missing = [str(path) for path in required if not path.is_file()]
    if missing:
        raise RuntimeError(
            "The root pytest.ini and stock requirement tests are required: "
            + ", ".join(missing)
        )

    commit = run(
        ["git", "rev-parse", "HEAD"],
        cwd=INVENTREE_ROOT,
    ).stdout.strip()
    if commit != PINNED_INVENTREE_COMMIT:
        raise RuntimeError(
            f"InvenTree commit {commit} is not the plan's pinned commit "
            f"{PINNED_INVENTREE_COMMIT}"
        )


def main():
    signal.signal(signal.SIGTERM, handle_termination)
    fail_if_unprepared()

    with (FAULT_DIR / "fault_catalog.csv").open(newline="") as stream:
        faults = list(csv.DictReader(stream))
    if len(faults) != 12:
        raise RuntimeError(f"Expected 12 catalog faults, found {len(faults)}")

    targets = {}
    for fault in faults:
        patch_path = FAULT_DIR / fault["patch"]
        if not patch_path.is_file():
            raise RuntimeError(f"Missing patch file: {patch_path}")
        targets[fault["id"]] = patch_target(patch_path)
        ensure_source_clean(targets[fault["id"]])
        checked = run(
            ["git", "apply", "--check", str(patch_path)],
            cwd=PROJECT_ROOT,
        )
        if checked.returncode:
            raise RuntimeError(
                f"{fault['id']} does not apply cleanly:\n{checked.stdout}"
            )

    baseline = run(
        pytest_command(),
        cwd=PROJECT_ROOT,
        env=pytest_environment(),
    )
    save_log("clean_baseline", baseline.stdout or "")
    if baseline.returncode:
        raise RuntimeError(
            "Clean unit/API baseline failed; no seeded-fault results are valid. "
            f"See {EVIDENCE_DIR / 'clean_baseline.log'}"
        )

    results = []
    for fault in faults:
        patch_path = FAULT_DIR / fault["patch"]
        test = fault["oracle"]
        if fault["expected_detector"] == "ui":
            missing_env = [
                key for key in SYSTEM_ENVIRONMENT if not os.environ.get(key)
            ]
            if missing_env:
                results.append(
                    {
                        **fault,
                        "observed": "BLOCKED",
                        "return_code": "",
                        "log": "",
                        "notes": "Missing " + ", ".join(missing_env),
                    }
                )
                continue
            test_path = PROJECT_ROOT / test.split("::", maxsplit=1)[0]
            if not test_path.is_file():
                results.append(
                    {
                        **fault,
                        "observed": "BLOCKED",
                        "return_code": "",
                        "log": "",
                        "notes": f"UI oracle is not installed at {test_path}",
                    }
                )
                continue
            test_argument = test.replace("system_tests/", "", 1)
            test_argument = str(test_path) + "::" + test.split("::", maxsplit=1)[1]
        else:
            test_argument = test

        applied = False
        outcome = "ERROR"
        output = ""
        notes = ""
        return_code = ""
        try:
            apply_result = run(
                ["git", "apply", str(patch_path)],
                cwd=PROJECT_ROOT,
            )
            if apply_result.returncode:
                output = apply_result.stdout or ""
                notes = "Patch application failed"
                outcome = "PATCH_FAILED"
            else:
                applied = True
                target = (
                    test_argument
                    if fault["expected_detector"] == "ui"
                    else str(PROJECT_ROOT / test_argument.split("::", maxsplit=1)[0])
                    + "::"
                    + test_argument.split("::", maxsplit=1)[1]
                )
                result = run(
                    pytest_command(target),
                    cwd=PROJECT_ROOT,
                    env=pytest_environment(),
                )
                return_code = result.returncode
                output = result.stdout or ""
                failed_target = result.returncode != 0 and "FAILED " in output
                skipped_target = result.returncode == 0 and re.search(
                    r"\b\d+ skipped\b", output
                )
                if skipped_target:
                    outcome = "BLOCKED"
                    notes = "UI oracle skipped; check the system and browser setup"
                else:
                    outcome = "KILLED" if failed_target else (
                        "SURVIVED" if result.returncode == 0 else "ERROR"
                    )
                if outcome == "ERROR":
                    notes = "Oracle did not report an assertion/test failure"
        finally:
            if applied:
                reverted = run(
                    ["git", "apply", "--reverse", str(patch_path)],
                    cwd=PROJECT_ROOT,
                )
                if reverted.returncode:
                    save_log(f"{fault['id']}_revert_error", reverted.stdout or "")
                    raise RuntimeError(
                        f"Could not reverse {fault['id']}; inspect source immediately"
                    )
                ensure_source_clean(targets[fault["id"]])

        save_log(fault["id"], output)
        results.append(
            {
                **fault,
                "observed": outcome,
                "return_code": return_code,
                "log": f"{fault['id']}.log",
                "notes": notes,
            }
        )

    fields = list(faults[0]) + ["observed", "return_code", "log", "notes"]
    output_path = EVIDENCE_DIR / "detection_matrix.csv"
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(results)
    print(f"Detection matrix: {output_path}")
    for row in results:
        print(f"{row['id']}: {row['observed']} {row['notes']}")
    return 0 if all(row["observed"] in {"KILLED", "BLOCKED"} for row in results) else 1


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("Interrupted; active fault patch will be reversed before exit.", file=sys.stderr)
        raise SystemExit(130)
