# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
import os
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from kllm.core.models import ChatMessage  # noqa: E402
from kllm.ui.chat_view import ChatView  # noqa: E402

APP = QApplication.instance() or QApplication([])


def settle(ms: int = 10):
    QTest.qWait(ms)


class ChatScrollTest(unittest.TestCase):
    def setUp(self):
        self.view = ChatView()
        self.view.resize(600, 400)
        self.view.show()
        for i in range(6):
            self.view.add_message(ChatMessage(role="user", content=f"pergunta {i}\n" * 8))
        self.card = self.view.add_message(ChatMessage(role="assistant", content=""))
        settle(100)  # let add_message's deferred jump to the end run first
        self.view.scroll_to_bottom(force=True)
        settle()
        self.bar = self.view.verticalScrollBar()

    def tearDown(self):
        self.view.close()

    def stream(self, lines):
        text = ""
        for i in range(lines):
            text += f"linha {i} da resposta\n\n"
            self.card.set_content(text)
            self.view.scroll_to_bottom()
            settle()

    def test_follows_the_answer_while_at_the_bottom(self):
        self.stream(20)
        self.assertTrue(self.view.is_at_bottom())
        self.assertFalse(self.view.jump_btn.isVisible())

    def test_scrolling_up_pauses_following_and_shows_the_button(self):
        self.bar.setValue(0)
        settle()
        self.stream(20)
        self.assertEqual(self.bar.value(), 0)
        self.assertTrue(self.view.jump_btn.isVisible())

    def test_button_jumps_to_the_end_and_resumes_following(self):
        self.bar.setValue(0)
        settle()
        self.view.jump_btn.click()
        settle()
        self.assertTrue(self.view.is_at_bottom())
        self.assertFalse(self.view.jump_btn.isVisible())
        self.stream(10)
        self.assertTrue(self.view.is_at_bottom())

    def test_scrolling_back_to_the_end_resumes_following(self):
        self.bar.setValue(0)
        settle()
        self.bar.setValue(self.bar.maximum())
        settle()
        self.stream(10)
        self.assertTrue(self.view.is_at_bottom())


if __name__ == "__main__":
    unittest.main()
