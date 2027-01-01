"""The server side of finished work's folders (core/finished_tidy_driver.py):
nothing goes by itself unless the person chose auto (the default, ask and
off remove nothing: "List, one click", 2026-12-30), the offer is made once
under ask, and Clear it takes the whole backlog at once with one progress
line. Scratch home only."""

from __future__ import annotations

import os
import time

import pytest

from backend.web.core import events as events_mod
from backend.web.core import finished_tidy_driver as ftd
from backend.web.core import worktree_gc_driver as drv

from tests.unit.test_finished_tidy import closed, env, write  # noqa: F401


class _NoProcs:
    def using(self, p):
        return ""


@pytest.fixture
def home(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(drv, "_procs", lambda: _NoProcs())
    monkeypatch.setattr(drv, "_clone_roots", lambda: [])  # scratch home only
    monkeypatch.setattr(drv.dl, "agent_made", lambda: set())
    monkeypatch.setattr(ftd, "_kept", {})
    monkeypatch.setattr(ftd, "_backlog", {})
    monkeypatch.setattr(ftd, "_clearing", {})
    emitted = []
    monkeypatch.setattr(
        events_mod.BUS, "emit", lambda name, **kw: emitted.append((name, kw))
    )
    env["emitted"] = emitted
    return env


def _mode(monkeypatch, mode):
    monkeypatch.setattr(ftd, "raw_mode", lambda: mode)


@pytest.mark.parametrize("mode", ["", "ask"])
def test_the_default_and_ask_remove_nothing(home, monkeypatch, mode):
    _mode(monkeypatch, mode)
    old, p_old = closed(home, "old", ago=5 * 3600)
    ftd.since(now=time.time() - 2 * 3600)  # this version arrived 2h ago
    new, p_new = closed(home, "new", ago=3600)
    assert ftd.tidy_pass(None) == {"mode": mode or "off"}
    assert os.path.isdir(p_new) and os.path.isdir(p_old)


def test_auto_takes_new_work_by_itself(home, monkeypatch):
    _mode(monkeypatch, "auto")
    ftd.since(now=time.time() - 2 * 3600)
    new, p_new = closed(home, "new", ago=3600)
    assert ftd.tidy_pass(None)["tidied"] == 1
    assert not os.path.exists(p_new)


def test_off_does_nothing(home, monkeypatch):
    _mode(monkeypatch, "off")
    ftd.since(now=time.time() - 2 * 3600)
    new, p_new = closed(home, "new", ago=3600)
    assert ftd.tidy_pass(None) == {"mode": "off"}
    assert os.path.isdir(p_new)


def test_auto_takes_the_backlog_too_and_offers_nothing(home, monkeypatch):
    _mode(monkeypatch, "auto")
    old, p_old = closed(home, "old", ago=5 * 3600)
    ftd.since(now=time.time() - 2 * 3600)
    assert ftd.tidy_pass(None)["tidied"] == 1
    assert not os.path.exists(p_old)
    assert ftd.maybe_offer(None) is False


def test_the_backlog_is_offered_once_then_cleared_at_once(home, monkeypatch):
    _mode(monkeypatch, "ask")
    monkeypatch.setattr(ftd, "OFFER_COUNT", 2)
    paths = [closed(home, "old%d" % i, ago=5 * 3600)[1] for i in range(3)]
    keep = closed(home, "wip", ago=5 * 3600)[1]
    write(os.path.join(keep, "draft.txt"), "wip\n")
    ftd.since(now=time.time() - 2 * 3600)
    assert ftd.maybe_offer(None) is True
    ((name, kw),) = home["emitted"]
    assert name == "system.cleanup_available" and kw["data"]["kind"] == "finished"
    assert kw["data"]["count"] == 3
    assert kw["data"]["detail"].endswith(
        "of finished work can go. Everything is saved in git."
    )
    assert ftd.maybe_offer(None) is False  # once
    st = ftd.status(None)
    assert st["offer"] == "shown" and st["backlog"]["count"] == 3
    assert [k["path"] for k in st["backlog"]["kept"]] == [keep]

    assert ftd.clear_backlog(None)["started"]
    for _ in range(200):
        if not ftd._clearing.get("running"):
            break
        time.sleep(0.05)
    assert ftd._clearing["tidied"] == 3 and ftd._clearing["done"] == 4
    assert not any(os.path.exists(p) for p in paths)
    assert os.path.isfile(os.path.join(keep, "draft.txt"))
    assert ftd.status(None)["line"].startswith("Cleared 3 folders")
    assert drv._state()["tidy_offer"] == "cleared"


def test_not_now_puts_the_offer_away_for_good(home, monkeypatch):
    _mode(monkeypatch, "ask")
    monkeypatch.setattr(ftd, "OFFER_COUNT", 1)
    closed(home, "old", ago=5 * 3600)
    ftd.since(now=time.time() - 2 * 3600)
    ftd.not_now()
    assert ftd.maybe_offer(None) is False and not home["emitted"]


def test_a_folder_the_pass_kept_is_not_looked_at_every_pass(home, monkeypatch):
    _mode(monkeypatch, "auto")
    ftd.since(now=time.time() - 2 * 3600)
    e, p = closed(home, "wip", ago=3600)
    write(os.path.join(p, "draft.txt"), "wip\n")
    assert ftd.tidy_pass(None)["tidied"] == 0
    calls = []
    monkeypatch.setattr(ftd.ft, "check", lambda *a, **k: calls.append(1))
    ftd.tidy_pass(None)
    assert calls == []


def test_a_pass_reads_its_processes_again_when_they_are_old(home):
    u = ftd._usage(None)
    assert u.refresh_procs is drv.procs_now  # never the 5 s cache
    assert time.monotonic() - u.procs_at < 5


def test_the_stray_sweep_is_told_every_folder_something_names(home, monkeypatch):
    from backend.session.git import created

    entry, path = closed(home, "w1")
    made = os.path.join(home["root"], "u", "made_18a2b3c4d5e6f708")
    created.record_created(made, home["repo"], "u/made", title="made")
    monkeypatch.setattr(
        drv, "_disk_instances", lambda: [{"worktree": {"worktree_path": "/x/open"}}]
    )
    named = ftd._named(None)
    assert {path, made, "/x/open"} <= named


def _many(home, n_gone=400, n_recent=30):
    """430 closed entries: most tidied already, the rest closed a minute ago."""
    from backend.web.core import finished_tidy as ft
    from backend.web.core import recently_closed as rc

    now = time.time()
    iso = lambda t: time.strftime(
        "%Y-%m-%dT%H:%M:%S%z", time.localtime(t)
    )  # noqa: E731
    items = []
    for i in range(n_gone + n_recent):
        folder = os.path.join(home["root"], "u", "s%03d_%016x" % (i, i))
        recent = i >= n_gone
        if recent:
            os.makedirs(folder)
            os.utime(folder, (now - 7200, now - 7200))  # empty and old: only
            # their names keep them from the stray sweep
        e = {
            "id": "s%d" % i,
            "title": "s%d" % i,
            "folder": folder,
            "closed_at": iso(now - (60 if recent else 5 * 86400)),
            "data": {
                "spawned": True,
                "worktree": {"repo_path": home["repo"], "worktree_path": folder},
            },
        }
        if not recent:
            e[ft.MARK] = {"state": "gone", "head": "0" * 40, "repo": home["repo"]}
        items.append(e)
    rc.update(lambda old: old + items)


def test_a_pass_with_nothing_to_do_stays_cheap_on_430_entries(home, monkeypatch):
    """Nothing due: no usage is built (no process scan), no git is run."""
    _mode(monkeypatch, "auto")
    _many(home)

    def never(*a, **k):
        raise AssertionError("a pass with nothing to do built a usage")

    monkeypatch.setattr(drv, "build_usage", never)
    monkeypatch.setattr(ftd, "_strays_at", [time.time()])  # strays: hourly
    t0 = time.perf_counter()
    res = ftd.tidy_pass(None)
    took = time.perf_counter() - t0
    assert res.get("tidied") == 0, res
    assert took < 1.0, took


def test_the_hourly_stray_sweep_stays_cheap_on_430_entries(home, monkeypatch):
    _many(home)
    monkeypatch.setattr(ftd, "_strays_at", [0.0])
    t0 = time.perf_counter()
    res = ftd._sweep_strays(None, time.time())
    took = time.perf_counter() - t0
    assert res["empty"] == []  # the 30 open folders are named: they stay
    assert took < 2.0, took


def test_why_a_folder_is_kept_is_logged_once_per_reason(monkeypatch):
    from types import SimpleNamespace

    from backend.web.core import finished_tidy_driver as d

    said = []
    srv = SimpleNamespace(
        log=SimpleNamespace(InfoLog=SimpleNamespace(Printf=lambda f, m: said.append(m)))
    )
    monkeypatch.setattr(d, "_why_said", {})
    a, b = "/wt/u/a", "/wt/u/b"
    d.say_why_kept(srv, {a: "it has changes nobody committed"}, [a, b])
    d.say_why_kept(srv, {a: "it has changes nobody committed"}, [a, b])
    assert said == ["keeps /wt/u/a: it has changes nobody committed"]
    d.say_why_kept(srv, {a: "git has it locked", b: ""}, [a, b])
    assert said[-1] == "keeps /wt/u/a: git has it locked" and len(said) == 2
    # Gone from every list: forgotten, so its next reason is said again.
    d.say_why_kept(srv, {}, [])
    assert d._why_said == {}


def test_the_tidy_pass_prunes_the_inbox_only_with_a_way_to_tell_whats_in_use(
    monkeypatch,
):
    from types import SimpleNamespace

    from backend.web.core import finished_tidy_driver as d
    from backend.web.core import inbox

    calls = []
    monkeypatch.setattr(
        inbox,
        "prune",
        lambda days, in_use, now=None: calls.append((days, in_use)) or ["/x"],
    )
    monkeypatch.setattr(d, "_inbox_at", [0.0])
    log = SimpleNamespace(InfoLog=SimpleNamespace(Printf=lambda f, m: None))
    use = lambda p: False  # noqa: E731
    assert d._prune_inbox(SimpleNamespace(log=log, _inbox_in_use=use), 10_000.0) == [
        "/x"
    ]
    assert calls and calls[0][1] is use
    # Within the interval: not again.
    assert d._prune_inbox(SimpleNamespace(log=log, _inbox_in_use=use), 10_001.0) == []
    monkeypatch.setattr(d, "_inbox_at", [0.0])
    calls.clear()
    assert d._prune_inbox(SimpleNamespace(log=log), 20_000.0) == [] and calls == []
