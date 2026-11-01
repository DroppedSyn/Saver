"""Save tweaks dialog: one checkbox per module-defined tweak, applied after an automatic backup."""

from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QDialogButtonBox,
    QLabel,
    QVBoxLayout,
    QWidget,
)

from saver.core.engine import TweakState
from uikit import theme
from uikit.widgets import SectionTitle

BACKUP_NOTE = "Saver backs up the current save first, so you can undo this with a restore."
UNAVAILABLE = "not found in this save"


class TweaksDialog(QDialog):
    """Pure view over the module's tweak states. `changes()` returns only what the user flipped."""

    def __init__(
        self,
        game_name: str,
        states: list[TweakState],
        game_running: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Save tweaks · {game_name}")
        self.setMinimumWidth(460)
        self.setStyleSheet(theme.indicator_css())
        self._states = states
        self._running = game_running
        lay = QVBoxLayout(self)
        lay.addWidget(SectionTitle("Change the current save"))
        self.boxes: dict[str, QCheckBox] = {}
        for t in states:
            box = QCheckBox(t.label if t.value is not None else f"{t.label} ({UNAVAILABLE})")
            box.setChecked(bool(t.value))
            box.setEnabled(t.value is not None and not game_running)
            box.setToolTip(t.description)
            box.toggled.connect(self._update)
            lay.addWidget(box)
            self.boxes[t.tweak_id] = box
            if t.description:
                desc = QLabel(t.description)
                desc.setWordWrap(True)
                desc.setContentsMargins(24, 0, 0, 4)
                theme.make_muted(desc)
                lay.addWidget(desc)
        lay.addSpacing(6)
        note = QLabel(BACKUP_NOTE)
        note.setWordWrap(True)
        theme.make_muted(note)
        lay.addWidget(note)
        self.running_label = QLabel(
            f"⚠ Close {game_name} first. It would overwrite the change when it saves."
        )
        self.running_label.setWordWrap(True)
        theme.set_color(self.running_label, theme.WARN)
        self.running_label.setVisible(game_running)
        lay.addWidget(self.running_label)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText("Apply")
        ok.setObjectName("primaryAction")
        ok.setStyleSheet(theme.primary_button_css("QPushButton#primaryAction"))
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        lay.addWidget(buttons)
        self.ok_button = ok
        self._update()

    def changes(self) -> dict[str, bool]:
        """Tweaks whose checkbox differs from the save's current value."""
        return {
            t.tweak_id: self.boxes[t.tweak_id].isChecked()
            for t in self._states
            if t.value is not None and self.boxes[t.tweak_id].isChecked() != t.value
        }

    def _update(self) -> None:
        self.ok_button.setEnabled(bool(self.changes()) and not self._running)
