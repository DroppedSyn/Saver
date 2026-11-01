"""Restore dialog (§15.4): file checklist, back-up-current checkbox, live game-running check."""

from collections.abc import Callable

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFont
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from saver.core.engine import RestorePlan
from saver.core.models import BackupKind
from uikit import theme
from uikit.formatting import human_size, local_time
from uikit.widgets import SectionTitle

CHECKBOX_TEXT = "Backup current save, which will be overwritten?"
CAUTION_TEXT = "⚠ Your current save will be overwritten without a backup."
EMPTY_TOOLTIP = "Nothing to back up, the save folder is empty"


def _badge(differs: bool | None, exists: bool) -> str:
    if not exists:
        return "new"
    return "differs" if differs else "same"


class RestoreDialog(QDialog):
    """Pure view over a RestorePlan. `is_running` (if given) is polled every timer_ms."""

    def __init__(
        self,
        plan: RestorePlan,
        game_name: str,
        is_running: Callable[[], bool] | None = None,
        parent: QWidget | None = None,
        timer_ms: int = 2000,
    ) -> None:
        super().__init__(parent)
        self.plan = plan
        rec = self.plan.backup
        self.setWindowTitle("Restore backup")
        self.setStyleSheet(theme.indicator_css())
        self.setMinimumWidth(620)
        self._game = game_name
        self._is_running = is_running
        self._can_check_running = is_running is not None
        self._running_text = f"Close {self._game} before restoring"
        self._static_blockers = [b for b in self.plan.blockers if b != self._running_text]
        self._running = self.plan.game_running

        lay = QVBoxLayout(self)
        title = rec.label or "(no label)"
        kind = {
            BackupKind.PRE_RESTORE: "Pre-restore backup",
            BackupKind.PRE_TWEAK: "Pre-tweak backup",
        }.get(rec.kind, "Manual backup")
        head = QLabel(title)
        theme.style_font(head, scale=1.35, weight=QFont.Weight.Bold)
        lay.addWidget(head)
        sub = QLabel(f"{kind} · {local_time(rec.created_at)}")
        theme.make_muted(sub)
        lay.addWidget(sub)
        meta = " · ".join(
            f"{m.get('label', k)}: {m.get('display', m.get('value'))}"
            for k, m in rec.game_meta.items()
            if k in ("money", "days_passed")
        )
        if meta:
            lay.addWidget(QLabel(meta))
        self.restore_button_css = theme.primary_button_css("QPushButton#primaryAction")
        lay.addSpacing(4)
        lay.addWidget(SectionTitle("Restore into"))
        target = QLabel(str(self.plan.target or "(save folder not found)"))
        target.setWordWrap(True)
        theme.set_color(target, theme.muted())
        target.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        lay.addWidget(target)

        lay.addSpacing(4)
        lay.addWidget(SectionTitle("Files to restore"))
        self.files = QTreeWidget()
        self.files.setAlternatingRowColors(True)
        theme.apply_soft_selection(self.files)
        self.files.setHeaderLabels(["File", "Size", "Role", "vs. current save"])
        self.files.setRootIsDecorated(False)
        self.items: dict[str, QTreeWidgetItem] = {}
        for f in self.plan.files:
            item = QTreeWidgetItem(
                [f.path, human_size(f.size), f.role, _badge(f.differs, f.exists_in_target)]
            )
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(
                0, Qt.CheckState.Checked if f.restore_default else Qt.CheckState.Unchecked
            )
            item.setTextAlignment(1, Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            for col in (1, 2):
                item.setForeground(col, theme.muted())
            badge = item.text(3)
            item.setForeground(
                3,
                theme.WARN
                if badge == "differs"
                else theme.accent()
                if badge == "new"
                else theme.muted(),
            )
            self.files.addTopLevelItem(item)
            self.items[f.path] = item
        hdr = self.files.header()
        hdr.setStretchLastSection(False)
        hdr.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in range(1, 4):
            hdr.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.files.itemChanged.connect(lambda *_: self._update())
        lay.addWidget(self.files)

        links = QHBoxLayout()
        self.select_links = QLabel(
            '<a href="all">Select all</a> · <a href="defaults">Defaults</a> · '
            '<a href="none">None</a>'
        )
        self.select_links.linkActivated.connect(self.select)
        links.addWidget(self.select_links)
        links.addStretch(1)
        lay.addLayout(links)

        self.backup_box = QCheckBox(CHECKBOX_TEXT)
        if self.plan.target_has_files:
            self.backup_box.setChecked(True)
        else:
            self.backup_box.setChecked(False)
            self.backup_box.setEnabled(False)
            self.backup_box.setToolTip(EMPTY_TOOLTIP)
        self.backup_box.toggled.connect(lambda *_: self._update())
        lay.addWidget(self.backup_box)
        self.caution = QLabel(CAUTION_TEXT)
        theme.set_color(self.caution, theme.DANGER)
        theme.style_font(self.caution, weight=QFont.Weight.DemiBold)
        lay.addWidget(self.caution)

        self.warnings_label = QLabel()
        self.warnings_label.setWordWrap(True)
        theme.set_color(self.warnings_label, theme.WARN)
        lay.addWidget(self.warnings_label)
        self.blockers_label = QLabel()
        self.blockers_label.setWordWrap(True)
        theme.set_color(self.blockers_label, theme.DANGER)
        theme.style_font(self.blockers_label, weight=QFont.Weight.DemiBold)
        lay.addWidget(self.blockers_label)
        self.warnings_label.setText("\n".join(f"⚠ {w}" for w in self.plan.warnings))
        self.warnings_label.setVisible(bool(self.plan.warnings))

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Cancel)
        self.restore_button = buttons.addButton("Restore", QDialogButtonBox.ButtonRole.AcceptRole)
        self.restore_button.setObjectName("primaryAction")
        self.restore_button.setStyleSheet(self.restore_button_css)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)

        self.timer = QTimer(self)
        self.timer.setInterval(timer_ms)
        self.timer.timeout.connect(self.recheck_running)
        if self._can_check_running:
            self.timer.start()
        self._update()

    # ---- state -------------------------------------------------------------------------------

    def blockers(self) -> list[str]:
        """Current blockers (static ones from the plan plus the live game-running check)."""
        return self._static_blockers + ([self._running_text] if self._running else [])

    def recheck_running(self) -> None:
        """Re-check whether the game is running (called by the timer)."""
        if self._is_running is None:
            return
        try:
            self._running = bool(self._is_running())
        except Exception:
            return
        self._update()

    def selected_files(self) -> list[str]:
        """Ticked file paths."""
        return [p for p, it in self.items.items() if it.checkState(0) == Qt.CheckState.Checked]

    def backup_current(self) -> bool:
        """Whether to back up the current save first."""
        return self.backup_box.isEnabled() and self.backup_box.isChecked()

    def select(self, which: str) -> None:
        """'all' | 'defaults' | 'none'."""
        defaults = {f.path for f in self.plan.files if f.restore_default}
        for p, it in self.items.items():
            on = which == "all" or (which == "defaults" and p in defaults)
            it.setCheckState(0, Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
        self._update()

    def _update(self) -> None:
        blockers = self.blockers()
        self.blockers_label.setText("\n".join(f"⛔ {b}" for b in blockers))
        self.blockers_label.setVisible(bool(blockers))
        self.caution.setVisible(self.backup_box.isEnabled() and not self.backup_box.isChecked())
        self.restore_button.setEnabled(not blockers and bool(self.selected_files()))
