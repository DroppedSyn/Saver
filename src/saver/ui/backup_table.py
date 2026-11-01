"""Backup table: model, filter proxy (All / Starred / Marked + label search) (§15.2)."""

from typing import Any

from PySide6.QtCore import (
    QAbstractTableModel,
    QModelIndex,
    QPersistentModelIndex,
    QSortFilterProxyModel,
    Qt,
)
from PySide6.QtGui import QFont

from saver.core.models import BackupKind, BackupRecord
from uikit import theme
from uikit.formatting import human_size, local_date, local_time

COLS = ["★", "Created", "Label", "Type", "Size", "Money", "Days", "Retention", "Backups left"]
C_STAR, C_CREATED, C_LABEL, C_KIND, C_SIZE, C_MONEY, C_DAYS, C_RET, C_LEFT = range(len(COLS))
SORT_ROLE = Qt.ItemDataRole.UserRole + 10
ID_ROLE = Qt.ItemDataRole.UserRole + 11
FILTER_ALL, FILTER_STARRED, FILTER_MARKED = "all", "starred", "marked"
CURRENT_MARK = "● Current"
KIND_MANUAL = "Manual"
KIND_PRE = "Before restore"
KIND_PRE_TWEAK = "Before tweak"
CURRENT_TOOLTIP = (
    "This backup's save files are identical to the save on disk right now "
    "(settings and trophies aren't compared)."
)


def _meta_value(r: BackupRecord, key: str) -> tuple[str, Any]:
    m = r.game_meta.get(key)
    if not isinstance(m, dict):
        return "", None
    return str(m.get("display", m.get("value", ""))), m.get("value")


def retention_text(r: BackupRecord) -> str:
    """'Kept forever', 'Deletes 30 Dec 2026' or 'Safe'."""
    if r.starred:
        return "Kept forever"
    if r.is_marked and r.retention.delete_after:
        return "Deletes " + local_date(r.retention.delete_after)
    return "Safe"


def backups_left(records: list[BackupRecord], keep: int) -> dict[str, int]:
    """For each unstarred, unmarked backup: new backups until it is marked (per location)."""
    groups: dict[tuple[str, str], list[BackupRecord]] = {}
    for r in records:
        if not r.starred:
            groups.setdefault((r.module_id, r.location_id), []).append(r)
    left: dict[str, int] = {}
    for pool in groups.values():
        pool.sort(key=lambda r: (r.created_at, r.id), reverse=True)
        for idx, r in enumerate(pool):
            if not r.is_marked and idx < keep:
                left[r.id] = keep - idx
    return left


class BackupTableModel(QAbstractTableModel):
    def __init__(self) -> None:
        super().__init__()
        self.records: list[BackupRecord] = []
        self.missing: set[str] = set()
        self.keep = 10
        self.grace_days = 60
        self.left: dict[str, int] = {}
        self.current_id: str | None = None

    def set_records(
        self,
        records: list[BackupRecord],
        missing: set[str] | None = None,
        keep: int = 10,
        grace_days: int = 60,
        current_id: str | None = None,
    ) -> None:
        """Replace all rows. keep/grace_days are the retention settings (Backups left column)."""
        self.beginResetModel()
        self.records = list(records)
        self.missing = set(missing or ())
        self.keep = keep
        self.grace_days = grace_days
        self.current_id = current_id
        self.left = backups_left(self.records, keep)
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
            if section == C_STAR:
                return "Click ☆ to keep a backup forever"
            if section == C_LEFT:
                return (
                    f"How many more backups until this one is marked for deletion "
                    f"(Saver keeps the newest {self.keep} unstarred backups per game)"
                )
            return None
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
                if r.id == self.current_id:
                    return f"{CURRENT_MARK}  {r.label}" if r.label else CURRENT_MARK
                return r.label
            if c == C_KIND:
                return {
                    BackupKind.PRE_RESTORE: KIND_PRE,
                    BackupKind.PRE_TWEAK: KIND_PRE_TWEAK,
                }.get(r.kind, KIND_MANUAL)
            if c == C_SIZE:
                return human_size(r.archive_size)
            if c == C_MONEY:
                return _meta_value(r, "money")[0]
            if c == C_DAYS:
                return _meta_value(r, "days_passed")[0]
            if c == C_RET:
                return retention_text(r)
            if c == C_LEFT:
                return str(self.left[r.id]) if r.id in self.left else ""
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
                C_LEFT: self.left.get(r.id, 10**9 if r.starred else -1),
            }[c]
        if role == Qt.ItemDataRole.TextAlignmentRole:
            if c in (C_SIZE, C_MONEY, C_DAYS, C_LEFT):
                return int(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            if c == C_STAR:
                return int(Qt.AlignmentFlag.AlignCenter)
        if role == Qt.ItemDataRole.ForegroundRole:
            if missing:
                return theme.faint()
            if c == C_RET:
                if r.starred:
                    return theme.accent()
                return theme.DANGER if r.is_marked else theme.muted()
            if c == C_STAR:
                return theme.STAR if r.starred else theme.faint()
            if c in (C_KIND, C_SIZE, C_DAYS, C_LEFT):
                return theme.muted()
        if role == Qt.ItemDataRole.BackgroundRole and r.id == self.current_id:
            return theme.tint(theme.accent(), 26)
        if role == Qt.ItemDataRole.FontRole and r.id == self.current_id:
            font = QFont()
            font.setBold(True)
            return font
        if role == Qt.ItemDataRole.ToolTipRole:
            if c == C_LABEL and r.id == self.current_id:
                return CURRENT_TOOLTIP + (f"\n\n{r.notes[:500]}" if r.notes else "")
            if missing:
                return "The archive file for this backup is missing (it can only be deleted)."
            if c == C_STAR:
                return "Kept forever (click to unstar)" if r.starred else "Click to keep forever"
            if c == C_SIZE:
                return (
                    f"Compressed {human_size(r.archive_size)} · original "
                    f"{human_size(r.total_size)} in {r.file_count} files"
                )
            if c == C_KIND and r.kind == BackupKind.PRE_RESTORE:
                return "Made automatically just before a restore overwrote the save"
            if c == C_KIND and r.kind == BackupKind.PRE_TWEAK:
                return "Made automatically just before a save tweak changed the save"
            if c == C_RET and r.is_marked:
                when = local_time(r.retention.delete_after)
                return f"Beyond the newest backups; deleted automatically on {when}"
            if c in (C_RET, C_LEFT) and r.id in self.left:
                n = self.left[r.id]
                return (
                    f"Becomes marked for deletion after {n} more backup(s) of this game "
                    f"(manual or automatic pre-restore), then is deleted {self.grace_days} days "
                    "later. "
                    "Star it to keep it forever."
                )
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
