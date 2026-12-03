#!/usr/bin/env python3
"""Runs a reproducible, timeboxed sample of covered StockItem mutants."""

import argparse
import csv
import os
import random
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from pathlib import Path


RUNNERS_DIR = Path(__file__).resolve().parent
PROJECT_ROOT = RUNNERS_DIR.parent
BACKEND_ROOT = PROJECT_ROOT / "inventree" / "src" / "backend" / "InvenTree"
SOURCE_FILE = BACKEND_ROOT / "stock" / "models.py"
PYTEST_CONFIG = PROJECT_ROOT / "pytest.ini"
TEST_FILES = [
    PROJECT_ROOT / "tests" / "test_stock_unit_requirements.py",
    PROJECT_ROOT / "tests" / "test_stock_api_requirements.py",
]
OUTPUT_DIR = PROJECT_ROOT / "evidence" / "stock-requirements" / "mutation"
SETUP_CONFIG = BACKEND_ROOT / "setup.cfg"
MUTATION_TESTS_DIR = "stock_requirement_tests"
TEST_SUPPORT_FILE = PROJECT_ROOT / "tests" / "conftest.py"
SEED = 4150
IN_SCOPE_METHODS = {
    "add_stock",
    "take_stock",
    "splitStock",
    "move",
    "updateQuantity",
    "clean",
    "can_merge",
}


def parse_args():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sample-size",
        type=int,
        default=50,
        help="number of covered StockItem mutants to sample (default: 50)",
    )
    parser.add_argument(
        "--timebox-minutes",
        type=int,
        default=90,
        help="maximum mutmut execution time (default: 90 minutes)",
    )
    args = parser.parse_args()
    if not 1 <= args.sample_size <= 60:
        parser.error("--sample-size must be between 1 and 60")
    if not 1 <= args.timebox_minutes <= 90:
        parser.error("--timebox-minutes must be between 1 and 90")
    return args


def ensure_inputs():
    missing = [
        path
        for path in [SOURCE_FILE, PYTEST_CONFIG, TEST_SUPPORT_FILE, *TEST_FILES]
        if not path.is_file()
    ]
    if missing:
        raise FileNotFoundError(
            "Install the handoff pytest files at the documented project-root "
            "paths first. Missing: " + ", ".join(str(path) for path in missing)
        )
    if SETUP_CONFIG.exists():
        raise FileExistsError(
            f"Refusing to overwrite an existing backend configuration: {SETUP_CONFIG}"
        )


def write_mutmut_config(mutants_dir):
    mutation_test_files = [
        Path(MUTATION_TESTS_DIR) / path.name for path in TEST_FILES
    ]
    test_args = [
        "-c",
        str(PYTEST_CONFIG),
        "--reuse-db",
        *(str(path) for path in mutation_test_files),
    ]
    config = [
        "[mutmut]",
        "source_paths = stock",
        f"mutants_dir = {mutants_dir}",
        "only_mutate = stock/models.py",
        "mutate_only_covered_lines = false",
        "process_isolation = fork",
        "debug = true",
        "pytest_add_cli_args = --reuse-db",
        "pytest_add_cli_args_test_selection =",
        *(f"    {arg}" for arg in test_args),
        "",
    ]
    SETUP_CONFIG.write_text("\n".join(config), encoding="utf-8")


def copy_requirement_tests(mutants_dir):
    test_dir = mutants_dir / MUTATION_TESTS_DIR
    test_dir.mkdir()
    for path in [TEST_SUPPORT_FILE, *TEST_FILES]:
        shutil.copy2(path, test_dir / path.name)


def link_unmutated_source(mutants_dir):
    """Keep InvenTree's runtime paths rooted in the pinned checkout."""
    for source in BACKEND_ROOT.iterdir():
        if source.name == "stock":
            continue
        destination = mutants_dir / source.name
        if not destination.exists() and not destination.is_symlink():
            destination.symlink_to(source, target_is_directory=source.is_dir())


def collect_covered_lines(coverage_file):
    env = os.environ.copy()
    extra_paths = [str(PROJECT_ROOT), str(BACKEND_ROOT)]
    env["PYTHONPATH"] = os.pathsep.join(
        extra_paths + ([env["PYTHONPATH"]] if env.get("PYTHONPATH") else [])
    )
    env["COVERAGE_FILE"] = str(coverage_file)
    command = [
        sys.executable,
        "-m",
        "coverage",
        "run",
        "--source",
        "stock.models",
        "-m",
        "pytest",
        "-c",
        str(PYTEST_CONFIG),
        "--reuse-db",
        *(str(path) for path in TEST_FILES),
    ]
    result = subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        env=env,
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        check=False,
    )
    coverage_log = OUTPUT_DIR / "coverage_baseline.log"
    coverage_log.write_text(result.stdout, encoding="utf-8")
    if result.returncode:
        raise RuntimeError(
            "Clean pytest coverage run failed; see " + str(coverage_log)
        )

    from coverage import CoverageData

    data = CoverageData(basename=str(coverage_file))
    data.read()
    for filename in data.measured_files():
        if Path(filename).resolve() == SOURCE_FILE.resolve():
            return set(data.lines(filename) or [])
    raise RuntimeError(
        f"Coverage data did not include the in-scope source file {SOURCE_FILE}; "
        f"see {coverage_log}"
    )


def run_mutation(sample_size, timebox_minutes):
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    if not OUTPUT_DIR.is_dir():
        raise NotADirectoryError(OUTPUT_DIR)

    mutants_dir = Path(tempfile.mkdtemp(prefix="stock-mutmut-")).resolve()
    log_path = OUTPUT_DIR / "mutmut.log"
    coverage_file = OUTPUT_DIR / ".coverage"
    results_path = OUTPUT_DIR / "mutmut_results.txt"
    sample_path = OUTPUT_DIR / "sampled_mutants.csv"
    outcomes_path = OUTPUT_DIR / "mutant_outcomes.csv"
    summary_path = OUTPUT_DIR / "summary.txt"
    command_output = ""
    return_code = 1
    timed_out = False

    try:
        write_mutmut_config(mutants_dir)
        os.chdir(BACKEND_ROOT)

        try:
            __import__("mutmut")
        except ImportError as exc:
            raise RuntimeError(
                "mutmut is unavailable in the selected Python environment"
            ) from exc

        from mutmut.mutation.file_mutation import mutate_file_contents
        from mutmut.utils.format_utils import get_mutant_name
        from mutmut.utils.file_utils import copy_also_copy_files, copy_src_dir

        copy_src_dir()
        copy_also_copy_files()
        copy_requirement_tests(mutants_dir)
        link_unmutated_source(mutants_dir)
        relative_source = Path("stock/models.py")
        covered_lines = collect_covered_lines(coverage_file)
        excluded_lines = set()
        if not covered_lines:
            raise RuntimeError(
                "The requirement tests did not cover stock/models.py; "
                "no mutation sample can be measured."
            )

        source = SOURCE_FILE.read_text(encoding="utf-8")
        mutated = mutate_file_contents(
            filename=relative_source.as_posix(),
            code=source,
            covered_lines=covered_lines,
            coverage_excluded_lines=excluded_lines,
        )
        candidates = sorted(
            get_mutant_name(relative_source, name)
            for name in mutated.mutant_names
            if name.startswith("xǁStockItemǁ")
            and name.split("__mutmut_", maxsplit=1)[0].rsplit("ǁ", maxsplit=1)[-1]
            in IN_SCOPE_METHODS
        )
        if not candidates:
            raise RuntimeError(
                "No covered mutants were generated for StockItem methods."
            )

        count = min(sample_size, len(candidates))
        selected = sorted(random.Random(SEED).sample(candidates, count))
        with sample_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["seed", "sample_index", "mutant_name"])
            writer.writerows(
                [SEED, index, name] for index, name in enumerate(selected, start=1)
            )

        mutmut_command = [sys.executable, "-m", "mutmut"]
        command = [
            *mutmut_command,
            "run",
            "--max-children",
            "1",
            *selected,
        ]
        deadline_seconds = timebox_minutes * 60
        started = time.monotonic()
        process = subprocess.Popen(
            command,
            cwd=BACKEND_ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            command_output, _ = process.communicate(timeout=deadline_seconds)
            return_code = process.returncode
        except subprocess.TimeoutExpired:
            timed_out = True
            try:
                os.killpg(process.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                command_output, _ = process.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                try:
                    os.killpg(process.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                command_output, _ = process.communicate()
            return_code = 124

        elapsed = time.monotonic() - started
        log_path.write_text(command_output, encoding="utf-8")

        results_command = [*mutmut_command, "results", "--all=true"]
        results_run = subprocess.run(
            results_command,
            cwd=BACKEND_ROOT,
            text=True,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            check=False,
        )
        results_path.write_text(results_run.stdout, encoding="utf-8")

        statuses = {}
        selected_set = set(selected)
        for line in results_run.stdout.splitlines():
            stripped = line.strip()
            if ": " not in stripped:
                continue
            name, status = stripped.rsplit(": ", maxsplit=1)
            if name in selected_set:
                statuses[name] = status

        with outcomes_path.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.writer(stream)
            writer.writerow(["mutant_name", "outcome"])
            writer.writerows(
                [name, statuses.get(name, "not reported")] for name in selected
            )

        counts = {}
        for status in statuses.values():
            counts[status] = counts.get(status, 0) + 1
        if "libgobject-2.0-0" in command_output:
            result_note = (
                "M4 result: BLOCKED; mutmut could not initialize WeasyPrint "
                "because libgobject-2.0-0 is unavailable. No score is valid."
            )
        elif return_code != 0 or timed_out:
            result_note = (
                "M4 result: BLOCKED; the mutmut test process did not complete "
                "successfully. No score is valid."
            )
        else:
            result_note = "M4 result: completed; inspect per-mutant outcomes."
        summary_lines = [
            f"mutmut version: {mutmut_version()}",
            f"sampling seed: {SEED}",
            f"covered StockItem mutants available: {len(candidates)}",
            f"mutants selected: {count}",
            f"timebox minutes: {timebox_minutes}",
            f"mutmut elapsed seconds: {elapsed:.1f}",
            f"mutmut timed out: {timed_out}",
            f"mutmut exit status: {return_code}",
            result_note,
            "recorded outcomes: "
            + (", ".join(f"{key}={value}" for key, value in sorted(counts.items()))
               or "none"),
            f"mutmut log: {log_path}",
            f"results list: {results_path}",
            f"sample list: {sample_path}",
            f"outcomes CSV: {outcomes_path}",
        ]
        summary_path.write_text("\n".join(summary_lines) + "\n", encoding="utf-8")
        print("\n".join(summary_lines))
        print(command_output[-12000:])
        return return_code if not timed_out else 124
    finally:
        if SETUP_CONFIG.exists():
            SETUP_CONFIG.unlink()
        if mutants_dir.exists():
            shutil.rmtree(mutants_dir)


def mutmut_version():
    result = subprocess.run(
        [sys.executable, "-m", "pip", "show", "mutmut"],
        text=True,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        check=False,
    )
    for line in result.stdout.splitlines():
        if line.startswith("Version:"):
            return line.split(":", maxsplit=1)[1].strip()
    return "unknown"


def main():
    args = parse_args()
    ensure_inputs()
    sys.argv = [sys.argv[0]]
    return run_mutation(args.sample_size, args.timebox_minutes)


if __name__ == "__main__":
    raise SystemExit(main())
