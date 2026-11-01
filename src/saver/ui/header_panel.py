"""The selected game's header: title, location, path, stats, current-save line, warnings."""

import html

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSizePolicy,
    QStyle,
    QVBoxLayout,
    QWidget,
)

from saver.core.engine import LocationStatus
from saver.core.models import BackupRecord
from saver.ui.backup_table import CURRENT_TOOLTIP
from uikit import theme
from uikit.formatting import human_size, local_time, short_time
from uikit.icons import theme_icon

NOT_BACKED_UP = "○ Current save isn't backed up yet"
NOT_FOUND_HINT = "Double-click the game, or set a save-folder override in Settings → Steam."


class HeaderPanel(QWidget):
    """Emits open_folder_requested / tweaks_requested when those buttons are clicked."""

    open_folder_requested = Signal()
    tweaks_requested = Signal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(4)
        row = QHBoxLayout()
        self.title = QLabel()
        theme.style_font(self.title, scale=1.6, weight=QFont.Weight.Bold)
        row.addWidget(self.title)
        self.sub = QLabel()
        self.sub.setWordWrap(True)
        self.sub.setMinimumWidth(40)
        self.sub.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        theme.make_muted(self.sub)
        row.addWidget(self.sub, 1, Qt.AlignmentFlag.AlignBottom)
        lay.addLayout(row)
        path_row = QHBoxLayout()
        self.path = QLabel()
        self.path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.path.setWordWrap(True)
        theme.style_font(self.path, scale=0.92)
        theme.set_color(self.path, theme.faint())
        path_row.addWidget(self.path, 1)
        self.open_folder = QPushButton(
            theme_icon("folder-open", QStyle.StandardPixmap.SP_DirOpenIcon, self), "Open folder"
        )
        self.open_folder.clicked.connect(self.open_folder_requested)
        path_row.addWidget(self.open_folder)
        self.tweaks = QPushButton(
            theme_icon(
                "document-properties", QStyle.StandardPixmap.SP_FileDialogDetailedView, self
            ),
            "Save tweaks…",
        )
        self.tweaks.setToolTip("Change the current save, e.g. repair a broken part (Ctrl+T)")
        self.tweaks.clicked.connect(lambda _checked=False: self.tweaks_requested.emit())
        self.tweaks.setVisible(False)
        path_row.addWidget(self.tweaks)
        lay.addLayout(path_row)
        self.stats = QLabel()
        lay.addWidget(self.stats)
        self.current = QLabel()
        self.current.setTextFormat(Qt.TextFormat.RichText)
        lay.addWidget(self.current)
        self.warn = QLabel()
        self.warn.setWordWrap(True)
        theme.set_color(self.warn, theme.WARN)
        lay.addWidget(self.warn)

    def show_nothing(self) -> None:
        """No module loaded."""
        self.title.setText("No game modules loaded")
        for w in (self.sub, self.path, self.stats, self.warn, self.current):
            w.setText("")
        self.current.setVisible(False)
        self.open_folder.setEnabled(False)
        self.tweaks.setVisible(False)

    def set_tweaks(self, available: bool, enabled: bool) -> None:
        """Show the 'Save tweaks…' button if the game's module has tweaks."""
        self.tweaks.setVisible(available)
        self.tweaks.setEnabled(enabled)

    def show_not_found(self, game: str, error: str = "") -> None:
        """The module found no save location."""
        self.title.setText(game)
        self.sub.setText("save folder not found")
        self.path.setText(error or NOT_FOUND_HINT)
        self.stats.setText("")
        self.warn.setText("")
        self.warn.setVisible(False)
        self.current.setVisible(False)
        self.open_folder.setEnabled(False)

    def show_location(self, game: str, loc: LocationStatus) -> None:
        """A found location (which may not exist on disk yet)."""
        self.title.setText(game)
        self.sub.setText(loc.display_name)
        self.path.setText(str(loc.path))
        self.open_folder.setEnabled(loc.exists)
        if loc.exists:
            n = len(loc.files)
            stats = f"{n} file{'s' if n != 1 else ''} · {human_size(loc.total_size)}"
            if loc.newest_mtime:
                stats += f" · game last saved {short_time(loc.newest_mtime)}"
            self.stats.setText(stats)
        else:
            self.stats.setText("The save folder doesn't exist yet.")
        warns = [f"⚠  {w}" for w in loc.warnings]
        warns += [f"⚠  Required file missing: {m}" for m in loc.missing_required]
        if loc.game_running:
            warns.insert(0, f"⚠  {game} is running")
        self.warn.setText("\n".join(warns))
        self.warn.setVisible(bool(warns))

    def set_current(self, record: BackupRecord | None, applicable: bool) -> None:
        """The 'current save matches…' line. applicable=False hides it (no readable save)."""
        if not applicable:
            self.current.setText("")
            self.current.setVisible(False)
            return
        self.current.setVisible(True)
        if record is None:
            warn, mute = theme.hex_(theme.WARN), theme.hex_(theme.muted())
            self.current.setText(
                f'<span style="color:{warn}">{NOT_BACKED_UP}</span>'
                f'<span style="color:{mute}"> · press Back up now (Ctrl+B)</span>'
            )
            self.current.setToolTip("No backup has the same save files as the save on disk.")
        else:
            label = f" ({html.escape(record.label)})" if record.label else ""
            what = local_time(record.created_at) + label
            self.current.setText(
                f'<span style="color:{theme.hex_(theme.accent())}; font-weight:600">'
                f"● Current save matches the backup from {what}</span>"
            )
            self.current.setToolTip(CURRENT_TOOLTIP)
