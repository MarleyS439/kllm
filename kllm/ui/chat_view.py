# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Chat timeline view with Breeze-styled message cards and Pygments code highlighting.
"""
from typing import List
from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QPalette
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QScrollArea,
    QSizePolicy,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)

from kllm.core.markdown_render import extract_code_blocks, render_markdown_html
from kllm.core.models import ChatMessage
from kllm.i18n import _
from kllm.ui.theme import (
    breeze_icon,
    create_tool_button,
    get_badge_stylesheet,
    get_pill_stylesheet,
    is_dark_theme,
)


class _AutoResizeBrowser(QTextBrowser):
    """QTextBrowser that expands vertically to fit its HTML document without inner scrollbars."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setOpenExternalLinks(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.document().documentLayout().documentSizeChanged.connect(self._update_height)
        self.setStyleSheet("QTextBrowser { background: transparent; border: none; }")

    def _update_height(self):
        doc_h = int(self.document().size().height()) + 8
        self.setFixedHeight(max(28, doc_h))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.document().setTextWidth(self.viewport().width())
        self._update_height()


class MessageCard(QFrame):
    regenerate_requested = pyqtSignal()

    def __init__(self, message: ChatMessage, is_last_assistant: bool = False, parent=None):
        super().__init__(parent)
        self.message = message
        self._raw_text = message.content
        self._is_last_assistant = is_last_assistant
        self._init_ui()
        self.set_content(self._raw_text)

    def _init_ui(self):
        palette = QApplication.palette()
        is_user = self.message.role == "user"

        if is_user:
            bg = palette.color(QPalette.ColorRole.AlternateBase).name()
            border = palette.color(QPalette.ColorRole.Highlight).name()
        else:
            bg = palette.color(QPalette.ColorRole.Base).name()
            border = palette.color(QPalette.ColorRole.Mid).name()

        self.setFrameShape(QFrame.Shape.StyledPanel)
        self.setStyleSheet(
            f"MessageCard {{ background-color: {bg}; border: 1px solid {border}; border-radius: 3px; }}"
        )

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(6)

        # Header row
        header = QHBoxLayout()
        header.setSpacing(6)

        icon_lbl = QLabel()
        ico_name = "user-identity" if is_user else "applications-science"
        icon_lbl.setPixmap(breeze_icon(ico_name).pixmap(16, 16))
        header.addWidget(icon_lbl)

        role_lbl = QLabel(_("You") if is_user else "KLLM")
        font = role_lbl.font()
        font.setBold(True)
        role_lbl.setFont(font)
        header.addWidget(role_lbl)

        if not is_user and self.message.model:
            model_badge = QLabel(self.message.model)
            model_badge.setStyleSheet(
                get_badge_stylesheet("#2980b9", font_size="10px", padding="1px 6px")
            )
            header.addWidget(model_badge)

        self.speed_pill = QFrame()
        self.speed_pill.setObjectName("metricPill")
        self.speed_pill.setStyleSheet(get_pill_stylesheet())
        sp_lay = QHBoxLayout(self.speed_pill)
        sp_lay.setContentsMargins(5, 1, 6, 1)
        sp_lay.setSpacing(4)
        sp_ico = QLabel()
        sp_ico.setPixmap(breeze_icon("chronometer").pixmap(12, 12))
        sp_lay.addWidget(sp_ico)
        self.speed_lbl = QLabel()
        sp_lay.addWidget(self.speed_lbl)
        self.speed_pill.setVisible(False)
        if not is_user and self.message.tokens_per_sec > 0:
            self.set_stats(self.message.tokens_per_sec, self.message.eval_count)
        header.addWidget(self.speed_pill)

        header.addStretch()

        # Action buttons
        self.copy_code_btn = create_tool_button(
            "format-text-code", _("Copy code block"), text=_("Code"), size=22, icon_size=14
        )
        self.copy_code_btn.clicked.connect(self._copy_code)
        self.copy_code_btn.setVisible(False)
        header.addWidget(self.copy_code_btn)

        self.copy_btn = create_tool_button(
            "edit-copy", _("Copy whole message"), size=22, icon_size=14
        )
        self.copy_btn.clicked.connect(self._copy_all)
        header.addWidget(self.copy_btn)

        if not is_user and self._is_last_assistant:
            regen_btn = create_tool_button(
                "view-refresh", _("Regenerate response"), size=22, icon_size=14
            )
            regen_btn.clicked.connect(self.regenerate_requested.emit)
            header.addWidget(regen_btn)

        layout.addLayout(header)

        # Body browser
        self.browser = _AutoResizeBrowser()
        layout.addWidget(self.browser)

    def set_content(self, text: str):
        self._raw_text = text
        self.message.content = text
        dark = is_dark_theme()
        html_body = render_markdown_html(text, dark=dark)
        self.browser.setHtml(html_body)
        blocks = extract_code_blocks(text)
        self.copy_code_btn.setVisible(len(blocks) > 0)

    def set_stats(self, tok_s: float, eval_count: int):
        if tok_s > 0:
            self.speed_lbl.setText(
                _("{speed} tok/s ({count} tokens)").format(speed=f"{tok_s:.1f}", count=eval_count)
            )
            self.speed_pill.setVisible(True)

    def _copy_all(self):
        QApplication.clipboard().setText(self._raw_text)
        self.copy_btn.setIcon(breeze_icon("dialog-ok-apply"))
        QTimer.singleShot(1400, lambda: self.copy_btn.setIcon(breeze_icon("edit-copy")))

    def _copy_code(self):
        blocks = extract_code_blocks(self._raw_text)
        if not blocks:
            return
        if len(blocks) == 1:
            QApplication.clipboard().setText(blocks[0][1])
            self.copy_code_btn.setIcon(breeze_icon("dialog-ok-apply"))
            QTimer.singleShot(
                1400, lambda: self.copy_code_btn.setIcon(breeze_icon("format-text-code"))
            )
            return

        menu = QMenu(self)
        for idx, (lang, code) in enumerate(blocks, start=1):
            label = _("Block {number}: {language} ({lines} lines)").format(
                number=idx, language=lang or _("text"), lines=len(code.splitlines())
            )
            menu.addAction(
                breeze_icon("format-text-code"),
                label,
                lambda _checked=False, c=code: QApplication.clipboard().setText(c),
            )
        menu.exec(self.copy_code_btn.mapToGlobal(self.copy_code_btn.rect().bottomLeft()))


class ChatView(QScrollArea):
    regenerate_requested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)

        self.container = QWidget()
        self.cards_layout = QVBoxLayout(self.container)
        self.cards_layout.setContentsMargins(8, 8, 8, 8)
        self.cards_layout.setSpacing(10)
        self.cards_layout.addStretch()

        self.setWidget(self.container)
        self._cards: List[MessageCard] = []

        # Empty state label
        self.empty_label = QLabel(
            _(
                "Choose an Ollama model or a Llamafile above and send your message.\n"
                "Tip: Enter sends, Shift+Enter adds a new line, and you can attach code files."
            )
        )
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setWordWrap(True)
        self.empty_label.setStyleSheet("color: gray; padding: 32px;")
        self.cards_layout.insertWidget(0, self.empty_label)

    def load_messages(self, messages: List[ChatMessage]):
        self.clear()
        if not messages:
            self.empty_label.setVisible(True)
            return
        self.empty_label.setVisible(False)
        last_assistant_idx = max(
            (i for i, m in enumerate(messages) if m.role == "assistant"),
            default=-1,
        )
        for i, msg in enumerate(messages):
            self.add_message(msg, is_last_assistant=(i == last_assistant_idx))
        QTimer.singleShot(40, self.scroll_to_bottom)

    def add_message(self, message: ChatMessage, is_last_assistant: bool = False) -> MessageCard:
        self.empty_label.setVisible(False)
        card = MessageCard(message, is_last_assistant=is_last_assistant)
        card.regenerate_requested.connect(self.regenerate_requested.emit)
        # Insert before trailing stretch
        self.cards_layout.insertWidget(self.cards_layout.count() - 1, card)
        self._cards.append(card)
        QTimer.singleShot(20, self.scroll_to_bottom)
        return card

    def clear(self):
        for card in self._cards:
            card.setParent(None)
            card.deleteLater()
        self._cards.clear()
        self.empty_label.setVisible(True)

    def scroll_to_bottom(self):
        bar = self.verticalScrollBar()
        bar.setValue(bar.maximum())
