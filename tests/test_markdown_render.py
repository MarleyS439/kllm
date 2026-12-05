# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
import unittest

from kllm.core.markdown_render import extract_code_blocks, guess_language, render_markdown_html


def colored_spans(html: str) -> int:
    return html.count('<span style="color')


class SyntaxHighlightTest(unittest.TestCase):
    def test_tagged_block_is_highlighted(self):
        html = render_markdown_html("```python\ndef f(x):\n    return x + 1  # soma\n```", dark=True)
        self.assertIn("PYTHON", html)
        self.assertGreater(colored_spans(html), 3)

    def test_untagged_block_gets_a_guessed_language(self):
        html = render_markdown_html("```\nSELECT nome FROM clientes WHERE id = 1;\n```", dark=True)
        self.assertIn("SQL", html)
        self.assertGreater(colored_spans(html), 0)

    def test_language_aliases(self):
        for tag in ("py", "js", "ts", "sh", "shell", "c++", "json", "yaml"):
            with self.subTest(tag=tag):
                html = render_markdown_html(f"```{tag}\nx = 1\n```", dark=True)
                self.assertIn(tag.upper(), html)

    def test_unknown_tag_falls_back_to_a_guess(self):
        html = render_markdown_html("```pyhton\nimport os\nprint(os.getcwd())\n```", dark=True)
        self.assertIn("PYHTON", html)
        self.assertGreater(colored_spans(html), 0)

    def test_crlf_and_extra_words_on_the_fence(self):
        text = "```python title=demo.py \r\nprint('oi')\r\n```\r\n"
        self.assertEqual(extract_code_blocks(text), [("python", "print('oi')")])
        self.assertGreater(colored_spans(render_markdown_html(text, dark=True)), 0)

    def test_indented_fence_inside_a_list(self):
        text = "1. Rode:\n   ```bash\n   ls -la\n   ```"
        self.assertEqual(extract_code_blocks(text), [("bash", "ls -la")])

    def test_backticks_inside_code_do_not_close_the_block(self):
        text = "```python\ns = '```'\nprint(s)\n```"
        self.assertEqual(extract_code_blocks(text), [("python", "s = '```'\nprint(s)")])

    def test_plain_tokens_have_a_readable_base_color(self):
        self.assertIn("color:#f8f8f2", render_markdown_html("```\nhello\n```", dark=True))
        self.assertIn("color:#232627", render_markdown_html("```\nhello\n```", dark=False))

    def test_guess_language(self):
        cases = {
            'def f(x):\n    return x': "python",
            "SELECT 1;": "sql",
            '{"a": 1}': "json",
            "sudo pacman -Syu": "bash",
            "const a = () => 1;": "javascript",
            "public class A { }": "java",
            "#include <iostream>\nint main(){ std::cout << 1; }": "cpp",
            '<div class="x">oi</div>': "html",
            "apenas um texto qualquer": None,
        }
        for code, lang in cases.items():
            with self.subTest(code=code):
                self.assertEqual(guess_language(code), lang)


if __name__ == "__main__":
    unittest.main()
