"""Save tweaks in the GUI: header button, action, dialog and flow."""

from saver.es2 import read_scalars
from saver.ui.dialogs.tweaks_dialog import TweaksDialog
from saver.ui.main_window import MainWindow
from tests.builders.es2_builder import make_msc_save
from tests.gui.conftest import wait_idle


def _broken(env) -> bool:
    return read_scalars((env.save_dir / "defaultES2File.txt").read_bytes())["WindshieldBroken"]


def test_header_button_and_action(make_window) -> None:
    w = make_window()
    assert not w.header.tweaks.isHidden() and w.header.tweaks.isEnabled()
    assert w.actions["tweaks"].isEnabled()
    assert w.actions["tweaks"].shortcut().toString() == "Ctrl+T"


def test_dialog_states(qtbot, svc, env, fake_platform) -> None:
    make_msc_save(env.save_dir, windshield_broken=True)
    states = svc.tweaks("my_summer_car")
    d = TweaksDialog("My Summer Car", states, game_running=False)
    qtbot.addWidget(d)
    box = d.boxes["windshield_broken"]
    assert box.isChecked() and box.isEnabled()
    assert not d.ok_button.isEnabled() and d.changes() == {}
    box.setChecked(False)
    assert d.ok_button.isEnabled() and d.changes() == {"windshield_broken": False}
    box.setChecked(True)
    assert not d.ok_button.isEnabled()

    running = TweaksDialog("My Summer Car", states, game_running=True)
    qtbot.addWidget(running)
    assert not running.boxes["windshield_broken"].isEnabled()
    assert not running.running_label.isHidden() and not running.ok_button.isEnabled()

    states[0].value = None
    missing = TweaksDialog("My Summer Car", states, game_running=False)
    qtbot.addWidget(missing)
    assert not missing.boxes["windshield_broken"].isEnabled()
    assert "not found in this save" in missing.boxes["windshield_broken"].text()


def test_flow_repairs_windshield(qtbot, make_window, svc, env) -> None:
    make_msc_save(env.save_dir, windshield_broken=True)
    w: MainWindow = make_window()

    class FakeDialog:
        DialogCode = TweaksDialog.DialogCode

        def __init__(self, states):
            assert [(s.tweak_id, s.value) for s in states] == [
                ("windshield_broken", True),
                ("battery_flat", None),
            ]

        def exec(self):
            return TweaksDialog.DialogCode.Accepted

        def changes(self):
            return {"windshield_broken": False}

    w.flows.tweaks.make_dialog = lambda name, states, running: FakeDialog(states)
    w.header.tweaks.click()
    qtbot.waitUntil(lambda: len(svc.backups()) == 1, timeout=5000)
    wait_idle(qtbot, w)
    assert not _broken(env)
    [pre] = svc.backups()
    assert w.details.record is not None and w.details.record.id == pre.id
    assert w.status.label.text() == "Save changed · Windshield broken: off"
    kind, title, text = w.messages[-1]
    assert (kind, title) == ("info", "Save changed") and "Before tweak" in text


def test_flow_error_is_shown(qtbot, make_window, svc, env, fake_platform) -> None:
    w = make_window()
    fake_platform.running = {"mysummercar.exe"}
    w.flows.tweaks.run("my_summer_car", "default", {"windshield_broken": True}, {})
    qtbot.waitUntil(lambda: bool(w.messages), timeout=5000)
    wait_idle(qtbot, w)
    kind, _, text = w.messages[-1]
    assert kind == "warning" and "Close My Summer Car" in text
    assert svc.backups() == []
    assert w.status.label.text() == "Save not changed"
