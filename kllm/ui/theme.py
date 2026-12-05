# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
Theme and KDE Plasma (Breeze) style helpers for KLLM.
"""
from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QIcon, QPalette
from PySide6.QtWidgets import QApplication, QToolButton


def is_dark_theme() -> bool:
    palette = QApplication.palette()
    return palette.window().color().lightness() < 128


def breeze_icon(name: str, fallback: str = "") -> QIcon:
    """Resolve a KDE Breeze theme icon with an optional fallback."""
    if fallback:
        return QIcon.fromTheme(name, QIcon.fromTheme(fallback))
    return QIcon.fromTheme(name)


def create_tool_button(
    icon_name: str,
    tooltip: str = "",
    fallback_icon: str = "",
    text: str = "",
    checkable: bool = False,
    size: int = 26,
    icon_size: int = 16,
) -> QToolButton:
    """Create a square, Breeze-native QToolButton with auto-raise."""
    btn = QToolButton()
    btn.setAutoRaise(True)
    btn.setIcon(breeze_icon(icon_name, fallback_icon))
    btn.setIconSize(QSize(icon_size, icon_size))
    btn.setCheckable(checkable)
    if tooltip:
        btn.setToolTip(tooltip)
    if text:
        btn.setText(text)
        btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        btn.setFixedHeight(size)
    else:
        btn.setFixedSize(size, size)
    return btn


def get_badge_stylesheet(
    bg_color: str,
    text_color: str = "#ffffff",
    font_size: str = "11px",
    padding: str = "2px 7px",
) -> str:
    return f"""
        QLabel {{
            background-color: {bg_color};
            color: {text_color};
            font-size: {font_size};
            font-weight: bold;
            border-radius: 3px;
            padding: {padding};
        }}
    """


def get_pill_stylesheet() -> str:
    palette = QApplication.palette()
    bg = palette.color(QPalette.ColorRole.Button).name()
    fg = palette.color(QPalette.ColorRole.ButtonText).name()
    border = palette.color(QPalette.ColorRole.Mid).name()
    return f"""
        QFrame#metricPill {{
            background-color: {bg};
            border: 1px solid {border};
            border-radius: 3px;
        }}
        QFrame#metricPill QLabel {{
            color: {fg};
            font-size: 11px;
            font-weight: 600;
            background: transparent;
            border: none;
        }}
    """
