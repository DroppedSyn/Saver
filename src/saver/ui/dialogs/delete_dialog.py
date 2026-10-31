"""Delete dialog (§15.5): confirmation, newest-backup note, starred gating, multi-select."""

from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from saver.core.models import BackupRecord
from saver.ui import theme
from saver.ui.formatting import local_time

STARRED_TEXT = "I understand this backup is starred (kept forever)"
STARRED_TEXT_MANY = "I understand {n} of these backups are starred (kept forever)"


def describe(r: BackupRecord) -> str:
    """'31 Oct 2026 19:30 (label)'."""
    return local_time(r.created_at) + (f" ({r.label})" if r.label else "")


class DeleteDialog(QDialog):
    def __init__(
        self,
        records: list[BackupRecord],
        newest_ids: set[str],
        parent: QWidget | None = None,
    ) -> None:
        """newest_ids: ids that are the most recent backup of their location."""
        super().__init__(parent)
        self.records = list(records)
        self.setWindowTitle("Delete backup" if len(records) == 1 else "Delete backups")
        self.setMinimumWidth(440)
        self.setStyleSheet(theme.indicator_css())
        lay = QVBoxLayout(self)
        starred = [r for r in records if r.starred]
        if len(records) == 1:
            text = f"Delete backup from {describe(records[0])}? This cannot be undone."
        else:
            extra = f" ({len(starred)} starred)" if starred else ""
            text = f"Delete {len(records)} backups{extra}? This cannot be undone."
        self.text_label = QLabel(text)
        self.text_label.setWordWrap(True)
        lay.addWidget(self.text_label)
        newest = [r for r in records if r.id in newest_ids]
        self.newest_label = QLabel(
            "This is your most recent backup."
            if len(records) == 1
            else "This includes your most recent backup."
        )
        theme.set_color(self.newest_label, theme.WARN)
        theme.style_font(self.newest_label, weight=QFont.Weight.DemiBold)
        self.newest_label.setVisible(bool(newest))
        lay.addWidget(self.newest_label)
        self.starred_box: QCheckBox | None = None
        if starred:
            caption = (
                STARRED_TEXT if len(records) == 1 else STARRED_TEXT_MANY.format(n=len(starred))
            )
            self.starred_box = QCheckBox(caption)
            self.starred_box.toggled.connect(self._update)
            lay.addWidget(self.starred_box)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.delete_button = buttons.addButton(
            "Delete", QDialogButtonBox.ButtonRole.DestructiveRole
        )
        self.delete_button.clicked.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self._update()

    @property
    def force_starred(self) -> bool:
        """True if the user confirmed deleting starred backups."""
        return self.starred_box is not None and self.starred_box.isChecked()

    def _update(self) -> None:
        self.delete_button.setEnabled(self.starred_box is None or self.starred_box.isChecked())
