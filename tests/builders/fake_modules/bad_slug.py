from saver.module_api import FileSpec, GameModule


class BadSlug(GameModule):
    id = "Bad Slug!"
    display_name = "Bad slug"
    version = "1.0.0"
    include = (FileSpec("*"),)

    def locate(self, ctx):
        return []
