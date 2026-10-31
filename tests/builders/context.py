"""A minimal HostContext for module tests (the engine's real one arrives in P07)."""

import logging
from pathlib import Path

from saver.platform.steam import library_paths, proton_user_dir


class SimpleContext:
    def __init__(self, steam_roots: list[Path] | None = None, overrides: dict | None = None):
        self._roots = steam_roots or []
        self._overrides = overrides or {}
        self.log = logging.getLogger("saver.module.test")

    def steam_roots(self) -> list[Path]:
        return list(self._roots)

    def steam_libraries(self) -> list[Path]:
        return library_paths(self._roots)

    def proton_user_dir(self, app_id: int) -> Path | None:
        return proton_user_dir(app_id, self.steam_libraries())

    def override_save_dir(self, module_id: str) -> Path | None:
        v = self._overrides.get(module_id)
        return Path(v).expanduser() if v else None
