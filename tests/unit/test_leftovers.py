"""Left over (``backend.web.core.leftovers``) and the intake auto-close.

Pinned here:

* each kind of leftover and its safe action — finished (nothing to lose),
  a ticket session whose PR merged, unmerged commits (close, keep the
  branch), pushed with its parent gone, uncommitted changes (open, never
  closed from here), a background job (shown with its age), and a worker
  given more since its report that has been quiet for hours;
* the gates: a working child is never listed; a parent still working holds
  its workers back; "quiet for hours" means hours; the parent asking (the
  MCP tidy) waives both;
* the bulk close: re-judged at close time; the planted dirty worker is
  never closed, even when named; ticked keep-branch rows close; the parent
  tidy leaves unmerged ones unless keep_branch;
* intake sessions: a merged or closed PR closes it (tree clean, nothing past
  the PR's head), an open PR keeps it;
* the routes' body checks.

The server slice is faked (the auto-close suite's fakes); no tmux, no real
engine, no real ~/.mindflock (conftest points the stores at tmp files).
"""

from __future__ import annotations

import threading
from types import SimpleNamespace

import pytest

from backend.config import settings as S
from backend.web.core import auto_close as ac
from backend.web.core import engine as engine_mod
from backend.web.core import events as events_mod
from backend.web.core import leftovers as lo
from backend.web.core import sleep
from backend.web.core import team_runs
from tests.unit.test_auto_close import GRACE, NOW, _disk, _Inst, _row, _Srv

HOURS = 3 * 3600.0


class _Git:
    """``gitlocal`` as the intake rule asks it."""

    def __init__(self, dirty=False, head="abc", ahead=()):
        self.dirty, self.head, self.ahead = dirty, head, list(ahead)

    def is_dirty(self, wt):
        return self.dirty

    def head_sha(self, wt):
        return self.head

    def commits_between(self, wt, base, tip="HEAD", limit=20):
        return list(self.ahead)

    def canonical_repo_root(self, wt):
        return "/repo"

    def git(self, *a):
        return None


@pytest.fixture(autouse=True)
def _quiet(monkeypatch, tmp_path):
    monkeypatch.setattr(sleep, "_outside_clients", lambda name: 0)
    monkeypatch.setattr(team_runs, "owner_of_title", lambda title, exclude_run="": None)
    monkeypatch.setattr(ac, "_route_running", lambda title, parent, created=None: False)
    monkeypatch.setattr(ac, "_pending_timers", lambda inst, title: [])
    monkeypatch.setattr(ac, "_git", lambda: _Git())
    wt = tmp_path / "wt"
    wt.mkdir()
    monkeypatch.setattr(_Inst, "GetWorktreePath", lambda self: str(wt))
    ac._VERDICTS.clear()
    lo.forget_cache()
    yield
    ac._VERDICTS.clear()
    lo.forget_cache()


def _accounted(monkeypatch, ok, how):
    monkeypatch.setattr(
        ac,
        "work_accounted",
        lambda srv, inst, title, row, parent, orphan: (ok, how),
    )


def _world(*workers, rows=None, monkeypatch=None):
    srv = _Srv(_Inst("lead", parent="", spawned=False, branch="mf/lead"), *workers)
    srv.activity["lead"] = "idle"
    rows = rows if rows is not None else [_row(w.Title) for w in workers]
    rows = rows + [_row("lead", last_report=None)]
    if monkeypatch is not None:
        monkeypatch.setattr(events_mod, "sessions_snapshot", lambda: rows)
        monkeypatch.setattr(
            engine_mod, "disk_view", lambda: _disk(*srv.ENGINE.instances)
        )
    return srv, {r["title"]: r for r in rows}


def _classify(srv, rows, title, **kw):
    return lo.classify(
        srv,
        srv.ENGINE.instances[title],
        title,
        rows[title],
        NOW,
        GRACE,
        disk=_disk(*srv.ENGINE.instances),
        **kw,
    )


def _old(**kw):
    """A row quiet for hours, reported done hours ago."""
    rep = {"id": "m", "status": "done", "summary": "ok", "ts": NOW - HOURS}
    base = dict(activity_since=NOW - HOURS, last_report=rep)
    base.update(kw)
    return base


# --------------------------------------------------------------------------- #
# the kinds
# --------------------------------------------------------------------------- #
def test_unmerged_commits_close_but_keep_the_branch(monkeypatch):
    _accounted(monkeypatch, False, ac.R_UNMERGED)
    monkeypatch.setattr(ac, "_git", lambda: _Git(ahead=["c1", "c2", "c3"]))
    w = _Inst("lab-odd", base="base0")
    srv, rows = _world(w, rows=[_row("lab-odd", **_old())])
    item = _classify(srv, rows, "lab-odd")
    assert item["kind"] == lo.K_UNMERGED
    assert item["action"] == lo.A_KEEP_BRANCH and item["safe"] is False
    assert item["commits"] == 3
    assert "mf/lab-odd" in item["reason"] and "keeps the branch" in item["reason"]
    assert item["parent"] == "lead" and item["parent_gone"] is False
    assert item["age_s"] == HOURS


def test_uncommitted_changes_need_a_look(monkeypatch):
    _accounted(monkeypatch, False, ac.R_DIRTY)
    srv, rows = _world(_Inst("lab-judge"), rows=[_row("lab-judge", **_old())])
    item = _classify(srv, rows, "lab-judge")
    assert (item["kind"], item["action"], item["safe"]) == (
        lo.K_DIRTY,
        lo.A_OPEN,
        False,
    )
    assert "never closed from here" in item["reason"]


def test_a_background_job_is_shown_with_its_age(monkeypatch):
    _accounted(monkeypatch, True, ac.W_MERGED)
    job = {
        "id": "j1",
        "command": "until ! pgrep -f x; do sleep 5; done",
        "state": "stuck",
        "started": NOW - 2 * HOURS,
    }
    srv, rows = _world(
        _Inst("lab-logo"), rows=[_row("lab-logo", **_old(background=[job]))]
    )
    item = _classify(srv, rows, "lab-logo")
    assert (item["kind"], item["action"]) == (lo.K_JOB, lo.A_OPEN)
    assert item["jobs"][0]["age_s"] == 2 * HOURS
    assert item["jobs"][0]["state"] == "stuck"
    assert "pgrep" in item["reason"] and "(stuck)" in item["reason"]


def test_given_more_since_its_report_and_quiet_for_hours(monkeypatch):
    _accounted(monkeypatch, True, ac.W_NO_COMMITS)
    srv, rows = _world(_Inst("lab-reference"), rows=[_row("lab-reference", **_old())])
    srv._MAIL_STATE["lab-reference"] = {"sent_at": NOW - HOURS + 60}
    item = _classify(srv, rows, "lab-reference")
    assert item["held_by"] == ac.R_NEW_WORK
    assert (item["kind"], item["action"]) == (lo.K_FINISHED, lo.A_CLOSE)
    assert "made no commits" in item["reason"]
    # Quiet for half an hour only: still its own business.
    rows["lab-reference"]["activity_since"] = NOW - 1800
    rows["lab-reference"]["last_report"]["ts"] = NOW - 1900
    srv._MAIL_STATE["lab-reference"] = {"sent_at": NOW - 1850}
    assert _classify(srv, rows, "lab-reference") is None


def test_finished_with_nothing_to_lose_is_listed_only_when_the_sweep_is_off(
    monkeypatch,
):
    _accounted(monkeypatch, True, ac.W_MERGED)
    srv, rows = _world(_Inst("w"), rows=[_row("w", **_old())])
    # The sweep closes it within a minute: not a leftover.
    assert _classify(srv, rows, "w") is None
    S.save_settings(S.Settings.from_dict({"general": {"auto_close_children": False}}))
    item = _classify(srv, rows, "w")
    assert (item["kind"], item["action"], item["safe"]) == (
        lo.K_FINISHED,
        lo.A_CLOSE,
        True,
    )


def test_pushed_with_its_parent_gone(monkeypatch):
    _accounted(monkeypatch, True, ac.W_PUSHED)
    w = _Inst("w", parent="gone-lead")
    srv, rows = _world(w, rows=[_row("w", **_old())])
    disk = engine_mod.DiskView(
        frozenset(srv.ENGINE.instances), {"gone-lead": NOW - HOURS}
    )
    item = lo.classify(srv, w, "w", rows["w"], NOW, GRACE, disk=disk)
    assert (item["kind"], item["action"]) == (lo.K_PUSHED_ORPHAN, lo.A_KEEP_BRANCH)
    assert item["parent_gone"] is True and item["parent"] == "gone-lead"


# --------------------------------------------------------------------------- #
# the gates
# --------------------------------------------------------------------------- #
def test_a_working_child_is_never_listed(monkeypatch):
    _accounted(monkeypatch, False, ac.R_UNMERGED)
    for kw in (
        dict(activity="working"),
        dict(asking={"q": "?"}),
        dict(last_report={"status": "blocked", "ts": NOW - HOURS}),
    ):
        srv, rows = _world(_Inst("w"), rows=[_row("w", **_old(**kw))])
        assert _classify(srv, rows, "w") is None, kw
        assert _classify(srv, rows, "w", parent_done=True) is None, kw


def test_a_parent_still_working_holds_its_workers_back(monkeypatch):
    _accounted(monkeypatch, False, ac.R_UNMERGED)
    srv, rows = _world(_Inst("w"), rows=[_row("w", **_old())])
    srv.activity["lead"] = "working"
    assert _classify(srv, rows, "w") is None
    # The parent asking (its work is done) waives that.
    assert _classify(srv, rows, "w", parent_done=True)["kind"] == lo.K_UNMERGED


def test_unreported_needs_hours_of_quiet_unless_the_parent_asks(monkeypatch):
    _accounted(monkeypatch, True, ac.W_NO_COMMITS)
    srv, rows = _world(
        _Inst("w"),
        rows=[_row("w", last_report=None, activity_since=NOW - 1800)],
    )
    assert _classify(srv, rows, "w") is None
    assert _classify(srv, rows, "w", parent_done=True)["kind"] == lo.K_FINISHED
    rows["w"]["activity_since"] = NOW - HOURS
    assert _classify(srv, rows, "w")["action"] == lo.A_CLOSE


def test_the_persons_own_session_is_never_listed(monkeypatch):
    _accounted(monkeypatch, True, ac.W_NO_COMMITS)
    me = _Inst("mine", parent="", spawned=False)
    srv, rows = _world(me, rows=[_row("mine", **_old())])
    assert _classify(srv, rows, "mine") is None


# --------------------------------------------------------------------------- #
# intake sessions
# --------------------------------------------------------------------------- #
def _ticket(srv_pr_state, **git):
    w = _Inst("sc-25847", branch="feature/sc-25847/fix")
    srv, rows = _world(w, rows=[_row("sc-25847", branch=w.Branch, **_old())])
    if srv_pr_state:
        srv.pr[w.Branch] = {"state": srv_pr_state, "head": "abc", "url": "u"}
    return srv, rows, w


def test_a_ticket_session_whose_pr_merged_closes_itself():
    srv, rows, w = _ticket("MERGED")
    verdict, why, _ = ac.judge(srv, w, w.Title, rows[w.Title], NOW, GRACE)
    assert (verdict, why) == (ac.CLOSE, ac.W_PR_MERGED)
    srv.pr[w.Branch]["state"] = "CLOSED"
    assert ac.judge(srv, w, w.Title, rows[w.Title], NOW, GRACE)[:2] == (
        ac.CLOSE,
        ac.W_PR_CLOSED,
    )


@pytest.mark.parametrize("state", ["OPEN", None])
def test_a_ticket_session_with_an_open_pr_or_none_stays(state):
    srv, rows, w = _ticket(state)
    assert ac.judge(srv, w, w.Title, rows[w.Title], NOW, GRACE)[:2] == (
        ac.KEEP,
        ac.R_INTAKE,
    )
    assert _classify(srv, rows, w.Title) is None
    assert _classify(srv, rows, w.Title, parent_done=True) is None


def test_a_ticket_session_with_work_past_its_merged_pr_stays(monkeypatch):
    srv, rows, w = _ticket("MERGED")
    monkeypatch.setattr(ac, "_git", lambda: _Git(head="def", ahead=["c9"]))
    assert ac.judge(srv, w, w.Title, rows[w.Title], NOW, GRACE)[:2] == (
        ac.KEEP,
        ac.R_UNMERGED,
    )
    monkeypatch.setattr(ac, "_git", lambda: _Git(dirty=True))
    assert ac.judge(srv, w, w.Title, rows[w.Title], NOW, GRACE)[:2] == (
        ac.KEEP,
        ac.R_DIRTY,
    )
    assert _classify(srv, rows, w.Title)["kind"] == lo.K_DIRTY


def test_a_merged_ticket_session_is_listed_when_the_sweep_is_off():
    S.save_settings(S.Settings.from_dict({"general": {"auto_close_children": False}}))
    srv, rows, w = _ticket("MERGED")
    item = _classify(srv, rows, w.Title)
    assert (item["kind"], item["action"], item["intake"]) == (
        lo.K_TICKET,
        lo.A_CLOSE,
        True,
    )
    assert "PR merged" in item["reason"]


# --------------------------------------------------------------------------- #
# closing
# --------------------------------------------------------------------------- #
def _closing_world(monkeypatch, *workers, rows):
    srv, _ = _world(*workers, rows=rows, monkeypatch=monkeypatch)
    ended = []

    def _end(engine, title, wipe, pressed=False):
        assert wipe is False  # close, never delete
        assert pressed is True  # the person's Close, or an agent's tidy request
        ended.append(title)
        srv.closed_store.insert(0, {"id": title + "-1", "title": title})
        engine.instances.pop(title, None)
        return {"title": title, "wiped": False, "children": []}

    from backend.web.core import session_end

    monkeypatch.setattr(session_end, "end_session", _end)
    emitted = []
    monkeypatch.setattr(
        events_mod.BUS, "emit", lambda kind, **kw: emitted.append((kind, kw)) or kw
    )
    srv.ended, srv.emitted = ended, emitted
    return srv


def _per_title(monkeypatch, verdicts):
    monkeypatch.setattr(
        ac,
        "work_accounted",
        lambda srv, inst, title, row, parent, orphan: verdicts[title],
    )


def test_the_bulk_close_never_closes_uncommitted_work(monkeypatch):
    S.save_settings(S.Settings.from_dict({"general": {"auto_close_children": False}}))
    _per_title(
        monkeypatch,
        {
            "done": (True, ac.W_MERGED),
            "dirty": (False, ac.R_DIRTY),
            "unmerged": (False, ac.R_UNMERGED),
            "busy": (True, ac.W_MERGED),
        },
    )
    names = ("done", "dirty", "unmerged", "busy")
    rows = [_row(t, **_old()) for t in names]
    rows[3]["activity"] = "working"
    srv = _closing_world(monkeypatch, *(_Inst(t) for t in names), rows=rows)
    listed = {i["title"]: i for i in lo.scan(srv, NOW, fresh=True)}
    assert set(listed) == {"done", "dirty", "unmerged"}  # never the busy one
    out = lo.close(list(names), srv=srv, now=NOW)
    assert srv.ended == ["done", "unmerged"]  # a ticked keep-branch row closes
    assert [c["title"] for c in out["closed"]] == ["done", "unmerged"]
    assert out["closed"][0]["id"] == "done-1"
    assert "never closed from here" in out["refused"]["dirty"]
    assert "no longer left over" in out["refused"]["busy"]
    assert "dirty" in srv.ENGINE.instances
    # The person's own click: no agent toast.
    assert not [k for k, _ in srv.emitted if k == ac.EVENT]


def test_a_close_re_judges_at_close_time(monkeypatch):
    S.save_settings(S.Settings.from_dict({"general": {"auto_close_children": False}}))
    verdicts = {"w": (True, ac.W_MERGED)}
    _per_title(monkeypatch, verdicts)
    srv = _closing_world(monkeypatch, _Inst("w"), rows=[_row("w", **_old())])
    assert [i["title"] for i in lo.scan(srv, NOW, fresh=True)] == ["w"]
    verdicts["w"] = (False, ac.R_DIRTY)  # someone edited a file since
    out = lo.close(["w"], srv=srv, now=NOW)
    assert srv.ended == [] and "Uncommitted" in out["refused"]["w"]


def test_a_live_turn_seen_at_close_time_is_refused(monkeypatch):
    S.save_settings(S.Settings.from_dict({"general": {"auto_close_children": False}}))
    _per_title(monkeypatch, {"w": (True, ac.W_MERGED)})
    srv = _closing_world(monkeypatch, _Inst("w"), rows=[_row("w", **_old())])
    srv.live.add("w")
    srv.activity["w"] = "working"
    out = lo.close(["w"], srv=srv, now=NOW)
    assert srv.ended == [] and out["refused"]["w"] == "not closed: " + ac.R_BUSY


def test_the_parent_tidy_closes_its_finished_workers(monkeypatch):
    _per_title(
        monkeypatch,
        {
            "w1": (True, ac.W_NO_COMMITS),
            "w2": (False, ac.R_UNMERGED),
            "w3": (False, ac.R_DIRTY),
            "other": (True, ac.W_NO_COMMITS),
        },
    )
    rows = [
        _row(
            "w1",
            activity_since=NOW - 60,
            last_report={"status": "done", "ts": NOW - 60},
        ),
        _row("w2", **_old()),
        _row("w3", **_old()),
        _row("other", **_old()),
    ]
    srv = _closing_world(
        monkeypatch,
        _Inst("w1"),
        _Inst("w2"),
        _Inst("w3"),
        _Inst("other", parent="someone-else"),
        _Inst("someone-else", parent="", spawned=False),
        rows=rows + [_row("someone-else", last_report=None)],
    )
    srv.activity["lead"] = "working"  # the parent itself, mid-turn, asking
    out = lo.close(srv=srv, parent="lead", now=NOW, by="agent")
    # w1 reported a minute ago (inside the grace window): the parent says
    # its work is over, so it closes now.
    assert srv.ended == ["w1"]
    assert {i["title"]: i["kind"] for i in out["left"]} == {
        "w2": lo.K_UNMERGED,
        "w3": lo.K_DIRTY,
    }
    assert out["refused"] == {}
    notices = [kw for k, kw in srv.emitted if k == ac.EVENT]
    assert len(notices) == 1 and notices[0]["data"]["titles"] == ["w1"]
    # keep_branch: the unmerged one closes too (its branch stays); the dirty
    # one never.
    out = lo.close(srv=srv, parent="lead", keep_branch=True, now=NOW, by="agent")
    assert srv.ended == ["w1", "w2"]
    assert [i["title"] for i in out["left"]] == ["w3"]
    assert "other" in srv.ENGINE.instances


def test_descendants_walks_the_tree():
    srv, _ = _world(_Inst("a"), _Inst("b", parent="a"), _Inst("c", parent="b"))
    assert lo.descendants(srv.ENGINE.instances, "lead") == ["a", "b", "c"]
    assert lo.descendants(srv.ENGINE.instances, "b") == ["c"]


# --------------------------------------------------------------------------- #
# routes
# --------------------------------------------------------------------------- #
def test_the_routes(monkeypatch):
    from fastapi.testclient import TestClient

    from backend.web import server

    seen = {}
    monkeypatch.setattr(
        lo,
        "scan",
        lambda srv=None, now=None, **kw: [
            {"title": "a", "safe": True},
            {"title": "b", "safe": False},
        ],
    )

    def _close(titles=None, **kw):
        seen.update(titles=titles, **kw)
        return {"closed": [], "refused": {}, "left": []}

    monkeypatch.setattr(lo, "close", _close)
    # Never the real engine: a stub with no sessions.
    monkeypatch.setattr(
        server, "ENGINE", SimpleNamespace(instances={}, lock=threading.RLock())
    )
    c = TestClient(server.app)
    r = c.get("/api/leftovers")
    assert r.status_code == 200
    assert r.json()["count"] == 2 and r.json()["safe"] == 1
    assert c.post("/api/leftovers/close", json={}).status_code == 400
    assert c.post("/api/leftovers/close", json={"titles": [""]}).status_code == 400
    assert c.post("/api/leftovers/close", json={"parent": 3}).status_code == 400
    r = c.post("/api/leftovers/close", json={"titles": ["a", "b"]})
    assert r.status_code == 200 and seen["titles"] == ["a", "b"]
    assert seen["by"] == "you" and seen["parent"] == ""
    # An unknown parent.
    r = c.post("/api/leftovers/close", json={"parent": "no-such-session-xyz"})
    assert r.status_code == 404
