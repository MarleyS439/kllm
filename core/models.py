"""
Data models for KLLM.
"""
from dataclasses import dataclass, field, asdict
from datetime import datetime
from typing import List, Dict, Any
import uuid


SYSTEM_PRESETS: Dict[str, str] = {
    "Assistente Geral": (
        "Você é um assistente útil, claro e objetivo. "
        "Responda no mesmo idioma do usuário e use blocos de código com a linguagem especificada."
    ),
    "Engenheiro de Código": (
        "Você é um engenheiro de software sênior. Gere código limpo, bem estruturado, "
        "idiomático e pronto para produção, explicando apenas o essencial."
    ),
    "Revisor / Debug": (
        "Você é especialista em depuração e revisão de código. Identifique bugs, "
        "casos de borda, problemas de performance e proponha correções claras."
    ),
    "Especialista Linux / KDE": (
        "Você é um especialista em Linux, KDE Plasma, Qt6/PyQt6 e automação shell. "
        "Forneça comandos seguros e soluções idiomáticas para o ambiente KDE."
    ),
}


@dataclass
class ChatMessage:
    role: str  # "user" | "assistant" | "system"
    content: str
    model: str = ""
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat(timespec="seconds"))
    tokens_per_sec: float = 0.0
    eval_count: int = 0
    duration_ms: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "ChatMessage":
        return cls(
            role=data.get("role", "user"),
            content=data.get("content", ""),
            model=data.get("model", ""),
            timestamp=data.get("timestamp", ""),
            tokens_per_sec=float(data.get("tokens_per_sec", 0.0)),
            eval_count=int(data.get("eval_count", 0)),
            duration_ms=float(data.get("duration_ms", 0.0)),
        )


@dataclass
class Conversation:
    id: str = field(default_factory=lambda: str(uuid.uuid4()))
    title: str = "Nova Conversa"
    provider: str = "ollama"  # "ollama" | "llamafile"
    model: str = ""
    system_prompt: str = SYSTEM_PRESETS["Assistente Geral"]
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
            id=data.get("id", str(uuid.uuid4())),
            title=data.get("title", "Nova Conversa"),
            provider=data.get("provider", "ollama"),
            model=data.get("model", ""),
            system_prompt=data.get("system_prompt", SYSTEM_PRESETS["Assistente Geral"]),
            temperature=float(data.get("temperature", 0.7)),
            max_tokens=int(data.get("max_tokens", 4096)),
            messages=[ChatMessage.from_dict(m) for m in data.get("messages", [])],
            updated_at=data.get("updated_at", ""),
        )
