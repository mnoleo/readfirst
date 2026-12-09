import os
import sys
import unittest
import xml.etree.ElementTree as ET


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import readfirst as rf

PITCH = ("ReadFirst ranks which parts of a code change to review first, and checks whether the "
         "author's or AI agent's summary matches what the change really did.")
SVG = "{http://www.w3.org/2000/svg}"


class BrandAssetTests(unittest.TestCase):
    def test_brand_svgs_parse_and_use_only_the_project_name_and_pitch(self):
        for filename in ("banner.svg", "social-preview.svg"):
            with self.subTest(filename=filename):
                root = ET.parse(os.path.join(ROOT, "docs", filename)).getroot()
                visible = [
                    " ".join("".join(node.itertext()).split())
                    for node in root.findall(f".//{SVG}text")
                ]
                self.assertEqual(visible[0], "ReadFirst")
                self.assertEqual(" ".join(visible[1:]), PITCH)

    def test_social_preview_has_requested_dimensions(self):
        root = ET.parse(os.path.join(ROOT, "docs", "social-preview.svg")).getroot()
        self.assertEqual((root.attrib["width"], root.attrib["height"]), ("1280", "640"))

    def test_rule_reference_matches_code_rule_list(self):
        with open(os.path.join(ROOT, "docs", "rules.md"), encoding="utf-8") as rules_file:
            self.assertEqual(rules_file.read(), rf.render_rules_markdown())


if __name__ == "__main__":
    unittest.main()
