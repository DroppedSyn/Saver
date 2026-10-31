"""OS abstraction. v1 supports Linux only."""

import sys

from saver.core.errors import ConfigError
from saver.platform.base import Platform


def get_platform() -> Platform:
    """The platform implementation for this OS."""
    if sys.platform == "linux":
        from saver.platform.linux import LinuxPlatform

        return LinuxPlatform()
    raise ConfigError("Saver v1 supports Linux only")


__all__ = ["Platform", "get_platform"]
