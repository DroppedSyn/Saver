"""'Back up now' dialog (§15.3): label, notes, keep forever, file preview."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from saver.core.engine import LABEL_MAX, LocationStatus
from uikit import theme
from uikit.formatting import human_size
from uikit.widgets import SectionTitle


class BackupDialog(QDialog):
    def __init__(self, game_name: str, loc: LocationStatus, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Back up {game_name}")
        self.setMinimumWidth(520)
        self.setStyleSheet(theme.indicator_css())
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.label_edit = QLineEdit()
        self.label_edit.setMaxLength(LABEL_MAX)
        self.label_edit.setPlaceholderText("Optional, e.g. 'Before first drive to Peräjärvi'")
        form.addRow("Label", self.label_edit)
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText("Optional notes")
        self.notes_edit.setFixedHeight(80)
        form.addRow("Notes", self.notes_edit)
        lay.addLayout(form)
        self.star_box = QCheckBox("★ Keep forever")
        self.star_box.setToolTip("Starred backups are never deleted automatically.")
        lay.addWidget(self.star_box)

        self.running_label = QLabel(
            f"⚠ {game_name} is running. The save may be mid-write; "
            "consider saving and quitting first."
        )
        self.running_label.setWordWrap(True)
        theme.set_color(self.running_label, theme.WARN)
        self.running_label.setVisible(loc.game_running)
        lay.addWidget(self.running_label)

        n = len(loc.files)
        caption = SectionTitle(f"{n} file{'s' if n != 1 else ''} to back up")
        caption.setToolTip(str(loc.path))
        lay.addWidget(caption)
        self.files = QTreeWidget()
        self.files.setHeaderLabels(["Path", "Size", "Role"])
        self.files.setRootIsDecorated(False)
        self.files.setAlternatingRowColors(True)
        theme.apply_soft_selection(self.files)
        for f in loc.files:
            try:
                size = human_size(f.abs.stat().st_size)
            except OSError:
                size = "?"
            item = QTreeWidgetItem([f.rel, size, f.spec.role])
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.files.addTopLevelItem(item)
        self.files.resizeColumnToContents(0)
        lay.addWidget(self.files)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText("Back up")
        ok.setObjectName("primaryAction")
        ok.setStyleSheet(theme.primary_button_css("QPushButton#primaryAction"))
        ok.setEnabled(bool(loc.files) and not loc.missing_required)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.ok_button = ok

    def values(self) -> tuple[str, str, bool]:
        """(label, notes, keep_forever)."""
        return self.label_edit.text(), self.notes_edit.toPlainText(), self.star_box.isChecked()
