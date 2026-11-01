"""The stable public surface for game modules (§10.1). Modules import only this (and saver.es2).

Changing this file's surface requires bumping API_VERSION. Additions stay optional, so the loader
also accepts modules written for older versions (see SUPPORTED_API_VERSIONS).
"""

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import ClassVar, Protocol

API_VERSION = 2  # 2: save tweaks (Tweak, tweaks, read_tweaks, apply_tweaks)
SUPPORTED_API_VERSIONS = (1, 2)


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


@dataclass(frozen=True, slots=True)
class Tweak:
    """A module-defined on/off edit of the save, shown to the user as a checkbox."""

    tweak_id: str  # slug [a-z0-9_-]{1,40}, unique within the module
    label: str  # checkbox text, e.g. "Windshield broken"
    description: str = ""  # tooltip / help line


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
    tweaks: ClassVar[tuple[Tweak, ...]] = ()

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

    def read_tweaks(self, save_dir: Path, ctx: HostContext) -> dict[str, bool]:
        """Current value of each tweak (by tweak_id) in save_dir. Read only.

        Omit tweaks that can't be read (e.g. the value isn't in this save); the host shows them
        as unavailable. May raise; the host catches.
        """
        return {}

    def apply_tweaks(self, save_dir: Path, changes: dict[str, bool], ctx: HostContext) -> None:
        """Edit the files in save_dir so each tweak in changes has the requested value.

        save_dir is a private staging copy of the save, never the live folder. The host backs up
        the live save first, checks the result with read_tweaks, and only then puts changed files
        into place. Raise (any exception, with a readable message) if a change can't be made.
        """
        raise NotImplementedError(f"{type(self).__name__} has no tweaks")


__all__ = [
    "API_VERSION",
    "SUPPORTED_API_VERSIONS",
    "FileSpec",
    "GameModule",
    "HostContext",
    "MetaField",
    "SaveLocation",
    "Tweak",
]
