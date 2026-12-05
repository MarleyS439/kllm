# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Separate a model's reasoning from its answer while tokens stream in.

Servers that understand reasoning models send it in its own field (Ollama:
message.thinking, llama.cpp: delta.reasoning_content). Others put it inline,
between <think> and </think>; ThinkSplitter handles that case, even when a tag
is split across two chunks.
"""
from typing import List, Tuple

OPEN_TAG = "<think>"
CLOSE_TAG = "</think>"


class ThinkSplitter:
    def __init__(self):
        self._buffer = ""
        self._in_think = False
        self._seen_text = False

    def feed(self, chunk: str) -> List[Tuple[str, str]]:
        """Return [(kind, text)] with kind "thinking" or "content"."""
        self._buffer += chunk
        out: List[Tuple[str, str]] = []
        while self._buffer:
            tag = CLOSE_TAG if self._in_think else OPEN_TAG
            idx = self._buffer.find(tag)
            if idx >= 0:
                self._emit(out, self._buffer[:idx])
                self._buffer = self._buffer[idx + len(tag):]
                self._in_think = not self._in_think
                continue
            # Keep a possible partial tag at the end for the next chunk.
            keep = 0
            for n in range(min(len(tag) - 1, len(self._buffer)), 0, -1):
                if tag.startswith(self._buffer[-n:]):
                    keep = n
                    break
            self._emit(out, self._buffer[: len(self._buffer) - keep])
            self._buffer = self._buffer[len(self._buffer) - keep:]
            break
        return out

    def flush(self) -> List[Tuple[str, str]]:
        out: List[Tuple[str, str]] = []
        self._emit(out, self._buffer)
        self._buffer = ""
        return out

    def _emit(self, out: List[Tuple[str, str]], text: str):
        if not text:
            return
        kind = "thinking" if self._in_think else "content"
        if kind == "content" and not self._seen_text:
            # Drop the blank lines models put right after </think>.
            text = text.lstrip("\n")
            if not text:
                return
        if kind == "content":
            self._seen_text = True
        if out and out[-1][0] == kind:
            out[-1] = (kind, out[-1][1] + text)
        else:
            out.append((kind, text))
