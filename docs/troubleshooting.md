# Troubleshooting

- **“not in a Git repository”**: run ReadFirst from a repository, or use `readfirst --patch FILE` with a saved diff.
- **“cannot compare with base”**: fetch the branch or commit, then check its name and retry with `--base`.
- **“cannot read … file”**: check the path and read permissions. Paths passed to `--patch`, `--claims`, `--coverage`, and `--config` are read from the current directory unless absolute.
- **“invalid config”**: run `readfirst doctor`, then correct the JSON, key, pattern, or weight noted in the error. `readfirst init` does not replace existing configuration.
- **Git is missing**: install Git and make it available on `PATH`. `readfirst doctor` reports whether it is available.
- **Large-diff progress message**: the notice is written to standard error. The report remains on standard output or in the selected output file.
- **No findings**: rules are heuristics. A report with no matched rules is not a safety guarantee; see [Honest limits](../README.md#honest-limits).
- **Terminal colors are missing**: check `NO_COLOR` and `--color auto|always|never`. `auto` requires an interactive terminal for terminal colors.

ReadFirst reports errors as one line and exits nonzero when it cannot read or analyze the requested inputs.
