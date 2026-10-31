"""Left pane: one row per (module, location), or a 'not found' row (§15.2)."""

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PySide6.QtCore import QAbstractListModel, QModelIndex, QPersistentModelIndex, QSize, Qt
from PySide6.QtGui import QColor, QFont, QFontMetrics, QIcon, QPainter, QPalette, QPixmap
from PySide6.QtWidgets import QApplication, QStyle, QStyledItemDelegate, QStyleOptionViewItem

from saver.ui import theme

FOUND, NOT_FOUND, ERROR = "found", "not_found", "error"
_COLORS = {FOUND: "#27ae60", NOT_FOUND: "#95a5a6", ERROR: "#da4453"}
KEY_ROLE = Qt.ItemDataRole.UserRole + 1
STATUS_ROLE = Qt.ItemDataRole.UserRole + 2
SUBTITLE_ROLE = Qt.ItemDataRole.UserRole + 3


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


class GameDelegate(QStyledItemDelegate):
    """Two-line rows: status dot, bold game name, muted subtitle."""

    PAD = 8

    def sizeHint(
        self, option: QStyleOptionViewItem, index: QModelIndex | QPersistentModelIndex
    ) -> QSize:
        fm = option.fontMetrics
        return QSize(option.rect.width(), fm.height() * 2 + self.PAD * 2 + 2)

    def paint(
        self,
        painter: QPainter,
        option: QStyleOptionViewItem,
        index: QModelIndex | QPersistentModelIndex,
    ) -> None:
        opt = QStyleOptionViewItem(option)
        self.initStyleOption(opt, index)
        style = opt.widget.style() if opt.widget else QApplication.style()
        opt.text = ""
        opt.icon = QIcon()
        style.drawPrimitive(QStyle.PrimitiveElement.PE_PanelItemViewItem, opt, painter, opt.widget)
        selected = bool(opt.state & QStyle.StateFlag.State_Selected)
        status = index.data(STATUS_ROLE)
        r = opt.rect.adjusted(self.PAD, self.PAD, -self.PAD, -self.PAD)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        dot = 9
        fm = opt.fontMetrics
        cy = r.top() + fm.height() // 2
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(_COLORS.get(status, _COLORS[NOT_FOUND])))
        painter.drawEllipse(r.left(), cy - dot // 2, dot, dot)
        x = r.left() + dot + self.PAD
        name_font = QFont(opt.font)
        name_font.setWeight(QFont.Weight.DemiBold)
        fg = opt.palette.color(
            QPalette.ColorRole.HighlightedText if selected else QPalette.ColorRole.Text
        )
        painter.setFont(name_font)
        painter.setPen(fg)
        w = r.right() - x
        painter.drawText(
            x,
            r.top(),
            w,
            fm.height(),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            QFontMetrics(name_font).elidedText(str(index.data()), Qt.TextElideMode.ElideRight, w),
        )
        sub = str(index.data(SUBTITLE_ROLE) or "")
        sub_color = QColor(fg)
        if not selected:
            sub_color = (
                theme.WARN
                if status == NOT_FOUND
                else theme.DANGER
                if status == ERROR
                else theme.muted()
            )
        else:
            sub_color.setAlpha(210)
        painter.setFont(opt.font)
        painter.setPen(sub_color)
        painter.drawText(
            x,
            r.top() + fm.height() + 2,
            w,
            fm.height(),
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter),
            fm.elidedText(sub, Qt.TextElideMode.ElideRight, w),
        )
        painter.restore()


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
