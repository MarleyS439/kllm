# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Model status indicator: a colored dot and a short text next to the model list,
always visible, telling whether the selected model is offline, loading,
loaded in memory or busy.
"""
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel

from kllm.ui.theme import get_pill_stylesheet

STATE_COLORS = {
    "offline": "#da4453",  # Breeze red
    "stopped": "#7f8c8d",  # gray
    "idle": "#7f8c8d",
    "loading": "#f67400",  # Breeze orange
    "ready": "#27ae60",  # Breeze green
    "busy": "#3daee9",  # Breeze blue
}
PULSING = {"loading", "busy"}


class ModelStatusIndicator(QFrame):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("metricPill")
        self.setStyleSheet(get_pill_stylesheet())
        lay = QHBoxLayout(self)
        lay.setContentsMargins(7, 2, 8, 2)
        lay.setSpacing(6)
        self.dot = QLabel()
        self.dot.setFixedSize(10, 10)
        lay.addWidget(self.dot)
        self.label = QLabel()
        lay.addWidget(self.label)
        self.setMinimumWidth(210)
        self._state = ""
        self._dim = False
        self._timer = QTimer(self)
        self._timer.setInterval(550)
        self._timer.timeout.connect(self._pulse)
        self.set_state("stopped", "")

    @property
    def state(self) -> str:
        return self._state

    def set_state(self, state: str, text: str, tooltip: str = ""):
        self._state = state
        self.label.setText(text)
        self.setToolTip(tooltip or text)
        self._dim = False
        self._paint_dot()
        if state in PULSING:
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._timer.stop()

    def _pulse(self):
        self._dim = not self._dim
        self._paint_dot()

    def _paint_dot(self):
        color = STATE_COLORS.get(self._state, "#7f8c8d")
        r, g, b = (int(color[i:i + 2], 16) for i in (1, 3, 5))
        alpha = 70 if self._dim else 255
        self.dot.setStyleSheet(
            f"background-color: rgba({r}, {g}, {b}, {alpha}); border-radius: 5px; border: none;"
        )
