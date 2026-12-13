# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Storage for KLLM conversations and settings.

Everything stays on this computer, in the XDG base directories:
  conversations: $XDG_DATA_HOME/kllm/conversations.json   (~/.local/share/kllm)
  settings:      $XDG_CONFIG_HOME/kllm/settings.json      (~/.config/kllm)
Files are written atomically and readable only by the user (mode 0600).
"""
import json
import os
import tempfile
from typing import Any, Dict, List

from kllm.core.models import Conversation

DEFAULT_SETTINGS: Dict[str, Any] = {
    "ollama_url": "http://localhost:11434",
    "llamafile_port": 8080,
    "llamafile_url": "http://127.0.0.1:8080",
    "llamafile_paths": [],
    "last_provider": "ollama",
    "last_model": "",
    "temperature": 0.7,
    "max_tokens": 4096,
    "sidebar_width": 240,
}


def _xdg_dir(var: str, fallback: str) -> str:
    value = os.environ.get(var, "")
    # The XDG spec says relative paths must be ignored.
    if value and os.path.isabs(value):
        return value
    return os.path.expanduser(fallback)


def data_dir() -> str:
    return os.path.join(_xdg_dir("XDG_DATA_HOME", "~/.local/share"), "kllm")


def config_dir() -> str:
    return os.path.join(_xdg_dir("XDG_CONFIG_HOME", "~/.config"), "kllm")


def conversations_file() -> str:
    return os.path.join(data_dir(), "conversations.json")


def settings_file() -> str:
    return os.path.join(config_dir(), "settings.json")


def _legacy_settings_file() -> str:
    # Versions before 1.0.0 kept settings next to the conversations.
    return os.path.join(data_dir(), "settings.json")


def _write_json(path: str, payload: Any) -> None:
    directory = os.path.dirname(path)
    os.makedirs(directory, mode=0o700, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".tmp-", suffix=".json", dir=directory)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(payload, fh, indent=2, ensure_ascii=False)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


class StorageManager:
    @staticmethod
    def load_conversations() -> List[Conversation]:
        path = conversations_file()
        convs: List[Conversation] = []
        try:
            with open(path, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            convs = [Conversation.from_dict(c) for c in data if isinstance(c, dict)]
        except FileNotFoundError:
            pass
        except (OSError, ValueError, TypeError, AttributeError):
            # Keep a damaged file aside instead of overwriting it on the next save.
            try:
                os.replace(path, path + ".broken")
            except OSError:
                pass
        return convs or [Conversation()]

    @staticmethod
    def save_conversations(conversations: List[Conversation]) -> None:
        _write_json(conversations_file(), [c.to_dict() for c in conversations])

    @staticmethod
    def load_settings() -> Dict[str, Any]:
        merged = dict(DEFAULT_SETTINGS)
        path = settings_file()
        if not os.path.exists(path) and os.path.exists(_legacy_settings_file()):
            path = _legacy_settings_file()
        try:
            with open(path, "r", encoding="utf-8") as fh:
                loaded = json.load(fh)
            if isinstance(loaded, dict):
                merged.update(loaded)
        except (OSError, ValueError):
            pass
        return merged

    @staticmethod
    def save_settings(settings: Dict[str, Any]) -> None:
        _write_json(settings_file(), settings)
        legacy = _legacy_settings_file()
        if os.path.exists(legacy):
            try:
                os.unlink(legacy)
            except OSError:
                pass
