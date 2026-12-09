# Experimental test-check prototype

## Method

The prototype used the experimental verifier on 20 recent non-merge commits from each project (40 commits total). For each commit with at least one HIGH or MEDIUM hunk, it ran the test command once on a temporary baseline copy, then reversed up to three hunks in separate temporary copies and ran the command again. No test command was run for commits with no eligible hunks. The verifier command was `python -m pytest -x -q`; each invocation used a 300-second timeout. Temporary copies were removed after each commit.

Runs were performed on Windows with Python 3.14.3 and pytest 9.2.0. Click started at `08b803cf32ceb2ae6a772c62d5da42757a897d44`; Flask started at `49943b5a94413a530761350f04e896f76e8d620e`. Times below cover baseline and hunk checks only, not Git checkout/diff preparation.

## Results

| Project | Commits | No eligible hunks | Checked | Baseline/setup failed | Hunk checks | Conclusive | Test failed without change | No failure without change | Inconclusive hunks | Total verifier time (s) | Median non-zero commit time (s) |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Click | 20 | 11 | 9 | 0 | 16 | 16 | 3 | 13 | 0 | 1807.223 | 180.337 |
| Flask | 20 | 14 | 5 | 1 | 13 | 13 | 4 | 9 | 0 | 779.347 | 126.322 |

### Per-commit measurements

#### Click

| # | Commit | Eligible hunks | Outcome summary | Runtime (s) |
|---:|---|---:|---|---:|
| 1 | `34e513b40280` | 0 | no eligible hunks | 0.000 |
| 2 | `884772088134` | 0 | no eligible hunks | 0.000 |
| 3 | `a2b9b2f29580` | 27 | 3 no failure | 296.473 |
| 4 | `cad975587f91` | 0 | no eligible hunks | 0.000 |
| 5 | `7996a89c5a4c` | 2 | 1 fails, 1 no failure | 189.371 |
| 6 | `94ad94f33ca7` | 0 | no eligible hunks | 0.000 |
| 7 | `90a2973f85ff` | 1 | 1 fails | 124.140 |
| 8 | `40134e1a8521` | 3 | 3 no failure | 391.475 |
| 9 | `cf19179e8e2f` | 1 | 1 no failure | 111.315 |
| 10 | `1ff766d6a38c` | 0 | no eligible hunks | 0.000 |
| 11 | `df7fe0b97297` | 6 | 3 no failure | 200.347 |
| 12 | `9048ab0c885f` | 1 | 1 no failure | 180.337 |
| 13 | `ff0c3692a06e` | 0 | no eligible hunks | 0.000 |
| 14 | `c4dd0cd968f6` | 0 | no eligible hunks | 0.000 |
| 15 | `5c1963ae06bf` | 0 | no eligible hunks | 0.000 |
| 16 | `685dadf1499d` | 1 | 1 no failure | 150.298 |
| 17 | `c53d3732b98c` | 0 | no eligible hunks | 0.000 |
| 18 | `f8c5a8efc17d` | 0 | no eligible hunks | 0.000 |
| 19 | `9f0bcdf0d868` | 1 | 1 fails | 163.467 |
| 20 | `b90faad1788b` | 0 | no eligible hunks | 0.000 |

#### Flask

| # | Commit | Eligible hunks | Outcome summary | Runtime (s) |
|---:|---|---:|---|---:|
| 1 | `bfc8f983871d` | 0 | no eligible hunks | 0.000 |
| 2 | `d04a0c15a83c` | 0 | no eligible hunks | 0.000 |
| 3 | `f2ef7a553e80` | 1 | 1 no failure | 80.189 |
| 4 | `d086db856be1` | 0 | no eligible hunks | 0.000 |
| 5 | `329c32b91693` | 0 | no eligible hunks | 0.000 |
| 6 | `41cb747cd5a9` | 0 | no eligible hunks | 0.000 |
| 7 | `7689f98403e2` | 6 | 1 fails, 2 no failure | 129.285 |
| 8 | `d73fa1cdcbd8` | 0 | no eligible hunks | 0.000 |
| 9 | `d318b6834711` | 0 | no eligible hunks | 0.000 |
| 10 | `2a8a38b051fc` | 0 | no eligible hunks | 0.000 |
| 11 | `89992954ec71` | 0 | no eligible hunks | 0.000 |
| 12 | `3596b1ab61ce` | 0 | no eligible hunks | 0.000 |
| 13 | `7203feabf723` | 0 | no eligible hunks | 0.000 |
| 14 | `de8429ffda8c` | 0 | no eligible hunks | 0.000 |
| 15 | `81798b406f97` | 0 | no eligible hunks | 0.000 |
| 16 | `8b4fd5d18611` | 4 | 3 fails | 123.358 |
| 17 | `30d1c5d6fcbd` | 3 | 3 no failure | 202.502 |
| 18 | `ff6fa22f4d96` | 8 | 3 no failure | 229.107 |
| 19 | `5ce121dd841e` | 0 | no eligible hunks | 0.000 |
| 20 | `8285adf5a4f5` | 5 | baseline or setup failed | 14.906 |

## Ten selected examples

| Project / commit | Hunk | Observed result | Evidence |
|---|---|---|---|
| Click `a2b9b2f29580` | `pyproject.toml:108` | no test failed without this change | Test command exited 0. |
| Click `7996a89c5a4c` | `tests/test_compat.py:245` | a test fails without this change | `test_truncate_visible` raised `NameError: _truncate_visible` was not defined. |
| Click `90a2973f85ff` | `tests/test_termui.py:1442` | a test fails without this change | `test_prompt_and_confirm_ansi_respects_color` raised `NameError: expect` was not defined. |
| Click `40134e1a8521` | `pyproject.toml:147` | no test failed without this change | Test command exited 0. |
| Click `9f0bcdf0d868` | `tests/test_options.py:146` | a test fails without this change | The deprecated-option output differed from the assertion. |
| Flask `f2ef7a553e80` | `tests/test_basic.py:1076` | no test failed without this change | Test command exited 0. |
| Flask `7689f98403e2` | `tests/test_appctx.py:247` | a test fails without this change | `test_robust_teardown` raised `NameError: sys` was not defined. |
| Flask `8b4fd5d18611` | `tests/test_views.py:13` | a test fails without this change | `test_basic_view` raised `NameError: parse_set_header` was not defined. |
| Flask `30d1c5d6fcbd` | `.github/workflows/tests.yaml:20` | no test failed without this change | Test command exited 0. |
| Flask `8285adf5a4f5` | baseline | inconclusive | Baseline collection failed before hunk checks: pytest could not import `_pytest.monkeypatch.notset`. |

## Limits

The verifier is slow: a checked commit includes one baseline run plus up to three test runs; measured per-commit times ranged from 111.315 to 391.475 seconds for Click and from 80.189 to 229.107 seconds for checked Flask commits. The reported total also includes one Flask baseline failure. Commits without eligible hunks took 0 seconds because verification was skipped.

All 29 attempted hunk checks were conclusive in these runs: Click 16/16 and Flask 13/13. One additional Flask commit had a baseline/setup failure, so it produced no hunk result. These are small, selected samples, not a measure of general test-detection accuracy. A passing test run means only that this command did not fail after reversing that hunk; it does not prove that no test noticed the change. A failing run may be affected by project or test-environment issues. The feature executes project code and must remain opt-in.

Requests was skipped: its current-head baseline failed at `test_certificate_failure` with Windows `WinError 10053` while opening a TLS connection. No Requests commits were evaluated.
