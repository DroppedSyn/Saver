"""Save tweaks dialog: one checkbox per module-defined tweak, applied after an automatic backup."""

from PySide6.QtWidgets import QWidget

from saver.core.engine import TweakState
from uikit.dialogs import CheckItem, CheckListDialog

BACKUP_NOTE = "Saver backs up the current save first, so you can undo this with a restore."
UNAVAILABLE = "not found in this save"


class TweaksDialog(CheckListDialog):
    """Pure view over the module's tweak states. `changes()` returns only what the user flipped."""

    def __init__(
        self,
        game_name: str,
        states: list[TweakState],
        game_running: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            f"Save tweaks · {game_name}",
            [CheckItem(t.tweak_id, t.label, t.value, t.description) for t in states],
            heading="Change the current save",
            note=BACKUP_NOTE,
            blocked=(
                f"Close {game_name} first. It would overwrite the change when it saves."
                if game_running
                else ""
            ),
            ok_text="Apply",
            unavailable_text=UNAVAILABLE,
            parent=parent,
        )
        self.running_label = self.blocked_label
