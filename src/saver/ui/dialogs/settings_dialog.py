"""Settings dialog (§15.6): General, Retention, Modules, Steam."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtWidgets import (
    QAbstractItemView,
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFileDialog,
    QFormLayout,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QListWidget,
    QPushButton,
    QSpinBox,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QVBoxLayout,
    QWidget,
)

from saver.core import paths
from saver.core.engine import SaverService
from saver.core.retention import decide
from saver.core.settings import Settings
from saver.ui import theme

GRACE_TOOLTIP = (
    "Days between a backup being marked and being deleted. Changes apply to newly marked "
    "backups; existing deletion dates are kept."
)


class _PathList(QWidget):
    """A list of folders with Add/Remove buttons."""

    def __init__(self, values: list[str], pick: Callable[[], str | None]) -> None:
        super().__init__()
        self._pick = pick
        lay = QHBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.list = QListWidget()
        self.list.addItems(values)
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setMaximumHeight(110)
        lay.addWidget(self.list, 1)
        col = QVBoxLayout()
        self.add_button = QPushButton("Add…")
        self.remove_button = QPushButton("Remove")
        self.add_button.clicked.connect(self._add)
        self.remove_button.clicked.connect(self._remove)
        col.addWidget(self.add_button)
        col.addWidget(self.remove_button)
        col.addStretch(1)
        lay.addLayout(col)

    def values(self) -> list[str]:
        """Folders in the list."""
        return [self.list.item(i).text() for i in range(self.list.count())]

    def add(self, path: str) -> None:
        """Append a folder (no duplicates)."""
        if path and path not in self.values():
            self.list.addItem(path)

    def _add(self) -> None:
        path = self._pick()
        if path:
            self.add(path)

    def _remove(self) -> None:
        for item in self.list.selectedItems():
            self.list.takeItem(self.list.row(item))


class SettingsDialog(QDialog):
    TABS = ("general", "retention", "modules", "steam")

    def __init__(self, service: SaverService, parent: QWidget | None = None, tab: str = "general"):
        super().__init__(parent)
        self.service = service
        self.settings = service.settings.clone()
        self.applied = False
        self.setWindowTitle("Saver settings")
        self.setMinimumSize(640, 480)
        self.setStyleSheet(theme.indicator_css())
        lay = QVBoxLayout(self)
        self.tabs = QTabWidget()
        lay.addWidget(self.tabs)
        self._build_general()
        self._build_retention()
        self._build_modules()
        self._build_steam()
        if tab in self.TABS:
            self.tabs.setCurrentIndex(self.TABS.index(tab))
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok
            | QDialogButtonBox.StandardButton.Apply
            | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._ok)
        buttons.rejected.connect(self.reject)
        buttons.button(QDialogButtonBox.StandardButton.Apply).clicked.connect(self.apply)
        self.buttons = buttons
        lay.addWidget(buttons)

    # ---- hooks (tests replace these) ---------------------------------------------------------

    def pick_directory(self, title: str = "Choose a folder") -> str | None:
        """Ask for a folder."""
        path = QFileDialog.getExistingDirectory(self, title, str(Path.home()))
        return path or None

    def open_folder(self, path: Path) -> None:
        """Open a folder in the file manager."""
        self.service.platform.open_folder(path)

    def show_error(self, exc: BaseException) -> None:
        """Forward errors to the main window if it has a handler."""
        handler = getattr(self.parent(), "show_error", None)
        if handler is not None:
            handler(exc)

    # ---- tabs --------------------------------------------------------------------------------

    def _build_general(self) -> None:
        w = QWidget()
        form = QFormLayout(w)
        row = QHBoxLayout()
        self.data_dir = QLineEdit(str(self.service.data_dir))
        self.data_dir.setReadOnly(True)
        row.addWidget(self.data_dir, 1)
        b = QPushButton("Open folder")
        b.clicked.connect(lambda: self.open_folder(self.service.data_dir))
        row.addWidget(b)
        form.addRow("Data folder", row)
        self.level = QSpinBox()
        self.level.setMaximumWidth(140)
        self.level.setRange(1, 22)
        self.level.setValue(self.settings.compression.level)
        self.level.setToolTip("zstd level: higher is smaller but slower. 10 is a good balance.")
        form.addRow("Compression level", self.level)
        self.verify = QCheckBox("Re-read and check every archive after writing it")
        self.verify.setChecked(self.settings.verify_after_write)
        form.addRow("Verify", self.verify)
        logs = QPushButton("Open log folder")
        logs.clicked.connect(lambda: self.open_folder(paths.logs_root()))
        form.addRow("Logs", logs)
        self.tabs.addTab(w, "General")

    def _build_retention(self) -> None:
        w = QWidget()
        form = QFormLayout(w)
        self.keep = QSpinBox()
        self.keep.setMaximumWidth(140)
        self.keep.setRange(1, 1000)
        self.keep.setValue(self.settings.retention.keep)
        self.keep.setToolTip("Unstarred backups kept per game; older ones are marked for deletion.")
        form.addRow("Keep newest", self.keep)
        self.grace = QSpinBox()
        self.grace.setMaximumWidth(140)
        self.grace.setRange(1, 3650)
        self.grace.setSuffix(" days")
        self.grace.setValue(self.settings.retention.grace_days)
        self.grace.setToolTip(GRACE_TOOLTIP)
        form.addRow("Delete marked after", self.grace)
        note = QLabel("Starred backups are kept forever and never count toward this limit.")
        note.setWordWrap(True)
        form.addRow(note)
        self.preview = QLabel()
        self.preview.setWordWrap(True)
        form.addRow(self.preview)
        self.keep.valueChanged.connect(self._update_preview)
        self.grace.valueChanged.connect(self._update_preview)
        self._update_preview()
        self.tabs.addTab(w, "Retention")

    def marked_count(self, keep: int, grace_days: int) -> int:
        """How many backups would be marked with these settings (no side effects)."""
        records = self.service.ledger.backups
        d = decide(records, self.service.clock.now(), keep, grace_days)
        unmarked = {bid for bid, _ in d.unmark}
        already = {r.id for r in records if r.is_marked and not r.starred and r.id not in unmarked}
        return len(already | {bid for bid, _ in d.mark})

    def _update_preview(self) -> None:
        n = self.marked_count(self.keep.value(), self.grace.value())
        self.preview.setText(f"With these settings, {n} backup(s) would be marked for deletion.")

    def _build_modules(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        self.modules_table = QTableWidget(0, 4)
        self.modules_table.setHorizontalHeaderLabels(["ID", "Name", "Version", "Source file"])
        self.modules_table.verticalHeader().setVisible(False)
        self.modules_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.modules_table.horizontalHeader().setSectionResizeMode(
            3, QHeaderView.ResizeMode.Stretch
        )
        lay.addWidget(self.modules_table)
        self.module_errors = QLabel()
        self.module_errors.setWordWrap(True)
        self.module_errors.setStyleSheet("color: #da4453;")
        lay.addWidget(self.module_errors)
        lay.addWidget(QLabel("Extra module folders (scanned after the built-in modules folder):"))
        self.module_dirs = _PathList(
            self.settings.extra_module_dirs, lambda: self.pick_directory("Module folder")
        )
        lay.addWidget(self.module_dirs)
        row = QHBoxLayout()
        self.reload_button = QPushButton("Reload modules")
        self.reload_button.setToolTip("Apply the folders above and re-import every module file")
        self.reload_button.clicked.connect(self.reload_modules)
        row.addWidget(self.reload_button)
        b = QPushButton("Open modules folder")
        b.clicked.connect(lambda: self.open_folder(paths.builtin_modules_dir()))
        row.addWidget(b)
        row.addStretch(1)
        lay.addLayout(row)
        self._fill_modules()
        self.tabs.addTab(w, "Modules")

    def _fill_modules(self) -> None:
        mods = self.service.modules()
        self.modules_table.setRowCount(len(mods))
        for i, m in enumerate(mods):
            for j, v in enumerate([m.id, m.display_name, m.version, str(m.source)]):
                self.modules_table.setItem(i, j, QTableWidgetItem(v))
        self.modules_table.resizeColumnsToContents()
        errors = self.service.load_errors()
        self.module_errors.setText("\n".join(f"⚠ {p.name}: {e}" for p, e in errors))
        self.module_errors.setVisible(bool(errors))

    def _build_steam(self) -> None:
        w = QWidget()
        lay = QVBoxLayout(w)
        lay.addWidget(QLabel("Detected Steam libraries:"))
        self.libraries = QListWidget()
        self.libraries.setMaximumHeight(100)
        lay.addWidget(self.libraries)
        lay.addWidget(QLabel("Extra Steam folders (checked before the usual locations):"))
        self.steam_roots = _PathList(
            self.settings.steam_roots, lambda: self.pick_directory("Steam folder")
        )
        lay.addWidget(self.steam_roots)
        lay.addWidget(QLabel("Save-folder override (use when a game's saves aren't found):"))
        row = QHBoxLayout()
        self.override_module = QComboBox()
        for m in self.service.modules():
            self.override_module.addItem(m.display_name, m.id)
        row.addWidget(self.override_module)
        self.override_path = QLineEdit()
        self.override_path.setPlaceholderText("Not set: found automatically")
        row.addWidget(self.override_path, 1)
        browse = QPushButton("Browse…")
        browse.clicked.connect(self._browse_override)
        row.addWidget(browse)
        clear = QPushButton("Clear")
        clear.clicked.connect(lambda: self.override_path.setText(""))
        row.addWidget(clear)
        lay.addLayout(row)
        lay.addStretch(1)
        self._overrides = {
            mid: str(ov.get("save_dir", ""))
            for mid, ov in self.settings.module_overrides.items()
            if isinstance(ov, dict)
        }
        self._override_mid: str | None = None
        self.override_module.currentIndexChanged.connect(self._switch_override)
        self._switch_override()
        self._fill_libraries()
        self.tabs.addTab(w, "Steam")

    def _fill_libraries(self) -> None:
        self.libraries.clear()
        try:
            libs = self.service.steam_libraries()
        except Exception as e:
            self.libraries.addItem(f"(error: {e})")
            return
        self.libraries.addItems([str(p) for p in libs] or ["(none found)"])

    def _store_override(self) -> None:
        if self._override_mid is not None:
            self._overrides[self._override_mid] = self.override_path.text().strip()

    def _switch_override(self) -> None:
        self._store_override()
        self._override_mid = self.override_module.currentData()
        self.override_path.setText(self._overrides.get(self._override_mid or "", ""))

    def _browse_override(self) -> None:
        path = self.pick_directory("Save folder")
        if path:
            self.override_path.setText(path)

    # ---- apply -------------------------------------------------------------------------------

    def collect(self) -> Settings:
        """A Settings object with the dialog's values (unknown keys preserved)."""
        s = self.service.settings.clone()
        s.compression.level = self.level.value()
        s.verify_after_write = self.verify.isChecked()
        s.retention.keep = self.keep.value()
        s.retention.grace_days = self.grace.value()
        s.extra_module_dirs = self.module_dirs.values()
        s.steam_roots = self.steam_roots.values()
        self._store_override()
        for mid, path in self._overrides.items():
            ov = dict(s.module_overrides.get(mid) or {})
            if path:
                ov["save_dir"] = path
            else:
                ov.pop("save_dir", None)
            if ov:
                s.module_overrides[mid] = ov
            else:
                s.module_overrides.pop(mid, None)
        return s

    def apply(self) -> bool:
        """Save the settings through the service. Returns False on error."""
        try:
            self.service.update_settings(self.collect())
        except Exception as e:
            self.show_error(e)
            return False
        self.applied = True
        self._fill_libraries()
        self._update_preview()
        return True

    def _ok(self) -> None:
        if self.apply():
            self.accept()

    def reload_modules(self) -> None:
        """Apply the module folders, then reload all modules."""
        if not self.apply():
            return
        try:
            self.service.reload_modules()
        except Exception as e:
            self.show_error(e)
            return
        self._fill_modules()
        current = self.override_module.currentData()
        self.override_module.blockSignals(True)
        self.override_module.clear()
        for m in self.service.modules():
            self.override_module.addItem(m.display_name, m.id)
        idx = self.override_module.findData(current)
        self.override_module.setCurrentIndex(max(idx, 0))
        self.override_module.blockSignals(False)
        self._override_mid = None
        self._switch_override()
        self.applied = True
