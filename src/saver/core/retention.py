"""Retention (§12): keep the newest N unstarred backups per location; mark the rest, purge later."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from saver.core.clock import iso, parse_iso
from saver.core.models import BackupRecord, RetentionState


@dataclass(slots=True)
class RetentionDecision:
    mark: list[tuple[str, str]] = field(default_factory=list)  # (backup_id, delete_after iso)
    unmark: list[tuple[str, str]] = field(default_factory=list)  # (backup_id, reason)
    purge: list[str] = field(default_factory=list)

    @property
    def empty(self) -> bool:
        """True if nothing changes."""
        return not (self.mark or self.unmark or self.purge)


def decide(
    records: list[BackupRecord], now: datetime, keep: int, grace_days: int
) -> RetentionDecision:
    """Pure retention policy (§12.1), applied per (module_id, location_id) group."""
    decision = RetentionDecision()
    groups: dict[tuple[str, str], list[BackupRecord]] = {}
    for r in records:
        groups.setdefault((r.module_id, r.location_id), []).append(r)
    delete_after = iso(now + timedelta(days=grace_days))
    for key in sorted(groups):
        group = groups[key]
        for r in group:
            if r.starred and r.retention.state == RetentionState.MARKED:
                decision.unmark.append((r.id, "starred"))
        pool = sorted((r for r in group if not r.starred), key=lambda r: (r.created_at, r.id))
        pool.reverse()
        for idx, r in enumerate(pool):
            marked = r.retention.state == RetentionState.MARKED
            if idx < keep:
                if marked:
                    decision.unmark.append((r.id, "within_keep"))
            elif not marked:
                decision.mark.append((r.id, delete_after))
            elif r.retention.delete_after is None or parse_iso(r.retention.delete_after) <= now:
                decision.purge.append(r.id)
    return decision
