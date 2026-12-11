# ReadFirst

ReadFirst ranks which parts of a code change to review first, and checks whether the author's or AI agent's summary matches what the change really did.

### Real run: [pallets/click commit bc32a92](https://github.com/pallets/click/commit/bc32a92cd2ae77afb2352f79ebdf00997f35d333)

Commit message: `Refactor pager stream handling; drop text/binary branching`

![Terminal-style ReadFirst report for Click commit bc32a92](docs/report.svg)

## Quick start

**Install.** Clone this repository and run `pip install .` inside it, or skip installing and run `python path/to/readfirst.py` from inside the project you want to check. Python 3.9 or newer and Git are needed; `readfirst doctor` checks both.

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

ReadFirst uses only the Python standard library and runs offline. Reports include up to three changed-line previews per flagged item. `--html report.html` writes a standalone light/dark report, `--svg report.svg` writes a terminal-style image, and `--color auto|always|never` controls terminal colors. `NO_COLOR` disables automatic colors.

For a starter configuration, run `readfirst init`; it will not overwrite an existing `.readfirst.json`. Run `readfirst doctor` to check Python, Git, and configuration status.

## GitHub Action

Use `actions/checkout@v4` with `fetch-depth: 0`, then `mnoleo/readfirst@main`. The ranked report is added to the Actions run summary. Set `fail-on: high` only if you want high-risk findings to fail the check.

Release tags will be added after the first public release.

To post or update one sticky pull request comment, set `comment: true` on the action. Its comment is identified by a hidden marker and updated on later pushes. The workflow must grant `pull-requests: write`:

```yaml
permissions:
  contents: read
  pull-requests: write
```

## What it flags

Removed assertions, skipped tests, deleted test files, removed permission checks, possible hard-coded secrets, destructive SQL, disabled TLS verification, swallowed exceptions, shell/eval, auth/payment paths, migrations, CI/deploy files, dependency manifests, and changed lines not covered by tests. Lock files, minified/vendored/dist files and snapshots are folded away.

## Optional features

| Option | What it needs | Default and measurement |
|---|---|---|
| `--format github` | Nothing beyond ReadFirst; emits workflow annotations. | Off; ranking and annotation output are not separately benchmarked. |
| `--sarif FILE` | Nothing beyond ReadFirst; writes SARIF 2.1.0. Uploading to GitHub code scanning may require GitHub Advanced Security on private repositories. | Off; not a ranking measure. |
| Action `comment: true` | A pull request workflow with `pull-requests: write`. | Off; comment delivery is not benchmarked. |
| `.readfirst.json` or `--config FILE` | JSON settings for ignored paths, extra sensitive paths, or rule weights. Invalid settings produce an error. | No custom settings by default; not benchmarked. |
| `readfirst: ignore` on an added line | Nothing; suppresses findings for that hunk. | No suppressions by default; not benchmarked. |
| `--analyzers none\|auto\|ruff,bandit,semgrep,eslint` | Any selected analyzer must already be on `PATH`; ReadFirst does not install tools. | `none`; analyzer results have not been benchmarked. |
| `--history` | A local Git repository with history. | Off; evaluated on Click and five held-out projects with mixed results, so it remains off. |
| `--verify-tests "COMMAND"` and `--verify-timeout SECONDS` | The project's test command and dependencies. It executes project code in temporary copies and is not a sandbox. | Off; experimental, prototyped on Click and Flask; see [the prototype report](./study/PROTOTYPE_VERIFY.md). |

ReadFirst loads `.readfirst.json` from the repository root when present; `--config FILE` selects a different file. Analyzer behavior and any network use are controlled by each external tool and its configuration.

Configuration accepts `ignore_paths` glob patterns, `sensitive_paths` regular expressions, and `rule_weights` overrides keyed by exact rule label. Weights must be integers from 0 to 100. For example:

```json
{
  "ignore_paths": ["generated/**"],
  "sensitive_paths": ["^src/billing/"],
  "rule_weights": {"possible hard-coded secret": 40}
}
```

An added line containing `readfirst: ignore` suppresses findings for its entire hunk. `--verify-timeout` defaults to 300 seconds per test run.

More detail: [rules](docs/rules.md), [configuration](docs/config.md), [CI setup](docs/ci.md), and [troubleshooting](docs/troubleshooting.md).

## Benchmark

| Language | Project | Cases | Random | Biggest hunk first | ReadFirst |
|---|---|---:|---:|---:|---:|
| Python | click (used for tuning) | 130 | 48% | 77% | 81% |
| Python | flask (held out) | 113 | 51% | 74% | 75% |
| Python | requests (held out) | 94 | 56% | 71% | 77% |
| JavaScript/TypeScript | express | 131 | 46% | 73% | 68% |
| JavaScript/TypeScript | react | 91 | 26% | 42% | 41% |
| JavaScript/TypeScript | vue | 84 | 47% | 49% | 52% |

Compared with 'biggest hunk first', ReadFirst's ranking is +4 percentage points on click (used for tuning), +1 on flask and +6 on requests (held out). On JavaScript projects it is about the same as ordering by size, and worse on Express. The benchmark measures ranking only; the summary check, test-removal check and security rules are not measured by it.

The JavaScript/TypeScript runs used only the last 500 commits of each project. Full method, misses and caveats: [benchmark/BENCHMARK.md](benchmark/BENCHMARK.md).

## Honest limits

- Rules are heuristics; expect false positives and misses. A low rank is not a safety guarantee.
- The SZZ-style benchmark (it finds later commits that fixed a bug and traces the fixed lines back to the change that introduced them, then asks whether ReadFirst ranked that change near the top) is approximate, covers three Python and three JS/TS projects, and measures ranking only—not coverage or summary checks.
- History signals were evaluated on Click and five held-out projects; held-out results were mixed, so the feature remains off by default. See the separate history table in [BENCHMARK.md](benchmark/BENCHMARK.md).
- Optional analyzer results have not been benchmarked; they depend on the installed tool versions and configurations.
- The experimental test check has only been prototyped on Click and Flask; Requests was skipped after its local baseline failed. It is slow, depends on the project's tests and environment, and a passing run does not prove that no test noticed a change.
- GitHub annotations, SARIF output, sticky comments, configuration, and inline suppressions have not been measured for ranking accuracy.
- Coverage input has only been tested with small hand-made examples, not broadly across real projects.
- The summary check is keyword-based and can raise false alarms or miss claims. Its false alarm rate has not been re-measured on real data since the last fix.

Please open an issue for false alarms or misses.

## FAQ

### Can ReadFirst run outside a Git repository?

Yes. Pass a saved diff with `--patch FILE`. Normal working-tree analysis and `--base` comparisons need a Git repository.

### Does it execute project code?

Normal analysis does not execute changed code. The optional experimental `--verify-tests "COMMAND"` runs the supplied project test command in temporary copies; it is not a sandbox.

### Does ReadFirst send source code elsewhere?

The core runs locally and offline. If you select an external analyzer, its behavior and any network use depend on that tool and its configuration.

### What does an empty report mean?

No configured rule matched the analyzed changes. It does not prove that the changes are safe; see [Honest limits](#honest-limits).

### Where can I report a false alarm or missed finding?

Open a [false alarm or missed finding issue](https://github.com/mnoleo/readfirst/issues/new?template=false-alarm.yml), with sensitive information removed.

## How it compares

- [git-sift](https://pypi.org/project/git-sift/) — an interactive CLI that orders changed files by risk and guides file-by-file review.
- [triage](https://github.com/Deklonzer/triage) — ranks diff files by risk and indicates where to read carefully or skim.
- [GroundClaim](https://github.com/sinceaihq/groundclaim) — checks coding-agent claims against Git, test, CI, and deployment evidence.
- [claimcheck](https://github.com/bugyal/claimcheck) — compares coding-agent claims with a diff and test log, with a diff-anchored changelog.
- ReadFirst — ranks review hunks and checks whether the author's or AI agent's summary matches the change.

## Test

```sh
python -m unittest discover -s tests
```

Python 3.9 to 3.13 are tested in CI.

See the [changelog](CHANGELOG.md), [contribution guide](CONTRIBUTING.md), and [security reporting instructions](SECURITY.md).

## License

ReadFirst is source-available under FSL-1.1-MIT, not OSI open source. It is free to use and modify, including at work. It may not be sold or offered as a competing product or service. Each version becomes available under MIT two years after release. See [LICENSE](LICENSE). The LICENSE file is the governing text.
