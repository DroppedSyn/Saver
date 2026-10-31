from saver.module_api import FileSpec, GameModule, SaveLocation


class RaisesInMetadata(GameModule):
    id = "raises_in_metadata"
    display_name = "Raises in metadata"
    version = "1.0.0"
    include = (FileSpec("*", required=True),)

    def locate(self, ctx):
        override = ctx.override_save_dir(self.id)
        return [SaveLocation("default", override, "Override")] if override else []

    def extract_metadata(self, save_dir, ctx):
        raise ValueError("metadata exploded")
