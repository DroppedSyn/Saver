"""Pure text formatting shared by the CLI and the GUI (no Qt)."""

from collections.abc import Sequence
from datetime import datetime, tzinfo

from saver.core.clock import parse_iso


def human_size(n: int) -> str:
    """Bytes as B / KiB / MiB / GiB with one decimal."""
    if n < 1024:
        return f"{n} B"
    value = float(n)
    for unit in ("KiB", "MiB", "GiB", "TiB"):
        value /= 1024
        if value < 1024 or unit == "TiB":
            return f"{value:.1f} {unit}"
    raise AssertionError("unreachable")


def local_time(ts: str | None, tz: tzinfo | None = None, fmt: str = "%Y-%m-%d %H:%M") -> str:
    """ISO-8601 UTC timestamp → local time text ('' for None)."""
    if not ts:
        return ""
    return parse_iso(ts).astimezone(tz).strftime(fmt)


def relative(ts: str, now: datetime) -> str:
    """Human 'N units ago' / 'in N units' for tooltips."""
    delta = (now - parse_iso(ts)).total_seconds()
    future = delta < 0
    secs = abs(int(delta))
    for size, unit in (
        (86400 * 365, "year"),
        (86400 * 30, "month"),
        (86400, "day"),
        (3600, "hour"),
        (60, "minute"),
    ):
        if secs >= size:
            n = secs // size
            text = f"{n} {unit}{'s' if n != 1 else ''}"
            return f"in {text}" if future else f"{text} ago"
    return "just now"


def truncate(text: str, width: int) -> str:
    """Shorten to width characters with an ellipsis."""
    text = " ".join(text.split())
    return text if len(text) <= width else text[: max(width - 1, 0)] + "…"


def format_table(
    headers: Sequence[str], rows: Sequence[Sequence[str]], right: Sequence[int] = ()
) -> str:
    """Aligned plain-text table. Columns listed in `right` are right-aligned."""
    cols = len(headers)
    widths = [len(h) for h in headers]
    for row in rows:
        if len(row) != cols:
            raise ValueError(f"row has {len(row)} cells, expected {cols}")
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))

    def line(cells: Sequence[str]) -> str:
        parts = [
            c.rjust(widths[i]) if i in right else c.ljust(widths[i]) for i, c in enumerate(cells)
        ]
        return "  ".join(parts).rstrip()

    return "\n".join([line(headers), *(line(r) for r in rows)])
