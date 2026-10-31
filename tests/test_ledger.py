import json
from datetime import UTC, datetime
from pathlib import Path

import pytest

from saver.core import ledger as ledger_mod
from saver.core.clock import FrozenClock
from saver.core.errors import BackupNotFoundError, LedgerError
from saver.core.ledger import Ledger, validate
from saver.core.models import BackupRecord, Event, EventType
from tests.builders.records import example_record_dict, make_record

GOLDEN = Path(__file__).parent / "golden" / "ledger_v1.json"
CLOCK = FrozenClock(datetime(2026, 10, 31, 19, 30, tzinfo=UTC))


def _sample() -> Ledger:
    led = Ledger()
    led.add(BackupRecord.from_dict(example_record_dict()))
    led.append_event(
        Event(
            "2026-10-31T19:30:00Z",
            EventType.BACKUP,
            "6f1c2d3e-4b5a-4c7d-9e8f-0a1b2c3d4e5f",
            {"kind": "manual", "file_count": 6, "archive_size": 412345, "duration_ms": 850},
        )
    )
    return led


def test_golden(tmp_path: Path) -> None:
    p = tmp_path / "ledger.json"
    _sample().save(p, CLOCK, app_version="0.1.0")
    assert p.read_text(encoding="utf-8") == GOLDEN.read_text(encoding="utf-8")


def test_roundtrip_equality(tmp_path: Path) -> None:
    p = tmp_path / "ledger.json"
    led = _sample()
    led.add(make_record(5, starred=True, starred_at="2026-10-31T19:40:00Z"))
    led.save(p, CLOCK)
    loaded, warnings = Ledger.load(p)
    assert warnings == []
    assert [r.to_dict() for r in loaded.backups] == [r.to_dict() for r in led.backups]
    assert [e.to_dict() for e in loaded.events] == [e.to_dict() for e in led.events]


def test_unknown_keys_preserved(tmp_path: Path) -> None:
    p = tmp_path / "ledger.json"
    data = _sample().to_dict(CLOCK)
    data["future_top"] = {"x": 1}
    data["backups"][0]["future_rec"] = "y"
    p.write_text(json.dumps(data))
    led, _ = Ledger.load(p)
    led.save(p, CLOCK)
    out = json.loads(p.read_text())
    assert out["future_top"] == {"x": 1}
    assert out["backups"][0]["future_rec"] == "y"


def test_sort_order(tmp_path: Path) -> None:
    led = Ledger()
    for n in (3, 1, 7, 5):
        led.add(make_record(n))
    led.add(make_record(9, minutes=7))  # same created_at as n=7, higher id
    ids = [r.id for r in led.backups]
    assert ids == sorted(ids, reverse=True)
    assert led.backups[0].id.endswith("-000000000009")
    other = make_record(2, location_id="other")
    led.add(other)
    assert [r.id for r in led.group("my_summer_car", "other")] == [other.id]
    assert len(led.group("my_summer_car", "default")) == 5


def test_get_add_remove() -> None:
    led = Ledger()
    r = make_record(1)
    led.add(r)
    with pytest.raises(LedgerError):
        led.add(make_record(1))
    assert led.get(r.id) is r
    assert led.remove(r.id) is r
    with pytest.raises(BackupNotFoundError):
        led.get(r.id)


def test_missing_returns_empty(tmp_path: Path) -> None:
    led, w = Ledger.load(tmp_path / "ledger.json")
    assert led.backups == [] and led.events == [] and w == []


def test_corrupt_recovers_from_bak(tmp_path: Path) -> None:
    p = tmp_path / "ledger.json"
    led = _sample()
    led.save(p, CLOCK)
    led.add(make_record(3))
    led.save(p, CLOCK)  # .bak now holds the 1-record version
    p.write_text('{"schema_version": 1, "backups": [')  # hand-corrupted
    loaded, w = Ledger.load(p, CLOCK)
    assert len(loaded.backups) == 1
    assert "restored from backup copy" in w[0]
    corrupt = list(tmp_path.glob("ledger.json.corrupt-*"))
    assert len(corrupt) == 1
    assert corrupt[0].name == "ledger.json.corrupt-20261031T193000Z"
    assert corrupt[0].read_text().startswith('{"schema_version": 1, "backups": [')


def test_both_bad_raises(tmp_path: Path) -> None:
    p = tmp_path / "ledger.json"
    p.write_text("garbage")
    (tmp_path / "ledger.json.bak").write_text("also garbage")
    with pytest.raises(LedgerError) as ei:
        Ledger.load(p, CLOCK)
    assert "corrupt-*" in (ei.value.hint or "")
    assert list(tmp_path.glob("ledger.json.corrupt-*"))


def test_bad_without_bak_raises(tmp_path: Path) -> None:
    p = tmp_path / "ledger.json"
    p.write_text("[]")
    with pytest.raises(LedgerError):
        Ledger.load(p, CLOCK)


def test_missing_main_with_bak(tmp_path: Path) -> None:
    p = tmp_path / "ledger.json"
    _sample().save(p, CLOCK)
    _sample().save(p, CLOCK)
    p.unlink()
    led, w = Ledger.load(p)
    assert len(led.backups) == 1
    assert w == ["ledger.json missing; restored from backup copy"]


def test_newer_schema_errors(tmp_path: Path) -> None:
    p = tmp_path / "ledger.json"
    p.write_text(json.dumps({"schema_version": 99, "backups": [], "events": []}))
    with pytest.raises(LedgerError, match="newer Saver"):
        Ledger.load(p)
    assert not list(tmp_path.glob("*.corrupt-*"))  # not treated as corruption


def test_migration_hook(tmp_path: Path, monkeypatch) -> None:
    def zero_to_one(d: dict) -> dict:
        d = dict(d)
        d["schema_version"] = 1
        d["events"] = d.pop("history")
        return d

    monkeypatch.setitem(ledger_mod.MIGRATIONS, 0, zero_to_one)
    p = tmp_path / "ledger.json"
    p.write_text(json.dumps({"schema_version": 0, "backups": [], "history": []}))
    led, w = Ledger.load(p)
    assert led.events == [] and w == []


def test_validation_catches_problems() -> None:
    good = _sample().to_dict(CLOCK)
    assert validate(good) == []

    bad_id = _sample().to_dict(CLOCK)
    bad_id["backups"][0]["id"] = "nope"
    assert any("invalid id" in p for p in validate(bad_id))

    dotdot = _sample().to_dict(CLOCK)
    dotdot["backups"][0]["archive"] = "backups/../../etc/passwd"
    assert any("unsafe archive" in p for p in validate(dotdot))

    absolute = _sample().to_dict(CLOCK)
    absolute["backups"][0]["archive"] = "/etc/passwd"
    assert any("unsafe archive" in p for p in validate(absolute))

    dup = _sample().to_dict(CLOCK)
    dup["backups"].append(dict(dup["backups"][0]))
    assert any("duplicate id" in p for p in validate(dup))

    kind = _sample().to_dict(CLOCK)
    kind["backups"][0]["kind"] = "auto"
    assert any("invalid kind" in p for p in validate(kind))

    state = _sample().to_dict(CLOCK)
    state["backups"][0]["retention"]["state"] = "zombie"
    assert any("retention state" in p for p in validate(state))

    missing = _sample().to_dict(CLOCK)
    del missing["backups"][0]["files"]
    assert any("missing key files" in p for p in validate(missing))

    types = _sample().to_dict(CLOCK)
    types["backups"][0]["archive_size"] = "big"
    assert any("archive_size" in p for p in validate(types))

    ev = _sample().to_dict(CLOCK)
    ev["events"][0]["type"] = "explode"
    assert any("invalid type" in p for p in validate(ev))

    assert validate([]) == ["top level is not an object"]


def test_legacy_timestamp_ids_load(tmp_path: Path) -> None:
    """Ledgers written by 0.2.0 (timestamp ids) still load after the switch to UUID4."""
    p = tmp_path / "ledger.json"
    data = _sample().to_dict(CLOCK)
    data["backups"][0]["id"] = "20261031T193000Z-a1b2c3"
    data["backups"][0]["archive"] = "backups/my_summer_car/default/20261031T193000Z-a1b2c3.tar.zst"
    p.write_text(json.dumps(data))
    led, w = Ledger.load(p)
    assert w == [] and led.backups[0].id == "20261031T193000Z-a1b2c3"
