import pytest

import saver
from saver.core.engine import Notice
from saver.core.models import Retention, RetentionState
from saver.ui.backup_table import (
    C_LABEL,
    C_RET,
    C_STAR,
    FILTER_MARKED,
    FILTER_STARRED,
    ID_ROLE,
)
from saver.ui.dialogs.backup_dialog import BackupDialog
from saver.ui.game_list import SUBTITLE_ROLE
from tests.builders.es2_builder import make_msc_save
from tests.gui.conftest import plain, wait_idle

pytestmark = pytest.mark.gui


def _cell(w, row, col):
    return w.backups.proxy.index(row, col).data()


def test_opens_with_rows(make_window, svc, env) -> None:
    a = svc.create_backup("my_summer_car", label="first").record
    env.clock.advance(minutes=1)
    make_msc_save(env.save_dir, money=50.0)
    b = svc.create_backup("my_summer_car", label="second").record
    w = make_window()
    assert w.windowTitle() == "Saver"
    assert w.games.model.rowCount() == 1
    assert w.games.model.index(0).data() == "My Summer Car"
    assert w.games.model.index(0).data(SUBTITLE_ROLE) == "2 backups"
    assert w.backups.proxy.rowCount() == 2
    assert [_cell(w, i, C_LABEL) for i in range(2)] == [
        "● Current  second",
        "first",
    ]  # newest first
    assert _cell(w, 0, 5) == "50.00 mk"
    assert str(env.save_dir) in w.header.path.text()
    assert "6 files" in w.header.stats.text()
    assert "Steam Cloud is enabled" in w.header.warn.text()
    assert w.actions["backup"].isEnabled()
    assert not w.actions["restore"].isEnabled()  # nothing selected yet
    w.backups.select(b.id)
    assert (
        w.actions["restore"].isEnabled()
        and w.actions["delete"].isEnabled()
        and w.actions["settings"].isEnabled()
    )
    assert {a.id, b.id} == {r.id for r in w.backups.model.records}


def test_star_click_toggles(qtbot, make_window, svc) -> None:
    r = svc.create_backup("my_summer_car").record
    w = make_window()
    idx = w.backups.proxy.index(0, C_STAR)
    assert idx.data() == "☆"
    w.backups.table.clicked.emit(idx)
    qtbot.waitUntil(lambda: svc.get(r.id).starred, timeout=5000)
    wait_idle(qtbot, w)
    assert _cell(w, 0, C_STAR) == "★"
    assert _cell(w, 0, C_RET) == "Kept forever"
    w.backups.table.clicked.emit(w.backups.proxy.index(0, C_STAR))
    qtbot.waitUntil(lambda: not svc.get(r.id).starred, timeout=5000)
    wait_idle(qtbot, w)
    assert _cell(w, 0, C_RET) == "Safe"
    w.backups.table.clicked.emit(w.backups.proxy.index(0, C_LABEL))  # other columns don't toggle
    assert not w.busy and not svc.get(r.id).starred


def test_backup_flow_and_duplicate_prompt(qtbot, make_window, svc) -> None:
    w = make_window()
    w.flows.backup.run("my_summer_car", "default", "gate C", "", True)
    qtbot.waitUntil(lambda: len(svc.backups()) == 1, timeout=5000)
    wait_idle(qtbot, w)
    assert w.status.label.text().startswith("Backup created · ")
    assert _cell(w, 0, C_STAR) == "★" and _cell(w, 0, C_LABEL) == "● Current  gate C"
    assert w.details.record is not None and w.details.record.label == "gate C"
    assert w.games.model.index(0).data(SUBTITLE_ROLE) == "1 backup"
    w.prompter.answers[:] = [False]
    w.flows.backup.run("my_summer_car", "default", "", "", False)
    wait_idle(qtbot, w)
    assert len(svc.backups()) == 1
    assert "cancelled" in w.status.label.text()
    w.prompter.answers[:] = [True]
    w.flows.backup.run("my_summer_car", "default", "copy", "", False)
    qtbot.waitUntil(lambda: len(svc.backups()) == 2, timeout=5000)
    wait_idle(qtbot, w)


def test_on_backup_uses_dialog(qtbot, make_window, svc, monkeypatch) -> None:
    w = make_window()

    class FakeDialog:
        DialogCode = BackupDialog.DialogCode

        def exec(self):
            return BackupDialog.DialogCode.Accepted

        def values(self):
            return ("from dialog", "notes", False)

    w.flows.backup.make_dialog = lambda name, loc: FakeDialog()
    w.actions["backup"].trigger()
    qtbot.waitUntil(lambda: len(svc.backups()) == 1, timeout=5000)
    assert svc.backups()[0].notes == "notes"


def test_backup_error_shown(qtbot, make_window, env) -> None:
    w = make_window()
    (env.save_dir / "items.txt").unlink()
    w.flows.backup.run("my_summer_car", "default", "", "", False)
    qtbot.waitUntil(lambda: bool(w.messages), timeout=5000)
    kind, _, text = w.messages[0]
    assert kind == "warning" and "items.txt" in text


def test_backup_dialog_defaults(qtbot, svc, fake_platform) -> None:
    loc = svc.locations("my_summer_car")[0]
    d = BackupDialog("My Summer Car", loc)
    qtbot.addWidget(d)
    assert not d.star_box.isChecked()
    assert d.running_label.isHidden()
    assert d.files.topLevelItemCount() == 6
    assert d.ok_button.isEnabled()
    d.label_edit.setText("x" * 200)
    assert len(d.values()[0]) == 120
    fake_platform.running.add("mysummercar.exe")
    d2 = BackupDialog("My Summer Car", svc.locations("my_summer_car")[0])
    qtbot.addWidget(d2)
    assert not d2.running_label.isHidden()


def test_details_edit_persists(qtbot, make_window, svc) -> None:
    r = svc.create_backup("my_summer_car", label="old").record
    w = make_window()
    w.backups.select(r.id)
    assert w.details.record.id == r.id
    w.details.label_edit.setText("new label")
    w.details.label_edit.editingFinished.emit()
    w.details.notes_edit.setPlainText("some notes")
    w.details._emit_edit()
    assert svc.get(r.id).label == "new label"
    assert svc.get(r.id).notes == "some notes"
    assert _cell(w, 0, C_LABEL) == "● Current  new label"


def test_filters_and_search(make_window, svc, env) -> None:
    ids = []
    for i in range(3):
        ids.append(
            svc.create_backup("my_summer_car", label=f"run {i}", notes="x" if i else "").record.id
        )
        env.clock.advance(minutes=1)
    svc.set_starred(ids[0], True)
    rec = svc.get(ids[1])
    rec.retention = Retention(RetentionState.MARKED, "2026-10-31T19:30:00Z", "2026-12-30T19:30:00Z")
    w = make_window()
    w.set_filter(FILTER_STARRED)
    assert w.backups.proxy.rowCount() == 1
    w.set_filter(FILTER_MARKED)
    assert w.backups.proxy.rowCount() == 1 and _cell(w, 0, C_RET).startswith("Deletes 30 Dec 2026")
    w.set_filter("all")
    w.filters.search.setText("RUN 2")
    assert w.backups.proxy.rowCount() == 1
    w.filters.search.setText("")
    assert w.backups.proxy.rowCount() == 3


def test_missing_archive_greyed(make_window, svc, env) -> None:
    r = svc.create_backup("my_summer_car").record
    (env.data / r.archive).unlink()
    w = make_window()
    assert r.id in w.backups.model.missing
    from PySide6.QtCore import Qt

    assert "missing" in w.backups.proxy.index(0, 1).data(Qt.ItemDataRole.ToolTipRole)


def test_banners(make_window, svc, env) -> None:
    svc.startup_notices = [
        Notice("error", "1 module file(s) failed to load", "module_errors", ["bad.py: boom"]),
        Notice("warn", "retention text", "retention"),
    ]
    for _ in range(3):
        svc.create_backup("my_summer_car", allow_duplicate=True)
        env.clock.advance(minutes=1)
    s = svc.settings.clone()
    s.retention.keep = 1
    svc.update_settings(s)
    w = make_window()
    keys = w.banners.visible_keys()
    assert "startup-0-module_errors" in keys and "retention" in keys
    assert not any(k.endswith("-retention") for k in keys)  # live banner instead
    b = w.banners.banner("startup-0-module_errors")
    assert b.buttons[0].text() == "Details"
    b.buttons[0].click()
    assert w.messages[-1][2] == "bad.py: boom"
    assert w.banners.banner("retention").text().startswith("2 backup(s) are beyond the newest 1")
    w.banners.banner("retention").close_button.click()
    w.refresh_banners()
    assert "retention" not in w.banners.visible_keys()  # dismissed for the session


def test_not_found_row(make_window, env) -> None:
    import shutil

    shutil.rmtree(env.steam.user_dirs[516750].parents[3])
    w = make_window()
    assert w.games.model.index(0).data(SUBTITLE_ROLE) == "Save folder not found"
    assert "not found" in w.header.sub.text()
    assert not w.actions["backup"].isEnabled()


def test_state_persists(qtbot, make_window, svc, env) -> None:
    w = make_window()
    w.resize(1400, 800)
    w.show()
    qtbot.waitExposed(w)
    w.split.setSizes([300, 700])
    w.save_state()
    w2 = make_window()
    w2.show()
    qtbot.waitExposed(w2)
    assert w2.wanted_game == "my_summer_car/default"
    want = w.split.sizes()[0]
    qtbot.waitUntil(lambda: abs(w2.split.sizes()[0] - want) <= 2, timeout=2000)
    assert (env.data / "ui-state.ini").exists()


def test_open_folder(make_window, env, fake_platform) -> None:
    w = make_window()
    w.header.open_folder.click()
    assert fake_platform.opened == [env.save_dir]


def test_run_gui_lock_held(qtbot, env, monkeypatch) -> None:
    from saver.core.lock import InstanceLock
    from saver.ui import app

    shown = []
    monkeypatch.setattr(app.QMessageBox, "warning", lambda *a: shown.append(a[2]))
    with InstanceLock(env.data / ".lock", "gui"):
        assert app.run_gui() == 3
    assert shown and shown[0].startswith("Saver is already running")


def test_run_gui_ledger_error(qtbot, env, monkeypatch) -> None:
    from saver.ui import app

    env.data.mkdir(parents=True, exist_ok=True)
    (env.data / "ledger.json").write_text("garbage")
    shown = []
    monkeypatch.setattr(app.QMessageBox, "critical", lambda *a: shown.append(a[2]))
    assert app.run_gui() == 2
    assert "unreadable" in shown[0]


def test_menu_bar_structure(make_window) -> None:
    w = make_window()
    menus = {a.text().replace("&", ""): a.menu() for a in w.menuBar().actions()}
    assert list(menus) == ["File", "Backup", "View", "Help"]

    def items(name):
        return [a.text().replace("&", "") for a in menus[name].actions() if not a.isSeparator()]

    assert items("Backup") == [
        "Back up now",
        "Restore…",
        "Star / Unstar",
        "Edit label…",
        "Save tweaks…",
        "Delete…",
    ]
    assert items("View") == ["All backups", "Starred only", "Marked for deletion", "Refresh"]
    assert items("File") == ["Settings…", "Open save folder", "Open data folder", "Quit"]
    shortcuts = {
        a.text().replace("&", ""): a.shortcut().toString() for a in menus["Backup"].actions()
    }
    assert shortcuts["Back up now"] == "Ctrl+B" and shortcuts["Star / Unstar"] == "Ctrl+D"
    assert shortcuts["Edit label…"] == "F2"
    toolbar = [a.text().replace("&", "") for a in w.toolbar.actions() if not a.isSeparator()]
    assert toolbar == ["Back up now", "Restore…", "Refresh", "Settings…"]
    assert (
        not w.actions["restore"].isEnabled() and not w.actions["delete"].isEnabled()
    )  # no selection


def test_star_action_on_selection(qtbot, make_window, svc, env) -> None:
    a = svc.create_backup("my_summer_car").record
    env.clock.advance(minutes=1)
    b = svc.create_backup("my_summer_car", allow_duplicate=True).record
    w = make_window()
    assert not w.actions["star"].isEnabled()  # nothing selected
    w.backups.table.selectAll()
    assert (
        w.actions["star"].isEnabled() and not w.actions["edit"].isEnabled()
    )  # edit needs exactly one
    w.actions["star"].trigger()
    qtbot.waitUntil(lambda: svc.get(a.id).starred and svc.get(b.id).starred, timeout=5000)
    wait_idle(qtbot, w)
    w.backups.table.selectAll()
    w.actions["star"].trigger()  # all starred → unstar all
    qtbot.waitUntil(lambda: not svc.get(a.id).starred and not svc.get(b.id).starred, timeout=5000)
    wait_idle(qtbot, w)


def test_view_menu_syncs_filter(make_window, svc) -> None:
    svc.create_backup("my_summer_car", star=True)
    w = make_window()
    w.actions.filter_actions[FILTER_STARRED].trigger()
    assert (
        w.backups.proxy.mode == FILTER_STARRED
        and w.filters.pills.buttons[FILTER_STARRED].isChecked()
    )
    w.filters.pills.buttons[FILTER_MARKED].click()
    assert w.actions.filter_actions[FILTER_MARKED].isChecked() and w.backups.proxy.rowCount() == 0


def test_edit_label_action(qtbot, make_window, svc) -> None:
    r = svc.create_backup("my_summer_car", label="abc").record
    w = make_window()
    w.show()
    qtbot.waitExposed(w)
    w.backups.select(r.id)
    assert w.actions["edit"].isEnabled()
    w.actions["edit"].trigger()
    assert w.details.label_edit.selectedText() == "abc"


def test_about(make_window) -> None:
    w = make_window()
    w.actions["about"].trigger()
    assert w.messages[-1][1] == "About Saver" and saver.__version__ in w.messages[-1][2]


def test_backups_left_header(make_window, svc, env) -> None:
    from PySide6.QtCore import Qt

    from saver.ui.backup_table import COLS

    assert "Backups left" not in COLS
    ids = []
    for i in range(4):
        ids.append(
            svc.create_backup("my_summer_car", allow_duplicate=True, star=(i == 1)).record.id
        )
        env.clock.advance(minutes=1)
    w = make_window()
    line = w.header.left_line
    # 3 unstarred of keep=10; the starred one doesn't count
    assert not line.isHidden() and plain(line).startswith("Backups left: 7 · then")
    assert "10 unstarred" in line.toolTip() and "60 days" in line.toolTip()
    by_id = {
        w.backups.proxy.index(r, 0).data(ID_ROLE): r for r in range(w.backups.proxy.rowCount())
    }
    tip = w.backups.proxy.index(by_id[ids[0]], C_RET).data(Qt.ItemDataRole.ToolTipRole)
    assert "newest 10 unstarred" in tip
    s2 = svc.settings.clone()
    s2.retention.keep = 2
    svc.update_settings(s2)
    w.refresh_backups()
    by_id = {
        w.backups.proxy.index(r, 0).data(ID_ROLE): r for r in range(w.backups.proxy.rowCount())
    }
    assert plain(line).startswith("Backups left: 0 · each new backup marks")
    assert _cell(w, by_id[ids[0]], C_RET).startswith("Deletes ")
    w.header.show_nothing()
    assert line.isHidden()


def test_backups_left_count() -> None:
    from saver.ui.backup_table import backups_left
    from tests.builders.records import make_record

    recs = [make_record(i, starred=(i == 0)) for i in range(4)]
    assert backups_left(recs, 10) == 7
    assert backups_left(recs, 2) == 0
    assert backups_left([], 10) == 10


def _game_ids(w) -> set[str]:
    return {r.module_id for r in w.games.model.rows}


def test_refresh_action_reloads_modules(make_window, svc, env) -> None:
    from tests.builders.modules import stage_modules

    mods = stage_modules(env.tmp / "mods", "good")
    s = svc.settings.clone()
    s.extra_module_dirs = [str(mods)]
    svc.update_settings(s)
    w = make_window()
    assert _game_ids(w) == {"my_summer_car", "good_game"}
    (mods / "good.py").unlink()
    w.actions["refresh"].trigger()
    assert _game_ids(w) == {"my_summer_car"}
    stage_modules(mods, "good", "wrong_api")
    w.actions["refresh"].trigger()
    assert _game_ids(w) == {"my_summer_car", "good_game"}
    assert "module-errors" in w.banners.visible_keys()


def test_removing_module_folder_in_settings_updates_games(make_window, svc, env) -> None:
    from tests.builders.modules import stage_modules

    mods = stage_modules(env.tmp / "mods", "good")
    s = svc.settings.clone()
    s.extra_module_dirs = [str(mods)]
    svc.update_settings(s)
    w = make_window()
    assert "good_game" in _game_ids(w)
    s.extra_module_dirs = []
    svc.update_settings(s)  # what the dialog's OK does
    w.after_settings()
    assert _game_ids(w) == {"my_summer_car"}


def test_marked_filter_button_label(make_window) -> None:
    w = make_window()
    assert w.filters.pills.buttons[FILTER_MARKED].text() == "Marked for deletion"


def test_current_marker_follows_live_save(qtbot, make_window, svc, env) -> None:
    from PySide6.QtCore import Qt

    a = svc.create_backup("my_summer_car", label="A").record
    env.clock.advance(minutes=1)
    make_msc_save(env.save_dir, money=77.0)
    b = svc.create_backup("my_summer_car").record  # no label
    w = make_window()
    rows = {w.backups.proxy.index(i, 0).data(ID_ROLE): i for i in range(w.backups.proxy.rowCount())}
    assert _cell(w, rows[b.id], C_LABEL) == "● Current"
    assert _cell(w, rows[a.id], C_LABEL) == "A"
    assert w.backups.proxy.index(rows[b.id], 1).data(Qt.ItemDataRole.FontRole).bold()
    assert w.backups.proxy.index(rows[a.id], 1).data(Qt.ItemDataRole.FontRole) is None
    assert plain(w.header.current).startswith("● Current save matches the backup from")
    # options.txt (settings) doesn't affect the match
    (env.save_dir / "options.txt").write_bytes(b"changed graphics")
    w.refresh()
    assert w.backups.model.current_id == b.id
    # a new in-game save → nothing matches
    make_msc_save(env.save_dir, money=1.0)
    w.refresh()
    assert w.backups.model.current_id is None
    assert plain(w.header.current).startswith("○ Current save isn't backed up yet")
    # restoring A (default files) makes A current
    w.flows.restore.run(
        a.id, ["defaultES2File.txt", "graveyard.txt", "items.txt", "meshsave.txt"], True
    )
    qtbot.waitUntil(lambda: w.backups.model.current_id == a.id, timeout=5000)
    wait_idle(qtbot, w)
    assert "(A)" in plain(w.header.current)
