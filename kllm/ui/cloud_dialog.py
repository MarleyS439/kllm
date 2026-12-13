# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Online Services dialog: add an API key (stored in KWallet) or use the one Kepler already saved there.

Every key is tested by listing the service's models before it is kept. KWallet and the network can take a while (KDE
may ask for the wallet password), so all of that runs in a background thread.
"""
from typing import Any, Callable, Dict, List, Optional

from PySide6.QtCore import QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from kllm.core import cloud
from kllm.core.storage import StorageManager
from kllm.i18n import _
from kllm.ui.theme import breeze_icon


# Tasks still running after the dialog closes stay referenced here until they finish (a QThread destroyed while it
# runs takes the whole app down)
_RUNNING: set = set()


class _Task(QThread):
    """Runs one function outside the GUI thread."""

    succeeded = Signal(object)
    failed = Signal(str)

    def __init__(self, func: Callable[[], Any]):
        super().__init__()
        self.func = func
        _RUNNING.add(self)
        self.finished.connect(lambda: _RUNNING.discard(self))

    def run(self):
        try:
            self.succeeded.emit(self.func())
        except Exception as e:  # noqa: BLE001 - shown in the dialog
            self.failed.emit(str(e))


def _descriptions() -> Dict[str, str]:
    return {
        "gemini": _("Google's Gemini models for chat, plus Gemini image models (Nano Banana) and Imagen. "
                    "Get a free key at <a href=\"{url}\">Google AI Studio</a>."),
        "cloudflare": _("Workers AI models (Llama, Gemma, Qwen, DeepSeek...) and image models such as FLUX, with a "
                        "free daily quota. You need the account ID and an API token with Workers AI permission, from "
                        "<a href=\"{url}\">the Cloudflare dashboard</a>."),
        "openai": _("OpenAI or any service with the same API: OpenRouter, Groq, Together, DeepSeek, a local "
                    "LM Studio or vLLM... Set the API address and the key. <a href=\"{url}\">OpenAI keys</a>."),
        "ollama-api": _("A remote or custom Ollama server through its native API. Set the server address, then "
                        "KLLM lists the installed models. <a href=\"{url}\">Get Ollama</a>."),
    }


def _field_labels() -> Dict[str, str]:
    return {"key": _("API key:"), "account": _("Account ID:"), "token": _("API token:"), "base_url": _("API address:")}


class _ServicePage(QWidget):
    """Configuration page for a service, with fields and testing before saving."""

    def __init__(self, dialog: "CloudServicesDialog", name: str):
        super().__init__()
        self.dialog = dialog
        self.name = name
        self.service = cloud.SERVICES[name]
        self.task: Optional[_Task] = None

        layout = QVBoxLayout(self)
        intro = QLabel(_descriptions()[name].format(url=self.service.signup_url))
        intro.setWordWrap(True)
        intro.setOpenExternalLinks(True)
        layout.addWidget(intro)

        self.status = QLabel()
        self.status.setWordWrap(True)
        layout.addWidget(self.status)

        form = QFormLayout()
        self.edits: Dict[str, QLineEdit] = {}
        for field in self.service.fields:
            edit = QLineEdit()
            if field in ("key", "token"):
                edit.setEchoMode(QLineEdit.EchoMode.Password)
                edit.setPlaceholderText(_("Paste it here; it is stored in KWallet, never in a file"))
            elif field == "base_url":
                entry = dialog.settings.get("cloud", {}).get(name) or {}
                default = "http://localhost:11434" if name == "ollama-api" else cloud.OPENAI_API
                edit.setText(entry.get("base_url") or default)
            elif field == "account":
                edit.setPlaceholderText(_("32 letters and digits, shown on the Workers AI page"))
            self.edits[field] = edit
            form.addRow(_field_labels()[field], edit)
        layout.addLayout(form)

        buttons = QHBoxLayout()
        self.kepler_btn = QPushButton(breeze_icon("kwalletmanager", "dialog-password"), _("Use Kepler's Key"))
        self.kepler_btn.setToolTip(_("Use the key the Kepler assistant saved in KWallet"))
        self.kepler_btn.setVisible(False)
        self.kepler_btn.clicked.connect(self._use_kepler)
        buttons.addWidget(self.kepler_btn)
        buttons.addStretch()
        self.remove_btn = QPushButton(breeze_icon("edit-delete-remove", "list-remove"), _("Remove"))
        self.remove_btn.clicked.connect(self._remove)
        buttons.addWidget(self.remove_btn)
        self.save_btn = QPushButton(breeze_icon("dialog-ok-apply"), _("Save and Test"))
        self.save_btn.clicked.connect(self._save)
        buttons.addWidget(self.save_btn)
        layout.addLayout(buttons)
        layout.addStretch()
        self.refresh()

    # ------------------------------------------------------------ state
    def _entry(self) -> Dict[str, Any]:
        return self.dialog.settings.get("cloud", {}).get(self.name) or {}

    def refresh(self, message: str = ""):
        source = self._entry().get("source", "")
        if message:
            text = message
        elif source == "kepler":
            text = _("Using the key Kepler saved in KWallet.")
        elif source == "kllm":
            text = _("Key saved in KWallet.")
        else:
            text = _("Not set up.")
        self.status.setText(f"<b>{text}</b>")
        self.remove_btn.setEnabled(bool(source))

    def set_kepler_available(self, available: bool):
        self.kepler_btn.setVisible(available)

    def _busy(self, busy: bool, text: str = ""):
        for btn in (self.kepler_btn, self.save_btn, self.remove_btn):
            btn.setEnabled(not busy)
        if busy:
            self.status.setText(f"<b>{text}</b>")
        else:
            self.remove_btn.setEnabled(bool(self._entry().get("source")))

    def _run(self, func: Callable[[], Any], done: Callable[[Any], None], busy_text: str):
        self._busy(True, busy_text)
        self.task = _Task(func)
        self.task.succeeded.connect(lambda result: (self._busy(False), done(result)))
        self.task.failed.connect(lambda error: (self._busy(False), self.refresh(_("It did not work: {error}").format(error=error))))
        self.task.start()

    def _values(self) -> Dict[str, str]:
        return {field: edit.text().strip() for field, edit in self.edits.items()}

    # ------------------------------------------------------------ actions
    def _save(self):
        values = self._values()
        missing = [_field_labels()[f].rstrip(":") for f, v in values.items() if not v]
        if missing:
            self.refresh(_("Fill in: {fields}").format(fields=", ".join(missing)))
            return
        settings = self.dialog.settings

        def work():
            models = cloud.list_models(self.name, {**values, "base_url": values.get("base_url", "").rstrip("/")})
            cloud.save(self.name, values, settings)
            return models

        self._run(work, self._done, _("Testing the key..."))

    def _use_kepler(self):
        settings = self.dialog.settings
        base = self._values().get("base_url", "")

        def work():
            values = cloud.kepler_credentials(self.name)
            if not values:
                raise RuntimeError(_("Kepler's key was not found in KWallet."))
            if base:
                values = {**values, "base_url": base.rstrip("/")}
            models = cloud.list_models(self.name, values)
            cloud.use_kepler(self.name, settings, values)
            return models

        self._run(work, self._done, _("Testing Kepler's key..."))

    def _done(self, models: List[Dict[str, Any]]):
        for field in ("key", "token"):
            if field in self.edits:
                self.edits[field].clear()
        StorageManager.save_settings(self.dialog.settings)
        chat = sum(1 for m in models if m["kind"] == "chat")
        images = len(models) - chat
        self.refresh(_("Working: {chat} chat models and {images} image models.").format(chat=chat, images=images))
        self.dialog.services_changed.emit(self.name, models)

    def _remove(self):
        settings = self.dialog.settings

        def work():
            cloud.forget(self.name, settings)
            return []

        def removed(_result):
            StorageManager.save_settings(settings)
            self.refresh()
            self.dialog.services_changed.emit(self.name, [])

        self._run(work, removed, _("Removing..."))


class CloudServicesDialog(QDialog):
    # service, models (empty when it was removed)
    services_changed = Signal(str, list)

    def __init__(self, settings: Dict[str, Any], parent=None, current: str = ""):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(_("Online Services"))
        self.resize(620, 360)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        self.pages: Dict[str, _ServicePage] = {}
        for name, service in cloud.SERVICES.items():
            page = _ServicePage(self, name)
            self.pages[name] = page
            self.tabs.addTab(page, _("OpenAI-compatible") if name == "openai" else service.name)
        if current in self.pages:
            self.tabs.setCurrentWidget(self.pages[current])
        layout.addWidget(self.tabs)
        close = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        close.rejected.connect(self.reject)
        layout.addWidget(close)

        # Which services Kepler has keys for (listing names only; KWallet may ask for its password)
        self._kepler_task = _Task(lambda: [name for name in cloud.SERVICES if cloud.kepler_has(name)])
        self._kepler_task.succeeded.connect(self._kepler_found)
        self._kepler_task.start()

    def _kepler_found(self, names: List[str]):
        for name, page in self.pages.items():
            page.set_kepler_available(name in names)
