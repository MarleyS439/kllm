# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Data models for KLLM.
"""
import uuid
from dataclasses import asdict, dataclass, field
from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple

from kllm.i18n import N_, _

# (id, name, system prompt). Names and prompts are translated when shown.
SYSTEM_PRESETS: List[Tuple[str, str, str]] = [
    (
        "general",
        N_("General Assistant"),
        N_(
            "You are a helpful, clear and concise assistant. "
            "Answer in the same language as the user and use code blocks with the language specified."
        ),
    ),
    (
        "code",
        N_("Code Engineer"),
        N_(
            "You are a senior software engineer. Write clean, well-structured, idiomatic, "
            "production-ready code, explaining only what is essential."
        ),
    ),
    (
        "review",
        N_("Reviewer / Debug"),
        N_(
            "You are an expert in debugging and code review. Find bugs, edge cases and "
            "performance problems, and propose clear fixes."
        ),
    ),
    (
        "linux",
        N_("Linux / KDE Expert"),
        N_(
            "You are an expert in Linux, KDE Plasma, Qt6/PyQt6 and shell automation. "
            "Give safe commands and idiomatic solutions for the KDE environment."
        ),
    ),
]


def preset_name(preset_id: str) -> str:
    for pid, name, _prompt in SYSTEM_PRESETS:
        if pid == preset_id:
            return _(name)
    return ""


def preset_prompt(preset_id: str) -> str:
    for pid, _name, prompt in SYSTEM_PRESETS:
        if pid == preset_id:
            return _(prompt)
    return ""


def match_preset(prompt: str) -> Optional[str]:
    """Return the id of the preset whose prompt (in English or translated) equals `prompt`."""
    text = prompt.strip()
    for pid, _name, source in SYSTEM_PRESETS:
        if text in (source, _(source)):
            return pid
    return None


def default_title() -> str:
    return _("New Chat")


def default_system_prompt() -> str:
    return preset_prompt("general")


@dataclass
class ChatMessage:
    role: str  # "user" | "assistant" | "system"
    content: str
    model: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    tokens_per_sec: float = 0.0
    eval_count: int = 0
    duration_ms: float = 0.0
    thinking: str = ""  # reasoning shown apart from the answer; never sent back to the model
    attachments: List[Dict[str, Any]] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ChatMessage":
        return cls(
            role=data.get("role", "user"),
            content=data.get("content", ""),
            model=data.get("model", ""),
            timestamp=data.get("timestamp", ""),
            tokens_per_sec=float(data.get("tokens_per_sec", 0.0) or 0.0),
            eval_count=int(data.get("eval_count", 0) or 0),
            duration_ms=float(data.get("duration_ms", 0.0) or 0.0),
            thinking=data.get("thinking", "") or "",
            attachments=[a for a in data.get("attachments", []) or [] if isinstance(a, dict)],
        )


@dataclass
class Conversation:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    title: str = field(default_factory=default_title)
    provider: str = "ollama"  # "ollama" | "llamafile"
    model: str = ""
    system_prompt: str = field(default_factory=default_system_prompt)
    temperature: float = 0.7
    max_tokens: int = 4096
    messages: List[ChatMessage] = field(default_factory=list)
    updated_at: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "provider": self.provider,
            "model": self.model,
            "system_prompt": self.system_prompt,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "messages": [m.to_dict() for m in self.messages],
            "updated_at": self.updated_at,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Conversation":
        return cls(
            id=data.get("id") or str(uuid.uuid4()),
            title=data.get("title") or default_title(),
            provider=data.get("provider", "ollama"),
            model=data.get("model", ""),
            system_prompt=data.get("system_prompt", default_system_prompt()),
            temperature=float(data.get("temperature", 0.7)),
            max_tokens=int(data.get("max_tokens", 4096)),
            messages=[ChatMessage.from_dict(m) for m in data.get("messages", []) if isinstance(m, dict)],
            updated_at=data.get("updated_at", ""),
        )
