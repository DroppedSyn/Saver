from pathlib import Path

import pytest

from saver.core.errors import LockHeldError
from saver.core.lock import InstanceLock


def test_second_lock_refused(tmp_path: Path) -> None:
    p = tmp_path / ".lock"
    with InstanceLock(p, "gui") as a:
        assert a.held
        with pytest.raises(LockHeldError, match=r"Saver GUI is running \(pid \d+\)") as ei:
            InstanceLock(p, "cli").acquire()
        assert "gui" in ei.value.holder_info
    b = InstanceLock(p, "cli")
    b.acquire()
    assert "cli" in p.read_text()
    with pytest.raises(LockHeldError, match="Another Saver command"):
        InstanceLock(p).acquire()
    b.release()
    b.release()  # idempotent
