import os
import sys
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


if __name__ == "__main__":
    unittest.main()
