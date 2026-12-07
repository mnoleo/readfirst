# ReadFirst

AI agents now write big diffs. You can't read all of it carefully. **ReadFirst tells you which hunks to read first.**

It ranks the changes in your working tree (or branch) by risk, and puts **new code your tests never ran** near the top. No LLM, no network, no dependencies: one Python file.

```
$ readfirst --coverage coverage.json

ReadFirst

1. [HIGH] settings.py:1
   - possible hard-coded secret
   - file is not in the coverage report
2. [HIGH] auth.py:1
   - login, permission or payment code
   - permission or access check removed
3. [HIGH] tests/test_cart.py:3
   - test checks removed (1 removed, 0 added)
4. [MEDIUM] cart.py:1
   - tests never ran 1 of 5 new measured lines

0 other hunks matched no rule.
```

## The part nobody else does: "did the change do what it said?"

Agents write confident summaries. ReadFirst checks the summary against the diff:

```
$ readfirst --base main          # commit messages are read automatically
$ readfirst --claims pr.txt      # or paste the PR description / agent summary

Summary vs. the actual change:
   ! Summary says tests were added or updated, but no test lines were added.
   ! Summary describes a refactor, but the change also trips high-risk rules
     (first: auth.py: permission or access check removed).
   ! Summary names files that were not changed: cart.py.
```

It also bumps risky hunks in files the summary never mentioned. On 55 real commits from a popular open-source project it contradicted the message once (a "refactor" that removed test checks), so it stays quiet unless something is off.

## Use

```
pip install .                      # or just run python readfirst.py
readfirst                          # uncommitted changes vs HEAD
readfirst --base main              # branch vs merge-base with main
readfirst --patch change.diff      # any diff file, or "-" for stdin
readfirst --coverage coverage.json # coverage.py JSON, LCOV, or Cobertura XML
readfirst --markdown | --json | --top 10
readfirst --claims pr.txt          # check the summary against the diff
readfirst --html report.html       # standalone page, light and dark
readfirst --fail-on high           # exit code 1 for CI gates
```

## GitHub Action

```yaml
on: pull_request
jobs:
  readfirst:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0 }
      - uses: mnoleo/readfirst@v0.4.0
        with: { coverage: coverage.json, fail-on: high }
```

The ranked list appears in the run's summary. Replace `mnoleo` with your GitHub username after you publish.

## What it flags

Removed assertions, skipped tests, deleted test files, removed permission checks, hard-coded secrets, destructive SQL, disabled TLS verification, swallowed exceptions, shell/eval, auth/payment paths, migrations, CI/deploy files, dependency manifests, and changed lines no test executed. Lock files, minified/vendored/dist files and snapshots are folded away.

## Does the ranking work? (measured)

On 337 real changes that later needed a bug fix (click, flask, requests), the buggy hunk was in ReadFirst's top 3 **75-81%** of the time, versus about 50% for random order and 71-77% for "biggest change first". The edge over plain size is small on projects it wasn't tuned on. Full method, misses and caveats: [benchmark/BENCHMARK.md](benchmark/BENCHMARK.md).

## Honest limits

- Rules are heuristics. Expect false positives and misses; a low rank is not a safety guarantee.
- Ran on 55 real commits of a popular open-source project with no crashes. Accuracy benchmark is above; it covers only the ranking, not the coverage or summary checks.
- Coverage input was tested with small hand-made files, not yet across many real projects. Reports of it breaking are welcome.
- Similar tools exist (riskdiff, diff-sentinel, others). ReadFirst's focus is coverage-aware ordering.

## Test

```
python -m unittest discover -s tests
```
MIT licensed.
