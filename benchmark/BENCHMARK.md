# Benchmark: does the buggy change rank near the top?

**Question.** When a change later needed a bug fix, does ReadFirst put the hunk that held the bug near the top of its list?

**Method (SZZ-style, approximate).** For random commits whose message contains "fix": take the lines the fix removed or changed, use `git blame` to find the commit that introduced them, run ReadFirst on that earlier commit's diff, and record the position of the hunk holding the buggy line. Only changes with 3 or more hunks are counted, since ranking 1 or 2 items proves nothing. The Python results below contain 337 cases. Reproduce with `python3 szz.py REPO_DIR` then `python3 summarize.py`.

**Result (share of buggy hunks in the top 3):**

| project | cases | random | biggest hunk first | ReadFirst |
|---|---|---|---|---|
| click (used for tuning) | 130 | 48% | 77% | 81% |
| flask (held out) | 113 | 51% | 74% | 75% |
| requests (held out) | 94 | 56% | 71% | 77% |

Overall: top 1 is 17% random / 38% biggest-first / 39% ReadFirst.

**JavaScript/TypeScript (held out; no retuning).** The same SZZ procedure and scoring weights were run using only the last 500 commits of each project (shallow clones), selecting `.js`, `.jsx`, `.ts`, and `.tsx` files with `python3 szz.py REPO_DIR 120 --extensions .js .jsx .ts .tsx`. Counts below include only cases with at least three hunks.

| project | cases | random | biggest hunk first | ReadFirst |
|---|---|---|---|---|
| express (expressjs/express) | 131 | 46% | 73% | 68% |
| react (facebook/react) | 91 | 26% | 42% | 41% |
| vue (vuejs/core) | 84 | 47% | 49% | 52% |

## What this means, honestly
- Ranking by size alone is already strong (buggy changes tend to be large and logic-heavy). ReadFirst clearly beats random order, and beats "biggest first" only slightly on projects it wasn't tuned on (+1 and +6 points). I would not claim more than that.
- The first version (v0.3, rules plus a tiny size bonus) was WORSE than biggest-first (63% vs 74% top 3). Adding a size and logic signal fixed that. The tuning used click only.
- The security-style rules (secrets, removed checks, and so on) did not help predict ordinary bugs; at full weight they lowered the held-out score. They stay because they catch things this benchmark cannot see, such as a leaked key that causes no bug. That part is not measured here.
- Not measured: the coverage signal, and the summary-vs-diff check. Both need data this method does not provide.
- Weaknesses of the method: "fix" commits sometimes change lines for reasons other than bugs; blame can point at a reformatting commit; shallow JS/TS histories can omit older blame targets; six projects are not representative of all codebases.
