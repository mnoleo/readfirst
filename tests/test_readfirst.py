import os, sys, tempfile, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import readfirst as rf


def diff(path, removed=(), added=(), start=1):
    body = "".join(f"-{l}\n" for l in removed) + "".join(f"+{l}\n" for l in added)
    return (f"diff --git a/{path} b/{path}\n--- a/{path}\n+++ b/{path}\n"
            f"@@ -{start},{len(removed)} +{start},{len(added)} @@\n{body}")


def reasons(text, cov=None):
    return " | ".join(r for i in rf.analyze(text, cov)["items"] for r in i["reasons"])


class Tests(unittest.TestCase):
    def test_removed_assertion(self):
        self.assertIn("test checks removed", reasons(diff("tests/test_a.py", ["    assert x == 1"], ["    pass"])))

    def test_skip(self):
        self.assertIn("skipped", reasons(diff("a.test.js", added=["it.skip('x', f)"])))

    def test_javascript_and_typescript_test_filenames(self):
        for ext in (".js", ".jsx", ".ts", ".tsx"):
            with self.subTest(extension=ext):
                path = "src/test_widget" + ext
                removed = diff(path, ["expect(value).toBe(true)"], ["// expectation removed"])
                self.assertIn("test checks removed", reasons(removed))
                skipped = diff(path, added=["it.skip('works', fn)"])
                self.assertIn("skipped", reasons(skipped))

    def test_javascript_and_typescript_rules_and_package_manifest(self):
        for ext in (".js", ".jsx", ".ts", ".tsx"):
            with self.subTest(extension=ext):
                text = diff("src/widget" + ext, added=['API_KEY = "abcdefgh123456"'])
                self.assertIn("possible hard-coded secret", reasons(text))
        self.assertIn("dependency or package settings changed",
                      reasons(diff("package.json", added=['"dependencies": {"example": "1.0"}'])))

    def test_secret_and_tls(self):
        out = reasons(diff("app.py", added=['API_KEY = "abcd1234efgh"', "get(u, verify=False)"]))
        self.assertIn("secret", out)
        self.assertIn("switched off", out)

    def test_common_token_formats_flagged_as_secrets(self):
        samples = ["const t = 'ghp_" + "a" * 36 + "'",
                   "key: sk-proj-" + "b" * 24,
                   "url = '?key=AIza" + "c" * 35 + "'",
                   "SLACK = 'xoxb-1234567890-abcdef'",
                   "SUPA = 'sb_secret_" + "d" * 20 + "'"]
        for line in samples:
            with self.subTest(line=line[:12]):
                self.assertIn("possible hard-coded secret", reasons(diff("src/app.js", added=[line])))

    def test_plain_words_not_flagged_as_secrets(self):
        self.assertNotIn("secret", reasons(diff("src/app.js", added=["const task = 'ask-me-later-please-ok'"])))

    def test_empty_promise_catch_flagged(self):
        for line in ("load().catch(function(){});", "load().catch(() => {});",
                     "load().catch(e => { });", "load().catch(function (err) {})"):
            with self.subTest(line=line):
                self.assertIn("error silently ignored", reasons(diff("src/app.js", added=[line])))
        self.assertNotIn("error silently ignored",
                         reasons(diff("src/app.js", added=["load().catch(e => console.error(e));"])))

    def test_removed_permission_check(self):
        self.assertIn("check removed", reasons(diff("views.py", ["@login_required"], ["# open"])))

    def test_kept_permission_check_not_flagged(self):
        self.assertNotIn("check removed", reasons(diff("views.py", ["@login_required"], ["@login_required  # x"])))

    def test_noise_is_folded(self):
        r = rf.analyze(diff("package-lock.json", added=["x"]))
        self.assertEqual((r["items"], r["folded"]), ([], ["package-lock.json"]))

    def test_docs_not_flagged(self):
        self.assertEqual(reasons(diff("docs/auth.md", added=["eval(x)"])), "")

    def test_content_that_looks_like_headers(self):
        files = rf.parse_diff(diff("q.sql", ["-- old"], ["++ new", "DROP TABLE users;"]))
        self.assertEqual(len(files[0]["hunks"][0]["added"]), 2)
        self.assertEqual(files[0]["hunks"][0]["removed"], ["-- old"])

    def test_untested_lines_flagged(self):
        cov = {"b.py": (set(), {1, 2}), "a.py": ({1, 2}, set())}
        text = diff("a.py", added=["x = 1", "y = 2"]) + diff("b.py", added=["x = 1", "y = 2"])
        items = rf.analyze(text, cov)["items"]
        self.assertEqual([i["path"] for i in items], ["b.py"])
        self.assertIn("never ran 2 of 2", items[0]["reasons"][0])

    def test_coverage_formats_agree(self):
        samples = [
            '{"files":{"a.py":{"executed_lines":[1],"missing_lines":[2]}}}',
            "SF:a.py\nDA:1,3\nDA:2,0\nend_of_record\n",
            '<coverage><class filename="a.py"><lines><line number="1" hits="1"/><line number="2" hits="0"/></lines></class></coverage>',
        ]
        for text in samples:
            with tempfile.NamedTemporaryFile("w", delete=False) as fh:
                fh.write(text)
            self.assertEqual(rf.load_coverage(fh.name), {"a.py": ({1}, {2})})
            os.unlink(fh.name)


class OutputTests(unittest.TestCase):
    PATCH = ("diff --git a/auth.py b/auth.py\n--- a/auth.py\n+++ b/auth.py\n@@ -1,2 +1,1 @@\n"
             "-@login_required\n def view():\n")

    def test_html_and_fail_on(self):
        import tempfile, os, io, contextlib
        d = tempfile.mkdtemp()
        patch, out = os.path.join(d, "p.diff"), os.path.join(d, "r.html")
        with open(patch, "w", encoding="utf-8") as fh:
            fh.write(self.PATCH)
        with contextlib.redirect_stdout(io.StringIO()):
            code = rf.main(["--patch", patch, "--html", out, "--fail-on", "high"])
        self.assertEqual(code, 1)
        with open(out, encoding="utf-8") as fh:
            report = fh.read()
        self.assertIn("HIGH", report)
        self.assertIn("Read this first (about 1 minute; estimate)", report)
        self.assertIn("<pre class=preview><span class=removed>- @login_required</span></pre>", report)
        self.assertIn("@media(prefers-color-scheme:dark)", report)

    def test_text_markdown_and_json_previews_and_estimate(self):
        import json, io, contextlib
        patch_text = diff("auth.py", removed=["@login_required"],
                          added=["def view():", "    return True"])
        result = rf.analyze(patch_text)
        item = result["items"][0]
        self.assertEqual(item["preview"], ["- @login_required", "+ def view():", "+     return True"])
        self.assertEqual(item["changed_lines"], 3)

        text = rf.render(result)
        self.assertIn("Read this first (about 1 minute; estimate)", text)
        self.assertIn("      - @login_required", text)
        markdown = rf.render(result, markdown=True)
        self.assertIn("```diff\n   - @login_required\n   + def view():", markdown)

        with tempfile.TemporaryDirectory() as d:
            patch_path = os.path.join(d, "change.diff")
            with open(patch_path, "w", encoding="utf-8") as fh:
                fh.write(patch_text)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                rf.main(["--patch", patch_path, "--json"])
        payload = json.loads(output.getvalue())
        self.assertEqual(payload["header"], "Read this first (about 1 minute; estimate)")
        self.assertIn("high-risk item", payload["summary"])
        self.assertEqual(payload["items"][0]["preview"], item["preview"])

    def test_terminal_colors_width_and_no_color(self):
        import io
        from unittest.mock import patch

        patch_text = diff("auth.py", removed=["@login_required"], added=["@public"])
        result = rf.analyze(patch_text)
        colored = rf.render(result, color=True)
        self.assertIn("\033[1;31m[HIGH]\033[0m", colored)
        self.assertIn("\033[2mauth.py:1\033[0m", colored)
        self.assertIn("\033[31m- @login_required\033[0m", colored)
        self.assertIn("\033[32m+ @public\033[0m", colored)

        mixed = (diff("package.json", added=['"dependencies": {}']) +
                 "diff --git a/icon.bin b/icon.bin\nBinary files a/icon.bin and b/icon.bin differ\n")
        level_output = rf.render(rf.analyze(mixed), color=True)
        self.assertIn("\033[1;33m[MEDIUM]\033[0m", level_output)
        self.assertIn("\033[90m[LOW]\033[0m", level_output)

        narrow = rf.render(result, width=30)
        self.assertTrue(all(len(line) <= 30 for line in narrow.splitlines()))

        class TTY(io.StringIO):
            def isatty(self):
                return True

        with tempfile.TemporaryDirectory() as d:
            patch_path = os.path.join(d, "change.diff")
            with open(patch_path, "w", encoding="utf-8") as fh:
                fh.write(patch_text)
            output = TTY()
            with patch.dict(os.environ, {"NO_COLOR": "1"}), patch("sys.stdout", output):
                rf.main(["--patch", patch_path, "--color", "auto"])
            forced = io.StringIO()
            with patch("sys.stdout", forced):
                rf.main(["--patch", patch_path, "--color", "always"])
        self.assertNotIn("\033[", output.getvalue())
        self.assertIn("\033[1;31m[HIGH]\033[0m", forced.getvalue())

    def test_svg_is_standalone_xml_and_uses_terminal_colors(self):
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as d:
            patch_path, svg_path = os.path.join(d, "change.diff"), os.path.join(d, "report.svg")
            with open(patch_path, "w", encoding="utf-8") as fh:
                fh.write(diff("auth.py", removed=["@login_required"], added=["@public"]))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(rf.main(["--patch", patch_path, "--svg", svg_path]), 0)
            with open(svg_path, encoding="utf-8") as fh:
                svg = fh.read()
        root = rf.ET.fromstring(svg)
        self.assertEqual(root.tag, "{http://www.w3.org/2000/svg}svg")
        self.assertIn("#f87171", svg)
        self.assertIn("#4ade80", svg)

    def test_html_and_svg_color_mode_and_theme_support(self):
        import contextlib
        import io
        from unittest.mock import patch

        with tempfile.TemporaryDirectory() as d:
            patch_path = os.path.join(d, "change.diff")
            html_path, svg_path = os.path.join(d, "report.html"), os.path.join(d, "report.svg")
            with open(patch_path, "w", encoding="utf-8") as fh:
                fh.write(diff("auth.py", removed=["@login_required"], added=["@public"]))
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(rf.main(["--patch", patch_path, "--html", html_path, "--svg", svg_path,
                                          "--color", "never"]), 0)
            with open(html_path, encoding="utf-8") as fh:
                html_report = fh.read()
            with open(svg_path, encoding="utf-8") as fh:
                svg_report = fh.read()

            with patch.dict(os.environ, {"NO_COLOR": "1"}), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(rf.main(["--patch", patch_path, "--html", html_path, "--svg", svg_path]), 0)
            with open(html_path, encoding="utf-8") as fh:
                no_color_html = fh.read()
            with open(svg_path, encoding="utf-8") as fh:
                no_color_svg = fh.read()

        self.assertIn(".item-head{display:grid", html_report)
        self.assertIn("@media(prefers-color-scheme:dark)", html_report)
        self.assertIn(".t.HIGH,.t.MEDIUM,.t.LOW{background:#e5e7eb", html_report)
        svg_root = rf.ET.fromstring(svg_report)
        self.assertEqual(svg_root.tag, "{http://www.w3.org/2000/svg}svg")
        self.assertIn("@media(prefers-color-scheme:light)", svg_report)
        self.assertIn(".high,.medium,.low,.removed,.added,.dot1,.dot2,.dot3,.brand{fill:#9ca3af}",
                      svg_report)
        self.assertIn(".t.HIGH,.t.MEDIUM,.t.LOW{background:#e5e7eb", no_color_html)
        self.assertIn(".high,.medium,.low,.removed,.added,.dot1,.dot2,.dot3,.brand{fill:#9ca3af}",
                      no_color_svg)

    def test_github_annotations_and_sarif_export(self):
        import contextlib
        import io
        import json

        patch_text = diff("src/auth.py", removed=["@login_required"], added=["@public"])
        with tempfile.TemporaryDirectory() as d:
            patch_path, sarif_path = os.path.join(d, "change.diff"), os.path.join(d, "report.sarif")
            with open(patch_path, "w", encoding="utf-8") as fh:
                fh.write(patch_text)
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                self.assertEqual(rf.main(["--patch", patch_path, "--format", "github"]), 0)
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(rf.main(["--patch", patch_path, "--sarif", sarif_path]), 0)
            with open(sarif_path, encoding="utf-8") as fh:
                sarif = json.load(fh)

        self.assertIn("::error file=src/auth.py,line=1,title=ReadFirst HIGH::", output.getvalue())
        self.assertEqual(sarif["version"], "2.1.0")
        self.assertEqual(sarif["runs"][0]["tool"]["driver"]["name"], "ReadFirst")
        result = sarif["runs"][0]["results"][0]
        self.assertEqual(result["level"], "error")
        self.assertEqual(result["locations"][0]["physicalLocation"]["artifactLocation"]["uri"], "src/auth.py")
        self.assertEqual(result["locations"][0]["physicalLocation"]["region"]["startLine"], 1)


class ConfigTests(unittest.TestCase):
    def load_config(self, source):
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False) as fh:
            fh.write(source)
            path = fh.name
        try:
            return rf.load_config(path, required=True)
        finally:
            os.unlink(path)

    def test_ignore_paths_sensitive_paths_and_rule_weights(self):
        config = self.load_config(
            '{"ignore_paths":["ignored/**"],"sensitive_paths":["^src/critical/"],'
            '"rule_weights":{"possible hard-coded secret":7,"configured sensitive path":48}}')
        secret = diff("src/critical/keys.py", added=['API_KEY = "abcdefgh123456"'])
        result = rf.analyze(secret, config=config)
        self.assertEqual(result["items"][0]["score"], 55)
        self.assertIn("configured sensitive path", result["items"][0]["reasons"])

        ignored = rf.analyze(diff("ignored/keys.py", added=['API_KEY = "abcdefgh123456"']),
                             claims="Updated ignored/keys.py", config=config)
        self.assertEqual(ignored["items"], [])
        self.assertEqual(ignored["ignored_paths"], ["ignored/keys.py"])
        self.assertFalse(any("names files" in finding for finding in ignored["claim_findings"]))

    def test_inline_suppression_only_suppresses_its_hunk(self):
        patch = (diff("app.py", added=['API_KEY = "abcdefgh123456"', "# readfirst: ignore"]) +
                 diff("other.py", added=['API_KEY = "abcdefgh123456"']))
        result = rf.analyze(patch)
        self.assertEqual(result["suppressed_hunks"], 1)
        self.assertEqual([item["path"] for item in result["items"]], ["other.py"])

    def test_config_validation_reports_unknown_and_invalid_values(self):
        for content, message in (
                ('{"unknown": []}', "unknown config key"),
                ('{"sensitive_paths":["["]}', "invalid sensitive_paths pattern"),
                ('{"rule_weights":{"possible hard-coded secret":true}}', "integer from 0 to 100")):
            with self.subTest(content=content):
                with self.assertRaisesRegex(ValueError, message):
                    self.load_config(content)

    def test_cli_prints_a_clear_config_error(self):
        import contextlib
        import io

        with tempfile.TemporaryDirectory() as d:
            patch_path, config_path = os.path.join(d, "change.diff"), os.path.join(d, "config.json")
            with open(patch_path, "w", encoding="utf-8") as fh:
                fh.write(diff("app.py", added=["x = 1"]))
            with open(config_path, "w", encoding="utf-8") as fh:
                fh.write('{"invalid": true}')
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors):
                code = rf.main(["--patch", patch_path, "--config", config_path])
        self.assertEqual(code, 2)
        self.assertIn("unknown config key", errors.getvalue())

    def test_summary_line_evidence_and_five_unmentioned_items(self):
        import contextlib
        import io
        import json
        patch = "".join(
            diff(f"module{i}.py", added=[f'API_KEY = "abcdefgh123456{i}"'])
            for i in range(6))
        result = rf.analyze(patch, claims="Fix typo in README")
        text = rf.render(result)
        markdown = rf.render(result, markdown=True)
        page = rf.render_html(result)

        self.assertTrue(text.startswith("6 high-risk items, 1 summary claim contradicted, "
                                        "6 risky changes not mentioned in the summary"))
        self.assertEqual(text.count("(score 50)"), 5)
        self.assertIn("Not mentioned in the summary", text)
        self.assertIn("Evidence: module0.py:1", text)
        self.assertIn("Not mentioned in the summary", markdown)
        self.assertIn("Evidence: module0.py:1", page)
        self.assertEqual(len(result["claim_evidence"][0]["evidence"]), 4)

        with tempfile.TemporaryDirectory() as d:
            patch_path, claims_path = os.path.join(d, "change.diff"), os.path.join(d, "claims.txt")
            with open(patch_path, "w", encoding="utf-8") as fh:
                fh.write(patch)
            with open(claims_path, "w", encoding="utf-8") as fh:
                fh.write("Fix typo in README")
            output = io.StringIO()
            with contextlib.redirect_stdout(output):
                rf.main(["--patch", patch_path, "--claims", claims_path, "--json"])
        payload = json.loads(output.getvalue())
        self.assertEqual(len(payload["not_mentioned_in_summary"]), 5)
        self.assertEqual(payload["claim_evidence"][0]["evidence"], ["module0.py:1", "module1.py:1",
                                                                      "module2.py:1", "module3.py:1"])

    def test_report_header_uses_singular_for_one_and_plural_for_more(self):
        one = rf.report_header([{"changed_lines": 1}])
        more = rf.report_header([{"changed_lines": 1}, {"changed_lines": 1}])
        self.assertEqual(one, "Read this first (about 1 minute; estimate)")
        self.assertEqual(more, "Read these 2 first (about 1 minute; estimate)")

    def test_preview_is_limited_to_three_lines_and_100_characters(self):
        text = diff("settings.py", added=[
            'API_KEY = "' + ("x" * 110) + '"',
            "SECOND = 2",
            "THIRD = 3",
            "FOURTH = 4",
        ])
        preview = rf.analyze(text)["items"][0]["preview"]
        self.assertEqual(len(preview), 3)
        self.assertTrue(all(len(line) <= 100 for line in preview))
        self.assertTrue(preview[0].endswith("..."))


class AnalyzerTests(unittest.TestCase):
    FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures", "analyzers")

    def fixture(self, name):
        with open(os.path.join(self.FIXTURES, name + ".json"), encoding="utf-8") as fh:
            return fh.read()

    def test_saved_analyzer_outputs_add_changed_line_findings(self):
        patch = diff("app.py", added=["x = 1", "eval('x')"])
        patch += diff("app.js", added=["const x = 1;", "eval('x');"])
        result = rf.analyze(patch)
        original = {item["path"]: (item["score"], item["rank"], len(item["reasons"]))
                    for item in result["items"]}
        outputs = {tool: self.fixture(tool) for tool in rf.ANALYZER_NAMES}
        with tempfile.TemporaryDirectory() as root:
            rf.add_analyzer_findings(result, patch, outputs, root)

        py_item = next(item for item in result["items"] if item["path"] == "app.py")
        js_item = next(item for item in result["items"] if item["path"] == "app.js")
        self.assertEqual(py_item["score"] - original["app.py"][0], 100)
        self.assertEqual(py_item["rank"] - original["app.py"][1], 100)
        self.assertEqual(len(py_item["reasons"]) - original["app.py"][2], 3)
        self.assertTrue(any("ruff [F821]" in reason for reason in py_item["reasons"]))
        self.assertTrue(any("bandit [B602]" in reason for reason in py_item["reasons"]))
        self.assertTrue(any("semgrep [python.security.eval]" in reason for reason in py_item["reasons"]))
        self.assertEqual(js_item["score"] - original["app.js"][0], 40)
        self.assertIn("eslint [no-eval]: eval can be harmful", js_item["reasons"])
        self.assertNotIn("F841", " ".join(py_item["reasons"]))
        self.assertNotIn("no-unused-vars", " ".join(js_item["reasons"]))

    def test_analyzer_respects_ignored_and_suppressed_hunks(self):
        patch = diff("app.py", added=["eval('x')", "# readfirst: ignore"])
        result = rf.analyze(patch)
        rf.add_analyzer_findings(result, patch, {"ruff": self.fixture("ruff")}, os.getcwd())
        self.assertFalse(any(reason.startswith("ruff ") for item in result["items"] for reason in item["reasons"]))

        config = {"ignore_paths": ["app.py"], "sensitive_paths": [], "rule_weights": {}}
        patch = diff("app.py", added=["eval('x')"])
        result = rf.analyze(patch, config=config)
        rf.add_analyzer_findings(result, patch, {"ruff": self.fixture("ruff")}, os.getcwd(), config)
        self.assertFalse(any(reason.startswith("ruff ") for item in result["items"] for reason in item["reasons"]))

    def test_analyzer_selector_and_changed_file_command(self):
        import subprocess
        from unittest.mock import patch

        self.assertEqual(rf.parse_analyzers("none"), "none")
        self.assertEqual(rf.parse_analyzers("ruff,eslint"), ("ruff", "eslint"))
        with self.assertRaises(rf.argparse.ArgumentTypeError):
            rf.parse_analyzers("ruff,unknown")

        patch_text = diff("app.py", added=["x = 1", "eval('x')"])
        with tempfile.TemporaryDirectory() as root:
            with open(os.path.join(root, "app.py"), "w", encoding="utf-8") as fh:
                fh.write("x = 1\neval('x')\n")
            with open(os.path.join(root, "untouched.py"), "w", encoding="utf-8") as fh:
                fh.write("x = 1\n")
            result = rf.analyze(patch_text)
            completed = subprocess.CompletedProcess(["ruff"], 0, self.fixture("ruff"), "")
            with patch.object(rf.shutil, "which", return_value="ruff"), \
                    patch.object(rf.subprocess, "run", return_value=completed) as run:
                rf.run_analyzers(result, patch_text, root, ("ruff",))
            command = run.call_args.args[0]
            self.assertEqual([os.path.basename(path) for path in command[4:]], ["app.py"])
            self.assertEqual(run.call_args.kwargs["cwd"], root)

    def test_missing_analyzers_are_reported_in_output(self):
        from unittest.mock import patch

        patch_text = diff("app.py", added=["x = 1"])
        result = rf.analyze(patch_text)
        with patch.object(rf.shutil, "which", return_value=None):
            rf.run_analyzers(result, patch_text, os.getcwd(), ("ruff",))
        self.assertIn("not found on PATH, skipped: ruff", result["analyzer_notices"][0])
        self.assertIn("not found on PATH, skipped: ruff", rf.render(result))


class HistoryTests(unittest.TestCase):
    def git(self, root, *args):
        import subprocess
        subprocess.run(["git", "-C", root, *args], check=True, capture_output=True, text=True)

    def commit(self, root, message):
        self.git(root, "add", ".")
        self.git(root, "commit", "-m", message)
        return self.git_output(root, "rev-parse", "HEAD")

    def git_output(self, root, *args):
        import subprocess
        return subprocess.run(["git", "-C", root, *args], check=True, capture_output=True,
                              text=True).stdout.strip()

    def test_cochange_threshold_hotspots_and_as_of_revision(self):
        with tempfile.TemporaryDirectory() as root:
            self.git(root, "init", "-q")
            self.git(root, "config", "user.email", "readfirst@example.test")
            self.git(root, "config", "user.name", "ReadFirst Tests")
            with open(os.path.join(root, "a.py"), "w", encoding="utf-8") as fh:
                fh.write("value = 0\n")
            self.commit(root, "Initial files")

            for index in range(5):
                if index == 0:
                    with open(os.path.join(root, "b.py"), "w", encoding="utf-8") as fh:
                        fh.write("value = 0\n")
                for name in ("a.py", "b.py"):
                    with open(os.path.join(root, name), "a", encoding="utf-8") as fh:
                        fh.write(f"value = {index + 1}\n")
                self.commit(root, f"Fix paired behavior {index}")

            with open(os.path.join(root, "a.py"), "a", encoding="utf-8") as fh:
                fh.write("value = 6\n")
            target = self.commit(root, "Fix target file")
            before = rf.history_for_path(root, target + "^", "a.py")
            after = rf.history_for_path(root, target, "a.py")
            self.assertEqual(before["cochanges"], {"b.py": 5})
            self.assertEqual(before["fix_commits"], 5)
            self.assertEqual(after["fix_commits"], 6)

            patch = diff("a.py", added=['API_KEY = "abcdefgh123456"'])
            result = rf.analyze(patch)
            initial_rank = result["items"][0]["rank"]
            rf.apply_history(result, patch, root, target + "^")
            self.assertEqual(result["items"][0]["rank"], initial_rank + 3)
            self.assertTrue(any("usually changes together with b.py, not changed here" in reason
                                for item in result["items"] for reason in item["reasons"]))
            self.assertTrue(any("touched by 5 fix commits" in reason
                                for item in result["items"] for reason in item["reasons"]))

    def test_hotspots_only_count_fixes_in_last_500_repository_commits(self):
        from unittest.mock import patch

        old_fix, recent_fix = "1" * 40, "2" * 40
        path_history = f"{old_fix}\x1fFix old behavior\n{recent_fix}\x1fFix recent behavior\n"
        repository_history = f"{recent_fix}\x1fFix recent behavior\n"
        changed_files = f"COMMIT:{old_fix}\na.py\nCOMMIT:{recent_fix}\na.py\n"
        with tempfile.TemporaryDirectory() as root:
            with patch.object(rf, "_git_history",
                              side_effect=[path_history, repository_history, changed_files]):
                result = rf.history_for_path(root, "parent", "a.py")
        self.assertEqual(result["fix_commits"], 1)


class VerifyTests(unittest.TestCase):
    def git(self, root, *args):
        import subprocess
        return subprocess.run(["git", "-C", root, *args], check=True, capture_output=True,
                              text=True).stdout.strip()

    def test_windows_command_paths_preserve_backslashes_and_quotes(self):
        from unittest.mock import patch

        with patch.object(rf.os, "name", "nt"):
            self.assertEqual(rf.split_test_command(r"C:\Python\python.exe -m pytest"),
                             [r"C:\Python\python.exe", "-m", "pytest"])
            self.assertEqual(rf.split_test_command(
                r'"C:\Program Files\Python\python.exe" -m pytest'),
                [r"C:\Program Files\Python\python.exe", "-m", "pytest"])

    def test_reverse_hunk_check_runs_only_in_temporary_copy(self):
        import shlex
        import subprocess

        with tempfile.TemporaryDirectory() as root:
            self.git(root, "init", "-q")
            self.git(root, "config", "user.email", "readfirst@example.test")
            self.git(root, "config", "user.name", "ReadFirst Tests")
            with open(os.path.join(root, "app.py"), "w", encoding="utf-8") as fh:
                fh.write("def current():\n    return 1\n")
            with open(os.path.join(root, "test_current.py"), "w", encoding="utf-8") as fh:
                fh.write("import unittest\nfrom app import current\n\n"
                         "class CurrentTest(unittest.TestCase):\n"
                         "    def test_current(self):\n"
                         "        self.assertEqual(current(), 2)\n")
            self.git(root, "add", ".")
            self.git(root, "commit", "-m", "baseline")
            with open(os.path.join(root, "app.py"), "w", encoding="utf-8") as fh:
                fh.write('def current():\n    return eval("2")\n')
            patch_text = subprocess.run(["git", "-C", root, "diff", "--no-color", "HEAD"],
                                        check=True, capture_output=True, text=True).stdout
            result = rf.analyze(patch_text)
            self.assertTrue(result["items"])
            command = " ".join(shlex.quote(part) for part in
                               [sys.executable, "-m", "unittest", "test_current"])
            rf.verify_tests(result, patch_text, root, command, timeout=30)

            self.assertEqual(len(result["verification"]), 1)
            self.assertEqual(result["verification"][0]["result"], "a test fails without this change")
            with open(os.path.join(root, "app.py"), encoding="utf-8") as fh:
                self.assertIn('eval("2")', fh.read())

    def test_baseline_failure_aborts_verification(self):
        with tempfile.TemporaryDirectory() as root:
            with self.assertRaisesRegex(RuntimeError, "failed on baseline"):
                rf.verify_tests({"items": [{"path": "app.py", "line": 1, "score": 40}]},
                                diff("app.py", added=["eval('x')"]), root,
                                "python -c \"raise SystemExit(1)\"", timeout=10)


class ClaimTests(unittest.TestCase):
    def run_claims(self, claims, *diffs):
        return rf.analyze("".join(diffs), None, claims)

    def test_tests_claimed_but_none_added(self):
        r = self.run_claims("Add retry logic and tests", diff("net.py", added=["x = 1"]))
        self.assertTrue(any("no test lines" in f for f in r["claim_findings"]))

    def test_tests_claimed_and_present(self):
        r = self.run_claims("Add retry logic and tests", diff("net.py", added=["x = 1"]),
                            diff("tests/test_net.py", added=["def test_a():", "    assert 1"]))
        self.assertEqual(r["claim_findings"], [])

    def test_bare_tests_mention_is_not_a_tests_added_claim(self):
        r = self.run_claims("Tests are important; this change adjusts retry handling",
                            diff("net.py", added=["x = 1"]))
        self.assertFalse(any("no test lines" in f for f in r["claim_findings"]))

    def test_refactor_with_removed_permission_check(self):
        r = self.run_claims("Refactor auth module, no behavior change",
                            diff("auth.py", removed=["@login_required"], added=[]))
        self.assertTrue(any("refactor" in f for f in r["claim_findings"]))

    def test_docs_only_but_code_changed(self):
        r = self.run_claims("Fix typo", diff("app.py", added=["y = 2"]))
        self.assertTrue(any("docs-only" in f for f in r["claim_findings"]))

    def test_ghost_file_and_unmentioned_risky_file(self):
        r = self.run_claims("Updated cart.py totals",
                            diff("settings.py", added=['SECRET_KEY = "abcdefgh12345678"']))
        self.assertTrue(any("cart.py" in f for f in r["claim_findings"]))
        self.assertIn("not mentioned in the change summary", r["items"][0]["reasons"])

    def test_context_mentions_are_not_ghost_files(self):
        claims = ("The `test_buffered_messages_drain_after_close_*` test covers this behavior. "
                  "publish.yml explains how the job runs in the background.")
        r = self.run_claims(claims, diff("src/buffer.py", added=["x = 1"]))
        self.assertFalse(any("names files that were not changed" in f for f in r["claim_findings"]))

    def test_action_before_unchanged_file_is_a_ghost_file(self):
        r = self.run_claims("Updated `cart.py` totals", diff("settings.py", added=["x = 1"]))
        self.assertTrue(any("cart.py" in f for f in r["claim_findings"]))

    def test_no_claims_means_no_section(self):
        r = rf.analyze(diff("a.py", added=["x=1"]))
        self.assertFalse(r["claims_checked"])
        self.assertNotIn("Not mentioned in the summary", rf.render(r))


if __name__ == "__main__":
    unittest.main()
