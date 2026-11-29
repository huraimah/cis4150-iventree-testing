# CIS*4150 InvenTree stock testing

This is our term project for testing InvenTree's stock quantity-adjustment behavior. I organized the requirements and seeded faults first; the tests and runners still need to be added back to this project. This root README is the only project guide; there is no separate testing guide.

## Where things are right now

- I put the three analysis tables in `analysis/stock-requirements/`.
- The fault catalog is at `patches/stock-requirements/fault_catalog.csv`, and the 12 patch files are in `patches/stock-requirements/patches/`.
- `tests/` does not have the stock requirement tests yet. Hamza will add the unit and API tests there.
- `system_tests/` is for tests that exercise the application through its running HTTP service.
- `ui_tests/` is for tests that exercise the user interface. The UI tests have not been added here yet.
- `runners/` is currently empty, and the pytest configuration is not in place. These need to be restored or added before we can run the new test suite and fault matrix.
- `evidence/` has results from earlier baseline and coverage work. It does not currently have evidence for this stock-requirements fault matrix.
- The root `faults/` folder is just an empty placeholder. The seeded faults are in `patches/`.


## What the analysis tables are for

- `requirements_matrix.csv` connects REQ-S01 through REQ-S15 to the relevant source code, proposed test cases, and notes.
- `input_partitions.csv` lists the input groups and boundary cases we plan to test.
- `predicate_coverage.csv` records selected compound conditions and cases that show how each condition affects the result.

The test references in these tables are provisional, not tests that already exist or have passed. Test locations, filenames, and names have not been decided. Before Hamza finalizes REQ-S10, we need to agree on what should happen when someone requests more stock than is available: should the operation be capped at the available amount, or rejected without changing stock? The table currently assumes capping.

## About the seeded faults

The files in `patches/stock-requirements/patches/` are deliberately faulty changes for testing. They are not production fixes. We should commit the patch files as test inputs, not apply them permanently or commit a modified InvenTree source tree.

F12 is a UI fault and needs a UI test. It also needs a separately configured InvenTree test instance. The system-test settings are supplied through `INVENTREE_SYSTEM_*` environment variables; credentials should never be committed. The F12 test reference in the catalog is provisional and should be updated after the test location and name are agreed.

## Remaining work

### Duaa - UI and system tests

- Please write UI tests in `ui_tests/`.
- Please write assigned system tests in `system_tests/`.

### Hamza - unit/API tests

- Please write the unit and API tests in `tests/`, using the analysis tables as a guide.
- Please add or confirm the project-root pytest configuration and shared test setup needed for those tests.
- Please confirm the REQ-S10 behavior with the team before making that test's expected result final.

### My remaining tasks

- Confirm the REQ-S10 decision and update the analysis tables if the team chooses something other than capping.
- Check that F01-F12 apply to the pinned InvenTree checkout with `git apply --check`. I should not leave any seeded fault applied to the source tree.
- Restore or add the runner scripts under `runners/`. The fault-matrix runner should check the clean baseline, apply each patch one at a time, run its oracle, reverse the patch, and save the results.
- After Duaa's and Hamza's tests and the runners are in place, run the clean suite and fault matrix from the project root. Review the results before making claims about which faults were detected. F12 will remain blocked until its system-test environment is configured.
- mutation testing
