"""User flows (backup, restore, delete, settings, edit, tweaks) as small controllers.

Each flow talks to the window only through a FlowHost (a bundle of callables), runs service
calls off the UI thread, and reports via the host's prompter/status/changed callbacks.
`make_dialog` methods are the seams tests replace.
"""

import logging
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from PySide6.QtWidgets import QDialog, QWidget

from saver.core.engine import (
    AdoptReport,
    BackupResult,
    LocationStatus,
    RestoreResult,
    SaverService,
    TweakResult,
    TweakState,
)
from saver.core.errors import RestoreError, SaverError
from saver.core.models import BackupRecord
from saver.ui.dialogs.backup_dialog import BackupDialog
from saver.ui.dialogs.delete_dialog import DeleteDialog
from saver.ui.dialogs.restore_dialog import RestoreDialog
from saver.ui.dialogs.settings_dialog import SettingsDialog
from saver.ui.dialogs.tweaks_dialog import TweaksDialog
from uikit.formatting import human_size, local_time
from uikit.prompt import Prompter

log = logging.getLogger("saver.ui.flows")


@dataclass(slots=True)
class FlowHost:
    """What flows may use from the window."""

    service: SaverService
    parent: QWidget
    prompter: Prompter
    run: Callable[..., Any]  # run(fn, *args, on_done=, on_error=None, busy_text=, **kwargs)
    is_busy: Callable[[], bool]
    set_status: Callable[[str], None]
    show_error: Callable[[BaseException], None]
    changed: Callable[..., None]  # changed(select_id | None, status, *, relocate=False)


def restore_dialog_for(
    service: SaverService, backup_id: str, parent: QWidget | None = None, timer_ms: int = 2000
) -> RestoreDialog:
    """Build a RestoreDialog from the service (plan, game name, live running check)."""
    plan = service.restore_plan(backup_id)
    module_id = plan.backup.module_id
    try:
        module = service.get_module(module_id)
        name = module.display_name
        is_running = (lambda: service.is_game_running(module_id)) if module.process_names else None
    except SaverError:
        name, is_running = module_id, None
    return RestoreDialog(plan, name, is_running, parent, timer_ms)


class BackupFlow:
    def __init__(self, host: FlowHost) -> None:
        self.host = host

    def make_dialog(self, game_name: str, loc: LocationStatus) -> BackupDialog:
        """Create the backup dialog (tests replace this)."""
        return BackupDialog(game_name, loc, self.host.parent)

    def start(self, module_id: str, game_name: str, loc: LocationStatus) -> None:
        """Dialog → duplicate check → backup (§15.3)."""
        if self.host.is_busy():
            return
        dlg = self.make_dialog(game_name, loc)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        label, notes, star = dlg.values()
        self.run(module_id, loc.location_id, label, notes, star)

    def run(self, module_id: str, location_id: str, label: str, notes: str, star: bool) -> None:
        """Duplicate check, optional prompt, then create the backup (off the UI thread)."""
        h = self.host

        def after_check(dup: BackupRecord | None) -> None:
            if dup is not None:
                what = local_time(dup.created_at) + (f" ({dup.label})" if dup.label else "")
                if not h.prompter.ask(
                    "Identical backup exists",
                    f"This save is identical to the backup from {what}. "
                    "Create another copy anyway?",
                ):
                    h.set_status("Backup cancelled (identical to an existing backup)")
                    return
            h.run(
                h.service.create_backup,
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
            h.changed(r.id, f"Backup created · {human_size(r.archive_size)}", relocate=True)
            if res.warnings:
                h.prompter.message("info", "Backup created", "\n\n".join(res.warnings))

        h.run(
            h.service.check_duplicate,
            module_id,
            location_id,
            on_done=after_check,
            busy_text="Checking for an identical backup…",
        )


class RestoreFlow:
    def __init__(self, host: FlowHost) -> None:
        self.host = host

    def make_dialog(self, record: BackupRecord) -> RestoreDialog:
        """Create the restore dialog (tests replace this)."""
        return restore_dialog_for(self.host.service, record.id, self.host.parent)

    def start(self, record: BackupRecord) -> None:
        """Restore dialog → restore (§15.4)."""
        if self.host.is_busy():
            return
        try:
            dlg = self.make_dialog(record)
        except SaverError as e:
            self.host.show_error(e)
            return
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.run(record.id, dlg.selected_files(), dlg.backup_current())

    def run(self, backup_id: str, files: list[str], backup_current: bool) -> None:
        """Run a restore in the background and report the outcome."""
        h = self.host

        def done(res: RestoreResult) -> None:
            n = len(res.restored)
            if res.pre_restore_id:
                pre = h.service.get(res.pre_restore_id)
                text = (
                    f"Restored {n} files. Your previous save was kept as backup "
                    f"{local_time(pre.created_at)}."
                )
            else:
                text = f"Restored {n} files."
            h.changed(res.pre_restore_id or backup_id, text, relocate=True)
            h.prompter.message("info", "Restore finished", text)

        def failed(exc: BaseException) -> None:
            if not isinstance(exc, RestoreError):
                h.show_error(exc)
                return
            lines = [exc.message]
            if exc.replaced:
                lines.append("Files already replaced: " + ", ".join(exc.replaced))
            if exc.pre_restore_id:
                lines.append(f"Your previous save is in backup {exc.pre_restore_id}.")
            elif exc.hint:
                lines.append(exc.hint)
            h.changed(None, exc.message, relocate=True)
            h.prompter.message("critical", "Restore failed", "\n\n".join(lines))

        h.run(
            h.service.restore,
            backup_id,
            files,
            backup_current=backup_current,
            on_done=done,
            on_error=failed,
            busy_text="Restoring…",
        )


class DeleteFlow:
    def __init__(self, host: FlowHost) -> None:
        self.host = host

    def make_dialog(self, records: list[BackupRecord]) -> DeleteDialog:
        """Create the delete dialog (tests replace this)."""
        svc = self.host.service
        newest = set()
        for r in records:
            group = svc.backups(r.module_id, r.location_id)
            if group and group[0].id == r.id:
                newest.add(r.id)
        return DeleteDialog(records, newest, self.host.parent)

    def start(self, records: list[BackupRecord]) -> None:
        """Confirm, then delete (§15.5)."""
        if self.host.is_busy() or not records:
            return
        dlg = self.make_dialog(records)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        self.run([r.id for r in records], dlg.force_starred)

    def run(self, ids: list[str], force_starred: bool) -> None:
        """Delete backups in the background."""
        h = self.host

        def work() -> int:
            for bid in ids:
                h.service.delete_backup(bid, force_starred=force_starred)
            return len(ids)

        def failed(exc: BaseException) -> None:
            h.show_error(exc)
            h.changed(None, "Delete stopped")

        h.run(
            work,
            on_done=lambda n: h.changed(None, f"Deleted {n} backup(s)"),
            on_error=failed,
            busy_text="Deleting…",
        )

    def delete_marked(self) -> None:
        """Delete every backup marked for deletion now (after confirmation)."""
        h = self.host
        marked = h.service.retention_status().marked
        if not marked or h.is_busy():
            return
        if h.prompter.ask(
            "Delete marked backups",
            f"Delete all {len(marked)} backup(s) marked for deletion now? This cannot be undone.",
        ):
            self.run([r.id for r in marked], force_starred=False)


class SettingsFlow:
    def __init__(self, host: FlowHost, on_applied: Callable[[], None]) -> None:
        self.host = host
        self.on_applied = on_applied

    def make_dialog(self, tab: str) -> SettingsDialog:
        """Create the settings dialog (tests replace this)."""
        return SettingsDialog(self.host.service, self.host.parent, tab)

    def open(self, tab: str = "general") -> None:
        """Show settings; refresh the window if anything was applied."""
        if self.host.is_busy():
            return
        dlg = self.make_dialog(tab)
        dlg.exec()
        if getattr(dlg, "applied", False):
            self.on_applied()


class EditFlow:
    """Star/unstar and label/notes edits."""

    def __init__(self, host: FlowHost) -> None:
        self.host = host

    def toggle_star(self, record: BackupRecord) -> None:
        """Flip one backup's star."""
        self.set_starred([record], not record.starred)

    def star_selection(self, records: list[BackupRecord]) -> None:
        """Star all (or unstar all if every one is already starred)."""
        if records:
            self.set_starred(records, not all(r.starred for r in records))

    def set_starred(self, records: list[BackupRecord], starred: bool) -> None:
        """Set the star on several backups in the background."""
        h = self.host
        if h.is_busy() or not records:
            return
        ids = [r.id for r in records]

        def work() -> None:
            for bid in ids:
                h.service.set_starred(bid, starred)

        word = "Starred" if starred else "Unstarred"
        status = word if len(ids) == 1 else f"{word} {len(ids)} backup(s)"
        h.run(
            work,
            on_done=lambda _: h.changed(ids[0] if len(ids) == 1 else None, status),
            busy_text="Starring…" if starred else "Unstarring…",
        )

    def save_text(self, backup_id: str, label: str, notes: str) -> bool:
        """Save label/notes (a quick ledger write on the UI thread)."""
        try:
            self.host.service.update_backup(backup_id, label=label, notes=notes)
        except SaverError as e:
            self.host.show_error(e)
            return False
        self.host.set_status("Saved label and notes")
        return True


class AdoptFlow:
    """Import untracked archives (orphans) back into the ledger."""

    def __init__(self, host: FlowHost, on_done: Callable[[], None]) -> None:
        self.host = host
        self.on_done = on_done

    def run(self) -> None:
        """Adopt in the background and report what happened."""
        h = self.host
        if h.is_busy():
            return

        def done(rep: AdoptReport) -> None:
            lines = [f"Imported {len(rep.adopted)} backup(s)."]
            if rep.problems:
                lines.append("Skipped (left untouched):")
                lines += [f"• {path}: {reason}" for path, reason in rep.problems]
            self.on_done()
            h.changed(None, lines[0])
            kind = "warning" if rep.problems else "info"
            h.prompter.message(kind, "Import untracked archives", "\n".join(lines))

        h.run(h.service.adopt_orphans, on_done=done, busy_text="Importing archives…")


class TweaksFlow:
    """Module-defined save tweaks: dialog → automatic backup → change the live save."""

    def __init__(self, host: FlowHost) -> None:
        self.host = host

    def make_dialog(self, game_name: str, states: list[TweakState], running: bool) -> TweaksDialog:
        """Create the tweaks dialog (tests replace this)."""
        return TweaksDialog(game_name, states, running, self.host.parent)

    def start(self, module_id: str, game_name: str, loc: LocationStatus) -> None:
        """Read the tweaks, show the dialog, apply what the user changed."""
        h = self.host
        if h.is_busy():
            return
        try:
            states = h.service.tweaks(module_id, loc.location_id)
            running = h.service.is_game_running(module_id)
        except SaverError as e:
            h.show_error(e)
            return
        if not states:
            return
        dlg = self.make_dialog(game_name, states, running)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        changes = dlg.changes()
        if changes:
            self.run(module_id, loc.location_id, changes, {t.tweak_id: t.label for t in states})

    def run(
        self, module_id: str, location_id: str, changes: dict[str, bool], labels: dict[str, str]
    ) -> None:
        """Apply in the background and report the outcome."""
        h = self.host

        def done(res: TweakResult) -> None:
            if not res.changed:
                h.changed(None, "Nothing to change", relocate=True)
                return
            what = ", ".join(
                f"{labels.get(k, k)}: {'on' if v else 'off'}" for k, v in res.changed.items()
            )
            h.changed(res.pre_tweak_id, f"Save changed · {what}", relocate=True)
            h.prompter.message(
                "info",
                "Save changed",
                f"Changed {what}.\n\nYour previous save was kept as an automatic backup "
                "(“Before tweak”). Restore it to undo.",
            )

        def failed(exc: BaseException) -> None:
            h.show_error(exc)
            h.changed(None, "Save not changed", relocate=True)

        h.run(
            h.service.apply_tweaks,
            module_id,
            location_id,
            changes,
            on_done=done,
            on_error=failed,
            busy_text="Backing up and changing the save…",
        )


class Flows:
    """All flows for one window."""

    def __init__(
        self,
        host: FlowHost,
        on_settings_applied: Callable[[], None],
        on_adopted: Callable[[], None] = lambda: None,
    ) -> None:
        self.backup = BackupFlow(host)
        self.restore = RestoreFlow(host)
        self.delete = DeleteFlow(host)
        self.settings = SettingsFlow(host, on_settings_applied)
        self.edit = EditFlow(host)
        self.adopt = AdoptFlow(host, on_adopted)
        self.tweaks = TweaksFlow(host)
