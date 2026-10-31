import logging
from pathlib import Path

from saver.core.logging_setup import setup_logging


def test_file_logging_and_no_duplicate_handlers(tmp_path: Path) -> None:
    log = setup_logging(verbose=False, to_stderr=True)
    setup_logging(verbose=True, to_stderr=False)
    assert len([h for h in log.handlers if getattr(h, "_saver_handler", False)]) == 1
    assert log.level == logging.DEBUG
    logging.getLogger("saver.test").info("hello")
    for h in log.handlers:
        h.flush()
    assert "INFO saver.test: hello" in (tmp_path / "data" / "logs" / "saver.log").read_text()
