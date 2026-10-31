"""A well-behaved module whose save dir comes from the override or a Proton prefix."""

from pathlib import Path

from saver.module_api import FileSpec, GameModule, MetaField, SaveLocation


class GoodGame(GameModule):
    id = "good_game"
    display_name = "Good Game"
    version = "1.0.0"
    steam_app_id = 111
    process_names = ("goodgame.exe",)
    include = (
        FileSpec("save.dat", role="save", required=True),
        FileSpec("options.ini", role="settings", restore_default=False),
        FileSpec("*", role="other", restore_default=False),
    )
    exclude = ("*.tmp",)

    def locate(self, ctx):
        override = ctx.override_save_dir(self.id)
        if override:
            return [SaveLocation("default", override, "Custom path (override)")]
        user = ctx.proton_user_dir(self.steam_app_id)
        if user is None:
            return []
        return [SaveLocation("default", user / "GoodGame", "Proton prefix")]

    def extract_metadata(self, save_dir: Path, ctx):
        data = (save_dir / "save.dat").read_bytes()
        return {"size": MetaField("Save size", len(data), f"{len(data)} B")}
