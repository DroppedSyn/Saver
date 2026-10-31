"""Platform protocol (§9.1): everything OS-specific lives behind this."""

from collections.abc import Iterable
from pathlib import Path
from typing import Protocol


class Platform(Protocol):
    name: str

    def default_steam_roots(self) -> list[Path]: ...
    def is_process_running(self, names: Iterable[str]) -> bool: ...
    def running_processes(self, names: Iterable[str]) -> list[tuple[int, str]]: ...
    def open_folder(self, path: Path) -> None: ...
