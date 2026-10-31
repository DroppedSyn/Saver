"""Display formatting for the GUI (pure; reuses saver.fmt)."""

from datetime import tzinfo

from saver import fmt
from saver.fmt import human_size, relative, truncate

__all__ = ["human_size", "local_time", "relative", "short_time", "size_pair", "truncate"]


def local_time(ts: str | None, tz: tzinfo | None = None) -> str:
    """ISO UTC → '31 Oct 2026 19:30' in local time."""
    return fmt.local_time(ts, tz, "%d %b %Y %H:%M")


def short_time(ts: str | None, tz: tzinfo | None = None) -> str:
    """ISO UTC → '31 Oct 19:30' in local time."""
    return fmt.local_time(ts, tz, "%d %b %H:%M")


def size_pair(archive: int, total: int) -> str:
    """'691.8 KiB / 1.7 MiB' (archived / original)."""
    return f"{human_size(archive)} / {human_size(total)}"
