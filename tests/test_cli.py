import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import readfirst as rf


class FirstRunTests(unittest.TestCase):
    def test_help_has_three_examples_and_grouped_flags(self):
        output = io.StringIO()
        with contextlib.redirect_stdout(output), self.assertRaises(SystemExit) as raised:
            rf.main(["--help"])

        self.assertEqual(raised.exception.code, 0)
        help_text = output.getvalue()
        self.assertIn("Diff input:", help_text)
        self.assertIn("Analysis:", help_text)
        self.assertIn("Reports:", help_text)
        self.assertEqual(help_text.count("  readfirst "), 3)

    def test_init_creates_comment_key_config_and_never_overwrites(self):
        previous = os.getcwd()
        with tempfile.TemporaryDirectory() as directory:
            os.chdir(directory)
            try:
                with contextlib.redirect_stdout(io.StringIO()):
                    self.assertEqual(rf.main(["init"]), 0)
                config_path = os.path.join(directory, ".readfirst.json")
                with open(config_path, encoding="utf-8") as config_file:
                    contents = config_file.read()
                self.assertIn('"_comment"', contents)
                self.assertEqual(rf.load_config(config_path, required=True), rf.empty_config())

                errors = io.StringIO()
                with contextlib.redirect_stderr(errors):
                    self.assertEqual(rf.main(["init"]), 1)
                with open(config_path, encoding="utf-8") as config_file:
                    self.assertEqual(config_file.read(), contents)
                self.assertIn("already exists", errors.getvalue())
            finally:
                os.chdir(previous)

    def test_doctor_reports_python_git_and_config_status(self):
        previous = os.getcwd()
        with tempfile.TemporaryDirectory() as directory:
            os.chdir(directory)
            try:
                output = io.StringIO()
                with patch.object(rf.shutil, "which", return_value=None), \
                        contextlib.redirect_stdout(output):
                    self.assertEqual(rf.main(["doctor"]), 0)
                report = output.getvalue()
                self.assertIn("WARN Git was not found", report)
                self.assertIn("WARN No .readfirst.json found", report)
                expected_python = f"OK Python {sys.version_info.major}.{sys.version_info.minor} (CI tests 3.9-3.13)."
                self.assertIn(expected_python, report)

                with open(".readfirst.json", "w", encoding="utf-8") as config_file:
                    config_file.write(rf.STARTER_CONFIG)
                output = io.StringIO()
                with patch.object(rf.shutil, "which", return_value=None), \
                        contextlib.redirect_stdout(output):
                    self.assertEqual(rf.main(["doctor"]), 0)
                self.assertIn("OK .readfirst.json is valid.", output.getvalue())
            finally:
                os.chdir(previous)

    def test_common_errors_are_friendly_single_lines(self):
        cases = [
            (["--base", "origin/main"], "not in a Git repository"),
            (["--patch", "missing.diff"], "cannot read patch file"),
        ]
        for arguments, expected in cases:
            errors = io.StringIO()
            with self.subTest(arguments=arguments), patch.object(
                    rf, "git", side_effect=RuntimeError("fatal: not a git repository")), \
                    contextlib.redirect_stderr(errors):
                self.assertEqual(rf.main(arguments), 2)
            self.assertEqual(len(errors.getvalue().splitlines()), 1)
            self.assertIn(expected, errors.getvalue())
            self.assertNotIn("Traceback", errors.getvalue())

    def test_bad_base_missing_config_and_bad_config_are_actionable(self):
        with tempfile.TemporaryDirectory() as directory:
            errors = io.StringIO()
            with patch.object(rf, "git", return_value=directory), \
                    patch.object(rf, "collect_diff", side_effect=RuntimeError("fatal: bad revision")), \
                    contextlib.redirect_stderr(errors):
                self.assertEqual(rf.main(["--base", "missing-branch"]), 2)
            self.assertIn("fetch it or choose a valid branch or commit", errors.getvalue())

            patch_path = os.path.join(directory, "change.diff")
            config_path = os.path.join(directory, "bad.json")
            with open(patch_path, "w", encoding="utf-8") as patch_file:
                patch_file.write("diff --git a/a.py b/a.py\n")
            with open(config_path, "w", encoding="utf-8") as config_file:
                config_file.write('{"unknown": true}')

            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                self.assertEqual(rf.main(["--patch", patch_path, "--config",
                                          os.path.join(directory, "absent.json")]), 2)
            self.assertIn("was not found; check --config", errors.getvalue())

            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                self.assertEqual(rf.main(["--patch", patch_path, "--config", config_path]), 2)
            self.assertIn("invalid config", errors.getvalue())
            self.assertIn("fix its JSON and values", errors.getvalue())

    def test_large_diff_notice_is_one_stderr_line(self):
        with tempfile.TemporaryDirectory() as directory:
            patch_path = os.path.join(directory, "change.diff")
            with open(patch_path, "w", encoding="utf-8") as patch_file:
                patch_file.write("diff --git a/a.py b/a.py\n")
            output, errors = io.StringIO(), io.StringIO()
            with patch.object(rf, "LARGE_DIFF_CHARS", 1), \
                    contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                self.assertEqual(rf.main(["--patch", patch_path]), 0)
            self.assertEqual(errors.getvalue().count("\n"), 1)
            self.assertIn("large diff detected", errors.getvalue())
            self.assertIn("ReadFirst", output.getvalue())


if __name__ == "__main__":
    unittest.main()
