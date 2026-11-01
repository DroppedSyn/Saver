"""Left pane: one row per (module, location), or a 'not found' row (§15.2)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QAbstractListModel, QModelIndex, QPersistentModelIndex, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap

from uikit import theme
from uikit.widgets import TwoLineDelegate

FOUND, NOT_FOUND, ERROR = "found", "not_found", "error"
_COLORS = {FOUND: "#27ae60", NOT_FOUND: "#95a5a6", ERROR: "#da4453"}
KEY_ROLE = Qt.ItemDataRole.UserRole + 1
STATUS_ROLE = Qt.ItemDataRole.UserRole + 2
SUBTITLE_ROLE = Qt.ItemDataRole.UserRole + 3
DOT_COLOR_ROLE = Qt.ItemDataRole.UserRole + 4
SUBTITLE_COLOR_ROLE = Qt.ItemDataRole.UserRole + 5


@dataclass(slots=True)
class GameRow:
    module_id: str
    location_id: str | None
    display_name: str
    location_name: str
    status: str
    backup_count: int
    path: Path | None = None
    error: str = ""

    @property
    def key(self) -> str:
        """Stable key 'module_id/location_id' used for selection persistence."""
        return f"{self.module_id}/{self.location_id or ''}"


def _dot(color: str) -> QIcon:
    pm = QPixmap(12, 12)
    pm.fill(QColor(0, 0, 0, 0))
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setBrush(QColor(color))
    p.setPen(Qt.PenStyle.NoPen)
    p.drawEllipse(1, 1, 10, 10)
    p.end()
    return QIcon(pm)


def subtitle(r: GameRow) -> str:
    """Second line under the game name."""
    if r.status == ERROR:
        return "Module error"
    if r.status == NOT_FOUND:
        return "Save folder not found"
    if r.backup_count == 0:
        return "No backups yet"
    return f"{r.backup_count} backup{'s' if r.backup_count != 1 else ''}"


def make_game_delegate(parent: object = None) -> TwoLineDelegate:
    """The kit's two-line delegate wired to this model's roles."""
    return TwoLineDelegate(
        parent,
        subtitle_role=SUBTITLE_ROLE,
        dot_color_role=DOT_COLOR_ROLE,
        subtitle_color_role=SUBTITLE_COLOR_ROLE,
    )


class GameListModel(QAbstractListModel):
    def __init__(self) -> None:
        super().__init__()
        self.rows: list[GameRow] = []
        self._icons: dict[str, QIcon] = {}

    def set_rows(self, rows: list[GameRow]) -> None:
        """Replace all rows."""
        self.beginResetModel()
        self.rows = list(rows)
        self.endResetModel()

    def rowCount(self, parent: QModelIndex | QPersistentModelIndex = QModelIndex()) -> int:  # noqa: B008
        return 0 if parent.isValid() else len(self.rows)

    def row_for_key(self, key: str) -> int:
        """Row index for a key, or -1."""
        return next((i for i, r in enumerate(self.rows) if r.key == key), -1)

    def data(self, index: QModelIndex | QPersistentModelIndex, role: int = 0) -> Any:
        if not index.isValid():
            return None
        r = self.rows[index.row()]
        if role == Qt.ItemDataRole.DisplayRole:
            return r.display_name
        if role == SUBTITLE_ROLE:
            return subtitle(r)
        if role == DOT_COLOR_ROLE:
            return QColor(_COLORS[r.status])
        if role == SUBTITLE_COLOR_ROLE:
            return {NOT_FOUND: theme.WARN, ERROR: theme.DANGER}.get(r.status)
        if role == Qt.ItemDataRole.DecorationRole:
            if r.status not in self._icons:
                self._icons[r.status] = _dot(_COLORS[r.status])
            return self._icons[r.status]
        if role == Qt.ItemDataRole.ToolTipRole:
            if r.status == FOUND:
                return f"{r.location_name}\n{r.path}\n{r.backup_count} backup(s)"
            if r.status == ERROR:
                return f"Module error: {r.error}"
            return (
                f"{r.display_name}'s save folder was not found.\n"
                "Set a save-folder override in Settings → Steam."
            )
        if role == KEY_ROLE:
            return r.key
        if role == STATUS_ROLE:
            return r.status
        return None
