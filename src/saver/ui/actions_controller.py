"""Saver's actions: declared once, placed in the menu bar, toolbar and row context menu."""

from typing import TYPE_CHECKING

from PySide6.QtCore import Qt
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QMenu, QStyle, QToolBar

import saver
from saver.core import paths
from saver.ui.backup_table import FILTER_ALL, FILTER_MARKED, FILTER_STARRED
from uikit.actions import SEPARATOR, ActionRegistry, ActionSpec

if TYPE_CHECKING:
    from saver.ui.main_window import MainWindow

SP = QStyle.StandardPixmap
CONTEXT_MENU = ("restore", "star", "edit", "open_backups", SEPARATOR, "delete")
STAR_TEXT = "&Star / Unstar"


class ActionsController:
    """Builds and wires every action of the main window."""

    def __init__(self, win: MainWindow) -> None:
        self.win = win
        self.registry = r = ActionRegistry(win)
        sel = win.backups.selected_records

        def idle() -> bool:
            return not win.busy

        def can_backup() -> bool:
            loc = win.location
            return idle() and loc is not None and loc.exists and bool(loc.files)

        def can_tweak() -> bool:
            loc = win.location
            return idle() and loc is not None and loc.exists and win.has_tweaks()

        def one_restorable() -> bool:
            s = sel()
            return idle() and len(s) == 1 and not win.backups.is_missing(s[0])

        specs = [
            (
                ActionSpec(
                    "backup",
                    "&Back up now",
                    "document-save",
                    SP.SP_DialogSaveButton,
                    "Ctrl+B",
                    "Back up the selected game's current save",
                    enabled_when=can_backup,
                ),
                self.on_backup,
            ),
            (
                ActionSpec(
                    "restore",
                    "&Restore…",
                    "document-revert",
                    SP.SP_BrowserReload,
                    "Ctrl+R",
                    "Restore files from the selected backup",
                    enabled_when=one_restorable,
                ),
                self.on_restore,
            ),
            (
                ActionSpec(
                    "tweaks",
                    "Save &tweaks…",
                    "document-properties",
                    SP.SP_FileDialogDetailedView,
                    "Ctrl+T",
                    "Change the selected game's current save (backed up first)",
                    enabled_when=can_tweak,
                ),
                self.on_tweaks,
            ),
            (
                ActionSpec(
                    "star",
                    STAR_TEXT,
                    "starred-symbolic",
                    SP.SP_DialogYesButton,
                    "Ctrl+D",
                    "Keep the selected backup forever (or remove the star)",
                    enabled_when=lambda: idle() and bool(sel()),
                ),
                lambda: win.flows.edit.star_selection(sel()),
            ),
            (
                ActionSpec(
                    "edit",
                    "&Edit label…",
                    "document-edit",
                    SP.SP_FileDialogContentsView,
                    "F2",
                    "Edit the selected backup's label and notes",
                    enabled_when=lambda: len(sel()) == 1,
                ),
                self.on_edit_label,
            ),
            (
                ActionSpec(
                    "delete",
                    "&Delete…",
                    "edit-delete",
                    SP.SP_TrashIcon,
                    "Del",
                    "Delete the selected backup(s)",
                    enabled_when=lambda: idle() and bool(sel()),
                ),
                lambda: win.flows.delete.start(sel()),
            ),
            (
                ActionSpec(
                    "refresh",
                    "&Refresh",
                    "view-refresh",
                    SP.SP_BrowserReload,
                    "F5",
                    "Reload game modules and re-scan save folders and backups",
                    enabled_when=idle,
                ),
                win.refresh_all,
            ),
            (
                ActionSpec(
                    "settings",
                    "&Settings…",
                    "configure",
                    SP.SP_FileDialogDetailedView,
                    "Ctrl+,",
                    "Retention, modules and Steam settings",
                    enabled_when=idle,
                ),
                lambda: win.flows.settings.open(),
            ),
            (
                ActionSpec(
                    "open_save",
                    "Open &save folder",
                    "folder-open",
                    SP.SP_DirOpenIcon,
                    None,
                    "Open the selected game's save folder",
                    enabled_when=lambda: win.location is not None and win.location.exists,
                ),
                win.open_save_folder,
            ),
            (
                ActionSpec(
                    "open_data",
                    "Open &data folder",
                    "folder",
                    SP.SP_DirIcon,
                    None,
                    "Open Saver's data folder (ledger, backups, logs)",
                ),
                lambda: win.service.platform.open_folder(win.service.data_dir),
            ),
            (
                ActionSpec(
                    "open_backups",
                    "Open &backups folder",
                    "folder-open",
                    SP.SP_DirOpenIcon,
                    None,
                    "Open the folder holding the selected backup's archive",
                    enabled_when=lambda: len(sel()) == 1,
                ),
                self.on_open_backups,
            ),
            (
                ActionSpec(
                    "quit",
                    "&Quit",
                    "application-exit",
                    SP.SP_DialogCloseButton,
                    "Ctrl+Q",
                    "Quit Saver",
                ),
                win.close,
            ),
            (
                ActionSpec(
                    "log", "Open &log file", "text-x-log", SP.SP_FileIcon, None, "Open saver.log"
                ),
                lambda: win.service.platform.open_folder(paths.logs_root() / "saver.log"),
            ),
            (
                ActionSpec(
                    "about",
                    "&About Saver",
                    "help-about",
                    SP.SP_MessageBoxInformation,
                    None,
                    "Version and data folder",
                ),
                self.on_about,
            ),
        ]
        for spec, handler in specs:
            r.add(spec, handler)
        self.filter_actions: dict[str, QAction] = {}
        for mode, text, key in (
            (FILTER_ALL, "&All backups", "Ctrl+1"),
            (FILTER_STARRED, "&Starred only", "Ctrl+2"),
            (FILTER_MARKED, "&Marked for deletion", "Ctrl+3"),
        ):
            self.filter_actions[mode] = r.add(
                ActionSpec(f"filter_{mode}", text, shortcut=key, checkable=True, group="filter"),
                lambda m=mode: win.set_filter(m),
            )
        self.filter_actions[FILTER_ALL].setChecked(True)

        r.build_menu_bar(
            win.menuBar(),
            [
                ("&File", ["settings", SEPARATOR, "open_save", "open_data", SEPARATOR, "quit"]),
                (
                    "&Backup",
                    ["backup", "restore", "star", "edit", SEPARATOR, "tweaks", SEPARATOR, "delete"],
                ),
                (
                    "&View",
                    [f"filter_{m}" for m in (FILTER_ALL, FILTER_STARRED, FILTER_MARKED)]
                    + [SEPARATOR, "refresh"],
                ),
                ("&Help", ["log", "about"]),
            ],
        )
        tb = QToolBar("Main")
        tb.setObjectName("main_toolbar")
        tb.setMovable(False)
        r.fill_toolbar(
            tb,
            ["backup", "restore", SEPARATOR, "refresh", "settings"],
            icon_only=("refresh", "settings"),
            primary="backup",
        )
        tb.setStyleSheet("QToolBar { spacing: 6px; padding: 4px 6px; }")
        win.addToolBar(tb)
        self.toolbar = tb

    def __getitem__(self, action_id: str) -> QAction:
        return self.registry[action_id]

    def update(self) -> None:
        """Re-evaluate enabled states."""
        self.registry.update()

    def set_filter_checked(self, mode: str) -> None:
        """Reflect the filter mode in the View menu."""
        self.filter_actions[mode].setChecked(True)

    # ---- handlers ----------------------------------------------------------------------------

    def on_backup(self) -> None:
        """Back up the selected game."""
        w = self.win
        if w.current_row is not None and w.location is not None:
            w.flows.backup.start(w.current_row.module_id, w.current_row.display_name, w.location)

    def on_tweaks(self) -> None:
        """Open the save tweaks for the selected game."""
        w = self.win
        if w.current_row is not None and w.location is not None:
            w.flows.tweaks.start(w.current_row.module_id, w.current_row.display_name, w.location)

    def on_restore(self) -> None:
        """Restore the single selected backup."""
        s = self.win.backups.selected_records()
        if len(s) == 1:
            self.win.flows.restore.start(s[0])

    def on_edit_label(self) -> None:
        """Jump to the label field of the selected backup."""
        d = self.win.details
        if d.record is not None:
            d.label_edit.setFocus(Qt.FocusReason.ShortcutFocusReason)
            d.label_edit.selectAll()

    def on_open_backups(self) -> None:
        """Open the selected backup's archive folder."""
        s = self.win.backups.selected_records()
        if len(s) == 1:
            svc = self.win.service
            path = svc.archive_path(s[0]).parent
            svc.platform.open_folder(path if path.is_dir() else svc.data_dir)

    def on_about(self) -> None:
        """Version and data folder."""
        self.win.prompter.message(
            "info",
            "About Saver",
            f"Saver {saver.__version__}\nModular game-save backups.\n\n"
            f"Data folder: {self.win.service.data_dir}",
        )

    def build_context_menu(self) -> QMenu:
        """Row context menu: Restore, Star/Unstar, Edit label, Open backups folder, Delete."""
        sel = self.win.backups.selected_records()
        star = self.registry["star"]
        star.setText("&Unstar" if sel and all(r.starred for r in sel) else "&Star")
        menu = self.registry.context_menu(CONTEXT_MENU, self.win)
        menu.aboutToHide.connect(lambda: star.setText(STAR_TEXT))
        return menu
