from saver.module_api import FileSpec, GameModule


class WrongApi(GameModule):
    id = "wrong_api"
    display_name = "Wrong API"
    version = "1.0.0"
    api_version = 999
    include = (FileSpec("*"),)

    def locate(self, ctx):
        return []
