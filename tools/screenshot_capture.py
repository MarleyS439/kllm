#!/usr/bin/env python3
# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Helper for tools/screenshots.sh. Always run it with a throwaway HOME.

  screenshot_capture.py seed FILE            write a sample conversations.json; the
                                             answers come from the local Ollama when
                                             it is running (KLLM_SHOT_MODEL)
  screenshot_capture.py capture OUT SUFFIX   open the real KLLM window offscreen and
                                             save OUT/chat{SUFFIX}.png and
                                             OUT/parameters{SUFFIX}.png (1152x720)
"""
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

MODEL = os.environ.get("KLLM_SHOT_MODEL", "qwen2.5:3b-instruct")
OLLAMA = os.environ.get("KLLM_SHOT_OLLAMA", "http://127.0.0.1:11434")
WIDTH, HEIGHT = 1152, 720

PROMPTS = [
    "Write a short Python function that checks whether a string is a palindrome, "
    "ignoring case and spaces. Then explain it in two sentences.",
    "What does `systemctl --user` do? Answer in two sentences.",
    "Suggest three names for a KDE Plasma widget that shows the weather.",
]

# Used only when Ollama is not reachable, so the script still produces images.
FALLBACK = [
    "```python\ndef is_palindrome(text: str) -> bool:\n"
    "    cleaned = \"\".join(text.lower().split())\n"
    "    return cleaned == cleaned[::-1]\n```\n\n"
    "The function lowercases the text and removes spaces. It then compares the "
    "cleaned string with its reverse.",
    "It manages systemd units that belong to your user session instead of the whole "
    "system. You can start, stop and enable your own services without root.",
    "1. **SkyGlance**\n2. **Plasma Forecast**\n3. **WeatherPeek**",
]


def _title(text: str) -> str:
    first = text.splitlines()[0][:42]
    return first + ("..." if len(text) > 42 else "")


def _ask(prompt: str, system: str):
    import requests

    resp = requests.post(
        f"{OLLAMA}/api/chat",
        json={
            "model": MODEL,
            "stream": False,
            "messages": [{"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "options": {"temperature": 0, "seed": 7, "num_predict": 400},
        },
        timeout=(5, 300),
    )
    resp.raise_for_status()
    data = resp.json()
    eval_count = int(data.get("eval_count", 0))
    duration = data.get("eval_duration", 0) or 0
    speed = round(eval_count / (duration / 1e9), 1) if duration else 0.0
    return data["message"]["content"].strip(), eval_count, speed, data.get("total_duration", 0) / 1e6


def seed(path: str):
    from kllm.core.models import ChatMessage, Conversation, default_system_prompt

    system = default_system_prompt()
    convs = []
    for idx, prompt in enumerate(PROMPTS):
        try:
            answer, count, speed, ms = _ask(prompt, system)
        except Exception as e:  # Ollama not running or model missing
            print(f"Ollama not available ({e}); using the built-in sample answer", file=sys.stderr)
            answer, count, speed, ms = FALLBACK[idx], 0, 0.0, 0.0
        conv = Conversation(title=_title(prompt), provider="ollama", model=MODEL)
        conv.messages = [
            ChatMessage(role="user", content=prompt),
            ChatMessage(
                role="assistant", content=answer, model=MODEL,
                tokens_per_sec=speed, eval_count=count, duration_ms=round(ms),
            ),
        ]
        convs.append(conv)
    with open(path, "w", encoding="utf-8") as fh:
        json.dump([c.to_dict() for c in convs], fh, indent=2, ensure_ascii=False)
    print(path)


def capture(out_dir: str, suffix: str):
    from PySide6.QtCore import QTimer
    from PySide6.QtGui import QCursor
    from PySide6.QtWidgets import QApplication, QToolTip

    from kllm import app as kllm_app
    from kllm.ui import main_window

    windows = []

    class CaptureWindow(main_window.MainWindow):
        def __init__(self):
            super().__init__()
            windows.append(self)

    def grab(name: str):
        QToolTip.hideText()
        QCursor.setPos(-100, -100)
        win = windows[0]
        win.statusBar().clearMessage()
        path = os.path.join(out_dir, f"{name}{suffix}.png")
        win.grab().save(path)
        print(path, flush=True)

    def resize():
        win = windows[0]
        win.resize(WIDTH, HEIGHT)
        win.main_splitter.setSizes([250, WIDTH - 250])

    def open_parameters():
        windows[0]._toggle_params_drawer(True)
        QTimer.singleShot(500, windows[0].chat_view.scroll_to_bottom)

    steps = [
        (300, resize),
        (6000, lambda: grab("chat")),
        (6500, open_parameters),
        (8000, lambda: grab("parameters")),
        (8500, QApplication.quit),
    ]
    import PySide6.QtWidgets as widgets

    class CaptureApp(widgets.QApplication):
        def exec(self):
            for delay, fn in steps:
                QTimer.singleShot(delay, fn)
            return super().exec()

    main_window.MainWindow = CaptureWindow
    widgets.QApplication = CaptureApp
    sys.argv = ["kllm"]
    try:
        kllm_app.main()
    except SystemExit:
        pass


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "seed":
        seed(sys.argv[2])
    elif len(sys.argv) == 4 and sys.argv[1] == "capture":
        capture(sys.argv[2], sys.argv[3])
    else:
        print(__doc__.strip())
        sys.exit(2)
