"""Single-instance lock (§5.4) using flock on data/.lock."""

import fcntl
import os
from pathlib import Path
from types import TracebackType

from saver.core.errors import LockHeldError
from saver.core.fsutil import guard_write


class InstanceLock:
    """Exclusive, non-blocking flock. Writes '<pid> <role>' into the file for diagnostics."""

    def __init__(self, path: Path, role: str = "cli") -> None:
        self.path = Path(path)
        self.role = role
        self._fd: int | None = None

    def acquire(self) -> None:
        """Take the lock or raise LockHeldError."""
        guard_write(self.path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            try:
                info = os.pread(fd, 200, 0).decode("utf-8", "replace").strip()
            finally:
                os.close(fd)
            raise _held_error(info) from None
        os.ftruncate(fd, 0)
        os.pwrite(fd, f"{os.getpid()} {self.role}\n".encode(), 0)
        self._fd = fd

    def release(self) -> None:
        """Release the lock (idempotent)."""
        if self._fd is not None:
            fcntl.flock(self._fd, fcntl.LOCK_UN)
            os.close(self._fd)
            self._fd = None

    @property
    def held(self) -> bool:
        """True while this object holds the lock."""
        return self._fd is not None

    def __enter__(self) -> InstanceLock:
        self.acquire()
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        tb: TracebackType | None,
    ) -> None:
        self.release()


def _held_error(info: str) -> LockHeldError:
    parts = info.split()
    pid = parts[0] if parts else "?"
    role = parts[1] if len(parts) > 1 else ""
    if role == "gui":
        msg = f"Saver GUI is running (pid {pid}); close it or use the GUI"
    else:
        msg = f"Another Saver command is running (pid {pid})"
    return LockHeldError(msg, holder_info=info, hint="If no Saver is running, try again.")
