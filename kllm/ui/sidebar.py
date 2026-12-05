# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Conversations Sidebar for KLLM.
"""
from typing import List
from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMenu,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from kllm.core.models import Conversation
from kllm.i18n import _
from kllm.ui.theme import breeze_icon, create_tool_button


class Sidebar(QWidget):
    conversation_selected = pyqtSignal(str)
    new_conversation_requested = pyqtSignal()
    conversation_deleted = pyqtSignal(str)
    conversation_renamed = pyqtSignal(str, str)
    export_requested = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._conversations: List[Conversation] = []
        self._active_id: str = ""
        self._init_ui()

    def _init_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(6, 6, 6, 6)
        layout.setSpacing(6)

        header = QHBoxLayout()
        title = QLabel(_("Chats"))
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        header.addWidget(title)
        header.addStretch()

        self.new_btn = create_tool_button("document-new", _("New Chat (Ctrl+N)"))
        self.new_btn.clicked.connect(self.new_conversation_requested.emit)
        header.addWidget(self.new_btn)
        layout.addLayout(header)

        self.filter_edit = QLineEdit()
        self.filter_edit.setPlaceholderText(_("Filter chats..."))
        self.filter_edit.setClearButtonEnabled(True)
        self.filter_edit.addAction(
            breeze_icon("edit-find"), QLineEdit.ActionPosition.LeadingPosition
        )
        self.filter_edit.textChanged.connect(self._apply_filter)
        layout.addWidget(self.filter_edit)

        self.list_widget = QListWidget()
        self.list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list_widget.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list_widget.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self._show_context_menu)
        self.list_widget.itemClicked.connect(self._on_item_clicked)
        layout.addWidget(self.list_widget, stretch=1)

    def set_conversations(self, conversations: List[Conversation], active_id: str):
        self._conversations = conversations
        self._active_id = active_id
        self.refresh()

    def refresh(self):
        self.list_widget.blockSignals(True)
        self.list_widget.clear()
        query = self.filter_edit.text().strip().lower()
        chat_icon = breeze_icon("format-text-code", "document-edit")

        for conv in self._conversations:
            if query and query not in conv.title.lower():
                continue
            item = QListWidgetItem(chat_icon, conv.title)
            item.setData(Qt.ItemDataRole.UserRole, conv.id)
            tooltip = conv.title
            if conv.model:
                tooltip += f"\n{conv.provider}: {conv.model}"
            item.setToolTip(tooltip)
            self.list_widget.addItem(item)
            if conv.id == self._active_id:
                self.list_widget.setCurrentItem(item)
        self.list_widget.blockSignals(False)

    def _apply_filter(self, _text: str):
        self.refresh()

    def _on_item_clicked(self, item: QListWidgetItem):
        conv_id = item.data(Qt.ItemDataRole.UserRole)
        if conv_id:
            self._active_id = conv_id
            self.conversation_selected.emit(conv_id)

    def _show_context_menu(self, pos):
        item = self.list_widget.itemAt(pos)
        menu = QMenu(self)
        if not item:
            menu.addAction(
                breeze_icon("document-new"), _("New Chat"), self.new_conversation_requested.emit
            )
            menu.exec(self.list_widget.viewport().mapToGlobal(pos))
            return

        conv_id = item.data(Qt.ItemDataRole.UserRole)
        menu.addAction(
            breeze_icon("edit-rename"),
            _("Rename..."),
            lambda: self._rename_conv(conv_id, item.text()),
        )
        menu.addAction(
            breeze_icon("document-export"),
            _("Export to Markdown..."),
            lambda: self.export_requested.emit(conv_id),
        )
        menu.addSeparator()
        menu.addAction(
            breeze_icon("edit-delete"),
            _("Delete Chat"),
            lambda: self._delete_conv(conv_id, item.text()),
        )
        menu.exec(self.list_widget.viewport().mapToGlobal(pos))

    def _rename_conv(self, conv_id: str, current_title: str):
        new_title, ok = QInputDialog.getText(
            self, _("Rename Chat"), _("New title:"), text=current_title
        )
        if ok and new_title.strip():
            self.conversation_renamed.emit(conv_id, new_title.strip())

    def _delete_conv(self, conv_id: str, title: str):
        ans = QMessageBox.question(
            self,
            _("Delete Chat"),
            _("Delete the chat \u201c{title}\u201d? This cannot be undone.").format(title=title),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if ans == QMessageBox.StandardButton.Yes:
            self.conversation_deleted.emit(conv_id)
