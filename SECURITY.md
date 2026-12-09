# Security

ReadFirst uses local diffs and configuration. Optional analyzers are external programs; only select tools you trust, and review their configuration and network behavior.

Do not post credentials, private source, or unpatched vulnerability details in a public issue. Use GitHub's private vulnerability reporting for this repository if it is enabled. Otherwise, contact the repository maintainers privately through GitHub. Include the affected ReadFirst version, relevant command, and a minimal redacted reproduction when possible.

The `--verify-tests` option executes a project's test command. It operates on temporary copies but is not a sandbox; use it only with trusted repositories and test commands.
