"""A read cache never keeps a file rewritten without its stat changing.

Two writes inside one timestamp tick that keep the size leave mtime and size
the same (and the inode, for an edit in place): a cache keyed on them served
the older contents until the next write, for good if none came. This is git's
"racy git" gap, closed the same way (``fsutil.stat_sig`` / ``fsutil.settled``):
a signature taken while the file is too new to tell apart carries a hash of
its bytes (or, with no path, matches nothing), and a store rewritten by
rename is told apart by its new inode.
"""

from __future__ import annotations

import datetime as _dt
import os
import time

from backend import config, fsutil
from backend.session.instance import FromInstanceData
from backend.session.storage import GitWorktreeData, InstanceData, Status
from backend.web.core import code_outline as co
from backend.web.core import engine as engine_mod


def _back(path, secs=60) -> int:
    """Move ``path``'s mtime ``secs`` into the past (settled) → the mtime."""
    t = os.stat(path).st_mtime_ns - secs * 10**9
    os.utime(path, ns=(t, t))
    return t


# --------------------------------------------------------------------------- #
# the helper                                                                   #
# --------------------------------------------------------------------------- #
def test_a_fresh_file_matches_nothing_and_a_settled_one_matches_itself(tmp_path):
    p = tmp_path / "f"
    p.write_text("x")
    st = os.stat(p)
    assert not fsutil.settled(st)
    assert fsutil.stat_sig(st) != fsutil.stat_sig(st)
    _back(p)
    st = os.stat(p)
    assert fsutil.settled(st)
    assert fsutil.stat_sig(st) == fsutil.stat_sig(os.stat(p))
    assert fsutil.stat_sig(st) == (st.st_mtime_ns, st.st_size, st.st_ino, 0)


def _same_stat_rewrite(p, text):
    """Rewrite ``p`` in place with ``text`` (same length) and put its mtime
    back: mtime, size and inode all as before."""
    st = os.stat(p)
    with open(p, "r+") as fh:
        fh.write(text)
    os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
    again = os.stat(p)
    assert (again.st_ino, again.st_size, again.st_mtime_ns) == (
        st.st_ino,
        st.st_size,
        st.st_mtime_ns,
    )


def test_a_fresh_file_read_by_path_matches_its_own_bytes_only(tmp_path):
    """The hot-path side: a file that has not settled but did not change
    matches itself (no reread storm), and a same-stat rewrite does not."""
    p = tmp_path / "f"
    p.write_text("aaaa")
    first = fsutil.stat_sig(os.stat(p), p)
    assert first == fsutil.stat_sig(os.stat(p), p)
    _same_stat_rewrite(p, "bbbb")
    assert fsutil.stat_sig(os.stat(p), p) != first


def test_a_file_hashed_while_new_keeps_its_signature_as_it_settles(
    tmp_path, monkeypatch
):
    """A cache that read the file while it was new keeps what it read as the
    file settles (no second read for nothing), after one last look at the
    bytes; a same-stat rewrite made before that look is still caught."""
    now = {"settled": False}
    monkeypatch.setattr(fsutil, "settled", lambda st: now["settled"])
    monkeypatch.setattr(fsutil, "_SEEN_NEW", {})
    p = tmp_path / "f"
    p.write_text("aaaa")
    new = fsutil.stat_sig(os.stat(p), p)
    now["settled"] = True
    assert fsutil.stat_sig(os.stat(p), p) == new
    assert fsutil.stat_sig(os.stat(p), p) == new  # checked once, kept since

    q = tmp_path / "g"
    q.write_text("aaaa")
    now["settled"] = False
    seen = fsutil.stat_sig(os.stat(q), q)
    _same_stat_rewrite(q, "bbbb")
    now["settled"] = True
    assert fsutil.stat_sig(os.stat(q), q) != seen


def test_a_fresh_file_too_big_to_hash_matches_nothing(tmp_path, monkeypatch):
    monkeypatch.setattr(fsutil, "SIG_HASH_MAX_BYTES", 3)
    p = tmp_path / "f"
    p.write_text("aaaa")
    assert fsutil.stat_sig(os.stat(p), p) != fsutil.stat_sig(os.stat(p), p)


def test_a_settled_file_is_not_read_for_its_signature(tmp_path, monkeypatch):
    p = tmp_path / "f"
    p.write_text("aaaa")
    _back(p)
    monkeypatch.setattr(fsutil, "_digest", lambda st, path: 1 / 0)
    st = os.stat(p)
    assert fsutil.stat_sig(st, p) == (st.st_mtime_ns, st.st_size, st.st_ino, 0)


def test_a_whole_second_mtime_waits_for_a_coarse_filesystem(tmp_path):
    p = tmp_path / "f"
    p.write_text("x")
    whole = (time.time_ns() // 10**9 - 1) * 10**9  # 1 to 2 s ago, on a second
    os.utime(p, ns=(whole, whole))
    assert not fsutil.settled(os.stat(p))  # a 1 s grain can still rewrite it
    os.utime(p, ns=(whole + 1, whole + 1))  # as old, but a fine grain
    assert fsutil.settled(os.stat(p))


def test_a_future_mtime_is_not_settled(tmp_path):
    p = tmp_path / "f"
    p.write_text("x")
    t = time.time_ns() + 60 * 10**9
    os.utime(p, ns=(t, t))
    assert not fsutil.settled(os.stat(p))


# --------------------------------------------------------------------------- #
# a store rewritten by rename: the engine's state.json sync                    #
# --------------------------------------------------------------------------- #
def _data(title, wt):
    t = _dt.datetime.now(_dt.timezone.utc) - _dt.timedelta(seconds=600)
    return InstanceData(
        title=title,
        path=wt,
        branch="b",
        status=Status.Running,
        created_at=t,
        updated_at=t,
        program="bash",
        worktree=GitWorktreeData(repo_path=wt, worktree_path=wt, session_name=title),
    )


def test_the_engine_reads_state_json_again_after_a_same_stat_rewrite(
    tmp_path, monkeypatch
):
    """Another server rewrites state.json (a temp file renamed over it) with
    the same size inside the same mtime tick: the sync used to take the file
    for unchanged and never adopted what the rewrite added. The rewrite's new
    inode tells it apart."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    wt = tmp_path / "ws"
    wt.mkdir()
    a = engine_mod.Engine()
    a.instances["qqq1"] = FromInstanceData(_data("qqq1", str(wt)), attach=False)
    a.save()
    path = os.path.join(config.GetConfigDir(), config.StateFileName)
    _back(path)
    b = engine_mod.Engine()
    monkeypatch.setattr(engine_mod, "_ENGINE", b)
    monkeypatch.setattr(engine_mod, "_LAST_STATE_SIG", [None, None])
    engine_mod._sync_external_instances()
    assert "qqq1" in b.instances
    st = os.stat(path)
    with open(path, "rb") as fh:
        raw = fh.read()
    assert b"qqq1" in raw
    fsutil.atomic_write_bytes(path, raw.replace(b"qqq1", b"qqq2"))
    os.utime(path, ns=(st.st_mtime_ns, st.st_mtime_ns))  # the same tick
    again = os.stat(path)
    assert (again.st_mtime_ns, again.st_size) == (st.st_mtime_ns, st.st_size)
    engine_mod._sync_external_instances()
    assert "qqq2" in b.instances


def test_an_unchanged_fresh_state_json_is_read_once(tmp_path, monkeypatch):
    """The cost side: state.json is written often, so it is often new. A
    sync that finds it new but unchanged since the last one skips the read,
    as it did before (the bytes vouch for it)."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    wt = tmp_path / "ws"
    wt.mkdir()
    a = engine_mod.Engine()
    a.instances["qqq1"] = FromInstanceData(_data("qqq1", str(wt)), attach=False)
    a.save()
    path = os.path.join(config.GetConfigDir(), config.StateFileName)
    assert not fsutil.settled(os.stat(path))
    b = engine_mod.Engine()
    monkeypatch.setattr(engine_mod, "_ENGINE", b)
    monkeypatch.setattr(engine_mod, "_LAST_STATE_SIG", [None, None])
    reads = []
    real = config.LoadState
    monkeypatch.setattr(config, "LoadState", lambda: reads.append(1) or real())
    for _ in range(5):
        engine_mod._sync_external_instances()
    assert "qqq1" in b.instances
    assert len(reads) == 1


# --------------------------------------------------------------------------- #
# a file written in place and polled: the dialog watch's marker key            #
# --------------------------------------------------------------------------- #
def test_the_dialog_marker_key_moves_on_a_same_stat_rewrite(tmp_path, monkeypatch):
    """The activity hook rewrites its marker in place; the dialog watch
    compares a stat key to decide whether to look again. A rewrite with the
    same length in the same tick kept the key, and the watch missed it."""
    from backend.providers import activity_markers as am
    from backend.web import server

    monkeypatch.setenv("MINDFLOCK_ACTIVITY_MARKER_DIR", str(tmp_path))
    path = am.marker_path("mf_t")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text('{"state": "working"}')
    first = server._dialog_marker_key("mf_t")
    assert server._dialog_marker_key("mf_t") == first  # unchanged: no storm
    _same_stat_rewrite(path, '{"state": "clarify"}')
    assert server._dialog_marker_key("mf_t") != first


# --------------------------------------------------------------------------- #
# a file edited in place: the file view's outline memo                         #
# --------------------------------------------------------------------------- #
def _names(syms):
    return [s["name"] for s in syms]


def test_an_outline_is_not_kept_for_a_file_edited_in_place_in_the_same_tick(
    tmp_path, monkeypatch
):
    """An agent's edit writes the file in place (same inode) and keeps the
    size: mtime, size and inode all match the memo's. The outline was read
    while the file was still new, so it was never memoized: the edit shows."""
    monkeypatch.setattr(co, "_FULL_MEMO", {})
    p = tmp_path / "m.py"
    p.write_text("def aa():\n    pass\n")
    assert _names(co._full_for(str(p), "m.py")[1]) == ["aa"]
    _same_stat_rewrite(p, "def bb():\n    pass\n")
    assert _names(co._full_for(str(p), "m.py")[1]) == ["bb"]


def test_a_settled_file_is_still_outlined_once(tmp_path, monkeypatch):
    """The cost side: a file that has settled is memoized as before."""
    monkeypatch.setattr(co, "_FULL_MEMO", {})
    calls = []
    real = co.full_outline
    monkeypatch.setattr(co, "full_outline", lambda t, r: calls.append(r) or real(t, r))
    p = tmp_path / "m.py"
    p.write_text("def aa():\n    pass\n")
    _back(p)
    for _ in range(3):
        assert _names(co._full_for(str(p), "m.py")[1]) == ["aa"]
    assert calls == ["m.py"]
