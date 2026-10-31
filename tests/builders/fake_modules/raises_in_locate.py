from saver.module_api import FileSpec, GameModule


class RaisesInLocate(GameModule):
    id = "raises_in_locate"
    display_name = "Raises in locate"
    version = "1.0.0"
    include = (FileSpec("*"),)

    def locate(self, ctx):
        raise RuntimeError("locate exploded")
