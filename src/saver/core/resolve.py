"""FileSpec → concrete files in a save dir (§10.3)."""

from dataclasses import dataclass
from fnmatch import fnmatchcase
from pathlib import Path, PurePosixPath

from saver.module_api import FileSpec, GameModule

STAGING_PREFIX = ".saver-staging-"


@dataclass(slots=True)
class ResolvedFile:
    rel: str
    abs: Path
    spec: FileSpec


def _candidates(save_dir: Path, recursive: bool, warnings: list[str]) -> list[Path]:
    out: list[Path] = []
    it = save_dir.rglob("*") if recursive else save_dir.iterdir()
    for p in it:
        rel_parts = p.relative_to(save_dir).parts
        if any(part.startswith(STAGING_PREFIX) for part in rel_parts):
            continue
        if p.is_symlink():
            warnings.append(f"skipped symlink {p.relative_to(save_dir).as_posix()}")
            continue
        if p.is_file():
            out.append(p)
    return out


def resolve_files(module: GameModule, save_dir: Path) -> tuple[list[ResolvedFile], list[str]]:
    """Return (files claimed by the module's include specs, warnings), sorted by rel path."""
    save_dir = Path(save_dir)
    if not save_dir.is_dir():
        return [], ["save folder does not exist"]
    warnings: list[str] = []
    recursive = any("**" in s.pattern for s in module.include)
    files: list[ResolvedFile] = []
    for cand in _candidates(save_dir, recursive, warnings):
        rel = cand.relative_to(save_dir).as_posix()
        if any(fnmatchcase(rel, ex) for ex in module.exclude):
            continue
        for spec in module.include:
            if PurePosixPath(rel).full_match(spec.pattern):
                files.append(ResolvedFile(rel, cand, spec))
                break
    files.sort(key=lambda f: f.rel)
    return files, warnings


def missing_required(module: GameModule, files: list[ResolvedFile]) -> list[str]:
    """Patterns of required specs that claimed no file."""
    claimed = {id(f.spec) for f in files}
    return [s.pattern for s in module.include if s.required and id(s) not in claimed]
