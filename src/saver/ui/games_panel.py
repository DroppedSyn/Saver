"""Left pane: the list of games (one row per save location)."""

from PySide6.QtCore import QModelIndex, Signal
from PySide6.QtWidgets import QAbstractItemView, QFrame, QListView, QVBoxLayout, QWidget

from saver.core.engine import SaverService
from saver.core.errors import SaverError
from saver.ui.game_list import ERROR, FOUND, NOT_FOUND, GameListModel, GameRow, make_game_delegate
from uikit import theme
from uikit.widgets import SectionTitle


def build_rows(service: SaverService) -> list[GameRow]:
    """One row per (module, location), or one not-found/error row per module."""
    rows: list[GameRow] = []
    for m in service.modules():
        try:
            locs = service.locations(m.id)
        except SaverError as e:
            locs = []
            service.module_runtime_errors[m.id] = e.message
        for loc in locs:
            status = FOUND if loc.exists else NOT_FOUND
            rows.append(
                GameRow(
                    m.id,
                    loc.location_id,
                    m.display_name,
                    loc.display_name,
                    status,
                    loc.backup_count,
                    loc.path,
                )
            )
        if not locs:
            err = service.module_runtime_errors.get(m.id, "")
            rows.append(
                GameRow(m.id, None, m.display_name, "", ERROR if err else NOT_FOUND, 0, error=err)
            )
    return rows


class GamesPanel(QWidget):
    """Emits current_changed(GameRow | None) and activated(GameRow) (double-click)."""

    current_changed = Signal(object)
    activated = Signal(object)

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 12, 0, 10)
        lay.setSpacing(6)
        lay.addWidget(SectionTitle("Games"))
        self.model = GameListModel()
        v = self.view = QListView()
        v.setModel(self.model)
        v.setItemDelegate(make_game_delegate(v))
        theme.apply_soft_selection(v)
        v.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        v.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        v.setSpacing(1)
        v.setFrameShape(QFrame.Shape.NoFrame)
        lay.addWidget(v)
        v.selectionModel().currentChanged.connect(self._on_current)
        v.doubleClicked.connect(lambda idx: self.activated.emit(self.model.rows[idx.row()]))

    def set_rows(self, rows: list[GameRow], keep_key: str | None) -> None:
        """Replace rows; select keep_key, else the first found game, else the first row."""
        self.model.set_rows(rows)
        row = self.model.row_for_key(keep_key) if keep_key else -1
        if row < 0 and rows:
            row = next((i for i, r in enumerate(rows) if r.status == FOUND), 0)
        if row >= 0:
            self.view.setCurrentIndex(self.model.index(row))
        else:
            self.current_changed.emit(None)

    def update_counts(self, service: SaverService) -> None:
        """Refresh the backup counts shown under each game."""
        for i, row in enumerate(self.model.rows):
            if row.location_id is not None:
                row.backup_count = len(service.backups(row.module_id, row.location_id))
                idx = self.model.index(i)
                self.model.dataChanged.emit(idx, idx)

    def _on_current(self, current: QModelIndex, _previous: QModelIndex) -> None:
        self.current_changed.emit(self.model.rows[current.row()] if current.isValid() else None)
