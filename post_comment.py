#!/usr/bin/env python3
"""Create or update ReadFirst's sticky pull request comment with the gh CLI."""
import argparse
import json
import subprocess


COMMENT_MARKER = "<!-- readfirst-report -->"


def upsert_comment(repository, pull_request, markdown, run=subprocess.run):
    endpoint = f"repos/{repository}/issues/{pull_request}/comments"
    listed = run(["gh", "api", "--paginate", "--slurp", endpoint],
                 capture_output=True, text=True, encoding="utf-8", errors="replace")
    if listed.returncode:
        raise RuntimeError(listed.stderr.strip() or "gh could not list pull request comments")
    try:
        pages = json.loads(listed.stdout or "[]")
    except json.JSONDecodeError as err:
        raise RuntimeError(f"gh returned invalid comment JSON: {err}") from err
    comments = [comment for page in pages for comment in page] if pages else []
    existing = [comment for comment in comments
                if COMMENT_MARKER in comment.get("body", "") and isinstance(comment.get("id"), int)]
    body = COMMENT_MARKER + "\n" + markdown
    payload = json.dumps({"body": body})
    if existing:
        comment_id = existing[-1]["id"]
        method, target = "PATCH", f"repos/{repository}/issues/comments/{comment_id}"
    else:
        method, target = "POST", endpoint
    response = run(["gh", "api", "--method", method, target, "--input", "-"],
                   input=payload, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if response.returncode:
        raise RuntimeError(response.stderr.strip() or f"gh could not {method.lower()} the pull request comment")
    return method


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repository", required=True)
    parser.add_argument("--pull-request", required=True, type=int)
    parser.add_argument("--body-file", required=True)
    args = parser.parse_args(argv)
    try:
        with open(args.body_file, encoding="utf-8") as report:
            upsert_comment(args.repository, args.pull_request, report.read())
    except (OSError, RuntimeError, ValueError) as err:
        parser.exit(2, f"readfirst comment: {err}\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
