"""The selected game's header: title, location, path, stats, current-save line, warnings."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QHBoxLayout,
    QLabel,
    QPushButton,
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
from uikit.widgets import StatusLine, TitleBar

BACKUPS_LEFT = "Backups left:"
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
        self.title_bar = TitleBar()
        self.title, self.sub = self.title_bar.title, self.title_bar.subtitle
        lay.addWidget(self.title_bar)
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
        self.left_line = StatusLine()
        lay.addWidget(self.left_line)
        self.current = StatusLine()
        lay.addWidget(self.current)
        self.warn = QLabel()
        self.warn.setWordWrap(True)
        theme.set_color(self.warn, theme.WARN)
        lay.addWidget(self.warn)

    def show_nothing(self) -> None:
        """No module loaded."""
        self.title.setText("No game modules loaded")
        for w in (self.sub, self.path, self.stats, self.warn):
            w.setText("")
        self.current.clear_line()
        self.left_line.clear_line()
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
        self.current.clear_line()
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

    def set_backups_left(self, left: int | None, keep: int, grace_days: int) -> None:
        """The game-wide 'Backups left' line. left=None hides it."""
        if left is None:
            self.left_line.clear_line()
            return
        self.left_line.show_line(
            f"{BACKUPS_LEFT} {left}",
            "each new backup marks the oldest unstarred one for deletion"
            if left == 0
            else "then each new backup marks the oldest unstarred one for deletion",
            color=theme.WARN if left == 0 else None,
            bold=True,
            tooltip=(
                f"Saver keeps the newest {keep} unstarred backups of this game. Older ones are "
                f"marked for deletion and deleted {grace_days} days later. Starred (★) backups "
                "don't count and are kept forever."
            ),
        )

    def set_current(self, record: BackupRecord | None, applicable: bool) -> None:
        """The 'current save matches…' line. applicable=False hides it (no readable save)."""
        if not applicable:
            self.current.clear_line()
        elif record is None:
            self.current.show_line(
                NOT_BACKED_UP,
                "press Back up now (Ctrl+B)",
                color=theme.WARN,
                tooltip="No backup has the same save files as the save on disk.",
            )
        else:
            label = f" ({record.label})" if record.label else ""
            self.current.show_line(
                f"● Current save matches the backup from {local_time(record.created_at)}{label}",
                color=theme.accent(),
                bold=True,
                tooltip=CURRENT_TOOLTIP,
            )
