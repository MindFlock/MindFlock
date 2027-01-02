"""Nothing goes without a press ("List, one click", the owner, 2026-12-30).

With the default settings no code path removes a folder, branch or file, or
ends a program, unless a press or a setting stands behind it. Two halves:

**Every caller** (:func:`test_every_caller_of_the_door_says_what_stands_behind_it`):
an AST walk of ``backend/`` finds every function that calls the removals
door (``removals.away``, ``remove``, ``git``, ``forget``, ``end``,
``move``) or the holding folder's (``holding.put``, ``put_back``, ``empty``)
and
fails on any :data:`BEHIND` does not name, or names but no longer calls it.
Each entry says what stands behind the call:

* ``PRESS`` — a person's press: the routes and commands named (each route
  must exist), and only those reach it;
* ``AUTO`` — runs by itself only with ``cleanup.mode = auto`` (Settings ›
  Experimental, not yet proven; the default is off);
* ``OWN`` — MindFlock's own scratch made by the same step (a throwaway
  index, a pin its own tidy wrote, its own half-made clone, the activity
  markers of sessions long gone): nothing a person made;
* ``ASKED`` — a session someone asked for (a launch, an intake, a verify
  run) needs that branch or folder: only a leftover that
  ``finished_tidy.may_go`` proves loses nothing, or MindFlock's own checkout;
* ``ROUTE`` — a step of a route the person started (a flight's land or
  review closing its own session).

**The default, run** (:func:`test_with_the_default_settings_no_pass_removes_or_ends_anything`):
every automatic pass of the cleanup (the finished-folder tidy, Disk cleanup,
the home's bounds, the branch tidy, the ticket workspaces' prune, the offer)
runs in a scratch home full of things those passes would take under ``auto``
— closed sessions' clean folders, an empty folder, a failed clone, old state
copies — with the default settings, and the door must not be called once.
A sleep nobody pressed and a close nobody pressed end nothing either.
"""

from __future__ import annotations

import ast
import os
import re
import time
from pathlib import Path

import pytest

from backend.web.core import finished_tidy_driver as ftd
from backend.web.core import removals
from backend.web.core import worktree_gc_driver as drv

from tests.unit.test_finished_tidy import closed, env, write  # noqa: F401

ROOT = Path(__file__).resolve().parents[2]
KINDS = ("remove", "away", "git", "forget", "end", "move", "drop_state")
#: The holding folder's doors (1.0, after judge 8): every press moves a
#: folder by ``holding.put``; Put back and Move to Trash (``empty``) are
#: presses too.
HELD = ("put", "put_back", "empty", "empty_many")

PRESS, AUTO, OWN, ASKED, ROUTE = "press", "auto", "own", "asked", "route"

_TIDY_DOORS = (
    "POST /api/leftovers/remove",
    "POST /api/cleanup/finished/clear",
    "POST /api/kept-work/{entry_id}/put-away",
)
_REOPEN = ("POST /api/recently-closed/{entry_id}/reopen",)
_CLEANUP = ("POST /api/cleanup/remove", "POST /api/cleanup/collect", "mindflock clean")
_ENDS = (
    "DELETE /api/instances/{title}",
    "POST /api/instances/{title}/close",
    "POST /api/instances/{title}/cleanup",
)

#: "<file>::<function>" → (kind, doors, what stands behind it).
BEHIND = {
    "backend/session/general.py::SweepGeneralFolders": (
        AUTO,
        (),
        "worktree_gc_driver.sweep_general: Disk cleanup's pass, auto only",
    ),
    "backend/session/git/worktree_ops.py::GitWorktreeOpsMixin.Prune": (
        PRESS,
        _ENDS,
        "a Delete's own step: the folder it just removed (a route's "
        "land/review with wipe is the route the person started)",
    ),
    "backend/session/git/worktree_ops.py::GitWorktreeOpsMixin._rollback_partial_worktree": (
        OWN,
        (),
        "its own worktree add that failed, in the same step",
    ),
    "backend/peer/share.py::remove_share": (
        PRESS,
        (),
        "a peer link's Delete with its files (peer/service.py), or its own share "
        "that failed to start: moved to the holding folder, never deleted",
    ),
    "backend/session/git/worktree_ops.py::_hold": (
        PRESS,
        _ENDS,
        "the engine's one door for a session's folder (judge 9): Delete, "
        "Close and Kill, a failed start's own folder and a launch that finds "
        "a folder at its path all move it to the holding folder, whatever "
        "root it is under; nothing is deleted",
    ),
    "backend/session/provisioned.py::ProvisionedCloneWorktree._clone_and_branch": (
        ASKED,
        (),
        "a clone session's start: what was at its temp path moves to the "
        "holding folder; its own fresh clone goes only with proof it is untouched",
    ),
    "backend/session/provisioned.py::_clone_base_repo": (
        OWN,
        (),
        "what was at the base clone's path when its clone failed: moved, not deleted",
    ),
    "backend/session/provisioned.py::_hold_clone": (
        PRESS,
        _ENDS,
        "a clone session's Kill, or a clone found at its path: moved to the "
        "holding folder whole, whatever root it is under",
    ),
    "backend/web/core/project_pick.py::clone": (
        PRESS,
        ("mindflock init",),
        "the person's clone in the setup wizard: what is at its path when the "
        "clone fails moves to the holding folder",
    ),
    "backend/ticket_ingestion/make_room.py::make_room": (
        ASKED,
        (),
        "an intake clone needs its folder: only what may_go lets go",
    ),
    "backend/ticket_ingestion/pr_provisioner.py::PRProvisioner._clone": (
        OWN,
        (),
        "its own half-made clone, when the clone failed",
    ),
    "backend/ticket_ingestion/pr_provisioner.py::_free_leftover_worktree": (
        ASKED,
        (),
        "a PR session needs its branch: a leftover only through may_go",
    ),
    "backend/ticket_ingestion/provisioner.py::EnvironmentProvisioner._clone_into": (
        OWN,
        (),
        "its own half-made clone, when the clone failed",
    ),
    "backend/ticket_ingestion/workspace_cleanup.py::prune_stale_workspaces": (
        AUTO,
        (),
        "the ticket pipeline's start: empty folders, auto only",
    ),
    "backend/uninstall.py::remove_session_worktree": (
        PRESS,
        ("mindflock uninstall",),
        "the person's uninstall",
    ),
    "backend/web/core/disk_ledger.py::remove": (
        PRESS,
        _CLEANUP,
        "Disk cleanup's Remove, or its pass under auto",
    ),
    "backend/web/core/finished_tidy.py::_bring_back_locked": (
        PRESS,
        _REOPEN,
        "Reopen: its own fresh checkout, undone when it fails",
    ),
    "backend/web/core/recently_closed.py::rebuild_folder": (
        PRESS,
        _REOPEN,
        "Reopen of a row whose folder was deleted by hand: only git's note of "
        "that missing folder (never a locked one, never a folder standing there)",
    ),
    "backend/web/core/finished_tidy.py::_drop_empty_parents": (
        PRESS,
        _TIDY_DOORS,
        "empty folders above one a press (or auto) just removed",
    ),
    "backend/web/core/finished_tidy.py::_drop_pin": (
        OWN,
        (),
        "a pin once every byte of it is back in the folder",
    ),
    "backend/web/core/finished_tidy.py::_left_behind": (
        PRESS,
        _REOPEN,
        "Reopen: what is at the folder's path before it is put back",
    ),
    "backend/web/core/finished_tidy.py::_put_back_files": (
        PRESS,
        _REOPEN,
        "Reopen: a kept-aside file replaced by its own copy",
    ),
    "backend/web/core/finished_tidy.py::_set_aside": (
        PRESS,
        _REOPEN,
        "Reopen: the remains of a half-removed folder, moved aside",
    ),
    "backend/web/core/finished_tidy.py::_settle_locked": (
        PRESS,
        _TIDY_DOORS,
        "finishes a tidy a press (or auto) started; the default "
        "only takes the mark back",
    ),
    "backend/web/core/finished_tidy.py::_sweep_empty.look": (
        AUTO,
        (),
        "sweep_strays: empty folders under the worktrees root, auto only",
    ),
    "backend/web/core/finished_tidy.py::_take_back": (
        PRESS,
        _REOPEN,
        "Reopen: its own half-made folder, when it fails",
    ),
    "backend/web/core/finished_tidy.py::_hold_for_person": (
        PRESS,
        (
            "POST /api/kept-work/{entry_id}/put-away",
            "POST /api/kept-work/{entry_id}/discard",
        ),
        "Put it away, Throw it away: the folder moves whole to the holding folder",
    ),
    "backend/web/core/finished_tidy.py::_place_new": (
        OWN,
        (),
        "its own temp copy of a kept file, made a moment ago in the same step",
    ),
    "backend/web/core/finished_tidy.py::_put_back_held": (
        PRESS,
        _REOPEN,
        "Reopen of a held folder: moved back by one rename",
    ),
    "backend/web/core/finished_tidy_driver.py::put_back": (
        PRESS,
        ("POST /api/leftovers/put-back",),
        "Put back",
    ),
    "backend/web/core/finished_tidy_driver.py::empty": (
        PRESS,
        ("POST /api/leftovers/empty",),
        "Empty, asked first: the one real delete, only of what is held",
    ),
    "backend/web/core/worktree_gc.py::_hold": (
        PRESS,
        _CLEANUP,
        "Disk cleanup's Remove and Clear (its pass only under auto): moved to the holding folder",
    ),
    "backend/web/server.py::delete_workspace._remove": (
        PRESS,
        ("POST /api/workspaces/delete",),
        "the person's Delete of a workspace: moved to the holding folder",
    ),
    "backend/web/core/finished_tidy.py::_tidy_locked": (
        PRESS,
        _TIDY_DOORS,
        "Put away, Put away all that are safe, Clear it, Put it away "
        "(and the pass under auto)",
    ),
    "backend/web/core/finished_tidy.py::_write_back_missing": (
        OWN,
        (),
        "writes back what its own cut removal took (git checkout)",
    ),
    "backend/web/core/finished_tidy.py::forget": (
        PRESS,
        ("POST /api/recently-closed/{entry_id}/forget",),
        "Remove from the list",
    ),
    "backend/web/core/finished_tidy.py::sweep_strays": (
        AUTO,
        (),
        "the finished-folder pass: failed clones, auto only",
    ),
    "backend/web/core/kept_work.py::_discard_copy": (
        PRESS,
        ("POST /api/kept-work/{entry_id}/discard",),
        "Delete, confirmed",
    ),
    "backend/web/core/marker_sweep.py::sweep": (
        OWN,
        (),
        "activity markers of sessions long gone: MindFlock's own files",
    ),
    "backend/web/core/session_reap.py::end": (
        PRESS,
        _ENDS + ("POST /api/left-running/{pid}/end",),
        "a close a person pressed (Teardown.pressed), or End it",
    ),
    "backend/web/core/session_teardown.py::_wipe": (
        PRESS,
        _ENDS,
        "a Delete or Clean up (a route's wipe is the route the person started)",
    ),
    "backend/web/core/sleep.py::_reap": (
        PRESS,
        ("POST /api/instances/{title}/sleep",),
        "a sleep a person pressed; " "an automatic sleep only lists what is left",
    ),
    "backend/web/core/test_plans_driver.py::_free_stale_verify_worktree._remove": (
        OWN,
        (),
        "a verify run's own checkout its dead session left",
    ),
    "backend/web/core/test_plans_driver.py::_prepare_verify_checkout": (
        OWN,
        (),
        "a verify run's own checkout, made again",
    ),
    "backend/web/core/work_pin.py::lay_back": (
        PRESS,
        _REOPEN,
        "Reopen lays the kept work back over a fresh checkout",
    ),
    "backend/web/core/work_pin.py::snapshot": (OWN, (), "its own scratch index"),
    "backend/web/core/workspaces.py::_prune_empty_worktree_dirs": (
        PRESS,
        ("POST /api/workspaces/delete",),
        "empty folders above one a press just removed",
    ),
    "backend/web/core/workspaces.py::_remove_worktree_path": (
        PRESS,
        ("POST /api/recently-closed/{entry_id}/forget",),
        "the person's delete",
    ),
    "backend/web/core/worktree_gc.py::_delete_branch": (
        PRESS,
        _CLEANUP,
        "Disk cleanup's Remove, or its pass under auto",
    ),
    "backend/web/core/os_trash.py::_move_fd": (
        OWN,
        (),
        "the Trash note it wrote a moment before, when the move it was for "
        "didn't happen",
    ),
    "backend/web/core/worktree_gc.py::_scratch_index": (
        OWN,
        (),
        "its own throwaway index",
    ),
    "backend/web/core/worktree_gc.py::collect": (
        PRESS,
        ("POST /api/cleanup/collect", "mindflock clean"),
        "Clean now in Disk cleanup (and its pass under auto)",
    ),
    "backend/web/core/worktree_reclaim.py::reclaim_for_branch": (
        ASKED,
        (),
        "a launch needs its branch: a leftover only through may_go",
    ),
    "backend/web/server.py::_prune_base_clone_worktrees": (
        PRESS,
        ("POST /api/workspaces/delete",),
        "the person's workspace delete",
    ),
    "backend/web/server.py::delete_workspace._remove": (
        PRESS,
        ("POST /api/workspaces/delete",),
        "the person's workspace delete",
    ),
}


def _callers():
    """{"<file>::<qualified function>"} of every call of the door."""
    out = set()
    for root, dirs, files in os.walk(ROOT / "backend"):
        dirs[:] = [d for d in dirs if d not in ("static", "__pycache__")]
        for fn in files:
            p = Path(root) / fn
            rel = p.relative_to(ROOT).as_posix()
            # removals.py and holding.py ARE the door: every caller is listed.
            if not fn.endswith(".py") or rel in (
                "backend/web/core/removals.py",
                "backend/web/core/holding.py",
            ):
                continue
            src = p.read_text(encoding="utf-8")
            if "removals" not in src and "holding" not in src:
                continue

            def visit(node, stack):
                for ch in ast.iter_child_nodes(node):
                    if isinstance(
                        ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                    ):
                        visit(ch, stack + [ch.name])
                        continue
                    f = getattr(ch, "func", None)
                    if (
                        isinstance(ch, ast.Call)
                        and isinstance(f, ast.Attribute)
                        and isinstance(f.value, ast.Name)
                        and (
                            (f.value.id == "removals" and f.attr in KINDS)
                            or (f.value.id.lstrip("_") == "holding" and f.attr in HELD)
                        )
                    ):
                        out.add("%s::%s" % (rel, ".".join(stack) or "<module>"))
                    visit(ch, stack)

            visit(ast.parse(src), [])
    return out


def _routes():
    """Every "METHOD /path" the web server declares."""
    got = set()
    pat = re.compile(r'@(?:app|router)\.(get|post|put|patch|delete)\(\s*"([^"]+)"')
    for p in list((ROOT / "backend" / "web").rglob("*.py")):
        for m in pat.finditer(p.read_text(encoding="utf-8")):
            got.add("%s %s" % (m.group(1).upper(), m.group(2)))
    return got


def test_every_caller_of_the_door_says_what_stands_behind_it():
    found = _callers()
    unlisted = sorted(found - set(BEHIND))
    stale = sorted(set(BEHIND) - found)
    assert not unlisted, (
        "a new removal: say what stands behind it in BEHIND: %s" % unlisted
    )
    assert not stale, "listed but no longer calls the door: %s" % stale
    routes = _routes()
    for key, (kind, doors, why) in BEHIND.items():
        assert kind in (PRESS, AUTO, OWN, ASKED, ROUTE), key
        assert why, key
        for d in doors:
            if d.startswith("mindflock "):
                continue
            assert d in routes, "%s names %s, which the server doesn't declare" % (
                key,
                d,
            )


def test_the_presses_named_are_presses_the_owner_gates():
    """The list's own Remove is a press of this computer's owner, like every
    route that removes (routes/cleanup.py ``_owner``)."""
    src = (ROOT / "backend" / "web" / "routes" / "cleanup.py").read_text()
    body = src.split('@router.post("/api/leftovers/remove")', 1)[1].split(
        "@router.", 1
    )[0]
    assert "await _owner(request)" in body


# ----------------------------------------------------------- the default, run


@pytest.fixture
def door(monkeypatch):
    """Every call of the door, recorded and not done."""
    from backend.web.core import holding

    calls = []
    for k in KINDS:
        monkeypatch.setattr(
            removals,
            k,
            lambda *a, _k=k, **kw: calls.append((_k, a)) or "recorded, not done",
        )
    for k in HELD:
        monkeypatch.setattr(
            holding,
            k,
            lambda *a, _k=k, **kw: calls.append(("held." + _k, a))
            or ((None, "recorded, not done") if _k == "put" else "recorded, not done"),
        )
    return calls


class _NoProcs:
    def using(self, p):
        return ""


def test_with_the_default_settings_no_pass_removes_or_ends_anything(
    env, door, monkeypatch
):  # noqa: F811
    from backend.config.settings import load_settings
    from backend.ticket_ingestion.workspace_cleanup import prune_stale_workspaces
    from backend.web.core import branch_tidy, made_by_us

    monkeypatch.setattr(drv, "_procs", lambda: _NoProcs())
    monkeypatch.setattr(drv, "_clone_roots", lambda: [])
    monkeypatch.setattr(drv.dl, "agent_made", lambda: set())
    monkeypatch.setattr(ftd, "_kept", {})
    monkeypatch.delenv("MINDFLOCK_TEMP_SWEEP", raising=False)
    assert load_settings().cleanup.mode == ""  # the default, untouched

    # What auto would take: closed clean folders (old and new), an empty
    # folder and a failed clone under the root, old state copies, an empty
    # stale ticket workspace.
    ftd.since(now=time.time() - 2 * 3600)
    _e1, p_old = closed(env, "old", ago=5 * 3600)
    _e2, p_new = closed(env, "new", ago=3600)
    empty = os.path.join(env["root"], "u", "empty")
    os.makedirs(empty)
    tmpclone = os.path.join(env["root"], "x.clone-tmp")
    write(os.path.join(tmpclone, "f"), "x")
    old = time.time() - 30 * 86400
    os.utime(tmpclone, (old, old))
    home = Path(env["home"])
    for i in range(8):
        (home / ("state.json.corrupt-%d" % i)).write_text("{}")
    tickets = env["tmp"] / "tickets"
    (tickets / "pr-empty").mkdir(parents=True)
    os.utime(tickets / "pr-empty", (old, old))

    assert ftd.automatic() is False
    assert drv.settings()["mode"] == "off"
    ftd.tidy_pass(None)
    ftd.tidy_pass(None, now=time.time() + 2 * ftd.STRAYS_EVERY_S)
    assert ftd.maybe_offer(None) is False
    drv.pass_once(None)
    made_by_us.tidy_home(str(home))
    branch_tidy.pass_once(None)
    prune_stale_workspaces(tickets, now=time.time() + 30 * 86400)

    assert door == []
    for p in (p_old, p_new, empty, tmpclone, str(tickets / "pr-empty")):
        assert os.path.exists(p), p
    assert (
        len([n for n in os.listdir(home) if n.startswith("state.json.corrupt-")]) == 8
    )

    # The list judges them without touching anything, and only a press
    # removes: the safe ones are offered with a size and why.
    out = ftd.judge(None)
    assert {i["path"] for i in out["items"]} == {p_old, p_new}
    assert door == []


def test_a_sleep_nobody_pressed_ends_nothing_and_lists_what_is_left(door, monkeypatch):
    import os as _os

    from backend.web.core import session_reap, sleep

    me = _os.getpid()
    listed = []
    monkeypatch.setattr(sleep, "_alive", lambda p, s: True)
    monkeypatch.setattr(session_reap, "never_ended", lambda pids: set())
    monkeypatch.setattr(
        session_reap, "note_left", lambda t, f, rows: listed.extend(rows)
    )
    assert sleep._reap([(me, 1)], wait=0, pressed=False, title="w", folder="/f") == 0
    assert door == []
    assert [r["pid"] for r in listed] == [me] and listed[0]["why"] == sleep.W_SLEPT


def test_a_close_nobody_pressed_ends_nothing_and_lists_what_is_left(door, monkeypatch):
    from backend.web.core import made_by_us, session_reap, session_teardown as st

    me = os.getpid()
    listed = []
    monkeypatch.setattr(made_by_us, "_mode_off", lambda: False)
    monkeypatch.setattr(session_reap, "find", lambda caps, since=0: [(me, 1.0)])
    monkeypatch.setattr(
        session_reap, "note_left", lambda t, f, rows: listed.extend(rows)
    )
    monkeypatch.setattr(session_reap, "listening", lambda pids: {p: [] for p in pids})
    cap = {"tree": [{"pid": me, "exe": "/bin/sleep"}]}
    rec = st.Teardown(id="x", title="w", worktree="/f", panes={"agent": cap})
    assert rec.pressed is False  # nobody pressed: auto-close, a quiet session, a route
    st._reap_marked(rec, "agent")
    assert door == []
    assert [r["pid"] for r in listed] == [me] and listed[0]["why"] == st.W_UNPRESSED
    # A person's press does end it (session_reap.end, which signals only
    # through the door, and only while it is that very process).
    ended = []
    monkeypatch.setattr(
        session_reap, "end", lambda procs, *a, **k: ended.extend(procs) or []
    )
    rec = st.Teardown(
        id="y", title="w", worktree="/f", panes={"agent": cap}, pressed=True
    )
    st._reap_marked(rec, "agent")
    assert ended == [(me, 1.0)]


def test_the_branch_tidy_does_not_even_look_without_auto(monkeypatch):
    from backend.web.core import branch_tidy, made_by_us

    looked = []
    monkeypatch.setattr(
        branch_tidy, "gather", lambda srv: looked.append(1) or ({}, set())
    )
    monkeypatch.setattr(made_by_us, "_not_by_itself", lambda: True)  # the default
    assert branch_tidy.pass_once(None) == {"removed": [], "kept": []}
    assert looked == []
    monkeypatch.setattr(made_by_us, "_not_by_itself", lambda: False)  # auto
    branch_tidy.pass_once(None)
    assert looked == [1]


def test_the_routes_a_person_presses_say_so_and_the_sweeps_do_not(monkeypatch):
    """DELETE, /close and /cleanup (one door: _end_session_response), the
    bulk end and Tidy up's Close carry the press to the teardown; the closes
    nobody pressed (auto-close, a quiet session, a route step) don't."""
    import asyncio

    from backend.web import server
    from backend.web.core import session_end

    got = []
    monkeypatch.setattr(
        session_end, "end_session", lambda *a, **kw: got.append(kw) or {}
    )
    asyncio.run(server._end_session_response("w", wipe=False))
    assert got[-1].get("pressed") is True
    src = lambda rel: (ROOT / rel).read_text(encoding="utf-8")  # noqa: E731
    assert (
        "wait=False,\n            delete_branch=drop,\n            pressed=True,"
        in src("backend/web/server.py")
    )
    assert "end_session(srv.ENGINE, title, wipe=False, pressed=True)" in src(
        "backend/web/core/leftovers.py"
    )
    for rel in (
        "backend/web/core/auto_close.py",
        "backend/web/core/quiet_sessions.py",
        "backend/web/core/flight_kinds/land.py",
        "backend/web/core/flight_kinds/review.py",
    ):
        assert "pressed=True" not in src(rel), rel
