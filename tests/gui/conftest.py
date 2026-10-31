import pytest

from tests.builders.env import cleanup, make_env


@pytest.fixture
def env(tmp_path, fake_platform):
    e = make_env(tmp_path, fake_platform)
    yield e
    cleanup()


@pytest.fixture
def svc(env):
    s = env.open("gui")
    yield s
    s.close()


@pytest.fixture
def make_window(qtbot, svc):
    from saver.ui.main_window import MainWindow

    created = []

    def make(service=None):
        w = MainWindow(service or svc)
        w.messages = []
        w.answers = []
        w.message = lambda kind, title, text: w.messages.append((kind, title, text))
        w.ask = lambda title, text: w.answers.pop(0) if w.answers else False
        qtbot.addWidget(w)
        created.append(w)
        return w

    return make


def wait_idle(qtbot, w) -> None:
    qtbot.waitUntil(lambda: not w.busy, timeout=5000)
