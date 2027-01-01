"""Judge 17: an independent reader's failing tests, one per fault found at
bb6d72b48 ("judge 16's rulings Y1-Y3 and its note").

Each test has its own MindFlock home (``env`` of test_finished_tidy) and its
own Trash folder (``MINDFLOCK_TRASH_DIR`` from tests/conftest.py: never the
owner's). Run them with ``--basetemp`` under /private/tmp.

Faults, worst first:

1. Loses the person's work. Rewind keeps the tree first (``keep_worktree``)
   and then runs ``git reset --hard`` through ``holding.move_branch``. A
   person whose git config says ``submodule.recurse = true`` (a common
   global setting) makes that reset recurse: every submodule's working tree
   is reset to the recorded commit. The keep records a submodule as its
   gitlink only (``_touched_clones`` never counts the submodule at the
   gitlink's own path), so an uncommitted edit inside a submodule is in no
   commit, no object store and no folder afterwards (test 1). The same
   door serves the PR refresh and a clone session's resume; nothing passes
   ``-c submodule.recurse=false``.
2. Wrong word, does not block (X5). A Delete moves the folder while a
   program that is not the session's (the person's own terminal, a dev
   server started outside MindFlock) works in it: no 409 card names it and
   nothing tells the person; the program now runs inside the holding
   folder (and, after Move to Trash, inside the Trash). Seen live on a
   scratch MindFlock (``scripts/preview.py``): ``DELETE /api/instances/
   theme-toggle`` answered ``{"ok": true}`` and the ``sleep`` whose cwd was
   the worktree went on with its cwd in ``held/<id>/…``. Nothing was ended
   and no byte was lost (test 2).
"""

from __future__ import annotations

import os
import subprocess
import sys
import time

from tests.unit.test_finished_tidy import commit, env, git, write  # noqa: F401


def _worktree(env, name, branch=""):
    path = os.path.join(env["root"], name)
    git(env["repo"], "worktree", "add", "-q", "-b", branch or "u/" + name, path)
    return path


def _has(git_dir, obj):
    return (
        subprocess.run(
            ["git", "--git-dir", git_dir, "cat-file", "-e", obj], capture_output=True
        ).returncode
        == 0
    )


def _git_dirs(top):
    """Every git object store under ``top`` (repository, worktree notes,
    submodule repositories)."""
    out = []
    for d, dirs, _files in os.walk(top):
        if os.path.isdir(os.path.join(d, "objects")) and os.path.isfile(
            os.path.join(d, "HEAD")
        ):
            out.append(d)
    return out


# --- 1. Rewind with submodule.recurse ---------------------------------------


def _rewind_over_a_dirty_submodule(env, monkeypatch, recurse):
    from backend.web.core import flight_driver, flights
    from backend.web.core.flight_kinds import checkpoint

    lib = os.path.join(str(env["tmp"]), "libsrc")
    os.makedirs(lib)
    git(lib, "init", "-q", "-b", "main")
    commit(lib, "x.c", "orig\n")

    w = _worktree(env, "wr")
    git(w, "-c", "protocol.file.allow=always", "submodule", "add", "-q", lib, "sub")
    git(w, "commit", "-qm", "the library as a submodule")
    sha = git(w, "rev-parse", "HEAD").strip()  # where the checkpoint was taken
    write(os.path.join(w, "sub", "x.c"), "the agent's fix, not committed yet\n")
    fix = git(w, "hash-object", "sub/x.c").strip()
    if recurse:
        # The person's own setting (as set by ``git config --global``).
        git(env["repo"], "config", "submodule.recurse", "true")

    monkeypatch.setattr(flights, "_airborne", lambda f: None)
    monkeypatch.setattr(flights, "get", lambda fid: {"id": fid})
    monkeypatch.setattr(
        flight_driver,
        "_session_obs",
        lambda f, now, x: {"folder": w, "activity": "idle"},
    )
    step = {"id": "s1"}
    flight = {
        "id": "f1",
        "session": "wr",
        "steps": [step],
        "step_states": {"s1": {"detail": {"sha": sha, "repo": env["repo"]}}},
    }
    out = checkpoint.rewind(flight, step, {})
    now = open(os.path.join(w, "sub", "x.c")).read()
    stores = _git_dirs(str(env["tmp"]))
    kept = [d for d in stores if _has(d, fix)]
    return out, now, fix, stores, kept


def test_1_rewind_with_submodule_recurse_wipes_a_submodules_uncommitted_edit(
    env, monkeypatch
):
    """Steps: the person's git config has ``submodule.recurse = true``. A
    session's worktree has a submodule ``sub``; a route's checkpoint is
    taken there. The agent edits ``sub/x.c`` (not committed). The person
    presses Rewind to here on the checkpoint.

    ``checkpoint.rewind`` keeps the tree (``git add -A`` records ``sub`` as
    a gitlink: none of its files), then ``reset --hard`` — which, with the
    person's setting, resets the submodule's working tree too. The edit is
    in no repository and no folder afterwards."""
    out, now, fix, stores, kept = _rewind_over_a_dirty_submodule(
        env, monkeypatch, recurse=True
    )
    assert now == "the agent's fix, not committed yet\n" or kept, (
        "Rewind (%r) reset the submodule's working tree under the person's "
        "submodule.recurse=true: sub/x.c is now %r, and the agent's "
        "uncommitted fix (blob %s) is in none of %d object stores"
        % (out, now, fix[:10], len(stores))
    )


def test_1_control_without_the_setting_the_submodules_edit_stays(env, monkeypatch):
    """The same steps without ``submodule.recurse``: the reset leaves the
    submodule alone and the fix is still in its file."""
    out, now, _fix, _stores, _kept = _rewind_over_a_dirty_submodule(
        env, monkeypatch, recurse=False
    )
    assert out.get("kept"), out
    assert now == "the agent's fix, not committed yet\n", now


# --- 2. Delete moves a folder another program works in, without a word ------


def test_2_a_delete_names_a_program_not_the_sessions_working_in_its_folder(
    env, monkeypatch
):
    """Steps: a program the person started outside MindFlock (their own
    terminal; here a ``sleep``) has its working folder inside a session's
    worktree. The person presses Delete.

    The X5 claim: "Delete: anything still running with its working folder
    inside the folder that moves raises the 409 card". ``shell_busy`` only
    asks the session's two panes (``survivors_in``), so the card never
    comes: the folder moves under the program and the person is not told.
    """
    from backend.web.core import session_end, session_reap

    w = _worktree(env, "wd")
    os.makedirs(os.path.join(w, "src"))
    p = subprocess.Popen(
        [sys.executable, "-c", "import time; time.sleep(60)"],
        cwd=os.path.join(w, "src"),
        start_new_session=True,
    )
    try:
        time.sleep(0.3)
        # No Shell tab open, and the agent pane is already gone (or has
        # nothing of its own left): only the person's program is in there.
        monkeypatch.setattr(
            session_reap, "shell_programs", lambda n: {"running": [], "detached": []}
        )
        monkeypatch.setattr(session_reap, "panes", lambda *a, **k: {})
        monkeypatch.setattr(
            session_end,
            "_server",
            lambda: type(
                "S", (), {"_shell_tmux_name": staticmethod(lambda t: t + "_sh")}
            )(),
        )
        inst = type(
            "I",
            (),
            {
                "GetWorktreePath": lambda self: w,
                "InPlace": False,
                "TmuxName": "mindflock_wd",
            },
        )()
        busy = session_end.shell_busy("wd", inst)
        named = busy.to_json().get("here") if busy is not None else []
        assert named, (
            "Delete would move %s while pid %d (not the session's) works in "
            "%s/src: no 409 card names it, and nothing tells the person"
            % (w, p.pid, w)
        )
    finally:
        p.kill()
        p.wait(timeout=5)
