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

**JavaScript/TypeScript (held out; no retuning).** The same SZZ procedure and scoring weights were run using only the last 500 commits of each project (shallow clones), selecting `.js`, `.jsx`, `.ts`, and `.tsx` files with `python3 szz.py REPO_DIR 120 --commit-window 500 --extensions .js .jsx .ts .tsx`. Counts below include only cases with at least three hunks.

| project | cases | random | biggest hunk first | ReadFirst |
|---|---|---|---|---|
| express (expressjs/express) | 131 | 46% | 73% | 68% |
| react (facebook/react) | 91 | 26% | 42% | 41% |
| vue (vuejs/core) | 84 | 47% | 49% | 52% |

## History signals (off by default)

The history option suggests files that changed with a reviewed file at least five times in its last 100 file-affecting commits, excluding files already in the current change. It also adds a capped rank weight for fix-like commits touching that file among the preceding 500 repository commits. The cap of three rank points was selected using Click only.

The experimental test verifier has a separate prototype study in [study/PROTOTYPE_VERIFY.md](../study/PROTOTYPE_VERIFY.md); its test outcomes are not included in the ranking percentages in this document.

The SZZ evaluation computes history at the parent of each change being tested, so later commits cannot affect the signal. Only cases with at least three hunks count. Each project samples up to 120 eligible fix commits. Python uses full-history clones; JavaScript/TypeScript fix commits are selected from the most recent 500 commits, matching the original benchmark window. Held-out projects use unchanged weights.

| project | cases | ReadFirst top 3 | with history (cap 3) top 3 | co-change suggestions | suggestions also touched by later fix |
|---|---:|---:|---:|---:|---:|
| click (used for tuning) | 213 | 75% | 76% | 2,955 | 61 |
| flask (held out) | 222 | 69% | 71% | 1,324 | 31 |
| requests (held out) | 163 | 77% | 77% | 635 | 20 |
| express (held out) | 57 | 60% | 60% | 478 | 17 |
| react (held out) | 55 | 44% | 44% | 324 | 9 |
| vue (held out) | 103 | 66% | 63% | 25 | 4 |

These cases differ from the main benchmark table above and the two are not comparable.

On Click, cap 3 produced the highest top-three rate among the tested caps. Cap 1 had a slightly better normalized position. Held out, the aggregate top-three result changed by one case across 600 (405 to 406); project-level results varied, including a decline on Vue. The history option therefore remains off by default. Co-change totals count suggestions across cases, not unique paths; a later-fix match is not proof of causation.

| Click hotspot cap | top 1 | top 3 | normalized position (0=top, .5=random) |
|---:|---:|---:|---:|
| 1 | 45% | 75% | 0.20 |
| 3 | 45% | 76% | 0.21 |
| 5 | 46% | 75% | 0.21 |
| 10 | 46% | 72% | 0.23 |

These history runs used Click `08b803cf32ceb2ae6a772c62d5da42757a897d44`, Flask `49943b5a94413a530761350f04e896f76e8d620e`, Requests `76dfda3dbbe33933fa68700320ad889a3b97aa6a`, Express `43fca52d28a422c8be48fd489cbd4f2d6152bab6`, React `ec57b8ff4b6e9ae7f2de1f71968648c99b252130`, and Vue `13c67bd85bc1c8205a7c03ac4f2d25d226326596`.

## What this means, honestly
- Ranking by size alone is already strong in these samples. ReadFirst ranked the buggy hunk in the top three more often than random order in the measured projects. Compared with biggest-first, the held-out Python results were +1 and +6 percentage points; JavaScript results varied by project.
- Version 0.3 (rules plus a small size bonus) scored 63% versus 74% top 3 for biggest-first in this benchmark. Adding size and logic signals changed that result. Tuning used Click only.
- The security-style rules (secrets, removed checks, and so on) did not help predict ordinary bugs; at full weight they lowered the held-out score. They stay because they catch things this benchmark cannot see, such as a leaked key that causes no bug. That part is not measured here.
- Not measured: the coverage signal, and the summary-vs-diff check. Both need data this method does not provide.
- Weaknesses of the method: "fix" commits sometimes change lines for reasons other than bugs; blame can point at a reformatting commit; shallow JS/TS histories can omit older blame targets; six projects are not representative of all codebases.
