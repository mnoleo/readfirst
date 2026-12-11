#!/usr/bin/env python3
"""ReadFirst: show which parts of a code change to review first."""
import argparse
import fnmatch
import functools
import html
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unicodedata
import xml.etree.ElementTree as ET

__version__ = "0.6.0"

HUNK_RE = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
LARGE_DIFF_CHARS = 500_000
LARGE_DIFF_HUNKS = 500
NOISE_RE = re.compile(
    r"(^|/)(package-lock\.json|yarn\.lock|pnpm-lock\.yaml|poetry\.lock|uv\.lock|Cargo\.lock|"
    r"composer\.lock|Gemfile\.lock|go\.sum)$|\.min\.(js|css)$|\.map$|\.snap$|(^|/)(dist|vendor|node_modules)/")
TEST_RE = re.compile(r"(^|/)(tests?|__tests__|spec)/|(^|/)test_[^/]*\.(py|js|jsx|ts|tsx)$|"
                     r"_test\.(py|js|jsx|ts|tsx|go)$|\.(test|spec)\.[jt]sx?$")
DOC_RE = re.compile(r"\.(md|mdx|rst|txt|adoc)$")
CODE_RE = re.compile(r"\.(py|js|jsx|ts|tsx|go|rs|java|kt|rb|php|c|cc|cpp|h|cs|swift|sh|sql)$")
MANIFEST_RE = re.compile(
    r"(^|/)(package\.json|requirements[^/]*\.txt|pyproject\.toml|go\.mod|Cargo\.toml|Gemfile|composer\.json|pom\.xml|build\.gradle)$")
ASSERT_RE = re.compile(r"\bassert\w*\b|\bexpect\s*\(|\bshould\b|t\.(Error|Fatal)")
SKIP_RE = re.compile(r"@(pytest\.mark\.(skip|xfail)|unittest\.skip)|\b(it|test|describe)\.(skip|only)\b|\bx(it|describe)\s*\(|t\.Skip\(")

# (points, reason, path pattern, added-line pattern, removed-line pattern)
RULES = [
    (40, "possible hard-coded secret", None,
     r"(?i)(api[_-]?key|secret|password|token)\w*\s*[:=]\s*['\"][^'\"\s]{8,}['\"]|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY"
     r"|\b(ghp|gho|ghs|ghu)_[A-Za-z0-9]{36}\b|\bgithub_pat_\w{40,}|\bsk-(proj-|ant-)?[A-Za-z0-9_-]{20,}"
     r"|\bAIza[0-9A-Za-z_-]{35}\b|\bxox[abprs]-[0-9A-Za-z-]{10,}|\bsb_secret_[0-9A-Za-z_-]{10,}", None),
    (35, "destructive database statement", None,
     r"(?i)\b(DROP\s+(TABLE|COLUMN|DATABASE)|TRUNCATE\s+TABLE|DELETE\s+FROM\s+\w+\s*;)", None),
    (30, "security check switched off", None,
     r"verify\s*=\s*False|rejectUnauthorized\s*:\s*false|InsecureSkipVerify\s*:\s*true|csrf_exempt", None),
    (25, "runs shell commands or dynamic code", None,
     r"(?<![\w.])(eval|exec)\s*\(|shell\s*=\s*True|os\.system\(|child_process|dangerouslySetInnerHTML", None),
    (25, "error silently ignored", None,
     r"^\s*except[^:]*:\s*pass\b|catch\s*(\([^)]*\))?\s*\{\s*\}"
     r"|\.catch\(\s*(async\s+)?(function\s*\w*\s*\([^)]*\)|\([^)]*\)\s*=>|\w+\s*=>)\s*\{\s*\}\s*\)", None),
    (25, "login, permission or payment code",
     r"(?i)(^|[/_.-])(auth\w*|login|session|permissions?|passwords?|payments?|billing|crypto)([/_.-]|$)", None, None),
    (20, "database migration", r"(^|/)migrations?/", None, None),
    (20, "CI or deployment setup", r"(^|/)\.github/workflows/|(^|/)Dockerfile$|\.tf$|docker-compose[^/]*\.ya?ml$", None, None),
    (20, "permission or access check removed", None, None,
     r"(?i)\b(is_admin|has_permission|authorize|require_auth|login_required|verify_token|check_access)\w*"),
]

RULE_WEIGHT_NAMES = {rule[1] for rule in RULES} | {
    "dependency or package settings changed",
    "whole test file deleted",
    "test checks removed",
    "existing test checks rewritten",
    "test skipped or narrowed",
    "file is not in the coverage report",
    "tests never ran",
    "configured sensitive path",
}


def render_rules_markdown():
    rows = [
        "# Rule reference",
        "",
        "Generated from `RULES` in `readfirst.py`; the test suite checks that this file stays in sync.",
        "Scores are default points. Configured weights can override them.",
        "",
        "| Default points | Rule label | Match source |",
        "|---:|---|---|",
    ]
    for points, name, path_pattern, added_pattern, removed_pattern in RULES:
        sources = []
        if path_pattern:
            sources.append("path regex: `" + path_pattern.replace("|", "&#124;") + "`")
        if added_pattern:
            sources.append("added-line regex: `" + added_pattern.replace("|", "&#124;") + "`")
        if removed_pattern:
            sources.append("removed-line regex: `" + removed_pattern.replace("|", "&#124;") + "`")
        if not sources:
            sources.append("Changed lines")
        rows.append(f"| {points} | {name} | {'; '.join(sources)} |")
    return "\n".join(rows) + "\n"


def empty_config():
    return {"ignore_paths": [], "sensitive_paths": [], "rule_weights": {}}


def load_config(path, required=False):
    try:
        with open(path, encoding="utf-8") as fh:
            data = json.load(fh)
    except FileNotFoundError:
        if required:
            raise ValueError(f"config file not found: {path}")
        return empty_config()
    except json.JSONDecodeError as err:
        raise ValueError(f"{path}: invalid JSON at line {err.lineno}, column {err.colno}") from err
    if not isinstance(data, dict):
        raise ValueError(f"{path}: config must be a JSON object")
    comment_keys = {key for key in data if key.startswith("_comment")}
    invalid_comments = [key for key in comment_keys if not isinstance(data[key], str)]
    if invalid_comments:
        raise ValueError(f"{path}: comment keys must have string values")
    unknown = sorted(set(data) - comment_keys - {"ignore_paths", "sensitive_paths", "rule_weights"})
    if unknown:
        raise ValueError(f"{path}: unknown config key(s): {', '.join(unknown)}")
    config = empty_config()
    for key in ("ignore_paths", "sensitive_paths"):
        values = data.get(key, [])
        if not isinstance(values, list) or any(not isinstance(value, str) or not value for value in values):
            raise ValueError(f"{path}: {key} must be a list of non-empty strings")
        config[key] = [value.replace("\\", "/") for value in values]
    for pattern in config["sensitive_paths"]:
        try:
            re.compile(pattern, re.IGNORECASE)
        except re.error as err:
            raise ValueError(f"{path}: invalid sensitive_paths pattern {pattern!r}: {err}") from err
    weights = data.get("rule_weights", {})
    if not isinstance(weights, dict):
        raise ValueError(f"{path}: rule_weights must be an object")
    for name, value in weights.items():
        if name not in RULE_WEIGHT_NAMES:
            raise ValueError(f"{path}: unknown rule weight {name!r}")
        if isinstance(value, bool) or not isinstance(value, int) or not 0 <= value <= 100:
            raise ValueError(f"{path}: weight for {name!r} must be an integer from 0 to 100")
    config["rule_weights"] = weights
    return config


def is_ignored_path(path, config):
    path = path.replace("\\", "/")
    return any(fnmatch.fnmatchcase(path, pattern) for pattern in config["ignore_paths"])


def rule_weight(name, default, config):
    return config["rule_weights"].get(name, default)


def parse_diff(text):
    """Turn unified git diff text into a list of files with hunks."""
    files, cur, hunk = [], None, None
    new_no, old_left, new_left = 0, 0, 0
    for line in text.split("\n"):
        if hunk is not None and (old_left > 0 or new_left > 0):
            tag, body = line[:1], line[1:]
            if tag == "+":
                hunk["added"].append((new_no, body))
                hunk["changed"].append((tag, body))
                new_no += 1
                new_left -= 1
            elif tag == "-":
                hunk["removed"].append(body)
                hunk["changed"].append((tag, body))
                old_left -= 1
            elif tag != "\\":
                new_no += 1
                old_left -= 1
                new_left -= 1
            continue
        if line.startswith("diff --git "):
            m = re.match(r'diff --git "?a/(.*?)"? "?b/(.*?)"?$', line)
            path = m.group(2) if m else line.split()[-1]
            cur = {"path": path, "hunks": [], "deleted": False, "binary": False}
            files.append(cur)
            hunk = None
        elif cur is None:
            continue
        elif line.startswith("deleted file mode"):
            cur["deleted"] = True
        elif line.startswith("Binary files") or line.startswith("GIT binary patch"):
            cur["binary"] = True
        else:
            m = HUNK_RE.match(line)
            if m:
                old_left = int(m.group(1) if m.group(1) is not None else 1)
                new_no = int(m.group(2))
                new_left = int(m.group(3) if m.group(3) is not None else 1)
                hunk = {"start": new_no, "added": [], "removed": [], "changed": []}
                cur["hunks"].append(hunk)
    return files


def diff_hunk_patch(diff_text, path, wanted_line):
    normalized_path = path.replace("\\", "/")
    lines = diff_text.splitlines(keepends=True)
    sections, section = [], []
    for line in lines:
        if line.startswith("diff --git ") and section:
            sections.append(section)
            section = []
        section.append(line)
    if section:
        sections.append(section)
    for section in sections:
        if not section or not section[0].startswith("diff --git "):
            continue
        match = re.match(r'diff --git "?a/(.*?)"? "?b/(.*?)"?$', section[0].rstrip("\r\n"))
        if not match or match.group(2).replace("\\", "/") != normalized_path:
            continue
        hunk_starts = [index for index, line in enumerate(section) if line.startswith("@@")]
        if not hunk_starts:
            return None
        preamble = section[:hunk_starts[0]]
        for index, start in enumerate(hunk_starts):
            end = hunk_starts[index + 1] if index + 1 < len(hunk_starts) else len(section)
            chunk = section[start:end]
            header_match = re.match(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@", chunk[0])
            if not header_match:
                continue
            new_start = int(header_match.group(3))
            new_line = new_start
            saw_added = False
            for diff_line in chunk[1:]:
                if diff_line.startswith("+") and not diff_line.startswith("+++"):
                    if new_line == wanted_line:
                        return "".join(preamble + chunk)
                    new_line += 1
                    saw_added = True
                elif diff_line.startswith(" ") or (not diff_line.startswith("\\")
                                                     and not diff_line.startswith("-")
                                                     and not diff_line.startswith("+++")):
                    new_line += 1
            if not saw_added and new_start == wanted_line:
                return "".join(preamble + chunk)
    return None


def run_test_command(command, cwd, timeout):
    env = os.environ.copy()
    import_paths = [cwd, os.path.join(cwd, "src")]
    existing = env.get("PYTHONPATH")
    if existing:
        import_paths.append(existing)
    env["PYTHONPATH"] = os.pathsep.join(import_paths)
    try:
        return subprocess.run(command, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                              errors="replace", timeout=timeout, env=env)
    except subprocess.TimeoutExpired:
        return None
    except OSError as err:
        return err


def split_test_command(command_text):
    if os.name == "nt":
        command_text = re.sub(r"(?<!\\)\\(?=[A-Za-z0-9])", r"\\\\", command_text)
    return shlex.split(command_text, posix=True)


def verify_tests(result, diff_text, root, command_text, timeout=300):
    try:
        command = split_test_command(command_text)
    except ValueError as err:
        raise ValueError(f"invalid --verify-tests command: {err}") from err
    if not command:
        raise ValueError("--verify-tests command must not be empty")
    selected = [item for item in result["items"] if item["score"] >= 20][:3]
    if not selected:
        result["verification"] = []
        return
    root = os.path.abspath(root)
    with tempfile.TemporaryDirectory(prefix="readfirst-verify-") as work:
        baseline = os.path.join(work, "baseline")
        try:
            shutil.copytree(root, baseline)
        except OSError as err:
            raise RuntimeError(f"could not copy repository for test baseline: {err}") from err
        baseline_run = run_test_command(command, baseline, timeout)
        if baseline_run is None:
            raise RuntimeError(f"test command timed out after {timeout} seconds on baseline")
        if isinstance(baseline_run, OSError):
            raise RuntimeError(f"could not run test command on baseline: {baseline_run}") from baseline_run
        if baseline_run.returncode:
            detail = (baseline_run.stdout + "\n" + baseline_run.stderr).strip()[-2000:]
            raise RuntimeError(f"test command failed on baseline with exit code "
                               f"{baseline_run.returncode}; no hunk checks were run.\n{detail}")
        checks = []
        for index, item in enumerate(selected):
            entry = {"path": item["path"], "line": item["line"]}
            patch = diff_hunk_patch(diff_text, item["path"], item["line"])
            if not patch:
                entry.update({"result": "inconclusive", "evidence": "could not isolate this diff hunk"})
                checks.append(entry)
                continue
            copy = os.path.join(work, f"change-{index}")
            try:
                shutil.copytree(root, copy)
                reverse = subprocess.run(["git", "-C", copy, "apply", "--reverse"],
                                         input=patch, capture_output=True, text=True,
                                         encoding="utf-8", errors="replace", timeout=30)
            except (OSError, subprocess.TimeoutExpired) as err:
                entry.update({"result": "inconclusive", "evidence": f"could not reverse-apply hunk: {err}"})
                checks.append(entry)
                continue
            if reverse.returncode:
                detail = reverse.stderr.strip() or f"exit status {reverse.returncode}"
                entry.update({"result": "inconclusive", "evidence": f"could not reverse-apply hunk: {detail}"})
                checks.append(entry)
                continue
            run = run_test_command(command, copy, timeout)
            if run is None:
                entry.update({"result": "inconclusive", "evidence": f"test command timed out after {timeout} seconds"})
            elif isinstance(run, OSError):
                entry.update({"result": "inconclusive", "evidence": f"could not run test command: {run}"})
            elif run.returncode:
                entry.update({"result": "a test fails without this change",
                              "evidence": f"test command exited {run.returncode}: "
                              f"{(run.stdout + run.stderr).strip()[-1000:]}"})
            else:
                entry.update({"result": "no test failed without this change",
                              "evidence": "test command exited 0"})
            checks.append(entry)
        result["verification"] = checks


def preview_lines(changed):
    """Return up to three diff lines, each no longer than 100 characters."""
    result = []
    for sign, text in changed[:3]:
        line = f"{sign} {text}"
        if len(line) > 100:
            line = line[:97] + "..."
        result.append(line)
    return result


def report_header(items, top=15):
    selected = items[:top]
    changed = sum(item.get("changed_lines", 0) for item in selected)
    minutes = (changed + 29) // 30
    unit = "minute" if minutes == 1 else "minutes"
    count = len(selected)
    subject = "this" if count == 1 else f"these {count}"
    return f"Read {subject} first (about {minutes} {unit}; estimate)"


def load_coverage(path):
    """Return {file: (executed_lines, missed_lines)} from coverage.py JSON, LCOV or Cobertura XML."""
    with open(path, encoding="utf-8", errors="replace") as fh:
        text = fh.read()
    result = {}

    def entry(name):
        return result.setdefault(name.replace("\\", "/"), (set(), set()))

    start = text.lstrip()[:1]
    if start == "{":
        for name, data in json.loads(text)["files"].items():
            hit, miss = entry(name)
            hit.update(data.get("executed_lines", []))
            miss.update(data.get("missing_lines", []))
    elif start == "<":
        for cls in ET.fromstring(text).iter("class"):
            hit, miss = entry(cls.get("filename", ""))
            for ln in cls.iter("line"):
                (hit if int(ln.get("hits", 0)) > 0 else miss).add(int(ln.get("number")))
    else:
        current = None
        for line in text.splitlines():
            if line.startswith("SF:"):
                current = entry(line[3:])
            elif line.startswith("DA:") and current:
                number, hits = line[3:].split(",")[:2]
                (current[0] if int(hits) > 0 else current[1]).add(int(number))
    if not result:
        raise ValueError("no files found in coverage report")
    return result


def match_coverage(coverage, path):
    if path in coverage:
        return coverage[path]
    hits = [k for k in coverage if k.endswith("/" + path) or path.endswith("/" + k)]
    return coverage[hits[0]] if len(hits) == 1 else None


def score_hunk(path, hunk, coverage, config=None):
    config = config or empty_config()
    added = [t for _, t in hunk["added"]]
    reasons = []
    is_test = bool(TEST_RE.search(path))
    if DOC_RE.search(path) and not MANIFEST_RE.search(path):
        return 0, []
    if is_test:
        lost = sum(bool(ASSERT_RE.search(t)) for t in hunk["removed"])
        gained = sum(bool(ASSERT_RE.search(t)) for t in added)
        if lost > gained:
            points = rule_weight("test checks removed", 45, config)
            reasons.append((points, f"test checks removed ({lost} removed, {gained} added)"))
        elif lost:
            points = rule_weight("existing test checks rewritten", 20, config)
            reasons.append((points, "existing test checks rewritten"))
        if any(SKIP_RE.search(t) for t in added):
            points = rule_weight("test skipped or narrowed", 45, config)
            reasons.append((points, "test skipped or narrowed"))
    else:
        for points, why, path_re, add_re, del_re in RULES:
            if ((path_re and re.search(path_re, path))
                    or (add_re and any(re.search(add_re, t) for t in added))
                    or (del_re and any(re.search(del_re, t) for t in hunk["removed"])
                        and not any(re.search(del_re, t) for t in added))):
                reasons.append((rule_weight(why, points, config), why))
        if any(re.search(pattern, path, re.IGNORECASE) for pattern in config["sensitive_paths"]):
            points = rule_weight("configured sensitive path", 25, config)
            reasons.append((points, "configured sensitive path"))
        if MANIFEST_RE.search(path) and added:
            points = rule_weight("dependency or package settings changed", 20, config)
            reasons.append((points, "dependency or package settings changed"))
        if coverage is not None and CODE_RE.search(path):
            data = match_coverage(coverage, path)
            if data is None:
                if added:
                    points = rule_weight("file is not in the coverage report", 15, config)
                    reasons.append((points, "file is not in the coverage report"))
            else:
                missed = [n for n, _ in hunk["added"] if n in data[1]]
                measured = [n for n, _ in hunk["added"] if n in data[0] or n in data[1]]
                if missed:
                    share = len(missed) / len(measured)
                    default = 20 + round(20 * share)
                    points = rule_weight("tests never ran", default, config)
                    reasons.append((points,
                                    f"tests never ran {len(missed)} of {len(measured)} new measured lines"))
    score = sum(p for p, _ in reasons)
    return score, [why for _, why in sorted(reasons, key=lambda r: -r[0])]


ANALYZER_NAMES = ("ruff", "bandit", "semgrep", "eslint")
ANALYZER_POINTS = {"HIGH": 40, "MEDIUM": 20, "LOW": 10}
HISTORY_HOTSPOT_CAP = 3
FIX_MESSAGE_RE = re.compile(r"\bfix", re.IGNORECASE)


def _git_history(root, *args, input_text=None):
    env = os.environ.copy()
    env["GIT_NO_LAZY_FETCH"] = "1"
    try:
        process = subprocess.run(["git", "-C", root, "-c", "core.quotepath=false", *args],
                                 input=input_text, capture_output=True, text=True,
                                 encoding="utf-8", errors="replace", timeout=120, env=env)
    except (OSError, subprocess.TimeoutExpired) as err:
        raise RuntimeError(f"Git history query failed: {err}") from err
    if process.returncode:
        detail = process.stderr.strip() or f"exit status {process.returncode}"
        raise RuntimeError(f"Git history query failed: {detail}")
    return process.stdout


@functools.lru_cache(maxsize=128)
def _recent_fix_commits(root, before_ref):
    log = _git_history(root, "log", "-n", "500", "--format=%H%x1f%s", before_ref)
    commits = set()
    for line in log.splitlines():
        if "\x1f" in line:
            commit, message = line.split("\x1f", 1)
            if FIX_MESSAGE_RE.search(message):
                commits.add(commit)
    return frozenset(commits)


@functools.lru_cache(maxsize=4096)
def history_for_path(root, before_ref, path):
    root = os.path.abspath(root)
    absolute = os.path.abspath(os.path.join(root, path))
    try:
        if os.path.commonpath([root, absolute]) != root:
            return {"cochanges": {}, "fix_commits": 0}
    except ValueError:
        return {"cochanges": {}, "fix_commits": 0}
    relative = os.path.relpath(absolute, root).replace("\\", "/")
    log = _git_history(root, "log", "--follow", "-n", "500",
                       "--format=%H%x1f%s", before_ref, "--", relative)
    commits = []
    for line in log.splitlines():
        if "\x1f" in line:
            commit, message = line.split("\x1f", 1)
            commits.append((commit, message))
    recent_fixes = _recent_fix_commits(root, before_ref)
    fix_commits = sum(commit in recent_fixes for commit, _ in commits)
    cochange_commits = commits[:100]
    changed = {}
    if cochange_commits:
        stdin = "".join(commit + "\n" for commit, _ in cochange_commits)
        output = _git_history(root, "diff-tree", "--stdin", "--root", "-r", "-m",
                              "--name-only", "--format=COMMIT:%H", input_text=stdin)
        current = None
        for line in output.splitlines():
            if line.startswith("COMMIT:"):
                current = line[7:]
                changed.setdefault(current, set())
            elif current and line:
                changed[current].add(line.replace("\\", "/"))
    counts = {}
    for commit, _ in cochange_commits:
        for other in changed.get(commit, ()):
            if other != relative:
                counts[other] = counts.get(other, 0) + 1
    return {"cochanges": {name: count for name, count in counts.items() if count >= 5},
            "fix_commits": fix_commits}


def apply_history(result, diff_text, root, before_ref="HEAD", config=None):
    config = config or empty_config()
    files = parse_diff(diff_text)
    all_changed = {file_info["path"].replace("\\", "/") for file_info in files}
    for file_info in files:
        path = file_info["path"].replace("\\", "/")
        if is_ignored_path(path, config) or NOISE_RE.search(path):
            continue
        hunks = [hunk for hunk in file_info["hunks"]
                 if not any("readfirst: ignore" in text.lower() for _, text in hunk["added"])]
        if not hunks:
            continue
        signal = history_for_path(root, before_ref, path)
        cochanges = sorted(
            ((name, count) for name, count in signal["cochanges"].items()
             if name not in all_changed and not is_ignored_path(name, config)),
            key=lambda pair: (-pair[1], pair[0]))
        fix_commits = signal["fix_commits"]
        items = [item for item in result["items"] if item["path"].replace("\\", "/") == path]
        if not items and not cochanges and not fix_commits:
            continue
        if not items:
            hunk = hunks[0]
            line = hunk["added"][0][0] if hunk["added"] else hunk["start"]
            extra, _ = size_signal(hunk)
            if DOC_RE.search(path) and not MANIFEST_RE.search(path):
                extra = 0
            items = [{"path": path, "line": line, "score": 0, "rank": extra, "reasons": [],
                      "preview": preview_lines(hunk["changed"]),
                      "changed_lines": len(hunk["added"]) + len(hunk["removed"])}]
            result["items"].append(items[0])
            result["unflagged_hunks"] = max(0, result["unflagged_hunks"] - 1)
        if cochanges:
            items[0]["reasons"].extend(
                f"usually changes together with {name}, not changed here" for name, _ in cochanges)
        if fix_commits:
            points = min(fix_commits, HISTORY_HOTSPOT_CAP)
            reason = f"touched by {fix_commits} fix commits in the last 500 commits"
            for item in items:
                item["rank"] += points
                if reason not in item["reasons"]:
                    item["reasons"].append(reason)
    result["items"].sort(key=lambda item: (-item["rank"], item["path"], item["line"]))


def parse_analyzers(value):
    if value in ("none", "auto"):
        return value
    names = value.split(",")
    if not names or any(name not in ANALYZER_NAMES for name in names) or len(set(names)) != len(names):
        raise argparse.ArgumentTypeError("use none, auto, or a comma-separated list of ruff, bandit, semgrep, eslint")
    return tuple(names)


def parse_analyzer_output(tool, text):
    try:
        data = json.loads(text)
    except json.JSONDecodeError as err:
        raise RuntimeError(f"{tool} returned invalid JSON: {err}") from err
    diagnostics = []
    if tool == "ruff":
        if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
            raise RuntimeError("ruff JSON output must be a list")
        for finding in data:
            location = finding.get("location") or {}
            diagnostics.append((finding.get("filename"), location.get("row"), finding.get("code"),
                                finding.get("message"), "MEDIUM"))
    elif tool == "bandit":
        if not isinstance(data, dict) or not isinstance(data.get("results", []), list):
            raise RuntimeError("bandit JSON output must contain a results list")
        for finding in data.get("results", []):
            severity = str(finding.get("issue_severity", "MEDIUM")).upper()
            diagnostics.append((finding.get("filename"), finding.get("line_number"), finding.get("test_id"),
                                finding.get("issue_text"), severity))
    elif tool == "semgrep":
        if not isinstance(data, dict) or not isinstance(data.get("results", []), list):
            raise RuntimeError("semgrep JSON output must contain a results list")
        for finding in data.get("results", []):
            extra = finding.get("extra") or {}
            severity = str(extra.get("severity", "MEDIUM")).upper()
            diagnostics.append((finding.get("path"), (finding.get("start") or {}).get("line"),
                                finding.get("check_id"), extra.get("message"), severity))
    elif tool == "eslint":
        if not isinstance(data, list) or not all(isinstance(item, dict) for item in data):
            raise RuntimeError("eslint JSON output must be a list")
        for file_result in data:
            for finding in file_result.get("messages", []):
                severity = "HIGH" if finding.get("severity") == 2 else "MEDIUM"
                diagnostics.append((file_result.get("filePath"), finding.get("line"),
                                    finding.get("ruleId") or "parser", finding.get("message"), severity))
    else:
        raise ValueError(f"unknown analyzer: {tool}")
    return diagnostics


def analyzer_severity(value):
    severity = str(value).upper()
    if severity in ("CRITICAL", "ERROR", "HIGH"):
        return "HIGH"
    if severity in ("LOW", "INFO"):
        return "LOW"
    return "MEDIUM"


def analyzer_path(name, root):
    if not isinstance(name, str) or not name:
        return None
    normalized = name.replace("\\", os.sep).replace("/", os.sep)
    if os.path.isabs(normalized):
        try:
            relative = os.path.relpath(normalized, root)
        except ValueError:
            return None
        if relative == os.pardir or relative.startswith(os.pardir + os.sep):
            return None
    else:
        relative = normalized
    return os.path.normpath(relative).replace("\\", "/")


def add_analyzer_findings(result, diff_text, tool_outputs, root, config=None):
    config = config or empty_config()
    files = parse_diff(diff_text)
    changed_lines = {}
    for file_info in files:
        path = file_info["path"].replace("\\", "/")
        if is_ignored_path(path, config):
            continue
        changed_lines[path] = {
            line for hunk in file_info["hunks"]
            if not any("readfirst: ignore" in text.lower() for _, text in hunk["added"])
            for line, _ in hunk["added"]
        }
    for tool, output in tool_outputs.items():
        for path, line, rule_id, message, severity in parse_analyzer_output(tool, output):
            relative = analyzer_path(path, root)
            if (relative not in changed_lines or not isinstance(line, int)
                    or line not in changed_lines[relative]):
                continue
            file_info = next(f for f in files if f["path"].replace("\\", "/") == relative)
            hunk = next(h for h in file_info["hunks"] if any(number == line for number, _ in h["added"]))
            first_added = hunk["added"][0][0]
            item = next((candidate for candidate in result["items"]
                         if candidate["path"].replace("\\", "/") == relative
                         and candidate["line"] == first_added), None)
            if item is None:
                extra, _ = size_signal(hunk)
                item = {"path": relative, "line": first_added, "score": 0, "rank": extra,
                        "reasons": [], "preview": preview_lines(hunk["changed"]),
                        "changed_lines": len(hunk["added"]) + len(hunk["removed"])}
                result["items"].append(item)
                result["unflagged_hunks"] = max(0, result["unflagged_hunks"] - 1)
            severity = analyzer_severity(severity)
            points = ANALYZER_POINTS[severity]
            item["reasons"].append(f"{tool} [{rule_id or 'unknown'}]: {message}")
            item["score"] += points
            item["rank"] += points
    result["items"].sort(key=lambda item: (-item["rank"], item["path"], item["line"]))


def run_analyzers(result, diff_text, root, selection, config=None):
    config = config or empty_config()
    selected = ANALYZER_NAMES if selection == "auto" else selection
    file_paths = []
    for file_info in parse_diff(diff_text):
        if is_ignored_path(file_info["path"], config):
            continue
        if not any(hunk["added"] and
                   not any("readfirst: ignore" in text.lower() for _, text in hunk["added"])
                   for hunk in file_info["hunks"]):
            continue
        path = os.path.abspath(os.path.join(root, file_info["path"]))
        try:
            inside_root = os.path.commonpath([root, path]) == root
        except ValueError:
            inside_root = False
        if inside_root and os.path.isfile(path):
            file_paths.append(path)
    outputs, missing, notices = {}, [], []
    commands = {
        "ruff": lambda exe: [exe, "check", "--output-format", "json", *file_paths],
        "bandit": lambda exe: [exe, "-f", "json", *file_paths],
        "semgrep": lambda exe: [exe, "--json", *file_paths],
        "eslint": lambda exe: [exe, "-f", "json", *file_paths],
    }
    for tool in selected:
        executable = shutil.which(tool)
        if executable is None:
            missing.append(tool)
            continue
        if not file_paths:
            notices.append(f"{tool}: no changed files are available on disk")
            continue
        try:
            process = subprocess.run(commands[tool](executable), cwd=root, capture_output=True,
                                    text=True, encoding="utf-8", errors="replace", timeout=300)
        except subprocess.TimeoutExpired as err:
            raise RuntimeError(f"{tool} timed out after 300 seconds") from err
        if process.returncode not in (0, 1):
            detail = process.stderr.strip() or f"exit status {process.returncode}"
            raise RuntimeError(f"{tool} failed: {detail}")
        outputs[tool] = process.stdout
    if outputs:
        add_analyzer_findings(result, diff_text, outputs, root, config)
    if missing:
        notices.append("not found on PATH, skipped: " + ", ".join(missing))
    if notices:
        result["analyzer_notices"] = notices


LOGIC_RE = re.compile(r"^\s*(if|elif|else|for|while|try|except|catch|switch|case|return|raise|throw|def|function|class)\b|&&|\|\||\bnot\b")


def size_signal(hunk):
    """Bigger, logic-heavy changes break more often. Weights were tuned on one project and
    checked on two others (see benchmark/)."""
    size = len(hunk["added"]) + len(hunk["removed"])
    logic = sum(bool(LOGIC_RE.search(t)) for _, t in hunk["added"])
    return 0.5 * min(size, 80) + min(logic, 10), size



def check_claims(claims, files, items, evidence=None, config=None):
    """Compare what the author said they did with what the diff did. Returns a list of findings."""
    config = config or empty_config()
    text = claims.lower()
    findings = []
    all_real = [f for f in files if not NOISE_RE.search(f["path"])]
    real = [f for f in all_real if not is_ignored_path(f["path"], config)]
    paths = [f["path"] for f in all_real]
    check_paths = [f["path"] for f in real]
    changed_tests = [p for p in check_paths if TEST_RE.search(p)]
    changed_code = [p for p in check_paths if CODE_RE.search(p) and not TEST_RE.search(p)]

    def mentioned(path):
        base = path.rsplit("/", 1)[-1].lower()
        stem = base.rsplit(".", 1)[0]
        return path.lower() in text or base in text or (len(stem) >= 4 and re.search(r"\b" + re.escape(stem) + r"\b", text))

    def location(path):
        matching = next((f for f in real if f["path"] == path), None)
        if matching:
            for hunk in matching["hunks"]:
                if hunk["added"]:
                    return f"{path}:{hunk['added'][0][0]}"
                if hunk["start"]:
                    return f"{path}:{hunk['start']}"
        return None

    def add_finding(message, locations=None):
        findings.append(message)
        if evidence is not None:
            evidence.append({"claim": message, "evidence": locations or ["not checkable"]})

    if re.search(r"\b(added|add|updated|update|wrote|write)\b[^.\n]{0,40}\btests?\b"
                 r"|\btests?\b[^.\n]{0,40}\b(added|add|updated|update|wrote|write)\b", text) \
            and not any(f for f in real if TEST_RE.search(f["path"]) and any(h["added"] for h in f["hunks"])):
        add_finding("Summary says tests were added or updated, but no test lines were added.")
    if re.search(r"\b(refactor\w*|cleanup|clean up|no (functional|behavio\w*) change\w*|rename[sd]?|formatting only|style only)\b", text):
        risky = [i for i in items if i["score"] >= 40]
        if risky:
            top = risky[0]
            add_finding(f"Summary describes a refactor or cleanup, but the change also trips high-risk rules "
                        f"(first: {top['path']}: {top['reasons'][0]}).",
                        [f"{top['path']}:{top['line']}"] if top["line"] else None)
    if re.search(r"\b(docs?[- ]only|documentation only|typo|readme)\b", text) and changed_code:
        locations = [where for path in changed_code[:4] if (where := location(path))]
        add_finding("Summary suggests a docs-only or typo change, but code files changed: "
                    + ", ".join(changed_code[:4]) + ".", locations)
    ghosts = []
    path_ext = r"(?:py|js|jsx|ts|tsx|go|rs|java|rb|php|sql|ya?ml|json|toml)"
    action_path = re.compile(
        r"(?i)\b(?:updated|changed|modified|edited|added|removed|fixed|renamed|"
        r"refactored|deleted)\s+`?([\w./-]+\." + path_ext + r")\b`?")
    for token in set(match.group(1) for match in action_path.finditer(claims)):
        if not any(p == token or p.endswith("/" + token) or token.endswith("/" + p) for p in paths):
            ghosts.append(token)
    if ghosts:
        add_finding("Summary names files that were not changed: " + ", ".join(sorted(ghosts)[:5]) + ".")
    for item in items:
        if item["score"] >= 20 and not mentioned(item["path"]):
            item["reasons"].append("not mentioned in the change summary")
            item["score"] += 10
            item["rank"] += 10
    items.sort(key=lambda i: (-i["rank"], i["path"], i["line"]))
    return findings


def analyze(diff_text, coverage=None, claims=None, config=None):
    config = config or empty_config()
    items, folded, quiet, claim_evidence, ignored, suppressed = [], [], 0, [], [], 0
    for f in parse_diff(diff_text):
        path = f["path"]
        if is_ignored_path(path, config):
            ignored.append(path)
            continue
        if NOISE_RE.search(path):
            folded.append(path)
            continue
        if f["deleted"] and TEST_RE.search(path):
            changed = [line for h in f["hunks"] for line in h["changed"]]
            changed_lines = sum(len(h["added"]) + len(h["removed"]) for h in f["hunks"])
            deleted_score = rule_weight("whole test file deleted", 60, config)
            items.append({"path": path, "line": 0, "score": deleted_score, "rank": deleted_score,
                          "reasons": ["whole test file deleted"], "preview": preview_lines(changed),
                          "changed_lines": changed_lines})
            continue
        if f["binary"] or not f["hunks"]:
            items.append({"path": path, "line": 0, "score": 5, "rank": 5,
                          "reasons": ["binary, rename or permission change: open it by hand"],
                          "preview": [], "changed_lines": 0})
            continue
        for h in f["hunks"]:
            if any("readfirst: ignore" in text.lower() for _, text in h["added"]):
                suppressed += 1
                continue
            score, reasons = score_hunk(path, h, coverage, config)
            extra, size = size_signal(h)
            if DOC_RE.search(path) and not MANIFEST_RE.search(path):
                extra = 0
            if not reasons and extra >= 10:
                reasons = [f"large or logic-heavy change ({size} lines)"]
            if reasons:
                line = h["added"][0][0] if h["added"] else h["start"]
                items.append({"path": path, "line": line, "score": score, "rank": score + extra,
                              "reasons": reasons, "preview": preview_lines(h["changed"]),
                              "changed_lines": len(h["added"]) + len(h["removed"])})
            else:
                quiet += 1
    items.sort(key=lambda i: (-i["rank"], i["path"], i["line"]))
    findings = check_claims(claims, parse_diff(diff_text), items, claim_evidence, config) \
        if claims and claims.strip() else []
    result = {"items": items, "folded": folded, "unflagged_hunks": quiet, "claim_findings": findings,
              "claim_evidence": claim_evidence, "claims_checked": bool(claims and claims.strip())}
    if ignored:
        result["ignored_paths"] = ignored
    if suppressed:
        result["suppressed_hunks"] = suppressed
    return result


def level_of(score):
    return "HIGH" if score >= 40 else "MEDIUM" if score >= 20 else "LOW"


def summary_line(result):
    items = result["items"]
    high = sum(item["score"] >= 40 for item in items)
    contradicted = len(result.get("claim_findings", []))
    omitted = sum(item["score"] >= 20 and "not mentioned in the change summary" in item["reasons"]
                  for item in items)
    return (f"{high} high-risk item{'s' if high != 1 else ''}, "
            f"{contradicted} summary claim{'s' if contradicted != 1 else ''} contradicted, "
            f"{omitted} risky change{'s' if omitted != 1 else ''} not mentioned in the summary")


def unmentioned_items(result):
    return [item for item in result["items"]
            if item["score"] >= 20 and "not mentioned in the change summary" in item["reasons"]][:5]


COLORS = {"HIGH": "\033[1;31m", "MEDIUM": "\033[1;33m", "LOW": "\033[90m"}
DIM = "\033[2m"
RED = "\033[31m"
GREEN = "\033[32m"
RESET = "\033[0m"
ANSI_RE = re.compile(r"\x1b\[[0-?]*[ -/]*[@-~]")


def enable_windows_vt(stream):
    """Enable ANSI processing on Windows consoles that support virtual terminal mode."""
    if os.name != "nt" or not stream.isatty():
        return True
    import ctypes
    from ctypes import wintypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GetStdHandle.argtypes = [wintypes.DWORD]
    kernel32.GetStdHandle.restype = wintypes.HANDLE
    kernel32.GetConsoleMode.argtypes = [wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD)]
    kernel32.GetConsoleMode.restype = wintypes.BOOL
    kernel32.SetConsoleMode.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.SetConsoleMode.restype = wintypes.BOOL
    handle = kernel32.GetStdHandle(wintypes.DWORD(0xFFFFFFF5))
    mode = wintypes.DWORD()
    return bool(kernel32.GetConsoleMode(handle, ctypes.byref(mode))
                and kernel32.SetConsoleMode(handle, mode.value | 0x0004))


def terminal_width(stream):
    return shutil.get_terminal_size((80, 24)).columns if stream.isatty() else None


def fit_terminal(lines, width):
    """Truncate terminal lines without counting ANSI sequences as visible columns."""
    if not width:
        return lines
    result = []
    for line in lines:
        visible, count, truncated = [], 0, False
        for token in re.split(r"(\x1b\[[0-?]*[ -/]*[@-~])", line):
            if not token:
                continue
            if ANSI_RE.fullmatch(token):
                visible.append(token)
                continue
            for char in token:
                char_width = 0 if unicodedata.combining(char) else (
                    2 if unicodedata.east_asian_width(char) in ("W", "F") else 1)
                if count + char_width > width:
                    truncated = True
                    break
                visible.append(char)
                count += char_width
            if truncated:
                break
        if truncated:
            while count > max(0, width - 3) and visible:
                last = visible.pop()
                if not ANSI_RE.fullmatch(last):
                    count -= sum(0 if unicodedata.combining(char) else (
                        2 if unicodedata.east_asian_width(char) in ("W", "F") else 1)
                        for char in last)
            visible.extend("." for _ in range(max(0, min(3, width - count))))
            if any(ANSI_RE.fullmatch(token) and token != RESET for token in visible):
                visible.append(RESET)
        result.append("".join(visible))
    return result


def render_html(result, has_coverage=False, color=True):
    css = ("body{font:15px/1.5 system-ui,sans-serif;max-width:820px;margin:32px auto;padding:0 16px;"
           "background:#fff;color:#1a1a1a;color-scheme:light dark}"
           ".summary{font-size:18px;font-weight:650;padding:12px 16px;background:#f2f4f8;"
           "border-left:4px solid #526b9a;border-radius:6px}"
           ".c{border:1px solid #dcdce0;border-radius:10px;padding:12px 16px;margin:10px 0}"
           ".item-head{display:grid;grid-template-columns:3ch 9ch minmax(0,1fr);align-items:center;gap:8px}"
           ".number{color:#626875;text-align:right;font:13px monospace}"
           ".t{display:inline-block;text-align:center;font:600 12px monospace;"
           "padding:2px 8px;border-radius:99px}"
           ".HIGH{background:#ffe5e5;color:#8f1010}.MEDIUM{background:#fff0d6;color:#754300}"
           ".LOW{background:#e8e8f0;color:#36364c}code{font-size:14px}"
           ".removed{color:#b42318}.added{color:#137333}"
           ".preview{font:13px/1.45 ui-monospace,SFMono-Regular,Consolas,monospace;white-space:pre-wrap;"
           "overflow-wrap:anywhere;background:#f4f4f6;border-radius:6px;padding:10px 12px;margin:10px 0 0}"
           ".report-footer{margin-top:20px;padding-top:12px;border-top:1px solid #dcdce0}"
           "ul{margin:6px 0 0 18px;padding:0}small{opacity:.7}"
           "@media(prefers-color-scheme:dark){body{background:#15161a;color:#e8e8ea}"
           ".c{border-color:#33353d}.summary{background:#242936;border-color:#94aee5}"
           ".HIGH{background:#512525;color:#ffb4b4}.MEDIUM{background:#493514;color:#ffd18a}"
           ".LOW{background:#30303e;color:#d0d0e8}.removed{color:#ff8c8c}.added{color:#86efac}"
           ".preview{background:#23242a;color:#e8e8ea}"
           ".report-footer{border-color:#33353d}}")
    if not color:
        css += (".t.HIGH,.t.MEDIUM,.t.LOW{background:#e5e7eb;color:#27272a}"
                ".removed,.added{color:inherit}"
                "@media(prefers-color-scheme:dark){.t.HIGH,.t.MEDIUM,.t.LOW{"
                "background:#363943;color:#f3f4f6}}")
    items = result["items"]
    body = ["<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>ReadFirst report</title><style>" + css + "</style>"
            f"<p class=summary>{html.escape(summary_line(result))}</p>"
            "<h1>ReadFirst</h1>"
            f"<p class=summary>{html.escape(report_header(items, len(items)))}</p>"]
    if not items:
        body.append("<p>No rules matched. This does not mean the change is safe.</p>")
    number_width = max(1, len(str(min(len(items), 15))))
    for n, it in enumerate(items, 1):
        lv = level_of(it["score"])
        where = it["path"] + (f":{it['line']}" if it["line"] else "")
        lis = "".join(f"<li>{html.escape(r)}</li>" for r in it["reasons"])
        preview = "\n".join(
            f"<span class={('removed' if line.startswith('-') else 'added')}>"
            f"{html.escape(line)}</span>" if line.startswith(("-", "+")) else html.escape(line)
            for line in it["preview"]) or "No textual preview available."
        body.append(f"<div class='c item'><div class=item-head><span class=number>{n:>{number_width}}.</span>"
                    f"<span class='t {lv}'>{lv}</span><code>{html.escape(where)}</code></div>"
                    f"<ul>{lis}</ul><pre class=preview>{preview}</pre></div>")
    foot = [f"{result['unflagged_hunks']} other hunks matched no rule."]
    if result["folded"]:
        foot.append("Folded: " + ", ".join(result["folded"]))
    if not has_coverage:
        foot.append("No coverage report given, so untested code was not checked.")
    if result.get("ignored_paths"):
        foot.append("Ignored by config: " + ", ".join(result["ignored_paths"]))
    if result.get("suppressed_hunks"):
        foot.append(f"{result['suppressed_hunks']} hunk(s) suppressed by readfirst: ignore.")
    foot.extend(result.get("analyzer_notices", []))
    omitted = unmentioned_items(result) if result.get("claims_checked") else []
    if omitted:
        body.append("<div class=c><b>Not mentioned in the summary</b><ul>" + "".join(
            f"<li><code>{html.escape(i['path'] + (':' + str(i['line']) if i['line'] else ''))}</code> "
            f"(score {i['score']}): {html.escape('; '.join(i['reasons']))}</li>" for i in omitted)
                    + "</ul></div>")
    if result.get("claim_findings"):
        evidence = result.get("claim_evidence", [])
        body.append("<div class=c><b>Summary vs. the actual change</b><ul>" + "".join(
            f"<li>{html.escape(f)}<br><small>Evidence: "
            f"{html.escape('; '.join(evidence[n]['evidence']) if n < len(evidence) else 'not checkable')}</small></li>"
            for n, f in enumerate(result["claim_findings"])) + "</ul></div>")
    if result.get("verification"):
        body.append("<div class=c><b>Experimental test check</b><ul>" + "".join(
            f"<li><code>{html.escape(item['path'] + (':' + str(item['line']) if item['line'] else ''))}</code>: "
            f"{html.escape(item['result'])} — {html.escape(item['evidence'])}</li>"
            for item in result["verification"]) + "</ul></div>")
    body.append("<p class=report-footer><small>" + html.escape(" ".join(foot)) + "</small></p>")
    return "".join(body)


def render(result, markdown=False, top=15, has_coverage=False, color=False, width=None):
    items = result["items"]
    out = [summary_line(result), "", "# ReadFirst report" if markdown else "ReadFirst",
           "-" * min(width or 40, 40), report_header(items, top), ""]
    if not items:
        out.append("No rules matched. This does NOT mean the change is safe.")
    number_width = max(1, len(str(min(len(items), top))))
    for n, item in enumerate(items[:top], 1):
        where = item["path"] + (f":{item['line']}" if item["line"] else "")
        level = level_of(item["score"])
        if markdown:
            out.append(f"{n}. [{level}] `{where}`")
        else:
            visible_tag = f"[{level}]"
            tag = f"{COLORS[level]}{visible_tag}{RESET}" if color else visible_tag
            location = f"{DIM}{where}{RESET}" if color else where
            out.append(f"{n:>{number_width}}. {tag}{' ' * (8 - len(visible_tag))} {location}")
        out.extend(f"   - {why}" for why in item["reasons"])
        out.append("   Preview:")
        if item["preview"]:
            if markdown:
                out.append("   ```diff")
                out.extend(f"   {line}" for line in item["preview"])
                out.append("   ```")
            else:
                for line in item["preview"]:
                    shade = RED if color and line.startswith("-") else GREEN if color and line.startswith("+") else ""
                    out.append(f"      {shade}{line}{RESET}" if shade else f"      {line}")
        else:
            out.append("      (no textual preview available)")
    out.append("")
    if result.get("claim_findings"):
        out.append("Summary vs. the actual change:")
        evidence = result.get("claim_evidence", [])
        for n, finding in enumerate(result["claim_findings"]):
            out.append(f"   ! {finding}")
            proof = evidence[n]["evidence"] if n < len(evidence) else ["not checkable"]
            out.append("      Evidence: " + "; ".join(proof))
        out.append("")
    elif result.get("claims_checked"):
        out.append("Summary vs. the actual change: nothing contradicted.")
        out.append("")
    if result.get("verification"):
        out.append("Experimental test check:")
        for item in result["verification"]:
            where = item["path"] + (f":{item['line']}" if item["line"] else "")
            out.append(f"   - {where}: {item['result']} ({item['evidence']})")
        out.append("")
    if len(items) > top:
        out.append(f"{len(items) - top} more flagged parts not shown (use --top).")
    omitted = unmentioned_items(result) if result.get("claims_checked") else []
    if omitted:
        out.extend(["", "Not mentioned in the summary"])
        for item in omitted:
            where = item["path"] + (f":{item['line']}" if item["line"] else "")
            details = "; ".join(reason for reason in item["reasons"]
                                if reason != "not mentioned in the change summary")
            out.append(f"   - {where} (score {item['score']}): {details}")
    out.append(f"{result['unflagged_hunks']} other hunks matched no rule.")
    if result["folded"]:
        out.append("Folded as generated or lock files: " + ", ".join(result["folded"]))
    if result.get("ignored_paths"):
        out.append("Ignored by config: " + ", ".join(result["ignored_paths"]))
    if result.get("suppressed_hunks"):
        out.append(f"{result['suppressed_hunks']} hunk(s) suppressed by readfirst: ignore.")
    out.extend(result.get("analyzer_notices", []))
    if not has_coverage:
        out.append("No coverage report given, so untested code was not checked (use --coverage).")
    out.extend(["", "End of ReadFirst report"])
    return "\n".join(fit_terminal(out, width)) + "\n"


def render_svg(result, top=15, has_coverage=False, color=True):
    """Render a standalone, terminal-style SVG report."""
    lines = render(result, top=top, has_coverage=has_coverage, width=120).splitlines()
    width_chars = min(120, max(80, max((len(line) for line in lines), default=80)))
    width, line_height = width_chars * 8 + 48, 22
    height = 64 + len(lines) * line_height
    css = (".window{fill:#111318}.titlebar{fill:#252830}.text{fill:#e5e7eb}"
           ".brand{fill:#93c5fd}.muted{fill:#8b93a1}.high{fill:#f87171}"
           ".medium{fill:#fbbf24}.low{fill:#9ca3af}.removed{fill:#f87171}"
           ".added{fill:#4ade80}.dot1{fill:#f87171}.dot2{fill:#fbbf24}.dot3{fill:#4ade80}"
           "@media(prefers-color-scheme:light){.window{fill:#fff}.titlebar{fill:#f3f4f6}"
           ".text{fill:#24262b}.brand{fill:#315f9c}.muted{fill:#596273}.high{fill:#b42318}"
           ".medium{fill:#9a6700}.low{fill:#5b6472}.removed{fill:#b42318}.added{fill:#137333}}")
    if not color:
        css += ".high,.medium,.low,.removed,.added,.dot1,.dot2,.dot3,.brand{fill:#9ca3af}"
    body = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title">',
        "<title id=\"title\">ReadFirst terminal report</title>",
        f"<style>{css}</style>",
        '<rect class="window" width="100%" height="100%" rx="12"/>',
        '<path class="titlebar" d="M12 0h' + str(width - 24) + 'a12 12 0 0 1 12 12v30H0V12A12 12 0 0 1 12 0"/>',
        '<circle class="dot1" cx="22" cy="21" r="5"/>',
        '<circle class="dot2" cx="42" cy="21" r="5"/>',
        '<circle class="dot3" cx="62" cy="21" r="5"/>',
        '<g font-family="Consolas, Menlo, monospace" font-size="13">',
    ]
    for index, line in enumerate(lines):
        x, y = 24, 58 + index * line_height
        match = re.match(r"(\s*\d+\. )\[(HIGH|MEDIUM|LOW)\]\s+(.*)", line)
        if match:
            prefix, level, path = match.groups()
            body.append(f'<text class="text" x="{x}" y="{y}">{html.escape(prefix)}</text>')
            body.append(f'<text class="{level.lower()}" x="{x + len(prefix) * 8}" y="{y}">'
                        f'[{level}]</text>')
            path_x = x + (len(prefix) + 9) * 8
            body.append(f'<text class="muted" x="{path_x}" y="{y}">{html.escape(path)}</text>')
            continue
        shade = "text"
        if color and line.startswith("      -"):
            shade = "removed"
        elif color and line.startswith("      +"):
            shade = "added"
        elif line.startswith("ReadFirst") or line.startswith("End of ReadFirst"):
            shade = "brand"
        body.append(f'<text class="{shade}" x="{x}" y="{y}">{html.escape(line)}</text>')
    body.extend(["</g>", "</svg>"])
    return "\n".join(body)


def git(*args):
    proc = subprocess.run(["git", "-c", "core.quotepath=false", *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    if proc.returncode not in (0, 1) or (proc.returncode == 1 and "--no-index" not in args):
        raise RuntimeError(proc.stderr.strip() or "git failed")
    return proc.stdout


def github_escape(value, property_value=False):
    escaped = value.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")
    if property_value:
        escaped = escaped.replace(":", "%3A").replace(",", "%2C")
    return escaped


def render_github(result):
    lines = []
    for item in result["items"]:
        level = level_of(item["score"])
        command = "error" if level == "HIGH" else "warning"
        path = item["path"].replace("\\", "/")
        properties = [f"file={github_escape(path, True)}",
                      f"title={github_escape('ReadFirst ' + level, True)}"]
        if item["line"] > 0:
            properties.insert(1, f"line={item['line']}")
        message = f"[{level}] " + "; ".join(item["reasons"])
        lines.append(f"::{command} {','.join(properties)}::{github_escape(message)}")
    lines.extend(f"::notice::{github_escape(notice)}" for notice in result.get("analyzer_notices", []))
    return "\n".join(lines) + ("\n" if lines else "")


def sarif_rule_id(reason):
    label = reason.split(" (", 1)[0].lower()
    return re.sub(r"[^a-z0-9]+", "-", label).strip("-") or "readfirst-finding"


def render_sarif(result):
    rules, seen, findings = [], set(), []
    levels = {"HIGH": "error", "MEDIUM": "warning", "LOW": "note"}
    for item in result["items"]:
        for reason in item["reasons"]:
            rule_id = sarif_rule_id(reason)
            if rule_id not in seen:
                seen.add(rule_id)
                rules.append({"id": rule_id, "name": reason,
                              "shortDescription": {"text": reason.split(" (", 1)[0]}})
            location = {"physicalLocation": {
                "artifactLocation": {"uri": item["path"].replace("\\", "/")},
            }}
            if item["line"] > 0:
                location["physicalLocation"]["region"] = {"startLine": item["line"]}
            findings.append({"ruleId": rule_id, "level": levels[level_of(item["score"])],
                             "message": {"text": reason}, "locations": [location],
                             "properties": {"score": item["score"]}})
    return {"$schema": "https://json.schemastore.org/sarif-2.1.0.json", "version": "2.1.0",
            "runs": [{"tool": {"driver": {"name": "ReadFirst", "version": __version__, "rules": rules}},
                      "results": findings}]}


def collect_diff(base):
    """Diff of the working tree (including new untracked files) against base."""
    root = git("rev-parse", "--show-toplevel").strip()
    os.chdir(root)
    opts = ["--no-color", "--no-ext-diff", "--no-textconv", "--src-prefix=a/", "--dst-prefix=b/"]
    ref = git("merge-base", "--", base, "HEAD").strip() if base != "HEAD" else "HEAD"
    parts = [git("diff", *opts, ref, "--")]
    for name in git("ls-files", "--others", "--exclude-standard", "-z").split("\0"):
        if name:
            parts.append(git("diff", *opts, "--no-index", "--", os.devnull, name))
    return "".join(parts)


STARTER_CONFIG = """{
  "_comment": "ReadFirst config: use glob patterns for ignored paths, regular expressions for sensitive paths, and exact rule labels for weight overrides.",
  "ignore_paths": [],
  "sensitive_paths": [],
  "rule_weights": {}
}
"""


def init_command(argv):
    parser = argparse.ArgumentParser(prog="readfirst init", description="Create a starter .readfirst.json.")
    parser.parse_args(argv)
    path = os.path.abspath(".readfirst.json")
    try:
        with open(path, "x", encoding="utf-8") as config_file:
            config_file.write(STARTER_CONFIG)
    except FileExistsError:
        print("readfirst: .readfirst.json already exists; it was not changed.", file=sys.stderr)
        return 1
    except OSError as err:
        print(f"readfirst: cannot create .readfirst.json: {err}; check directory permissions.", file=sys.stderr)
        return 2
    print("Created .readfirst.json.")
    return 0


def doctor_command(argv):
    parser = argparse.ArgumentParser(prog="readfirst doctor", description="Check the local ReadFirst setup.")
    parser.parse_args(argv)
    if sys.version_info >= (3, 8):
        print(f"OK Python {sys.version_info.major}.{sys.version_info.minor} (CI tests 3.9-3.13).")
    else:
        message = "Python is older than the supported minimum; install Python 3.8 or newer."
        print("WARN " + message)

    git_path = shutil.which("git")
    if git_path:
        print("OK Git is available.")
    else:
        message = "Git was not found on PATH; install Git to analyze repository changes."
        print("WARN " + message)

    root = os.getcwd()
    if git_path:
        try:
            root = git("rev-parse", "--show-toplevel").strip()
        except RuntimeError:
            pass
    config_path = os.path.join(root, ".readfirst.json")
    if not os.path.exists(config_path):
        message = "No .readfirst.json found; ReadFirst defaults will be used."
        print("WARN " + message)
    else:
        try:
            load_config(config_path, required=True)
            print("OK .readfirst.json is valid.")
        except (OSError, ValueError) as err:
            message = f".readfirst.json is invalid: {err}; fix it or move it out of the repository."
            print("WARN " + message)
    return 0


def is_large_diff(text):
    return len(text) >= LARGE_DIFF_CHARS or text.count("\n@@ ") >= LARGE_DIFF_HUNKS


def main(argv=None):
    if argv is None:
        argv = sys.argv[1:]
    if argv and argv[0] == "init":
        return init_command(argv[1:])
    if argv and argv[0] == "doctor":
        return doctor_command(argv[1:])

    examples = ("Examples:\n"
                "  readfirst --base origin/main\n"
                "  readfirst --claims summary.txt --base origin/main\n"
                "  readfirst --patch change.diff --json")
    ap = argparse.ArgumentParser(
        prog="readfirst",
        description="Ranks which parts of a code change to review first and checks its summary.",
        epilog=examples,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    inputs = ap.add_argument_group("Diff input")
    inputs.add_argument("--base", default="HEAD", help="compare against this branch or commit")
    inputs.add_argument("--patch", help="read a diff file instead of asking git ('-' for stdin)")
    inputs.add_argument("--claims", metavar="FILE", help="summary file or '-' (with --base, commit messages are checked)")
    analysis = ap.add_argument_group("Analysis")
    analysis.add_argument("--coverage", help="coverage.py JSON, LCOV or Cobertura XML report")
    analysis.add_argument("--config", metavar="FILE", help="config JSON (default: repo-root .readfirst.json if present)")
    analysis.add_argument("--analyzers", type=parse_analyzers, default="none", metavar="none|auto|TOOLS",
                          help="optional local analyzers (default: none)")
    analysis.add_argument("--history", action="store_true", help="include local co-change and fix-history signals")
    analysis.add_argument("--verify-tests", metavar="COMMAND",
                          help="experimental: run this project test command on temporary repository copies")
    analysis.add_argument("--verify-timeout", type=int, default=300,
                          help="timeout in seconds for each test run (default: 300)")
    reports = ap.add_argument_group("Reports")
    reports.add_argument("--markdown", action="store_true", help="output Markdown")
    reports.add_argument("--json", action="store_true", help="output JSON")
    reports.add_argument("--format", choices=["text", "github"], default="text",
                         help="primary output format (default: text)")
    reports.add_argument("--html", metavar="FILE", help="also write a standalone HTML report to FILE")
    reports.add_argument("--svg", metavar="FILE", help="also write a standalone terminal-style SVG report to FILE")
    reports.add_argument("--sarif", metavar="FILE", help="write a SARIF 2.1.0 report to FILE")
    reports.add_argument("--color", choices=["auto", "always", "never"], default="auto",
                         help="color output mode (default: auto; NO_COLOR disables auto color)")
    reports.add_argument("--fail-on", choices=["high", "medium"],
                         help="exit 1 if anything at this level or above is flagged")
    reports.add_argument("--top", type=int, default=15, help="how many items to show")
    ap.add_argument("--version", action="version", version=__version__)
    args = ap.parse_args(argv)
    if args.verify_timeout <= 0:
        ap.error("--verify-timeout must be a positive number")
    if args.format == "github" and (args.json or args.markdown):
        ap.error("--format github cannot be combined with --json or --markdown")
    try:
        root = os.getcwd()
        try:
            root = git("rev-parse", "--show-toplevel").strip()
        except FileNotFoundError:
            if not args.patch:
                print("readfirst: Git is not installed; install Git or use --patch FILE to analyze a diff.",
                      file=sys.stderr)
                return 2
        except RuntimeError:
            if not args.patch:
                print("readfirst: not in a Git repository; run inside one or use --patch FILE.",
                      file=sys.stderr)
                return 2

        config_path = os.path.abspath(args.config) if args.config else os.path.join(root, ".readfirst.json")
        try:
            config = load_config(config_path, required=bool(args.config))
        except FileNotFoundError:
            print(f"readfirst: config file '{config_path}' was not found; check --config or omit it to use defaults.",
                  file=sys.stderr)
            return 2
        except ValueError as err:
            if "config file not found" in str(err):
                print(f"readfirst: config file '{config_path}' was not found; check --config or omit it to use defaults.",
                      file=sys.stderr)
            else:
                print(f"readfirst: invalid config '{config_path}': {err}; fix its JSON and values.",
                      file=sys.stderr)
            return 2

        coverage = None
        if args.coverage:
            try:
                coverage = load_coverage(os.path.abspath(args.coverage))
            except OSError as err:
                print(f"readfirst: cannot read coverage file '{args.coverage}'; check the path and permissions.",
                      file=sys.stderr)
                return 2
        if args.patch == "-":
            text = sys.stdin.read()
        elif args.patch:
            try:
                with open(args.patch, encoding="utf-8", errors="replace") as fh:
                    text = fh.read()
            except OSError:
                print(f"readfirst: cannot read patch file '{args.patch}'; check the path and permissions.",
                      file=sys.stderr)
                return 2
        else:
            try:
                text = collect_diff(args.base)
            except RuntimeError:
                print(f"readfirst: cannot compare with base '{args.base}'; fetch it or choose a valid branch or commit.",
                      file=sys.stderr)
                return 2
        claims = None
        if args.claims == "-" and args.patch != "-":
            claims = sys.stdin.read()
        elif args.claims and args.claims != "-":
            try:
                with open(args.claims, encoding="utf-8", errors="replace") as fh:
                    claims = fh.read()
            except OSError:
                print(f"readfirst: cannot read summary file '{args.claims}'; check the path and permissions.",
                      file=sys.stderr)
                return 2
        elif not args.claims and not args.patch and args.base != "HEAD":
            claims = git("log", "--format=%B", f"{args.base}..HEAD", "--")
    except (OSError, RuntimeError, ValueError, KeyError, ET.ParseError) as err:
        print(f"readfirst: {err}", file=sys.stderr)
        return 2
    if is_large_diff(text):
        print("readfirst: large diff detected; analysis may take a moment.", file=sys.stderr)
    if not text.strip():
        print("No changes found.")
        return 0
    result = analyze(text, coverage, claims, config)
    if args.analyzers != "none":
        try:
            run_analyzers(result, text, root, args.analyzers, config)
        except (OSError, RuntimeError, ValueError) as err:
            print(f"readfirst: {err}", file=sys.stderr)
            return 2
    if args.history:
        try:
            apply_history(result, text, root, config=config)
        except (OSError, RuntimeError, ValueError) as err:
            print(f"readfirst: {err}", file=sys.stderr)
            return 2
    if args.verify_tests is not None:
        try:
            verify_tests(result, text, root, args.verify_tests, args.verify_timeout)
        except (OSError, RuntimeError, ValueError) as err:
            print(f"readfirst: {err}", file=sys.stderr)
            return 2
    try:
        report_color = (args.color == "always" or
                        (args.color == "auto" and "NO_COLOR" not in os.environ))
        if args.html:
            with open(args.html, "w", encoding="utf-8") as fh:
                fh.write(render_html(result, coverage is not None, report_color))
        if args.svg:
            with open(args.svg, "w", encoding="utf-8") as fh:
                fh.write(render_svg(result, args.top, coverage is not None, report_color))
        if args.sarif:
            with open(args.sarif, "w", encoding="utf-8") as fh:
                json.dump(render_sarif(result), fh, indent=2)
                fh.write("\n")
    except OSError as err:
        print(f"readfirst: {err}", file=sys.stderr)
        return 2
    if args.json:
        payload = {"summary": summary_line(result), **result}
        payload["header"] = report_header(result["items"], len(result["items"]))
        if result["claims_checked"]:
            payload["not_mentioned_in_summary"] = unmentioned_items(result)
        print(json.dumps(payload, indent=2))
    elif args.format == "github":
        print(render_github(result), end="")
    else:
        color = (args.color == "always" or
                 (args.color == "auto" and sys.stdout.isatty() and "NO_COLOR" not in os.environ))
        color = color and not args.markdown
        if color:
            color = enable_windows_vt(sys.stdout)
        print(render(result, args.markdown, args.top, coverage is not None, color,
                     terminal_width(sys.stdout) if not args.markdown else None), end="")
    if args.fail_on:
        floor = 40 if args.fail_on == "high" else 20
        if any(i["score"] >= floor for i in result["items"]):
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
