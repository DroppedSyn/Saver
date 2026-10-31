import copy
import uuid

from saver.core.models import (
    BACKUP_ID_RE,
    BackupKind,
    BackupRecord,
    Event,
    EventType,
    FileEntry,
    RetentionState,
    content_hash,
    is_valid_backup_id,
    new_backup_id,
)

RECORD = {
    "id": "6f1c2d3e-4b5a-4c7d-9e8f-0a1b2c3d4e5f",
    "module_id": "my_summer_car",
    "module_version": "1.0.0",
    "location_id": "default",
    "location_path": "/x/My Summer Car",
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
    "file_count": 1,
    "content_hash": "sha256:abc",
    "files": [
        {
            "path": "defaultES2File.txt",
            "size": 64194,
            "sha256": "00",
            "mtime": "2026-10-31T19:21:58Z",
            "role": "save",
            "restore_default": True,
        }
    ],
    "game_meta": {"money": {"label": "Money", "value": 2736.99, "display": "2,736.99 mk"}},
    "meta_errors": [],
    "starred": False,
    "starred_at": None,
    "retention": {"state": "active", "marked_at": None, "delete_after": None},
}


def test_record_roundtrip() -> None:
    r = BackupRecord.from_dict(copy.deepcopy(RECORD))
    assert r.kind is BackupKind.MANUAL
    assert r.retention.state is RetentionState.ACTIVE
    assert r.files[0].path == "defaultES2File.txt"
    assert r.to_dict() == RECORD


def test_unknown_keys_preserved() -> None:
    d = copy.deepcopy(RECORD)
    d["future_field"] = [1, 2]
    d["files"][0]["future_file_key"] = "x"
    d["retention"]["future_ret"] = 1
    r = BackupRecord.from_dict(d)
    assert r.extra == {"future_field": [1, 2]}
    assert r.to_dict() == d


def test_event_roundtrip() -> None:
    d = {"ts": "2026-10-31T19:30:00Z", "type": "star", "backup_id": "x", "details": {}}
    e = Event.from_dict(d)
    assert e.type is EventType.STAR
    assert e.to_dict() == d


def test_content_hash_order_and_mtime_independent() -> None:
    a = FileEntry("a.txt", 1, "11", "2026-01-01T00:00:00Z", "save", True)
    b = FileEntry("b.txt", 2, "22", "2026-01-01T00:00:00Z", "save", True)
    b2 = FileEntry("b.txt", 2, "22", "2027-01-01T00:00:00Z", "other", False)
    assert content_hash([a, b]) == content_hash([b2, a])
    assert content_hash([a, b]).startswith("sha256:")
    c = FileEntry("b.txt", 2, "23", "2026-01-01T00:00:00Z", "save", True)
    assert content_hash([a, b]) != content_hash([a, c])


def test_new_backup_id_is_uuid4(monkeypatch) -> None:
    bid = new_backup_id()
    assert BACKUP_ID_RE.match(bid) and uuid.UUID(bid).version == 4
    a, b = uuid.UUID(int=1, version=4), uuid.UUID(int=2, version=4)
    seq = iter([a, a, b])
    monkeypatch.setattr("uuid.uuid4", lambda: next(seq))
    assert new_backup_id([str(a)]) == str(b)


def test_legacy_ids_still_valid() -> None:
    assert is_valid_backup_id("20261031T193000Z-a1b2c3")
    assert is_valid_backup_id(new_backup_id())
    assert not is_valid_backup_id("nope")
    assert not is_valid_backup_id("6F1C2D3E-4B5A-4C7D-9E8F-0A1B2C3D4E5F")  # uppercase rejected
    assert not is_valid_backup_id("6f1c2d3e-4b5a-1c7d-9e8f-0a1b2c3d4e5f")  # not version 4
