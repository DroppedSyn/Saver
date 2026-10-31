from datetime import timedelta, timezone

from saver.ui.formatting import local_time, short_time, size_pair

TZ = timezone(timedelta(hours=1))


def test_local_and_short_time() -> None:
    assert local_time("2026-10-31T19:30:00Z", TZ) == "31 Oct 2026 20:30"
    assert short_time("2026-10-31T19:30:00Z", TZ) == "31 Oct 20:30"
    assert local_time(None) == ""


def test_size_pair() -> None:
    assert size_pair(708426, 1789013) == "691.8 KiB / 1.7 MiB"
