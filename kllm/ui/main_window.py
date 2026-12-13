# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Main Window for KLLM — Native KDE Plasma Ollama & Llamafile Chat Studio.
"""
import base64
import html
import os
import time
from datetime import datetime
from typing import Any, Dict, List

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QAction, QDragEnterEvent, QDropEvent, QKeyEvent
from PySide6.QtWidgets import (
    QComboBox,
    QDoubleSpinBox,
    QFileDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMainWindow,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QSpinBox,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from kllm import HOMEPAGE, __version__
from kllm.core.models import (
    SYSTEM_PRESETS,
    ChatMessage,
    Conversation,
    match_preset,
    preset_prompt,
)
from kllm.core.attachments import (
    AttachmentError,
    build_api_messages,
    estimate_tokens,
    load_attachment,
)
from kllm.core.plot_spec import VISUALS_PROMPT
from kllm.core.storage import conversations_file, settings_file
from kllm.i18n import _
from kllm.core import cloud
from kllm.core.providers import _xdg_user_dir, check_llamafile_server
from kllm.core.storage import StorageManager
from kllm.core.workers import (
    CloudModelsWorker,
    ImageWorker,
    ChatStreamWorker,
    LlamafileProcessManager,
    ModelListWorker,
    StatusWorker,
)
from kllm.ui.chat_view import AttachmentChip, ChatView, MessageCard
from kllm.ui.cloud_dialog import CloudServicesDialog
from kllm.ui.status_indicator import ModelStatusIndicator
from kllm.ui.sidebar import Sidebar
from kllm.ui.theme import breeze_icon, create_tool_button


class PromptInput(QPlainTextEdit):
    send_triggered = Signal()
    files_dropped = Signal(list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)

    def dragEnterEvent(self, event: QDragEnterEvent):
        if event.mimeData().hasUrls() and any(u.isLocalFile() for u in event.mimeData().urls()):
            event.acceptProposedAction()
            return
        super().dragEnterEvent(event)

    def dragMoveEvent(self, event):
        if event.mimeData().hasUrls():
            event.acceptProposedAction()
            return
        super().dragMoveEvent(event)

    def dropEvent(self, event: QDropEvent):
        paths = [u.toLocalFile() for u in event.mimeData().urls() if u.isLocalFile()]
        if paths:
            event.acceptProposedAction()
            self.files_dropped.emit(paths)
            return
        super().dropEvent(event)

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                self.send_triggered.emit()
                return
        super().keyPressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(_("KLLM — Local AI Chat for KDE Plasma"))
        self.resize(1320, 840)

        self.settings: Dict[str, Any] = StorageManager.load_settings()
        self.conversations: List[Conversation] = StorageManager.load_conversations()
        self.active_conv: Conversation = self.conversations[0]

        self.ollama_models: List[Dict[str, Any]] = []
        self.llamafiles: List[Dict[str, Any]] = []
        self.llamafile_server_info: Dict[str, Any] = {"online": False, "models": []}
        # Online services: models listed per service, the last error, and the workers listing them
        self.cloud_models: Dict[str, List[Dict[str, Any]]] = {}
        self.cloud_errors: Dict[str, str] = {}
        self._cloud_workers: Dict[str, CloudModelsWorker] = {}
        self._retired_workers: set = set()

        self._stream_worker: ChatStreamWorker | None = None
        self._model_worker: ModelListWorker | None = None
        self._active_card: MessageCard | None = None
        self._stream_buffer: str = ""
        self._thinking_buffer: str = ""
        self._pending_render = False
        self._pending_attachments: List[Dict[str, Any]] = []

        # Generation progress, for the activity line and the live speed pill
        self._generating = False
        self._gen_provider = ""
        self._gen_phase = ""  # "waiting" | "thinking" | "writing"
        self._gen_start = 0.0
        self._gen_first_t = 0.0
        self._gen_chunks = 0
        self._gen_prompt_tokens = 0
        self._gen_cold_start = False

        # Engine status (polled in the background)
        self._status_worker: StatusWorker | None = None
        self._ollama_status: Dict[str, Any] = {}
        self._status_pending = False
        self._send_when_ready = False

        self.llama_manager = LlamafileProcessManager(self)
        self.llama_manager.status_changed.connect(self._on_llama_status_changed)
        self.llama_manager.log_line.connect(self._on_llama_log_line)
        self.llama_manager.crashed.connect(self._on_llama_crashed)
        self._llama_logs: List[str] = []

        self._status_timer = QTimer(self)
        self._status_timer.setInterval(4000)
        self._status_timer.timeout.connect(self._request_status)

        self._activity_timer = QTimer(self)
        self._activity_timer.setInterval(250)
        self._activity_timer.timeout.connect(self._update_activity)

        self._render_timer = QTimer(self)
        self._render_timer.setInterval(45)
        self._render_timer.timeout.connect(self._flush_stream_render)

        self._layout_save_timer = QTimer(self)
        self._layout_save_timer.setSingleShot(True)
        self._layout_save_timer.setInterval(500)
        self._layout_save_timer.timeout.connect(self._save_settings)

        self._init_ui()
        self._load_conversation(self.active_conv)
        self.refresh_models()
        self._status_timer.start()

    def _init_ui(self):
        # Menus
        menubar = self.menuBar()

        file_menu = menubar.addMenu(_("&File"))
        new_chat_act = QAction(breeze_icon("document-new"), _("&New Chat"), self)
        new_chat_act.setShortcut("Ctrl+N")
        new_chat_act.triggered.connect(self._new_conversation)
        file_menu.addAction(new_chat_act)

        export_act = QAction(breeze_icon("document-export"), _("&Export Chat (Markdown)..."), self)
        export_act.setShortcut("Ctrl+Shift+E")
        export_act.triggered.connect(lambda: self._export_markdown(self.active_conv.id))
        file_menu.addAction(export_act)

        file_menu.addSeparator()
        quit_act = QAction(breeze_icon("application-exit"), _("&Quit"), self)
        quit_act.setShortcut("Ctrl+Q")
        quit_act.triggered.connect(self.close)
        file_menu.addAction(quit_act)

        view_menu = menubar.addMenu(_("&View"))
        self.toggle_sidebar_act = QAction(breeze_icon("view-left-close"), _("Show &Chats Sidebar"), self)
        self.toggle_sidebar_act.setCheckable(True)
        self.toggle_sidebar_act.setChecked(True)
        self.toggle_sidebar_act.setShortcut("Ctrl+B")
        self.toggle_sidebar_act.triggered.connect(lambda vis: self.sidebar.setVisible(vis))
        view_menu.addAction(self.toggle_sidebar_act)

        self.toggle_params_act = QAction(breeze_icon("configure"), _("Model &Parameters"), self)
        self.toggle_params_act.setCheckable(True)
        self.toggle_params_act.setShortcut("Ctrl+P")
        self.toggle_params_act.triggered.connect(self._toggle_params_drawer)
        view_menu.addAction(self.toggle_params_act)

        self.visuals_act = QAction(breeze_icon("office-chart-line", "labplot"), _("&Formulas and Plots in Answers"), self)
        self.visuals_act.setCheckable(True)
        self.visuals_act.setChecked(bool(self.settings.get("visuals", True)))
        self.visuals_act.setToolTip(_("Tell the model it can write LaTeX formulas and interactive charts"))
        self.visuals_act.toggled.connect(self._on_visuals_toggled)
        view_menu.addAction(self.visuals_act)

        models_menu = menubar.addMenu(_("&Models"))
        refresh_act = QAction(breeze_icon("view-refresh"), _("&Refresh Ollama and Llamafiles"), self)
        refresh_act.setShortcut("F5")
        refresh_act.triggered.connect(self.refresh_models)
        models_menu.addAction(refresh_act)

        add_llama_act = QAction(breeze_icon("document-open"), _("Add &Llamafile..."), self)
        add_llama_act.triggered.connect(self._pick_llamafile)
        models_menu.addAction(add_llama_act)

        self.switch_llama_menu = models_menu.addMenu(
            breeze_icon("exchange-positions", "system-run"), _("&Switch Llamafile")
        )
        self.switch_llama_menu.aboutToShow.connect(self._fill_switch_menu)

        models_menu.addSeparator()
        cloud_act = QAction(breeze_icon("folder-cloud", "network-workgroup"), _("&Online Services..."), self)
        cloud_act.setToolTip(_("Add an API key for Gemini, Cloudflare or an OpenAI-compatible service"))
        cloud_act.triggered.connect(lambda: self._open_cloud_dialog())
        models_menu.addAction(cloud_act)

        help_menu = menubar.addMenu(_("&Help"))
        about_act = QAction(breeze_icon("help-about"), _("&About KLLM"), self)
        about_act.triggered.connect(self._show_about)
        help_menu.addAction(about_act)

        # Main splitter: drag the divider to adjust the chat list and workspace widths.
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.main_splitter.setObjectName("mainSplitter")
        self.main_splitter.setHandleWidth(5)
        self.main_splitter.setStyleSheet(
            "QSplitter#mainSplitter::handle { background: transparent; border: none; }"
            "QSplitter#mainSplitter::handle:hover { background: palette(midlight); }"
        )
        self.main_splitter.setChildrenCollapsible(False)

        # Left: Sidebar
        self.sidebar = Sidebar()
        self.sidebar.setMinimumWidth(180)
        self.sidebar.set_conversations(self.conversations, self.active_conv.id)
        self.sidebar.conversation_selected.connect(self._on_conv_selected)
        self.sidebar.new_conversation_requested.connect(self._new_conversation)
        self.sidebar.conversation_deleted.connect(self._on_conv_deleted)
        self.sidebar.conversation_renamed.connect(self._on_conv_renamed)
        self.sidebar.export_requested.connect(self._export_markdown)
        self.main_splitter.addWidget(self.sidebar)

        # Right: Chat Workspace
        workspace = QWidget()
        ws_layout = QVBoxLayout(workspace)
        ws_layout.setContentsMargins(6, 6, 6, 6)
        ws_layout.setSpacing(6)

        # Keep selectors on their own row so narrow windows do not crush their icons/text.
        top_bar = QVBoxLayout()
        top_bar.setSpacing(4)

        selector_row = QHBoxLayout()
        selector_row.setSpacing(6)
        selector_row.addWidget(QLabel(_("Engine:")))
        self.provider_combo = QComboBox()
        self.provider_combo.addItem(breeze_icon("network-server"), "Ollama", "ollama")
        self.provider_combo.addItem(breeze_icon("system-run"), "Llamafile", "llamafile")
        self._fill_cloud_providers()
        self.provider_combo.setMinimumWidth(105)
        self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        selector_row.addWidget(self.provider_combo)

        selector_row.addWidget(QLabel(_("Model:")))
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(120)
        self.model_combo.setMinimumContentsLength(8)
        self.model_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        self.model_combo.currentIndexChanged.connect(self._on_model_changed)
        selector_row.addWidget(self.model_combo, stretch=1)

        self.refresh_btn = create_tool_button("view-refresh", _("Refresh model list (F5)"))
        self.refresh_btn.clicked.connect(self.refresh_models)
        selector_row.addWidget(self.refresh_btn)
        top_bar.addLayout(selector_row)

        options_row = QHBoxLayout()
        options_row.setSpacing(6)

        self.llama_start_btn = create_tool_button(
            "system-run", _("Start the selected Llamafile server"), text=_("Start")
        )
        self.llama_start_btn.clicked.connect(self._toggle_llamafile_server)
        self.llama_start_btn.setVisible(False)
        options_row.addWidget(self.llama_start_btn)

        self.llama_add_btn = create_tool_button(
            "document-open", _("Add a .llamafile from this computer")
        )
        self.llama_add_btn.clicked.connect(self._pick_llamafile)
        self.llama_add_btn.setVisible(False)
        options_row.addWidget(self.llama_add_btn)

        self.think_btn = create_tool_button(
            "games-hint",
            "",
            "help-hint",
            text=_("Reasoning"),
            checkable=True,
        )
        self.think_btn.toggled.connect(self._on_think_toggled)
        self.think_btn.setVisible(False)
        options_row.addWidget(self.think_btn)

        self.status_indicator = ModelStatusIndicator()
        self.status_indicator.setMinimumWidth(100)
        options_row.addWidget(self.status_indicator)
        options_row.addStretch(1)

        options_row.addWidget(QLabel(_("Profile:")))
        self.preset_combo = QComboBox()
        self.preset_combo.setMinimumWidth(110)
        self.preset_combo.setMinimumContentsLength(8)
        self.preset_combo.setSizeAdjustPolicy(
            QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon
        )
        for preset_id, name, _prompt in SYSTEM_PRESETS:
            self.preset_combo.addItem(_(name), preset_id)
        self.preset_combo.addItem(_("Custom"), "")
        self.preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        options_row.addWidget(self.preset_combo, stretch=1)

        self.config_btn = create_tool_button(
            "configure", _("Model parameters and connections (Ctrl+P)"), checkable=True
        )
        self.config_btn.toggled.connect(self._toggle_params_drawer)
        options_row.addWidget(self.config_btn)
        top_bar.addLayout(options_row)
        ws_layout.addLayout(top_bar)

        # Collapsible Parameters Drawer
        self.params_frame = QFrame()
        self.params_frame.setFrameShape(QFrame.Shape.StyledPanel)
        params_layout = QVBoxLayout(self.params_frame)
        params_layout.setContentsMargins(8, 8, 8, 8)
        params_layout.setSpacing(6)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel(_("Ollama URL:")))
        self.ollama_url_edit = QLineEdit(self.settings.get("ollama_url", "http://localhost:11434"))
        self.ollama_url_edit.editingFinished.connect(self._save_settings)
        row1.addWidget(self.ollama_url_edit, stretch=1)

        row1.addWidget(QLabel(_("Llamafile port:")))
        self.llama_port_spin = QSpinBox()
        self.llama_port_spin.setRange(1024, 65535)
        self.llama_port_spin.setValue(int(self.settings.get("llamafile_port", 8080)))
        self.llama_port_spin.valueChanged.connect(self._save_settings)
        row1.addWidget(self.llama_port_spin)

        row1.addWidget(QLabel(_("Temperature:")))
        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 2.0)
        self.temp_spin.setSingleStep(0.1)
        self.temp_spin.setValue(self.active_conv.temperature)
        self.temp_spin.valueChanged.connect(self._on_params_changed)
        row1.addWidget(self.temp_spin)

        row1.addWidget(QLabel(_("Max tokens:")))
        self.max_tokens_spin = QSpinBox()
        self.max_tokens_spin.setRange(128, 32768)
        self.max_tokens_spin.setSingleStep(256)
        self.max_tokens_spin.setValue(self.active_conv.max_tokens)
        self.max_tokens_spin.valueChanged.connect(self._on_params_changed)
        row1.addWidget(self.max_tokens_spin)
        params_layout.addLayout(row1)

        params_layout.addWidget(QLabel(_("System prompt:")))
        self.sys_prompt_edit = QPlainTextEdit(self.active_conv.system_prompt)
        self.sys_prompt_edit.setFixedHeight(64)
        self.sys_prompt_edit.textChanged.connect(self._on_sys_prompt_edited)
        params_layout.addWidget(self.sys_prompt_edit)

        self.params_frame.setVisible(False)
        ws_layout.addWidget(self.params_frame)

        # Chat Timeline
        self.chat_view = ChatView()
        self.chat_view.regenerate_requested.connect(self._regenerate_last)
        ws_layout.addWidget(self.chat_view, stretch=1)

        # Bottom Prompt Composer
        composer_frame = QFrame()
        composer_frame.setFrameShape(QFrame.Shape.StyledPanel)
        comp_layout = QVBoxLayout(composer_frame)
        comp_layout.setContentsMargins(6, 6, 6, 6)
        comp_layout.setSpacing(6)

        self.prompt_edit = PromptInput()
        self.prompt_edit.setPlaceholderText(
            _(
                "Ask a question, request code or paste an error... "
                "(Enter sends, Shift+Enter adds a new line)"
            )
        )
        self.prompt_edit.setFixedHeight(86)
        self.prompt_edit.send_triggered.connect(self._send_message)
        self.prompt_edit.files_dropped.connect(self._add_attachments)

        self.attach_bar = QWidget()
        self.attach_bar_layout = QHBoxLayout(self.attach_bar)
        self.attach_bar_layout.setContentsMargins(0, 0, 0, 0)
        self.attach_bar_layout.setSpacing(6)
        self.attach_bar.setVisible(False)
        comp_layout.addWidget(self.attach_bar)
        comp_layout.addWidget(self.prompt_edit)

        comp_actions = QHBoxLayout()
        self.attach_btn = QPushButton(_("Attach Files"))
        self.attach_btn.setToolTip(
            _("Text, code, PDF, office documents and images. You can also drop files on the message box.")
        )
        self.attach_btn.setIcon(breeze_icon("mail-attachment", "document-open"))
        self.attach_btn.clicked.connect(self._attach_file)
        comp_actions.addWidget(self.attach_btn)

        comp_actions.addStretch()

        self.stop_btn = QPushButton(_("Stop"))
        self.stop_btn.setIcon(breeze_icon("process-stop", "dialog-cancel"))
        self.stop_btn.setVisible(False)
        self.stop_btn.clicked.connect(self._stop_streaming)
        comp_actions.addWidget(self.stop_btn)

        self.send_btn = QPushButton(_("Send"))
        self.send_btn.setIcon(breeze_icon("document-send", "media-playback-start"))
        self.send_btn.setMinimumWidth(100)
        self.send_btn.clicked.connect(self._send_message)
        comp_actions.addWidget(self.send_btn)

        comp_layout.addLayout(comp_actions)
        ws_layout.addWidget(composer_frame)

        workspace.setMinimumWidth(420)
        self.main_splitter.addWidget(workspace)
        try:
            saved_sidebar_width = int(self.settings.get("sidebar_width", 240))
        except (TypeError, ValueError):
            saved_sidebar_width = 240
        max_sidebar_width = max(180, self.width() - 420)
        sidebar_width = min(max(saved_sidebar_width, 180), max_sidebar_width)
        self.main_splitter.setSizes([sidebar_width, max(420, self.width() - sidebar_width)])
        handle = self.main_splitter.handle(1)
        handle.setCursor(Qt.CursorShape.SplitHCursor)
        handle.setToolTip(_("Drag to resize the chat list and conversation area"))
        handle.setAccessibleName(_("Chat list and conversation area divider"))
        self.main_splitter.splitterMoved.connect(self._on_splitter_moved)
        self.setCentralWidget(self.main_splitter)

        self.statusBar().showMessage(_("Ready"))

    def _on_visuals_toggled(self, checked: bool):
        self.settings["visuals"] = checked
        StorageManager.save_settings(self.settings)

    def _toggle_params_drawer(self, checked: bool):
        self.params_frame.setVisible(checked)
        self.config_btn.blockSignals(True)
        self.config_btn.setChecked(checked)
        self.config_btn.blockSignals(False)
        self.toggle_params_act.blockSignals(True)
        self.toggle_params_act.setChecked(checked)
        self.toggle_params_act.blockSignals(False)

    def refresh_models(self):
        provider = self.provider_combo.currentData() or ""
        if cloud.is_cloud(provider):
            self.cloud_models.pop(provider, None)
            self.cloud_errors.pop(provider, None)
            self._populate_model_combo()
        ollama_url = self.ollama_url_edit.text().strip() or "http://localhost:11434"
        llama_port = self.llama_port_spin.value()
        llama_url = f"http://127.0.0.1:{llama_port}"
        extra = self.settings.get("llamafile_paths", [])

        self.statusBar().showMessage(_("Looking for Ollama models and llamafiles..."), 2000)
        self._model_worker = ModelListWorker(ollama_url, llama_url, extra)
        self._model_worker.models_loaded.connect(self._on_models_loaded)
        self._model_worker.error.connect(lambda err: self.statusBar().showMessage(err, 4000))
        self._model_worker.start()

    def _on_models_loaded(self, ollama_models: list, llamafiles: list, server_info: dict):
        self.ollama_models = ollama_models
        self.llamafiles = llamafiles
        self.llamafile_server_info = server_info
        self._populate_model_combo()

        o_count = len(ollama_models)
        l_count = len(llamafiles)
        text = _("Ollama models: {ollama} | Llamafiles found: {llamafiles}").format(
            ollama=o_count, llamafiles=l_count
        )
        if server_info.get("online"):
            text += " | " + _("Llamafile server running")
        self.statusBar().showMessage(text, 4000)

    def _populate_model_combo(self):
        provider = self.provider_combo.currentData()
        is_llama = provider == "llamafile"
        self.llama_start_btn.setVisible(is_llama)
        self.llama_add_btn.setVisible(is_llama)

        self.model_combo.blockSignals(True)
        self.model_combo.clear()

        target_model = self.active_conv.model or self.settings.get("last_model", "")
        selected_idx = 0

        if cloud.is_cloud(provider):
            selected_idx = self._fill_cloud_models(provider, target_model)
        elif not is_llama:
            ico = breeze_icon("network-server")
            if not self.ollama_models:
                self.model_combo.addItem(_("No Ollama models found"), "")
            for i, m in enumerate(self.ollama_models):
                name = m["name"]
                parts = [p for p in (m.get("param_size"), f"{m['size_gb']} GB" if m.get("size_gb") else "") if p]
                caps = m.get("capabilities") or []
                if "thinking" in caps:
                    parts.append(_("reasoning"))
                if "vision" in caps:
                    parts.append(_("vision"))
                meta = f" ({', '.join(parts)})" if parts else ""
                self.model_combo.addItem(ico, f"{name}{meta}", name)
                if name == target_model:
                    selected_idx = i
        else:
            ico = breeze_icon("system-run")
            running_path = self.llama_manager.current_path if self.llama_manager.is_running() else ""
            if self.llamafile_server_info.get("online") and not running_path:
                # A server KLLM did not start (from a terminal, for example)
                srv_models = self.llamafile_server_info.get("models") or ["llamafile"]
                for m_name in srv_models:
                    self.model_combo.addItem(
                        breeze_icon("dialog-ok-apply"), _("[Running] {model}").format(model=m_name), f"server:{m_name}"
                    )
            for i, lf in enumerate(self.llamafiles):
                label = f"{lf['name']} ({lf['size_mb']} MB)"
                if lf["path"] == running_path:
                    label += " \u2014 " + _("running")
                    self.model_combo.addItem(breeze_icon("media-playback-start", "dialog-ok-apply"), label, lf["path"])
                else:
                    self.model_combo.addItem(ico, label, lf["path"])
                if lf["path"] == target_model or lf["name"] == target_model:
                    selected_idx = self.model_combo.count() - 1
            if self.model_combo.count() == 0:
                self.model_combo.addItem(_("No .llamafile found (use the Add button)"), "")

        self.model_combo.setCurrentIndex(selected_idx)
        self.model_combo.blockSignals(False)
        self._sync_conv_model()
        self._update_llama_button()
        self._update_think_button()
        self._update_indicator()
        self._request_status()

    def _on_provider_changed(self):
        provider = self.provider_combo.currentData()
        if provider == "__cloud__":
            # "Add Online Service...": back to the engine in use, and the dialog opens
            self.provider_combo.blockSignals(True)
            self.provider_combo.setCurrentIndex(max(0, self.provider_combo.findData(self.active_conv.provider)))
            self.provider_combo.blockSignals(False)
            QTimer.singleShot(0, self._open_cloud_dialog)
            return
        self.active_conv.provider = provider
        self.settings["last_provider"] = provider
        self._populate_model_combo()
        self._save_all()

    def _on_model_changed(self):
        self._sync_conv_model()
        self._update_llama_button()
        self._update_think_button()
        self._ollama_status = {}
        self._update_indicator()
        self._request_status()
        self._save_all()

    def _sync_conv_model(self):
        data = self.model_combo.currentData() or ""
        if data:
            self.active_conv.model = data
            self.settings["last_model"] = data

    # ------------------------------------------------------------ online services
    def _fill_cloud_providers(self):
        """Configured online services as engines, plus the entry that opens the Online Services dialog."""
        combo = self.provider_combo
        for index in range(combo.count() - 1, 1, -1):
            combo.removeItem(index)
        for name in cloud.configured(self.settings):
            label = _("OpenAI-compatible") if name == "openai" else cloud.SERVICES[name].name
            combo.addItem(breeze_icon("folder-cloud", "network-workgroup"), label, name)
        combo.addItem(breeze_icon("list-add"), _("Add Online Service..."), "__cloud__")

    def _cloud_model(self, provider: str, model_id: str) -> Dict[str, Any] | None:
        return next((m for m in self.cloud_models.get(provider, []) if m["id"] == model_id), None)

    def _fill_cloud_models(self, provider: str, target: str) -> int:
        """Items of the model list for an online service; returns the index to select."""
        models = self.cloud_models.get(provider)
        if models is None:
            if provider in self.cloud_errors:
                self.model_combo.addItem(breeze_icon("dialog-error"), _("Could not list the models"), "")
                self.model_combo.setItemData(0, self.cloud_errors[provider], Qt.ItemDataRole.ToolTipRole)
            else:
                self.model_combo.addItem(_("Loading models..."), "")
                self._load_cloud_models(provider)
            return 0
        if not models:
            self.model_combo.addItem(_("This service has no models for this key"), "")
            return 0
        chat_icon = breeze_icon("folder-cloud", "network-workgroup")
        image_icon = breeze_icon("image-x-generic")
        selected = 0
        for m in models:
            if m["kind"] == "image":
                label = _("{model} — creates images").format(model=m["label"])
            else:
                label = m["label"] + (
                    f" ({_('vision')})" if m.get("vision") and provider in ("cloudflare", "ollama-api") else ""
                )
            self.model_combo.addItem(image_icon if m["kind"] == "image" else chat_icon, label, m["id"])
            self.model_combo.setItemData(self.model_combo.count() - 1, m["id"], Qt.ItemDataRole.ToolTipRole)
            if m["id"] == target:
                selected = self.model_combo.count() - 1
        return selected

    def _load_cloud_models(self, provider: str):
        worker = self._cloud_workers.get(provider)
        if worker and worker.isRunning():
            return
        worker = CloudModelsWorker(provider, self.settings)
        worker.loaded.connect(self._on_cloud_models)
        worker.failed.connect(self._on_cloud_failed)
        self._cloud_workers[provider] = worker
        worker.start()

    def _on_cloud_models(self, provider: str, models: list):
        self.cloud_models[provider] = models
        self.cloud_errors.pop(provider, None)
        if self.provider_combo.currentData() == provider:
            self._populate_model_combo()

    def _on_cloud_failed(self, provider: str, message: str):
        self.cloud_errors[provider] = message
        if self.provider_combo.currentData() == provider:
            self._populate_model_combo()
            self.statusBar().showMessage(message, 8000)

    def _open_cloud_dialog(self, current: str = ""):
        provider = self.provider_combo.currentData() or ""
        dialog = CloudServicesDialog(self.settings, self, current or (provider if cloud.is_cloud(provider) else ""))
        dialog.services_changed.connect(self._on_services_changed)
        dialog.exec()

    def _on_services_changed(self, provider: str, models: list):
        if models:
            self.cloud_models[provider] = models
            self.cloud_errors.pop(provider, None)
        else:
            self.cloud_models.pop(provider, None)
            self.cloud_errors.pop(provider, None)
        current = self.provider_combo.currentData()
        self.provider_combo.blockSignals(True)
        self._fill_cloud_providers()
        # A service just set up becomes the engine; a removed one gives way to Ollama
        target = provider if models else (current if self.provider_combo.findData(current) >= 0 else "ollama")
        self.provider_combo.setCurrentIndex(max(0, self.provider_combo.findData(target)))
        self.provider_combo.blockSignals(False)
        self._on_provider_changed()

    def _show_generation_error(self, model: str, message: str):
        msg = ChatMessage(role="assistant", content=f"> **{_('Error:')}** {message}", model=model)
        self.active_conv.messages.append(msg)
        self.chat_view.add_message(msg, is_last_assistant=True)
        self._save_all()

    @staticmethod
    def _pictures_dir() -> str:
        base = _xdg_user_dir("XDG_PICTURES_DIR") or os.path.expanduser("~/Pictures")
        return os.path.join(base, "KLLM")

    def _start_image(self, provider: str, values: Dict[str, str], model: Dict[str, Any]):
        """Create an image with an online image model, from the last message (and its pictures)."""
        last_user = next((m for m in reversed(self.active_conv.messages) if m.role == "user"), None)
        prompt = (last_user.content if last_user else "").strip()
        images = [{"mime": a.get("mime", "image/png"), "data": a["data"]}
                  for a in (last_user.attachments if last_user else []) if a.get("kind") == "image" and a.get("data")]
        if provider == "gemini" and model.get("api") == "gemini" and not images:
            # Gemini image models edit pictures: "now make the sky purple" changes the last image created here
            previous = next((a for m in reversed(self.active_conv.messages) for a in reversed(m.attachments)
                             if a.get("generated") and a.get("path") and os.path.exists(a["path"])), None)
            if previous:
                with open(previous["path"], "rb") as fh:
                    images = [{"mime": previous.get("mime", "image/png"), "data": base64.b64encode(fh.read()).decode()}]

        assistant_msg = ChatMessage(role="assistant", content="", model=model["id"])
        self.active_conv.messages.append(assistant_msg)
        self._active_card = self.chat_view.add_message(assistant_msg, is_last_assistant=True)
        self._stream_buffer = ""
        self._thinking_buffer = ""
        self._gen_provider = provider
        self._gen_phase = "image"
        self._gen_start = time.monotonic()
        self._gen_first_t = 0.0
        self._gen_chunks = 0
        self._gen_cold_start = False

        self._stream_worker = ImageWorker(provider, values, model, prompt, images)
        self._stream_worker.done.connect(self._on_image_done)
        self._stream_worker.error.connect(self._on_stream_error)
        self._stream_worker.start()
        self._set_generating(True)
        self._active_card.start_activity(self._activity_text())
        self._activity_timer.start()

    def _on_image_done(self, images: list, text: str):
        if not self._generating:
            return
        self._activity_timer.stop()
        folder = self._pictures_dir()
        saved: List[Dict[str, Any]] = []
        try:
            os.makedirs(folder, exist_ok=True)
            stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
            for index, img in enumerate(images):
                mime = img.get("mime", "image/png")
                ext = {"image/jpeg": "jpg", "image/webp": "webp"}.get(mime, "png")
                name = f"kllm-{stamp}{f'-{index + 1}' if len(images) > 1 else ''}.{ext}"
                path = os.path.join(folder, name)
                data = base64.b64decode(img["data"])
                with open(path, "wb") as fh:
                    fh.write(data)
                saved.append({"name": name, "kind": "image", "mime": mime, "path": path, "bytes": len(data),
                              "generated": True})
        except (OSError, ValueError) as e:
            self._on_stream_error(_("Could not save the image: {error}").format(error=e))
            return
        secs = time.monotonic() - self._gen_start
        if self._active_card:
            msg = self._active_card.message
            msg.attachments = saved
            msg.duration_ms = round(secs * 1000)
            self._active_card.stop_activity()
            self._active_card.set_content(text)
            self._active_card.set_generated_images(saved)
            self.chat_view.scroll_to_bottom()
        self.active_conv.updated_at = datetime.now().isoformat(timespec="seconds")
        self._set_generating(False)
        self._save_all()
        self.statusBar().showMessage(
            _("Image created in {secs} s and saved in {folder}").format(secs=f"{secs:.0f}", folder=folder), 8000)

    # ------------------------------------------------------------ llamafile
    def _selected_llamafile_path(self) -> str:
        data = self.model_combo.currentData() or ""
        if self.provider_combo.currentData() != "llamafile" or data.startswith("server:"):
            return ""
        return data

    def _needs_switch(self) -> bool:
        """A llamafile runs, and the user picked a different one."""
        selected = self._selected_llamafile_path()
        current = self.llama_manager.current_path
        return bool(self.llama_manager.is_running() and selected and current and selected != current)

    def _update_llama_button(self):
        btn = self.llama_start_btn
        if self._needs_switch():
            btn.setText(_("Switch"))
            btn.setIcon(breeze_icon("exchange-positions", "view-refresh"))
            btn.setToolTip(
                _("Stop {current} and start {new}").format(
                    current=os.path.basename(self.llama_manager.current_path),
                    new=os.path.basename(self._selected_llamafile_path()),
                )
            )
        elif self.llama_manager.is_running():
            btn.setText(_("Stop"))
            btn.setIcon(breeze_icon("process-stop"))
            btn.setToolTip(_("Stop the Llamafile server"))
        else:
            btn.setText(_("Start"))
            btn.setIcon(breeze_icon("system-run"))
            btn.setToolTip(_("Start the selected Llamafile server"))

    def _toggle_llamafile_server(self):
        if self._needs_switch():
            self._start_llamafile(self._selected_llamafile_path())
            return
        if self.llama_manager.is_running():
            self._send_when_ready = False
            self.llama_manager.stop_llamafile()
            return
        data = self._selected_llamafile_path()
        if not data:
            if self.llamafiles:
                data = self.llamafiles[0]["path"]
            else:
                self._pick_llamafile()
                return
        self._start_llamafile(data)

    def _start_llamafile(self, path: str):
        """Start `path`, stopping the llamafile that runs now, if any."""
        self._llama_logs.clear()
        self.llamafile_server_info = {"online": False, "loading": True, "models": []}
        self.llama_manager.start_llamafile(path, port=self.llama_port_spin.value())

    def _fill_switch_menu(self):
        menu = self.switch_llama_menu
        menu.clear()
        if not self.llamafiles:
            act = menu.addAction(_("No .llamafile found (use the Add button)"))
            act.setEnabled(False)
            return
        running = self.llama_manager.current_path if self.llama_manager.is_running() else ""
        for lf in self.llamafiles:
            act = menu.addAction(breeze_icon("system-run"), f"{lf['name']} ({lf['size_mb']} MB)")
            act.setCheckable(True)
            act.setChecked(lf["path"] == running)
            act.triggered.connect(lambda _checked=False, p=lf["path"]: self._switch_to_llamafile(p))

    def _switch_to_llamafile(self, path: str):
        if self.provider_combo.currentData() != "llamafile":
            self.provider_combo.setCurrentIndex(self.provider_combo.findData("llamafile"))
        self.active_conv.model = path
        idx = self.model_combo.findData(path)
        if idx >= 0:
            self.model_combo.setCurrentIndex(idx)
        if self.llama_manager.is_running() and self.llama_manager.current_path == path:
            return
        self._start_llamafile(path)

    def _on_llama_status_changed(self, running: bool, message: str):
        self.statusBar().showMessage(message, 5000)
        if running:
            self.llamafile_server_info = {"online": False, "loading": True, "models": []}
            self._status_timer.setInterval(1000)
            # The signal comes just before the process starts; refresh once it has.
            QTimer.singleShot(0, self._populate_model_combo)
        else:
            self.llamafile_server_info = {"online": False, "loading": False, "models": []}
            self._status_timer.setInterval(4000)
            self._populate_model_combo()

    # ------------------------------------------------------------ thinking
    def _thinking_mode(self) -> str:
        """"toggle", "always" or "none" for the selected model."""
        provider = self.provider_combo.currentData()
        model = self.model_combo.currentData() or ""
        if provider == "ollama-api":
            model_info = self._cloud_model(provider, model) or {}
            return "toggle" if model_info.get("thinking") else "none"
        if cloud.is_cloud(provider):
            return "none"
        if provider == "ollama":
            info = next((m for m in self.ollama_models if m["name"] == model), {})
            return "toggle" if "thinking" in (info.get("capabilities") or []) else "none"
        if not self.llamafile_server_info.get("online") or self._needs_switch():
            return "none"
        return self.llamafile_server_info.get("thinking", "none")

    def _think_key(self) -> str:
        provider = self.provider_combo.currentData() or ""
        model = self.model_combo.currentData() or ""
        if provider == "llamafile":
            model = os.path.basename(model.removeprefix("server:"))
        return f"{provider}:{model}"

    def _think_enabled(self) -> bool:
        return bool(self.settings.get("thinking", {}).get(self._think_key(), True))

    def _update_think_button(self):
        mode = self._thinking_mode()
        btn = self.think_btn
        btn.setVisible(mode in ("toggle", "always"))
        btn.blockSignals(True)
        if mode == "always":
            btn.setChecked(True)
            btn.setEnabled(False)
            btn.setToolTip(_("This model always reasons before answering; it cannot be turned off."))
        else:
            btn.setEnabled(not self._generating)
            btn.setChecked(self._think_enabled())
            btn.setToolTip(
                _("Let the model reason before answering: slower, usually better for hard questions. "
                  "Turn it off for quick answers.")
            )
        btn.blockSignals(False)

    def _on_think_toggled(self, checked: bool):
        prefs = self.settings.setdefault("thinking", {})
        prefs[self._think_key()] = checked
        StorageManager.save_settings(self.settings)
        self.statusBar().showMessage(
            _("Reasoning turned on") if checked else _("Reasoning turned off"), 2500
        )

    def _on_llama_crashed(self, exit_code: int):
        self._send_when_ready = False
        tail = "\n".join(self._llama_logs[-10:])
        text = _("The Llamafile server stopped unexpectedly (exit code {code}).").format(
            code=exit_code
        )
        if tail:
            text += "\n\n" + _("Last lines of the log:") + "\n" + tail
        QMessageBox.warning(self, _("Llamafile Stopped"), text)

    def _on_llama_log_line(self, line: str):
        self._llama_logs.append(line)
        if len(self._llama_logs) > 50:
            self._llama_logs = self._llama_logs[-50:]
        if "listening" in line.lower():
            self._request_status()

    # ------------------------------------------------------------ engine status
    def _llamafile_url(self) -> str:
        return f"http://127.0.0.1:{self.llama_port_spin.value()}"

    def _ollama_url(self) -> str:
        return self.ollama_url_edit.text().strip() or "http://localhost:11434"

    def _request_status(self):
        """Check the selected engine in a background thread (never blocks the window)."""
        if self._status_worker and self._status_worker.isRunning():
            self._status_pending = True
            return
        provider = self.provider_combo.currentData() or "ollama"
        model = self.model_combo.currentData() or ""
        if cloud.is_cloud(provider):
            self._update_indicator()
            return
        self._status_worker = StatusWorker(provider, self._ollama_url(), model, self._llamafile_url())
        self._status_worker.status_ready.connect(self._on_status_ready)
        self._status_worker.finished.connect(self._on_status_worker_done)
        self._status_worker.start()

    def _on_status_worker_done(self):
        if self._status_pending:
            self._status_pending = False
            QTimer.singleShot(0, self._request_status)

    def _on_status_ready(self, info: dict):
        provider = self.provider_combo.currentData() or "ollama"
        if info.get("provider") != provider:
            return
        if provider == "ollama":
            if info.get("model") != (self.model_combo.currentData() or ""):
                return
            self._ollama_status = info
        else:
            was_online = self.llamafile_server_info.get("online")
            old_mode = self.llamafile_server_info.get("thinking")
            self.llamafile_server_info = info
            if info.get("thinking") != old_mode:
                self._update_think_button()
            if info.get("online") and not was_online:
                self._status_timer.setInterval(4000)
                self._populate_model_combo()
                self.statusBar().showMessage(
                    _("Llamafile server ready on port {port}.").format(port=self.llama_port_spin.value()),
                    4000,
                )
                if self._send_when_ready:
                    self._send_when_ready = False
                    QTimer.singleShot(0, self._send_message)
        self._update_indicator()

    def _update_indicator(self):
        ind = self.status_indicator
        provider = self.provider_combo.currentData() or "ollama"
        model = self.model_combo.currentData() or ""
        if self._generating:
            if self._gen_phase == "image":
                ind.set_state("busy", _("Creating the image..."))
            elif self._gen_phase == "waiting" and self._gen_cold_start:
                ind.set_state("loading", _("Loading model into memory..."))
            elif self._gen_phase == "thinking":
                ind.set_state("busy", _("Thinking..."))
            elif self._gen_phase == "writing":
                ind.set_state("busy", _("Writing..."))
            else:
                ind.set_state("busy", _("Reading the prompt..."))
            return

        if cloud.is_cloud(provider):
            service = cloud.SERVICES[provider].name
            if provider in self.cloud_errors:
                ind.set_state("offline", _("Service error"), self.cloud_errors[provider])
            elif provider not in self.cloud_models:
                ind.set_state("loading", _("Connecting..."), _("Listing the models of {service}.").format(service=service))
            elif not model:
                ind.set_state("stopped", _("No model"))
            else:
                kind = (self._cloud_model(provider, model) or {}).get("kind")
                tip = _("{service}: {model}. Messages go to the internet.").format(service=service, model=model)
                ind.set_state("ready", _("Online, creates images") if kind == "image" else _("Online"), tip)
            return

        if provider == "ollama":
            st = self._ollama_status
            if not model:
                ind.set_state("stopped", _("No model"))
            elif not st:
                ind.set_state("idle", _("Checking..."))
            elif not st.get("online"):
                ind.set_state(
                    "offline",
                    _("Ollama offline"),
                    _("Ollama is not answering at {url}.").format(url=self._ollama_url()),
                )
            elif st.get("loaded"):
                info = st.get("info", {})
                tip = _("{model} is loaded in memory ({size} GB, {gpu}% on the GPU).").format(
                    model=model, size=info.get("size_gb", 0), gpu=info.get("gpu_percent", 0)
                )
                ind.set_state("ready", _("Loaded in memory"), tip)
            else:
                others = [r["name"] for r in st.get("running", [])]
                tip = _("Ollama loads the model when you send the first message; that can take a while.")
                if others:
                    tip += "\n" + _("In memory now: {models}").format(models=", ".join(others))
                ind.set_state("idle", _("Not loaded"), tip)
            return

        info = self.llamafile_server_info
        if info.get("online"):
            names = ", ".join(info.get("models") or [])
            ind.set_state(
                "ready",
                _("Server ready"),
                _("Llamafile server on port {port}: {models}").format(
                    port=self.llama_port_spin.value(), models=names
                ),
            )
        elif self.llama_manager.is_running() or info.get("loading"):
            ind.set_state(
                "loading",
                _("Loading model..."),
                _("The Llamafile server is starting and loading the model into memory."),
            )
        else:
            ind.set_state("stopped", _("Stopped"), _("Click \u201cStart\u201d to run the selected Llamafile."))

    def _pick_llamafile(self):
        path, _selected_filter = QFileDialog.getOpenFileName(
            self,
            _("Select a Llamafile"),
            os.path.expanduser("~"),
            _("Llamafiles (*.llamafile);;All files (*)"),
        )
        if path:
            paths = self.settings.get("llamafile_paths", [])
            if path not in paths:
                paths.append(path)
                self.settings["llamafile_paths"] = paths
                StorageManager.save_settings(self.settings)
            self.provider_combo.setCurrentIndex(1)
            self.active_conv.model = path
            self.refresh_models()

    def _on_preset_changed(self, _index: int):
        preset_id = self.preset_combo.currentData()
        if preset_id:
            prompt = preset_prompt(preset_id)
            self.sys_prompt_edit.blockSignals(True)
            self.sys_prompt_edit.setPlainText(prompt)
            self.sys_prompt_edit.blockSignals(False)
            self.active_conv.system_prompt = prompt
            self._save_all()

    def _sync_preset_combo(self, prompt: str):
        idx = self.preset_combo.findData(match_preset(prompt) or "")
        self.preset_combo.blockSignals(True)
        self.preset_combo.setCurrentIndex(max(idx, 0))
        self.preset_combo.blockSignals(False)

    def _on_sys_prompt_edited(self):
        txt = self.sys_prompt_edit.toPlainText()
        self.active_conv.system_prompt = txt
        self._sync_preset_combo(txt)
        self._save_all()

    def _on_params_changed(self):
        self.active_conv.temperature = self.temp_spin.value()
        self.active_conv.max_tokens = self.max_tokens_spin.value()
        self._save_all()

    def _on_splitter_moved(self, position: int, _index: int):
        """Debounces persistence of the user's chat-list width."""
        if position > 0:
            self.settings["sidebar_width"] = position
            self._layout_save_timer.start()

    def _save_settings(self):
        sizes = self.main_splitter.sizes()
        if sizes and sizes[0] > 0:
            self.settings["sidebar_width"] = sizes[0]
        self.settings["ollama_url"] = self.ollama_url_edit.text().strip() or "http://localhost:11434"
        self.settings["llamafile_port"] = self.llama_port_spin.value()
        self.settings["llamafile_url"] = f"http://127.0.0.1:{self.llama_port_spin.value()}"
        StorageManager.save_settings(self.settings)

    def _attach_file(self):
        paths, _selected_filter = QFileDialog.getOpenFileNames(
            self,
            _("Attach Files"),
            os.path.expanduser("~"),
            _("Supported files (*.txt *.md *.py *.js *.ts *.json *.c *.cpp *.h *.java *.rs *.go *.sh *.html *.css *.xml *.yaml *.yml *.toml *.ini *.csv *.log *.pdf *.docx *.odt *.ods *.odp *.pptx *.png *.jpg *.jpeg *.webp *.gif *.bmp);;All files (*)"),
        )
        self._add_attachments(paths)

    def _add_attachments(self, paths: List[str]):
        errors = []
        for path in paths:
            try:
                att = load_attachment(path)
            except AttachmentError as e:
                errors.append(str(e))
                continue
            except OSError as e:
                errors.append(f"{os.path.basename(path)}: {e}")
                continue
            self._pending_attachments.append(att)
        self._refresh_attach_bar()
        if errors:
            QMessageBox.warning(self, _("Could Not Read File"), "\n\n".join(errors))
        self.prompt_edit.setFocus()

    def _remove_attachment(self, index: int):
        if 0 <= index < len(self._pending_attachments):
            self._pending_attachments.pop(index)
        self._refresh_attach_bar()

    def _refresh_attach_bar(self):
        while self.attach_bar_layout.count():
            item = self.attach_bar_layout.takeAt(0)
            if item.widget():
                item.widget().deleteLater()
        for idx, att in enumerate(self._pending_attachments):
            chip = AttachmentChip(att, removable=True)
            chip.remove_requested.connect(lambda i=idx: self._remove_attachment(i))
            self.attach_bar_layout.addWidget(chip)
        if self._pending_attachments:
            tokens = sum(estimate_tokens(a.get("text", "")) for a in self._pending_attachments)
            hint = QLabel(_("about {count} tokens").format(count=tokens) if tokens > 1 else "")
            hint.setStyleSheet("color: gray;")
            self.attach_bar_layout.addWidget(hint)
        self.attach_bar_layout.addStretch()
        self.attach_bar.setVisible(bool(self._pending_attachments))

    def _model_lacks_vision(self, provider: str, model: str) -> bool:
        if cloud.is_cloud(provider):
            info = self._cloud_model(provider, model) or {}
            return info.get("kind") == "chat" and not info.get("vision")
        if provider != "ollama":
            return False
        info = next((m for m in self.ollama_models if m["name"] == model), None)
        caps = (info or {}).get("capabilities") or []
        return bool(caps) and "vision" not in caps

    def _send_message(self):
        if self._stream_worker and self._stream_worker.isRunning():
            self.statusBar().showMessage(
                _("Your message is kept. Send it when the answer finishes, or stop the answer first."), 4000
            )
            return
        text = self.prompt_edit.toPlainText().strip()
        attachments = list(self._pending_attachments)
        if not text and not attachments:
            return

        provider = self.provider_combo.currentData()
        model_data = self.model_combo.currentData() or ""
        if not model_data:
            QMessageBox.warning(
                self,
                _("No Model Selected"),
                _("Choose an Ollama model or start a Llamafile before sending."),
            )
            return

        if provider == "llamafile" and self._needs_switch():
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle(_("Another Llamafile Is Running"))
            box.setText(
                _("{current} is running, but {new} is selected.").format(
                    current=os.path.basename(self.llama_manager.current_path),
                    new=os.path.basename(model_data),
                )
            )
            switch_btn = box.addButton(_("Switch and Wait"), QMessageBox.ButtonRole.AcceptRole)
            keep_btn = box.addButton(_("Use the Running One"), QMessageBox.ButtonRole.ActionRole)
            box.addButton(QMessageBox.StandardButton.Cancel)
            box.exec()
            if box.clickedButton() is switch_btn:
                self._send_when_ready = True
                self._start_llamafile(model_data)
                self.statusBar().showMessage(
                    _("Your message will be sent when {name} is ready.").format(
                        name=os.path.basename(model_data)
                    ),
                    6000,
                )
                return
            if box.clickedButton() is not keep_btn:
                return
            model_data = self.llama_manager.current_path

        if provider == "llamafile" and not model_data.startswith("server:"):
            llama_url = f"http://127.0.0.1:{self.llama_port_spin.value()}"
            if not self.llamafile_server_info.get("online"):
                self.llamafile_server_info = check_llamafile_server(llama_url, timeout=1.0)
            if not self.llamafile_server_info.get("online"):
                if self.llama_manager.is_running():
                    QMessageBox.information(
                        self,
                        _("Loading Llamafile"),
                        _(
                            "The Llamafile server has started and is still loading the model.\n"
                            "Wait a few seconds until the status bar says it is ready."
                        ),
                    )
                else:
                    QMessageBox.information(
                        self,
                        _("Start Llamafile"),
                        _("Click \u201cStart\u201d in the top bar to start the selected Llamafile server."),
                    )
                return

        if any(a.get("kind") == "image" for a in attachments) and self._model_lacks_vision(
            provider, model_data
        ):
            ans = QMessageBox.question(
                self,
                _("Model Without Image Support"),
                _(
                    "{model} does not say it understands images, so it will probably ignore them "
                    "or fail.\nUse a vision model such as moondream or llava. Send anyway?"
                ).format(model=model_data),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            )
            if ans != QMessageBox.StandardButton.Yes:
                return

        # Auto-title first message
        if not self.active_conv.messages:
            title_src = text or attachments[0].get("name", "")
            first_line = title_src.splitlines()[0][:42]
            self.active_conv.title = first_line + ("..." if len(title_src) > 42 else "")
            self.sidebar.refresh()

        user_msg = ChatMessage(role="user", content=text, attachments=attachments)
        self.active_conv.messages.append(user_msg)
        self.chat_view.add_message(user_msg)
        self.prompt_edit.clear()
        self._pending_attachments = []
        self._refresh_attach_bar()

        self._start_generation(provider, model_data)

    def _regenerate_last(self):
        if self._stream_worker and self._stream_worker.isRunning():
            return
        if self.active_conv.messages and self.active_conv.messages[-1].role == "assistant":
            self.active_conv.messages.pop()
            self.chat_view.load_messages(self.active_conv.messages)
            provider = self.provider_combo.currentData()
            model_data = self.model_combo.currentData() or self.active_conv.model
            self._start_generation(provider, model_data)

    def _ollama_num_ctx(self, model: str, prompt_tokens: int) -> int:
        """A context window big enough for the prompt, or 0 to keep Ollama's default."""
        needed = prompt_tokens + min(self.active_conv.max_tokens, 2048)
        if needed <= 4096:
            return 0
        info = next((m for m in self.ollama_models if m["name"] == model), {})
        limit = int(info.get("context_length") or 32768)
        return min(limit, ((needed + 1023) // 1024) * 1024)

    def _start_generation(self, provider: str, model_data: str):
        url, headers = "", {}
        if cloud.is_cloud(provider):
            values = cloud.credentials(provider, self.settings)
            if not values:
                self._show_generation_error(model_data, _("No key found for {service}. Open Models > Online Services.")
                                            .format(service=cloud.SERVICES[provider].name))
                return
            info = self._cloud_model(provider, model_data) or {}
            if info.get("kind") == "image":
                self._start_image(provider, values, info)
                return
            url, headers = cloud.chat_endpoint(provider, values)
        display_model = (
            model_data.removeprefix("server:")
            if model_data.startswith("server:")
            else os.path.basename(model_data) if provider == "llamafile" else model_data
        )

        system_prompt = self.active_conv.system_prompt
        if self.settings.get("visuals", True):
            system_prompt = f"{system_prompt.strip()}\n\n{VISUALS_PROMPT}".strip()
        api_messages = build_api_messages(provider, system_prompt, self.active_conv.messages)
        prompt_tokens = sum(
            estimate_tokens(m["content"] if isinstance(m["content"], str) else
                            " ".join(p.get("text", "") for p in m["content"]))
            for m in api_messages
        )
        num_ctx = self._ollama_num_ctx(model_data, prompt_tokens) if provider == "ollama" else 0

        assistant_msg = ChatMessage(role="assistant", content="", model=display_model)
        self.active_conv.messages.append(assistant_msg)
        self._active_card = self.chat_view.add_message(assistant_msg, is_last_assistant=True)
        self._stream_buffer = ""
        self._thinking_buffer = ""
        self._pending_render = False

        base_url = url or (self._ollama_url() if provider == "ollama" else self._llamafile_url())

        self._gen_provider = provider
        self._gen_phase = "waiting"
        self._gen_start = time.monotonic()
        self._gen_first_t = 0.0
        self._gen_chunks = 0
        self._gen_prompt_tokens = prompt_tokens
        self._gen_cold_start = provider == "ollama" and not self._ollama_status.get("loaded")

        self._stream_worker = ChatStreamWorker(
            provider=provider,
            base_url=base_url,
            model=display_model,
            messages=api_messages,
            temperature=self.active_conv.temperature,
            max_tokens=self.active_conv.max_tokens,
            num_ctx=num_ctx,
            think=self._think_enabled() if self._thinking_mode() == "toggle" else None,
            url=url,
            headers=headers,
        )
        self._stream_worker.token_received.connect(self._on_token)
        self._stream_worker.thinking_received.connect(self._on_thinking)
        self._stream_worker.finished_stats.connect(self._on_stream_finished)
        self._stream_worker.error.connect(self._on_stream_error)
        self._stream_worker.start()
        self._set_generating(True)
        self._active_card.start_activity(self._activity_text())
        self._render_timer.start()
        self._activity_timer.start()

    def _activity_text(self) -> str:
        secs = int(time.monotonic() - self._gen_start)
        if self._gen_phase == "image":
            return _("Creating the image... {secs} s").format(secs=secs)
        if self._gen_phase == "thinking":
            return _("Thinking... {secs} s").format(secs=secs)
        if self._gen_cold_start:
            return _("Loading the model into memory... {secs} s").format(secs=secs)
        return _("Reading the prompt (about {tokens} tokens)... {secs} s").format(
            tokens=self._gen_prompt_tokens, secs=secs
        )

    def _update_activity(self):
        if not self._active_card:
            return
        if self._gen_phase in ("waiting", "thinking", "image"):
            self._active_card.set_activity_text(self._activity_text())
        if self._gen_first_t and self._gen_chunks > 1:
            elapsed = max(time.monotonic() - self._gen_first_t, 0.001)
            self._active_card.set_live_stats(
                _("{speed} tok/s ({count} tokens)").format(
                    speed=f"{self._gen_chunks / elapsed:.1f}", count=self._gen_chunks
                )
            )
        self._update_indicator()

    def _count_chunk(self):
        self._gen_chunks += 1
        if not self._gen_first_t:
            self._gen_first_t = time.monotonic()
            if self._gen_cold_start:
                self._gen_cold_start = False
                self._request_status()

    def _on_thinking(self, text: str):
        if not self._generating:
            return
        self._count_chunk()
        self._thinking_buffer += text
        if self._gen_phase == "waiting":
            self._gen_phase = "thinking"
            self._update_indicator()
        self._pending_render = True

    def _on_token(self, token: str):
        if not self._generating:
            return
        self._count_chunk()
        self._stream_buffer += token
        if self._gen_phase != "writing":
            self._gen_phase = "writing"
            if self._active_card:
                self._active_card.stop_activity()
                self._active_card.thinking_panel.collapse()
            self._update_indicator()
        self._pending_render = True

    def _flush_stream_render(self):
        if self._pending_render and self._active_card:
            self._pending_render = False
            if self._thinking_buffer:
                self._active_card.set_thinking(
                    self._thinking_buffer, live=self._gen_phase == "thinking"
                )
            if self._stream_buffer or self._gen_phase == "writing":
                self._active_card.set_content(self._stream_buffer)
            self.chat_view.scroll_to_bottom()

    def _finish_card(self, text: str):
        if not self._active_card:
            return
        if self._thinking_buffer:
            self._active_card.set_thinking(self._thinking_buffer)
        self._active_card.stop_activity()
        self._active_card.set_content(text)

    def _on_stream_finished(self, stats: dict):
        if not self._generating:
            return
        self._render_timer.stop()
        self._activity_timer.stop()
        if self._active_card:
            self._finish_card(self._stream_buffer)
            tok_s = stats.get("tokens_per_sec", 0.0)
            ev = stats.get("eval_count", 0)
            self._active_card.message.tokens_per_sec = tok_s
            self._active_card.message.eval_count = ev
            self._active_card.message.duration_ms = stats.get("duration_ms", 0.0)
            self._active_card.set_live_stats("")
            self._active_card.set_stats(tok_s, ev)
            self.chat_view.scroll_to_bottom()

        self.active_conv.updated_at = datetime.now().isoformat(timespec="seconds")
        self._set_generating(False)
        self._save_all()
        text = _("Done ({count} tokens, {speed} tok/s)").format(
            count=stats.get("eval_count", 0), speed=stats.get("tokens_per_sec", 0)
        )
        if stats.get("load_ms", 0) >= 1000:
            text += " \u2014 " + _("model loaded in {secs} s").format(
                secs=f"{stats['load_ms'] / 1000:.1f}"
            )
        if not self._stream_buffer.strip() and not self._thinking_buffer.strip():
            text = _("The model returned an empty answer.")
        self.statusBar().showMessage(text, 6000)

    def _on_stream_error(self, err: str):
        if not self._generating:
            return
        self._render_timer.stop()
        self._activity_timer.stop()
        if self._active_card:
            err_text = self._stream_buffer + "\n\n> **" + _("Error:") + f"** {err}"
            self._finish_card(err_text.strip())
            self._active_card.set_live_stats("")
        self._set_generating(False)
        self._save_all()
        self.statusBar().showMessage(_("Error: {error}").format(error=err), 5000)

    def _stop_streaming(self):
        if self._stream_worker and self._stream_worker.isRunning():
            self._stream_worker.abort()
            # Kept alive until it really ends: a new message replaces _stream_worker, and a QThread destroyed while
            # it runs (an image request takes up to minutes) would close the app
            worker = self._stream_worker
            self._retired_workers.add(worker)
            worker.finished.connect(lambda: self._retired_workers.discard(worker))
            self._render_timer.stop()
            self._activity_timer.stop()
            if self._active_card:
                self._finish_card(self._stream_buffer)
                self._active_card.set_live_stats("")
            self._set_generating(False)
            self._save_all()
            self.statusBar().showMessage(_("Generation stopped"), 3000)

    def _set_generating(self, active: bool):
        self._generating = active
        self.send_btn.setVisible(not active)
        self.stop_btn.setVisible(active)
        # The prompt stays editable while an answer streams: the next message can
        # be written (and files attached) now and sent once the answer is done.
        self.think_btn.setEnabled(not active and self._thinking_mode() == "toggle")
        if not active:
            self._gen_phase = ""
            QTimer.singleShot(0, self._update_indicator)
            QTimer.singleShot(300, self._request_status)

    def _load_conversation(self, conv: Conversation):
        self.active_conv = conv
        idx = self.provider_combo.findData(conv.provider)
        if idx >= 0:
            self.provider_combo.blockSignals(True)
            self.provider_combo.setCurrentIndex(idx)
            self.provider_combo.blockSignals(False)

        self.temp_spin.blockSignals(True)
        self.temp_spin.setValue(conv.temperature)
        self.temp_spin.blockSignals(False)

        self.max_tokens_spin.blockSignals(True)
        self.max_tokens_spin.setValue(conv.max_tokens)
        self.max_tokens_spin.blockSignals(False)

        self.sys_prompt_edit.blockSignals(True)
        self.sys_prompt_edit.setPlainText(conv.system_prompt)
        self.sys_prompt_edit.blockSignals(False)
        self._sync_preset_combo(conv.system_prompt)

        self._populate_model_combo()
        self.chat_view.load_messages(conv.messages)
        self.sidebar.set_conversations(self.conversations, conv.id)

    def _new_conversation(self):
        conv = Conversation(
            provider=self.provider_combo.currentData() or "ollama",
            model=self.model_combo.currentData() or "",
            temperature=self.temp_spin.value(),
            max_tokens=self.max_tokens_spin.value(),
        )
        self.conversations.insert(0, conv)
        self._load_conversation(conv)
        self._save_all()
        self.prompt_edit.setFocus()

    def _on_conv_selected(self, conv_id: str):
        for c in self.conversations:
            if c.id == conv_id:
                self._load_conversation(c)
                break

    def _on_conv_renamed(self, conv_id: str, new_title: str):
        for c in self.conversations:
            if c.id == conv_id:
                c.title = new_title
                break
        self.sidebar.refresh()
        self._save_all()

    def _on_conv_deleted(self, conv_id: str):
        self.conversations = [c for c in self.conversations if c.id != conv_id]
        if not self.conversations:
            self.conversations.append(Conversation())
        if self.active_conv.id == conv_id:
            self._load_conversation(self.conversations[0])
        else:
            self.sidebar.set_conversations(self.conversations, self.active_conv.id)
        self._save_all()

    @staticmethod
    def _export_file_name(title: str) -> str:
        safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in title[:30]).strip("._")
        return f"{safe or 'kllm-chat'}.md"

    def _export_markdown(self, conv_id: str):
        conv = next((c for c in self.conversations if c.id == conv_id), self.active_conv)
        path, _selected_filter = QFileDialog.getSaveFileName(
            self,
            _("Export Chat to Markdown"),
            os.path.join(os.path.expanduser("~"), self._export_file_name(conv.title)),
            _("Markdown (*.md)"),
        )
        if not path:
            return
        lines = [f"# {conv.title}\n"]
        for m in conv.messages:
            role_name = _("You") if m.role == "user" else f"KLLM ({m.model})"
            body = m.content
            if m.attachments:
                names = ", ".join(f"`{a.get('name', '')}`" for a in m.attachments)
                body += "\n\n" + _("Attachments: {names}").format(names=names)
            lines.append(f"## {role_name}\n\n{body}\n")
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n---\n".join(lines))
        except OSError as e:
            QMessageBox.warning(self, _("Could Not Export Chat"), str(e))
            return
        self.statusBar().showMessage(_("Exported to {path}").format(path=path), 3000)

    def _save_all(self):
        StorageManager.save_conversations(self.conversations)
        self._save_settings()

    def _show_about(self):
        features = [
            _("Streaming chat with local <b>Ollama</b> models"),
            _("Finds, starts and chats with local <b>Llamafiles</b>"),
            _("Markdown with syntax-highlighted code blocks and one-click copy"),
            _("Follows the Breeze Light and Breeze Dark color schemes"),
        ]
        items = "".join(f"<li>{f}</li>" for f in features)
        QMessageBox.about(
            self,
            _("About KLLM"),
            f"<h3>KLLM {__version__}</h3>"
            f"<p>{_('Chat and code generation with local AI models for <b>KDE Plasma</b>.')}</p>"
            f"<ul>{items}</ul>"
            f"<p>{_('Chats are saved only on this computer, in:')}<br/>"
            f"<code>{html.escape(conversations_file())}</code><br/>"
            f"{_('Settings:')} <code>{html.escape(settings_file())}</code></p>"
            f"<p>{_('Copyright © 2026 MarleyS439. Proprietary software, free to use.')}<br/>"
            f'<a href="{HOMEPAGE}">{HOMEPAGE}</a></p>',
        )

    def closeEvent(self, event):
        if self._stream_worker and self._stream_worker.isRunning():
            self._stream_worker.abort()
            self._stream_worker.wait(1000)
        self.llama_manager.stop_llamafile()
        self._save_all()
        super().closeEvent(event)
