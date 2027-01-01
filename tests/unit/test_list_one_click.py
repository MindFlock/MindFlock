"""The Left over list on its own ("List, one click", 2026-12-30): every closed
session's folder that can go, with its size and why in one line, the total
you would free, one Remove per row and "Remove all that are safe"
(core/finished_tidy_driver.py ``judge``/``ready``/``remove_ready``,
``POST /api/leftovers/remove``), and the one-time switch that turns an
automatic tidy from before 1.0 off (core/tidy_default.py). Scratch home only."""

from __future__ import annotations

import os
import time

import pytest

from backend.web.core import finished_tidy_driver as ftd
from backend.web.core import tidy_default as td
from backend.web.core import worktree_gc_driver as drv

from tests.unit.test_finished_tidy import closed, env, write  # noqa: F401


class _NoProcs:
    def using(self, p):
        return ""


@pytest.fixture
def home(env, monkeypatch):  # noqa: F811
    monkeypatch.setattr(drv, "_procs", lambda: _NoProcs())
    monkeypatch.setattr(drv, "_clone_roots", lambda: [])
    monkeypatch.setattr(drv.dl, "agent_made", lambda: set())
    monkeypatch.setattr(ftd, "_ready", {})
    monkeypatch.setattr(ftd, "_judging", {"running": False})
    monkeypatch.setattr(ftd, "_why_said", {})
    monkeypatch.setattr(ftd, "_kept_bytes", {})
    return env


def test_the_list_says_size_and_why_and_the_total_and_removes_nothing(home):
    _e, safe = closed(home, "done", ago=5 * 3600)  # backlog or not: all listed
    _w, wip = closed(home, "wip")
    write(os.path.join(safe, "big.bin"), "x" * 50000)
    os.remove(os.path.join(safe, "big.bin"))  # clean again: only committed files
    write(os.path.join(wip, "draft.txt"), "wip\n")
    out = ftd.judge(None)
    (it,) = out["items"]
    assert it["path"] == safe and it["id"] == "done-1" and it["title"] == "done"
    assert it["bytes"] > 0 and out["bytes"] == it["bytes"] and out["count"] == 1
    assert it["why"] == (
        "Nothing to lose: every commit is on its branch u/done and nothing is "
        "uncommitted. Reopen brings the folder back."
    )
    # The kept one is not offered, and its reason is there for its own row.
    from backend.web.core import worktree_gc as gc

    assert ftd._why_said[gc.norm(wip)]
    assert os.path.isdir(safe) and os.path.isdir(wip)


def test_asking_never_waits_on_the_judgement(home, monkeypatch):
    started = []
    monkeypatch.setattr(ftd, "_judge_in_background", lambda srv: started.append(1))

    class _T:
        def __init__(self, target, args, name, daemon):
            self.t = target

        def start(self):
            self.t(None)

    monkeypatch.setattr(ftd.threading, "Thread", _T)
    got = ftd.ready(None)
    assert got == {"judging": True} and started == [1]
    ftd._judging["running"] = False
    ftd._ready.update({"items": [], "bytes": 0, "count": 0, "at": time.time()})
    assert ftd.ready(None)["items"] == [] and started == [1]  # fresh: no new judgement
    ftd.ready(None, refresh=True)
    assert started == [1, 1]


def test_remove_takes_only_what_is_still_safe_and_says_why_for_the_rest(home):
    _e, safe = closed(home, "done")
    _w, wip = closed(home, "wip")
    ftd._ready.update(ftd.judge(None))
    write(os.path.join(wip, "draft.txt"), "wip\n")  # changed since the list
    res = ftd.remove_ready(None, ["done-1", "wip-1", "nope"])
    assert [r["id"] for r in res["removed"]] == ["done-1"] and res["bytes"] > 0
    assert set(res["kept"]) == {"wip-1", "nope"}
    assert "Recently closed" in res["kept"]["nope"]
    assert not os.path.exists(safe) and os.path.isfile(os.path.join(wip, "draft.txt"))
    assert [i["id"] for i in ftd._ready["items"]] == ["wip-1"]


def test_the_remove_route_is_the_owners_and_wants_ids(home, monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web import server
    from backend.web.routes import cleanup as routes

    calls = []
    monkeypatch.setattr(
        ftd, "remove_ready", lambda srv, ids: calls.append(ids) or {"removed": []}
    )
    c = TestClient(
        server.app, client=("127.0.0.1", 50000), headers={"host": "127.0.0.1"}
    )
    assert (
        TestClient(server.app)
        .post("/api/leftovers/remove", json={"ids": ["a"]})
        .status_code
        == 403
    )  # not this computer's owner
    assert c.post("/api/leftovers/remove", json={}).status_code == 400
    assert c.post("/api/leftovers/remove", json={"ids": [1]}).status_code == 400
    assert c.post("/api/leftovers/remove", json={"ids": ["a"]}).json() == {
        "removed": []
    }
    assert calls == [["a"]]

    async def no(_r):
        return False

    monkeypatch.setattr(routes, "_owner", no)
    assert c.post("/api/leftovers/remove", json={"ids": ["a"]}).status_code == 403
    assert calls == [["a"]]


# ------------------------------------------------------------- the switch


@pytest.fixture
def mode(env, monkeypatch):  # noqa: F811
    from backend.config import settings as st

    def set_(m):
        st.update_settings(cleanup={"mode": m} if m else {})
        return m

    return set_


def _stored():
    from backend.config.settings import load_settings

    return load_settings().cleanup.mode


def test_an_auto_from_before_is_switched_off_once(mode):
    mode("auto")
    rec = td.switch_once(now=5.0)
    assert rec == {"at": 5.0, "was": "auto", "switched": True}
    assert _stored() == "off" and td.switched_off()
    mode("auto")  # chosen again afterwards: the person's word stands
    assert td.switch_once() is None and _stored() == "auto"


@pytest.mark.parametrize("was", ["", "ask"])
def test_an_earlier_v1_whose_tidy_ran_is_told_and_its_choice_kept(mode, was):
    mode(was)
    st = drv._state()
    st["tidy_since"] = 1.0  # the finished-folder tidy ran here before
    drv._save_state(st)
    assert td.switch_once()["switched"] is True
    assert _stored() == was and td.switched_off()


@pytest.mark.parametrize("was", ["", "off"])
def test_a_new_install_or_one_that_chose_off_is_not_told(mode, was):
    mode(was)
    assert td.switch_once()["switched"] is False
    assert not td.switched_off()


def test_unreadable_settings_switch_nothing_and_try_again(mode, monkeypatch):
    monkeypatch.setattr(td, "_mode", lambda: None)
    assert td.switch_once() is None
    assert td.KEY not in drv._state()


def test_the_config_says_it_once_switched(mode, monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web import server

    mode("auto")
    td.switch_once()
    assert TestClient(server.app).get("/api/config").json()["tidy_switched_off"] is True


def test_the_default_offers_nothing(home, monkeypatch):
    """Never chosen is Off: no notice either (the offer is Ask me's)."""
    monkeypatch.setattr(ftd, "raw_mode", lambda: "")
    monkeypatch.setattr(ftd, "OFFER_COUNT", 1)
    monkeypatch.setattr(ftd, "_backlog", {})
    closed(home, "old", ago=5 * 3600)
    ftd.since(now=time.time() - 2 * 3600)
    assert ftd.maybe_offer(None) is False


def test_an_automatic_sleep_is_not_a_press():
    """Only the person's sleep (the route, ``mindflock sleep``: REASON_MANUAL)
    lets the reap end what is left; idle and memory sleeps only list it."""
    from pathlib import Path

    from backend.web.core import sleep

    src = (
        Path(__file__).resolve().parents[2] / "backend/web/core/sleep.py"
    ).read_text()
    assert (
        "_reap(tree, pressed=reason == REASON_MANUAL, title=title, folder=folder)"
        in src
    )
    assert (
        src.count("REASON_MANUAL)") == 1
        and "put_to_sleep(srv, inst, title, REASON_MANUAL)" in src
    )
    assert sleep.REASON_MANUAL == "manual"
