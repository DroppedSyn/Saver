"""Drop-in module loader (§10.4): imports modules/*.py by file path and validates GameModules."""

import hashlib
import importlib.util
import inspect
import logging
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

from saver.module_api import SUPPORTED_API_VERSIONS, FileSpec, GameModule, Tweak

log = logging.getLogger("saver.modules")

MODULE_PREFIX = "saver_mod_"
ID_RE = re.compile(r"^[a-z0-9_-]{1,40}$")


@dataclass(slots=True)
class LoadedModule:
    module: GameModule
    source: Path


@dataclass(slots=True)
class LoadReport:
    modules: dict[str, LoadedModule] = field(default_factory=dict)
    errors: list[tuple[Path, str]] = field(default_factory=list)


def _validate_class(cls: type[GameModule]) -> str | None:
    mid = getattr(cls, "id", None)
    if not isinstance(mid, str) or not ID_RE.match(mid):
        return f"{cls.__name__}: invalid id {mid!r} (must match [a-z0-9_-]{{1,40}})"
    for attr in ("display_name", "version"):
        v = getattr(cls, attr, None)
        if not isinstance(v, str) or not v.strip():
            return f"{cls.__name__}: {attr} must be a non-empty string"
    if cls.api_version not in SUPPORTED_API_VERSIONS:
        supported = ", ".join(map(str, SUPPORTED_API_VERSIONS))
        return f"{cls.__name__}: api_version {cls.api_version!r} not supported ({supported})"
    inc = getattr(cls, "include", None)
    if not isinstance(inc, tuple) or not inc or not all(isinstance(s, FileSpec) for s in inc):
        return f"{cls.__name__}: include must be a non-empty tuple of FileSpec"
    pn = cls.process_names
    if not isinstance(pn, tuple) or not all(isinstance(s, str) for s in pn):
        return f"{cls.__name__}: process_names must be a tuple of str"
    ex = cls.exclude
    if not isinstance(ex, tuple) or not all(isinstance(s, str) for s in ex):
        return f"{cls.__name__}: exclude must be a tuple of str"
    tw = cls.tweaks
    if not isinstance(tw, tuple) or not all(isinstance(t, Tweak) for t in tw):
        return f"{cls.__name__}: tweaks must be a tuple of Tweak"
    ids = [t.tweak_id for t in tw]
    bad = [i for i in ids if not isinstance(i, str) or not ID_RE.match(i)]
    if bad:
        return f"{cls.__name__}: invalid tweak id {bad[0]!r} (must match [a-z0-9_-]{{1,40}})"
    if len(set(ids)) != len(ids):
        return f"{cls.__name__}: duplicate tweak ids"
    if tw and cls.apply_tweaks is GameModule.apply_tweaks:
        return f"{cls.__name__}: declares tweaks but doesn't implement apply_tweaks"
    return None


def _import_file(path: Path) -> tuple[str, object]:
    name = (
        f"{MODULE_PREFIX}{hashlib.sha1(str(path.resolve()).encode()).hexdigest()[:8]}_{path.stem}"
    )
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot create an import spec for {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    try:
        # Compile from source ourselves: no __pycache__ in drop-in folders, and no stale bytecode
        # when a module is edited and reloaded within the same second.
        code = compile(path.read_bytes(), str(path), "exec", dont_inherit=True)
        exec(code, mod.__dict__)
    except BaseException:
        sys.modules.pop(name, None)
        raise
    return name, mod


def load_modules(dirs: list[Path]) -> LoadReport:
    """Load every eligible *.py in dirs (in order). Never raises for bad module files."""
    report = LoadReport()
    for d in dirs:
        d = Path(d)
        if not d.is_dir():
            log.warning("module folder %s does not exist; skipped", d)
            continue
        for path in sorted(d.glob("*.py")):
            if path.name.startswith(("_", ".")):
                continue
            try:
                name, mod = _import_file(path)
            except KeyboardInterrupt:
                raise
            except BaseException as e:
                report.errors.append((path, f"import failed: {type(e).__name__}: {e}"))
                log.warning("module %s: import failed: %s: %s", path, type(e).__name__, e)
                continue
            classes = [
                c
                for c in vars(mod).values()
                if isinstance(c, type)
                and issubclass(c, GameModule)
                and c is not GameModule
                and c.__module__ == name
                and not inspect.isabstract(c)
            ]
            if not classes:
                report.errors.append((path, "no GameModule subclass found"))
                continue
            for cls in classes:
                problem = _validate_class(cls)
                if problem is None and cls.id in report.modules:
                    prev = report.modules[cls.id].source
                    problem = f"duplicate id {cls.id} (already loaded from {prev})"
                if problem is not None:
                    report.errors.append((path, problem))
                    log.warning("module %s: %s", path, problem)
                    continue
                try:
                    instance = cls()
                except KeyboardInterrupt:
                    raise
                except BaseException as e:
                    msg = f"{cls.__name__}: could not be created: {type(e).__name__}: {e}"
                    report.errors.append((path, msg))
                    continue
                report.modules[cls.id] = LoadedModule(instance, path)
                log.debug("loaded module %s %s from %s", cls.id, cls.version, path)
    return report


def unload_all() -> None:
    """Forget every previously loaded module file so a reload re-imports from disk."""
    for name in [n for n in sys.modules if n.startswith(MODULE_PREFIX)]:
        sys.modules.pop(name, None)
