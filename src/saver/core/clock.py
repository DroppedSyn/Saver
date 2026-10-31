"""Time helpers: tz-aware UTC datetimes and ISO-8601 "Z" timestamps (§6.2)."""

from datetime import UTC, datetime, timedelta
from typing import Protocol

_ISO_FMT = "%Y-%m-%dT%H:%M:%SZ"


class Clock(Protocol):
    def now(self) -> datetime: ...


class SystemClock:
    """Real wall clock (UTC)."""

    def now(self) -> datetime:
        """Current time, tz-aware UTC, second precision."""
        return datetime.now(UTC).replace(microsecond=0)


class FrozenClock:
    """A clock for tests that only moves when told to."""

    def __init__(self, dt: datetime) -> None:
        if dt.tzinfo is None:
            raise ValueError("FrozenClock needs a tz-aware datetime")
        self._dt = dt.astimezone(UTC)

    def now(self) -> datetime:
        """The frozen time."""
        return self._dt

    def advance(self, **kwargs: float) -> datetime:
        """Move forward by timedelta(**kwargs) and return the new time."""
        self._dt += timedelta(**kwargs)
        return self._dt

    def set(self, dt: datetime) -> None:
        """Jump to a specific tz-aware time."""
        if dt.tzinfo is None:
            raise ValueError("naive datetime")
        self._dt = dt.astimezone(UTC)


def iso(dt: datetime) -> str:
    """Format a tz-aware datetime as ISO-8601 UTC with a trailing Z."""
    if dt.tzinfo is None:
        raise ValueError("naive datetime")
    return dt.astimezone(UTC).strftime(_ISO_FMT)


def parse_iso(s: str) -> datetime:
    """Parse an ISO-8601 timestamp into a tz-aware UTC datetime."""
    dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    if dt.tzinfo is None:
        raise ValueError(f"timestamp without timezone: {s!r}")
    return dt.astimezone(UTC)


def iso_from_timestamp(ts: float) -> str:
    """Format a POSIX timestamp (e.g. st_mtime) as ISO-8601 UTC."""
    return iso(datetime.fromtimestamp(int(ts), UTC))
