# ReadFirst

AI wrote a big change. ReadFirst tells you what to read first, and checks whether the summary matches what really changed.

### Real run: [Requests commit d88240b](https://github.com/psf/requests/commit/d88240ba449f1c92006102adc475543d5e649ffa)

Commit message: `Print the type of the password instead of the password itself`

````
# ReadFirst report
Read these 1 first (about 1 minute; estimate)

1. [MEDIUM] `requests/auth.py:53`
   - login, permission or payment code
   - not mentioned in the change summary
   Preview:
   ```diff
   -             "problems.".format(password),
   +             "problems.".format(type(password)),
   ```

Summary vs. the actual change: nothing contradicted.

0 other hunks matched no rule.
No coverage report given, so untested code was not checked (use --coverage).
````

## Quick start

**First, check the summary against the diff.** Check commit messages automatically:

```sh
readfirst --base origin/main
```

Or check a PR description or agent summary:

```sh
readfirst --claims pr.txt
```

**Then, review the ranked changes.** Run `readfirst` for the working tree, or compare a branch with `readfirst --base origin/main`. Include test coverage when available:

```sh
readfirst --coverage coverage.json
```

Install with `pip install .` or run `python readfirst.py`. ReadFirst uses only the Python standard library and runs offline. Reports include up to three changed-line previews per flagged item; `--html report.html` writes a standalone light/dark report.

## GitHub Action

Use `actions/checkout@v4` with `fetch-depth: 0`, then `mnoleo/readfirst@v0.4.0`. The ranked report is added to the Actions run summary. Set `fail-on: high` only if you want high-risk findings to fail the check.

## What it flags

Removed assertions, skipped tests, deleted test files, removed permission checks, possible hard-coded secrets, destructive SQL, disabled TLS verification, swallowed exceptions, shell/eval, auth/payment paths, migrations, CI/deploy files, dependency manifests, and changed lines not covered by tests. Lock files, minified/vendored/dist files and snapshots are folded away.

## Benchmark

On 337 Python changes that later needed a bug fix (click, flask, requests), the buggy hunk was in ReadFirst's top 3 **75-81%** of the time. A separate, unretuned JS/TS run covered 306 cases from Express, React and Vue; ReadFirst ranked the buggy hunk in the top 3 in **68%, 41% and 52%**, respectively, versus **73%, 42% and 49%** for biggest-hunk-first. The results vary and the JS/TS history was shallow. Full method, misses and caveats: [benchmark/BENCHMARK.md](benchmark/BENCHMARK.md).

## Honest limits

- Rules are heuristics; expect false positives and misses. A low rank is not a safety guarantee.
- The SZZ-style benchmark is approximate, covers three Python and three JS/TS projects, and measures ranking only—not coverage or summary checks.
- Coverage input has only been tested with small hand-made examples, not broadly across real projects.
- Similar tools exist (riskdiff, diff-sentinel, others). ReadFirst focuses on coverage-aware ordering.

## Test

```sh
python -m unittest discover -s tests
```
