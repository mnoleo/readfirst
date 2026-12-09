# Configuration

ReadFirst loads `.readfirst.json` from the repository root when present. Use `--config FILE` to select another JSON file. Configuration is optional; without it, built-in defaults apply.

The supported keys are:

- `ignore_paths`: glob patterns for paths to omit from findings.
- `sensitive_paths`: regular expressions for additional paths to treat as sensitive.
- `rule_weights`: integer overrides from 0 to 100, keyed by an exact rule label in [rules.md](rules.md).
- `_comment` or `_comment_*`: string-valued keys for notes. They are ignored by configuration processing.

Example:

```json
{
  "_comment": "Keep generated output out of review findings.",
  "ignore_paths": ["generated/**"],
  "_comment_sensitive_paths": "Use regular expressions for these paths.",
  "sensitive_paths": ["^src/billing/"],
  "rule_weights": {"possible hard-coded secret": 40}
}
```

Paths are normalized to forward slashes before matching. Invalid JSON, unsupported keys, invalid patterns, or invalid weights produce an error. `readfirst init` writes this starter structure without replacing an existing file.

An added line containing `readfirst: ignore` suppresses findings for its entire hunk. The configuration remains local to the repository; ReadFirst does not send it elsewhere.
