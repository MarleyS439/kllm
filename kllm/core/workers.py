# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Background QThread workers and QProcess manager for KLLM.
"""
import json
import os
import time
from typing import Any, Dict, List, Optional
import requests
from PySide6.QtCore import QThread, QObject, QProcess, Signal

from kllm.i18n import _
from kllm.core.providers import (
    ollama_model_status,
    list_ollama_models,
    discover_llamafiles,
    check_llamafile_server,
    inspect_llamafile_format,
)
from kllm.core import cloud
from kllm.core.reasoning import ThinkSplitter


class ModelListWorker(QThread):
    models_loaded = Signal(list, list, dict)  # ollama_models, llamafiles, llamafile_server
    error = Signal(str)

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


class StatusWorker(QThread):
    """One background check of the selected engine; never blocks the window."""

    status_ready = Signal(dict)

    def __init__(self, provider: str, ollama_url: str, model: str, llamafile_url: str):
        super().__init__()
        self.provider = provider
        self.ollama_url = ollama_url
        self.model = model
        self.llamafile_url = llamafile_url

    def run(self):
        if self.provider == "ollama":
            info = ollama_model_status(self.ollama_url, self.model)
        else:
            info = check_llamafile_server(self.llamafile_url, timeout=1.0)
        info["provider"] = self.provider
        info["model"] = self.model
        self.status_ready.emit(info)


def _http_error_message(resp) -> str:
    """The server's own error text (llama.cpp and Ollama send JSON), else the status line."""
    try:
        data = resp.json()
        err = data.get("error", data)
        if isinstance(err, dict):
            err = err.get("message") or err
        return f"HTTP {resp.status_code}: {err}"
    except Exception:
        text = (resp.text or "").strip()[:300]
        return f"HTTP {resp.status_code}: {text or resp.reason}"


class ChatStreamWorker(QThread):
    """Executa chat em streaming pela API Ollama nativa ou OpenAI-compatible."""

    token_received = Signal(str)
    thinking_received = Signal(str)
    finished_stats = Signal(dict)
    error = Signal(str)

    def __init__(
        self,
        provider: str,
        base_url: str,
        model: str,
        messages: List[Dict[str, Any]],
        temperature: float = 0.7,
        max_tokens: int = 4096,
        num_ctx: int = 0,
        think: Optional[bool] = None,
        url: str = "",
        headers: Optional[Dict[str, str]] = None,
    ):
        super().__init__()
        self.provider = provider
        self.base_url = base_url.rstrip("/")
        self.model = model
        self.messages = messages
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.num_ctx = num_ctx
        self.think = think  # None: leave it to the model
        # Online services: the full chat completions URL and the authorization header
        self.url = url
        self.headers = headers or {}
        self._aborted = False
        self._splitter = ThinkSplitter()

    def abort(self):
        self._aborted = True

    def run(self):
        start_t = time.monotonic()
        try:
            if self.provider in ("ollama", "ollama-api"):
                stats = self._run_ollama(start_t)
            else:
                stats = self._run_openai_compat(start_t)

            if not self._aborted:
                self.finished_stats.emit(stats)
        except requests.ConnectionError:
            if not self._aborted:
                self.error.emit(
                    _("Could not connect to {url}. Is the server running?").format(url=self.base_url)
                )
        except requests.Timeout:
            if not self._aborted:
                self.error.emit(_("The server did not answer in time."))
        except Exception as e:
            if not self._aborted:
                self.error.emit(str(e))

    def _emit_parts(self, parts):
        for kind, text in parts:
            if kind == "thinking":
                self.thinking_received.emit(text)
            else:
                self.token_received.emit(text)

    def _emit_content(self, content: str):
        if content:
            self._emit_parts(self._splitter.feed(content))

    def _run_ollama(self, start_t: float) -> Dict[str, Any]:
        url = f"{self.base_url}/api/chat"
        options: Dict[str, Any] = {
            "temperature": self.temperature,
            "num_predict": self.max_tokens,
        }
        if self.num_ctx:
            options["num_ctx"] = self.num_ctx
        payload = {
            "model": self.model,
            "messages": self.messages,
            "stream": True,
            "options": options,
        }
        if self.think is not None:
            payload["think"] = self.think
        final: Dict[str, Any] = {}
        with requests.post(url, json=payload, headers=self.headers, stream=True, timeout=(10, 600)) as resp:
            if resp.status_code >= 400:
                raise RuntimeError(_http_error_message(resp))
            for raw_bytes in resp.iter_lines(decode_unicode=False):
                if self._aborted:
                    break
                if not raw_bytes:
                    continue
                raw_line = raw_bytes.decode("utf-8", errors="replace")
                chunk = json.loads(raw_line)
                if "error" in chunk:
                    raise RuntimeError(chunk["error"])
                msg = chunk.get("message", {}) or {}
                thinking = msg.get("thinking", "")
                if thinking:
                    self.thinking_received.emit(thinking)
                self._emit_content(msg.get("content", ""))
                if chunk.get("done"):
                    final = chunk
                    break

        self._emit_parts(self._splitter.flush())
        eval_count = final.get("eval_count", 0)
        eval_duration_ns = final.get("eval_duration", 0)
        elapsed_ms = (time.monotonic() - start_t) * 1000.0
        tok_s = (eval_count / (eval_duration_ns / 1e9)) if eval_duration_ns > 0 else 0.0
        return {
            "eval_count": eval_count,
            "tokens_per_sec": round(tok_s, 1),
            "duration_ms": round(elapsed_ms, 0),
            "prompt_tokens": final.get("prompt_eval_count", 0),
            "load_ms": round(final.get("load_duration", 0) / 1e6, 0),
        }

    def _run_openai_compat(self, start_t: float) -> Dict[str, Any]:
        url = self.url or f"{self.base_url}/v1/chat/completions"
        stop_tokens = ["<|eot_id|>", "<|end_of_text|>", "<|im_end|>", "<|endoftext|>"]
        payload = {
            "model": self.model or "LLaMA_CPP",
            "messages": self.messages,
            "stream": True,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "stream_options": {"include_usage": True},
        }
        if not self.url:
            # Local llama.cpp templates sometimes leak their end tokens; online services stop by themselves
            payload["stop"] = stop_tokens
            if self.think is not None:
                payload["chat_template_kwargs"] = {"enable_thinking": self.think}
        approx_tokens = 0
        first_token_t = 0.0
        usage: Dict[str, Any] = {}
        timings: Dict[str, Any] = {}
        with requests.post(url, json=payload, headers=self.headers, stream=True, timeout=(10, 600)) as resp:
            if resp.status_code >= 400:
                raise RuntimeError(_http_error_message(resp))
            for raw_bytes in resp.iter_lines(decode_unicode=False):
                if self._aborted:
                    break
                if not raw_bytes:
                    continue
                raw_line = raw_bytes.decode("utf-8", errors="replace")
                if raw_line.startswith("data: "):
                    data_str = raw_line[6:].strip()
                elif raw_line.startswith("{"):  # some servers send a bare JSON error
                    data_str = raw_line
                else:
                    continue
                if data_str == "[DONE]":
                    break
                chunk = json.loads(data_str)
                if "error" in chunk:
                    err = chunk["error"]
                    raise RuntimeError(err.get("message", err) if isinstance(err, dict) else err)
                usage = chunk.get("usage") or usage
                timings = chunk.get("timings") or timings
                choices = chunk.get("choices", [])
                if not choices:
                    continue
                delta = choices[0].get("delta", {}) or {}
                reasoning = delta.get("reasoning_content") or delta.get("reasoning") or ""
                content = delta.get("content") or ""
                for tok in stop_tokens:
                    content = content.replace(tok, "")
                if reasoning or content:
                    approx_tokens += 1
                    if not first_token_t:
                        first_token_t = time.monotonic()
                if reasoning:
                    self.thinking_received.emit(reasoning)
                self._emit_content(content)

        self._emit_parts(self._splitter.flush())
        now = time.monotonic()
        eval_count = int(timings.get("predicted_n") or usage.get("completion_tokens") or approx_tokens)
        tok_s = float(timings.get("predicted_per_second") or 0.0)
        if not tok_s and first_token_t:
            tok_s = approx_tokens / max(now - first_token_t, 0.001)
        return {
            "eval_count": eval_count,
            "tokens_per_sec": round(tok_s, 1),
            "duration_ms": round((now - start_t) * 1000.0, 0),
            "prompt_tokens": int(timings.get("prompt_n") or usage.get("prompt_tokens") or 0),
            "load_ms": 0,
        }


class CloudModelsWorker(QThread):
    """Reads the service's credentials (KWallet may ask for its password) and lists its models."""

    loaded = Signal(str, list)  # service, models
    failed = Signal(str, str)  # service, message

    def __init__(self, service: str, settings: Dict[str, Any], values: Optional[Dict[str, str]] = None):
        super().__init__()
        self.service = service
        self.settings = settings
        self.values = values

    def run(self):
        try:
            values = self.values or cloud.credentials(self.service, self.settings)
            if not values:
                self.failed.emit(self.service, _("No key found for {service}. Open Models > Online Services.").format(
                    service=cloud.SERVICES[self.service].name))
                return
            self.loaded.emit(self.service, cloud.list_models(self.service, values))
        except Exception as e:  # noqa: BLE001 - shown to the user
            self.failed.emit(self.service, str(e))


class ImageWorker(QThread):
    """Creates images with an online image model."""

    done = Signal(list, str)  # [{"mime", "data"}], text from the model
    error = Signal(str)

    def __init__(self, service: str, values: Dict[str, str], model: Dict[str, Any], prompt: str,
                 images: List[Dict[str, str]]):
        super().__init__()
        self.service = service
        self.values = values
        self.model = model
        self.prompt = prompt
        self.images = images
        self._aborted = False

    def abort(self):
        self._aborted = True

    def run(self):
        try:
            images, text = cloud.generate_image(self.service, self.values, self.model, self.prompt, self.images)
            if not self._aborted:
                self.done.emit(images, text)
        except Exception as e:  # noqa: BLE001 - shown to the user
            if not self._aborted:
                self.error.emit(str(e))


class LlamafileProcessManager(QObject):
    status_changed = Signal(bool, str)  # running, message
    log_line = Signal(str)
    crashed = Signal(int)  # exit code, when the server stops without being asked to

    def __init__(self, parent=None):
        super().__init__(parent)
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.ProcessChannelMode.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._on_output)
        self.process.finished.connect(self._on_finished)
        self.process.errorOccurred.connect(self._on_error)
        self.current_path = ""
        self._stopping = False
        self._program = ""
        self._args: List[str] = []
        self._nobrowser_rejected = False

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
                self._launch(ape_loader, [path, *server_args])
            else:
                # Fallback: execute as POSIX shell polyglot to bypass binfmt_misc Wine handler
                self.status_changed.emit(
                    True,
                    _("Starting {name} through /bin/sh (bypassing APE/Wine) on port {port}...").format(
                        name=name, port=port
                    ),
                )
                self._launch("/bin/sh", [path, *server_args])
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
        self._launch(path, server_args)

    def _launch(self, program: str, args: List[str]):
        self._program = program
        self._args = list(args)
        self._nobrowser_rejected = False
        self.process.start(program, args)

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
                if "invalid argument: --nobrowser" in line:
                    self._nobrowser_rejected = True
                self.log_line.emit(line)

    def _on_finished(self, exit_code, exit_status):
        if self._stopping:
            return
        self._on_output()
        if self._nobrowser_rejected and "--nobrowser" in self._args:
            # llamafile 0.10 and newer dropped --nobrowser (--server never opens a browser).
            args = [a for a in self._args if a != "--nobrowser"]
            self.status_changed.emit(
                True,
                _("Restarting {name} without --nobrowser (newer llamafile)...").format(
                    name=os.path.basename(self.current_path)
                ),
            )
            self._launch(self._program, args)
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
