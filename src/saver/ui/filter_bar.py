"""Filter pills (All / Starred / Marked for deletion) and the search box."""

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QWidget

from saver.ui.backup_table import FILTER_ALL, FILTER_MARKED, FILTER_STARRED
from uikit.widgets import PillGroup

MODES = ((FILTER_ALL, "All"), (FILTER_STARRED, "★ Starred"), (FILTER_MARKED, "Marked for deletion"))


class FilterBar(QWidget):
    """Emits mode_changed(mode) and text_changed(text)."""

    mode_changed = Signal(str)
    text_changed = Signal(str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(6)
        self.pills = PillGroup()
        for mode, caption in MODES:
            self.pills.add(mode, caption)
        self.pills.changed.connect(self.mode_changed)
        lay.addWidget(self.pills)
        lay.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search labels and notes")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(280)
        self.search.textChanged.connect(self.text_changed)
        lay.addWidget(self.search)

    def set_mode(self, mode: str) -> None:
        """Reflect a mode chosen elsewhere (e.g. the View menu)."""
        self.pills.set_current(mode)
