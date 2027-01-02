"""Finished sub-sessions close themselves (``backend.web.core.auto_close``).

Pinned here, one rule at a time:

* only a sub-session: agent-spawned and under a live parent (or orphaned by
  one) — never a person's own session, an adopted one, an intake session, an
  in-place / peer-shared one, a team-run member, one on a running route;
* finished: done/failed closes, blocked and no report stay, and anything sent
  to it since its report keeps it;
* accounted for: no commits of its own, merged into the parent's HEAD, a
  merged/closed PR, or handed off — pushed (local remote-tracking refs, the
  cached ls-remote beating a stale one) or its PR open at its HEAD — while
  unpushed, dirty or unknown work stays (real git repos);
* an orphan (parent gone, work unmerged) is kept and flagged;
* the grace window, typing, an attached terminal; Keep open; the setting;
* one server per config dir (the lease), and disk state, not "missing from
  my ENGINE", decides that a session or parent is gone;
* the pass: closes, logs, announces once per parent, Undo reopens + keeps.

No tmux, no real agent, no real ~/.mindflock (conftest points the stores at
tmp files): the server slice is faked.
"""

from __future__ import annotations

import datetime as _dt
import json
import os
import subprocess
import threading
import time
from types import SimpleNamespace

import pytest

from backend.config import settings as S
from backend.session.storage import Status
from backend.web.core import auto_close as ac
from backend.web.core import engine as engine_mod
from backend.web.core import events as events_mod
from backend.web.core import mailbox
from backend.web.core import sleep
from backend.web.core import team_runs

NOW = 1_800_000_000.0
GRACE = 10 * 60.0
CREATED = NOW - 3600.0


# --------------------------------------------------------------------------- #
# fakes
# --------------------------------------------------------------------------- #
class _GW:
    def __init__(self, base=""):
        self.base = base

    def GetBaseCommitSHA(self):
        return self.base


class _Inst:
    def __init__(
        self,
        title="w",
        *,
        parent="lead",
        spawned=True,
        branch="mf/w",
        status=Status.Ready,
        started=True,
        in_place=False,
        peer="",
        wt="/wt",
        base="",
        created=CREATED,
    ):
        self.Title = title
        self.Parent = parent
        self.Spawned = spawned
        self.Branch = branch
        self.Status = status
        self._started = started
        self.InPlace = in_place
        self.PeerShare = peer
        self._wt = wt
        self.Path = wt
        self._gw = _GW(base)
        self.Program = "claude"
        self.CreatedAt = (
            _dt.datetime.fromtimestamp(created).astimezone() if created else None
        )

    def Started(self):
        return self._started

    def GetWorktreePath(self):
        return self._wt

    def GetGitWorktree(self):
        return self._gw


class _Srv(SimpleNamespace):
    def __init__(self, *insts):
        super().__init__()
        self.ENGINE = SimpleNamespace(
            instances={i.Title: i for i in insts}, lock=threading.RLock()
        )
        self._HUMAN_INPUT_AT = {}
        self._QUEUE_STATE = {}
        self._MAIL_STATE = {}
        self.autopilot = set()
        self.tmux_typed = set()
        self.live = set()
        self.activity = {}
        self.pr = {}
        self.closed_store = []

    def _autopilot_running(self, title):
        return title in self.autopilot

    def _tmux_client_input_recent(self, title, within):
        return title in self.tmux_typed

    def _live_session_name(self, name):
        return name if name in {"mindflock_" + t for t in self.live} else None

    def _agent_activity(self, inst, title):
        return self.activity.get(title, "idle")

    def _background_jobs(self, inst, title):
        return None

    def _dialog_on_screen(self, inst, name):
        return False

    def _pr_info(self, wt, branch, force=False):
        return self.pr.get(branch)

    def _load_recently_closed(self):
        return list(self.closed_store)


def _row(title="w", **kw):
    r = {
        "title": title,
        "activity": "idle",
        "activity_since": NOW - 2 * GRACE,
        "last_report": {
            "id": "m1",
            "status": "done",
            "summary": "ok",
            "ts": NOW - 2 * GRACE,
        },
        "background": None,
        "asking": None,
        "sleeping": None,
        "workspace_missing": False,
        "hidden_by": "",
        "branch": "mf/" + title,
    }
    r.update(kw)
    return r


def _disk(*live, tombstoned=None):
    return engine_mod.DiskView(frozenset(live), dict(tombstoned or {}))


@pytest.fixture(autouse=True)
def _quiet(monkeypatch):
    """No tmux, no team runs, no routes; git accounted unless a test says."""
    monkeypatch.setattr(sleep, "_outside_clients", lambda name: 0)
    monkeypatch.setattr(team_runs, "owner_of_title", lambda title, exclude_run="": None)
    monkeypatch.setattr(ac, "_route_running", lambda title, parent, created=None: False)
    monkeypatch.setattr(ac, "_pending_timers", lambda inst, title: [])
    monkeypatch.setattr(
        ac,
        "work_accounted",
        lambda srv, inst, title, row, parent, orphan: (True, ac.W_MERGED),
    )
    ac._VERDICTS.clear()
    yield
    ac._VERDICTS.clear()


def _world(*extra, worker=None):
    w = worker or _Inst()
    srv = _Srv(_Inst("lead", parent="", spawned=False, branch="mf/lead"), w, *extra)
    return srv, w


def _judge(srv, inst, row=None, *, now=NOW, disk=None, store=None):
    titles = tuple(srv.ENGINE.instances)
    return ac.judge(
        srv,
        inst,
        inst.Title,
        row if row is not None else _row(inst.Title),
        now,
        GRACE,
        disk=disk if disk is not None else _disk(*titles),
        store=store,
    )


# --------------------------------------------------------------------------- #
# 1. a sub-session
# --------------------------------------------------------------------------- #
def test_a_finished_merged_idle_worker_past_its_window_closes():
    srv, w = _world()
    assert _judge(srv, w) == (ac.CLOSE, ac.W_MERGED, None)


@pytest.mark.parametrize(
    "inst, why",
    [
        # The person's own session (no parent at all).
        (_Inst(parent="", spawned=False), ac.R_NOT_SUB),
        # A session the person started and an agent adopted (set_parent).
        (_Inst(spawned=False), ac.R_NOT_SUB),
        # An intake session: the pipeline's ticket branch.
        (_Inst("sc-123", branch="feature/sc-123/fix-it"), ac.R_INTAKE),
        (_Inst("pr-foo-12"), ac.R_INTAKE),
        (_Inst(in_place=True), ac.R_IN_PLACE),
        (_Inst(peer="link-1"), ac.R_PEER),
    ],
)
def test_only_agent_spawned_sub_sessions_are_closed(inst, why):
    srv, _ = _world(worker=inst)
    assert _judge(srv, inst)[:2] == (ac.KEEP, why)


def test_a_root_spawned_session_with_no_parent_record_is_not_a_sub_session():
    srv, w = _world(worker=_Inst(parent=""))
    assert _judge(srv, w)[:2] == (ac.KEEP, ac.R_NOT_SUB)


def test_a_features_hidden_helper_is_left_to_its_feature():
    srv, w = _world()
    assert _judge(srv, w, _row(hidden_by="verify"))[:2] == (ac.KEEP, ac.R_HIDDEN)


def test_a_team_run_member_and_a_routed_session_stay(monkeypatch):
    srv, w = _world()
    monkeypatch.setattr(
        team_runs, "owner_of_title", lambda title, exclude_run="": ({"id": "r"}, {})
    )
    assert _judge(srv, w)[:2] == (ac.KEEP, ac.R_TEAM)
    monkeypatch.setattr(team_runs, "owner_of_title", lambda title, exclude_run="": None)
    monkeypatch.setattr(ac, "_route_running", lambda title, parent, created=None: True)
    assert _judge(srv, w)[:2] == (ac.KEEP, ac.R_ROUTE)


def _flight(*steps):
    """A parent's route: ``steps`` are ``(id, kind, state, since, children)``."""
    return {
        "id": "f",
        "session": "lead",
        "state": "running",
        "cursor": next(
            (n for n, s in enumerate(steps) if s[2] in ("running", "waiting_you")),
            len(steps) - 1,
        ),
        "steps": [{"id": i, "kind": k, "config": {}} for i, k, *_ in steps],
        "step_states": {
            i: {"state": st, "since": since, "detail": {"children": kids}}
            for i, _k, st, since, kids in steps
        },
    }


def _routes(monkeypatch, by_session):
    from backend.web.core import flights

    monkeypatch.setattr(
        flights, "for_session", lambda t, unfinished_only=True: by_session.get(t)
    )


def test_route_running_reads_its_own_and_its_parents_flight(monkeypatch):
    monkeypatch.undo()  # the real _route_running
    running = _flight(("s1", "agent", "running", NOW - 100, []))
    _routes(monkeypatch, {"lead": running})
    # Spawned during the stop that is running now: the route's.
    assert ac._route_running("w", "lead", NOW - 50) is True
    assert ac._route_running("w", "") is False
    _routes(monkeypatch, {"w": {"id": "own"}})
    assert ac._route_running("w", "") is True


def test_a_worker_of_a_stop_the_route_passed_is_not_held(monkeypatch):
    """The owner's clutter: reviewers an agent stop spawned stayed open for
    hours while the route sat at a later stop waiting on PR comments."""
    monkeypatch.undo()
    later = _flight(
        ("s1c", "agent", "done", NOW - 900, [{"title": "w", "state": "done"}]),
        ("s4r", "reviews", "running", NOW - 300, []),
    )
    _routes(monkeypatch, {"lead": later})
    assert ac._route_running("w", "lead", NOW - 800) is False


def test_a_running_stop_that_names_the_worker_holds_it(monkeypatch):
    monkeypatch.undo()
    for kids in ([{"title": "w", "state": "running"}], ["w"]):
        f = _flight(
            ("s0", "agent", "done", NOW - 900, []),
            ("s1", "agent", "running", NOW - 100, kids),
        )
        _routes(monkeypatch, {"lead": f})
        # Spawned before this stop began, but it waits on it: held.
        assert ac._route_running("w", "lead", NOW - 800) is True
    parked = _flight(("s1", "review", "waiting_you", NOW - 100, ["w"]))
    _routes(monkeypatch, {"lead": parked})
    assert ac._route_running("w", "lead", NOW - 50) is True


def test_a_worker_with_open_workers_of_its_own_stays():
    sub = _Inst("w2", parent="w")
    srv, w = _world(sub)
    assert _judge(srv, w)[:2] == (ac.KEEP, ac.R_WORKERS)


# --------------------------------------------------------------------------- #
# 2. finished
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "report, verdict, why",
    [
        ({"status": "failed", "ts": NOW - 2 * GRACE}, ac.CLOSE, ac.W_MERGED),
        ({"status": "blocked", "ts": NOW - 2 * GRACE}, ac.KEEP, ac.R_BLOCKED),
        ({"status": "working", "ts": NOW - 2 * GRACE}, ac.KEEP, ac.R_NO_REPORT),
    ],
)
def test_done_or_failed_closes_blocked_and_unknown_stay(report, verdict, why):
    srv, w = _world()
    assert _judge(srv, w, _row(last_report=report))[:2] == (verdict, why)


@pytest.mark.parametrize(
    "accounted, verdict, why",
    [
        # Its commits are merged: the parent finished it, report or not.
        ((True, ac.W_MERGED), ac.CLOSE, ac.W_MERGED),
        ((True, ac.W_MERGED_HOME), ac.CLOSE, ac.W_MERGED_HOME),
        ((True, ac.W_PR_MERGED), ac.CLOSE, ac.W_PR_MERGED),
        # Nothing merged says it is done: an idle worker may just be waiting.
        ((True, ac.W_NO_COMMITS), ac.KEEP, ac.R_NO_REPORT),
        ((True, ac.W_PR_CLOSED), ac.KEEP, ac.R_NO_REPORT),
        # Pushed / PR'd is the worker's own act (often mid-task), not the
        # parent's word: without a report it never closes on it.
        ((True, ac.W_PUSHED), ac.KEEP, ac.R_NO_REPORT),
        ((True, ac.W_PR_OPEN), ac.KEEP, ac.R_NO_REPORT),
        ((False, ac.R_UNMERGED), ac.KEEP, ac.R_UNMERGED),
    ],
)
def test_a_worker_that_never_reported_closes_only_once_its_work_is_merged(
    monkeypatch, accounted, verdict, why
):
    srv, w = _world(worker=_Inst(base="f0rk"))
    monkeypatch.setattr(ac, "work_accounted", lambda *a: accounted)
    assert _judge(srv, w, _row(last_report=None))[:2] == (verdict, why)
    # Without a known fork point "merged" can't tell it ever committed.
    srv, w = _world()
    stays = why if not accounted[0] else ac.R_NO_REPORT
    assert _judge(srv, w, _row(last_report=None))[:2] == (ac.KEEP, stays)


def test_an_unreported_merged_worker_waits_out_its_window_and_a_busy_parent(
    monkeypatch,
):
    srv, w = _world(worker=_Inst(base="f0rk"))
    # Idle only 1 minute: still in its grace window.
    row = _row(last_report=None, activity_since=NOW - 60)
    assert _judge(srv, w, row) == (ac.WAIT, ac.R_GRACE, NOW - 60 + GRACE)
    # A message after the merge does not hold it once it is idle again.
    srv._MAIL_STATE["w"] = {"sent_at": NOW - GRACE - 60}
    assert _judge(srv, w, _row(last_report=None))[:2] == (ac.CLOSE, ac.W_MERGED)
    srv.activity["lead"] = "working"  # its parent merged it mid-turn
    assert _judge(srv, w, _row(last_report=None))[:2] == (ac.WAIT, ac.R_PARENT_BUSY)


@pytest.mark.parametrize("clock", ["_MAIL_STATE", "_QUEUE_STATE", "_HUMAN_INPUT_AT"])
def test_anything_sent_since_its_report_keeps_it(clock):
    srv, w = _world()
    at = NOW - GRACE  # after the report (NOW - 2 * GRACE)
    getattr(srv, clock)["w"] = at if clock == "_HUMAN_INPUT_AT" else {"sent_at": at}
    assert _judge(srv, w)[:2] == (ac.KEEP, ac.R_NEW_WORK)


@pytest.mark.parametrize(
    "row, why",
    [
        (_row(activity="working"), ac.R_BUSY),
        (_row(activity="clarify"), ac.R_BUSY),
        (_row(activity="limit"), ac.R_BUSY),
        (_row(activity_since=0), ac.R_BUSY),
        (_row(asking={"kind": "question"}), ac.R_ASKING),
        (_row(background=[{"pid": 1, "state": "running"}]), ac.R_BACKGROUND),
        (_row(workspace_missing=True), ac.R_WORKSPACE),
    ],
)
def test_an_agent_that_is_not_settled_stays(row, why):
    srv, w = _world()
    assert _judge(srv, w, row)[:2] == (ac.KEEP, why)


def test_queued_prompts_keep_it():
    from backend.web.core import prompt_queue

    srv, w = _world()
    prompt_queue.enqueue("w", "and one more thing")
    assert _judge(srv, w)[:2] == (ac.KEEP, ac.R_QUEUE)


def test_waiting_mail_keeps_it(monkeypatch):
    srv, w = _world()
    monkeypatch.setattr(mailbox, "next_pending", lambda title: {"id": "m"})
    assert _judge(srv, w)[:2] == (ac.KEEP, ac.R_MAIL)


def test_shipping_by_itself_keeps_it():
    srv, w = _world()
    srv.autopilot.add("w")
    assert _judge(srv, w)[:2] == (ac.KEEP, ac.R_AUTOPILOT)


def test_an_offline_or_sleeping_finished_worker_still_closes():
    srv, w = _world()
    assert _judge(srv, w, _row(activity="offline"))[0] == ac.CLOSE
    assert (
        _judge(
            srv, w, _row(activity="offline", sleeping={"since": 1}, activity_since=0)
        )[0]
        == ac.CLOSE
    )


def test_paused_or_provisioning_stays():
    srv, w = _world(worker=_Inst(status=Status.Paused))
    assert _judge(srv, w)[:2] == (ac.KEEP, ac.R_STATUS)


# --------------------------------------------------------------------------- #
# 3. accounted for — real git
# --------------------------------------------------------------------------- #
def _git(cwd, *args):
    return subprocess.run(
        ["git", *args], cwd=cwd, check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    """A repo (the parent's checkout) with one commit, and a worker worktree
    forked from it on branch ``mf/w``."""
    main = tmp_path / "main"
    main.mkdir()
    _git(main, "init", "-q", "-b", "main")
    _git(main, "config", "user.email", "t@example.com")
    _git(main, "config", "user.name", "t")
    (main / "a.txt").write_text("a\n")
    _git(main, "add", "a.txt")
    _git(main, "commit", "-qm", "base")
    base = _git(main, "rev-parse", "HEAD")
    wt = tmp_path / "wt"
    _git(main, "worktree", "add", "-q", "-b", "mf/w", str(wt))
    return SimpleNamespace(main=str(main), wt=str(wt), base=base)


def _accounted(repo, row=None, srv=None, orphan=None, parent="lead"):
    from backend.web.core.auto_close import work_accounted

    inst = _Inst(wt=repo.wt, base=repo.base)
    lead = _Inst("lead", parent="", spawned=False, wt=repo.main)
    srv = srv or _Srv(lead, inst)
    return work_accounted(srv, inst, "w", row or _row(), parent, orphan)


def test_no_commits_of_its_own_is_accounted_for(repo, monkeypatch):
    monkeypatch.undo()
    assert _accounted(repo) == (True, ac.W_NO_COMMITS)


def test_merged_into_the_parents_head_is_accounted_for(repo, monkeypatch):
    monkeypatch.undo()
    (open(os.path.join(repo.wt, "b.txt"), "w")).write("b\n")
    _git(repo.wt, "add", "b.txt")
    _git(repo.wt, "commit", "-qm", "work")
    assert _accounted(repo) == (False, ac.R_UNMERGED)  # unmerged: stays open
    _git(repo.main, "merge", "-q", "--no-edit", "mf/w")
    assert _accounted(repo) == (True, ac.W_MERGED)


def test_a_parent_in_another_repository_counts_the_workers_own_checkout(
    repo, tmp_path, monkeypatch
):
    """An orchestrator sitting in one repo spawned the worker in another and
    merged it there: its own HEAD never holds the worker's commits."""
    monkeypatch.undo()
    other = tmp_path / "other"
    other.mkdir()
    _git(other, "init", "-q", "-b", "main")
    _git(
        other,
        "-c",
        "user.email=t@e.com",
        "-c",
        "user.name=t",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "unrelated",
    )
    with open(os.path.join(repo.wt, "b.txt"), "w") as f:
        f.write("b\n")
    _git(repo.wt, "add", "b.txt")
    _git(repo.wt, "commit", "-qm", "work")
    inst = _Inst(wt=repo.wt, base=repo.base)
    lead = _Inst("lead", parent="", spawned=False, wt=str(other))
    srv = _Srv(lead, inst)
    assert ac.work_accounted(srv, inst, "w", _row(), "lead", None) == (
        False,
        ac.R_UNMERGED,
    )
    _git(repo.main, "merge", "-q", "--no-edit", "mf/w")
    assert ac.work_accounted(srv, inst, "w", _row(), "lead", None) == (
        True,
        ac.W_MERGED_HOME,
    )


def test_uncommitted_changes_keep_it(repo, monkeypatch):
    monkeypatch.undo()
    with open(os.path.join(repo.wt, "a.txt"), "a") as f:
        f.write("more\n")
    assert _accounted(repo) == (False, ac.R_DIRTY)


def test_a_separate_workers_merged_or_closed_pr_accounts_for_it(repo, monkeypatch):
    monkeypatch.undo()
    with open(os.path.join(repo.wt, "b.txt"), "w") as f:
        f.write("b\n")
    _git(repo.wt, "add", "b.txt")
    _git(repo.wt, "commit", "-qm", "separate idea")
    inst = _Inst(wt=repo.wt, base=repo.base)
    srv = _Srv(_Inst("lead", parent="", spawned=False, wt=repo.main), inst)
    srv.pr["mf/w"] = {"state": "CLOSED"}
    assert _accounted(repo, srv=srv) == (True, ac.W_PR_CLOSED)
    srv.pr["mf/w"] = {"state": "MERGED", "head": _git(repo.wt, "rev-parse", "HEAD")}
    assert _accounted(repo, srv=srv) == (True, ac.W_PR_MERGED)
    srv.pr["mf/w"] = {"state": "OPEN"}
    assert _accounted(repo, srv=srv) == (False, ac.R_UNMERGED)


def test_an_orphans_merge_is_judged_against_its_gone_parents_branch(repo, monkeypatch):
    monkeypatch.undo()
    with open(os.path.join(repo.wt, "b.txt"), "w") as f:
        f.write("b\n")
    _git(repo.wt, "add", "b.txt")
    _git(repo.wt, "commit", "-qm", "work")
    _git(repo.main, "merge", "-q", "--no-edit", "mf/w")
    inst = _Inst(wt=repo.wt, base=repo.base)
    srv = _Srv(inst)  # the parent is gone from the registry
    orphan = {"parent": "lead", "parent_branch": "main", "parent_folder": "/gone"}
    assert _accounted(repo, srv=srv, orphan=orphan, parent="") == (True, ac.W_MERGED)


def test_unmerged_or_dirty_work_keeps_the_worker_open(monkeypatch):
    srv, w = _world()
    for why in (ac.R_UNMERGED, ac.R_DIRTY):
        monkeypatch.setattr(ac, "work_accounted", lambda *a, why=why: (False, why))
        assert _judge(srv, w)[:2] == (ac.KEEP, why)


# --------------------------------------------------------------------------- #
# 3b. handed off: pushed, or its PR open — the parent carries it from there
# --------------------------------------------------------------------------- #
def _commit(repo, name="b.txt", msg="work"):
    with open(os.path.join(repo.wt, name), "w") as f:
        f.write(name + "\n")
    _git(repo.wt, "add", name)
    _git(repo.wt, "commit", "-qm", msg)
    return _git(repo.wt, "rev-parse", "HEAD")


@pytest.fixture
def origin(repo, tmp_path, monkeypatch):
    """A bare ``origin`` for ``repo`` (no network), and an empty ls-remote
    cache: the sweep reads only what the stage probe left there."""
    from backend.web.core import git_ops

    bare = tmp_path / "origin.git"
    _git(tmp_path, "init", "-q", "--bare", str(bare))
    _git(repo.main, "remote", "add", "origin", str(bare))
    cache = {}
    monkeypatch.setattr(git_ops, "_ORIGIN_SHA_CACHE", cache)
    return SimpleNamespace(path=str(bare), cache=cache)


def test_reason_strings_for_a_handed_off_worker():
    assert ac.W_PUSHED == "pushed"
    assert ac.W_PR_OPEN == "its PR is open"
    assert ac.R_ORPHAN_PUSHED == "pushed, but its parent is gone"
    assert ac.R_UNMERGED == "unmerged commits"


def test_a_pushed_clean_branch_is_handed_off(repo, monkeypatch):
    monkeypatch.undo()
    from backend.web.core import git_ops

    monkeypatch.setattr(git_ops, "_ORIGIN_SHA_CACHE", {})
    bare = os.path.join(os.path.dirname(repo.main), "origin.git")
    _git(repo.main, "init", "-q", "--bare", bare)
    _git(repo.main, "remote", "add", "origin", bare)
    _commit(repo)
    # Committed, not pushed: unfinished business.
    assert _accounted(repo) == (False, ac.R_UNMERGED)
    # A plain push (no -u) writes refs/remotes/origin/mf/w itself.
    _git(repo.wt, "push", "-q", "origin", "mf/w")
    assert _accounted(repo) == (True, ac.W_PUSHED)
    # Dirty after the push: kept.
    with open(os.path.join(repo.wt, "a.txt"), "a") as f:
        f.write("more\n")
    assert _accounted(repo) == (False, ac.R_DIRTY)
    _git(repo.wt, "checkout", "-q", "--", "a.txt")
    # Committed again after the push: local commits ahead of the remote stay.
    _commit(repo, "c.txt", "more work")
    assert _accounted(repo) == (False, ac.R_UNMERGED)
    _git(repo.wt, "push", "-q", "origin", "mf/w")
    assert _accounted(repo) == (True, ac.W_PUSHED)


def test_a_missing_or_stale_remote_ref_is_not_pushed(repo, origin, monkeypatch):
    monkeypatch.undo()
    from backend.web.core import git_ops

    monkeypatch.setattr(git_ops, "_ORIGIN_SHA_CACHE", origin.cache)
    head = _commit(repo)
    _git(repo.wt, "push", "-q", "origin", "mf/w")
    assert _accounted(repo) == (True, ac.W_PUSHED)
    # The stage probe's ls-remote agrees: still pushed.
    origin.cache[(repo.wt, "mf/w")] = (NOW, head)
    assert _accounted(repo) == (True, ac.W_PUSHED)
    # The remote says the branch is gone (deleted there): the local ref is
    # stale, and loses.
    origin.cache[(repo.wt, "mf/w")] = (NOW, None)
    assert _accounted(repo) == (False, ac.R_UNMERGED)
    # The remote names a tip this checkout never saw (force-pushed over,
    # or moved on elsewhere): can't tell HEAD is in it, so not pushed.
    origin.cache[(repo.wt, "mf/w")] = (NOW, "f" * 40)
    assert _accounted(repo) == (False, ac.R_UNMERGED)
    # No ls-remote answer at all, and the local ref gone: not pushed.
    origin.cache.clear()
    _git(repo.main, "update-ref", "-d", "refs/remotes/origin/mf/w")
    assert _accounted(repo) == (False, ac.R_UNMERGED)
    # A local ref BEHIND HEAD (fetched before the last commit): not pushed.
    _git(repo.main, "update-ref", "refs/remotes/origin/mf/w", repo.base)
    assert _accounted(repo) == (False, ac.R_UNMERGED)


def test_an_upstream_under_another_name_counts(repo, origin, monkeypatch):
    monkeypatch.undo()
    from backend.web.core import git_ops

    monkeypatch.setattr(git_ops, "_ORIGIN_SHA_CACHE", origin.cache)
    _commit(repo)
    _git(repo.wt, "push", "-q", "-u", "origin", "HEAD:feature/other-name")
    assert _accounted(repo) == (True, ac.W_PUSHED)


def test_an_open_pr_at_its_head_is_handed_off(repo, monkeypatch):
    """No remote ref needed: the PR's head IS this commit (from the row's
    cached _pr_info — the fake never reaches GitHub)."""
    monkeypatch.undo()
    from backend.web.core import git_ops

    monkeypatch.setattr(git_ops, "_ORIGIN_SHA_CACHE", {})
    head = _commit(repo)
    inst = _Inst(wt=repo.wt, base=repo.base)
    srv = _Srv(_Inst("lead", parent="", spawned=False, wt=repo.main), inst)
    srv.pr["mf/w"] = {"state": "OPEN", "head": head}
    assert _accounted(repo, srv=srv) == (True, ac.W_PR_OPEN)
    # The PR is at an older commit: work since is not in it.
    srv.pr["mf/w"] = {"state": "OPEN", "head": repo.base}
    assert _accounted(repo, srv=srv) == (False, ac.R_UNMERGED)
    # Unknown head: not proof.
    srv.pr["mf/w"] = {"state": "OPEN", "head": ""}
    assert _accounted(repo, srv=srv) == (False, ac.R_UNMERGED)


@pytest.mark.parametrize("how", [ac.W_PUSHED, ac.W_PR_OPEN])
def test_a_reported_handed_off_worker_closes_after_its_window(monkeypatch, how):
    srv, w = _world()
    monkeypatch.setattr(ac, "work_accounted", lambda *a: (True, how))
    # Past the window, parent idle, nobody looking: closed.
    assert _judge(srv, w) == (ac.CLOSE, how, None)
    # Inside the window: waits, and says when.
    rep_ts = NOW - 60.0
    row = _row(last_report={"status": "done", "ts": rep_ts}, activity_since=rep_ts)
    assert _judge(srv, w, row) == (ac.WAIT, ac.R_GRACE, rep_ts + GRACE)
    # Its parent mid-turn may be about to ship_session / get_diff it.
    srv.activity["lead"] = "working"
    assert _judge(srv, w)[:2] == (ac.WAIT, ac.R_PARENT_BUSY)
    srv.activity["lead"] = "idle"
    # Busy itself (a turn started since — watching CI, say): kept.
    assert _judge(srv, w, _row(activity="working"))[:2] == (ac.KEEP, ac.R_BUSY)
    # Kept open by the person: stays.
    ac.set_keep_open("w", True, ac._created(w))
    assert _judge(srv, w)[:2] == (ac.KEEP, ac.R_KEEP_OPEN)


def test_a_never_reported_pushed_worker_stays_mid_turn_and_after(monkeypatch):
    srv, w = _world(worker=_Inst(base="f0rk"))
    monkeypatch.setattr(ac, "work_accounted", lambda *a: (True, ac.W_PUSHED))
    # Mid-turn: never.
    busy = _row(last_report=None, activity="working")
    assert _judge(srv, w, busy)[:2] == (ac.KEEP, ac.R_BUSY)
    # Idle well past the window: still no — only a merge speaks for it.
    assert _judge(srv, w, _row(last_report=None))[:2] == (ac.KEEP, ac.R_NO_REPORT)


@pytest.mark.parametrize("how", [ac.W_PUSHED, ac.W_PR_OPEN])
def test_a_handed_off_orphan_is_kept_and_flagged(monkeypatch, how):
    """Its parent would have carried the PR; with the parent gone nobody
    does, so the row stays ("parent closed — review or close")."""
    w = _Inst(parent="")
    srv = _Srv(w)
    lead = _Inst("lead", parent="", spawned=False)
    mailbox.post(
        "lead",
        "done",
        sender="w",
        kind="result",
        data={"status": "done"},
        now=NOW - 2 * GRACE,
    )
    ac.note_parent_gone({"lead": lead, "w": _Inst()}, "lead", lead)
    monkeypatch.setattr(ac, "work_accounted", lambda *a: (True, how))
    assert _judge(srv, w, _row(last_report=None))[:2] == (
        ac.ORPHAN,
        ac.R_ORPHAN_PUSHED,
    )
    monkeypatch.setattr(ac, "_server", lambda: srv)
    assert ac.row_field(w)["orphan_of"] == "lead"


# --------------------------------------------------------------------------- #
# orphans
# --------------------------------------------------------------------------- #
def test_a_parent_leaving_records_its_spawned_children_with_their_reports():
    w = _Inst()
    mine = _Inst("mine", spawned=False)  # adopted: the person's
    lead = _Inst("lead", parent="", spawned=False, branch="mf/lead", wt="/lead")
    mailbox.post(
        "lead",
        "all done",
        sender="w",
        kind="result",
        data={"status": "done"},
        now=NOW - 100,
    )
    got = ac.note_parent_gone({"lead": lead, "w": w, "mine": mine}, "lead", lead)
    assert got == ["w"]
    rec = ac._load()["orphans"]["w"]
    assert rec["parent"] == "lead" and rec["parent_branch"] == "mf/lead"
    assert rec["parent_folder"] == "/lead" and rec["report"]["status"] == "done"
    assert ac.orphan_of("w", ac._created(w)) == "lead"
    # A namesake created later inherits nothing.
    assert ac.orphan_of("w", ac._created(w) + 100) == ""


def test_an_orphan_with_unmerged_work_is_kept_and_flagged(monkeypatch):
    w = _Inst(parent="")  # its parent's close cleared the link
    srv = _Srv(w)
    lead = _Inst("lead", parent="", spawned=False)
    mailbox.post(
        "lead",
        "done",
        sender="w",
        kind="result",
        data={"status": "done"},
        now=NOW - 2 * GRACE,
    )
    ac.note_parent_gone({"lead": lead, "w": _Inst()}, "lead", lead)
    monkeypatch.setattr(ac, "work_accounted", lambda *a: (False, ac.R_UNMERGED))
    row = _row(last_report=None)  # its report went with the parent's box
    assert _judge(srv, w, row)[:2] == (ac.ORPHAN, ac.R_UNMERGED)
    monkeypatch.setattr(ac, "_server", lambda: srv)
    field = ac.row_field(w)
    assert field["orphan_of"] == "lead" and field["keep_open"] is False


def test_an_orphan_with_nothing_unmerged_closes_on_its_recorded_report():
    w = _Inst(parent="")
    srv = _Srv(w)
    lead = _Inst("lead", parent="", spawned=False)
    mailbox.post(
        "lead",
        "done",
        sender="w",
        kind="result",
        data={"status": "done"},
        now=NOW - 2 * GRACE,
    )
    ac.note_parent_gone({"lead": lead, "w": _Inst()}, "lead", lead)
    assert _judge(srv, w, _row(last_report=None))[0] == ac.CLOSE


def test_a_parent_missing_from_my_engine_but_not_tombstoned_is_not_gone(monkeypatch):
    """Two servers: the parent may live in the other one's ENGINE (or be too
    new for state.json). Only a tombstone on disk says it left."""
    w = _Inst(parent="lead", base="f0rk")
    srv = _Srv(w)  # "lead" is not in THIS server's ENGINE
    assert _judge(srv, w, disk=_disk("w", "lead"))[:2] == (
        ac.KEEP,
        ac.R_PARENT_ELSEWHERE,
    )
    assert _judge(srv, w, disk=_disk("w"))[:2] == (ac.KEEP, ac.R_PARENT_ELSEWHERE)
    # Tombstoned: gone — an orphan, flagged (its report is unknown) while
    # nothing merged says it is done; merged, it closes like any worker.
    gone = _disk("w", tombstoned={"lead": NOW})
    assert _judge(srv, w, disk=gone)[:2] == (ac.CLOSE, ac.W_MERGED)
    for accounted, why in (
        ((True, ac.W_NO_COMMITS), ac.R_NO_REPORT),
        ((False, ac.R_UNMERGED), ac.R_UNMERGED),
    ):
        monkeypatch.setattr(ac, "work_accounted", lambda *a, _r=accounted: _r)
        assert _judge(srv, w, disk=gone)[:2] == (ac.ORPHAN, why)


def test_a_worker_not_live_on_disk_is_never_closed():
    """Closed or deleted by the other server meanwhile: leave it."""
    srv, w = _world()
    assert _judge(srv, w, disk=_disk("lead"))[:2] == (ac.KEEP, ac.R_GONE)


# --------------------------------------------------------------------------- #
# 4. the grace window, and nobody looking
# --------------------------------------------------------------------------- #
def test_inside_the_grace_window_it_waits_and_says_when():
    srv, w = _world()
    rep_ts = NOW - 60.0
    row = _row(last_report={"status": "done", "ts": rep_ts}, activity_since=rep_ts)
    assert _judge(srv, w, row) == (ac.WAIT, ac.R_GRACE, rep_ts + GRACE)


def test_the_window_runs_from_its_turn_ending_when_that_is_later():
    srv, w = _world()
    row = _row(activity_since=NOW - 30.0)
    verdict, why, at = _judge(srv, w, row)
    assert (verdict, why, at) == (ac.WAIT, ac.R_GRACE, NOW - 30.0 + GRACE)


def test_a_person_typing_recently_or_a_terminal_attached_holds_it(monkeypatch):
    from backend.web.core import ownership

    srv, w = _world()
    srv.tmux_typed.add("w")
    assert _judge(srv, w)[:2] == (ac.WAIT, ac.R_TYPED)
    srv.tmux_typed.clear()
    monkeypatch.setattr(ownership, "terminals", lambda title: 1)
    assert _judge(srv, w)[:2] == (ac.WAIT, ac.R_VIEWED)
    monkeypatch.setattr(ownership, "terminals", lambda title: 0)
    monkeypatch.setattr(sleep, "_outside_clients", lambda name: 1)
    assert _judge(srv, w)[:2] == (ac.WAIT, ac.R_VIEWED)


# --------------------------------------------------------------------------- #
# opt-outs
# --------------------------------------------------------------------------- #
def test_keep_open_is_honoured_and_reversible():
    srv, w = _world()
    ac.set_keep_open("w", True, ac._created(w))
    assert ac.keep_open("w", ac._created(w))
    assert _judge(srv, w)[:2] == (ac.KEEP, ac.R_KEEP_OPEN)
    ac.set_keep_open("w", False)
    assert _judge(srv, w)[0] == ac.CLOSE


def test_settings_default_on_with_a_ten_minute_window():
    assert ac.enabled() is True
    assert ac.grace_seconds() == 600.0
    g = S.GeneralSettings.from_dict(
        {"auto_close_children": False, "auto_close_grace_minutes": 3}
    )
    assert g.to_dict()["auto_close_children"] is False
    assert g.to_dict()["auto_close_grace_minutes"] == 3
    assert "auto_close_children" not in S.GeneralSettings().to_dict()
    assert (
        S.GeneralSettings.from_dict(
            {"auto_close_grace_minutes": 0}
        ).auto_close_grace_minutes
        is None
    )


# --------------------------------------------------------------------------- #
# the pass
# --------------------------------------------------------------------------- #
def _tick_world(monkeypatch, *workers, rows=None):
    srv = _Srv(_Inst("lead", parent="", spawned=False), *workers)
    rows = rows or [_row(w.Title) for w in workers]
    monkeypatch.setattr(events_mod, "sessions_snapshot", lambda: rows)
    monkeypatch.setattr(engine_mod, "disk_view", lambda: _disk(*srv.ENGINE.instances))
    ended = []

    def _end(engine, title, wipe):
        assert wipe is False  # close, never delete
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


def test_a_pass_closes_finished_workers_and_announces_once_per_parent(monkeypatch):
    srv = _tick_world(monkeypatch, _Inst("w1"), _Inst("w2"), _Inst("w3"))
    srv.activity["w3"] = "working"  # its live probe says a turn began
    srv.live.add("w3")
    assert ac.tick(srv, NOW) == ["w1", "w2"]
    assert srv.ended == ["w1", "w2"]
    notices = [kw for kind, kw in srv.emitted if kind == ac.EVENT]
    assert len(notices) == 1
    data = notices[0]["data"]
    assert notices[0]["session"] == "lead" and data["count"] == 2
    assert data["entries"] == [
        {"title": "w1", "id": "w1-1"},
        {"title": "w2", "id": "w2-1"},
    ]
    assert data["detail"] == "Closed 2 finished workers of lead: w1, w2."
    assert data["failed"] == []
    assert ac._VERDICTS["w3"]["why"] == ac.R_BUSY


def test_a_worker_whose_last_report_failed_is_closed_not_finished(monkeypatch):
    """Day-two audit: a worker that reported FAILED closed as one of the
    "finished workers". The notice counts it apart and names it."""
    bad = {"id": "m2", "status": "failed", "summary": "no", "ts": NOW - 2 * GRACE}
    rows = [_row("w1"), _row("w2"), _row("w3", last_report=bad)]
    srv = _tick_world(monkeypatch, _Inst("w1"), _Inst("w2"), _Inst("w3"), rows=rows)
    assert ac.tick(srv, NOW) == ["w1", "w2", "w3"]
    notices = [kw for kind, kw in srv.emitted if kind == ac.EVENT]
    assert len(notices) == 1
    data = notices[0]["data"]
    assert data["failed"] == ["w3"]
    assert data["detail"] == (
        "Closed 3 workers of lead: 2 finished (w1, w2), 1 failed (w3)."
    )
    assert ac.notice_text("", ["w3"], ["w3"]) == "Closed 1 worker: 1 failed (w3)."
    assert ac.notice_text("lead", ["w1"]) == "Closed 1 finished worker of lead: w1."


def test_a_waiting_worker_shows_when_it_closes_on_its_row(monkeypatch):
    rep = {"status": "done", "ts": NOW - 60.0}
    srv = _tick_world(
        monkeypatch, _Inst(), rows=[_row(last_report=rep, activity_since=NOW - 60.0)]
    )
    monkeypatch.setattr(ac, "_server", lambda: srv)
    assert ac.tick(srv, NOW) == []
    assert ac.row_field(srv.ENGINE.instances["w"])["closes_at"] == NOW - 60.0 + GRACE
    # A person's own session has no auto_close field at all.
    assert ac.row_field(srv.ENGINE.instances["lead"]) is None


def test_the_setting_off_closes_nothing(monkeypatch):
    S.save_settings(S.Settings.from_dict({"general": {"auto_close_children": False}}))
    srv = _tick_world(monkeypatch, _Inst())
    assert ac.enabled() is False
    assert ac.tick(srv, NOW) == [] and srv.ended == []


def test_the_sweep_runs_in_one_server_only(monkeypatch):
    """The other server holds the lease: this one closes nothing."""
    srv = _tick_world(monkeypatch, _Inst())
    os.makedirs(os.path.dirname(sleep._lease_path()), exist_ok=True)
    with open(sleep._lease_path(), "w") as f:
        json.dump(
            {
                ac.LEASE: {
                    "owner": "the other server",
                    "pid": os.getppid(),
                    "until": time.time() + 600,
                }
            },
            f,
        )
    assert ac.tick(srv, NOW) == [] and srv.ended == []
    with open(sleep._lease_path(), "w") as f:
        json.dump({}, f)  # it shut down and handed the lease on
    assert ac.tick(srv, NOW) == ["w"]


def test_a_pass_closes_at_most_max_per_pass(monkeypatch):
    workers = [_Inst("w%d" % i) for i in range(ac.MAX_PER_PASS + 2)]
    srv = _tick_world(monkeypatch, *workers)
    assert len(ac.tick(srv, NOW)) == ac.MAX_PER_PASS


def test_undo_reopens_and_keeps_open():
    import asyncio

    reopened = []

    class _Resp:
        def __init__(self, status, body):
            self.status_code, self.body = status, json.dumps(body).encode()

    async def _reopen(eid):
        if eid == "bad":
            return _Resp(410, {"error": "workspace directory no longer exists"})
        reopened.append(eid)
        return _Resp(200, {"title": "w"})

    srv = _Srv(_Inst())
    srv._reopen_closed_entry = _reopen
    out = asyncio.run(ac.undo(["w-1", "bad"], srv))
    assert out == {
        "reopened": ["w"],
        "failed": {"bad": "workspace directory no longer exists"},
    }
    assert ac.keep_open("w", ac._created(srv.ENGINE.instances["w"]))


def test_rename_and_forget_move_and_drop_the_records():
    ac.set_keep_open("w", True, None)
    ac.rename("w", "w-renamed")
    assert ac.keep_open("w-renamed") and not ac.keep_open("w")
    ac.forget("w-renamed")
    assert not ac.keep_open("w-renamed")


def test_undo_route_wants_ids():
    from fastapi.testclient import TestClient

    from backend.web import server

    r = TestClient(server.app).post("/api/auto-close/undo", json={})
    assert r.status_code == 400


def test_a_store_transaction_that_fails_to_open_lets_go_of_the_lock(monkeypatch):
    """A _Txn whose open raises never reaches __exit__: it must release the
    process lock itself, or that thread keeps the RLock for good and the next
    removal on another thread (session_end.reparent_children →
    note_parent_gone) blocks forever. CI hung exactly so, once a thread that
    had leaked it was gone."""

    def boom(_p):
        raise OSError("disk went away")

    monkeypatch.setattr(ac, "_read", boom)
    with pytest.raises(OSError):
        with ac._Txn():
            pass  # pragma: no cover — never entered
    monkeypatch.undo()

    got = []

    def other_thread():
        ok = ac._LOCK.acquire(timeout=2)
        got.append(ok)
        if ok:
            ac._LOCK.release()

    t = threading.Thread(target=other_thread)
    t.start()
    t.join(5)
    assert got == [True]


def test_a_busy_store_lock_never_hangs_a_removal(monkeypatch):
    """A holder that never lets go costs the orphan record, not the close."""
    monkeypatch.setattr(ac, "_TXN_WAIT_S", 0.2)
    held = threading.Event()
    done = threading.Event()

    def hold():
        with ac._LOCK:
            held.set()
            done.wait(5)

    t = threading.Thread(target=hold)
    t.start()
    try:
        assert held.wait(2)
        kid = SimpleNamespace(Parent="p", Spawned=True, Title="kid")
        start = time.monotonic()
        assert ac.note_parent_gone({"p": object(), "kid": kid}, "p") == []
        assert time.monotonic() - start < 3
    finally:
        done.set()
        t.join(5)


def test_an_agent_reaching_for_a_closed_worker_is_told_how_to_reopen_it():
    """ship_session / get_diff / get_session on a worker the sweep closed
    (its PR now the parent's) names the way back."""
    from backend.mcp.policy import no_session

    text = no_session("api-w1")
    assert text.startswith("no session named 'api-w1'")
    assert "mindflock reopen api-w1" in text


# --------------------------------------------------------------------------- #
# a wakeup armed inside the CLI (a worker watching its PR between ticks)
# --------------------------------------------------------------------------- #
def test_a_pending_wakeup_or_cron_keeps_it(monkeypatch):
    """Measured: a /loop wakeup or a cron job reads idle with no background
    job; the transcript says it is armed (providers.claude_timers)."""
    srv, w = _world()
    monkeypatch.setattr(
        ac, "_pending_timers", lambda inst, title: [{"kind": "wakeup", "at": NOW}]
    )
    monkeypatch.setattr(ac, "work_accounted", lambda *a: (True, ac.W_PR_OPEN))
    assert _judge(srv, w)[:2] == (ac.KEEP, ac.R_TIMER)
    monkeypatch.setattr(ac, "_pending_timers", lambda inst, title: [])
    assert _judge(srv, w)[:2] == (ac.CLOSE, ac.W_PR_OPEN)


def test_pending_timers_asks_the_workers_provider(monkeypatch):
    from backend import providers

    seen = []

    class _P:
        def pending_timers(self, name, wt):
            seen.append((name, wt))
            return [{"kind": "cron", "id": "c1", "at": NOW}]

    monkeypatch.undo()
    monkeypatch.setattr(providers, "resolve", lambda program: _P())
    assert ac._pending_timers(_Inst(wt="/wt"), "w") == [
        {"kind": "cron", "id": "c1", "at": NOW}
    ]
    assert seen == [("mindflock_w", "/wt")]

    class _Boom:
        def pending_timers(self, name, wt):
            raise RuntimeError("x")

    monkeypatch.setattr(providers, "resolve", lambda program: _Boom())
    assert ac._pending_timers(_Inst(), "w") == []


# --------------------------------------------------------------------------- #
# a closed handed-off worker's PR is still announced
# --------------------------------------------------------------------------- #
@pytest.fixture
def pr_memory(monkeypatch):
    from backend.web.core import agent_state

    mem = {}
    monkeypatch.setattr(agent_state, "_LAST_PR_STATE", mem)
    return mem


def _pr_events(srv):
    return [kw for kind, kw in srv.emitted if kind == "session.pr_state_changed"]


def test_a_closed_handed_off_workers_pr_merge_is_still_announced(
    monkeypatch, tmp_path, pr_memory
):
    w = _Inst(wt=str(tmp_path))
    srv = _tick_world(monkeypatch, w)
    monkeypatch.setattr(ac, "work_accounted", lambda *a: (True, ac.W_PR_OPEN))
    url = "https://github.com/o/r/pull/7"
    srv.pr["mf/w"] = {"state": "OPEN", "url": url, "head": "abc"}
    assert ac.tick(srv, NOW) == ["w"]
    rec = ac._load()["pr_watch"]["w"]
    assert rec["branch"] == "mf/w" and rec["state"] == "OPEN" and rec["url"] == url
    assert rec["parent"] == "lead" and rec["folder"] == str(tmp_path)
    # The PR merges. Within PR_WATCH_EVERY_S nobody asks...
    srv.pr["mf/w"] = {"state": "MERGED", "url": url, "head": "abc"}
    ac.tick(srv, NOW + 60)
    assert _pr_events(srv) == []
    # ... then the same event its live row would have sent, naming it.
    ac.tick(srv, NOW + ac.PR_WATCH_EVERY_S + 1)
    (ev,) = _pr_events(srv)
    assert ev["session"] == "w" and (ev["old"], ev["new"]) == ("OPEN", "MERGED")
    assert ev["data"] == {"url": url, "closed": True, "parent": "lead"}
    # Its live-row memory moved too: a reopen doesn't announce it again.
    assert pr_memory["w"] == ("mf/w", "MERGED")
    # Merged: no longer watched, never announced twice.
    assert "w" not in ac._load()["pr_watch"]
    ac.tick(srv, NOW + 3 * ac.PR_WATCH_EVERY_S)
    assert len(_pr_events(srv)) == 1


def _watch(title="w", **kw):
    rec = {
        "branch": "mf/" + title,
        "folder": kw.pop("folder", "/nowhere"),
        "repo": "",
        "url": "u",
        "state": "OPEN",
        "parent": "lead",
        "created_at": CREATED,
        "closed_at": NOW,
        "checked_at": NOW,
    }
    rec.update(kw)
    with ac._Txn() as data:
        data["pr_watch"][title] = rec


def test_the_pr_watch_rules(monkeypatch, tmp_path, pr_memory):
    emitted = []
    monkeypatch.setattr(
        events_mod.BUS, "emit", lambda kind, **kw: emitted.append((kind, kw)) or kw
    )
    later = NOW + ac.PR_WATCH_EVERY_S + 1
    srv = _Srv()
    asked = []
    srv._pr_info = lambda wt, branch, force=False: asked.append(branch) or srv.pr.get(
        branch
    )
    # A failed lookup / no PR is never a move: still watched.
    _watch(folder=str(tmp_path))
    assert ac.watch_prs(srv, later) == []
    assert ac._load()["pr_watch"]["w"]["checked_at"] == later
    # Closed without merging: announced too, then dropped.
    srv.pr["mf/w"] = {"state": "CLOSED", "url": "u2"}
    assert ac.watch_prs(srv, later + ac.PR_WATCH_EVERY_S + 1) == ["w"]
    assert emitted[-1][1]["new"] == "CLOSED" and emitted[-1][1]["data"]["url"] == "u2"
    assert "w" not in ac._load()["pr_watch"]
    # Its folder gone and no repo to ask from: dropped unasked.
    asked.clear()
    _watch("gone", folder=str(tmp_path / "missing"))
    assert ac.watch_prs(srv, later) == [] and asked == []
    assert "gone" not in ac._load()["pr_watch"]
    # Live again (reopened): its row speaks for it, the watch waits.
    _watch("back", folder=str(tmp_path))
    srv.pr["mf/back"] = {"state": "MERGED", "url": "u"}
    assert ac.watch_prs(srv, later, live={"back"}) == []
    assert "back" in ac._load()["pr_watch"] and "mf/back" not in asked
    # Past the cap: dropped unasked.
    _watch("old", folder=str(tmp_path), closed_at=NOW - ac.PR_WATCH_MAX_S - 1)
    assert ac.watch_prs(srv, later, live={"back"}) == []
    assert "old" not in ac._load()["pr_watch"] and "mf/old" not in asked


def test_the_pr_watch_asks_a_bounded_number_a_pass(monkeypatch, tmp_path, pr_memory):
    monkeypatch.setattr(events_mod.BUS, "emit", lambda kind, **kw: kw)
    srv = _Srv()
    asked = []
    srv._pr_info = lambda wt, branch, force=False: asked.append(branch)
    for n in range(ac.PR_WATCH_PER_PASS + 3):
        _watch("w%d" % n, folder=str(tmp_path), checked_at=NOW + n)
    ac.watch_prs(srv, NOW + 10 * ac.PR_WATCH_EVERY_S)
    assert len(asked) == ac.PR_WATCH_PER_PASS
    assert asked[0] == "mf/w0"  # the longest unasked first


# --------------------------------------------------------------------------- #
# a route's finished workers leave quickly (2026-12-11)
# --------------------------------------------------------------------------- #
def test_a_finished_commitless_worker_of_a_route_session_has_a_short_grace(
    monkeypatch,
):
    """A route starts several reviewers per stop; ten minutes each kept 8-10
    finished ones open and filled the agent-spawned limit."""
    assert ac.ROUTE_WORKER_GRACE_S < GRACE
    srv, w = _world()
    monkeypatch.setattr(ac, "work_accounted", lambda *a: (True, ac.W_NO_COMMITS))
    rep_ts = NOW - 60.0
    row = _row(
        last_report={"status": "done", "ts": rep_ts}, activity_since=rep_ts - 5.0
    )
    # Its parent is on no route: the ordinary window.
    monkeypatch.setattr(ac, "_on_route", lambda parent: False)
    assert _judge(srv, w, row) == (ac.WAIT, ac.R_GRACE, rep_ts + GRACE)
    # On a route (which no longer waits on it): the short one.
    monkeypatch.setattr(ac, "_on_route", lambda parent: True)
    assert _judge(srv, w, row) == (
        ac.WAIT,
        ac.R_GRACE,
        rep_ts + ac.ROUTE_WORKER_GRACE_S,
    )
    # A worker with commits of its own keeps the ordinary window.
    monkeypatch.setattr(ac, "work_accounted", lambda *a: (True, ac.W_MERGED))
    assert _judge(srv, w, row) == (ac.WAIT, ac.R_GRACE, rep_ts + GRACE)


def test_a_route_reviewer_does_not_wait_on_its_parents_turn(monkeypatch):
    """2026-12-11: review-32 and review-35 had reported and sat open because
    their parent was parked on a question. They answer to the route, which
    had moved on; a worker of a session on no route still waits."""
    srv, w = _world()
    monkeypatch.setattr(ac, "work_accounted", lambda *a: (True, ac.W_NO_COMMITS))
    monkeypatch.setattr(ac, "_parent_busy", lambda srv, parent: True)
    rep_ts = NOW - 60.0
    row = _row(
        last_report={"status": "done", "ts": rep_ts}, activity_since=rep_ts - 5.0
    )
    monkeypatch.setattr(ac, "_on_route", lambda parent: False)
    assert _judge(srv, w, row)[:2] == (ac.WAIT, ac.R_PARENT_BUSY)
    monkeypatch.setattr(ac, "_on_route", lambda parent: True)
    assert _judge(srv, w, row) == (
        ac.WAIT,
        ac.R_GRACE,
        rep_ts + ac.ROUTE_WORKER_GRACE_S,
    )


def test_on_route_reads_the_parents_flight(monkeypatch):
    from backend.web.core import flights

    monkeypatch.setattr(
        flights, "for_session", lambda t: {"id": "f"} if t == "p" else None
    )
    assert ac._on_route("p") and not ac._on_route("q") and not ac._on_route("")

    def boom(t):
        raise RuntimeError("x")

    monkeypatch.setattr(flights, "for_session", boom)
    assert ac._on_route("p") is False


def test_two_saves_in_one_clock_tick_are_both_seen(monkeypatch):
    monkeypatch.setattr(ac, "_signature", lambda p: (p, 1, 1, 1))
    ac._save({"pr_watch": {"a": {"n": 1}}})
    assert "a" in ac._load()["pr_watch"]
    ac._save({"pr_watch": {"b": {"n": 1}}})
    assert "b" in ac._load()["pr_watch"]
