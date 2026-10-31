"""User settings (§7): defaults when missing, per-key validation, unknown keys kept."""

import copy
import json
import logging
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from saver.core.fsutil import atomic_write_json

log = logging.getLogger("saver.settings")

SCHEMA_VERSION = 1


@dataclass(slots=True)
class RetentionSettings:
    keep: int = 10
    grace_days: int = 60
    extra: dict = field(default_factory=dict)


@dataclass(slots=True)
class CompressionSettings:
    level: int = 10
    extra: dict = field(default_factory=dict)


@dataclass(slots=True)
class Settings:
    schema_version: int = SCHEMA_VERSION
    retention: RetentionSettings = field(default_factory=RetentionSettings)
    compression: CompressionSettings = field(default_factory=CompressionSettings)
    verify_after_write: bool = True
    extra_module_dirs: list[str] = field(default_factory=list)
    steam_roots: list[str] = field(default_factory=list)
    module_overrides: dict[str, dict] = field(default_factory=dict)
    extra: dict = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path) -> tuple[Settings, list[str]]:
        """Load settings from path; return (settings, warnings)."""
        path = Path(path)
        if not path.exists():
            return cls(), []
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as e:
            msg = f"settings.json is unreadable ({e}); using defaults"
            log.warning(msg)
            return cls(), [msg]
        if not isinstance(data, dict):
            msg = "settings.json is not a JSON object; using defaults"
            log.warning(msg)
            return cls(), [msg]
        return cls.from_dict(data)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> tuple[Settings, list[str]]:
        """Build settings from a dict, validating every key; return (settings, warnings)."""
        data = copy.deepcopy(data)
        warnings: list[str] = []
        s = cls()

        def bad(key: str, value: Any, default: Any) -> None:
            msg = f"Invalid setting {key}={value!r}; using default {default!r}"
            log.warning(msg)
            warnings.append(msg)

        def int_in(key: str, value: Any, lo: int, hi: int, default: int) -> int:
            if isinstance(value, int) and not isinstance(value, bool) and lo <= value <= hi:
                return value
            bad(key, value, default)
            return default

        def str_list(key: str, value: Any) -> list[str]:
            if isinstance(value, list) and all(isinstance(x, str) for x in value):
                return list(value)
            bad(key, value, [])
            return []

        data.pop("schema_version", None)
        ret = data.pop("retention", {})
        if isinstance(ret, dict):
            if "keep" in ret:
                s.retention.keep = int_in("retention.keep", ret.pop("keep"), 1, 1000, 10)
            if "grace_days" in ret:
                s.retention.grace_days = int_in(
                    "retention.grace_days", ret.pop("grace_days"), 1, 3650, 60
                )
            s.retention.extra = ret
        else:
            bad("retention", ret, {})
        comp = data.pop("compression", {})
        if isinstance(comp, dict):
            if "level" in comp:
                s.compression.level = int_in("compression.level", comp.pop("level"), 1, 22, 10)
            s.compression.extra = comp
        else:
            bad("compression", comp, {})
        if "verify_after_write" in data:
            v = data.pop("verify_after_write")
            if isinstance(v, bool):
                s.verify_after_write = v
            else:
                bad("verify_after_write", v, True)
        if "extra_module_dirs" in data:
            s.extra_module_dirs = str_list("extra_module_dirs", data.pop("extra_module_dirs"))
        if "steam_roots" in data:
            s.steam_roots = str_list("steam_roots", data.pop("steam_roots"))
        if "module_overrides" in data:
            mo = data.pop("module_overrides")
            if isinstance(mo, dict):
                for mid, ov in mo.items():
                    if isinstance(ov, dict) and isinstance(ov.get("save_dir", ""), str):
                        s.module_overrides[str(mid)] = ov
                    else:
                        bad(f"module_overrides.{mid}", ov, None)
            else:
                bad("module_overrides", mo, {})
        s.extra = data
        return s, warnings

    def to_dict(self) -> dict[str, Any]:
        """Serialize, merging unknown keys back in."""
        return {
            **copy.deepcopy(self.extra),
            "schema_version": SCHEMA_VERSION,
            "retention": {
                **copy.deepcopy(self.retention.extra),
                "keep": self.retention.keep,
                "grace_days": self.retention.grace_days,
            },
            "compression": {
                **copy.deepcopy(self.compression.extra),
                "level": self.compression.level,
            },
            "verify_after_write": self.verify_after_write,
            "extra_module_dirs": list(self.extra_module_dirs),
            "steam_roots": list(self.steam_roots),
            "module_overrides": copy.deepcopy(self.module_overrides),
        }

    def save(self, path: Path) -> None:
        """Write settings atomically."""
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        atomic_write_json(path, self.to_dict())

    def clone(self) -> Settings:
        """Deep copy."""
        return Settings.from_dict(self.to_dict())[0]

    def override_save_dir(self, module_id: str) -> str | None:
        """The configured save-dir override for a module, if any."""
        ov = self.module_overrides.get(module_id) or {}
        val = ov.get("save_dir")
        return val if isinstance(val, str) and val else None
