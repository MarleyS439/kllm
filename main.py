#!/usr/bin/env python3
"""
KLLM - Cliente de Chat IA Local (Ollama & Llamafile) Nativo para KDE Plasma.
"""
import os
import sys

current_dir = os.path.dirname(os.path.abspath(__file__))
if current_dir not in sys.path:
    sys.path.insert(0, current_dir)

from PyQt6.QtGui import QIcon
from PyQt6.QtWidgets import QApplication

from ui.main_window import MainWindow


def main():
    app = QApplication(sys.argv)
    app.setApplicationName("KLLM")
    app.setApplicationDisplayName("KLLM")
    app.setDesktopFileName("kllm")
    app.setOrganizationName("MarleyS439")
    app.setOrganizationDomain("marleys439.github.io")

    icon_path = os.path.join(current_dir, "assets", "kllm.svg")
    if os.path.exists(icon_path):
        app.setWindowIcon(QIcon(icon_path))

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
