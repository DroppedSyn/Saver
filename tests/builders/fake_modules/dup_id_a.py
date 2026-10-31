from saver.module_api import FileSpec, GameModule


class DupA(GameModule):
    id = "dup"
    display_name = "Dup A"
    version = "1.0.0"
    include = (FileSpec("*"),)

    def locate(self, ctx):
        return []
