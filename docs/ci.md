# CI and GitHub Actions

The composite action runs ReadFirst against the pull request base, adds its Markdown report to the Actions run summary, and emits GitHub workflow annotations for flagged changes.

```yaml
name: ReadFirst

on:
  pull_request:

permissions:
  contents: read

jobs:
  review:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - uses: mnoleo/readfirst@main
```

Set `fail-on: high` or `fail-on: medium` only if findings at that level should fail the job. The default does not fail because of findings.

To create or update one sticky pull request comment, enable `comment: true` and grant the workflow `pull-requests: write`:

```yaml
permissions:
  contents: read
  pull-requests: write
```

Commenting is disabled by default. It requires a `pull_request` event. Release tags are planned after the first public release.

The action requires a checkout with full history for comparison. The core uses the Python standard library and runs offline. Optional third-party analyzers are not installed by the action; their behavior and any network use depend on the selected tools.
