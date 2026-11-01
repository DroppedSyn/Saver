"""Saver's banners: startup notices, the live retention banner, module load errors."""

from collections.abc import Callable
from pathlib import Path

from saver.core.engine import Notice, SaverService
from uikit.prompt import Prompter
from uikit.widgets import BannerArea

ADOPT_KEY = "startup-adopt"


def show_startup(
    area: BannerArea,
    notices: list[Notice],
    prompter: Prompter,
    on_import: Callable[[], None] | None = None,
) -> None:
    """One banner per startup notice (retention is shown live instead).

    The 'untracked archives' notice gets an Import button (on_import) next to Details.
    """
    for i, n in enumerate(notices):
        if n.action == "retention":
            continue
        actions = []
        if n.action == "adopt" and on_import is not None:
            actions.append(("Import", on_import))
        if n.details:
            text = "\n".join(n.details)
            actions.append(("Details", lambda t=n.text, d=text: prompter.message("info", t, d)))
        key = ADOPT_KEY if n.action == "adopt" else f"startup-{i}-{n.action}"
        area.set(key, n.level, n.text, actions)


def update_retention(
    area: BannerArea,
    service: SaverService,
    on_show: Callable[[], None],
    on_delete_now: Callable[[], None],
) -> None:
    """Show the 'N backups will be deleted…' banner while anything is marked."""
    rs = service.retention_status()
    if rs.marked:
        area.set(
            "retention",
            "warn",
            SaverService.retention_message(rs),
            [("Show", on_show), ("Delete now", on_delete_now)],
        )
    else:
        area.remove("retention")


def update_module_errors(
    area: BannerArea, errors: list[tuple[Path, str]], prompter: Prompter
) -> None:
    """Banner for module files that failed to (re)load; clears stale ones when fixed."""
    if errors:
        details = "\n".join(f"{p.name}: {e}" for p, e in errors)
        area.set(
            "module-errors",
            "error",
            f"{len(errors)} module file(s) failed to load",
            [("Details", lambda: prompter.message("info", "Module errors", details))],
        )
        return
    area.remove("module-errors")
    for key in area.visible_keys():
        if key.endswith("-module_errors"):
            area.remove(key)
