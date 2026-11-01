"""Logging configuration (§5.5)."""

import logging
import logging.handlers
import sys

from saver.core import paths
from saver.core.fsutil import guard_write

_FORMAT = "%(asctime)s %(levelname)s %(name)s: %(message)s"
_MARK = "_saver_handler"


def setup_logging(verbose: bool = False, to_stderr: bool = False) -> logging.Logger:
    """Configure the 'saver' logger with a rotating file handler (and stderr for the CLI)."""
    log = logging.getLogger("saver")
    for h in list(log.handlers):
        if getattr(h, _MARK, False):
            log.removeHandler(h)
            h.close()
    log.setLevel(logging.DEBUG if verbose else logging.INFO)
    logs = paths.logs_root()
    guard_write(logs / "saver.log")
    logs.mkdir(parents=True, exist_ok=True)
    fh = logging.handlers.RotatingFileHandler(
        logs / "saver.log", maxBytes=1_000_000, backupCount=3, encoding="utf-8"
    )
    fh.setFormatter(logging.Formatter(_FORMAT))
    setattr(fh, _MARK, True)
    log.addHandler(fh)
    if to_stderr:
        sh = logging.StreamHandler(sys.stderr)
        sh.setLevel(logging.DEBUG if verbose else logging.WARNING)
        sh.setFormatter(logging.Formatter("%(levelname)s: %(message)s"))
        setattr(sh, _MARK, True)
        log.addHandler(sh)
    # The GUI's toolkit package logs under "uikit"; send it to the same file (name only, no import).
    kit = logging.getLogger("uikit")
    for h in list(kit.handlers):
        if getattr(h, _MARK, False):
            kit.removeHandler(h)
    kit.setLevel(log.level)
    kit.addHandler(fh)
    return log
