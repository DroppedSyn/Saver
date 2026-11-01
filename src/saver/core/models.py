"""Data model (§6.1-6.3) with dict round-tripping that preserves unknown keys."""

import hashlib
import re
import uuid
from collections.abc import Iterable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

# Backup ids are random UUID4s (lowercase, hyphenated).
BACKUP_ID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$")
# Ids written by Saver 0.2.0 before the switch to UUID4 (still accepted when loading).
LEGACY_BACKUP_ID_RE = re.compile(r"^\d{8}T\d{6}Z-[0-9a-f]{6}$")


class BackupKind(StrEnum):
    MANUAL = "manual"
    PRE_RESTORE = "pre_restore"
    PRE_TWEAK = "pre_tweak"


class RetentionState(StrEnum):
    ACTIVE = "active"
    MARKED = "marked"


class EventType(StrEnum):
    BACKUP = "backup"
    RESTORE = "restore"
    DELETE = "delete"
    MARK = "mark"
    UNMARK = "unmark"
    PURGE = "purge"
    STAR = "star"
    UNSTAR = "unstar"
    EDIT = "edit"
    INTEGRITY = "integrity"
    ADOPT = "adopt"
    TWEAK = "tweak"


def _pop_extra(d: dict, known: Iterable[str]) -> dict:
    known = set(known)
    return {k: v for k, v in d.items() if k not in known}


@dataclass(slots=True)
class FileEntry:
    path: str
    size: int
    sha256: str
    mtime: str
    role: str
    restore_default: bool
    extra: dict = field(default_factory=dict)

    _KEYS = ("path", "size", "sha256", "mtime", "role", "restore_default")

    def to_dict(self) -> dict[str, Any]:
        """Serialize."""
        return {**self.extra, **{k: getattr(self, k) for k in self._KEYS}}

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> FileEntry:
        """Deserialize."""
        return cls(**{k: d[k] for k in cls._KEYS}, extra=_pop_extra(d, cls._KEYS))


@dataclass(slots=True)
class Retention:
    state: RetentionState = RetentionState.ACTIVE
    marked_at: str | None = None
    delete_after: str | None = None
    extra: dict = field(default_factory=dict)

    _KEYS = ("state", "marked_at", "delete_after")

    def to_dict(self) -> dict[str, Any]:
        """Serialize."""
        return {
            **self.extra,
            "state": str(self.state),
            "marked_at": self.marked_at,
            "delete_after": self.delete_after,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Retention:
        """Deserialize."""
        return cls(
            state=RetentionState(d.get("state", "active")),
            marked_at=d.get("marked_at"),
            delete_after=d.get("delete_after"),
            extra=_pop_extra(d, cls._KEYS),
        )


@dataclass(slots=True)
class BackupRecord:
    id: str
    module_id: str
    module_version: str
    location_id: str
    location_path: str
    kind: BackupKind
    pre_restore_for: str | None
    label: str
    notes: str
    created_at: str
    source_newest_mtime: str | None
    host: str
    app_version: str
    archive: str
    archive_size: int
    total_size: int
    file_count: int
    content_hash: str
    files: list[FileEntry]
    game_meta: dict[str, dict]
    meta_errors: list[str]
    starred: bool = False
    starred_at: str | None = None
    retention: Retention = field(default_factory=Retention)
    extra: dict = field(default_factory=dict)

    _SIMPLE = (
        "id",
        "module_id",
        "module_version",
        "location_id",
        "location_path",
        "pre_restore_for",
        "label",
        "notes",
        "created_at",
        "source_newest_mtime",
        "host",
        "app_version",
        "archive",
        "archive_size",
        "total_size",
        "file_count",
        "content_hash",
        "game_meta",
        "meta_errors",
        "starred",
        "starred_at",
    )
    KEYS = (*_SIMPLE, "kind", "files", "retention")
    REQUIRED = tuple(k for k in KEYS if k not in ("starred", "starred_at", "retention"))

    def to_dict(self) -> dict[str, Any]:
        """Serialize, merging unknown keys back in."""
        d = {**self.extra, **{k: getattr(self, k) for k in self._SIMPLE}}
        d["kind"] = str(self.kind)
        d["files"] = [f.to_dict() for f in self.files]
        d["retention"] = self.retention.to_dict()
        return d

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> BackupRecord:
        """Deserialize; unknown keys go to extra."""
        simple = {k: d[k] for k in cls._SIMPLE if k in d}
        return cls(
            **simple,
            kind=BackupKind(d["kind"]),
            files=[FileEntry.from_dict(f) for f in d["files"]],
            retention=Retention.from_dict(d.get("retention") or {}),
            extra=_pop_extra(d, cls.KEYS),
        )

    @property
    def is_marked(self) -> bool:
        """True if retention has marked this backup for deletion."""
        return self.retention.state == RetentionState.MARKED


@dataclass(slots=True)
class Event:
    ts: str
    type: EventType
    backup_id: str | None
    details: dict = field(default_factory=dict)
    extra: dict = field(default_factory=dict)

    _KEYS = ("ts", "type", "backup_id", "details")

    def to_dict(self) -> dict[str, Any]:
        """Serialize."""
        return {
            **self.extra,
            "ts": self.ts,
            "type": str(self.type),
            "backup_id": self.backup_id,
            "details": self.details,
        }

    @classmethod
    def from_dict(cls, d: dict[str, Any]) -> Event:
        """Deserialize."""
        return cls(
            ts=d["ts"],
            type=EventType(d["type"]),
            backup_id=d.get("backup_id"),
            details=d.get("details") or {},
            extra=_pop_extra(d, cls._KEYS),
        )


def content_hash(files: Iterable[FileEntry]) -> str:
    """Duplicate-detection hash over (path, sha256) pairs, independent of mtimes (§6.3)."""
    text = "".join(f"{e.path}\0{e.sha256}\n" for e in sorted(files, key=lambda e: e.path))
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def is_valid_backup_id(bid: str) -> bool:
    """True for a UUID4 id, or a legacy timestamp id from Saver 0.2.0."""
    return bool(BACKUP_ID_RE.match(bid) or LEGACY_BACKUP_ID_RE.match(bid))


def new_backup_id(existing: Iterable[str] = ()) -> str:
    """A fresh random UUID4 backup id, unique among existing."""
    taken = set(existing)
    while True:
        bid = str(uuid.uuid4())
        if bid not in taken:
            return bid
