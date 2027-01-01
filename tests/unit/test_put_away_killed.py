"""Put it away, killed at every step (what judge 5 didn't reach).

The person's Put it away (``finished_tidy.tidy(person=True)``: the work
pinned, small ignored files kept aside, the mark "going", the folder
removed, the mark "gone") is killed — power, SIGKILL — after each of its
steps, and while ``git worktree remove`` is half way through the folder.
Then MindFlock starts again: its automatic pass runs over the entry, and the
person presses Reopen. Every time, the folder comes back with all of its
work: an untracked file, an unstaged edit, a staged file (staged), and its
own ``.env.local`` (ignored, kept aside).

A kill is a ``BaseException`` no ``except Exception`` catches. Real git;
scratch home, repos and folders under the short temp root (tests/short_tmp.py) only; TMUX unset; no
tmux, no server."""

from __future__ import annotations

import datetime as _dt
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

import pytest
from tests import short_tmp


class Killed(BaseException):
    """The process died here."""


def git(cwd, *args, check=True) -> str:
    return subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=check
    ).stdout.strip()


@pytest.fixture
def home(monkeypatch):
    base = Path(short_tmp.mkdtemp("pak-"))
    h = base / "home"
    (h / "worktrees").mkdir(parents=True)
    (base / "assistant").mkdir()
    monkeypatch.setenv("MINDFLOCK_HOME", str(h))
    monkeypatch.setenv("MINDFLOCK_ASSISTANT_DIR", str(base / "assistant"))
    monkeypatch.delenv("TMUX", raising=False)
    monkeypatch.delenv("TMUX_PANE", raising=False)
    from backend.web.core import finished_tidy as ft

    ft._restored.clear()
    try:
        yield h
    finally:
        ft._restored.clear()
        shutil.rmtree(base, ignore_errors=True)


def _setup(home: Path):
    repo = home.parent / "repo"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.invalid")
    git(repo, "config", "user.name", "t")
    (repo / "a.txt").write_text("a\n")
    (repo / ".gitignore").write_text(".env.local\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "a")
    wt = home / "worktrees" / "work_0123456789abcdef"
    git(repo, "worktree", "add", "-q", "-b", "work", str(wt))
    (wt / "notes.txt").write_text("three hours of notes\n")  # untracked
    (wt / "a.txt").write_text("a, edited\n")  # unstaged
    (wt / "staged.txt").write_text("staged\n")
    git(wt, "add", "staged.txt")  # staged
    (wt / ".env.local").write_text("API_KEY=mine\n")  # ignored, small
    closed = _dt.datetime.now().astimezone() - _dt.timedelta(hours=2)
    entry = {
        "id": "w1",
        "title": "work",
        "folder": str(wt),
        "closed_at": closed.isoformat(),
        "data": {
            "spawned": True,
            "worktree": {"worktree_path": str(wt), "repo_path": str(repo)},
        },
    }
    from backend.web.core import recently_closed as rc

    rc._save_recently_closed([entry])
    return repo, wt


def _stored():
    from backend.web.core import recently_closed as rc

    return next(e for e in rc._load_recently_closed() if e.get("id") == "w1")


def _nothing_runs():
    from backend.web.core import worktree_gc as gc

    u = gc.Usage()
    u.procs = lambda p: ""
    return u


def _all_there(wt: Path) -> None:
    assert (wt / "notes.txt").read_text() == "three hours of notes\n"
    assert (wt / "a.txt").read_text() == "a, edited\n"
    assert (wt / "staged.txt").read_text() == "staged\n"
    assert (
        git(wt, "diff", "--cached", "--name-only") == "staged.txt"
    ), "staged as staged"
    assert "a.txt" in git(wt, "diff", "--name-only")
    assert (wt / ".env.local").read_text() == "API_KEY=mine\n"


def _after(fn):
    """``fn`` does its work, then the process dies."""

    def killed(*a, **kw):
        fn(*a, **kw)
        raise Killed()

    return killed


STEPS = [
    "after the mark",
    "during the last look",
    "after the move, before git is told",
    "after git is told, before the pin",
    "after the pin",
    "after the move",
]


@pytest.mark.parametrize("step", STEPS)
def test_put_away_killed_at_each_step_loses_nothing(step, home, monkeypatch):
    """1.0 (after judge 8): Put it away is the mark, the last look, then one
    rename into the holding folder (git told where it went, the commit
    pinned). Killed after each step, the pass and Reopen bring it back
    whole, and nothing it made is left behind unlisted."""
    from backend.web.core import finished_tidy as ft
    from backend.web.core import holding

    repo, wt = _setup(home)
    with pytest.MonkeyPatch.context() as mp:  # the kill only; the home stays
        if step == "after the mark":
            mp.setattr(ft, "_before_remove", lambda p: (_ for _ in ()).throw(Killed()))
        elif step == "during the last look":
            mp.setattr(ft, "_late", lambda *a, **k: (_ for _ in ()).throw(Killed()))
        elif step in (
            "after the move, before git is told",
            "after git is told, before the pin",
            "after the pin",
        ):
            real = holding._git

            def killed_at(cwd, *args, **kw):
                if step.endswith("before git is told") and args[:2] == (
                    "worktree",
                    "repair",
                ):
                    raise Killed()
                if (
                    step.endswith("before the pin")
                    and args[:1] == ("update-ref",)
                    and str(args[1]).startswith(holding.PIN_PREFIX)
                ):
                    raise Killed()
                cp = real(cwd, *args, **kw)
                if (
                    step == "after the pin"
                    and args[:1] == ("update-ref",)
                    and str(args[1]).startswith(holding.PIN_PREFIX)
                ):
                    raise Killed()
                return cp

            mp.setattr(holding, "_git", killed_at)
        else:
            mp.setattr(holding, "put", _after(holding.put))
        with pytest.raises(Killed):
            ft.tidy(_stored(), _nothing_runs(), person=True)
    assert os.environ["MINDFLOCK_HOME"] == str(home)
    if "move" in step or "git" in step or "pin" in step:
        assert not wt.exists(), "the kill came before the move: no proof"

    # MindFlock starts again: its automatic pass, then the person's Reopen.
    ft._restored.clear()
    ft.pass_once([_stored()], _nothing_runs())
    ft.bring_back(_stored(), prepare=False)
    _all_there(wt)
    assert git(wt, "symbolic-ref", "--short", "HEAD") == "work"
    assert ft.tidied(_stored()) is None, "the entry still says it is tidied away"
    # Nothing is left behind unlisted: the holding folder is empty again,
    # and no pin stays (its commit is on its branch).
    assert holding.held() == [], holding.held()
    assert not git(repo, "for-each-ref", "refs/mindflock/"), "a pin was left over"


def test_put_away_unkilled_comes_back_whole(home):
    """The same folder, Put it away not killed: moved whole, then back
    whole; its commit is on its branch, so no pin is left."""
    from backend.web.core import finished_tidy as ft

    repo, wt = _setup(home)
    assert ft.tidy(_stored(), _nothing_runs(), person=True)["ok"]
    assert not wt.exists()
    assert ft.bring_back(_stored(), prepare=False) is True
    _all_there(wt)
    assert not git(repo, "for-each-ref", ft.REF_PREFIX)
