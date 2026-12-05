# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Background QThread workers and QProcess manager for KLLM.
"""
import json
import os
import time
from typing import Dict, List, Any
import requests
from PyQt6.QtCore import QThread, QObject, QProcess, pyqtSignal

from kllm.i18n import _
from kllm.core.providers import (
    list_ollama_models,
    discover_llamafiles,
    check_llamafile_server,
    inspect_llamafile_format,
)


class ModelListWorker(QThread):
    models_loaded = pyqtSignal(list, list, dict)  # ollama_models, llamafiles, llamafile_server
    error = pyqtSignal(str)

    def __init__(self, ollama_url: str, llamafile_url: str, extra_llamafiles: List[str]):
        super().__init__()
        self.ollama_url = ollama_url
        self.llamafile_url = llamafile_url
        self.extra_llamafiles = extra_llamafiles

    def run(self):
        ollama_models: List[Dict[str, Any]] = []
        ollama_err = ""
        try:
            ollama_models = list_ollama_models(self.ollama_url)
        except Exception as e:
            ollama_err = str(e)

        llamafiles = discover_llamafiles(self.extra_llamafiles)
        server_info = check_llamafile_server(self.llamafile_url)
        self.models_loaded.emit(ollama_models, llamafiles, server_info)
        if ollama_err and not server_info.get("online"):
            self.error.emit(
                _("Ollama is not available at {url}: {error}").format(
                    url=self.ollama_url, error=ollama_err
                )
            )


class ChatStreamWorker(QThread):
    token_received = pyqtSignal(str)
    finished_stats = pyqtSignal(dict)
    error = pyqtSignal(str)

    def __init__(
        self,
        provider: str,
        base_url: str,
        model: str,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 4096,
    ):
        super().__init__()
        self.provider = provider
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.messages = messages
        self.temperature = temperature
        self.max_tokens = max_tokens
        self._aborted = False

    def abort(self):
        self._aborted = True

    def run(self):
        start_t = time.monotonic()
        try:
            if self.provider == "ollama":
                stats = self._run_ollama(start_t)
            else:
                stats = self._run_openai_compat(start_t)

            if not self._aborted:
                self.finished_stats.emit(stats)
        except Exception as e:
            if not self._aborted:
                self.error.emit(str(e))

    def _run_ollama(self, start_t: float) -> Dict[str, Any]:
        url = f"{self.base_url}/api/chat"
        payload = {
            "model": self.model,
            "messages": self.messages,
            "stream": True,
            "options": {
                "temperature": self.temperature,
                "num_predict": self.max_tokens,
            },
        }
        eval_count = 0
        eval_duration_ns = 0
        with requests.post(url, json=payload, stream=True, timeout=(10, 300)) as resp:
            resp.raise_for_status()
            for raw_bytes in resp.iter_lines(decode_unicode=False):
                if self._aborted:
                    break
                if not raw_bytes:
                    continue
                raw_line = raw_bytes.decode("utf-8", errors="replace")
                chunk = json.loads(raw_line)
                if "error" in chunk:
                    raise RuntimeError(chunk["error"])
                msg = chunk.get("message", {})
                content = msg.get("content", "")
                if content:
                    self.token_received.emit(content)
                if chunk.get("done"):
                    eval_count = chunk.get("eval_count", 0)
                    eval_duration_ns = chunk.get("eval_duration", 0)
                    break

        elapsed_ms = (time.monotonic() - start_t) * 1000.0
        tok_s = (eval_count / (eval_duration_ns / 1e9)) if eval_duration_ns > 0 else 0.0
        return {
            "eval_count": eval_count,
            "tokens_per_sec": round(tok_s, 1),
            "duration_ms": round(elapsed_ms, 0),
        }

    def _run_openai_compat(self, start_t: float) -> Dict[str, Any]:
        url = f"{self.base_url}/v1/chat/completions"
        stop_tokens = ["<|eot_id|>", "<|end_of_text|>", "<|im_end|>", "<|endoftext|>"]
        payload = {
            "model": self.model or "LLaMA_CPP",
            "messages": self.messages,
            "stream": True,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stop": stop_tokens,
        }
        approx_tokens = 0
        with requests.post(url, json=payload, stream=True, timeout=(10, 300)) as resp:
            resp.raise_for_status()
            for raw_bytes in resp.iter_lines(decode_unicode=False):
                if self._aborted:
                    break
                if not raw_bytes:
                    continue
                raw_line = raw_bytes.decode("utf-8", errors="replace")
                if raw_line.startswith("data: "):
                    data_str = raw_line[6:].strip()
                else:
                    continue
                if data_str == "[DONE]":
                    break
                chunk = json.loads(data_str)
                choices = chunk.get("choices", [])
                if choices:
                    delta = choices[0].get("delta", {})
                    content = delta.get("content", "")
                    if content:
                        for tok in stop_tokens:
                            content = content.replace(tok, "")
                        if content:
                            approx_tokens += 1
                            self.token_received.emit(content)

        elapsed_s = max(time.monotonic() - start_t, 0.001)
        return {
            "eval_count": approx_tokens,
            "tokens_per_sec": round(approx_tokens / elapsed_s, 1),
            "duration_ms": round(elapsed_s * 1000.0, 0),
        }


class LlamafileProcessManager(QObject):
    status_changed = pyqtSignal(bool, str)  # running, message
    log_line = pyqtSignal(str)
    crashed = pyqtSignal(int)  # exit code, when the server stops without being asked to

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._on_output)
        self.process.finished.connect(self._on_finished)
        self.process.errorOccurred.connect(self._on_error)
        self.current_path = ""
        self._stopping = False

    def is_running(self) -> bool:
        return self.process.state() != QProcess.ProcessState.NotRunning

    def start_llamafile(self, path: str, port: int = 8080):
        if self.is_running():
            self.stop_llamafile()

        if not os.path.isfile(path):
            self.status_changed.emit(False, _("File not found: {path}").format(path=path))
            return

        info = inspect_llamafile_format(path)
        if not info.get("valid"):
            kind = info.get("kind", "unknown")
            if kind == "pe":
                self.status_changed.emit(
                    False,
                    _("The file is a Windows executable (MZ) without a valid APE header."),
                )
            else:
                self.status_changed.emit(
                    False,
                    _("Not a valid Llamafile ({reason}).").format(reason=info.get("error", kind)),
                )
            return

        server_args = ["--server", "--nobrowser", "--port", str(port)]
        self.current_path = path
        self._stopping = False
        name = os.path.basename(path)

        if info["is_ape"]:
            ape_loader = info.get("ape_loader")
            if ape_loader:
                # Run directly via native Cosmopolitan APE loader (bypasses binfmt_misc DOSWin/Wine)
                self.status_changed.emit(
                    True,
                    _("Starting {name} with the APE loader ({loader}) on port {port}...").format(
                        name=name, loader=ape_loader, port=port
                    ),
                )
                self.process.start(ape_loader, [path, *server_args])
            else:
                # Fallback: execute as POSIX shell polyglot to bypass binfmt_misc Wine handler
                self.status_changed.emit(
                    True,
                    _("Starting {name} through /bin/sh (bypassing APE/Wine) on port {port}...").format(
                        name=name, port=port
                    ),
                )
                self.process.start("/bin/sh", [path, *server_args])
            return

        # Native ELF binary
        if not os.access(path, os.X_OK):
            try:
                os.chmod(path, os.stat(path).st_mode | 0o111)
            except Exception as e:
                self.status_changed.emit(False, _("No permission to run the file: {error}").format(error=e))
                return

        self.status_changed.emit(
            True, _("Starting {name} on port {port}...").format(name=name, port=port)
        )
        self.process.start(path, server_args)

    def stop_llamafile(self):
        if not self.is_running():
            return
        self._stopping = True
        self.process.terminate()
        if not self.process.waitForFinished(3000):
            self.process.kill()
            self.process.waitForFinished(1000)
        self.status_changed.emit(False, _("Llamafile stopped"))

    def _on_output(self):
        data = bytes(self.process.readAllStandardOutput()).decode("utf-8", errors="replace")
        for line in data.splitlines():
            if line.strip():
                self.log_line.emit(line)

    def _on_finished(self, exit_code, exit_status):
        if self._stopping:
            return
        self.status_changed.emit(
            False, _("Llamafile exited (code {code})").format(code=exit_code)
        )
        if exit_code != 0 or exit_status == QProcess.ExitStatus.CrashExit:
            self.crashed.emit(int(exit_code))

    def _on_error(self, err):
        if self._stopping:
            return
        reason = getattr(err, "name", str(err))
        self.status_changed.emit(
            False, _("Could not run the llamafile ({reason})").format(reason=reason)
        )
