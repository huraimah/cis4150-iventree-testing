#!/usr/bin/env python3
"""Runs every seeded fault against the project's unit, API, system, and UI tests."""

import csv
import os
import signal
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from urllib.parse import urlsplit

import run_fault_matrix as common


PROJECT_ROOT = common.PROJECT_ROOT
INVENTREE_ROOT = common.INVENTREE_ROOT
BACKEND_ROOT = INVENTREE_ROOT / "src" / "backend" / "InvenTree"
FRONTEND_ROOT = INVENTREE_ROOT / "src" / "frontend"
EVIDENCE_DIR = (
    PROJECT_ROOT / "evidence" / "stock-requirements" / "cross_layer_matrix"
)
API_URL = "http://localhost:8000"
UI_URL = "http://localhost:5173"
LAYERS = {
    "unit": [PROJECT_ROOT / "tests" / "test_stock_unit_requirements.py"],
    "api": [PROJECT_ROOT / "tests" / "test_stock_api_requirements.py"],
    "system": [
        PROJECT_ROOT / "system_tests" / "test_support.py",
        PROJECT_ROOT / "system_tests" / "test_stock_http.py",
    ],
    "ui": [PROJECT_ROOT / "ui_tests" / "test_stock_adjustments.py"],
}
SYSTEM_VARIABLES = (
    "INVENTREE_SYSTEM_USERNAME",
    "INVENTREE_SYSTEM_PASSWORD",
    "INVENTREE_SYSTEM_PART_ID",
    "INVENTREE_SYSTEM_SOURCE_LOCATION_ID",
    "INVENTREE_SYSTEM_DESTINATION_LOCATION_ID",
    "INVENTREE_SYSTEM_STRUCTURAL_LOCATION_ID",
)


def write_log(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text)


def check_local_url(name, value, port):
    parsed = urlsplit(value)
    if (
        parsed.scheme != "http"
        or parsed.hostname not in {"127.0.0.1", "localhost"}
        or parsed.port != port
    ):
        raise RuntimeError(f"{name} must use local port {port}")


def prepare_environment():
    env = common.pytest_environment()
    required = [name for name in SYSTEM_VARIABLES if not env.get(name)]
    if required:
        raise RuntimeError("Missing system-test settings: " + ", ".join(required))

    if env.get("INVENTREE_SYSTEM_BASE_URL") != UI_URL:
        raise RuntimeError(f"Set INVENTREE_SYSTEM_BASE_URL to {UI_URL}")
    if env.get("INVENTREE_SYSTEM_API_BASE_URL") != API_URL:
        raise RuntimeError(f"Set INVENTREE_SYSTEM_API_BASE_URL to {API_URL}")
    check_local_url("INVENTREE_SYSTEM_BASE_URL", UI_URL, 5173)
    check_local_url("INVENTREE_SYSTEM_API_BASE_URL", API_URL, 8000)

    database = Path(env.get("INVENTREE_DB_NAME", "")).expanduser()
    if not database.is_file():
        raise RuntimeError("INVENTREE_DB_NAME must point to the isolated demo DB")
    temp_root = Path("/tmp").resolve()
    if Path(os.path.commonpath((str(database.resolve()), str(temp_root)))) != temp_root:
        raise RuntimeError("Refusing to run against a database outside /tmp")

    isolated_root = database.parent / "cross-layer-runtime"
    for name, folder in (
        ("INVENTREE_MEDIA_ROOT", "media"),
        ("INVENTREE_STATIC_ROOT", "static"),
        ("INVENTREE_BACKUP_DIR", "backup"),
    ):
        path = isolated_root / folder
        path.mkdir(parents=True, exist_ok=True)
        env[name] = str(path)

    env.update(
        {
            "INVENTREE_DEBUG": "True",
            "INVENTREE_LOG_LEVEL": "WARNING",
            "INVENTREE_PLUGINS_ENABLED": "True",
            "INVENTREE_SITE_URL": API_URL,
            "INVENTREE_FRONTEND_API_HOST": API_URL,
            "INVENTREE_CORS_ORIGIN_ALLOW_ALL": "True",
            "INVENTREE_BASIC_AUTH_ENABLED": "True",
            "INVENTREE_COOKIE_SAMESITE": "False",
            "INVENTREE_LOGIN_ATTEMPTS": "3",
        }
    )
    return env


def require_free_port(port):
    with socket.socket() as sock:
        try:
            sock.bind(("127.0.0.1", port))
        except OSError as exc:
            raise RuntimeError(f"Local port {port} is already in use") from exc


def wait_for_url(url, process, log_path, timeout=120):
    deadline = time.monotonic() + timeout
    last_error = "not yet responding"
    while time.monotonic() < deadline:
        if process.poll() is not None:
            tail = log_path.read_text(errors="replace")[-4000:] if log_path.exists() else ""
            raise RuntimeError(f"Service exited before {url} became ready:\n{tail}")
        try:
            with urllib.request.urlopen(url, timeout=2):
                return
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_error = str(exc)
            time.sleep(0.5)
    raise RuntimeError(f"Timed out waiting for {url}: {last_error}")


def start_backend(env, log_path):
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = log_path.open("w")
    process = subprocess.Popen(
        [
            sys.executable,
            "-u",
            str(BACKEND_ROOT / "manage.py"),
            "runserver",
            "127.0.0.1:8000",
            "--noreload",
        ],
        cwd=BACKEND_ROOT,
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    try:
        wait_for_url(f"{API_URL}/api/", process, log_path)
    except Exception:
        stop_process(process, log)
        raise
    return process, log


def start_vite(env, log_path):
    vite = FRONTEND_ROOT / "node_modules" / ".bin" / "vite"
    if not vite.is_file():
        raise RuntimeError(f"Vite executable is missing: {vite}")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    log = log_path.open("w")
    process = subprocess.Popen(
        [
            str(vite),
            "--host",
            "127.0.0.1",
            "--port",
            "5173",
            "--strictPort",
        ],
        cwd=FRONTEND_ROOT,
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
    )
    try:
        wait_for_url(UI_URL, process, log_path)
    except Exception:
        stop_process(process, log)
        raise
    return process, log


def stop_process(process, log):
    if process.poll() is None:
        process.terminate()
        try:
            process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait()
    log.close()


def run_layer(layer, test_paths, env, stem):
    xml_path = EVIDENCE_DIR / f"{stem}_{layer}.xml"
    log_path = EVIDENCE_DIR / f"{stem}_{layer}.log"
    command = [
        sys.executable,
        "-m",
        "pytest",
        "-c",
        str(PROJECT_ROOT / "pytest.ini"),
        "--reuse-db",
        "-q",
        f"--junitxml={xml_path}",
        *(str(path) for path in test_paths),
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
    output = result.stdout or ""
    write_log(log_path, output)

    cases = []
    if xml_path.is_file():
        cases = ET.parse(xml_path).findall(".//testcase")
    failures = sum(case.find("failure") is not None for case in cases)
    errors = sum(case.find("error") is not None for case in cases)
    skipped = sum(case.find("skipped") is not None for case in cases)
    if not cases:
        status = "ERROR"
    elif failures:
        status = "KILLED"
    elif errors or result.returncode:
        status = "ERROR"
    elif skipped == len(cases):
        status = "BLOCKED"
    else:
        status = "SURVIVED"
    return {
        "status": status,
        "elapsed_seconds": f"{time_from_xml(cases):.2f}",
        "tests": len(cases),
        "failures": failures,
        "errors": errors,
        "skipped": skipped,
        "return_code": result.returncode,
        "log": log_path.name,
    }


def time_from_xml(cases):
    return sum(float(case.get("time", 0)) for case in cases)


def run_baseline(env):
    outcomes = {}
    for layer in ("system", "ui"):
        outcomes[layer] = run_layer(layer, LAYERS[layer], env, f"clean_{layer}")
    if outcomes["system"]["status"] not in {"SURVIVED"}:
        raise RuntimeError("Clean system-test baseline failed; see its evidence log")
    if outcomes["ui"]["status"] not in {"SURVIVED", "BLOCKED"}:
        raise RuntimeError("Clean UI baseline failed; see its evidence log")
    return outcomes


def run_matrix(faults, env):
    fields = [
        "id",
        "requirement",
        "origin_layer",
        "category",
        "unit",
        "api",
        "system",
        "ui",
        "unit_seconds",
        "api_seconds",
        "system_seconds",
        "ui_seconds",
        "notes",
    ]
    rows = []
    for fault in faults:
        patch_path = common.FAULT_DIR / fault["patch"]
        target = common.patch_target(patch_path)
        applied = False
        row = {
            "id": fault["id"],
            "requirement": fault["requirement"],
            "origin_layer": fault["origin_layer"],
            "category": fault["category"],
            "notes": "",
        }
        try:
            applied_result = common.run(
                ["git", "apply", str(patch_path)], cwd=PROJECT_ROOT
            )
            if applied_result.returncode:
                raise RuntimeError(f"Patch failed to apply: {applied_result.stdout}")
            applied = True
            if fault["id"] == "F12":
                time.sleep(3)

            backend, backend_log = start_backend(
                env, EVIDENCE_DIR / f"{fault['id']}_server.log"
            )
            try:
                for layer, test_paths in LAYERS.items():
                    result = run_layer(layer, test_paths, env, fault["id"])
                    row[layer] = result["status"]
                    row[f"{layer}_seconds"] = result["elapsed_seconds"]
                    row["notes"] += (
                        f"{layer}: {result['tests']} tests, "
                        f"{result['failures']} failed, {result['errors']} errors, "
                        f"{result['skipped']} skipped; "
                        f"log={result['log']}; "
                    )
            finally:
                stop_process(backend, backend_log)
        except Exception as exc:
            for layer in LAYERS:
                row.setdefault(layer, "ERROR")
                row.setdefault(f"{layer}_seconds", "")
            row["notes"] += str(exc)
            write_log(
                EVIDENCE_DIR / f"{fault['id']}_runner_error.log",
                f"{type(exc).__name__}: {exc}\n",
            )
        finally:
            if applied:
                reverted = common.run(
                    ["git", "apply", "--reverse", str(patch_path)],
                    cwd=PROJECT_ROOT,
                )
                if reverted.returncode:
                    write_log(
                        EVIDENCE_DIR / f"{fault['id']}_revert_error.log",
                        reverted.stdout or "",
                    )
                    raise RuntimeError(
                        f"Failed to reverse {fault['id']}; inspect source immediately"
                    )
                common.ensure_source_clean(target)

        rows.append(row)
        print(
            f"{fault['id']}: "
            + ", ".join(f"{layer}={row[layer]}" for layer in LAYERS),
            flush=True,
        )

    output_path = EVIDENCE_DIR / "cross_layer_detection_matrix.csv"
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)
    return rows, output_path


def handle_termination(_signum, _frame):
    raise KeyboardInterrupt


def main():
    signal.signal(signal.SIGTERM, handle_termination)
    EVIDENCE_DIR.mkdir(parents=True, exist_ok=True)
    common.fail_if_unprepared()
    for layer_paths in LAYERS.values():
        missing = [path for path in layer_paths if not path.is_file()]
        if missing:
            raise RuntimeError("Missing test files: " + ", ".join(map(str, missing)))
    env = prepare_environment()
    with (common.FAULT_DIR / "fault_catalog.csv").open(newline="") as stream:
        faults = list(csv.DictReader(stream))
    if len(faults) != 12:
        raise RuntimeError(f"Expected 12 catalog faults, found {len(faults)}")

    for port in (8000, 5173):
        require_free_port(port)
    for fault in faults:
        patch_path = common.FAULT_DIR / fault["patch"]
        target = common.patch_target(patch_path)
        common.ensure_source_clean(target)
        checked = common.run(
            ["git", "apply", "--check", str(patch_path)],
            cwd=PROJECT_ROOT,
        )
        if checked.returncode:
            raise RuntimeError(f"{fault['id']} patch check failed: {checked.stdout}")

    backend = backend_log = vite = vite_log = None
    try:
        backend, backend_log = start_backend(
            env, EVIDENCE_DIR / "clean_server.log"
        )
        vite, vite_log = start_vite(env, EVIDENCE_DIR / "vite.log")
        baseline = run_baseline(env)
        write_log(
            EVIDENCE_DIR / "clean_baseline.txt",
            "\n".join(
                f"{layer}: {result['status']} ({result['tests']} tests, "
                f"{result['elapsed_seconds']} test seconds)"
                for layer, result in baseline.items()
            )
            + "\n",
        )
        stop_process(backend, backend_log)
        backend = None

        rows, output_path = run_matrix(faults, env)
    finally:
        if backend is not None:
            stop_process(backend, backend_log)
        if vite is not None:
            stop_process(vite, vite_log)

    incomplete = any(
        row[layer] in {"ERROR", "BLOCKED"}
        for row in rows
        for layer in LAYERS
    )
    print(f"Cross-layer matrix: {output_path}")
    return 1 if incomplete else 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except KeyboardInterrupt:
        print("Interrupted; active fault patch is restored in its cleanup path.", file=sys.stderr)
        raise SystemExit(130)
