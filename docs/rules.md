# Rule reference

Generated from `RULES` in `readfirst.py`; the test suite checks that this file stays in sync.
Scores are default points. Configured weights can override them.

| Default points | Rule label | Match source |
|---:|---|---|
| 40 | possible hard-coded secret | added-line regex: `(?i)(api[_-]?key&#124;secret&#124;password&#124;token)\w*\s*[:=]\s*['\"][^'\"\s]{8,}['\"]&#124;AKIA[0-9A-Z]{16}&#124;BEGIN [A-Z ]*PRIVATE KEY&#124;\b(ghp&#124;gho&#124;ghs&#124;ghu)_[A-Za-z0-9]{36}\b&#124;\bgithub_pat_\w{40,}&#124;\bsk-(proj-&#124;ant-)?[A-Za-z0-9_-]{20,}&#124;\bAIza[0-9A-Za-z_-]{35}\b&#124;\bxox[abprs]-[0-9A-Za-z-]{10,}&#124;\bsb_secret_[0-9A-Za-z_-]{10,}` |
| 35 | destructive database statement | added-line regex: `(?i)\b(DROP\s+(TABLE&#124;COLUMN&#124;DATABASE)&#124;TRUNCATE\s+TABLE&#124;DELETE\s+FROM\s+\w+\s*;)` |
| 30 | security check switched off | added-line regex: `verify\s*=\s*False&#124;rejectUnauthorized\s*:\s*false&#124;InsecureSkipVerify\s*:\s*true&#124;csrf_exempt` |
| 25 | runs shell commands or dynamic code | added-line regex: `(?<![\w.])(eval&#124;exec)\s*\(&#124;shell\s*=\s*True&#124;os\.system\(&#124;child_process&#124;dangerouslySetInnerHTML` |
| 25 | error silently ignored | added-line regex: `^\s*except[^:]*:\s*pass\b&#124;catch\s*(\([^)]*\))?\s*\{\s*\}&#124;\.catch\(\s*(async\s+)?(function\s*\w*\s*\([^)]*\)&#124;\([^)]*\)\s*=>&#124;\w+\s*=>)\s*\{\s*\}\s*\)` |
| 25 | login, permission or payment code | path regex: `(?i)(^&#124;[/_.-])(auth\w*&#124;login&#124;session&#124;permissions?&#124;passwords?&#124;payments?&#124;billing&#124;crypto)([/_.-]&#124;$)` |
| 20 | database migration | path regex: `(^&#124;/)migrations?/` |
| 20 | CI or deployment setup | path regex: `(^&#124;/)\.github/workflows/&#124;(^&#124;/)Dockerfile$&#124;\.tf$&#124;docker-compose[^/]*\.ya?ml$` |
| 20 | permission or access check removed | removed-line regex: `(?i)\b(is_admin&#124;has_permission&#124;authorize&#124;require_auth&#124;login_required&#124;verify_token&#124;check_access)\w*` |
