from datetime import UTC, datetime, timedelta, timezone

import pytest

from saver.core.clock import FrozenClock, SystemClock, iso, iso_from_timestamp, parse_iso
from saver.core.errors import (
    DuplicateBackupError,
    IntegrityError,
    MissingRequiredFilesError,
    RestoreError,
    SaverError,
    StorageError,
)


def test_error_message_and_hint() -> None:
    e = SaverError("boom", hint="try again")
    assert str(e) == "boom"
    assert e.full_text() == "boom\ntry again"
    assert SaverError("x").full_text() == "x"


def test_error_payloads() -> None:
    assert MissingRequiredFilesError(["a", "b"]).missing == ["a", "b"]
    assert DuplicateBackupError("id1").existing_id == "id1"
    r = RestoreError("stopped", replaced=["a"], pre_restore_id="p")
    assert (r.replaced, r.pre_restore_id) == (["a"], "p")
    assert issubclass(IntegrityError, StorageError)


def test_iso_roundtrip() -> None:
    dt = datetime(2026, 10, 31, 19, 30, 0, tzinfo=UTC)
    assert iso(dt) == "2026-10-31T19:30:00Z"
    assert parse_iso("2026-10-31T19:30:00Z") == dt
    assert iso(dt.astimezone(timezone(timedelta(hours=2)))) == "2026-10-31T19:30:00Z"
    assert iso_from_timestamp(dt.timestamp() + 0.7) == "2026-10-31T19:30:00Z"


def test_naive_rejected() -> None:
    with pytest.raises(ValueError):
        iso(datetime(2026, 1, 1))
    with pytest.raises(ValueError):
        parse_iso("2026-01-01T00:00:00")
    with pytest.raises(ValueError):
        FrozenClock(datetime(2026, 1, 1))


def test_clocks() -> None:
    assert SystemClock().now().tzinfo is not None
    c = FrozenClock(datetime(2026, 1, 1, tzinfo=UTC))
    assert c.advance(days=2) == datetime(2026, 1, 3, tzinfo=UTC)
    assert c.now() == datetime(2026, 1, 3, tzinfo=UTC)
