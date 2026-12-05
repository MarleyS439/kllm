# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
import base64
import os
import shutil
import tempfile
import unittest
import zipfile

from kllm.core import attachments
from kllm.core.models import ChatMessage
from kllm.core.reasoning import ThinkSplitter


class LoadAttachmentTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()

    def tearDown(self):
        shutil.rmtree(self.tmp)

    def _write(self, name, data: bytes):
        path = os.path.join(self.tmp, name)
        with open(path, "wb") as fh:
            fh.write(data)
        return path

    def test_text_file(self):
        att = attachments.load_attachment(self._write("main.py", b"print('ol\xc3\xa1')\r\n"))
        self.assertEqual(att["kind"], "text")
        self.assertEqual(att["text"], "print('olá')")
        self.assertFalse(att["truncated"])

    def test_latin1_and_binary(self):
        att = attachments.load_attachment(self._write("old.txt", b"caf\xe9"))
        self.assertEqual(att["text"], "café")
        with self.assertRaises(attachments.AttachmentError):
            attachments.load_attachment(self._write("blob.bin", b"\x00\x01\x02ELF"))

    def test_long_text_is_truncated(self):
        att = attachments.load_attachment(self._write("big.txt", b"a" * (attachments.MAX_TEXT_CHARS + 10)))
        self.assertTrue(att["truncated"])
        self.assertEqual(att["chars"], attachments.MAX_TEXT_CHARS)

    def test_docx(self):
        path = os.path.join(self.tmp, "doc.docx")
        xml = (
            '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"><w:body>'
            "<w:p><w:r><w:t>Hello</w:t></w:r><w:r><w:t> world</w:t></w:r></w:p>"
            "<w:p><w:r><w:t>Second</w:t></w:r></w:p></w:body></w:document>"
        )
        with zipfile.ZipFile(path, "w") as zf:
            zf.writestr("word/document.xml", xml)
        self.assertEqual(attachments.load_attachment(path)["text"], "Hello world\nSecond")

    @unittest.skipUnless(shutil.which("pdftotext"), "pdftotext not installed")
    def test_not_a_pdf_reports_error(self):
        with self.assertRaises(attachments.AttachmentError):
            attachments.load_attachment(self._write("bad.pdf", b"not a pdf"))

    def test_image(self):
        att = attachments.load_attachment(self._write("pic.png", b"\x89PNG\r\n"))
        self.assertEqual(att["kind"], "image")
        self.assertEqual(att["mime"], "image/png")
        self.assertEqual(base64.b64decode(att["data"]), b"\x89PNG\r\n")


class BuildMessagesTest(unittest.TestCase):
    def setUp(self):
        text = {"name": "a.py", "kind": "text", "text": "x = 1", "chars": 5, "truncated": False}
        image = {"name": "p.png", "kind": "image", "mime": "image/png", "data": "QUJD"}
        self.messages = [
            ChatMessage(role="user", content="explain", attachments=[text, image]),
            ChatMessage(role="assistant", content="ok", thinking="secret reasoning"),
        ]

    def test_ollama(self):
        api = attachments.build_api_messages("ollama", "sys", self.messages)
        self.assertEqual(api[0], {"role": "system", "content": "sys"})
        self.assertIn('<file name="a.py">\nx = 1\n</file>', api[1]["content"])
        self.assertTrue(api[1]["content"].startswith("explain"))
        self.assertEqual(api[1]["images"], ["QUJD"])
        self.assertEqual(api[2], {"role": "assistant", "content": "ok"})

    def test_openai_compatible(self):
        api = attachments.build_api_messages("llamafile", "", self.messages)
        parts = api[0]["content"]
        self.assertEqual(parts[0]["type"], "text")
        self.assertIn("x = 1", parts[0]["text"])
        self.assertEqual(parts[1]["image_url"]["url"], "data:image/png;base64,QUJD")

    def test_round_trip_keeps_attachments_and_thinking(self):
        restored = [ChatMessage.from_dict(m.to_dict()) for m in self.messages]
        self.assertEqual(restored[0].attachments[0]["name"], "a.py")
        self.assertEqual(restored[1].thinking, "secret reasoning")


class ThinkSplitterTest(unittest.TestCase):
    def _run(self, chunks):
        sp = ThinkSplitter()
        out = []
        for c in chunks:
            out += sp.feed(c)
        out += sp.flush()
        merged = {"thinking": "", "content": ""}
        for kind, text in out:
            merged[kind] += text
        return merged

    def test_tags_split_across_chunks(self):
        r = self._run(["<th", "ink>step 1", " step 2</th", "ink>\n\nFinal", " answer"])
        self.assertEqual(r, {"thinking": "step 1 step 2", "content": "Final answer"})

    def test_plain_text_and_lone_angle_bracket(self):
        r = self._run(["a < b", " and x<"])
        self.assertEqual(r, {"thinking": "", "content": "a < b and x<"})


if __name__ == "__main__":
    unittest.main()
