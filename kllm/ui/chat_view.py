# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Chat timeline view with Breeze-styled message cards and Pygments code highlighting.
"""
import math
import os
import time
from typing import Any, Dict, List
from PySide6.QtCore import QRectF, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QColor, QDesktopServices, QIcon, QImage, QPainter, QPalette, QPixmap, QTextCursor, QTextDocument
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMenu,
    QPlainTextEdit,
    QScrollArea,
    QSizePolicy,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from kllm.core.attachments import human_size

from kllm.core import math_render
from kllm.core.markdown_render import extract_code_blocks, render_markdown_html, split_plot_blocks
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

    def loadResource(self, kind, url: QUrl):
        # Formulas drawn by math_render are served from its cache
        if kind == QTextDocument.ResourceType.ImageResource and url.scheme() == math_render.SCHEME:
            data = math_render.image_data(url.path())
            if data:
                image = QImage.fromData(data, "PNG")
                image.setDevicePixelRatio(2.0)
                return image
        return super().loadResource(kind, url)

    def _update_height(self):
        doc_h = int(self.document().size().height()) + 8
        self.setFixedHeight(max(28, doc_h))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.document().setTextWidth(self.viewport().width())
        self._update_height()


def _muted_color() -> str:
    return QApplication.palette().color(QPalette.ColorRole.PlaceholderText).name()


def _mid_color() -> str:
    return QApplication.palette().color(QPalette.ColorRole.Mid).name()


def assistant_icon() -> QIcon:
    """The KLLM application icon, used as the assistant's avatar."""
    icon = QApplication.windowIcon()
    if icon.isNull():
        icon = breeze_icon("io.github.marleys439.kllm", "dialog-messages")
    return icon


def attachment_icon(att: Dict[str, Any]) -> QIcon:
    name = att.get("name", "").lower()
    if att.get("kind") == "image":
        return breeze_icon("image-x-generic")
    if name.endswith(".pdf"):
        return breeze_icon("application-pdf", "text-x-generic")
    if name.endswith((".docx", ".odt", ".pptx", ".odp", ".ods")):
        return breeze_icon("x-office-document", "text-x-generic")
    return breeze_icon("text-x-generic")


def attachment_summary(att: Dict[str, Any]) -> str:
    if att.get("kind") == "image":
        return _("{name} (image, {size})").format(
            name=att.get("name", ""), size=human_size(int(att.get("bytes", 0)))
        )
    text = _("{name} ({count} characters)").format(
        name=att.get("name", ""), count=f"{int(att.get('chars', 0)):,}".replace(",", ".")
    )
    if att.get("truncated"):
        text += " — " + _("truncated")
    return text


class AttachmentChip(QFrame):
    """A small pill with a file icon and name; optionally removable."""

    remove_requested = Signal()

    def __init__(self, att: Dict[str, Any], removable: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("metricPill")
        self.setStyleSheet(get_pill_stylesheet())
        lay = QHBoxLayout(self)
        lay.setContentsMargins(6, 2, 4 if removable else 8, 2)
        lay.setSpacing(5)
        ico = QLabel()
        ico.setPixmap(attachment_icon(att).pixmap(14, 14))
        lay.addWidget(ico)
        label = QLabel(att.get("name", ""))
        lay.addWidget(label)
        self.setToolTip(attachment_summary(att))
        if removable:
            btn = create_tool_button("edit-delete-remove", _("Remove attachment"), "list-remove", size=18, icon_size=12)
            btn.clicked.connect(self.remove_requested.emit)
            lay.addWidget(btn)


class TypingBubble(QWidget):
    """A chat bubble with three dots that rise and glow in a smooth wave."""

    DOT = 7.0
    GAP = 5.0
    PERIOD = 1.2  # seconds for one wave

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(self.sizeHint())
        self._t0 = time.monotonic()
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self.update)

    def sizeHint(self) -> QSize:
        return QSize(int(3 * self.DOT + 2 * self.GAP + 24), 28)

    def showEvent(self, event):
        super().showEvent(event)
        self._timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self._timer.stop()

    def paintEvent(self, _event):
        pal = QApplication.palette()
        accent = pal.color(QPalette.ColorRole.Highlight)
        dark = pal.window().color().lightness() < 128

        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)

        # Bubble: a soft tint of the accent color, with a small tail at the bottom left
        bubble = QColor(accent)
        bubble.setAlpha(46 if dark else 30)
        border = QColor(accent)
        border.setAlpha(90 if dark else 70)
        rect = QRectF(1.5, 1.5, self.width() - 3, self.height() - 3)
        p.setPen(border)
        p.setBrush(bubble)
        radius = rect.height() / 2
        p.drawRoundedRect(rect, radius, radius)

        # Dots: each one follows the same wave, a third of a period apart
        elapsed = time.monotonic() - self._t0
        total = 3 * self.DOT + 2 * self.GAP
        x0 = (self.width() - total) / 2
        cy = self.height() / 2
        p.setPen(Qt.PenStyle.NoPen)
        for i in range(3):
            phase = (elapsed / self.PERIOD - i * 0.18) * 2 * math.pi
            wave = max(0.0, math.sin(phase))  # 0 at rest, 1 at the top of the hop
            lift = wave * 3.5
            size = self.DOT * (0.85 + 0.25 * wave)
            color = QColor(accent)
            color.setAlphaF(0.35 + 0.65 * wave)
            p.setBrush(color)
            cx = x0 + i * (self.DOT + self.GAP) + self.DOT / 2
            p.drawEllipse(QRectF(cx - size / 2, cy - lift - size / 2, size, size))
        p.end()


class ActivityIndicator(QWidget):
    """Typing bubble plus a line of text: what the model is doing right now."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 2, 0, 2)
        lay.setSpacing(10)
        self.bubble = TypingBubble()
        lay.addWidget(self.bubble)
        self.label = QLabel()
        self.label.setStyleSheet(f"color: {_muted_color()};")
        lay.addWidget(self.label)
        lay.addStretch()

    def start(self, text: str):
        self.label.setText(text)
        self.setVisible(True)

    def set_text(self, text: str):
        self.label.setText(text)

    def stop(self):
        self.setVisible(False)


class ThinkingPanel(QWidget):
    """Collapsible view of the model's reasoning."""

    def __init__(self, parent=None):
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(2)
        self.toggle = QToolButton()
        self.toggle.setAutoRaise(True)
        self.toggle.setCheckable(True)
        self.toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        self.toggle.setArrowType(Qt.ArrowType.RightArrow)
        self.toggle.toggled.connect(self._on_toggled)
        self.toggle.clicked.connect(self._on_user_clicked)
        lay.addWidget(self.toggle)
        self.view = QPlainTextEdit()
        self.view.setReadOnly(True)
        self.view.setFrameShape(QFrame.Shape.NoFrame)
        self.view.setStyleSheet(
            f"QPlainTextEdit {{ color: {_muted_color()}; font-style: italic;"
            f" border-left: 2px solid {_mid_color()}; padding-left: 6px; background: transparent; }}"
        )
        self.view.setVisible(False)
        lay.addWidget(self.view)
        self._text = ""
        self._live = False
        self._auto_opened = False
        self._user_chose = False  # once the user opens or closes it, we stop doing it for them
        self.setVisible(False)

    def set_text(self, text: str, live: bool = False):
        self._text = text
        self._live = live
        self.setVisible(bool(text.strip()))
        if live:
            self.toggle.setText(_("Thinking..."))
            if not self._auto_opened and not self._user_chose:
                self._auto_opened = True
                self.toggle.setChecked(True)
        else:
            words = len(text.split())
            self.toggle.setText(_("Reasoning ({count} words)").format(count=words))
        bar = self.view.verticalScrollBar()
        at_end = bar.value() >= bar.maximum() - 4
        self.view.setPlainText(text)
        self._fit_height()
        if live or at_end:
            self.view.moveCursor(QTextCursor.MoveOperation.End)
            bar.setValue(bar.maximum())

    def _fit_height(self):
        lines = max(1, int(self.view.document().size().height()))
        height = lines * self.view.fontMetrics().lineSpacing() + 12
        self.view.setFixedHeight(min(200, height))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self._text:
            self._fit_height()

    def collapse(self):
        """Close it when the answer starts, unless the user decided for themselves."""
        if not self._user_chose:
            self.toggle.setChecked(False)

    def _on_user_clicked(self):
        self._user_chose = True

    def _on_toggled(self, checked: bool):
        self.toggle.setArrowType(Qt.ArrowType.DownArrow if checked else Qt.ArrowType.RightArrow)
        self.view.setVisible(checked)


class GeneratedImage(QLabel):
    """A picture an image model created; a click opens it in the image viewer."""

    MAX_SIDE = 420

    def __init__(self, path: str, parent=None):
        super().__init__(parent)
        self.path = path
        pixmap = QPixmap(path)
        if pixmap.isNull():
            self.setText(_("Image not found: {path}").format(path=path))
            return
        ratio = self.devicePixelRatioF() or 1.0
        scaled = pixmap.scaled(QSize(self.MAX_SIDE, self.MAX_SIDE) * ratio, Qt.AspectRatioMode.KeepAspectRatio,
                               Qt.TransformationMode.SmoothTransformation)
        scaled.setDevicePixelRatio(ratio)
        self.setPixmap(scaled)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(_("Click to open {path}").format(path=path))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and os.path.exists(self.path):
            QDesktopServices.openUrl(QUrl.fromLocalFile(self.path))
        super().mousePressEvent(event)


class MessageCard(QFrame):
    regenerate_requested = Signal()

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
        icon = breeze_icon("user-identity") if is_user else assistant_icon()
        icon_lbl.setPixmap(icon.pixmap(16, 16))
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

        self.activity = ActivityIndicator()
        self.activity.setVisible(False)
        layout.addWidget(self.activity)

        self.thinking_panel = ThinkingPanel()
        layout.addWidget(self.thinking_panel)
        if self.message.thinking:
            self.thinking_panel.set_text(self.message.thinking)

        # Body: text, with interactive charts between the paragraphs when the answer has plot blocks
        self.body = QWidget()
        self.body_layout = QVBoxLayout(self.body)
        self.body_layout.setContentsMargins(0, 0, 0, 0)
        self.body_layout.setSpacing(6)
        self.browser = _AutoResizeBrowser()
        self.body_layout.addWidget(self.browser)
        # (kind, source, widget) for each piece of the body, reused while an answer streams
        self._segments: list = [("text", None, self.browser)]
        layout.addWidget(self.body)

        # Images an online model created: shown in the answer itself
        self.images_box = QWidget()
        self.images_layout = QHBoxLayout(self.images_box)
        self.images_layout.setContentsMargins(0, 0, 0, 0)
        self.images_layout.setSpacing(8)
        self.images_box.setVisible(False)
        layout.addWidget(self.images_box)
        generated = [a for a in self.message.attachments if a.get("generated") and a.get("path")]
        if generated:
            self.set_generated_images(generated)

        sent = [a for a in self.message.attachments if not (a.get("generated") and a.get("path"))]
        if sent:
            chips = QHBoxLayout()
            chips.setSpacing(6)
            for att in sent:
                chips.addWidget(AttachmentChip(att))
            chips.addStretch()
            layout.addLayout(chips)

    def set_generated_images(self, attachments: List[Dict[str, Any]]):
        while self.images_layout.count():
            item = self.images_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for att in attachments:
            self.images_layout.addWidget(GeneratedImage(att["path"]))
        self.images_layout.addStretch()
        self.images_box.setVisible(bool(attachments))
        self.body.setVisible(bool(self._raw_text) or not attachments)

    def set_content(self, text: str):
        self._raw_text = text
        self.message.content = text
        self.body.setVisible(bool(text) or (self.activity.isHidden() and self.images_box.isHidden()))
        dark = is_dark_theme()
        self._show_segments(split_plot_blocks(text), dark)
        blocks = extract_code_blocks(text)
        self.copy_code_btn.setVisible(len(blocks) > 0)

    def _show_segments(self, parts, dark: bool) -> None:
        """Update the body piece by piece: unchanged text and charts keep their widgets (no flicker while streaming)."""
        from kllm.ui.plot_widgets import PlotCard

        segments = []
        for index, (kind, source) in enumerate(parts):
            current = self._segments[index] if index < len(self._segments) else None
            if current and current[0] == kind and (kind == "text" or current[1] == source):
                if kind == "text" and current[1] != source:
                    current[2].setHtml(render_markdown_html(source, dark=dark))
                segments.append((kind, source, current[2]))
                continue
            if kind == "text":
                widget = _AutoResizeBrowser()
                widget.setHtml(render_markdown_html(source, dark=dark))
            else:
                widget = PlotCard(source)
            if current:
                self.body_layout.replaceWidget(current[2], widget)
                self._discard(current[2])
            else:
                self.body_layout.addWidget(widget)
            segments.append((kind, source, widget))
        for _kind, _source, widget in self._segments[len(parts):]:
            self.body_layout.removeWidget(widget)
            self._discard(widget)
        self._segments = segments
        self.browser = next((w for k, _s, w in segments if k == "text"), self.browser)

    def _discard(self, widget: QWidget) -> None:
        widget.hide()
        if widget is not self.browser:
            widget.deleteLater()

    def set_thinking(self, text: str, live: bool = False):
        self.message.thinking = text
        self.thinking_panel.set_text(text, live=live)

    def start_activity(self, text: str):
        self.activity.start(text)
        if not self._raw_text:
            self.body.setVisible(False)

    def set_activity_text(self, text: str):
        self.activity.set_text(text)

    def stop_activity(self):
        self.activity.stop()
        self.body.setVisible(True)
        if self.message.thinking:
            self.thinking_panel.set_text(self.message.thinking)
            if self._raw_text.strip():
                self.thinking_panel.collapse()

    def set_live_stats(self, text: str):
        self.speed_lbl.setText(text)
        self.speed_pill.setVisible(bool(text))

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
    regenerate_requested = Signal()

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

        # Follow the answer only while the user is at the bottom. Scrolling up
        # pauses it; the floating button (or reaching the end again) resumes it.
        self._follow = True
        bar = self.verticalScrollBar()
        bar.valueChanged.connect(self._on_scrolled)
        bar.rangeChanged.connect(self._on_range_changed)

        self.jump_btn = QToolButton(self)
        jump_icon = breeze_icon("go-down", "arrow-down")
        if jump_icon.isNull():
            self.jump_btn.setText("\u2193")  # icon themes without go-down
        else:
            self.jump_btn.setIcon(jump_icon)
        self.jump_btn.setIconSize(QSize(18, 18))
        self.jump_btn.setFixedSize(36, 36)
        self.jump_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.jump_btn.setToolTip(_("Scroll to the end"))
        self.jump_btn.setAccessibleName(_("Scroll to the end"))
        self.jump_btn.setStyleSheet(
            "QToolButton { border: 1px solid palette(mid); border-radius: 18px;"
            " background: palette(button); }"
            "QToolButton:hover { border-color: palette(highlight); }"
        )
        self.jump_btn.clicked.connect(lambda: self.scroll_to_bottom(force=True))
        self.jump_btn.hide()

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
        QTimer.singleShot(40, lambda: self.scroll_to_bottom(force=True))

    def add_message(self, message: ChatMessage, is_last_assistant: bool = False) -> MessageCard:
        self.empty_label.setVisible(False)
        card = MessageCard(message, is_last_assistant=is_last_assistant)
        card.regenerate_requested.connect(self.regenerate_requested.emit)
        # Insert before trailing stretch
        self.cards_layout.insertWidget(self.cards_layout.count() - 1, card)
        self._cards.append(card)
        QTimer.singleShot(20, lambda: self.scroll_to_bottom(force=True))
        return card

    def clear(self):
        for card in self._cards:
            card.setParent(None)
            card.deleteLater()
        self._cards.clear()
        self.empty_label.setVisible(True)

    def is_at_bottom(self) -> bool:
        bar = self.verticalScrollBar()
        return bar.value() >= bar.maximum() - 24

    def scroll_to_bottom(self, force: bool = False):
        """Go to the end; without force, only if the user has not scrolled away."""
        if force:
            self._follow = True
        if self._follow:
            bar = self.verticalScrollBar()
            bar.setValue(bar.maximum())
        self._update_jump_button()

    def _on_scrolled(self, _value: int):
        self._follow = self.is_at_bottom()
        self._update_jump_button()

    def _on_range_changed(self, _min: int, _max: int):
        # Content grew (a streamed answer, a resized card): keep up if following.
        if self._follow:
            self.verticalScrollBar().setValue(self.verticalScrollBar().maximum())
        self._update_jump_button()

    def _update_jump_button(self):
        self.jump_btn.setVisible(not self.is_at_bottom())
        self._place_jump_button()

    def _place_jump_button(self):
        vp = self.viewport().geometry()
        x = vp.x() + (vp.width() - self.jump_btn.width()) // 2
        y = vp.y() + vp.height() - self.jump_btn.height() - 14
        self.jump_btn.move(x, y)
        self.jump_btn.raise_()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._place_jump_button()
