"""
Storage manager for KLLM conversations and settings.
"""
import json
import os
from typing import Any, Dict, List

from core.models import Conversation

DATA_DIR = os.path.expanduser("~/.local/share/kllm")
CONVERSATIONS_FILE = os.path.join(DATA_DIR, "conversations.json")
SETTINGS_FILE = os.path.join(DATA_DIR, "settings.json")

DEFAULT_SETTINGS: Dict[str, Any] = {
    "ollama_url": "http://localhost:11434",
    "llamafile_port": 8080,
    "llamafile_url": "http://127.0.0.1:8080",
    "llamafile_paths": [],
    "last_provider": "ollama",
    "last_model": "",
    "temperature": 0.7,
    "max_tokens": 4096,
}


class StorageManager:
    @staticmethod
    def ensure_data_dir():
        os.makedirs(DATA_DIR, exist_ok=True)

    @classmethod
    def load_conversations(cls) -> List[Conversation]:
        cls.ensure_data_dir()
        if not os.path.exists(CONVERSATIONS_FILE):
            return [Conversation(title="Nova Conversa")]
        try:
            with open(CONVERSATIONS_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            convs = [Conversation.from_dict(c) for c in data]
            return convs if convs else [Conversation(title="Nova Conversa")]
        except Exception:
            return [Conversation(title="Nova Conversa")]

    @classmethod
    def save_conversations(cls, conversations: List[Conversation]):
        cls.ensure_data_dir()
        with open(CONVERSATIONS_FILE, "w", encoding="utf-8") as f:
            json.dump([c.to_dict() for c in conversations], f, indent=2, ensure_ascii=False)

    @classmethod
    def load_settings(cls) -> Dict[str, Any]:
        cls.ensure_data_dir()
        merged = dict(DEFAULT_SETTINGS)
        if os.path.exists(SETTINGS_FILE):
            try:
                with open(SETTINGS_FILE, "r", encoding="utf-8") as f:
                    loaded = json.load(f)
                if isinstance(loaded, dict):
                    merged.update(loaded)
            except Exception:
                pass
        return merged

    @classmethod
    def save_settings(cls, settings: Dict[str, Any]):
        cls.ensure_data_dir()
        with open(SETTINGS_FILE, "w", encoding="utf-8") as f:
            json.dump(settings, f, indent=2, ensure_ascii=False)
