"""GUI bootstrap (stub for P00: an empty main window)."""

import sys

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMainWindow


def run_gui() -> int:
    """Start the Qt application and return its exit code."""
    app = QApplication(sys.argv)
    app.setApplicationName("Saver")
    app.setOrganizationName("Saver")
    app.setDesktopFileName("saver")
    app.setWindowIcon(QIcon.fromTheme("document-save"))
    window = QMainWindow()
    window.setWindowTitle("Saver")
    window.setMinimumSize(900, 560)
    window.show()
    return app.exec()
