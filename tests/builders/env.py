"""End-to-end engine environment: fake Steam, synthetic MSC save, FakePlatform, FrozenClock."""

from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from saver.core.clock import FrozenClock
from saver.core.engine import SaverService
from saver.core.module_loader import unload_all
from tests.builders.es2_builder import make_msc_save
from tests.builders.fake_steam import FakeSteam, make_steam_root

MSC = 516750
SUB = "AppData/LocalLow/Amistech/My Summer Car"
START = datetime(2026, 10, 31, 19, 30, tzinfo=UTC)


@dataclass
class Env:
    tmp: Path
    steam: FakeSteam
    save_dir: Path
    data: Path
    clock: FrozenClock
    platform: object

    def open(self, role: str = "cli") -> SaverService:
        return SaverService.open(clock=self.clock, platform=self.platform, lock_role=role)


def make_env(tmp_path: Path, platform: object, **save_kwargs) -> Env:
    steam = make_steam_root(tmp_path, ["SteamLibrary"], {MSC: 1})
    save_dir = make_msc_save(steam.user_dirs[MSC] / SUB, **save_kwargs)
    return Env(tmp_path, steam, save_dir, tmp_path / "data", FrozenClock(START), platform)


def cleanup() -> None:
    unload_all()
