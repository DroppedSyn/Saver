"""The ledger: one JSON file holding every backup record and event (§6.4-6.6)."""

import json
import logging
import shutil
from collections.abc import Callable
from pathlib import Path, PurePosixPath
from typing import Any

import saver
from saver.core.clock import Clock, SystemClock, iso
from saver.core.errors import BackupNotFoundError, LedgerError
from saver.core.fsutil import atomic_write_json, guard_write
from saver.core.models import (
    BackupKind,
    BackupRecord,
    Event,
    EventType,
    RetentionState,
    is_valid_backup_id,
)

log = logging.getLogger("saver.ledger")

CURRENT_SCHEMA = 1
MIGRATIONS: dict[int, Callable[[dict], dict]] = {}
_TOP_KEYS = ("schema_version", "app_version", "updated_at", "backups", "events")

_STR = (str,)
_OPT_STR = (str, type(None))
_INT = (int,)
_RECORD_TYPES: dict[str, tuple[type, ...]] = {
    "id": _STR,
    "module_id": _STR,
    "module_version": _STR,
    "location_id": _STR,
    "location_path": _STR,
    "kind": _STR,
    "pre_restore_for": _OPT_STR,
    "label": _STR,
    "notes": _STR,
    "created_at": _STR,
    "source_newest_mtime": _OPT_STR,
    "host": _STR,
    "app_version": _STR,
    "archive": _STR,
    "archive_size": _INT,
    "total_size": _INT,
    "file_count": _INT,
    "content_hash": _STR,
    "files": (list,),
    "game_meta": (dict,),
    "meta_errors": (list,),
    "starred": (bool,),
    "starred_at": _OPT_STR,
    "retention": (dict,),
}
_FILE_TYPES: dict[str, tuple[type, ...]] = {
    "path": _STR,
    "size": _INT,
    "sha256": _STR,
    "mtime": _STR,
    "role": _STR,
    "restore_default": (bool,),
}


def _type_ok(value: Any, types: tuple[type, ...]) -> bool:
    if isinstance(value, bool) and bool not in types:
        return False
    return isinstance(value, types)


def migrate(data: dict) -> dict:
    """Upgrade ledger data to CURRENT_SCHEMA by applying registered migration steps."""
    version = data.get("schema_version")
    if not isinstance(version, int) or isinstance(version, bool):
        raise ValueError("schema_version is missing or not an integer")
    if version > CURRENT_SCHEMA:
        raise LedgerError(
            "ledger was written by a newer Saver",
            hint=f"ledger schema {version} > supported {CURRENT_SCHEMA}; update Saver",
        )
    while version < CURRENT_SCHEMA:
        step = MIGRATIONS.get(version)
        if step is None:
            raise LedgerError(
                f"No ledger migration from schema {version}",
                hint="Update Saver to a newer version.",
            )
        data = step(data)
        new_version = data.get("schema_version")
        if not isinstance(new_version, int) or new_version <= version:
            raise LedgerError(f"ledger migration from schema {version} did not advance")
        version = new_version
    return data


def validate(data: Any) -> list[str]:
    """Return a list of problems with ledger data (empty means valid)."""
    if not isinstance(data, dict):
        return ["top level is not an object"]
    problems: list[str] = []
    if not isinstance(data.get("backups"), list):
        problems.append("backups is not a list")
    if not isinstance(data.get("events"), list):
        problems.append("events is not a list")
    for key in ("app_version", "updated_at"):
        if key in data and not isinstance(data[key], str):
            problems.append(f"{key} is not a string")
    if problems:
        return problems
    seen: set[str] = set()
    for i, rec in enumerate(data["backups"]):
        problems += [f"backups[{i}]: {p}" for p in _validate_record(rec)]
        if isinstance(rec, dict) and isinstance(rec.get("id"), str):
            if rec["id"] in seen:
                problems.append(f"backups[{i}]: duplicate id {rec['id']}")
            seen.add(rec["id"])
    for i, ev in enumerate(data["events"]):
        if not isinstance(ev, dict):
            problems.append(f"events[{i}]: not an object")
            continue
        if not isinstance(ev.get("ts"), str):
            problems.append(f"events[{i}]: ts is not a string")
        if ev.get("type") not in {t.value for t in EventType}:
            problems.append(f"events[{i}]: invalid type {ev.get('type')!r}")
        if not isinstance(ev.get("details", {}), dict):
            problems.append(f"events[{i}]: details is not an object")
    return problems


def validate_record(rec: Any) -> list[str]:
    """Problems with one backup record dict (empty means valid)."""
    return _validate_record(rec)


def _validate_record(rec: Any) -> list[str]:
    if not isinstance(rec, dict):
        return ["not an object"]
    problems = [f"missing key {k}" for k in BackupRecord.REQUIRED if k not in rec]
    for key, types in _RECORD_TYPES.items():
        if key in rec and not _type_ok(rec[key], types):
            problems.append(f"{key} has the wrong type")
    if problems:
        return problems
    if not is_valid_backup_id(rec["id"]):
        problems.append(f"invalid id {rec['id']!r}")
    if rec["kind"] not in {k.value for k in BackupKind}:
        problems.append(f"invalid kind {rec['kind']!r}")
    state = rec.get("retention", {}).get("state", "active")
    if state not in {s.value for s in RetentionState}:
        problems.append(f"invalid retention state {state!r}")
    arch = PurePosixPath(rec["archive"])
    if arch.is_absolute() or ".." in arch.parts or "\\" in rec["archive"]:
        problems.append(f"unsafe archive path {rec['archive']!r}")
    for j, f in enumerate(rec["files"]):
        if not isinstance(f, dict):
            problems.append(f"files[{j}]: not an object")
            continue
        for key, types in _FILE_TYPES.items():
            if key not in f:
                problems.append(f"files[{j}]: missing key {key}")
            elif not _type_ok(f[key], types):
                problems.append(f"files[{j}]: {key} has the wrong type")
    return problems


class Ledger:
    """In-memory ledger with atomic persistence."""

    def __init__(
        self,
        backups: list[BackupRecord] | None = None,
        events: list[Event] | None = None,
        extra: dict | None = None,
    ) -> None:
        self.backups: list[BackupRecord] = backups or []
        self.events: list[Event] = events or []
        self.extra: dict = extra or {}

    # ---- persistence -------------------------------------------------------------------------

    @classmethod
    def from_dict(cls, data: dict) -> Ledger:
        """Build a ledger from (validated, migrated) data."""
        return cls(
            backups=[BackupRecord.from_dict(r) for r in data["backups"]],
            events=[Event.from_dict(e) for e in data["events"]],
            extra={k: v for k, v in data.items() if k not in _TOP_KEYS},
        )

    @classmethod
    def _parse(cls, path: Path) -> Ledger:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("top level is not an object")
        data = migrate(data)
        problems = validate(data)
        if problems:
            raise ValueError("; ".join(problems[:5]))
        return cls.from_dict(data)

    @classmethod
    def load(cls, path: Path, clock: Clock | None = None) -> tuple[Ledger, list[str]]:
        """Load the ledger, recovering from .bak if needed; return (ledger, warnings)."""
        path = Path(path)
        bak = path.with_name(path.name + ".bak")
        clock = clock or SystemClock()
        if not path.exists():
            if not bak.exists():
                return cls(), []
            try:
                ledger = cls._parse(bak)
            except LedgerError:
                raise
            except (OSError, ValueError, KeyError, TypeError) as e:
                raise LedgerError(
                    f"{path.name} is missing and its backup copy is unreadable: {e}"
                ) from e
            msg = f"{path.name} missing; restored from backup copy"
            log.warning(msg)
            return ledger, [msg]
        try:
            return cls._parse(path), []
        except LedgerError:
            raise
        except (OSError, ValueError, KeyError, TypeError) as e:
            corrupt = path.with_name(f"{path.name}.corrupt-{clock.now():%Y%m%dT%H%M%SZ}")
            guard_write(corrupt)
            shutil.copy2(path, corrupt)
            log.error("ledger unreadable (%s); kept a copy as %s", e, corrupt.name)
            first_error = e
        hint = "Corrupt copies were kept as ledger.json.corrupt-*"
        if not bak.exists():
            raise LedgerError(f"{path.name} is unreadable: {first_error}", hint=hint)
        try:
            ledger = cls._parse(bak)
        except LedgerError:
            raise
        except (OSError, ValueError, KeyError, TypeError) as e:
            raise LedgerError(
                f"{path.name} and its backup copy are both unreadable: {first_error}; {e}",
                hint=hint,
            ) from e
        msg = (
            f"{path.name} was unreadable ({first_error}); restored from backup copy. "
            f"The damaged file was kept as {corrupt.name}"
        )
        log.warning(msg)
        return ledger, [msg]

    def to_dict(self, clock: Clock, app_version: str | None = None) -> dict[str, Any]:
        """Serialize (sorted newest first)."""
        self.sort()
        return {
            **self.extra,
            "schema_version": CURRENT_SCHEMA,
            "app_version": app_version or saver.__version__,
            "updated_at": iso(clock.now()),
            "backups": [r.to_dict() for r in self.backups],
            "events": [e.to_dict() for e in self.events],
        }

    def save(self, path: Path, clock: Clock, app_version: str | None = None) -> None:
        """Write the ledger atomically, rotating the previous file to .bak."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(path, self.to_dict(clock, app_version), backup_suffix=".bak")

    # ---- access ------------------------------------------------------------------------------

    def sort(self) -> None:
        """Sort backups newest first (created_at, then id, descending)."""
        self.backups.sort(key=lambda r: (r.created_at, r.id), reverse=True)

    def get(self, backup_id: str) -> BackupRecord:
        """The record with this id, or BackupNotFoundError."""
        for r in self.backups:
            if r.id == backup_id:
                return r
        raise BackupNotFoundError(
            f"No backup with id {backup_id}",
            hint="Run 'saver list' to see backup ids (a unique prefix of 4+ characters works).",
        )

    def has(self, backup_id: str) -> bool:
        """True if a record with this id exists."""
        return any(r.id == backup_id for r in self.backups)

    def add(self, rec: BackupRecord) -> None:
        """Add a record (ids must be unique)."""
        if self.has(rec.id):
            raise LedgerError(f"duplicate backup id {rec.id}")
        self.backups.append(rec)
        self.sort()

    def remove(self, backup_id: str) -> BackupRecord:
        """Remove and return a record."""
        rec = self.get(backup_id)
        self.backups.remove(rec)
        return rec

    def append_event(self, ev: Event) -> None:
        """Append an event to the history."""
        self.events.append(ev)

    def group(self, module_id: str, location_id: str) -> list[BackupRecord]:
        """Records of one (module, location), newest first."""
        recs = [
            r for r in self.backups if r.module_id == module_id and r.location_id == location_id
        ]
        return sorted(recs, key=lambda r: (r.created_at, r.id), reverse=True)
