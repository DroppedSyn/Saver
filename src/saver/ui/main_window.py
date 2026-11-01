"""Main window (§15.2): composition and wiring of the Saver UI components."""

import logging

from PySide6.QtCore import QPoint, Qt, QThreadPool
from PySide6.QtGui import QCloseEvent
from PySide6.QtWidgets import (
    QMainWindow,
    QSplitter,
    QVBoxLayout,
    QWidget,
)

from saver.core import paths
from saver.core.engine import LocationStatus, SaverService
from saver.core.errors import SaverError
from saver.core.models import BackupRecord
from saver.ui import notices
from saver.ui.actions_controller import ActionsController
from saver.ui.backup_table import FILTER_MARKED, backups_left
from saver.ui.backups_view import BackupsView
from saver.ui.details_pane import DetailsPane
from saver.ui.filter_bar import FilterBar
from saver.ui.flows import FlowHost, Flows
from saver.ui.game_list import FOUND, GameRow
from saver.ui.games_panel import GamesPanel, build_rows
from saver.ui.header_panel import HeaderPanel
from uikit.busy import BusyIndicator
from uikit.prompt import Prompter, QtPrompter
from uikit.state import WindowState
from uikit.widgets import BannerArea
from uikit.workers import run_in_background

log = logging.getLogger("saver.ui")


class MainWindow(QMainWindow):
    def __init__(self, service: SaverService, prompter: Prompter | None = None) -> None:
        super().__init__()
        self.service = service
        self.prompter: Prompter = prompter or QtPrompter(self)
        self.current_row: GameRow | None = None
        self.location: LocationStatus | None = None
        self.setWindowTitle("Saver")
        self.setMinimumSize(900, 560)
        self._build()
        self.flows = Flows(
            FlowHost(
                service=service,
                parent=self,
                prompter=self.prompter,
                run=lambda fn, *a, **kw: run_in_background(self, fn, *a, **kw),
                is_busy=lambda: self.busy,
                set_status=self.set_status,
                show_error=self.show_error,
                changed=self._on_changed,
            ),
            on_settings_applied=self.after_settings,
            on_adopted=lambda: self.banners.remove(notices.ADOPT_KEY),
        )
        self.actions = ActionsController(self)
        self.toolbar = self.actions.toolbar
        self._connect()
        self.state = WindowState(paths.ui_state_path())
        self._restore_state()
        notices.show_startup(
            self.banners, self.service.startup_notices, self.prompter, self.flows.adopt.run
        )
        self.refresh()

    # ---- construction ------------------------------------------------------------------------

    def _build(self) -> None:
        central = QWidget()
        root = QVBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self.banners = BannerArea()
        root.addWidget(self.banners)
        self.split = QSplitter(Qt.Orientation.Horizontal)
        root.addWidget(self.split, 1)

        self.games = GamesPanel()
        self.split.addWidget(self.games)

        right = QWidget()
        rl = QVBoxLayout(right)
        rl.setContentsMargins(14, 12, 12, 8)
        rl.setSpacing(4)
        self.header = HeaderPanel()
        rl.addWidget(self.header)
        rl.addSpacing(6)
        self.filters = FilterBar()
        rl.addWidget(self.filters)
        self.vsplit = QSplitter(Qt.Orientation.Vertical)
        self.backups = BackupsView()
        self.details = DetailsPane()
        self.vsplit.addWidget(self.backups)
        self.vsplit.addWidget(self.details)
        self.vsplit.setStretchFactor(0, 3)
        self.vsplit.setStretchFactor(1, 2)
        rl.addWidget(self.vsplit, 1)
        self.split.addWidget(right)
        self.split.setStretchFactor(0, 0)
        self.split.setStretchFactor(1, 1)
        self.split.setSizes([220, 900])
        self.setCentralWidget(central)
        self.status = BusyIndicator(self.statusBar())

    def _connect(self) -> None:
        self.games.current_changed.connect(self._set_current)
        self.games.activated.connect(self._on_game_activated)
        self.header.open_folder_requested.connect(self.open_save_folder)
        self.header.tweaks_requested.connect(lambda: self.actions["tweaks"].trigger())
        self.filters.mode_changed.connect(self.set_filter)
        self.filters.text_changed.connect(self.backups.set_text)
        self.backups.star_clicked.connect(self._on_star_clicked)
        self.backups.activated.connect(self._on_activated)
        self.backups.selection_changed.connect(self._on_selection_changed)
        self.backups.context_menu_requested.connect(self._on_context_menu)
        self.details.edited.connect(self._on_details_edited)
        self.status.changed.connect(lambda _busy: self._update_actions())

    # ---- state persistence -------------------------------------------------------------------

    def _restore_state(self) -> None:
        s = self.state
        s.restore_window(self)
        s.restore_splitter(self.split, "window/main_split")
        s.restore_splitter(self.vsplit, "window/detail_split")
        hh = self.backups.table.horizontalHeader()
        self.backups.columns_sized = s.restore_header(hh, "table/header")
        self.wanted_game = s.value("selection/game", "", str)

    def save_state(self) -> None:
        """Persist geometry, splitters, columns and the selected game."""
        s = self.state
        s.save_window(self)
        s.save_splitter(self.split, "window/main_split")
        s.save_splitter(self.vsplit, "window/detail_split")
        s.save_header(self.backups.table.horizontalHeader(), "table/header")
        if self.current_row is not None:
            s.set_value("selection/game", self.current_row.key)
        s.sync()

    def closeEvent(self, event: QCloseEvent) -> None:
        self.details.setFocus()  # flush a pending notes edit (focus-out)
        if self.busy:
            # Never tear down mid-backup/restore: let the running operation finish first.
            self.set_status("Finishing the current operation before closing…")
            QThreadPool.globalInstance().waitForDone(120_000)
        self.save_state()
        super().closeEvent(event)

    # ---- busy / messages (hooks used by uikit.workers.run_in_background) ---------------------

    @property
    def busy(self) -> bool:
        """True while a background operation runs."""
        return self.status.busy

    def begin_busy(self, text: str) -> None:
        """Disable mutating actions and show progress."""
        self.status.begin(text)

    def end_busy(self) -> None:
        """Re-enable actions."""
        self.status.end()

    def set_status(self, text: str) -> None:
        """Status bar message."""
        self.status.set_message(text)

    def show_error(self, exc: BaseException) -> None:
        """Show a SaverError (message + hint) or log an unexpected exception."""
        if isinstance(exc, SaverError):
            self.set_status(exc.message)
            self.prompter.message("warning", "Saver", exc.full_text())
        else:
            log.error("unexpected error", exc_info=exc)
            self.set_status("Unexpected error")
            self.prompter.message(
                "critical", "Saver", f"Unexpected error, see {paths.logs_root() / 'saver.log'}"
            )

    # ---- refresh -----------------------------------------------------------------------------

    def refresh(self) -> None:
        """Re-read modules, locations and backups (cheap; runs on the UI thread)."""
        keep = self.current_row.key if self.current_row else self.wanted_game
        self.games.set_rows(build_rows(self.service), keep)
        self.refresh_banners()

    def refresh_all(self) -> None:
        """The Refresh action: re-import module files, then re-read games, saves and backups."""
        try:
            self.service.reload_modules()
        except SaverError as e:
            self.show_error(e)
            return
        self.refresh()
        self.reload_current()
        notices.update_module_errors(self.banners, self.service.load_errors(), self.prompter)
        self.set_status("Refreshed")

    def reload_current(self) -> None:
        """Re-read the selected game's location (files, sizes) and its backups."""
        self._set_current(self.current_row)

    def _set_current(self, row: GameRow | None) -> None:
        self.current_row, self.location = row, None
        if row is not None and row.location_id is not None:
            for loc in self.service.locations(row.module_id):
                if loc.location_id == row.location_id:
                    self.location = loc
        if row is None:
            self.header.show_nothing()
        elif self.location is None:
            self.header.show_not_found(row.display_name, row.error)
        else:
            self.header.show_location(row.display_name, self.location)
        self.refresh_backups()

    def refresh_backups(self, select_id: str | None = None) -> None:
        """Reload the table (and the current-save line), keeping or setting the selection."""
        row, loc, svc = self.current_row, self.location, self.service
        sel = select_id or (self.details.record.id if self.details.record else None)
        if row is None:
            recs: list[BackupRecord] = []
        elif row.location_id is None:
            recs = svc.backups(row.module_id)
        else:
            recs = svc.backups(row.module_id, row.location_id)
        current = None
        if row is not None and row.location_id is not None and loc is not None:
            current = svc.current_backup_id(row.module_id, row.location_id)
        rs = svc.settings.retention
        self.backups.set_records(
            recs,
            missing={r.id for r in recs if not svc.archive_exists(r)},
            keep=rs.keep,
            grace_days=rs.grace_days,
            current_id=current,
            has_location=loc is not None and loc.exists,
        )
        applicable = loc is not None and loc.exists and bool(loc.files)
        self.header.set_current(svc.get(current) if current else None, applicable)
        left = None
        if row is not None and row.location_id is not None:
            left = backups_left(recs, rs.keep)
        self.header.set_backups_left(left, rs.keep, rs.grace_days)
        if sel:
            self.backups.select(sel)
        if not self.backups.has_selection():
            self.details.set_record(None)
        self._update_actions()

    def _update_actions(self) -> None:
        self.actions.update()
        self.header.set_tweaks(
            self.has_tweaks() and self.location is not None, self.actions["tweaks"].isEnabled()
        )

    def has_tweaks(self) -> bool:
        """True if the selected game's module declares save tweaks."""
        row = self.current_row
        if row is None:
            return False
        try:
            return bool(self.service.get_module(row.module_id).tweaks)
        except SaverError:
            return False

    def refresh_banners(self) -> None:
        """Show/remove the live retention banner."""
        notices.update_retention(
            self.banners,
            self.service,
            on_show=lambda: self.set_filter(FILTER_MARKED),
            on_delete_now=self.flows.delete.delete_marked,
        )

    def _on_changed(self, select_id: str | None, status: str, *, relocate: bool = False) -> None:
        """Flows call this after they changed something."""
        self.set_status(status)
        if relocate:
            self.reload_current()
        self.games.update_counts(self.service)
        self.refresh_backups(select_id=select_id)
        self.refresh_banners()

    def after_settings(self) -> None:
        """Settings were applied (possibly modules reloaded): refresh everything."""
        self.refresh()
        notices.update_module_errors(self.banners, self.service.load_errors(), self.prompter)
        self.set_status("Settings saved")

    # ---- small handlers ----------------------------------------------------------------------

    def set_filter(self, mode: str) -> None:
        """All / starred / marked (keeps the pills and the View menu in sync)."""
        self.filters.set_mode(mode)
        self.actions.set_filter_checked(mode)
        self.backups.set_mode(mode)

    def open_save_folder(self) -> None:
        """Open the selected game's save folder."""
        if self.location is not None and self.location.exists:
            self.service.platform.open_folder(self.location.path)

    def _on_game_activated(self, row: GameRow) -> None:
        """Double-clicking a not-found game opens Settings → Steam."""
        if row.status != FOUND:
            self.flows.settings.open("steam")

    def _on_star_clicked(self, record: BackupRecord) -> None:
        if not self.busy:
            self.flows.edit.toggle_star(record)

    def _on_activated(self, _record: BackupRecord) -> None:
        if self.actions["restore"].isEnabled():
            self.actions.on_restore()

    def _on_selection_changed(self) -> None:
        recs = self.backups.selected_records()
        r = recs[0] if len(recs) == 1 else None
        self.details.set_record(r, missing=bool(r and self.backups.is_missing(r)))
        self.actions.update()

    def _on_context_menu(self, global_pos: QPoint) -> None:
        self.actions.build_context_menu().exec(global_pos)

    def _on_details_edited(self, backup_id: str, label: str, notes: str) -> None:
        if self.flows.edit.save_text(backup_id, label, notes):
            self.backups.refresh_row(backup_id)
