# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
import os
import tomllib
import unittest
import xml.etree.ElementTree as ET

from kllm import APP_ID, __version__

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


class VersionTest(unittest.TestCase):
    def test_versions_match(self):
        with open(os.path.join(ROOT, "pyproject.toml"), "rb") as fh:
            project = tomllib.load(fh)["project"]
        self.assertEqual(project["version"], __version__)
        self.assertEqual(project["license"], "LicenseRef-KLLM-Proprietary")
        root = ET.parse(os.path.join(ROOT, "data", f"{APP_ID}.metainfo.xml")).getroot()
        self.assertEqual(root.find("releases/release").get("version"), __version__)

    def test_icon_exists(self):
        self.assertTrue(os.path.isfile(os.path.join(ROOT, "data", f"{APP_ID}.svg")))


class MarkdownTest(unittest.TestCase):
    def test_code_blocks_are_extracted_and_escaped(self):
        from kllm.core.markdown_render import extract_code_blocks, render_markdown_html

        text = "Intro with `x<y`\n\n```python\nprint('<hi>')\n```\n- item **bold**"
        self.assertEqual(extract_code_blocks(text), [("python", "print('<hi>')")])
        html = render_markdown_html(text, dark=False)
        self.assertIn("PYTHON", html)
        self.assertIn("x&lt;y", html)
        self.assertNotIn("<hi>", html)
        self.assertIn("<b>bold</b>", html)

    def test_unclosed_block_while_streaming(self):
        from kllm.core.markdown_render import render_markdown_html

        html = render_markdown_html("```bash\necho hi", dark=True)
        self.assertIn("BASH", html)
        self.assertIn("echo", html)


if __name__ == "__main__":
    unittest.main()
