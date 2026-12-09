#!/usr/bin/env python3
"""Does ReadFirst rank the change that later needed a bug fix near the top?

Method (SZZ-style, approximate): find commits whose message says "fix"; blame the lines the
fix removed or changed to find the commit that introduced them; run ReadFirst on that
introducing commit's diff; record where the hunk holding the buggy line landed.
Usage: python3 szz.py REPO_DIR [max_fixes] [--extensions EXT ...] [--commit-window N]
"""
import argparse, json, os, re, subprocess, sys, random
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import readfirst as rf

def git(repo, *a):
    p = subprocess.run(["git", "-C", repo, "-c", "core.quotepath=false", *a], capture_output=True,
                       text=True, encoding="utf-8", errors="replace")
    return p.stdout if p.returncode == 0 else ""

def normalize_extension(value):
    extension = value.strip().lower().lstrip(".")
    if not extension or not re.fullmatch(r"[a-z0-9]+", extension):
        raise argparse.ArgumentTypeError("extensions must be simple suffixes such as .py or .tsx")
    return extension

def positive_int(value):
    number = int(value)
    if number < 1:
        raise argparse.ArgumentTypeError("value must be greater than zero")
    return number

def parse_args(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("repo_dir", help="local Git repository to analyze")
    parser.add_argument("max_fixes", nargs="?", type=int, default=120)
    parser.add_argument("--extensions", nargs="+", type=normalize_extension, default=["py"],
                        metavar="EXT", help="code extensions to include (default: .py)")
    parser.add_argument("--commit-window", type=positive_int,
                        help="select fix commits only from the most recent N commits")
    return parser.parse_args(argv)

def fix_commits(repo, commit_window=None):
    if commit_window is None:
        return git(repo, "log", "--no-merges", "-i", "--grep=\\bfix",
                   "--format=%H").split()
    entries = git(repo, "log", f"-n{commit_window}",
                   "--format=%H%x1f%P%x1f%s").splitlines()
    fixes = []
    for entry in entries:
        fields = entry.split("\x1f", 2)
        if (len(fields) == 3 and len(fields[1].split()) <= 1
                and re.search(r"\bfix", fields[2], re.I)):
            fixes.append(fields[0])
    return fixes

def old_lines_changed(diff):
    """{path: [old line numbers removed/changed]} from a -U0 diff."""
    out, path, old = {}, None, 0
    for line in diff.split("\n"):
        if line.startswith("--- a/"):
            path = line[6:]
        elif line.startswith("--- "):
            path = None
        elif line.startswith("@@"):
            m = re.match(r"@@ -(\d+)(?:,(\d+))?", line)
            old, cnt = int(m.group(1)), int(m.group(2) if m.group(2) is not None else 1)
            if path and cnt:
                out.setdefault(path, []).extend(range(old, old + cnt))
    return out

def blame_line(repo, rev, path, n):
    txt = git(repo, "blame", "--porcelain", "-L", f"{n},{n}", rev, "--", path)
    m = re.match(r"^([0-9a-f]{40}) (\d+) (\d+)", txt)
    if not m or txt.split("\n")[0].startswith("^"):
        return None
    return m.group(1), int(m.group(2))

def main(argv=None):
    args = parse_args(argv)
    repo, cap = args.repo_dir, args.max_fixes
    if not git(repo, "rev-parse", "--show-toplevel").strip():
        raise SystemExit(f"szz.py: {repo}: not a readable Git repository")
    extensions = set(args.extensions)
    random.seed(7)
    fixes = fix_commits(repo, args.commit_window)
    random.shuffle(fixes)
    results, seen, used = [], set(), 0
    for f in fixes:
        if used >= cap:
            break
        d = git(repo, "diff", "-U0", "--no-color", f + "~1", f)
        ch = {p: l for p, l in old_lines_changed(d).items()
              if rf.CODE_RE.search(p.lower()) and os.path.splitext(p)[1].lower().lstrip(".") in extensions
              and not rf.TEST_RE.search(p.lower())}
        if not ch or len(ch) > 3:
            continue
        used += 1
        for p, lines in ch.items():
            for n in lines[:4]:
                b = blame_line(repo, f + "~1", p, n)
                if not b or (b[0], p, b[1]) in seen or b[0] == f:
                    continue
                seen.add((b[0], p, b[1]))
                sha, orig = b
                intro_diff = git(repo, "diff", "--no-color", "--no-ext-diff", sha + "~1", sha)
                if not intro_diff:
                    continue
                parsed_files = rf.parse_diff(intro_diff)
                intro_paths = {x["path"] for x in parsed_files}
                files = [x for x in parsed_files if not rf.NOISE_RE.search(x["path"])]
                scored = []  # (score, size, path, hunk, fix-commit count)
                CF = re.compile(r"^\s*(if|elif|else|for|while|try|except|catch|switch|case|return|raise|throw|def|function|class)\b|&&|\|\||\bnot\b")
                for x in files:
                    history = rf.history_for_path(repo, sha + "~1", x["path"])
                    for h in x["hunks"]:
                        s, _ = rf.score_hunk(x["path"], h, None)
                        extra = 0 if rf.DOC_RE.search(x["path"]) else rf.size_signal(h)[0]
                        scored.append((s + extra, len(h["added"]) + len(h["removed"]), x["path"], h,
                                       history["fix_commits"]))
                target = [t for t in scored if t[2] == p and any(no == orig for no, _ in t[3]["added"])]
                if not target or len(scored) < 2:
                    continue
                s0 = target[0][0]
                higher = sum(1 for t in scored if t[0] > s0)
                ties = sum(1 for t in scored if t[0] == s0) - 1
                rank = 1 + higher + ties / 2          # ties broken at random, so expected position
                big = sum(1 for t in scored if t[1] > target[0][1]) + 1 + (sum(1 for t in scored if t[1] == target[0][1]) - 1) / 2
                feats = [{"s": t[0], "size": t[1], "cf": sum(bool(CF.search(x)) for _, x in t[3]["added"]),
                          "t": t is target[0]} for t in scored]
                ranks = {}
                for history_cap in (1, 3, 5, 10):
                    target_score = target[0][0] + min(target[0][4], history_cap)
                    higher = sum(1 for t in scored if t[0] + min(t[4], history_cap) > target_score)
                    ties = sum(1 for t in scored if t[0] + min(t[4], history_cap) == target_score) - 1
                    ranks[f"rank_history_cap_{history_cap}"] = 1 + higher + ties / 2
                target_history = rf.history_for_path(repo, sha + "~1", p)
                fix_paths = set(git(repo, "diff-tree", "--no-commit-id", "--name-only", "-r", f).splitlines())
                recommendations = [name for name in target_history["cochanges"] if name not in intro_paths]
                matches = sum(name in fix_paths for name in recommendations)
                results.append({"hunk_feats": feats, "fix": f[:8], "intro": sha[:8], "path": p, "hunks": len(scored),
                                "rank": rank, "rank_biggest_first": big, "score": s0,
                                "history_fix_commits": target_history["fix_commits"],
                                "cochange_recommendations": len(recommendations),
                                "cochange_fix_matches": matches, **ranks})
    output_dir = os.path.dirname(os.path.abspath(__file__))
    project = os.path.basename(repo.rstrip("/\\"))
    for prefix in ("results_", "history_results_"):
        with open(os.path.join(output_dir, f"{prefix}{project}.json"), "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=1)
    print(os.path.basename(repo), "cases:", len(results))

if __name__ == "__main__":
    main()
