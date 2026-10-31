from datetime import timedelta

import pytest

from saver.core import retention as retention_mod
from saver.core.clock import iso
from saver.core.models import EventType, Retention, RetentionState
from saver.core.retention import RetentionDecision, decide
from tests.builders.env import cleanup, make_env
from tests.builders.records import BASE, make_record

MARKED = RetentionState.MARKED


def _recs(n: int, **kw):
    return [make_record(i, **kw) for i in range(n)]


def _marked(rec, delete_after):
    rec.retention = Retention(MARKED, iso(BASE), delete_after)
    return rec


# ---- pure ----------------------------------------------------------------------------------


@pytest.mark.parametrize(("n", "marked"), [(9, 0), (10, 0), (11, 1), (25, 15)])
def test_counts(n: int, marked: int) -> None:
    recs = _recs(n)
    d = decide(recs, BASE, keep=10, grace_days=60)
    assert len(d.mark) == marked and d.unmark == [] and d.purge == []
    oldest = sorted(r.id for r in recs)[:marked]
    assert sorted(bid for bid, _ in d.mark) == oldest
    assert all(da == iso(BASE + timedelta(days=60)) for _, da in d.mark)


def test_unmark_after_delete() -> None:
    recs = _recs(11)
    _marked(recs[0], iso(BASE + timedelta(days=60)))
    d = decide(recs[:1] + recs[2:], BASE, keep=10, grace_days=60)  # one newer was deleted
    assert d.unmark == [(recs[0].id, "within_keep")] and d.mark == []


def test_purge_exactly_at_delete_after() -> None:
    recs = _recs(11)
    due = BASE + timedelta(days=60)
    _marked(recs[0], iso(due))
    assert decide(recs, due - timedelta(seconds=1), 10, 60).purge == []
    assert decide(recs, due, 10, 60).purge == [recs[0].id]


def test_newly_marked_not_purged_same_run() -> None:
    d = decide(_recs(11), BASE + timedelta(days=1000), 10, 60)
    assert len(d.mark) == 1 and d.purge == []


def test_mixed_kinds_count() -> None:
    recs = _recs(6) + [make_record(i, kind="pre_restore") for i in range(6, 12)]
    d = decide(recs, BASE, 10, 60)
    assert sorted(b for b, _ in d.mark) == sorted(r.id for r in recs[:2])


def test_groups_independent() -> None:
    a = _recs(11)
    b = [make_record(100 + i, location_id="other") for i in range(5)]
    c = [make_record(200 + i, module_id="game2") for i in range(11)]
    d = decide(a + b + c, BASE, 10, 60)
    assert sorted(x for x, _ in d.mark) == sorted([a[0].id, c[0].id])


def test_starred_exempt_and_not_counted() -> None:
    unstarred = _recs(12)
    starred = [make_record(100 + i, starred=True) for i in range(5)]  # newest of all
    d = decide(unstarred + starred, BASE, 10, 60)
    assert sorted(b for b, _ in d.mark) == sorted(r.id for r in unstarred[:2])
    assert not {b for b, _ in d.mark} & {r.id for r in starred}


def test_starring_marked_unmarks() -> None:
    recs = _recs(11)
    _marked(recs[0], iso(BASE + timedelta(days=60)))
    recs[0].starred = True
    d = decide(recs, BASE, 10, 60)
    assert d.unmark == [(recs[0].id, "starred")] and d.mark == [] and d.purge == []


def test_unstarring_old_gives_fresh_grace() -> None:
    recs = _recs(11)
    later = BASE + timedelta(days=30)
    d = decide(recs, later, 10, 60)
    assert d.mark == [(recs[0].id, iso(later + timedelta(days=60)))]


# ---- through the engine --------------------------------------------------------------------


@pytest.fixture
def env(tmp_path, fake_platform):
    e = make_env(tmp_path, fake_platform)
    yield e
    cleanup()


def _types(svc):
    return [e.type for e in svc.ledger.events]


def test_seventy_day_simulation(env) -> None:
    with env.open() as svc:
        ids = []
        for i in range(12):
            res = svc.create_backup("my_summer_car", label=f"b{i}")
            ids.append(res.record.id)
            env.clock.advance(minutes=1)
            if i == 10:
                assert res.warnings == [
                    "1 backup(s) are now beyond the newest 10 and will be deleted on "
                    f"{(env.clock.now() + timedelta(days=60)).date()}. Star a backup to keep "
                    "it forever."
                ]
        rs = svc.retention_status()
        assert [r.id for r in rs.marked] == ids[:2]
        assert rs.earliest_delete_after == svc.get(ids[0]).retention.delete_after
    env.clock.advance(days=59)
    with env.open() as svc:
        assert svc.startup_retention.purge == []
        assert len(svc.backups()) == 12
        [n] = svc.startup_notices
        assert n.action == "retention" and n.text.startswith("2 backup(s) are beyond the newest 10")
    env.clock.advance(days=2)
    with env.open() as svc:
        assert sorted(svc.startup_retention.purge) == sorted(ids[:2])
        assert len(svc.backups()) == 10
        purges = [e for e in svc.ledger.events if e.type == EventType.PURGE]
        assert sorted(e.backup_id for e in purges) == sorted(ids[:2])
        assert all(e.details["reason"] == "retention" for e in purges)
        assert not (env.data / f"backups/my_summer_car/default/{ids[0]}.tar.zst").exists()
        [n] = svc.startup_notices
        assert (n.action, n.text) == ("purged", "Deleted 2 expired backup(s)")
        assert n.details[0].endswith(("b0", "b1"))


def test_delete_unmarks_and_star_flow(env) -> None:
    with env.open() as svc:
        ids = []
        for _ in range(11):
            ids.append(svc.create_backup("my_summer_car").record.id)
            env.clock.advance(minutes=1)
        assert svc.get(ids[0]).is_marked
        svc.set_starred(ids[0], True)
        assert not svc.get(ids[0]).is_marked
        assert _types(svc)[-1] == EventType.UNMARK
        svc.set_starred(ids[0], False)
        assert svc.get(ids[0]).is_marked
        assert svc.get(ids[0]).retention.delete_after == iso(env.clock.now() + timedelta(days=60))
        svc.delete_backup(ids[5])
        assert not svc.get(ids[0]).is_marked
        assert svc.ledger.events[-1].details == {"reason": "within_keep"}


def test_keep_change_via_settings(env) -> None:
    with env.open() as svc:
        for _ in range(5):
            svc.create_backup("my_summer_car")
            env.clock.advance(minutes=1)
        s = svc.settings.clone()
        s.retention.keep = 2
        d = svc.update_settings(s)
        assert len(d.mark) == 3
        assert len(svc.retention_status().marked) == 3


def test_purge_guard_skips_starred(env, monkeypatch) -> None:
    with env.open() as svc:
        r = svc.create_backup("my_summer_car", star=True).record
        r.retention = Retention(MARKED, iso(env.clock.now()), iso(env.clock.now()))
        monkeypatch.setattr(
            "saver.core.engine.decide",
            lambda *a, **k: RetentionDecision(purge=[r.id]),
        )
        d = svc.apply_retention()
        assert d.purge == []
        assert svc.get(r.id).starred
        assert (env.data / r.archive).exists()


def test_pure_module_has_no_side_effects() -> None:
    recs = _recs(12)
    before = [r.to_dict() for r in recs]
    retention_mod.decide(recs, BASE, 10, 60)
    assert [r.to_dict() for r in recs] == before
