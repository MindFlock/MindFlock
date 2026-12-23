"""An open Diff tab follows the worktree, not the row's 10 s diff stats.

After an agent's edit the Diff tab took 2 to 15 s to show it: it reloaded
only when the session row's diff stats moved, and the server recomputes
those every 10 s on a 4 s tick. ``GET /api/instances/{title}/diff-stamp``
answers a fingerprint of what the diff depends on (two quick git reads, no
diff); an open, visible tab asks about once a second and reloads when it
moves. Nothing asks it while no Diff tab is on screen: the route is not
part of the list, the snapshot or any loop."""

from __future__ import annotations

import asyncio
import json
import os
import subprocess
import time
from pathlib import Path

import pytest

from backend.web import server
from backend.web.core import snapshot


def _git(cwd, *args: str) -> str:
    cp = subprocess.run(
        ["git", "-C", str(cwd), "-c", "user.email=t@t", "-c", "user.name=t", *args],
        capture_output=True,
        text=True,
    )
    assert cp.returncode == 0, cp.stderr + cp.stdout
    return cp.stdout


class _Inst:
    Title = "t"

    def __init__(self, wt: str, started: bool = True):
        self._wt, self._started = wt, started

    def Started(self):
        return self._started

    def GetWorktreePath(self):
        return self._wt


@pytest.fixture()
def work(tmp_path, monkeypatch):
    path = tmp_path / "work"
    path.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    (path / "a.txt").write_text("one\n")
    _git(path, "add", "-A")
    _git(path, "commit", "-q", "-m", "init")
    inst = _Inst(str(path))
    monkeypatch.setattr(server, "git_available", lambda: True)
    monkeypatch.setattr(server, "_inst_or_404", lambda title: (inst, None))
    monkeypatch.setattr(server, "_session_fork_point", lambda inst, wt: "HEAD")
    return path


def _stamp():
    resp = asyncio.run(server.instance_diff_stamp("t"))
    assert resp.status_code == 200, resp.body
    return json.loads(resp.body)["stamp"]


def _touch_later(p: Path) -> None:
    # A filesystem with coarse mtimes must still see a same-size rewrite.
    t = time.time() + 5
    os.utime(p, (t, t))


def test_the_stamp_holds_still_while_nothing_changes(work):
    a = _stamp()
    assert isinstance(a, str) and len(a) == 40
    assert _stamp() == a


def test_an_edit_a_new_file_and_a_commit_each_move_it(work):
    seen = [_stamp()]
    (work / "a.txt").write_text("one\ntwo\n")  # an edit to a tracked file
    seen.append(_stamp())
    (work / "a.txt").write_text("one\n2wo\n")  # the same file again, same size
    _touch_later(work / "a.txt")
    seen.append(_stamp())
    (work / "new.txt").write_text("n\n")  # an untracked file
    seen.append(_stamp())
    _git(work, "add", "-A")
    _git(work, "commit", "-q", "-m", "more")  # a commit
    seen.append(_stamp())
    assert len(set(seen)) == len(seen), seen


def test_reading_the_stamp_leaves_the_folder_and_the_stat_cache_alone(work):
    (work / "a.txt").write_text("one\ntwo\n")
    idx = work / ".git" / "index"
    before = (idx.read_bytes(), idx.stat().st_mtime_ns)
    cache = dict(snapshot._DIFF_STAT_CACHE)
    _stamp()
    _stamp()
    assert (idx.read_bytes(), idx.stat().st_mtime_ns) == before
    assert snapshot._DIFF_STAT_CACHE == cache


def test_a_session_with_no_folder_to_read_has_no_stamp(work, monkeypatch):
    for inst in (_Inst(str(work), started=False), _Inst(str(work / "nope")), _Inst("")):
        monkeypatch.setattr(server, "_inst_or_404", lambda title, i=inst: (i, None))
        assert _stamp() is None


def test_nothing_on_the_server_asks_for_it_by_itself():
    """No extra cost with no Diff tab open: only the route itself reads the
    fingerprint for a stamp; the list and the loops never call it."""
    root = Path(server.__file__).resolve().parent
    callers = [
        p.relative_to(root).as_posix()
        for p in root.rglob("*.py")
        if "instance_diff_stamp" in p.read_text(encoding="utf-8")
    ]
    assert callers == ["server.py"]
    assert (
        Path(server.__file__).read_text(encoding="utf-8").count("instance_diff_stamp")
        == 1
    )
