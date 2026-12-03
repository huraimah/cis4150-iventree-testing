# Project work log

Entries are summarized from the repository's Git history; commit IDs identify the recorded implementation and evidence.

## 2026-11-28 - Huraima Fatima

- Created the repository scaffold and evidence layout (`d8b6018`).
- Set up the environment, pinned the InvenTree checkout, and recorded three clean backend baseline runs (`6b50c28`).
- Added the initial backend coverage runner and scope report (`6865713`).

## 2026-11-29 - Huraima Fatima

- Defined the stock requirements, input partitions, predicate-coverage matrix, and seeded faults F01–F12 (`a2be63f`).

## 2026-11-30 - Hamza Memon

- Added the requirement-focused unit/API test work, runners, fault-matrix evidence, and related test configuration (`8ad14f5`).

## 2026-12-02 - Duaa Imran

- Added live HTTP system tests and Selenium UI tests, with F12 detection evidence and clean-baseline logs (`2a3901b`; merged in `93b5fc7`).

## 2026-12-02 - Huraima Fatima

- Recorded the UI/API baseline runs (`9a3d2b1`), seeded-fault matrix (`191ffce`), and mutation-analysis runs and survivor classifications (`1999c9b`).
- Added the project-authored test coverage runner and separate coverage evidence (`2770f60`).
- Ran the final seeded-fault comparisons and added the upstream Django runner and evidence (`90e218c`). The prewritten Django suite detected 6 of 11 backend faults.
- Ran the focused upstream Playwright `Stock - Stock Actions` test with F12 applied. It passed, so the upstream UI test did not detect F12 in this run. The patch was restored. See `stock-requirements/upstream_fault_matrix/playwright_F12_mutation_bounded.log`.
