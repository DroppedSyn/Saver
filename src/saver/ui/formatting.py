"""Display formatting for the GUI (pure; reuses saver.fmt)."""

from datetime import tzinfo

from saver.core.clock import parse_iso
from saver.fmt import human_size, relative, truncate

__all__ = [
    "human_size",
    "local_date",
    "local_time",
    "relative",
    "short_time",
    "size_pair",
    "truncate",
]


def local_time(ts: str | None, tz: tzinfo | None = None) -> str:
    """ISO UTC → '1 Nov 2026, 05:30' in local time ('' for None)."""
    if not ts:
        return ""
    dt = parse_iso(ts).astimezone(tz)
    return f"{dt.day} {dt:%b %Y}, {dt:%H:%M}"


def short_time(ts: str | None, tz: tzinfo | None = None) -> str:
    """ISO UTC → '1 Nov, 05:30' in local time."""
    if not ts:
        return ""
    dt = parse_iso(ts).astimezone(tz)
    return f"{dt.day} {dt:%b}, {dt:%H:%M}"


def local_date(ts: str | None, tz: tzinfo | None = None) -> str:
    """ISO UTC → '30 Dec 2026' in local time."""
    if not ts:
        return ""
    dt = parse_iso(ts).astimezone(tz)
    return f"{dt.day} {dt:%b %Y}"


def size_pair(archive: int, total: int) -> str:
    """'691.8 KiB of 1.7 MiB' (archived of original)."""
    return f"{human_size(archive)} of {human_size(total)}"
