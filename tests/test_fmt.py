from datetime import UTC, datetime, timedelta, timezone

import pytest

from saver.fmt import format_table, human_size, local_time, relative, truncate


@pytest.mark.parametrize(
    ("n", "text"),
    [
        (0, "0 B"),
        (1023, "1023 B"),
        (1024, "1.0 KiB"),
        (1_789_013, "1.7 MiB"),
        (5 * 1024**3, "5.0 GiB"),
    ],
)
def test_human_size(n: int, text: str) -> None:
    assert human_size(n) == text


def test_local_time() -> None:
    tz = timezone(timedelta(hours=1))
    assert local_time("2026-10-31T19:30:00Z", tz) == "2026-10-31 20:30"
    assert local_time("2026-10-31T19:30:00Z", tz, "%d %b %Y %H:%M") == "31 Oct 2026 20:30"
    assert local_time(None) == ""


def test_relative() -> None:
    now = datetime(2026, 10, 31, 12, tzinfo=UTC)
    assert relative("2026-10-29T12:00:00Z", now) == "2 days ago"
    assert relative("2026-10-31T11:00:00Z", now) == "1 hour ago"
    assert relative("2026-10-31T11:59:30Z", now) == "just now"
    assert relative("2026-12-30T12:00:00Z", now) == "in 2 months"


def test_truncate() -> None:
    assert truncate("short", 10) == "short"
    assert truncate("a much longer label", 8) == "a much …"
    assert truncate("multi\nline   text", 40) == "multi line text"


def test_format_table() -> None:
    out = format_table(["A", "NUM", "B"], [["x", "1", "long value"], ["yy", "100", ""]], right=(1,))
    assert out.splitlines() == ["A   NUM  B", "x     1  long value", "yy  100"]
    with pytest.raises(ValueError):
        format_table(["A"], [["1", "2"]])
