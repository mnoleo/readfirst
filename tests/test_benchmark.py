import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "benchmark"))
import szz


class SzzArgumentsTests(unittest.TestCase):
    def test_default_extension_preserves_python_benchmark(self):
        args = szz.parse_args(["repo"])
        self.assertEqual(args.extensions, ["py"])

    def test_extension_set_accepts_javascript_and_typescript(self):
        args = szz.parse_args(["repo", "--extensions", ".js", ".jsx", ".ts", ".tsx"])
        self.assertEqual(set(args.extensions), {"js", "jsx", "ts", "tsx"})

    def test_commit_window_filters_recent_non_merge_fixes(self):
        from unittest.mock import patch

        log = ("a1\x1fp1\x1fFix recent behavior\n"
               "b2\x1fp1\x1fAdd a fixable option\n"
               "c3\x1fp1 p2\x1fFix merge commit\n"
               "d4\x1fp1\x1fUpdate documentation\n")
        with patch.object(szz, "git", return_value=log) as git:
            fixes = szz.fix_commits("repo", 500)

        self.assertEqual(fixes, ["a1", "b2"])
        git.assert_called_once_with("repo", "log", "-n500", "--format=%H%x1f%P%x1f%s")

    def test_invalid_repository_is_reported_instead_of_empty_results(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaisesRegex(SystemExit, "not a readable Git repository"):
                szz.main([root])


if __name__ == "__main__":
    unittest.main()
