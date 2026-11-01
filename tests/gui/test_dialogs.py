import shutil

import pytest
from PySide6.QtCore import Qt

from saver.core.models import Retention, RetentionState
from saver.ui.dialogs.delete_dialog import STARRED_TEXT, DeleteDialog
from saver.ui.dialogs.restore_dialog import CHECKBOX_TEXT, EMPTY_TOOLTIP
from saver.ui.dialogs.settings_dialog import SettingsDialog
from saver.ui.flows import restore_dialog_for
from saver.ui.game_list import SUBTITLE_ROLE
from tests.builders.es2_builder import make_msc_save
from tests.builders.modules import stage_modules
from tests.gui.conftest import wait_idle

pytestmark = pytest.mark.gui


def _changed_backup(svc, env):
    r = svc.create_backup("my_summer_car", label="old").record
    env.clock.advance(minutes=5)
    make_msc_save(env.save_dir, money=999.0)
    return r


# ---- restore dialog --------------------------------------------------------------------------


def test_restore_dialog_defaults(qtbot, svc, env) -> None:
    r = _changed_backup(svc, env)
    d = restore_dialog_for(svc, r.id)
    qtbot.addWidget(d)
    assert d.backup_box.text() == CHECKBOX_TEXT
    assert d.backup_box.isChecked() and d.backup_box.isEnabled()
    assert d.caution.isHidden()
    ticked = {p: it.checkState(0) == Qt.CheckState.Checked for p, it in d.items.items()}
    assert ticked["options.txt"] is False and ticked["trophies.txt"] is False
    assert all(
        ticked[p] for p in ("defaultES2File.txt", "items.txt", "meshsave.txt", "graveyard.txt")
    )
    assert d.items["defaultES2File.txt"].text(3) == "differs"
    assert d.items["meshsave.txt"].text(3) == "same"
    assert d.restore_button.isEnabled()
    assert "Make sure My Summer Car is fully closed" in d.warnings_label.text()
    d.backup_box.setChecked(False)
    assert not d.caution.isHidden()
    assert not d.backup_current()
    d.select("none")
    assert d.selected_files() == [] and not d.restore_button.isEnabled()
    d.select("all")
    assert len(d.selected_files()) == 6
    d.select("defaults")
    assert sorted(d.selected_files()) == [
        "defaultES2File.txt",
        "graveyard.txt",
        "items.txt",
        "meshsave.txt",
    ]


def test_restore_dialog_live_game_check(qtbot, svc, env, fake_platform) -> None:
    r = _changed_backup(svc, env)
    fake_platform.running.add("mysummercar.exe")
    d = restore_dialog_for(svc, r.id, timer_ms=20)
    qtbot.addWidget(d)
    assert not d.restore_button.isEnabled()
    assert "Close My Summer Car before restoring" in d.blockers_label.text()
    fake_platform.running.clear()
    qtbot.waitUntil(d.restore_button.isEnabled, timeout=2000)
    assert d.blockers_label.isHidden()
    fake_platform.running.add("mysummercar.exe")
    qtbot.waitUntil(lambda: not d.restore_button.isEnabled(), timeout=2000)


def test_restore_dialog_empty_target(qtbot, svc, env) -> None:
    r = svc.create_backup("my_summer_car").record
    shutil.rmtree(env.save_dir)
    d = restore_dialog_for(svc, r.id)
    qtbot.addWidget(d)
    assert not d.backup_box.isEnabled() and not d.backup_box.isChecked()
    assert d.backup_box.toolTip() == EMPTY_TOOLTIP
    assert d.caution.isHidden()
    assert all(it.text(3) == "new" for it in d.items.values())


# ---- delete dialog ---------------------------------------------------------------------------


def test_delete_dialog_starred_gating(qtbot, svc) -> None:
    r = svc.create_backup("my_summer_car", label="keep", star=True).record
    d = DeleteDialog([r], {r.id})
    qtbot.addWidget(d)
    assert "This cannot be undone." in d.text_label.text() and "(keep)" in d.text_label.text()
    assert not d.newest_label.isHidden()
    assert d.starred_box.text() == STARRED_TEXT
    assert not d.delete_button.isEnabled()
    d.starred_box.setChecked(True)
    assert d.delete_button.isEnabled() and d.force_starred


def test_delete_dialog_multi(qtbot, svc, env) -> None:
    a = svc.create_backup("my_summer_car", star=True).record
    env.clock.advance(minutes=1)
    b = svc.create_backup("my_summer_car", allow_duplicate=True).record
    d = DeleteDialog([a, b], set())
    qtbot.addWidget(d)
    assert d.text_label.text() == "Delete 2 backups (1 starred)? This cannot be undone."
    assert d.newest_label.isHidden()
    assert not d.delete_button.isEnabled()
    d2 = DeleteDialog([b], set())
    qtbot.addWidget(d2)
    assert d2.starred_box is None and d2.delete_button.isEnabled() and not d2.force_starred


# ---- settings dialog -------------------------------------------------------------------------


def test_settings_retention_preview_and_apply(qtbot, svc, env) -> None:
    for _ in range(4):
        svc.create_backup("my_summer_car", allow_duplicate=True)
        env.clock.advance(minutes=1)
    d = SettingsDialog(svc)
    qtbot.addWidget(d)
    assert "0 backup(s) would be marked" in d.preview.text()
    d.keep.setValue(2)
    assert "2 backup(s) would be marked" in d.preview.text()
    assert svc.settings.retention.keep == 10  # preview has no side effects
    assert not any(r.is_marked for r in svc.backups())
    d.level.setValue(5)
    assert d.apply()
    assert svc.settings.retention.keep == 2 and svc.settings.compression.level == 5
    assert len(svc.retention_status().marked) == 2
    assert "Changes apply to newly marked" in d.grace.toolTip()


def test_settings_override_and_clear(qtbot, make_window, svc, env) -> None:
    w = make_window()
    d = SettingsDialog(svc, w, tab="steam")
    qtbot.addWidget(d)
    assert d.tabs.currentIndex() == 3
    assert str(env.steam.libs[1]) in [
        d.libraries.item(i).text() for i in range(d.libraries.count())
    ]
    d.override_path.setText(str(env.tmp / "bogus"))
    assert d.apply()
    w.after_settings()
    assert w.games.model.index(0).data(SUBTITLE_ROLE) == "Save folder not found"
    assert "doesn't exist" in w.header.stats.text()
    assert not w.actions["backup"].isEnabled()
    d.override_path.setText("")
    assert d.apply()
    w.after_settings()
    assert "my_summer_car" not in svc.settings.module_overrides
    assert "6 files" in w.header.stats.text()


def test_settings_module_dirs_reload(qtbot, make_window, svc, env) -> None:
    mods = env.tmp / "mods"
    stage_modules(mods, "good")
    w = make_window()
    d = SettingsDialog(svc, w, tab="modules")
    qtbot.addWidget(d)
    d.pick_directory = lambda title="": str(mods)
    d.module_dirs.add_button.click()
    assert d.module_dirs.values() == [str(mods)]
    d.reload_button.click()
    assert d.modules_table.rowCount() == 2
    w.after_settings()
    assert {r.module_id for r in w.games.model.rows} == {"my_summer_car", "good_game"}
    d.module_dirs.list.setCurrentRow(0)
    d.module_dirs.remove_button.click()
    d.reload_button.click()
    w.after_settings()
    assert {r.module_id for r in w.games.model.rows} == {"my_summer_car"}


# ---- main window wiring ----------------------------------------------------------------------


def test_full_flow_backup_restore_delete(qtbot, make_window, svc, env) -> None:
    w = make_window()
    w.flows.backup.run("my_summer_car", "default", "baseline", "", False)
    qtbot.waitUntil(lambda: len(svc.backups()) == 1, timeout=5000)
    wait_idle(qtbot, w)
    base = svc.backups()[0]
    make_msc_save(env.save_dir, money=5.0)
    env.clock.advance(minutes=1)

    class Accept:
        def __init__(self, inner):
            self.inner = inner

        def exec(self):
            return 1

        def selected_files(self):
            return self.inner.selected_files()

        def backup_current(self):
            return self.inner.backup_current()

    w.flows.restore.make_dialog = lambda rec: Accept(restore_dialog_for(svc, rec.id, w))
    w.backups.select(base.id)
    w.actions["restore"].trigger()
    qtbot.waitUntil(lambda: len(svc.backups()) == 2, timeout=5000)
    wait_idle(qtbot, w)
    pre = next(r for r in svc.backups() if r.pre_restore_for == base.id)
    assert w.messages[-1][2].startswith("Restored 4 files. Your previous save was kept as backup")
    assert any(
        _kind == "Before restore"
        for _kind in (w.backups.proxy.index(i, 3).data() for i in range(2))
    )
    meta = svc.get_module("my_summer_car").extract_metadata(env.save_dir, svc._ctx("my_summer_car"))
    assert meta["money"].value == 2736.99

    class AcceptDelete:
        force_starred = False

        def exec(self):
            return 1

    w.flows.delete.make_dialog = lambda recs: AcceptDelete()
    w.backups.select(pre.id)
    w.actions["delete"].trigger()
    qtbot.waitUntil(lambda: len(svc.backups()) == 1, timeout=5000)
    wait_idle(qtbot, w)
    assert w.backups.proxy.rowCount() == 1


def test_restore_failure_message(qtbot, make_window, svc, env, monkeypatch) -> None:
    from saver.core.errors import RestoreError

    r = _changed_backup(svc, env)
    w = make_window()

    def boom(*a, **k):
        raise RestoreError(
            "Restore stopped after 1 files", replaced=["items.txt"], pre_restore_id="abc"
        )

    monkeypatch.setattr(svc, "restore", boom)
    w.flows.restore.run(r.id, ["items.txt"], True)
    qtbot.waitUntil(lambda: bool(w.messages), timeout=5000)
    kind, _title, text = w.messages[-1]
    assert kind == "critical" and "items.txt" in text and "abc" in text


def test_retention_banner_actions(qtbot, make_window, svc, env) -> None:
    for _ in range(3):
        svc.create_backup("my_summer_car", allow_duplicate=True)
        env.clock.advance(minutes=1)
    s = svc.settings.clone()
    s.retention.keep = 1
    svc.update_settings(s)
    w = make_window()
    b = w.banners.banner("retention")
    assert [x.text() for x in b.buttons] == ["Show", "Delete now"]
    b.buttons[0].click()
    assert w.backups.proxy.mode == "marked" and w.backups.proxy.rowCount() == 2
    w.prompter.answers[:] = [True]
    b.buttons[1].click()
    qtbot.waitUntil(lambda: len(svc.backups()) == 1, timeout=5000)
    wait_idle(qtbot, w)
    assert "retention" not in w.banners.visible_keys()


def test_context_menu_and_double_clicks(qtbot, make_window, svc, env, monkeypatch) -> None:
    r = svc.create_backup("my_summer_car", star=True).record
    w = make_window()
    w.backups.select(r.id)
    menu = w.actions.build_context_menu()
    texts = [a.text().replace("&", "") for a in menu.actions() if not a.isSeparator()]
    assert texts == ["Restore…", "Unstar", "Edit label…", "Open backups folder", "Delete…"]
    w.actions["open_backups"].trigger()
    assert env.platform.opened[-1] == (env.data / r.archive).parent
    opened = []
    w.flows.settings.make_dialog = lambda tab: (
        opened.append(tab) or type("D", (), {"exec": lambda self: 0})()
    )
    shutil.rmtree(env.steam.user_dirs[516750].parents[3])
    w.refresh()
    w.games.activated.emit(w.games.model.rows[0])
    assert opened == ["steam"]


def test_marked_record_greys_restore(make_window, svc) -> None:
    r = svc.create_backup("my_summer_car").record
    r.retention = Retention(RetentionState.MARKED, "2026-10-31T19:30:00Z", "2026-12-30T19:30:00Z")
    w = make_window()
    w.backups.select(r.id)
    assert w.actions["restore"].isEnabled()  # marked backups can still be restored


def test_adopt_banner_import(qtbot, svc, env, make_window) -> None:
    from saver.core.ledger import Ledger

    r = svc.create_backup("my_summer_car", label="lost").record
    svc.close()
    p = env.data / "ledger.json"
    led, _ = Ledger.load(p)
    led.remove(r.id)
    led.save(p, env.clock)
    svc2 = env.open("gui")
    try:
        w = make_window(svc2)
        b = w.banners.banner("startup-adopt")
        assert b is not None and b.text() == "1 untracked archive(s) found"
        assert [x.text() for x in b.buttons] == ["Import", "Details"]
        b.buttons[0].click()
        qtbot.waitUntil(lambda: bool(w.messages), timeout=5000)
        wait_idle(qtbot, w)
        assert w.messages[-1][2].startswith("Imported 1 backup(s).")
        assert "startup-adopt" not in w.banners.visible_keys()
        assert w.backups.proxy.rowCount() == 1
    finally:
        svc2.close()
