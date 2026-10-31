"""GUI bootstrap (§15.1)."""

import logging
import sys
import time
import traceback
from types import TracebackType

from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QMessageBox

from saver.core import paths
from saver.core.engine import SaverService
from saver.core.errors import LedgerError, LockHeldError, SaverError

log = logging.getLogger("saver.ui")


def _excepthook(
    exc_type: type[BaseException], exc: BaseException, tb: TracebackType | None
) -> None:
    log.error("unhandled exception:\n%s", "".join(traceback.format_exception(exc_type, exc, tb)))
    if QApplication.instance() is not None:
        QMessageBox.critical(
            None, "Saver", f"Unexpected error, see {paths.logs_root() / 'saver.log'}"
        )


def run_gui() -> int:
    """Start the Qt application and return its exit code."""
    app = QApplication.instance() or QApplication(sys.argv)
    app.setApplicationName("Saver")
    app.setOrganizationName("Saver")
    app.setDesktopFileName("saver")
    app.setWindowIcon(QIcon.fromTheme("document-save"))
    from saver.ui.theme import apply_app_theme

    apply_app_theme(app)
    started = time.monotonic()
    try:
        service = SaverService.open(lock_role="gui")
    except LockHeldError as e:
        QMessageBox.warning(None, "Saver", f"Saver is already running.\n\n{e.message}")
        return 3
    except LedgerError as e:
        QMessageBox.critical(None, "Saver", e.full_text())
        return 2
    except SaverError as e:
        QMessageBox.critical(None, "Saver", e.full_text())
        return 2
    elapsed = time.monotonic() - started
    if elapsed > 1.0:
        log.warning("startup took %.1f s", elapsed)
    sys.excepthook = _excepthook
    from saver.ui.main_window import MainWindow

    try:
        window = MainWindow(service)
        window.show()
        return app.exec()
    finally:
        service.close()
