"""Details of the selected backup, with label/notes editing (§15.2)."""

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtWidgets import (
    QFormLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from saver.core.engine import LABEL_MAX
from saver.core.models import BackupKind, BackupRecord
from saver.ui.formatting import human_size, local_time, size_pair


class DetailsPane(QWidget):
    """Shows one backup. Emits edited(backup_id, label, notes) when the user finishes editing."""

    edited = Signal(str, str, str)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._record: BackupRecord | None = None
        outer = QHBoxLayout(self)
        outer.setContentsMargins(0, 4, 0, 0)

        info_box = QGroupBox("Details")
        form = QFormLayout(info_box)
        self.fields: dict[str, QLabel] = {}
        for key, caption in (
            ("id", "ID"),
            ("created", "Created"),
            ("saved", "Game saved"),
            ("kind", "Kind"),
            ("size", "Size"),
            ("host", "Host"),
            ("meta", "Game"),
        ):
            lab = QLabel()
            lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            lab.setWordWrap(True)
            form.addRow(caption, lab)
            self.fields[key] = lab
        outer.addWidget(info_box, 3)

        files_box = QGroupBox("Files")
        fl = QVBoxLayout(files_box)
        self.files = QTreeWidget()
        self.files.setHeaderLabels(["Path", "Size", "Role"])
        self.files.setRootIsDecorated(False)
        self.files.setUniformRowHeights(True)
        fl.addWidget(self.files)
        outer.addWidget(files_box, 3)

        edit_box = QGroupBox("Label and notes")
        el = QVBoxLayout(edit_box)
        self.label_edit = QLineEdit()
        self.label_edit.setMaxLength(LABEL_MAX)
        self.label_edit.setPlaceholderText("Label")
        self.notes_edit = QPlainTextEdit()
        self.notes_edit.setPlaceholderText("Notes")
        el.addWidget(self.label_edit)
        el.addWidget(self.notes_edit)
        outer.addWidget(edit_box, 3)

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
        """Show a backup (or clear)."""
        self._record = r
        enabled = r is not None
        self.label_edit.setEnabled(enabled)
        self.notes_edit.setEnabled(enabled)
        self.files.clear()
        if r is None:
            for lab in self.fields.values():
                lab.setText("")
            self.label_edit.setText("")
            self.notes_edit.setPlainText("")
            return
        f = self.fields
        f["id"].setText(r.id + ("  (archive missing)" if missing else ""))
        f["created"].setText(local_time(r.created_at))
        f["saved"].setText(local_time(r.source_newest_mtime))
        kind = "Pre-restore" if r.kind == BackupKind.PRE_RESTORE else "Manual"
        if r.pre_restore_for:
            kind += f" (before restoring {r.pre_restore_for})"
        if r.starred:
            kind += " · ★ kept forever"
        f["kind"].setText(kind)
        f["size"].setText(f"{size_pair(r.archive_size, r.total_size)} · {r.file_count} files")
        f["host"].setText(f"{r.host} · Saver {r.app_version}")
        meta = [
            f"{m.get('label', k)}: {m.get('display', m.get('value'))}"
            for k, m in r.game_meta.items()
        ]
        meta += [f"⚠ {e}" for e in r.meta_errors]
        f["meta"].setText("\n".join(meta))
        for fe in r.files:
            item = QTreeWidgetItem([fe.path, human_size(fe.size), fe.role])
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.files.addTopLevelItem(item)
        self.files.resizeColumnToContents(0)
        if self.label_edit.text() != r.label:
            self.label_edit.setText(r.label)
        if self.notes_edit.toPlainText() != r.notes:
            self.notes_edit.setPlainText(r.notes)
