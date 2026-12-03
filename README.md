# CIS*4150 InvenTree stock testing

This project tests InvenTree's stock quantity-adjustment behavior against REQ-S01 through REQ-S15. It includes unit/API tests, tests against a running instance, UI tests, and seeded faults for checking which tests catch specific mistakes.

## Project files

- `analysis/stock-requirements/` contains the requirements, input partitions, and predicate coverage tables.
- `tests/` contains the unit and API tests.
- `system_tests/` contains tests that call a separately running InvenTree instance over HTTP.
- `ui_tests/` contains browser-based tests.
- `patches/stock-requirements/` contains the fault catalog and the 12 seeded fault patches. These are test inputs, not production changes.
- `runners/` contains the test, fault-matrix, and mutation runners.
- `evidence/stock-requirements/` contains test reports and fault-detection results.

## Setup from a clean checkout

### Prerequisites

- Git
- Python 3.13
- Node.js 24 with Corepack (the pinned InvenTree frontend uses Yarn 1.22.22)
- Chrome or Chromium and a matching ChromeDriver for Selenium UI tests. Selenium Manager can download a driver when network access is available.

### Clone and install

Run these commands from the directory where you want the project:

```sh
git clone https://github.com/huraimah/cis4150-iventree-testing.git
cd cis4150-iventree-testing
git clone https://github.com/inventree/InvenTree.git inventree
git -C inventree checkout a8a867400dc8cba936c1435ff5814245b3b33f90

python3.13 -m venv venv
source ./venv/bin/activate
python -m pip install --upgrade pip invoke
corepack enable
```

Create a disposable database and data directories under `/tmp`. `invoke dev.setup-dev --tests` installs InvenTree's pinned development dependencies, applies database migrations, and loads the demo dataset. This setup command replaces data in the configured database; do not point it at a database you need to keep.

```sh
mkdir -p /tmp/iventree-stock-demo/{media,static,backup}
source ./env.sh
export INVENTREE_DB_ENGINE=sqlite3
export INVENTREE_DB_NAME=/tmp/iventree-stock-demo/db.sqlite3
export INVENTREE_MEDIA_ROOT=/tmp/iventree-stock-demo/media
export INVENTREE_STATIC_ROOT=/tmp/iventree-stock-demo/static
export INVENTREE_BACKUP_DIR=/tmp/iventree-stock-demo/backup
export INVENTREE_CONFIG_FILE=/tmp/iventree-stock-demo/config.yaml
export INVENTREE_SECRET_KEY_FILE=/tmp/iventree-stock-demo/secret.txt

(cd inventree && invoke dev.setup-dev --tests)
python -m pip install "mutmut==3.9.0" selenium
(cd inventree/src/frontend && corepack yarn install --frozen-lockfile)
(cd inventree/src/frontend && corepack yarn playwright install chromium)
```

The upstream `requirements-dev.txt` installed by the Invoke task provides pytest, pytest-django, and coverage. `mutmut` and Selenium are installed separately above. The demo dataset is fetched by InvenTree's setup task; its default branch can change over time, and the database and fixture IDs are not included in this repository. For an exact rerun, record the demo-dataset revision and use the same fixture IDs.

### Configure the system and UI tests

With the environment variables above still set, list candidate part/source-location pairs with positive, non-serialized stock and available locations:

```sh
cd inventree
python src/backend/InvenTree/manage.py shell -c 'from django.db.models import Q; from InvenTree.stock.models import StockItem, StockLocation; print("part_id, source_location_id:", list(StockItem.objects.filter(quantity__gt=0).filter(Q(serial="") | Q(serial__isnull=True)).values_list("part_id", "location_id").distinct()[:20])); print("locations (id, name, structural):", list(StockLocation.objects.values_list("pk", "name", "structural")))'
cd ..
```

Use one printed pair for `INVENTREE_SYSTEM_PART_ID` and `INVENTREE_SYSTEM_SOURCE_LOCATION_ID`. Set `INVENTREE_SYSTEM_DESTINATION_LOCATION_ID` to a different non-structural location and `INVENTREE_SYSTEM_STRUCTURAL_LOCATION_ID` to a location whose `structural` value is `True`. The demo dataset's local test account is `admin` / `inventree`.

```sh
export INVENTREE_SYSTEM_BASE_URL=http://localhost:5173
export INVENTREE_SYSTEM_API_BASE_URL=http://localhost:8000
export INVENTREE_SYSTEM_USERNAME=admin
export INVENTREE_SYSTEM_PASSWORD=inventree
export INVENTREE_SYSTEM_PART_ID=PART_ID
export INVENTREE_SYSTEM_SOURCE_LOCATION_ID=SOURCE_LOCATION_ID
export INVENTREE_SYSTEM_DESTINATION_LOCATION_ID=DESTINATION_LOCATION_ID
export INVENTREE_SYSTEM_STRUCTURAL_LOCATION_ID=STRUCTURAL_LOCATION_ID
```

Replace the four ID values with integers from the preceding query. The cross-layer runner starts the backend and Vite frontend on ports 8000 and 5173; make sure those ports are free before running it. It also checks that the database is under `/tmp`.

## Running the tests

From the project root, activate the Python environment and run the unit and API tests:

```sh
source ./env.sh
source ./venv/bin/activate
./runners/run_tests.sh
```

The runner saves a log and JUnit report under `evidence/stock-requirements/logs/`.

The system and UI tests need a dedicated test instance. Set the required `INVENTREE_SYSTEM_*` environment variables before running them. `INVENTREE_SYSTEM_API_BASE_URL` is optional and defaults to `INVENTREE_SYSTEM_BASE_URL`; set it separately when the browser app and API are served from different local ports. Never target production.

To run the seeded-fault matrix:

```sh
./runners/run_fault_matrix.sh
```

The runner checks that the InvenTree checkout is at the expected commit, verifies the patches, and restores each patch after its test. F12 needs the system-test settings and a working browser; without them, it is reported as blocked.

To compare InvenTree's prewritten Django stock suite against the same faults:

```sh
./runners/run_upstream_fault_matrix.sh
```

This uses the saved clean per-test baseline rather than rerunning it, and compares each mutation with an isolated test run. A fault counts as detected only when a previously passing test fails or errors; the two known baseline errors and five skips are not counted. The matrix and per-test logs are saved under `evidence/stock-requirements/upstream_fault_matrix/`.

Coverage runs for the upstream and project-authored suites are separate:

```sh
./run_coverage.sh upstream-baseline
./run_project_coverage.sh project-authored
```

`run_coverage.sh` runs InvenTree's prewritten `stock.tests` and `stock.test_api` suite. `run_project_coverage.sh` runs our 11 unit and 15 in-process API tests. Both write separately labeled coverage data, JSON, scope summaries, and logs under `evidence/coverage/`; the project-authored runner also writes a JUnit report. Use a new label for each run.

To run every seeded fault against all four of our test layers, prepare an isolated demo database under `/tmp`, activate the environment, and set local endpoints and the test fixture identifiers:

```sh
source ./env.sh
source ./venv/bin/activate
export INVENTREE_DB_NAME=/tmp/isolated-demo/db.sqlite3
export INVENTREE_SYSTEM_BASE_URL=http://localhost:5173
export INVENTREE_SYSTEM_API_BASE_URL=http://localhost:8000
# Set INVENTREE_SYSTEM_USERNAME, INVENTREE_SYSTEM_PASSWORD, and the four
# INVENTREE_SYSTEM_*_ID variables for the fixture in that disposable database.
python ./runners/run_cross_layer_fault_matrix.py
```

This runner starts and stops the local backend and Vite frontend, checks that the DB is under `/tmp`, runs clean system/UI preflights, then records unit, in-process API, live HTTP system, and Selenium UI outcomes for each fault. It uses ports 8000 and 5173. Results and per-layer logs are saved under `evidence/stock-requirements/cross_layer_matrix/`.

To run the mutation sample:

```sh
bash runners/run_mutation.sh
```

It samples 50 mutants from selected `StockItem` methods in `stock/models.py` and tests them with the unit and API suites. The run is timeboxed to 90 minutes.

## Results

- Our focused unit/API suite (11 unit tests, 15 in-process API tests) passed all 26 tests in each of five clean runs. Pytest time had a 42.25-second median (38.65–48.35); wall time had a 45-second median (42–52). No failure varied across those runs. See `evidence/stock-requirements/repeatability/`.
- InvenTree's prewritten stock backend baseline was run three times: each run found 190 tests, with 183 passing, 2 repeatable errors, and 5 skips. The suite divided into 64 model tests (57 pass, 2 errors, 5 skips) and 126 API tests (all pass). Combined pytest time was 27.244–27.530 seconds (27.248-second median); wall time was 59–66 seconds. See `evidence/results.csv` and `evidence/logs/`.
- Against the same 12 seeded faults, InvenTree's prewritten Django stock suite detected 6 of the 11 backend faults (F02, F05, F07, F08, F09 and F10). F01, F03, F04, F06 and F11 survived; F12 is frontend-only and was expected not to affect Django tests. Each run was compared test-by-test with the saved clean baseline (190 tests: 183 pass, 2 known errors, 5 skips); only new failures/errors in previously passing tests counted. See `evidence/stock-requirements/upstream_fault_matrix/upstream_django_detection_matrix.csv`.
- One coverage run of InvenTree's 190 prewritten backend tests measured 83.8% statement and 78.5% branch coverage across the in-scope `StockItem` model functions. A separate run of our 26 project-authored tests passed in 73.39 seconds and measured 58.8% statement and 46.9% branch coverage across those functions. These are different test populations; coverage is descriptive, not a measure of whether assertions detect faults. See `evidence/coverage/baseline_scope.txt` for upstream coverage and `evidence/coverage/project_authored_scope.txt` for our tests.
- InvenTree's prewritten stock Playwright baseline passed 20 tests in Chromium in 2.3 minutes across `pui_stock.spec.ts` and `pui_stock_actions.spec.ts`. It was a single run, not a flakiness study. See `evidence/stock-requirements/baselines/playwright-chromium.log`.
- The upstream Playwright `Stock - Stock Actions` test ran once with F12 applied and passed (1 test, 33.8 seconds), so it did not detect F12 in that run. This was a focused mutation run, not a second full-suite baseline. See `evidence/stock-requirements/upstream_fault_matrix/playwright_F12_mutation_bounded.log`; earlier blocked attempts are retained in `playwright_F12.log`.
- Our clean local system baseline passed 3 live HTTP requirement tests (plus 1 endpoint-configuration check) in all three runs: 3.00, 2.95, and 2.93 test seconds (2.95 median; 2.93–3.00 range). The Selenium baseline passed its UI test in all three runs: 10.53, 9.75, and 6.30 test seconds (9.75 median; 6.30–10.53 range). No outcomes varied in these small samples. See `evidence/stock-requirements/repeatability/system_ui_summary.csv`.
- The full 12-fault cross-layer matrix is in `evidence/stock-requirements/cross_layer_matrix/cross_layer_detection_matrix.csv`. Unit tests killed 8 faults, API tests 4, system tests 0, and UI tests 1; F08 was shared by unit and API. Thus unit+API killed 11/12 (91.7%), and the UI test uniquely killed F12, bringing the combined result to 12/12. These counts describe this seeded fault set, not general layer effectiveness. Matrix-run median test times were 36.63s (unit), 37.66s (API), 2.94s (system), and 7.21s (UI); they are fault-run timings, not clean-suite timing estimates.
- The mutmut run selected 50 of 99 covered candidates: 6 were killed and 44 survived. All candidates were in `StockItem.can_merge` or `StockItem.clean`. Mutmut 3.9.0 skips most decorated functions, including the transactional adjustment methods, so this score does not measure `add_stock`, `take_stock`, `splitStock`, `move`, or `updateQuantity`. The seeded faults separately exercise several of those methods.
- Survivor review is recorded in `evidence/stock-requirements/mutation/survivor_classification.csv`: 27 behavioral test-gap candidates, 16 error-message/field-key changes that the tests do not assert, and 1 unverified equivalence candidate. No survivor is confirmed equivalent.
- The upstream API performance tests were not run: collection failed because `inventree.api.InvenTreeAPI` is missing from this environment. The benchmark file was statically inspected (42 parametrized cases), but there are no valid benchmark timings.

## Mapping the report to the evidence

| Report item | Evidence file(s) |
|---|---|
| Table 1: test counts per layer | Our suites: `tests/`, `system_tests/`, `ui_tests/`. InvenTree Django 64 + 126: `evidence/results.csv`, `evidence/logs/`. Playwright 20: `evidence/stock-requirements/baselines/playwright-chromium.log`. Benchmark 42 cases (read, not run): `evidence/stock-requirements/baselines/api-benchmark-summary.txt` |
| Table 2: requirements and the faults aimed at them | `analysis/stock-requirements/requirements_matrix.csv`, `input_partitions.csv`, `predicate_coverage.csv`; `patches/stock-requirements/fault_catalog.csv` |
| Table 3: measures and tools | `runners/`, `analysis/scope_coverage.py`, `coverage.rc` |
| Table 4: clean-code results | Django baseline: `evidence/results.csv`, `evidence/logs/`. Our unit and API tests: `evidence/stock-requirements/repeatability/backend-summary.txt`. System and UI: `evidence/stock-requirements/repeatability/system_ui_summary.csv`. Coverage: `evidence/coverage/baseline_scope.txt` and `project_authored_scope.txt`. Playwright: `baselines/playwright-chromium.log` |
| Table 5: faults caught by each suite | Our four layers: `evidence/stock-requirements/cross_layer_matrix/cross_layer_detection_matrix.csv`. InvenTree Django suite: `evidence/stock-requirements/upstream_fault_matrix/upstream_django_detection_matrix.csv`. Playwright on F12: `upstream_fault_matrix/playwright_F12_summary.txt` and `playwright_F12_mutation_bounded.log`. First unit and API matrix: `evidence/stock-requirements/fault_matrix/detection_matrix.csv` |
| Section 4.1: benchmark file | `evidence/stock-requirements/baselines/api-benchmark-1.log` (collection error) |
| Section 4.4: mutation testing | `evidence/stock-requirements/mutation/summary.txt`, `sampled_mutants.csv`, `mutant_outcomes.csv`, `survivor_classification.csv` |
| Section 4.5: run times and cost | `cross_layer_detection_matrix.csv` (`*_seconds` columns), `upstream_django_detection_matrix.csv` (`elapsed_seconds`); test-code lines are `wc -l` of the files in `tests/`, `system_tests/`, `ui_tests/` |
| Appendix B, Table B1: coverage per method | `evidence/coverage/baseline_scope.csv`, `evidence/coverage/project_authored_scope.csv` |
| Appendix A: work history | `evidence/WORKLOG.md` and the git log |

## REQ-S10 decision

The team approved this interpretation of REQ-S10: removing more than the available quantity removes only what is in stock, and transferring more than the available quantity moves the existing item without creating extra stock. The unit and API tests verify this behavior.

## Interpretation and limitations

The project-authored unit and in-process API suites jointly detected all 11 seeded backend faults; the live HTTP suite detected none of the 12 seeded faults. This points to gaps in these particular system-test oracles (for example, they do not assert audit-event creation), not that system testing is generally ineffective. The Selenium test uniquely detected the frontend default-value fault. Unit plus API was the smallest tested combination reaching the provisional 90% target for this fault set. These results do not establish how the layers perform against faults beyond the ones seeded here.

The five repeated clean runs support a limited repeatability claim for our focused unit/API suite. The upstream backend's two errors repeated in all three runs. Our local system and Selenium suites passed all three clean runs without outcome variation, but these small samples do not establish robust flakiness rates; the upstream Playwright clean baseline and focused F12 mutation test were each run once. Matrix timings are useful for rough cost comparison, but test populations and pass/fail paths differ. The upstream performance benchmark remains blocked, and the mutmut sample excludes the main transactional adjustment methods. The seeded faults are artificial and do not establish detection of real defects.
