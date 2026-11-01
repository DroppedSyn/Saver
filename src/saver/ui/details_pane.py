"""Details of the selected backup, with label/notes editing (§15.2)."""

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QFont, QFontDatabase
from PySide6.QtWidgets import (
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QStackedWidget,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from saver.core.engine import LABEL_MAX
from saver.core.models import BackupKind, BackupRecord
from uikit import theme
from uikit.formatting import human_size, local_time
from uikit.widgets import SectionTitle

EMPTY_TEXT = "Select a backup to see its details."


def _column(title: str, body: QWidget) -> QWidget:
    w = QWidget()
    lay = QVBoxLayout(w)
    lay.setContentsMargins(0, 0, 0, 0)
    lay.setSpacing(6)
    lay.addWidget(SectionTitle(title))
    lay.addWidget(body, 1)
    return w


class DetailsPane(QWidget):
    """Shows one backup. Emits edited(backup_id, label, notes) when the user finishes editing."""

    edited = Signal(str, str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._record: BackupRecord | None = None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 8, 0, 0)
        self.stack = QStackedWidget()
        outer.addWidget(self.stack)

        self.empty = QLabel(EMPTY_TEXT)
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        theme.set_color(self.empty, theme.faint())
        self.stack.addWidget(self.empty)

        content = QWidget()
        row = QHBoxLayout(content)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(18)

        info = QWidget()
        form = QFormLayout(info)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(14)
        form.setVerticalSpacing(5)
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignTop)
        self.fields: dict[str, QLabel] = {}
        for key, caption in (
            ("created", "Created"),
            ("saved", "Game saved"),
            ("kind", "Type"),
            ("size", "Size"),
            ("meta", "Game"),
            ("host", "Computer"),
            ("id", "ID"),
        ):
            cap = QLabel(caption)
            theme.set_color(cap, theme.muted())
            val = QLabel()
            val.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            val.setWordWrap(True)
            form.addRow(cap, val)
            self.fields[key] = val
        mono = QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont)
        mono.setPointSizeF(max(6.0, self.font().pointSizeF() * 0.9))
        self.fields["id"].setFont(mono)
        theme.set_color(self.fields["id"], theme.muted())
        theme.set_color(self.fields["host"], theme.muted())
        row.addWidget(_column("Backup", info), 4)

        self.files = QTreeWidget()
        self.files.setHeaderLabels(["File", "Size", "Role"])
        self.files.setRootIsDecorated(False)
        self.files.setUniformRowHeights(True)
        self.files.setAlternatingRowColors(True)
        theme.apply_soft_selection(self.files)
        row.addWidget(_column("Files", self.files), 3)

        edit = QWidget()
        el = QVBoxLayout(edit)
        el.setContentsMargins(0, 0, 0, 0)
        self.label_edit = QLineEdit()
        self.label_edit.setMaxLength(LABEL_MAX)
        self.label_edit.setPlaceholderText("Add a label…")
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText("Notes (saved when you click away)")
        el.addWidget(self.label_edit)
        el.addWidget(self.notes_edit, 1)
        row.addWidget(_column("Label & notes", edit), 3)
        self.stack.addWidget(content)
        self.content = content

        self.label_edit.editingFinished.connect(self._emit_edit)
        self.notes_edit.installEventFilter(self)
        self.set_record(None)

    def eventFilter(self, obj: QObject, event: QEvent) -> bool:
        if obj is self.notes_edit and event.type() == QEvent.Type.FocusOut:
            self._emit_edit()
        return super().eventFilter(obj, event)

    def _emit_edit(self) -> None:
        r = self._record
        if r is None:
            return
        label = self.label_edit.text()
        notes = self.notes_edit.toPlainText()
        if label.strip() != r.label or notes != r.notes:
            self.edited.emit(r.id, label, notes)

    @property
    def record(self) -> BackupRecord | None:
        """The backup shown."""
        return self._record

    def set_record(self, r: BackupRecord | None, missing: bool = False) -> None:
        """Show a backup (or the empty state)."""
        self._record = r
        self.label_edit.setEnabled(r is not None)
        self.notes_edit.setEnabled(r is not None)
        self.files.clear()
        if r is None:
            self.stack.setCurrentWidget(self.empty)
            for lab in self.fields.values():
                lab.setText("")
            self.label_edit.setText("")
            self.notes_edit.setPlainText("")
            return
        self.stack.setCurrentWidget(self.content)
        f = self.fields
        f["id"].setText(r.id)
        f["created"].setText(local_time(r.created_at))
        f["saved"].setText(local_time(r.source_newest_mtime))
        kind = {
            BackupKind.PRE_RESTORE: "Automatic, made before a restore",
            BackupKind.PRE_TWEAK: "Automatic, made before a save tweak",
        }.get(r.kind, "Manual")
        if r.starred:
            kind += "  ·  ★ kept forever"
        f["kind"].setText(kind)
        size = f"{human_size(r.archive_size)} compressed, {human_size(r.total_size)} original"
        f["size"].setText(size + ("\n⚠ Archive file is missing" if missing else ""))
        meta = [
            f"{m.get('label', k)}: {m.get('display', m.get('value'))}"
            for k, m in r.game_meta.items()
        ]
        meta += [f"⚠ {e}" for e in r.meta_errors]
        f["meta"].setText("\n".join(meta) or "—")
        f["host"].setText(f"{r.host} · Saver {r.app_version}")
        for fe in r.files:
            item = QTreeWidgetItem([fe.path, human_size(fe.size), fe.role])
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            for col in (1, 2):
                item.setForeground(col, theme.muted())
            if fe.restore_default:
                bold = QFont(item.font(0))
                bold.setWeight(QFont.Weight.DemiBold)
                item.setFont(0, bold)
            item.setToolTip(
                0, "Restored by default" if fe.restore_default else "Not restored by default"
            )
            self.files.addTopLevelItem(item)
        self.files.resizeColumnToContents(0)
        self.files.resizeColumnToContents(1)
        if self.label_edit.text() != r.label:
            self.label_edit.setText(r.label)
        if self.notes_edit.toPlainText() != r.notes:
            self.notes_edit.setPlainText(r.notes)
