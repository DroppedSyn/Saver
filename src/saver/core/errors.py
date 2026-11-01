"""Exception hierarchy (§5.6): user-presentable messages with optional hints."""


class SaverError(Exception):
    """Base. Carries a user-presentable message and optional hint."""

    def __init__(self, message: str, *, hint: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.hint = hint

    def __str__(self) -> str:
        return self.message

    def full_text(self) -> str:
        """Message plus hint (if any), for display."""
        return f"{self.message}\n{self.hint}" if self.hint else self.message


class ConfigError(SaverError):
    """Bad configuration or environment."""


class LockHeldError(SaverError):
    """Another Saver instance holds the instance lock."""

    def __init__(self, message: str, *, holder_info: str = "", hint: str | None = None) -> None:
        super().__init__(message, hint=hint)
        self.holder_info = holder_info


class LedgerError(SaverError):
    """Unreadable or invalid ledger."""


class LedgerRecoveredWarning(Warning):
    """The ledger was loaded from its .bak copy (surfaced, not raised)."""


class StorageError(SaverError):
    """Archive read/write failure."""


class IntegrityError(StorageError):
    """SHA mismatch, missing member or unsafe member."""


class ModuleNotLoadedError(SaverError):
    """The requested game module is not loaded."""


class LocationNotFoundError(SaverError):
    """The requested save location does not exist."""


class MissingRequiredFilesError(SaverError):
    """Required save files are missing."""

    def __init__(self, missing: list[str], *, hint: str | None = None) -> None:
        super().__init__(f"Required save files are missing: {', '.join(missing)}", hint=hint)
        self.missing = list(missing)


class SaveChangingError(SaverError):
    """The source kept changing during the snapshot."""


class GameRunningError(SaverError):
    """The game is running, so the operation is blocked."""


class BackupNotFoundError(SaverError):
    """No backup with that id."""


class AmbiguousIdError(SaverError):
    """A backup id prefix matches more than one backup."""


class DuplicateBackupError(SaverError):
    """An identical backup already exists."""

    def __init__(self, existing_id: str, *, hint: str | None = None) -> None:
        super().__init__(f"The save is identical to existing backup {existing_id}", hint=hint)
        self.existing_id = existing_id


class StarredBackupError(SaverError):
    """Deleting a starred backup requires force."""


class TweakError(SaverError):
    """A save tweak couldn't be applied (the live save is unchanged)."""


class RestoreError(SaverError):
    """A restore failed. Records what was already replaced and the pre-restore backup id."""

    def __init__(
        self,
        message: str,
        *,
        replaced: list[str] | None = None,
        pre_restore_id: str | None = None,
        hint: str | None = None,
    ) -> None:
        super().__init__(message, hint=hint)
        self.replaced = list(replaced or [])
        self.pre_restore_id = pre_restore_id
