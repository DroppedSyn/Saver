# Game modules

Drop game module files (`*.py`) here. Each file defines one or more `GameModule` subclasses
(see `saver.module_api`) that tell Saver where a game's saves live, which files matter, and what
metadata can be read from them. Saver loads every `.py` file in this folder at startup (files whose
names start with `_` or `.` are skipped), and **Settings → Modules → Reload modules** picks up changes
without a restart. Modules may import only `saver.module_api`, `saver.es2` and the standard library.
