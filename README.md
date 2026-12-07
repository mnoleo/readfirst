# ReadFirst

AI wrote a big change. ReadFirst checks whether the summary matches what really changed, flags security risks and removed test checks, then ranks hunks so a human knows what to review first.

### Real run: [pallets/click commit bc32a92](https://github.com/pallets/click/commit/bc32a92cd2ae77afb2352f79ebdf00997f35d333)

Commit message: `Refactor pager stream handling; drop text/binary branching`

````
# ReadFirst report
Read these 4 first (about 4 minutes; estimate)

1. [HIGH] `tests/test_termui.py:926`
   - test checks removed (2 removed, 1 added)
   - not mentioned in the change summary
   Preview:
   ```diff
   -     """The no-stdout fallback should keep a text-only stream and set ``.color``."""
   +     """The no-stdout fallback keeps the text stream open and strips ANSI."""
   -     styled_text = click.style("hello", fg="red")
   ```
2. [MEDIUM] `tests/test_termui.py:965`
   - existing test checks rewritten
   - not mentioned in the change summary
   Preview:
   ```diff
   -             assert pager is stream
   +             pager.write("partial")
   +     assert stream.getvalue() == "partial"
   ```
3. [LOW] `src/click/_termui_impl.py:383`
   - large or logic-heavy change (39 lines)
   Preview:
   ```diff
   - class MaybeStripAnsi(io.TextIOWrapper):
   -     def __init__(self, stream: t.IO[bytes], *, color: bool, **kwargs: t.Any):
   -         super().__init__(stream, **kwargs)
   ```
4. [LOW] `src/click/_termui_impl.py:465`
   - large or logic-heavy change (32 lines)
   Preview:
   ```diff
   -     with _pager_contextmanager(color=color) as (stream, encoding, color):
   -         # Split streams by capabilities rather than the abstract TextIO /
   -         # BinaryIO annotations: buffered text streams can be unwrapped to bytes,
   ```

Summary vs. the actual change:
   ! Summary describes a refactor or cleanup, but the change also trips high-risk rules (first: tests/test_termui.py: test checks removed (2 removed, 1 added)).

15 other hunks matched no rule.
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

| Language | Project | Cases | Random | Biggest hunk first | ReadFirst |
|---|---|---:|---:|---:|---:|
| Python | click (used for tuning) | 130 | 48% | 77% | 81% |
| Python | flask (held out) | 113 | 51% | 74% | 75% |
| Python | requests (held out) | 94 | 56% | 71% | 77% |
| JavaScript/TypeScript | express | 131 | 46% | 73% | 68% |
| JavaScript/TypeScript | react | 91 | 26% | 42% | 41% |
| JavaScript/TypeScript | vue | 84 | 47% | 49% | 52% |

On Python projects ReadFirst's ranking beats 'biggest change first' by a few points; on JavaScript projects it is about the same as ordering by size, and worse on Express. The ranking is a size signal; the value is in the checks.

The JavaScript/TypeScript runs used only the last 500 commits of each project. Full method, misses and caveats: [benchmark/BENCHMARK.md](benchmark/BENCHMARK.md).

## Honest limits

- Rules are heuristics; expect false positives and misses. A low rank is not a safety guarantee.
- The SZZ-style benchmark is approximate, covers three Python and three JS/TS projects, and measures ranking only—not coverage or summary checks.
- Coverage input has only been tested with small hand-made examples, not broadly across real projects.
- Similar tools exist (riskdiff, diff-sentinel, others). ReadFirst focuses on coverage-aware ordering.

## Test

```sh
python -m unittest discover -s tests
```
