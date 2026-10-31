"""The stable public surface for game modules (§10.1). Modules import only this (and saver.es2).

Changing this file's surface requires bumping API_VERSION.
"""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Protocol

API_VERSION = 1


@dataclass(frozen=True, slots=True)
class FileSpec:
    """Which files in the save dir to back up. First matching spec claims a file."""

    pattern: str  # glob relative to save dir. "*" is non-recursive; "**/" enables recursion
    role: str = "save"  # "save" | "progress" | "settings" | "other"
    required: bool = False  # backup fails if this pattern matches nothing
    restore_default: bool = True  # pre-ticked in the restore dialog
    description: str = ""


@dataclass(frozen=True, slots=True)
class SaveLocation:
    """One concrete save directory a module found."""

    location_id: str  # slug [a-z0-9_-]{1,40}
    path: Path
    display_name: str


@dataclass(frozen=True, slots=True)
class MetaField:
    """One piece of game metadata extracted from a save."""

    label: str
    value: str | int | float | bool | None
    display: str | None = None


class HostContext(Protocol):
    """What the host offers to modules."""

    log: logging.Logger  # child logger "saver.module.<id>"

    def steam_roots(self) -> list[Path]: ...
    def steam_libraries(self) -> list[Path]: ...
    def proton_user_dir(self, app_id: int) -> Path | None: ...
    def override_save_dir(self, module_id: str) -> Path | None: ...


class GameModule(ABC):
    """Base class for game modules."""

    id: ClassVar[str]
    display_name: ClassVar[str]
    version: ClassVar[str]
    api_version: ClassVar[int] = API_VERSION
    steam_app_id: ClassVar[int | None] = None
    process_names: ClassVar[tuple[str, ...]] = ()
    include: ClassVar[tuple[FileSpec, ...]]
    exclude: ClassVar[tuple[str, ...]] = ()

    @abstractmethod
    def locate(self, ctx: HostContext) -> list[SaveLocation]:
        """Return candidate save locations (may not exist yet). [] if the game can't be found."""

    def extract_metadata(self, save_dir: Path, ctx: HostContext) -> dict[str, MetaField]:
        """Best effort. Called on the snapshot copy, never the live dir.

        May raise; the host catches.
        """
        return {}

    def validate(self, save_dir: Path, ctx: HostContext) -> list[str]:
        """Human-readable warnings about the live save dir (non-fatal)."""
        return []

    def restore_notices(self, save_dir: Path, ctx: HostContext) -> list[str]:
        """Extra warnings shown in the restore dialog."""
        return []


__all__ = ["API_VERSION", "FileSpec", "GameModule", "HostContext", "MetaField", "SaveLocation"]
