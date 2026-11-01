"""The backups table: model + filter proxy + view + empty state."""

from typing import Any

from PySide6.QtCore import QItemSelectionModel, QModelIndex, QPoint, Qt, Signal
from PySide6.QtWidgets import QAbstractItemView, QHeaderView, QTableView, QVBoxLayout, QWidget

from saver.core.models import BackupRecord
from saver.ui.backup_table import C_CREATED, C_LABEL, C_STAR, BackupFilterProxy, BackupTableModel
from uikit import theme
from uikit.widgets import EmptyState

EMPTY_NO_BACKUPS = "No backups yet\nPress Back up now (Ctrl+B) to make the first one."
EMPTY_FILTERED = "No backups match this filter."


class BackupsView(QWidget):
    """Signals: star_clicked(record), activated(record), selection_changed(),
    context_menu_requested(global_pos)."""

    star_clicked = Signal(object)
    activated = Signal(object)
    selection_changed = Signal()
    context_menu_requested = Signal(QPoint)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.model = BackupTableModel()
        self.proxy = BackupFilterProxy()
        self.proxy.setSourceModel(self.model)
        t = self.table = QTableView()
        t.setModel(self.proxy)
        t.setSortingEnabled(True)
        t.sortByColumn(C_CREATED, Qt.SortOrder.DescendingOrder)
        t.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        t.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        t.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        t.setAlternatingRowColors(True)
        t.verticalHeader().setVisible(False)
        t.verticalHeader().setDefaultSectionSize(round(self.fontMetrics().height() * 2.0))
        t.setWordWrap(False)
        t.setShowGrid(False)
        theme.apply_soft_selection(t)
        hh = t.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hh.setStretchLastSection(False)
        hh.setSectionResizeMode(C_LABEL, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(C_STAR, QHeaderView.ResizeMode.ResizeToContents)
        t.clicked.connect(self._on_clicked)
        t.doubleClicked.connect(self._on_double_clicked)
        t.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        t.customContextMenuRequested.connect(self._on_menu)
        t.selectionModel().selectionChanged.connect(lambda *_: self.selection_changed.emit())
        lay.addWidget(t)
        self.empty = EmptyState(t)
        self.columns_sized = False
        self._has_location = False
        for sig in (
            self.proxy.modelReset,
            self.proxy.layoutChanged,
            self.proxy.rowsInserted,
            self.proxy.rowsRemoved,
        ):
            sig.connect(self._update_empty)

    # ---- data --------------------------------------------------------------------------------

    def set_records(
        self,
        records: list[BackupRecord],
        *,
        missing: set[str],
        keep: int,
        grace_days: int,
        current_id: str | None,
        has_location: bool,
    ) -> None:
        """Replace the rows, keeping the selection when possible."""
        self._has_location = has_location
        self.model.set_records(records, missing, keep, grace_days, current_id)
        if records and not self.columns_sized:
            self.columns_sized = True
            for col in range(self.model.columnCount()):
                if col != C_LABEL:
                    self.table.resizeColumnToContents(col)
        self._update_empty()

    def refresh_row(self, backup_id: str) -> None:
        """Repaint one record's row after an in-place edit."""
        src = self.model.row_of(backup_id)
        if src >= 0:
            last = self.model.columnCount() - 1
            self.model.dataChanged.emit(self.model.index(src, 0), self.model.index(src, last))

    def set_mode(self, mode: str) -> None:
        """All / starred / marked."""
        self.proxy.set_mode(mode)

    def set_text(self, text: str) -> None:
        """Label/notes search."""
        self.proxy.set_text(text)

    def is_missing(self, record: BackupRecord) -> bool:
        """True if the record's archive is missing."""
        return record.id in self.model.missing

    # ---- selection ---------------------------------------------------------------------------

    def selected_records(self) -> list[BackupRecord]:
        """Selected backups (in view order)."""
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        return [
            self.model.record(self.proxy.mapToSource(self.proxy.index(r, 0)).row()) for r in rows
        ]

    def select(self, backup_id: str) -> None:
        """Select a backup by id, if visible."""
        src = self.model.row_of(backup_id)
        if src < 0:
            return
        idx = self.proxy.mapFromSource(self.model.index(src, 0))
        if not idx.isValid():
            return
        self.table.selectionModel().setCurrentIndex(
            idx,
            QItemSelectionModel.SelectionFlag.ClearAndSelect
            | QItemSelectionModel.SelectionFlag.Rows,
        )
        self.table.scrollTo(idx)

    def has_selection(self) -> bool:
        """True if any row is selected."""
        return self.table.selectionModel().hasSelection()

    # ---- internals ---------------------------------------------------------------------------

    def _record_at(self, index: QModelIndex) -> BackupRecord:
        return self.model.record(self.proxy.mapToSource(index).row())

    def _on_clicked(self, index: QModelIndex) -> None:
        if index.column() == C_STAR:
            self.star_clicked.emit(self._record_at(index))

    def _on_double_clicked(self, index: QModelIndex) -> None:
        if index.column() != C_STAR:
            self.activated.emit(self._record_at(index))

    def _on_menu(self, pos: QPoint) -> None:
        idx = self.table.indexAt(pos)
        if not idx.isValid():
            return
        if not self.table.selectionModel().isRowSelected(idx.row(), QModelIndex()):
            self.table.selectRow(idx.row())
        self.context_menu_requested.emit(self.table.viewport().mapToGlobal(pos))

    def _update_empty(self, *_: Any) -> None:
        if self.proxy.rowCount() > 0:
            self.empty.set_message(None)
        elif self.model.rowCount() > 0:
            self.empty.set_message(EMPTY_FILTERED)
        else:
            self.empty.set_message(EMPTY_NO_BACKUPS if self._has_location else "No backups")
