from saver.module_api import FileSpec, GameModule


class DupB(GameModule):
    id = "dup"
    display_name = "Dup B"
    version = "1.0.0"
    include = (FileSpec("*"),)

    def locate(self, ctx):
        return []
