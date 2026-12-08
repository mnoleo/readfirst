import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import post_comment


class StickyCommentTests(unittest.TestCase):
    def test_existing_marker_comment_is_updated(self):
        calls = []

        def run(args, **kwargs):
            calls.append((args, kwargs))
            if "--paginate" in args:
                pages = [[{"id": 17, "body": "old\n<!-- readfirst-report -->"}]]
                return subprocess.CompletedProcess(args, 0, json.dumps(pages), "")
            return subprocess.CompletedProcess(args, 0, "{}", "")

        method = post_comment.upsert_comment("owner/repo", 12, "# Report\n", run)
        self.assertEqual(method, "PATCH")
        self.assertIn("repos/owner/repo/issues/comments/17", calls[1][0])
        body = json.loads(calls[1][1]["input"])["body"]
        self.assertEqual(body, "<!-- readfirst-report -->\n# Report\n")

    def test_comment_is_created_when_marker_is_absent(self):
        calls = []

        def run(args, **kwargs):
            calls.append((args, kwargs))
            if "--paginate" in args:
                return subprocess.CompletedProcess(args, 0, "[[]]", "")
            return subprocess.CompletedProcess(args, 0, "{}", "")

        method = post_comment.upsert_comment("owner/repo", 12, "Report", run)
        self.assertEqual(method, "POST")
        self.assertIn("repos/owner/repo/issues/12/comments", calls[1][0])

    def test_comment_listing_errors_are_reported(self):
        def run(args, **kwargs):
            return subprocess.CompletedProcess(args, 1, "", "permission denied")

        with self.assertRaisesRegex(RuntimeError, "permission denied"):
            post_comment.upsert_comment("owner/repo", 12, "Report", run)


if __name__ == "__main__":
    unittest.main()
