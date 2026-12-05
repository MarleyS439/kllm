# SPDX-License-Identifier: LicenseRef-KLLM-Proprietary
"""
KLLM application entry point.
"""
import os
import sys

from kllm import APP_ID, APP_NAME, __version__, i18n

ICON_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data", f"{APP_ID}.svg"
)


def _install_qt_translations(app, language: str):
    """Translate Qt's own strings (standard buttons, file dialogs) too."""
    from PySide6.QtCore import QLibraryInfo, QLocale, QTranslator

    if language == i18n.SOURCE_LANGUAGE:
        QLocale.setDefault(QLocale(QLocale.Language.English, QLocale.Country.UnitedStates))
        return
    QLocale.setDefault(QLocale(language))
    translator = QTranslator(app)
    path = QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)
    if translator.load(f"qtbase_{language}", path) or translator.load(
        f"qtbase_{language.split('_')[0]}", path
    ):
        app.installTranslator(translator)


def main():
    if "--version" in sys.argv[1:]:
        print(f"{APP_NAME} {__version__}")
        return

    language = i18n.setup()

    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QApplication

    app = QApplication(sys.argv)
    app.setApplicationName("kllm")
    app.setApplicationDisplayName(APP_NAME)
    app.setApplicationVersion(__version__)
    app.setDesktopFileName(APP_ID)
    app.setOrganizationDomain("marleys439.github.io")
    _install_qt_translations(app, language)

    fallback = QIcon(ICON_PATH) if os.path.exists(ICON_PATH) else QIcon()
    app.setWindowIcon(QIcon.fromTheme(APP_ID, fallback))

    from kllm.ui.main_window import MainWindow

    window = MainWindow()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
