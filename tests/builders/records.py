"""Builders for BackupRecord test data."""

from datetime import UTC, datetime, timedelta
from typing import Any

from saver.core.models import BackupRecord, FileEntry, content_hash

BASE = datetime(2026, 10, 31, 19, 30, tzinfo=UTC)


def example_record_dict() -> dict[str, Any]:
    """The full example record from plan §6.4 (with concrete hashes)."""
    files = [
        {
            "path": "defaultES2File.txt",
            "size": 64194,
            "sha256": "a" * 64,
            "mtime": "2026-10-31T19:21:58Z",
            "role": "save",
            "restore_default": True,
        }
    ]
    return {
        "id": "6f1c2d3e-4b5a-4c7d-9e8f-0a1b2c3d4e5f",
        "module_id": "my_summer_car",
        "module_version": "1.0.0",
        "location_id": "default",
        "location_path": (
            "/mnt/peripheralSSD/SteamLibrary/steamapps/compatdata/516750/pfx/drive_c/users/"
            "steamuser/AppData/LocalLow/Amistech/My Summer Car"
        ),
        "kind": "manual",
        "pre_restore_for": None,
        "label": "Before first drive to Peräjärvi",
        "notes": "",
        "created_at": "2026-10-31T19:30:00Z",
        "source_newest_mtime": "2026-10-31T19:22:04Z",
        "host": "cachyos",
        "app_version": "0.1.0",
        "archive": "backups/my_summer_car/default/6f1c2d3e-4b5a-4c7d-9e8f-0a1b2c3d4e5f.tar.zst",
        "archive_size": 412345,
        "total_size": 1789013,
        "file_count": 6,
        "content_hash": content_hash([FileEntry.from_dict(f) for f in files]),
        "files": files,
        "game_meta": {
            "money": {"label": "Money", "value": 2736.99, "display": "2,736.99 mk"},
            "days_passed": {"label": "Days passed", "value": 1, "display": "1"},
        },
        "meta_errors": [],
        "starred": False,
        "starred_at": None,
        "retention": {"state": "active", "marked_at": None, "delete_after": None},
    }


def make_record(
    n: int = 0,
    *,
    module_id: str = "my_summer_car",
    location_id: str = "default",
    minutes: int | None = None,
    **overrides: Any,
) -> BackupRecord:
    """A valid record; n shifts created_at (n minutes, unless minutes=) and sets the id suffix."""
    created = BASE + timedelta(minutes=n if minutes is None else minutes)
    bid = f"00000000-0000-4000-8000-{n:012x}"
    d = example_record_dict()
    d.update(
        id=bid,
        module_id=module_id,
        location_id=location_id,
        created_at=created.strftime("%Y-%m-%dT%H:%M:%SZ"),
        archive=f"backups/{module_id}/{location_id}/{bid}.tar.zst",
    )
    d.update(overrides)
    return BackupRecord.from_dict(d)
