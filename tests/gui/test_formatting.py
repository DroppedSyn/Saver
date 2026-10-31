from datetime import timedelta, timezone

from saver.ui.formatting import local_date, local_time, short_time, size_pair

TZ = timezone(timedelta(hours=1))


def test_local_and_short_time() -> None:
    assert local_time("2026-10-31T19:30:00Z", TZ) == "31 Oct 2026, 20:30"
    assert local_time("2026-11-01T04:30:00Z", TZ) == "1 Nov 2026, 05:30"  # no leading zero
    assert short_time("2026-10-31T19:30:00Z", TZ) == "31 Oct, 20:30"
    assert local_date("2026-12-30T19:30:00Z", TZ) == "30 Dec 2026"
    assert local_time(None) == ""


def test_size_pair() -> None:
    assert size_pair(708426, 1789013) == "691.8 KiB of 1.7 MiB"
