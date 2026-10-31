"""Main window (§15.2)."""

import html
import logging
from typing import Any

from PySide6.QtCore import QItemSelectionModel, QModelIndex, QPoint, QSettings, Qt, QThreadPool
from PySide6.QtGui import QAction, QActionGroup, QCloseEvent, QFont, QIcon, QKeySequence
from PySide6.QtWidgets import (
    QAbstractItemView,
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListView,
    QMainWindow,
    QMenu,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSizePolicy,
    QSplitter,
    QStyle,
    QTableView,
    QToolBar,
    QVBoxLayout,
    QWidget,
)

from saver.core import paths
from saver.core.engine import BackupResult, LocationStatus, RestoreResult, SaverService
from saver.core.errors import RestoreError, SaverError
from saver.core.models import BackupRecord
from saver.ui import theme
from saver.ui.backup_table import (
    C_CREATED,
    C_LABEL,
    C_STAR,
    CURRENT_TOOLTIP,
    FILTER_ALL,
    FILTER_MARKED,
    FILTER_STARRED,
    BackupFilterProxy,
    BackupTableModel,
)
from saver.ui.banner import BannerArea
from saver.ui.details_pane import DetailsPane
from saver.ui.dialogs.backup_dialog import BackupDialog
from saver.ui.dialogs.delete_dialog import DeleteDialog
from saver.ui.dialogs.restore_dialog import RestoreDialog
from saver.ui.dialogs.settings_dialog import SettingsDialog
from saver.ui.formatting import human_size, local_time, short_time
from saver.ui.game_list import ERROR, FOUND, NOT_FOUND, GameDelegate, GameListModel, GameRow
from saver.ui.workers import run_in_background

log = logging.getLogger("saver.ui")
NOT_BACKED_UP = "○ Current save isn't backed up yet"


def theme_icon(name: str, fallback: QStyle.StandardPixmap, widget: QWidget) -> QIcon:
    """Theme icon with a QStyle fallback."""
    return QIcon.fromTheme(name, widget.style().standardIcon(fallback))


class MainWindow(QMainWindow):
    def __init__(self, service: SaverService) -> None:
        super().__init__()
        self.service = service
        self._busy = 0
        self._current: GameRow | None = None
        self._columns_sized = False
        self._location: LocationStatus | None = None
        self.setWindowTitle("Saver")
        self.setMinimumSize(900, 560)
        self._build_actions()
        self._build_ui()
        self._settings = QSettings(str(paths.ui_state_path()), QSettings.Format.IniFormat)
        self._restore_state()
        self._show_startup_notices()
        self.refresh()

    # ---- construction ------------------------------------------------------------------------

    def _build_actions(self) -> None:
        sp = QStyle.StandardPixmap

        def act(
            text: str,
            icon: str | None,
            fb: QStyle.StandardPixmap | None,
            shortcut: str | None,
            tip: str,
        ) -> QAction:
            a = QAction(text, self)
            if icon and fb is not None:
                a.setIcon(theme_icon(icon, fb, self))
            if shortcut:
                a.setShortcut(QKeySequence(shortcut))
            a.setToolTip(f"{tip} ({shortcut})" if shortcut else tip)
            a.setStatusTip(tip)
            return a

        self.act_backup = act(
            "&Back up now",
            "document-save",
            sp.SP_DialogSaveButton,
            "Ctrl+B",
            "Back up the selected game's current save",
        )
        self.act_restore = act(
            "&Restore…",
            "document-revert",
            sp.SP_BrowserReload,
            "Ctrl+R",
            "Restore files from the selected backup",
        )
        self.act_star = act(
            "&Star / Unstar",
            "starred-symbolic",
            sp.SP_DialogYesButton,
            "Ctrl+D",
            "Keep the selected backup forever (or remove the star)",
        )
        self.act_edit = act(
            "&Edit label…",
            "document-edit",
            sp.SP_FileDialogContentsView,
            "F2",
            "Edit the selected backup's label and notes",
        )
        self.act_delete = act(
            "&Delete…", "edit-delete", sp.SP_TrashIcon, "Del", "Delete the selected backup(s)"
        )
        self.act_refresh = act(
            "&Refresh",
            "view-refresh",
            sp.SP_BrowserReload,
            "F5",
            "Re-scan save folders and backups",
        )
        self.act_settings = act(
            "&Settings…",
            "configure",
            sp.SP_FileDialogDetailedView,
            "Ctrl+,",
            "Retention, modules and Steam settings",
        )
        self.act_open_save = act(
            "Open &save folder",
            "folder-open",
            sp.SP_DirOpenIcon,
            None,
            "Open the selected game's save folder",
        )
        self.act_open_data = act(
            "Open &data folder",
            "folder",
            sp.SP_DirIcon,
            None,
            "Open Saver's data folder (ledger, backups, logs)",
        )
        self.act_quit = act(
            "&Quit", "application-exit", sp.SP_DialogCloseButton, "Ctrl+Q", "Quit Saver"
        )
        self.act_log = act("Open &log file", "text-x-log", sp.SP_FileIcon, None, "Open saver.log")
        self.act_about = act(
            "&About Saver",
            "help-about",
            sp.SP_MessageBoxInformation,
            None,
            "Version and data folder",
        )

        self.act_backup.triggered.connect(self.on_backup)
        self.act_star.triggered.connect(self.on_star_selected)
        self.act_edit.triggered.connect(self.on_edit_label)
        self.act_refresh.triggered.connect(self.refresh)
        self.act_open_save.triggered.connect(self._open_save_folder)
        self.act_open_data.triggered.connect(
            lambda: self.service.platform.open_folder(self.service.data_dir)
        )
        self.act_log.triggered.connect(
            lambda: self.service.platform.open_folder(paths.logs_root() / "saver.log")
        )
        self.act_quit.triggered.connect(self.close)
        self.act_about.triggered.connect(self.on_about)
        self.act_restore.triggered.connect(self.on_restore)
        self.act_delete.triggered.connect(self.on_delete)
        self.act_settings.triggered.connect(lambda: self.on_settings())
        self.act_open_backups = act(
            "Open &backups folder",
            "folder-open",
            sp.SP_DirOpenIcon,
            None,
            "Open the folder holding the selected backup's archive",
        )
        self.act_open_backups.triggered.connect(self._open_backups_folder)

        self.filter_actions: dict[str, QAction] = {}
        group = QActionGroup(self)
        group.setExclusive(True)
        for mode, text, key in (
            (FILTER_ALL, "&All backups", "Ctrl+1"),
            (FILTER_STARRED, "&Starred only", "Ctrl+2"),
            (FILTER_MARKED, "&Marked for deletion", "Ctrl+3"),
        ):
            a = QAction(text, self)
            a.setCheckable(True)
            a.setShortcut(QKeySequence(key))
            a.triggered.connect(lambda _=False, m=mode: self.set_filter(m))
            group.addAction(a)
            self.filter_actions[mode] = a
        self.filter_actions[FILTER_ALL].setChecked(True)

        mb = self.menuBar()
        m = mb.addMenu("&File")
        m.addAction(self.act_settings)
        m.addSeparator()
        m.addAction(self.act_open_save)
        m.addAction(self.act_open_data)
        m.addSeparator()
        m.addAction(self.act_quit)
        m = mb.addMenu("&Backup")
        for a in (self.act_backup, self.act_restore, self.act_star, self.act_edit):
            m.addAction(a)
        m.addSeparator()
        m.addAction(self.act_delete)
        m = mb.addMenu("&View")
        for a in self.filter_actions.values():
            m.addAction(a)
        m.addSeparator()
        m.addAction(self.act_refresh)
        m = mb.addMenu("&Help")
        m.addAction(self.act_log)
        m.addAction(self.act_about)

        tb = QToolBar("Main")
        tb.setObjectName("main_toolbar")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        tb.addAction(self.act_backup)
        tb.addAction(self.act_restore)
        tb.addSeparator()
        for a in (self.act_refresh, self.act_settings):
            tb.addAction(a)
            btn = tb.widgetForAction(a)
            if btn is not None:
                btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.addToolBar(tb)
        self.toolbar = tb
        primary = tb.widgetForAction(self.act_backup)
        if primary is not None:
            primary.setObjectName("primaryAction")
            primary.setStyleSheet(theme.primary_button_css("QToolButton#primaryAction"))
        tb.setStyleSheet("QToolBar { spacing: 6px; padding: 4px 6px; }")

    def _build_ui(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.banners = BannerArea()
        root.addWidget(self.banners)

        self.split = QSplitter(Qt.Orientation.Horizontal)
        self.split.setObjectName("main_split")
        root.addWidget(self.split, 1)

        left = QWidget()
        ll = QVBoxLayout(left)
        ll.setContentsMargins(10, 12, 0, 10)
        ll.setSpacing(6)
        ll.addWidget(theme.section_title("Games"))
        self.games = QListView()
        self.game_model = GameListModel()
        self.games.setModel(self.game_model)
        self.games.setItemDelegate(GameDelegate(self.games))
        theme.apply_soft_selection(self.games)
        self.games.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.games.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.games.setSpacing(1)
        self.games.setFrameShape(QFrame.Shape.NoFrame)
        self.games.setAutoFillBackground(False)
        self.games.selectionModel().currentChanged.connect(self._on_game_changed)
        self.games.doubleClicked.connect(self._on_game_double_clicked)
        ll.addWidget(self.games)
        self.split.addWidget(left)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(14, 12, 12, 8)
        rl.setSpacing(4)
        title_row = QHBoxLayout()
        self.header_title = QLabel()
        theme.style_font(self.header_title, scale=1.6, weight=QFont.Weight.Bold)
        title_row.addWidget(self.header_title)
        self.header_sub = QLabel()
        self.header_sub.setWordWrap(True)
        self.header_sub.setMinimumWidth(40)
        self.header_sub.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        theme.make_muted(self.header_sub)
        title_row.addWidget(self.header_sub, 1, Qt.AlignmentFlag.AlignBottom)
        rl.addLayout(title_row)
        path_row = QHBoxLayout()
        self.header_path = QLabel()
        self.header_path.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.header_path.setWordWrap(True)
        theme.style_font(self.header_path, scale=0.92)
        theme.set_color(self.header_path, theme.faint())
        path_row.addWidget(self.header_path, 1)
        self.open_folder = QPushButton(
            theme_icon("folder-open", QStyle.StandardPixmap.SP_DirOpenIcon, self), "Open folder"
        )
        self.open_folder.clicked.connect(self._open_save_folder)
        path_row.addWidget(self.open_folder)
        rl.addLayout(path_row)
        self.header_stats = QLabel()
        rl.addWidget(self.header_stats)
        self.header_current = QLabel()
        self.header_current.setTextFormat(Qt.TextFormat.RichText)
        rl.addWidget(self.header_current)
        self.header_warn = QLabel()
        self.header_warn.setWordWrap(True)
        theme.set_color(self.header_warn, theme.WARN)
        rl.addWidget(self.header_warn)
        rl.addSpacing(6)

        filt = QHBoxLayout()
        filt.setSpacing(6)
        self.filter_group = QButtonGroup(self)
        self.filter_buttons: dict[str, QPushButton] = {}
        for mode, caption in (
            (FILTER_ALL, "All"),
            (FILTER_STARRED, "★ Starred"),
            (FILTER_MARKED, "Marked for deletion"),
        ):
            b = QPushButton(caption)
            b.setCheckable(True)
            b.setStyleSheet(theme.pill_css())
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            self.filter_group.addButton(b)
            self.filter_buttons[mode] = b
            b.clicked.connect(lambda _=False, m=mode: self.set_filter(m))
            filt.addWidget(b)
        self.filter_buttons[FILTER_ALL].setChecked(True)
        filt.addStretch(1)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search labels and notes")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(280)
        filt.addWidget(self.search)
        rl.addLayout(filt)

        self.vsplit = QSplitter(Qt.Orientation.Vertical)
        self.vsplit.setObjectName("detail_split")
        self.model = BackupTableModel()
        self.proxy = BackupFilterProxy()
        self.proxy.setSourceModel(self.model)
        self.table = QTableView()
        self.table.setModel(self.proxy)
        self.table.setSortingEnabled(True)
        self.table.sortByColumn(C_CREATED, Qt.SortOrder.DescendingOrder)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setAlternatingRowColors(True)
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(round(self.fontMetrics().height() * 2.0))
        self.table.setWordWrap(False)
        self.table.setShowGrid(False)
        theme.apply_soft_selection(self.table)
        self.table_empty = QLabel(self.table.viewport())
        self.table_empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.table_empty.setWordWrap(True)
        theme.set_color(self.table_empty, theme.faint())
        self.table_empty.hide()
        hh = self.table.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        hh.setStretchLastSection(False)
        hh.setSectionResizeMode(C_LABEL, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(C_STAR, QHeaderView.ResizeMode.ResizeToContents)
        self.table.clicked.connect(self._on_table_clicked)
        self.table.doubleClicked.connect(self._on_table_double_clicked)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._table_menu)
        self.table.selectionModel().selectionChanged.connect(self._on_selection_changed)
        self.search.textChanged.connect(self.proxy.set_text)
        self.vsplit.addWidget(self.table)
        self.details = DetailsPane()
        self.details.edited.connect(self._on_details_edited)
        self.vsplit.addWidget(self.details)
        self.vsplit.setStretchFactor(0, 3)
        self.vsplit.setStretchFactor(1, 2)
        rl.addWidget(self.vsplit, 1)
        self.split.addWidget(right)
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([220, 900])
        self.setCentralWidget(central)
        self.proxy.modelReset.connect(self._update_empty_state)
        self.proxy.layoutChanged.connect(self._update_empty_state)
        self.proxy.rowsInserted.connect(self._update_empty_state)
        self.proxy.rowsRemoved.connect(self._update_empty_state)

        self.status_label = QLabel()
        theme.make_muted(self.status_label)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setMaximumWidth(160)
        self.progress.setVisible(False)
        self.statusBar().addWidget(self.status_label, 1)
        self.statusBar().addPermanentWidget(self.progress)

    # ---- state persistence -------------------------------------------------------------------

    def _restore_state(self) -> None:
        s = self._settings
        geo = s.value("window/geometry")
        if geo is not None:
            self.restoreGeometry(geo)
        else:
            self.resize(1280, 780)
        for key, splitter in (
            ("window/main_split", self.split),
            ("window/detail_split", self.vsplit),
        ):
            st = s.value(key)
            if st is not None:
                splitter.restoreState(st)
        hs = s.value("table/header")
        self._columns_sized = hs is not None and self.table.horizontalHeader().restoreState(hs)
        self._wanted_game = s.value("selection/game", "", type=str)

    def save_state(self) -> None:
        """Persist geometry, splitters, columns and the selected game."""
        s = self._settings
        s.setValue("window/geometry", self.saveGeometry())
        s.setValue("window/main_split", self.split.saveState())
        s.setValue("window/detail_split", self.vsplit.saveState())
        s.setValue("table/header", self.table.horizontalHeader().saveState())
        if self._current is not None:
            s.setValue("selection/game", self._current.key)
        s.sync()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.details.setFocus()  # flush a pending notes edit (focus-out)
        if self.busy:
            # Never tear down mid-backup/restore: let the running operation finish first.
            self.set_status("Finishing the current operation before closing…")
            QThreadPool.globalInstance().waitForDone(120_000)
        self.save_state()
        super().closeEvent(event)

    # ---- busy / messages ---------------------------------------------------------------------

    @property
    def busy(self) -> bool:
        """True while a background operation runs."""
        return self._busy > 0

    def begin_busy(self, text: str) -> None:
        """Disable mutating actions and show progress."""
        self._busy += 1
        self.status_label.setText(text)
        self.progress.setVisible(True)
        self._update_actions()

    def end_busy(self) -> None:
        """Re-enable actions."""
        self._busy = max(0, self._busy - 1)
        if not self._busy:
            self.progress.setVisible(False)
        self._update_actions()

    def set_status(self, text: str) -> None:
        """Status bar message."""
        self.status_label.setText(text)

    def show_error(self, exc: BaseException) -> None:
        """Show a SaverError (message + hint) or log an unexpected exception."""
        if isinstance(exc, SaverError):
            self.set_status(exc.message)
            self.message("warning", "Saver", exc.full_text())
        else:
            log.error("unexpected error", exc_info=exc)
            self.set_status("Unexpected error")
            self.message(
                "critical", "Saver", f"Unexpected error, see {paths.logs_root() / 'saver.log'}"
            )

    def message(self, kind: str, title: str, text: str) -> None:
        """QMessageBox wrapper (tests replace this)."""
        {
            "info": QMessageBox.information,
            "warning": QMessageBox.warning,
            "critical": QMessageBox.critical,
        }[kind](self, title, text)

    def ask(self, title: str, text: str) -> bool:
        """Yes/No question (tests replace this)."""
        return (
            QMessageBox.question(self, title, text, defaultButton=QMessageBox.StandardButton.No)
            == QMessageBox.StandardButton.Yes
        )

    # ---- refresh -----------------------------------------------------------------------------

    def refresh(self) -> None:
        """Re-read modules, locations and backups (cheap; runs on the UI thread)."""
        svc = self.service
        rows: list[GameRow] = []
        for m in svc.modules():
            try:
                locs = svc.locations(m.id)
            except SaverError as e:
                locs = []
                svc.module_runtime_errors[m.id] = e.message
            if locs:
                for loc in locs:
                    rows.append(
                        GameRow(
                            m.id,
                            loc.location_id,
                            m.display_name,
                            loc.display_name,
                            FOUND if loc.exists else NOT_FOUND,
                            loc.backup_count,
                            loc.path,
                        )
                    )
            else:
                err = svc.module_runtime_errors.get(m.id, "")
                rows.append(
                    GameRow(
                        m.id, None, m.display_name, "", ERROR if err else NOT_FOUND, 0, error=err
                    )
                )
        keep = self._current.key if self._current else self._wanted_game
        self.game_model.set_rows(rows)
        row = self.game_model.row_for_key(keep) if keep else -1
        if row < 0 and rows:
            row = next((i for i, r in enumerate(rows) if r.status == FOUND), 0)
        if row >= 0:
            self.games.setCurrentIndex(self.game_model.index(row))
        else:
            self._set_current(None)
        self._refresh_banners()

    def _on_game_changed(self, current: QModelIndex, _previous: QModelIndex) -> None:
        self._set_current(self.game_model.rows[current.row()] if current.isValid() else None)

    def _set_current(self, row: GameRow | None) -> None:
        self._current = row
        self._location = None
        if row is not None and row.location_id is not None:
            for loc in self.service.locations(row.module_id):
                if loc.location_id == row.location_id:
                    self._location = loc
        self._refresh_header()
        self._refresh_table()

    def _refresh_header(self) -> None:
        row, loc = self._current, self._location
        if row is None:
            self.header_title.setText("No game modules loaded")
            for w in (self.header_sub, self.header_path, self.header_stats, self.header_warn):
                w.setText("")
            self.open_folder.setEnabled(False)
            return
        if loc is None:
            self.header_title.setText(row.display_name)
            self.header_sub.setText("save folder not found")
            self.header_path.setText(
                row.error
                or "Double-click the game, or set a save-folder override in Settings → Steam."
            )
            self.header_stats.setText("")
            self.header_warn.setText("")
            self.header_warn.setVisible(False)
            self.open_folder.setEnabled(False)
            return
        self.header_title.setText(row.display_name)
        self.header_sub.setText(loc.display_name)
        self.header_path.setText(str(loc.path))
        self.open_folder.setEnabled(loc.exists)
        if loc.exists:
            n = len(loc.files)
            stats = f"{n} file{'s' if n != 1 else ''} · {human_size(loc.total_size)}"
            if loc.newest_mtime:
                stats += f" · game last saved {short_time(loc.newest_mtime)}"
            self.header_stats.setText(stats)
        else:
            self.header_stats.setText("The save folder doesn't exist yet.")
        warns = [f"⚠  {w}" for w in loc.warnings]
        warns += [f"⚠  Required file missing: {m}" for m in loc.missing_required]
        if loc.game_running:
            warns.insert(0, f"⚠  {row.display_name} is running")
        self.header_warn.setText("\n".join(warns))
        self.header_warn.setVisible(bool(warns))

    def _refresh_table(self, select_id: str | None = None) -> None:
        row = self._current
        sel = select_id or (self.details.record.id if self.details.record else None)
        if row is None or row.location_id is None:
            recs: list[BackupRecord] = []
            if row is not None:
                recs = self.service.backups(row.module_id)
        else:
            recs = self.service.backups(row.module_id, row.location_id)
        missing = {r.id for r in recs if not self.service.archive_exists(r)}
        rs = self.service.settings.retention
        current = None
        if row is not None and row.location_id is not None and self._location is not None:
            current = self.service.current_backup_id(row.module_id, row.location_id)
        self.model.set_records(recs, missing, rs.keep, rs.grace_days, current)
        self._refresh_current_line(current)
        if recs and not self._columns_sized:
            self._columns_sized = True
            for col in range(self.model.columnCount()):
                if col != C_LABEL:
                    self.table.resizeColumnToContents(col)
        if sel:
            self.select_backup(sel)
        if not self.table.selectionModel().hasSelection():
            self.details.set_record(None)
        self._update_actions()

    def _refresh_current_line(self, current: str | None) -> None:
        loc = self._location
        if loc is None or not loc.exists or not loc.files:
            self.header_current.setText("")
            self.header_current.setVisible(False)
            return
        self.header_current.setVisible(True)
        if current is None:
            warn, mute = theme.hex_(theme.WARN), theme.hex_(theme.muted())
            self.header_current.setText(
                f'<span style="color:{warn}">{NOT_BACKED_UP}</span>'
                f'<span style="color:{mute}"> · press Back up now (Ctrl+B)</span>'
            )
            self.header_current.setToolTip("No backup has the same save files as the save on disk.")
        else:
            r = self.service.get(current)
            what = local_time(r.created_at) + (f" ({html.escape(r.label)})" if r.label else "")
            self.header_current.setText(
                f'<span style="color:{theme.hex_(theme.accent())}; font-weight:600">'
                f"● Current save matches the backup from {what}</span>"
            )
            self.header_current.setToolTip(CURRENT_TOOLTIP)

    def _update_empty_state(self, *_: Any) -> None:
        if self.proxy.rowCount() > 0:
            self.table_empty.hide()
            return
        if self.model.rowCount() == 0:
            if self._location is not None and self._location.exists:
                text = "No backups yet\nPress Back up now (Ctrl+B) to make the first one."
            else:
                text = "No backups"
        else:
            text = "No backups match this filter."
        self.table_empty.setText(text)
        vp = self.table.viewport()
        self.table_empty.setGeometry(0, 0, vp.width(), vp.height())
        self.table_empty.show()

    def resizeEvent(self, event: Any) -> None:
        super().resizeEvent(event)
        if self.table_empty.isVisible():
            vp = self.table.viewport()
            self.table_empty.setGeometry(0, 0, vp.width(), vp.height())

    def _refresh_banners(self) -> None:
        rs = self.service.retention_status()
        if rs.marked:
            self.banners.set(
                "retention",
                "warn",
                SaverService.retention_message(rs),
                [
                    ("Show", lambda: self.set_filter(FILTER_MARKED)),
                    ("Delete now", self.on_delete_marked),
                ],
            )
        else:
            self.banners.remove("retention")

    def _show_startup_notices(self) -> None:
        for i, n in enumerate(self.service.startup_notices):
            if n.action == "retention":
                continue  # shown live by _refresh_banners
            actions = []
            if n.details:
                actions.append(
                    ("Details", lambda n=n: self.message("info", n.text, "\n".join(n.details)))
                )
            self.banners.set(f"startup-{i}-{n.action}", n.level, n.text, actions)

    def _update_actions(self) -> None:
        can_backup = (
            not self.busy
            and self._location is not None
            and self._location.exists
            and bool(self._location.files)
        )
        self.act_backup.setEnabled(can_backup)
        self.act_refresh.setEnabled(not self.busy)
        sel = self.selected_records()
        has_sel = bool(sel)
        self.act_star.setEnabled(not self.busy and has_sel)
        self.act_edit.setEnabled(len(sel) == 1)
        self.act_restore.setEnabled(
            not self.busy and len(sel) == 1 and sel[0].id not in self.model.missing
        )
        self.act_delete.setEnabled(not self.busy and has_sel)
        self.act_settings.setEnabled(not self.busy)
        self.act_open_backups.setEnabled(len(sel) == 1)
        self.act_open_save.setEnabled(self._location is not None and self._location.exists)

    # ---- selection ---------------------------------------------------------------------------

    def selected_records(self) -> list[BackupRecord]:
        """Selected backups (in view order)."""
        rows = sorted({i.row() for i in self.table.selectionModel().selectedRows()})
        return [
            self.model.record(self.proxy.mapToSource(self.proxy.index(r, 0)).row()) for r in rows
        ]

    def select_backup(self, backup_id: str) -> None:
        """Select and show a backup by id, if visible."""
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

    def _on_selection_changed(self, *_: Any) -> None:
        recs = self.selected_records()
        r = recs[0] if len(recs) == 1 else None
        self.details.set_record(r, missing=bool(r and r.id in self.model.missing))
        self._update_actions()

    def set_filter(self, mode: str) -> None:
        """All / starred / marked (keeps the buttons and View menu in sync)."""
        self.filter_buttons[mode].setChecked(True)
        self.filter_actions[mode].setChecked(True)
        self.proxy.set_mode(mode)

    # ---- actions -----------------------------------------------------------------------------

    def _open_save_folder(self) -> None:
        if self._location is not None and self._location.exists:
            self.service.platform.open_folder(self._location.path)

    def _on_table_clicked(self, index: QModelIndex) -> None:
        if index.column() != C_STAR or self.busy:
            return
        rec = self.model.record(self.proxy.mapToSource(index).row())
        self.toggle_star(rec)

    # ---- P12 actions ---------------------------------------------------------------------------

    def make_restore_dialog(self, backup_id: str) -> RestoreDialog:
        """Create the restore dialog (tests replace this)."""
        return RestoreDialog(self.service, backup_id, self)

    def make_delete_dialog(self, records: list[BackupRecord]) -> DeleteDialog:
        """Create the delete dialog (tests replace this)."""
        newest = set()
        for r in records:
            group = self.service.backups(r.module_id, r.location_id)
            if group and group[0].id == r.id:
                newest.add(r.id)
        return DeleteDialog(records, newest, self)

    def make_settings_dialog(self, tab: str) -> SettingsDialog:
        """Create the settings dialog (tests replace this)."""
        return SettingsDialog(self.service, self, tab)

    def on_restore(self) -> None:
        """Restore the selected backup through the restore dialog (§15.4)."""
        sel = self.selected_records()
        if self.busy or len(sel) != 1:
            return
        rec = sel[0]
        try:
            dlg = self.make_restore_dialog(rec.id)
        except SaverError as e:
            self.show_error(e)
            return
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.start_restore(rec.id, dlg.selected_files(), dlg.backup_current())

    def start_restore(self, backup_id: str, files: list[str], backup_current: bool) -> None:
        """Run a restore in the background and report the outcome."""

        def done(res: RestoreResult) -> None:
            n = len(res.restored)
            if res.pre_restore_id:
                pre = self.service.get(res.pre_restore_id)
                text = (
                    f"Restored {n} files. Your previous save was kept as backup "
                    f"{local_time(pre.created_at)}."
                )
            else:
                text = f"Restored {n} files."
            self.set_status(text)
            self._set_current(self._current)
            self._refresh_counts()
            self._refresh_table(select_id=res.pre_restore_id or backup_id)
            self._refresh_banners()
            self.message("info", "Restore finished", text)

        def failed(exc: BaseException) -> None:
            if isinstance(exc, RestoreError):
                lines = [exc.message]
                if exc.replaced:
                    lines.append("Files already replaced: " + ", ".join(exc.replaced))
                if exc.pre_restore_id:
                    lines.append(f"Your previous save is in backup {exc.pre_restore_id}.")
                elif exc.hint:
                    lines.append(exc.hint)
                self.set_status(exc.message)
                self.message("critical", "Restore failed", "\n\n".join(lines))
                self._refresh_table()
            else:
                self.show_error(exc)

        run_in_background(
            self,
            self.service.restore,
            backup_id,
            files,
            backup_current=backup_current,
            on_done=done,
            on_error=failed,
            busy_text="Restoring…",
        )

    def on_delete(self) -> None:
        """Delete the selected backups after confirmation (§15.5)."""
        sel = self.selected_records()
        if self.busy or not sel:
            return
        dlg = self.make_delete_dialog(sel)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.start_delete([r.id for r in sel], dlg.force_starred)

    def start_delete(self, ids: list[str], force_starred: bool) -> None:
        """Delete backups in the background."""

        def work() -> int:
            for bid in ids:
                self.service.delete_backup(bid, force_starred=force_starred)
            return len(ids)

        run_in_background(
            self,
            work,
            on_done=lambda n: self._after_change(None, f"Deleted {n} backup(s)"),
            on_error=lambda e: (self.show_error(e), self._after_change(None, "Delete stopped")),
            busy_text="Deleting…",
        )

    def on_delete_marked(self) -> None:
        """Banner action: delete every backup marked for deletion now (after confirmation)."""
        marked = self.service.retention_status().marked
        if not marked or self.busy:
            return
        if self.ask(
            "Delete marked backups",
            f"Delete all {len(marked)} backup(s) marked for deletion now? This cannot be undone.",
        ):
            self.start_delete([r.id for r in marked], force_starred=False)

    def on_settings(self, tab: str = "general") -> None:
        """Open the settings dialog; refresh everything afterwards."""
        if self.busy:
            return
        dlg = self.make_settings_dialog(tab)
        dlg.exec()
        if getattr(dlg, "applied", False):
            self._after_settings()

    def _after_settings(self) -> None:
        self.refresh()
        errors = self.service.load_errors()
        if errors:
            details = [f"{p.name}: {e}" for p, e in errors]
            self.banners.set(
                "module-errors",
                "error",
                f"{len(errors)} module file(s) failed to load",
                [("Details", lambda: self.message("info", "Module errors", "\n".join(details)))],
            )
        else:
            self.banners.remove("module-errors")
            for key in self.banners.visible_keys():
                if key.endswith("-module_errors"):
                    self.banners.remove(key)
        self.set_status("Settings saved")

    def _open_backups_folder(self) -> None:
        sel = self.selected_records()
        if len(sel) == 1:
            path = self.service.archive_path(sel[0]).parent
            self.service.platform.open_folder(path if path.is_dir() else self.service.data_dir)

    def _table_menu(self, pos: QPoint) -> None:
        idx = self.table.indexAt(pos)
        if not idx.isValid():
            return
        if not self.table.selectionModel().isRowSelected(idx.row(), QModelIndex()):
            self.table.selectRow(idx.row())
        menu = self.build_context_menu()
        menu.exec(self.table.viewport().mapToGlobal(pos))

    def build_context_menu(self) -> QMenu:
        """Row context menu: Restore, Star/Unstar, Edit label, Open backups folder, Delete."""
        menu = QMenu(self)
        sel = self.selected_records()
        self.act_star.setText("&Unstar" if sel and all(r.starred for r in sel) else "&Star")
        for a in (self.act_restore, self.act_star, self.act_edit, self.act_open_backups):
            menu.addAction(a)
        menu.addSeparator()
        menu.addAction(self.act_delete)
        menu.aboutToHide.connect(lambda: self.act_star.setText("&Star / Unstar"))
        return menu

    def _on_table_double_clicked(self, index: QModelIndex) -> None:
        if index.column() != C_STAR and self.act_restore.isEnabled():
            self.on_restore()

    def _on_game_double_clicked(self, index: QModelIndex) -> None:
        row = self.game_model.rows[index.row()]
        if row.status != FOUND:
            self.on_settings("steam")

    def on_star_selected(self) -> None:
        """Star the selection (or unstar it if every selected backup is already starred)."""
        recs = self.selected_records()
        if not recs or self.busy:
            return
        new = not all(r.starred for r in recs)
        ids = [r.id for r in recs]

        def work() -> None:
            for bid in ids:
                self.service.set_starred(bid, new)

        run_in_background(
            self,
            work,
            on_done=lambda _: self._after_change(
                ids[0] if len(ids) == 1 else None,
                f"{'Starred' if new else 'Unstarred'} {len(ids)} backup(s)",
            ),
            busy_text="Starring…" if new else "Unstarring…",
        )

    def on_edit_label(self) -> None:
        """Jump to the label field of the selected backup."""
        if self.details.record is None:
            return
        self.details.label_edit.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.details.label_edit.selectAll()

    def on_about(self) -> None:
        """Version and data folder."""
        import saver

        self.message(
            "info",
            "About Saver",
            f"Saver {saver.__version__}\nModular game-save backups.\n\n"
            f"Data folder: {self.service.data_dir}",
        )

    def toggle_star(self, rec: BackupRecord) -> None:
        """Star/unstar in the background, then refresh."""
        new = not rec.starred
        run_in_background(
            self,
            self.service.set_starred,
            rec.id,
            new,
            on_done=lambda r: self._after_change(r.id, "Starred" if new else "Unstarred"),
            busy_text="Starring…" if new else "Unstarring…",
        )

    def _after_change(self, backup_id: str | None, status: str) -> None:
        self.set_status(status)
        self._refresh_counts()
        self._refresh_table(select_id=backup_id)
        self._refresh_banners()

    def _refresh_counts(self) -> None:
        for i, row in enumerate(self.game_model.rows):
            if row.location_id is not None:
                row.backup_count = len(self.service.backups(row.module_id, row.location_id))
                idx = self.game_model.index(i)
                self.game_model.dataChanged.emit(idx, idx)

    def _on_details_edited(self, backup_id: str, label: str, notes: str) -> None:
        try:
            self.service.update_backup(backup_id, label=label, notes=notes)
        except SaverError as e:
            self.show_error(e)
            return
        self.set_status("Saved label and notes")
        src = self.model.row_of(backup_id)
        if src >= 0:
            self.model.dataChanged.emit(
                self.model.index(src, 0), self.model.index(src, self.model.columnCount() - 1)
            )

    def on_backup(self) -> None:
        """Back up now: dialog → duplicate check → backup (§15.3)."""
        if self.busy or self._current is None or self._location is None:
            return
        row, loc = self._current, self._location
        dlg = self.make_backup_dialog(row.display_name, loc)
        if dlg.exec() != BackupDialog.DialogCode.Accepted:
            return
        label, notes, star = dlg.values()
        self.start_backup(row.module_id, loc.location_id, label, notes, star)

    def make_backup_dialog(self, game_name: str, loc: LocationStatus) -> BackupDialog:
        """Create the backup dialog (tests replace this)."""
        return BackupDialog(game_name, loc, self)

    def start_backup(
        self, module_id: str, location_id: str, label: str, notes: str, star: bool
    ) -> None:
        """Duplicate check, optional prompt, then create the backup — all off the UI thread."""

        def after_check(dup: BackupRecord | None) -> None:
            if dup is not None:
                what = local_time(dup.created_at) + (f" ({dup.label})" if dup.label else "")
                if not self.ask(
                    "Identical backup exists",
                    f"This save is identical to the backup from {what}. "
                    "Create another copy anyway?",
                ):
                    self.set_status("Backup cancelled (identical to an existing backup)")
                    return
            run_in_background(
                self,
                self.service.create_backup,
                module_id,
                location_id,
                label=label,
                notes=notes,
                star=star,
                allow_duplicate=True,
                on_done=after_backup,
                busy_text="Backing up…",
            )

        def after_backup(res: BackupResult) -> None:
            r = res.record
            self.set_status(f"Backup created · {human_size(r.archive_size)}")
            self._set_current(self._current)
            self._refresh_counts()
            self._refresh_table(select_id=r.id)
            self._refresh_banners()
            if res.warnings:
                self.message("info", "Backup created", "\n\n".join(res.warnings))

        run_in_background(
            self,
            self.service.check_duplicate,
            module_id,
            location_id,
            on_done=after_check,
            busy_text="Checking for an identical backup…",
        )
