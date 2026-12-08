#!/usr/bin/env python3
"""ReadFirst: show which parts of a code change to review first."""
import argparse
import html
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import xml.etree.ElementTree as ET

__version__ = "0.5.0"

HUNK_RE = re.compile(r"^@@ -\d+(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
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
     r"(?i)(api[_-]?key|secret|password|token)\w*\s*[:=]\s*['\"][^'\"\s]{8,}['\"]|AKIA[0-9A-Z]{16}|BEGIN [A-Z ]*PRIVATE KEY", None),
    (35, "destructive database statement", None,
     r"(?i)\b(DROP\s+(TABLE|COLUMN|DATABASE)|TRUNCATE\s+TABLE|DELETE\s+FROM\s+\w+\s*;)", None),
    (30, "security check switched off", None,
     r"verify\s*=\s*False|rejectUnauthorized\s*:\s*false|InsecureSkipVerify\s*:\s*true|csrf_exempt", None),
    (25, "runs shell commands or dynamic code", None,
     r"(?<![\w.])(eval|exec)\s*\(|shell\s*=\s*True|os\.system\(|child_process|dangerouslySetInnerHTML", None),
    (25, "error silently ignored", None,
     r"^\s*except[^:]*:\s*pass\b|catch\s*(\([^)]*\))?\s*\{\s*\}", None),
    (25, "login, permission or payment code",
     r"(?i)(^|[/_.-])(auth\w*|login|session|permissions?|passwords?|payments?|billing|crypto)([/_.-]|$)", None, None),
    (20, "database migration", r"(^|/)migrations?/", None, None),
    (20, "CI or deployment setup", r"(^|/)\.github/workflows/|(^|/)Dockerfile$|\.tf$|docker-compose[^/]*\.ya?ml$", None, None),
    (20, "permission or access check removed", None, None,
     r"(?i)\b(is_admin|has_permission|authorize|require_auth|login_required|verify_token|check_access)\w*"),
]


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


def score_hunk(path, hunk, coverage):
    added = [t for _, t in hunk["added"]]
    reasons = []
    is_test = bool(TEST_RE.search(path))
    if DOC_RE.search(path) and not MANIFEST_RE.search(path):
        return 0, []
    if is_test:
        lost = sum(bool(ASSERT_RE.search(t)) for t in hunk["removed"])
        gained = sum(bool(ASSERT_RE.search(t)) for t in added)
        if lost > gained:
            reasons.append((45, f"test checks removed ({lost} removed, {gained} added)"))
        elif lost:
            reasons.append((20, "existing test checks rewritten"))
        if any(SKIP_RE.search(t) for t in added):
            reasons.append((45, "test skipped or narrowed"))
    else:
        for points, why, path_re, add_re, del_re in RULES:
            if ((path_re and re.search(path_re, path))
                    or (add_re and any(re.search(add_re, t) for t in added))
                    or (del_re and any(re.search(del_re, t) for t in hunk["removed"])
                        and not any(re.search(del_re, t) for t in added))):
                reasons.append((points, why))
        if MANIFEST_RE.search(path) and added:
            reasons.append((20, "dependency or package settings changed"))
        if coverage is not None and CODE_RE.search(path):
            data = match_coverage(coverage, path)
            if data is None:
                if added:
                    reasons.append((15, "file is not in the coverage report"))
            else:
                missed = [n for n, _ in hunk["added"] if n in data[1]]
                measured = [n for n, _ in hunk["added"] if n in data[0] or n in data[1]]
                if missed:
                    share = len(missed) / len(measured)
                    reasons.append((20 + round(20 * share),
                                    f"tests never ran {len(missed)} of {len(measured)} new measured lines"))
    score = sum(p for p, _ in reasons)
    return score, [why for _, why in sorted(reasons, key=lambda r: -r[0])]


LOGIC_RE = re.compile(r"^\s*(if|elif|else|for|while|try|except|catch|switch|case|return|raise|throw|def|function|class)\b|&&|\|\||\bnot\b")


def size_signal(hunk):
    """Bigger, logic-heavy changes break more often. Weights were tuned on one project and
    checked on two others (see benchmark/)."""
    size = len(hunk["added"]) + len(hunk["removed"])
    logic = sum(bool(LOGIC_RE.search(t)) for _, t in hunk["added"])
    return 0.5 * min(size, 80) + min(logic, 10), size



def check_claims(claims, files, items, evidence=None):
    """Compare what the author said they did with what the diff did. Returns a list of findings."""
    text = claims.lower()
    findings = []
    real = [f for f in files if not NOISE_RE.search(f["path"])]
    paths = [f["path"] for f in real]
    changed_tests = [p for p in paths if TEST_RE.search(p)]
    changed_code = [p for p in paths if CODE_RE.search(p) and not TEST_RE.search(p)]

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


def analyze(diff_text, coverage=None, claims=None):
    items, folded, quiet, claim_evidence = [], [], 0, []
    for f in parse_diff(diff_text):
        path = f["path"]
        if NOISE_RE.search(path):
            folded.append(path)
            continue
        if f["deleted"] and TEST_RE.search(path):
            changed = [line for h in f["hunks"] for line in h["changed"]]
            changed_lines = sum(len(h["added"]) + len(h["removed"]) for h in f["hunks"])
            items.append({"path": path, "line": 0, "score": 60, "rank": 60,
                          "reasons": ["whole test file deleted"], "preview": preview_lines(changed),
                          "changed_lines": changed_lines})
            continue
        if f["binary"] or not f["hunks"]:
            items.append({"path": path, "line": 0, "score": 5, "rank": 5,
                          "reasons": ["binary, rename or permission change: open it by hand"],
                          "preview": [], "changed_lines": 0})
            continue
        for h in f["hunks"]:
            score, reasons = score_hunk(path, h, coverage)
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
    findings = check_claims(claims, parse_diff(diff_text), items, claim_evidence) if claims and claims.strip() else []
    return {"items": items, "folded": folded, "unflagged_hunks": quiet, "claim_findings": findings,
            "claim_evidence": claim_evidence, "claims_checked": bool(claims and claims.strip())}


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


def render_html(result, has_coverage=False):
    css = ("body{font:15px/1.5 system-ui,sans-serif;max-width:820px;margin:32px auto;padding:0 16px;"
           "background:#fff;color:#1a1a1a;color-scheme:light dark}"
           ".summary{font-size:18px;font-weight:650;padding:12px 16px;background:#f2f4f8;"
           "border-left:4px solid #526b9a;border-radius:6px}"
           ".c{border:1px solid #dcdce0;border-radius:10px;padding:12px 16px;margin:10px 0}"
           ".t{font:600 12px monospace;padding:2px 8px;border-radius:99px;margin-right:8px}"
           ".HIGH{background:#ffe5e5;color:#8f1010}.MEDIUM{background:#fff0d6;color:#754300}"
           ".LOW{background:#e8e8f0;color:#36364c}code{font-size:14px}"
           ".preview{font:13px/1.45 ui-monospace,SFMono-Regular,Consolas,monospace;white-space:pre-wrap;"
           "overflow-wrap:anywhere;background:#f4f4f6;border-radius:6px;padding:10px 12px;margin:10px 0 0}"
           "ul{margin:6px 0 0 18px;padding:0}small{opacity:.7}"
           "@media(prefers-color-scheme:dark){body{background:#15161a;color:#e8e8ea}"
           ".c{border-color:#33353d}.summary{background:#242936;border-color:#94aee5}"
           ".HIGH{background:#512525;color:#ffb4b4}.MEDIUM{background:#493514;color:#ffd18a}"
           ".LOW{background:#30303e;color:#d0d0e8}.preview{background:#23242a;color:#e8e8ea}}")
    items = result["items"]
    body = ["<!doctype html><meta charset=utf-8><meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>ReadFirst report</title><style>" + css + "</style>"
            f"<p class=summary>{html.escape(summary_line(result))}</p>"
            "<h1>ReadFirst</h1>"
            f"<p class=summary>{html.escape(report_header(items, len(items)))}</p>"]
    if not items:
        body.append("<p>No rules matched. This does not mean the change is safe.</p>")
    for n, it in enumerate(items, 1):
        lv = level_of(it["score"])
        where = it["path"] + (f":{it['line']}" if it["line"] else "")
        lis = "".join(f"<li>{html.escape(r)}</li>" for r in it["reasons"])
        preview = "\n".join(it["preview"]) or "No textual preview available."
        body.append(f"<div class=c><span class='t {lv}'>{lv}</span><code>{n}. {html.escape(where)}</code>"
                    f"<ul>{lis}</ul><pre class=preview>{html.escape(preview)}</pre></div>")
    foot = [f"{result['unflagged_hunks']} other hunks matched no rule."]
    if result["folded"]:
        foot.append("Folded: " + ", ".join(result["folded"]))
    if not has_coverage:
        foot.append("No coverage report given, so untested code was not checked.")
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
    body.append("<p><small>" + html.escape(" ".join(foot)) + "</small></p>")
    return "".join(body)


def render(result, markdown=False, top=15, has_coverage=False, color=False, width=None):
    items = result["items"]
    out = [summary_line(result), "", "# ReadFirst report" if markdown else "ReadFirst",
           "-" * min(width or 40, 40), report_header(items, top), ""]
    if not items:
        out.append("No rules matched. This does NOT mean the change is safe.")
    for n, item in enumerate(items[:top], 1):
        where = item["path"] + (f":{item['line']}" if item["line"] else "")
        level = level_of(item["score"])
        where = f"`{where}`" if markdown else (f"{DIM}{where}{RESET}" if color else where)
        tag = f"{COLORS[level]}[{level}]{RESET}" if color else f"[{level}]"
        out.append(f"{n}. {tag} {where}")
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
    if not has_coverage:
        out.append("No coverage report given, so untested code was not checked (use --coverage).")
    out.extend(["", "End of ReadFirst report"])
    return "\n".join(fit_terminal(out, width)) + "\n"


def render_svg(result, top=15, has_coverage=False):
    """Render a standalone, terminal-style SVG report."""
    lines = render(result, top=top, has_coverage=has_coverage, width=120).splitlines()
    width_chars = min(120, max(80, max((len(line) for line in lines), default=80)))
    width, line_height = width_chars * 8 + 48, 22
    height = 64 + len(lines) * line_height
    palette = {"HIGH": "#f87171", "MEDIUM": "#fbbf24", "LOW": "#9ca3af"}
    body = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
        f'viewBox="0 0 {width} {height}" role="img" aria-labelledby="title">',
        "<title id=\"title\">ReadFirst terminal report</title>",
        '<rect width="100%" height="100%" rx="12" fill="#111318"/>',
        '<path d="M12 0h' + str(width - 24) + 'a12 12 0 0 1 12 12v30H0V12A12 12 0 0 1 12 0" fill="#252830"/>',
        '<circle cx="22" cy="21" r="5" fill="#f87171"/>',
        '<circle cx="42" cy="21" r="5" fill="#fbbf24"/>',
        '<circle cx="62" cy="21" r="5" fill="#4ade80"/>',
        '<g font-family="Consolas, Menlo, monospace" font-size="13">',
    ]
    for index, line in enumerate(lines):
        x, y = 24, 58 + index * line_height
        match = re.match(r"(\d+\. )\[(HIGH|MEDIUM|LOW)\] (.*)", line)
        if match:
            prefix, level, path = match.groups()
            body.append(f'<text x="{x}" y="{y}" fill="#e5e7eb">{html.escape(prefix)}</text>')
            body.append(f'<text x="{x + len(prefix) * 8}" y="{y}" fill="{palette[level]}">'
                        f'[{level}]</text>')
            path_x = x + (len(prefix) + len(level) + 3) * 8
            body.append(f'<text x="{path_x}" y="{y}" fill="#8b93a1">{html.escape(path)}</text>')
            continue
        shade = "#e5e7eb"
        if line.startswith("      -"):
            shade = "#f87171"
        elif line.startswith("      +"):
            shade = "#4ade80"
        elif line.startswith("ReadFirst") or line.startswith("End of ReadFirst"):
            shade = "#93c5fd"
        body.append(f'<text x="{x}" y="{y}" fill="{shade}">{html.escape(line)}</text>')
    body.extend(["</g>", "</svg>"])
    return "\n".join(body)


def git(*args):
    proc = subprocess.run(["git", "-c", "core.quotepath=false", *args], capture_output=True,
                          text=True, encoding="utf-8", errors="replace")
    if proc.returncode not in (0, 1) or (proc.returncode == 1 and "--no-index" not in args):
        raise RuntimeError(proc.stderr.strip() or "git failed")
    return proc.stdout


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


def main(argv=None):
    ap = argparse.ArgumentParser(prog="readfirst", description=__doc__)
    ap.add_argument("--base", default="HEAD", help="compare against this branch or commit")
    ap.add_argument("--patch", help="read a diff file instead of asking git ('-' for stdin)")
    ap.add_argument("--coverage", help="coverage.py JSON, LCOV or Cobertura XML report")
    ap.add_argument("--markdown", action="store_true", help="output Markdown")
    ap.add_argument("--json", action="store_true", help="output JSON")
    ap.add_argument("--claims", metavar="FILE", help="the author's or agent's summary of the change (file or '-'); "
                    "checked against the diff. With --base, commit messages are used automatically")
    ap.add_argument("--html", metavar="FILE", help="also write a standalone HTML report to FILE")
    ap.add_argument("--svg", metavar="FILE", help="also write a standalone terminal-style SVG report to FILE")
    ap.add_argument("--color", choices=["auto", "always", "never"], default="auto",
                    help="color output mode (default: auto; NO_COLOR disables auto color)")
    ap.add_argument("--fail-on", choices=["high", "medium"], help="exit 1 if anything at this level or above is flagged")
    ap.add_argument("--top", type=int, default=15, help="how many items to show")
    ap.add_argument("--version", action="version", version=__version__)
    args = ap.parse_args(argv)
    try:
        coverage = None
        if args.coverage:
            coverage = load_coverage(os.path.abspath(args.coverage))
        if args.patch == "-":
            text = sys.stdin.read()
        elif args.patch:
            with open(args.patch, encoding="utf-8", errors="replace") as fh:
                text = fh.read()
        else:
            text = collect_diff(args.base)
        claims = None
        if args.claims == "-" and args.patch != "-":
            claims = sys.stdin.read()
        elif args.claims and args.claims != "-":
            with open(args.claims, encoding="utf-8", errors="replace") as fh:
                claims = fh.read()
        elif not args.claims and not args.patch and args.base != "HEAD":
            claims = git("log", "--format=%B", f"{args.base}..HEAD", "--")
    except (OSError, RuntimeError, ValueError, KeyError, ET.ParseError) as err:
        print(f"readfirst: {err}", file=sys.stderr)
        return 2
    if not text.strip():
        print("No changes found.")
        return 0
    result = analyze(text, coverage, claims)
    try:
        if args.html:
            with open(args.html, "w", encoding="utf-8") as fh:
                fh.write(render_html(result, coverage is not None))
        if args.svg:
            with open(args.svg, "w", encoding="utf-8") as fh:
                fh.write(render_svg(result, args.top, coverage is not None))
    except OSError as err:
        print(f"readfirst: {err}", file=sys.stderr)
        return 2
    if args.json:
        payload = {"summary": summary_line(result), **result}
        payload["header"] = report_header(result["items"], len(result["items"]))
        if result["claims_checked"]:
            payload["not_mentioned_in_summary"] = unmentioned_items(result)
        print(json.dumps(payload, indent=2))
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
