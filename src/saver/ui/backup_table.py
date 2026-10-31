"""Backup table: model, filter proxy (All / Starred / Marked + label search) (§15.2)."""

from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
)
from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication

from saver.core.models import BackupKind, BackupRecord
from saver.ui.formatting import human_size, local_time, size_pair

COLS = ["★", "Created", "Label", "Kind", "Size", "Money", "Days", "Retention"]
C_STAR, C_CREATED, C_LABEL, C_KIND, C_SIZE, C_MONEY, C_DAYS, C_RET = range(len(COLS))
SORT_ROLE = Qt.ItemDataRole.UserRole + 10
ID_ROLE = Qt.ItemDataRole.UserRole + 11
FILTER_ALL, FILTER_STARRED, FILTER_MARKED = "all", "starred", "marked"


def _meta_value(r: BackupRecord, key: str) -> tuple[str, Any]:
    m = r.game_meta.get(key)
    if not isinstance(m, dict):
        return "", None
    return str(m.get("display", m.get("value", ""))), m.get("value")


def retention_text(r: BackupRecord) -> str:
    """'Kept forever', 'Deletes 30 Dec 2026' or ''."""
    if r.starred:
        return "Kept forever"
    if r.is_marked and r.retention.delete_after:
        return "Deletes " + local_time(r.retention.delete_after)[:11]
    return ""


class BackupTableModel(QAbstractTableModel):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[BackupRecord] = []
        self.missing: set[str] = set()

    def set_records(self, records: list[BackupRecord], missing: set[str] | None = None) -> None:
        """Replace all rows."""
        self.beginResetModel()
        self.records = list(records)
        self.missing = set(missing or ())
        self.endResetModel()

    def record(self, row: int) -> BackupRecord:
        """Record at a source row."""
        return self.records[row]

    def row_of(self, backup_id: str) -> int:
        """Source row of a backup id, or -1."""
        return next((i for i, r in enumerate(self.records) if r.id == backup_id), -1)

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.records)

    def columnCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(COLS)

    def headerData(self, section: int, orientation: Qt.Orientation, role: int = 0) -> Any:
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.DisplayRole:
            return COLS[section]
        if orientation == Qt.Orientation.Horizontal and role == Qt.ItemDataRole.ToolTipRole:
            return "Click ☆ to keep a backup forever" if section == C_STAR else None
        return None

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = 0) -> Any:
        if not index.isValid():
            return None
        r = self.records[index.row()]
        c = index.column()
        missing = r.id in self.missing
        if role == ID_ROLE:
            return r.id
        if role == Qt.ItemDataRole.DisplayRole:
            if c == C_STAR:
                return "★" if r.starred else "☆"
            if c == C_CREATED:
                return local_time(r.created_at)
            if c == C_LABEL:
                return r.label
            if c == C_KIND:
                return "Pre-restore" if r.kind == BackupKind.PRE_RESTORE else "Manual"
            if c == C_SIZE:
                return size_pair(r.archive_size, r.total_size)
            if c == C_MONEY:
                return _meta_value(r, "money")[0]
            if c == C_DAYS:
                return _meta_value(r, "days_passed")[0]
            if c == C_RET:
                return retention_text(r)
        if role == SORT_ROLE:
            return {
                C_STAR: int(r.starred),
                C_CREATED: (r.created_at, r.id),
                C_LABEL: r.label.lower(),
                C_KIND: str(r.kind),
                C_SIZE: r.archive_size,
                C_MONEY: _meta_value(r, "money")[1] or 0,
                C_DAYS: _meta_value(r, "days_passed")[1] or 0,
                C_RET: (r.retention.delete_after or "~") if not r.starred else "~~",
            }[c]
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if c in (C_SIZE, C_MONEY, C_DAYS):
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if c == C_STAR:
                return int(Qt.AlignmentFlag.AlignCenter)
        if role == Qt.ItemDataRole.ForegroundRole:
            if missing:
                return QApplication.palette().color(
                    QPalette.ColorGroup.Disabled, QPalette.ColorRole.Text
                )
            if c == C_RET and r.is_marked and not r.starred:
                return QColor("#da4453")
            if c == C_STAR and r.starred:
                return QColor("#f67400")
        if role == Qt.ItemDataRole.ToolTipRole:
            if missing:
                return "The archive file for this backup is missing (it can only be deleted)."
            if c == C_STAR:
                return "Kept forever (click to unstar)" if r.starred else "Click to keep forever"
            if c == C_SIZE:
                return f"Archive {human_size(r.archive_size)}, original {human_size(r.total_size)}"
            if c == C_RET and r.is_marked:
                when = local_time(r.retention.delete_after)
                return f"Beyond the newest backups; deleted automatically on {when}"
            if c == C_LABEL and r.notes:
                return r.notes[:500]
        return None


class BackupFilterProxy(QSortFilterProxyModel):
    def __init__(self) -> None:
        super().__init__()
        self.mode = FILTER_ALL
        self.text = ""
        self.setSortRole(SORT_ROLE)

    def set_mode(self, mode: str) -> None:
        """All / starred / marked."""
        self.beginFilterChange()
        self.mode = mode
        self.endFilterChange()

    def set_text(self, text: str) -> None:
        """Case-insensitive label/notes substring."""
        self.beginFilterChange()
        self.text = text.strip().lower()
        self.endFilterChange()

    def filterAcceptsRow(self, row: int, parent: QModelIndex | QPersistentModelIndex) -> bool:
        model = self.sourceModel()
        assert isinstance(model, BackupTableModel)
        r = model.record(row)
        if self.mode == FILTER_STARRED and not r.starred:
            return False
        if self.mode == FILTER_MARKED and not (r.is_marked and not r.starred):
            return False
        return not self.text or self.text in r.label.lower() or self.text in r.notes.lower()

    def lessThan(
        self, left: QModelIndex | QPersistentModelIndex, right: QModelIndex | QPersistentModelIndex
    ) -> bool:
        return left.data(SORT_ROLE) < right.data(SORT_ROLE)
