"""
Main Window for KLLM — Native KDE Plasma Ollama & Llamafile Chat Studio.
"""
import os
from datetime import datetime
from typing import Any, Dict, List

from PyQt6.QtCore import Qt, QTimer, pyqtSignal
from PyQt6.QtGui import QAction, QKeyEvent
from PyQt6.QtWidgets import (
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

from core.models import SYSTEM_PRESETS, ChatMessage, Conversation
from core.providers import check_llamafile_server
from core.storage import StorageManager
from core.workers import ChatStreamWorker, LlamafileProcessManager, ModelListWorker
from ui.chat_view import ChatView, MessageCard
from ui.sidebar import Sidebar
from ui.theme import breeze_icon, create_tool_button


class PromptInput(QPlainTextEdit):
    send_triggered = pyqtSignal()

    def keyPressEvent(self, event: QKeyEvent):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            if not (event.modifiers() & Qt.KeyboardModifier.ShiftModifier):
                self.send_triggered.emit()
                return
        super().keyPressEvent(event)


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("KLLM — Chat IA Local para KDE Plasma")
        self.resize(1320, 840)

        self.settings: Dict[str, Any] = StorageManager.load_settings()
        self.conversations: List[Conversation] = StorageManager.load_conversations()
        self.active_conv: Conversation = self.conversations[0]

        self.ollama_models: List[Dict[str, Any]] = []
        self.llamafiles: List[Dict[str, Any]] = []
        self.llamafile_server_info: Dict[str, Any] = {"online": False, "models": []}

        self._stream_worker: ChatStreamWorker | None = None
        self._model_worker: ModelListWorker | None = None
        self._active_card: MessageCard | None = None
        self._stream_buffer: str = ""
        self._pending_render = False

        self.llama_manager = LlamafileProcessManager(self)
        self.llama_manager.status_changed.connect(self._on_llama_status_changed)
        self.llama_manager.log_line.connect(self._on_llama_log_line)
        self._llama_logs: List[str] = []

        self._llama_poll_timer = QTimer(self)
        self._llama_poll_timer.setInterval(1200)
        self._llama_poll_timer.timeout.connect(self._poll_llamafile_ready)

        self._render_timer = QTimer(self)
        self._render_timer.setInterval(45)
        self._render_timer.timeout.connect(self._flush_stream_render)

        self._init_ui()
        self._load_conversation(self.active_conv)
        self.refresh_models()

    def _init_ui(self):
        # Menus
        menubar = self.menuBar()

        file_menu = menubar.addMenu("&Arquivo")
        new_chat_act = QAction(breeze_icon("document-new"), "&Nova Conversa", self)
        new_chat_act.setShortcut("Ctrl+N")
        new_chat_act.triggered.connect(self._new_conversation)
        file_menu.addAction(new_chat_act)

        export_act = QAction(breeze_icon("document-export"), "&Exportar Conversa (Markdown)...", self)
        export_act.setShortcut("Ctrl+Shift+E")
        export_act.triggered.connect(lambda: self._export_markdown(self.active_conv.id))
        file_menu.addAction(export_act)

        file_menu.addSeparator()
        quit_act = QAction(breeze_icon("application-exit"), "&Sair", self)
        quit_act.setShortcut("Ctrl+Q")
        quit_act.triggered.connect(self.close)
        file_menu.addAction(quit_act)

        view_menu = menubar.addMenu("&Exibir")
        self.toggle_sidebar_act = QAction(breeze_icon("view-left-close"), "Mostrar/Ocultar &Conversas", self)
        self.toggle_sidebar_act.setCheckable(True)
        self.toggle_sidebar_act.setChecked(True)
        self.toggle_sidebar_act.setShortcut("Ctrl+B")
        self.toggle_sidebar_act.triggered.connect(lambda vis: self.sidebar.setVisible(vis))
        view_menu.addAction(self.toggle_sidebar_act)

        self.toggle_params_act = QAction(breeze_icon("configure"), "&Parâmetros do Modelo", self)
        self.toggle_params_act.setCheckable(True)
        self.toggle_params_act.setShortcut("Ctrl+P")
        self.toggle_params_act.triggered.connect(self._toggle_params_drawer)
        view_menu.addAction(self.toggle_params_act)

        models_menu = menubar.addMenu("&Modelos")
        refresh_act = QAction(breeze_icon("view-refresh"), "&Atualizar Ollama e Llamafiles", self)
        refresh_act.setShortcut("F5")
        refresh_act.triggered.connect(self.refresh_models)
        models_menu.addAction(refresh_act)

        add_llama_act = QAction(breeze_icon("document-open"), "Adicionar &Llamafile...", self)
        add_llama_act.triggered.connect(self._pick_llamafile)
        models_menu.addAction(add_llama_act)

        help_menu = menubar.addMenu("Aj&uda")
        about_act = QAction(breeze_icon("help-about"), "&Sobre o KLLM", self)
        about_act.triggered.connect(self._show_about)
        help_menu.addAction(about_act)

        # Main Splitter
        self.main_splitter = QSplitter(Qt.Orientation.Horizontal)

        # Left: Sidebar
        self.sidebar = Sidebar()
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

        # Top Bar: Provider, Model, Llamafile controls, Preset, Settings
        top_bar = QHBoxLayout()
        top_bar.setSpacing(6)

        top_bar.addWidget(QLabel("Motor:"))
        self.provider_combo = QComboBox()
        self.provider_combo.addItem(breeze_icon("network-server"), "Ollama", "ollama")
        self.provider_combo.addItem(breeze_icon("system-run"), "Llamafile", "llamafile")
        self.provider_combo.currentIndexChanged.connect(self._on_provider_changed)
        top_bar.addWidget(self.provider_combo)

        top_bar.addWidget(QLabel("Modelo:"))
        self.model_combo = QComboBox()
        self.model_combo.setMinimumWidth(240)
        self.model_combo.currentIndexChanged.connect(self._on_model_changed)
        top_bar.addWidget(self.model_combo, stretch=1)

        self.refresh_btn = create_tool_button("view-refresh", "Atualizar lista de modelos (F5)")
        self.refresh_btn.clicked.connect(self.refresh_models)
        top_bar.addWidget(self.refresh_btn)

        self.llama_start_btn = create_tool_button(
            "system-run", "Iniciar servidor Llamafile selecionado", text="Iniciar"
        )
        self.llama_start_btn.clicked.connect(self._toggle_llamafile_server)
        self.llama_start_btn.setVisible(False)
        top_bar.addWidget(self.llama_start_btn)

        self.llama_add_btn = create_tool_button(
            "document-open", "Adicionar arquivo .llamafile do computador"
        )
        self.llama_add_btn.clicked.connect(self._pick_llamafile)
        self.llama_add_btn.setVisible(False)
        top_bar.addWidget(self.llama_add_btn)

        top_bar.addWidget(QLabel("Perfil:"))
        self.preset_combo = QComboBox()
        for name in SYSTEM_PRESETS:
            self.preset_combo.addItem(name)
        self.preset_combo.addItem("Personalizado")
        self.preset_combo.currentTextChanged.connect(self._on_preset_changed)
        top_bar.addWidget(self.preset_combo)

        self.config_btn = create_tool_button(
            "configure", "Parâmetros do modelo e conexões (Ctrl+P)", checkable=True
        )
        self.config_btn.toggled.connect(self._toggle_params_drawer)
        top_bar.addWidget(self.config_btn)

        ws_layout.addLayout(top_bar)

        # Collapsible Parameters Drawer
        self.params_frame = QFrame()
        self.params_frame.setFrameShape(QFrame.Shape.StyledPanel)
        params_layout = QVBoxLayout(self.params_frame)
        params_layout.setContentsMargins(8, 8, 8, 8)
        params_layout.setSpacing(6)

        row1 = QHBoxLayout()
        row1.addWidget(QLabel("Ollama URL:"))
        self.ollama_url_edit = QLineEdit(self.settings.get("ollama_url", "http://localhost:11434"))
        self.ollama_url_edit.editingFinished.connect(self._save_settings)
        row1.addWidget(self.ollama_url_edit, stretch=1)

        row1.addWidget(QLabel("Porta Llamafile:"))
        self.llama_port_spin = QSpinBox()
        self.llama_port_spin.setRange(1024, 65535)
        self.llama_port_spin.setValue(int(self.settings.get("llamafile_port", 8080)))
        self.llama_port_spin.valueChanged.connect(self._save_settings)
        row1.addWidget(self.llama_port_spin)

        row1.addWidget(QLabel("Temperatura:"))
        self.temp_spin = QDoubleSpinBox()
        self.temp_spin.setRange(0.0, 2.0)
        self.temp_spin.setSingleStep(0.1)
        self.temp_spin.setValue(self.active_conv.temperature)
        self.temp_spin.valueChanged.connect(self._on_params_changed)
        row1.addWidget(self.temp_spin)

        row1.addWidget(QLabel("Max Tokens:"))
        self.max_tokens_spin = QSpinBox()
        self.max_tokens_spin.setRange(128, 32768)
        self.max_tokens_spin.setSingleStep(256)
        self.max_tokens_spin.setValue(self.active_conv.max_tokens)
        self.max_tokens_spin.valueChanged.connect(self._on_params_changed)
        row1.addWidget(self.max_tokens_spin)
        params_layout.addLayout(row1)

        params_layout.addWidget(QLabel("System Prompt:"))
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
            "Digite sua pergunta, peça geração de código ou cole um erro... (Enter envia, Shift+Enter quebra linha)"
        )
        self.prompt_edit.setFixedHeight(86)
        self.prompt_edit.send_triggered.connect(self._send_message)
        comp_layout.addWidget(self.prompt_edit)

        comp_actions = QHBoxLayout()
        self.attach_btn = QPushButton("Anexar Código / Arquivo")
        self.attach_btn.setIcon(breeze_icon("mail-attachment", "document-open"))
        self.attach_btn.clicked.connect(self._attach_file)
        comp_actions.addWidget(self.attach_btn)

        comp_actions.addStretch()

        self.stop_btn = QPushButton("Parar")
        self.stop_btn.setIcon(breeze_icon("process-stop", "dialog-cancel"))
        self.stop_btn.setVisible(False)
        self.stop_btn.clicked.connect(self._stop_streaming)
        comp_actions.addWidget(self.stop_btn)

        self.send_btn = QPushButton("Enviar")
        self.send_btn.setIcon(breeze_icon("document-send", "media-playback-start"))
        self.send_btn.setMinimumWidth(100)
        self.send_btn.clicked.connect(self._send_message)
        comp_actions.addWidget(self.send_btn)

        comp_layout.addLayout(comp_actions)
        ws_layout.addWidget(composer_frame)

        self.main_splitter.addWidget(workspace)
        self.main_splitter.setSizes([240, 1080])
        self.setCentralWidget(self.main_splitter)

        self.statusBar().showMessage("Pronto")

    def _toggle_params_drawer(self, checked: bool):
        self.params_frame.setVisible(checked)
        self.config_btn.blockSignals(True)
        self.config_btn.setChecked(checked)
        self.config_btn.blockSignals(False)
        self.toggle_params_act.blockSignals(True)
        self.toggle_params_act.setChecked(checked)
        self.toggle_params_act.blockSignals(False)

    def refresh_models(self):
        ollama_url = self.ollama_url_edit.text().strip() or "http://localhost:11434"
        llama_port = self.llama_port_spin.value()
        llama_url = f"http://127.0.0.1:{llama_port}"
        extra = self.settings.get("llamafile_paths", [])

        self.statusBar().showMessage("Buscando modelos Ollama e llamafiles...", 2000)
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
        srv_txt = " | Llamafile ativo" if server_info.get("online") else ""
        self.statusBar().showMessage(
            f"Ollama: {o_count} modelo(s) | Llamafiles encontrados: {l_count}{srv_txt}", 4000
        )

    def _populate_model_combo(self):
        provider = self.provider_combo.currentData()
        is_llama = provider == "llamafile"
        self.llama_start_btn.setVisible(is_llama)
        self.llama_add_btn.setVisible(is_llama)

        self.model_combo.blockSignals(True)
        self.model_combo.clear()

        target_model = self.active_conv.model or self.settings.get("last_model", "")
        selected_idx = 0

        if not is_llama:
            ico = breeze_icon("network-server")
            if not self.ollama_models:
                self.model_combo.addItem("Nenhum modelo Ollama encontrado", "")
            for i, m in enumerate(self.ollama_models):
                name = m["name"]
                meta = f" ({m['param_size']}, {m['size_gb']} GB)" if m.get("param_size") else ""
                self.model_combo.addItem(ico, f"{name}{meta}", name)
                if name == target_model:
                    selected_idx = i
        else:
            ico = breeze_icon("system-run")
            if self.llamafile_server_info.get("online"):
                srv_models = self.llamafile_server_info.get("models") or ["llamafile-ativo"]
                for m_name in srv_models:
                    self.model_combo.addItem(
                        breeze_icon("dialog-ok-apply"), f"[Ativo] {m_name}", f"server:{m_name}"
                    )
            for i, lf in enumerate(self.llamafiles):
                label = f"{lf['name']} ({lf['size_mb']} MB)"
                self.model_combo.addItem(ico, label, lf["path"])
                if lf["path"] == target_model or lf["name"] == target_model:
                    selected_idx = self.model_combo.count() - 1
            if self.model_combo.count() == 0:
                self.model_combo.addItem("Nenhum .llamafile encontrado (clique para adicionar)", "")

        self.model_combo.setCurrentIndex(selected_idx)
        self.model_combo.blockSignals(False)
        self._sync_conv_model()

    def _on_provider_changed(self):
        provider = self.provider_combo.currentData()
        self.active_conv.provider = provider
        self.settings["last_provider"] = provider
        self._populate_model_combo()
        self._save_all()

    def _on_model_changed(self):
        self._sync_conv_model()
        self._save_all()

    def _sync_conv_model(self):
        data = self.model_combo.currentData() or ""
        if data:
            self.active_conv.model = data
            self.settings["last_model"] = data

    def _toggle_llamafile_server(self):
        if self.llama_manager.is_running():
            self._llama_poll_timer.stop()
            self.llama_manager.stop_llamafile()
            return
        data = self.model_combo.currentData() or ""
        if not data or data.startswith("server:"):
            if self.llamafiles:
                data = self.llamafiles[0]["path"]
            else:
                self._pick_llamafile()
                return
        self._llama_logs.clear()
        port = self.llama_port_spin.value()
        self.llama_manager.start_llamafile(data, port=port)

    def _on_llama_status_changed(self, running: bool, message: str):
        self.statusBar().showMessage(message, 5000)
        if running:
            self.llama_start_btn.setText("Parar")
            self.llama_start_btn.setIcon(breeze_icon("process-stop"))
            self._llama_poll_timer.start()
        else:
            self._llama_poll_timer.stop()
            self.llama_start_btn.setText("Iniciar")
            self.llama_start_btn.setIcon(breeze_icon("system-run"))
            self.llamafile_server_info = {"online": False, "loading": False, "models": []}
            if "encerrado" in message.lower() and "código 0" not in message.lower() and self._llama_logs:
                tail = "\n".join(self._llama_logs[-10:])
                QMessageBox.warning(
                    self,
                    "Llamafile Encerrado",
                    f"{message}\n\nÚltimas linhas do log:\n{tail}",
                )

    def _on_llama_log_line(self, line: str):
        self._llama_logs.append(line)
        if len(self._llama_logs) > 50:
            self._llama_logs = self._llama_logs[-50:]
        if "listening" in line.lower():
            self._poll_llamafile_ready()

    def _poll_llamafile_ready(self):
        if not self.llama_manager.is_running():
            self._llama_poll_timer.stop()
            return
        llama_url = f"http://127.0.0.1:{self.llama_port_spin.value()}"
        info = check_llamafile_server(llama_url, timeout=0.8)
        self.llamafile_server_info = info
        if info.get("online"):
            self._llama_poll_timer.stop()
            self._populate_model_combo()
            self.statusBar().showMessage(
                f"Servidor Llamafile pronto na porta {self.llama_port_spin.value()}!",
                4000,
            )
        elif info.get("loading"):
            self.statusBar().showMessage("Llamafile carregando modelo na memória...", 2000)

    def _pick_llamafile(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Selecionar Executável Llamafile",
            os.path.expanduser("~"),
            "Llamafiles (*.llamafile);;Todos os arquivos (*)",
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

    def _on_preset_changed(self, preset_name: str):
        if preset_name in SYSTEM_PRESETS:
            self.sys_prompt_edit.blockSignals(True)
            self.sys_prompt_edit.setPlainText(SYSTEM_PRESETS[preset_name])
            self.sys_prompt_edit.blockSignals(False)
            self.active_conv.system_prompt = SYSTEM_PRESETS[preset_name]
            self._save_all()

    def _on_sys_prompt_edited(self):
        txt = self.sys_prompt_edit.toPlainText()
        self.active_conv.system_prompt = txt
        matched = next((k for k, v in SYSTEM_PRESETS.items() if v == txt), "Personalizado")
        self.preset_combo.blockSignals(True)
        self.preset_combo.setCurrentText(matched)
        self.preset_combo.blockSignals(False)
        self._save_all()

    def _on_params_changed(self):
        self.active_conv.temperature = self.temp_spin.value()
        self.active_conv.max_tokens = self.max_tokens_spin.value()
        self._save_all()

    def _save_settings(self):
        self.settings["ollama_url"] = self.ollama_url_edit.text().strip() or "http://localhost:11434"
        self.settings["llamafile_port"] = self.llama_port_spin.value()
        self.settings["llamafile_url"] = f"http://127.0.0.1:{self.llama_port_spin.value()}"
        StorageManager.save_settings(self.settings)

    def _attach_file(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Anexar Código ou Texto",
            os.path.expanduser("~"),
            "Todos os arquivos (*)",
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8", errors="replace") as f:
                content = f.read(60000)
            ext = os.path.splitext(path)[1].lstrip(".")
            fname = os.path.basename(path)
            snippet = f"\nArquivo `{fname}`:\n```{ext}\n{content}\n```\n"
            self.prompt_edit.insertPlainText(snippet)
            self.prompt_edit.setFocus()
        except Exception as e:
            QMessageBox.warning(self, "Erro ao Ler Arquivo", str(e))

    def _send_message(self):
        if self._stream_worker and self._stream_worker.isRunning():
            return
        text = self.prompt_edit.toPlainText().strip()
        if not text:
            return

        provider = self.provider_combo.currentData()
        model_data = self.model_combo.currentData() or ""
        if not model_data:
            QMessageBox.warning(
                self,
                "Modelo não selecionado",
                "Selecione um modelo Ollama ou inicie um Llamafile antes de enviar.",
            )
            return

        if provider == "llamafile" and not model_data.startswith("server:"):
            llama_url = f"http://127.0.0.1:{self.llama_port_spin.value()}"
            if not self.llamafile_server_info.get("online"):
                self.llamafile_server_info = check_llamafile_server(llama_url, timeout=1.0)
            if not self.llamafile_server_info.get("online"):
                if self.llama_manager.is_running():
                    QMessageBox.information(
                        self,
                        "Carregando Llamafile",
                        "O servidor Llamafile já foi iniciado e ainda está carregando o modelo.\n"
                        "Aguarde alguns segundos até a barra de status indicar que está pronto.",
                    )
                else:
                    QMessageBox.information(
                        self,
                        "Iniciar Llamafile",
                        "Clique em 'Iniciar' na barra superior para subir o servidor do Llamafile selecionado.",
                    )
                return

        # Auto-title first message
        if not self.active_conv.messages:
            first_line = text.splitlines()[0][:42]
            self.active_conv.title = first_line + ("..." if len(text) > 42 else "")
            self.sidebar.refresh()

        user_msg = ChatMessage(role="user", content=text)
        self.active_conv.messages.append(user_msg)
        self.chat_view.add_message(user_msg)
        self.prompt_edit.clear()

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

    def _start_generation(self, provider: str, model_data: str):
        display_model = (
            model_data.removeprefix("server:")
            if model_data.startswith("server:")
            else os.path.basename(model_data) if provider == "llamafile" else model_data
        )

        api_messages = []
        if self.active_conv.system_prompt.strip():
            api_messages.append({"role": "system", "content": self.active_conv.system_prompt.strip()})
        for m in self.active_conv.messages:
            api_messages.append({"role": m.role, "content": m.content})

        assistant_msg = ChatMessage(role="assistant", content="", model=display_model)
        self.active_conv.messages.append(assistant_msg)
        self._active_card = self.chat_view.add_message(assistant_msg, is_last_assistant=True)
        self._stream_buffer = ""
        self._pending_render = False

        base_url = (
            self.ollama_url_edit.text().strip() or "http://localhost:11434"
            if provider == "ollama"
            else f"http://127.0.0.1:{self.llama_port_spin.value()}"
        )

        self._set_generating(True)
        self._stream_worker = ChatStreamWorker(
            provider=provider,
            base_url=base_url,
            model=display_model,
            messages=api_messages,
            temperature=self.active_conv.temperature,
            max_tokens=self.active_conv.max_tokens,
        )
        self._stream_worker.token_received.connect(self._on_token)
        self._stream_worker.finished_stats.connect(self._on_stream_finished)
        self._stream_worker.error.connect(self._on_stream_error)
        self._stream_worker.start()
        self._render_timer.start()

    def _on_token(self, token: str):
        self._stream_buffer += token
        self._pending_render = True

    def _flush_stream_render(self):
        if self._pending_render and self._active_card:
            self._pending_render = False
            self._active_card.set_content(self._stream_buffer)
            self.chat_view.scroll_to_bottom()

    def _on_stream_finished(self, stats: dict):
        self._render_timer.stop()
        if self._active_card:
            self._active_card.set_content(self._stream_buffer)
            tok_s = stats.get("tokens_per_sec", 0.0)
            ev = stats.get("eval_count", 0)
            self._active_card.message.tokens_per_sec = tok_s
            self._active_card.message.eval_count = ev
            self._active_card.message.duration_ms = stats.get("duration_ms", 0.0)
            self._active_card.set_stats(tok_s, ev)
            self.chat_view.scroll_to_bottom()

        self.active_conv.updated_at = datetime.now().isoformat(timespec="seconds")
        self._set_generating(False)
        self._save_all()
        self.statusBar().showMessage(
            f"Concluído ({stats.get('eval_count', 0)} tokens, {stats.get('tokens_per_sec', 0)} tok/s)",
            4000,
        )

    def _on_stream_error(self, err: str):
        self._render_timer.stop()
        if self._active_card:
            err_text = self._stream_buffer + f"\n\n> **Erro:** {err}"
            self._active_card.set_content(err_text)
        self._set_generating(False)
        self.statusBar().showMessage(f"Erro: {err}", 5000)

    def _stop_streaming(self):
        if self._stream_worker and self._stream_worker.isRunning():
            self._stream_worker.abort()
            self._render_timer.stop()
            if self._active_card:
                self._active_card.set_content(self._stream_buffer)
            self._set_generating(False)
            self._save_all()
            self.statusBar().showMessage("Geração interrompida", 3000)

    def _set_generating(self, active: bool):
        self.send_btn.setVisible(not active)
        self.stop_btn.setVisible(active)
        self.prompt_edit.setReadOnly(active)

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

        self._populate_model_combo()
        self.chat_view.load_messages(conv.messages)
        self.sidebar.set_conversations(self.conversations, conv.id)

    def _new_conversation(self):
        conv = Conversation(
            title="Nova Conversa",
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
            self.conversations.append(Conversation(title="Nova Conversa"))
        if self.active_conv.id == conv_id:
            self._load_conversation(self.conversations[0])
        else:
            self.sidebar.set_conversations(self.conversations, self.active_conv.id)
        self._save_all()

    def _export_markdown(self, conv_id: str):
        conv = next((c for c in self.conversations if c.id == conv_id), self.active_conv)
        path, _ = QFileDialog.getSaveFileName(
            self,
            "Exportar Conversa para Markdown",
            os.path.expanduser(f"~/{conv.title[:30].replace(' ', '_')}.md"),
            "Markdown (*.md)",
        )
        if not path:
            return
        lines = [f"# {conv.title}\n"]
        for m in conv.messages:
            role_name = "Usuário" if m.role == "user" else f"KLLM ({m.model})"
            lines.append(f"## {role_name}\n\n{m.content}\n")
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n---\n".join(lines))
        self.statusBar().showMessage(f"Exportado para {path}", 3000)

    def _save_all(self):
        StorageManager.save_conversations(self.conversations)
        self._save_settings()

    def _show_about(self):
        QMessageBox.about(
            self,
            "Sobre o KLLM",
            "<h3>KLLM</h3>"
            "<p>Cliente de chat e geração de código com LLMs locais para <b>KDE Plasma</b>.</p>"
            "<ul>"
            "<li>Suporte nativo à API streaming do <b>Ollama</b></li>"
            "<li>Descoberta, execução e chat com <b>Llamafiles</b> locais</li>"
            "<li>Renderização Markdown com syntax highlighting (Pygments) e cópia rápida de código</li>"
            "<li>Integração total com Breeze Light / Dark</li>"
            "</ul>",
        )

    def closeEvent(self, event):
        if self._stream_worker and self._stream_worker.isRunning():
            self._stream_worker.abort()
            self._stream_worker.wait(1000)
        self.llama_manager.stop_llamafile()
        self._save_all()
        super().closeEvent(event)
