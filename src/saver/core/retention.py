"""Retention (§12): keep the newest N unstarred backups per location; mark the rest, purge later."""

from dataclasses import dataclass, field


@dataclass(slots=True)
class RetentionDecision:
    mark: list[tuple[str, str]] = field(default_factory=list)  # (backup_id, delete_after iso)
    unmark: list[tuple[str, str]] = field(default_factory=list)  # (backup_id, reason)
    purge: list[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        """True if nothing changes."""
        return not (self.mark or self.unmark or self.purge)
