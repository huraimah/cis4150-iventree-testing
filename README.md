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

## Running the tests

From the project root, activate the Python environment and run the unit and API tests:

```sh
source ./env.sh
source ./venv/bin/activate
./runners/run_tests.sh
```

The runner saves a log and JUnit report under `evidence/stock-requirements/logs/`.

The system and UI tests need a separate test instance. Set the required `INVENTREE_SYSTEM_*` environment variables before running them. Use only a dedicated test instance, not production.

To run the seeded-fault matrix:

```sh
./runners/run_fault_matrix.sh
```

The runner checks that the InvenTree checkout is at the expected commit, verifies the patches, and restores each patch after its test. F12 needs the system-test settings and a working browser; without them, it is reported as blocked.

To run the mutation sample:

```sh
bash runners/run_mutation.sh
```

It samples 50 mutants from selected `StockItem` methods in `stock/models.py` and tests them with the unit and API suites. The run is timeboxed to 90 minutes.

## Current results

- The unit and API suite passed 26 tests.
- The system and UI suite passed 4 tests.
- F01–F11 were killed by their assigned tests.
- F12 was killed: its UI test failed on the seeded fault, then passed against the restored code. The details are in `evidence/stock-requirements/duaa/` and the detection matrix.
- The mutation sample completed: 6 of 50 mutants were killed and 44 survived (12% raw score). This sample contained mutants only in `StockItem.can_merge` and `StockItem.clean`; it does not measure the other adjustment methods or all of InvenTree.

## REQ-S10 decision

The team approved this interpretation of REQ-S10: removing more than the available quantity removes only what is in stock, and transferring more than the available quantity moves the existing item without creating extra stock. The unit and API tests verify this behavior.

## Next step

Review the 44 surviving mutants and decide which represent real test gaps and which may be equivalent. Add tests for genuine gaps and rerun the sample if the tests change.
