"""Unit tests for :mod:`backend.web.core.recently_closed`.

The undo store behind reopen / Ctrl+Z: closing a session stashes its serialized
data so it can be reopened against the same worktree. These tests isolate the
on-disk store via the ``_recently_closed_path`` server seam and drive the
record → load round-trip, dedup, and the newest-N cap with a light fake
instance (no tmux / git / real Instance construction).
"""

from __future__ import annotations

import os
from types import SimpleNamespace

import pytest

from backend import session
from backend.web import server
from backend.web.core import recently_closed as rc


@pytest.fixture()
def store(tmp_path, monkeypatch):
    path = tmp_path / "recently_closed.json"
    monkeypatch.setattr(server, "_recently_closed_path", lambda: str(path))
    return path


class _FakeData:
    def __init__(self, title):
        self._title = title

    def to_dict(self):
        return {"title": self._title, "status": 999}


def _fake_inst(
    title="win", branch="feat", folder="/tmp/wt", in_place=False, provisioned=False
):
    inst = SimpleNamespace(
        Title=title,
        Branch=branch,
        Path=folder,
        InPlace=in_place,
        Provisioned=provisioned,
    )
    inst.ToInstanceData = lambda: _FakeData(title)
    inst.GetWorktreePath = lambda: folder
    return inst


def test_save_load_round_trip(store):
    assert rc._load_recently_closed() == []  # empty store reads as []
    rc._save_recently_closed([{"title": "a"}, {"title": "b"}])
    items = rc._load_recently_closed()
    assert [i["title"] for i in items] == ["a", "b"]


def test_save_keeps_every_entry(store):
    # No cap: Recently closed lists every closed session until it is reopened
    # or forgotten.
    many = [{"title": "s%d" % i} for i in range(500)]
    rc._save_recently_closed(many)
    loaded = rc._load_recently_closed()
    assert len(loaded) == 500
    assert loaded[0]["title"] == "s0" and loaded[-1]["title"] == "s499"


def test_record_closed_stashes_reopenable_entry(store, tmp_path):
    wt = tmp_path / "wt-a"
    wt.mkdir()
    rc._record_closed(_fake_inst(title="alpha", branch="b1", folder=str(wt)))
    items = rc._load_recently_closed()
    assert len(items) == 1
    entry = items[0]
    assert entry["title"] == "alpha"
    assert entry["branch"] == "b1"
    assert entry["folder"] == str(wt)
    # Reopen should bring it back running, not paused/loading.
    assert entry["data"]["status"] == int(session.Running)


def test_record_closed_dedupes_same_worktree_and_title(store, tmp_path):
    wt = tmp_path / "wt-shared"
    wt.mkdir()
    rc._record_closed(_fake_inst(title="alpha", folder=str(wt)))
    rc._record_closed(_fake_inst(title="alpha", folder=str(wt)))
    titles = [e["title"] for e in rc._load_recently_closed()]
    assert titles.count("alpha") == 1  # newest close wins, no pile-up


def test_record_closed_keeps_distinct_titles_on_shared_worktree(store, tmp_path):
    # A copy and its origin share one worktree; both must stay recoverable so
    # Ctrl+Z can reopen each in turn.
    wt = tmp_path / "wt-copy"
    wt.mkdir()
    rc._record_closed(_fake_inst(title="origin", folder=str(wt)))
    rc._record_closed(_fake_inst(title="copy", folder=str(wt)))
    titles = sorted(e["title"] for e in rc._load_recently_closed())
    assert titles == ["copy", "origin"]


# --- concurrent closes, atomic writes, the stale reopen write ---------------


def _run_threads(n, fn):
    import threading

    gate = threading.Barrier(n)
    errors = []

    def _one(i):
        try:
            gate.wait(timeout=10)
            fn(i)
        except Exception as err:  # noqa: BLE001
            errors.append(err)

    threads = [threading.Thread(target=_one, args=(i,)) for i in range(n)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert errors == []


def test_twenty_closes_at_once_keep_twenty_entries(store, tmp_path):
    # A bulk close used to be N unlocked read-modify-writes of one file.
    rc._save_recently_closed([{"id": "old", "title": "old", "folder": ""}])

    def _close(i):
        rc._record_closed(
            _fake_inst(title="s%d" % i, folder=str(tmp_path / ("wt%d" % i)))
        )

    _run_threads(20, _close)
    titles = sorted(e["title"] for e in rc._load_recently_closed())
    assert titles == sorted(["old"] + ["s%d" % i for i in range(20)])


def test_record_entries_writes_once_for_many(store, tmp_path, monkeypatch):
    saves = []
    real = rc._save_recently_closed
    monkeypatch.setattr(
        server, "_save_recently_closed", lambda items: (saves.append(1), real(items))
    )
    entries = [
        rc._closed_entry(_fake_inst(title="b%d" % i, folder=str(tmp_path / str(i))))
        for i in range(10)
    ]
    rc.record_entries(entries)
    assert len(saves) == 1
    # Newest (last closed) first, like ten single closes in a row.
    assert [e["title"] for e in rc._load_recently_closed()] == [
        "b%d" % i for i in reversed(range(10))
    ]


def test_save_is_atomic_and_leaves_no_temp_file(store, monkeypatch):
    rc._save_recently_closed([{"title": "kept"}])
    seen = []
    real_replace = rc.os.replace

    def _replace(src, dst):
        # Mid-save the real file still holds the last complete list.
        seen.append([e["title"] for e in rc._load_recently_closed()])
        return real_replace(src, dst)

    monkeypatch.setattr(rc.os, "replace", _replace)
    rc._save_recently_closed([{"title": "kept"}, {"title": "new"}])
    assert seen == [["kept"]]
    assert [e["title"] for e in rc._load_recently_closed()] == ["kept", "new"]
    # The store and its last good copy; no temp file left behind.
    assert sorted(p.name for p in store.parent.iterdir()) == [
        store.name,
        store.name + ".bak",
    ]


def test_failed_save_keeps_the_old_list(store, monkeypatch):
    rc._save_recently_closed([{"title": "kept"}])

    def _boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(rc.os, "replace", _boom)
    rc._save_recently_closed([{"title": "lost"}])
    monkeypatch.setattr(rc.os, "replace", os.replace)
    assert [e["title"] for e in rc._load_recently_closed()] == ["kept"]
    # The store and its last good copy; no temp file left behind.
    assert sorted(p.name for p in store.parent.iterdir()) == [
        store.name,
        store.name + ".bak",
    ]


def test_remove_keeps_entries_closed_after_the_read(store):
    # What a reopen does: it read the list, booted an agent (slow), and only
    # then drops its own entry. A close in between must survive.
    rc._save_recently_closed([{"id": "a", "title": "a"}])
    stale = rc._load_recently_closed()
    assert [e["id"] for e in stale] == ["a"]
    rc._record_closed(_fake_inst(title="later", folder=""))
    rc.remove("a")
    assert [e["title"] for e in rc._load_recently_closed()] == ["later"]


def test_removes_racing_closes_lose_nothing(store, tmp_path):
    rc._save_recently_closed(
        [{"id": "gone%d" % i, "title": "gone%d" % i, "folder": ""} for i in range(10)]
    )

    def _both(i):
        if i % 2:
            rc.remove("gone%d" % (i // 2))
        else:
            rc._record_closed(
                _fake_inst(title="new%d" % i, folder=str(tmp_path / str(i)))
            )

    _run_threads(20, _both)
    titles = sorted(e["title"] for e in rc._load_recently_closed())
    # Odd threads removed gone0..gone9; even ones added ten new entries.
    assert titles == sorted("new%d" % i for i in range(0, 20, 2))


def test_annotate_goes_through_the_lock(store):
    rc._save_recently_closed([{"id": "a", "title": "a"}])
    assert rc.annotate("a", last_reply="done") is True
    assert rc._load_recently_closed()[0]["last_reply"] == "done"
    assert rc.annotate("nope", x=1) is False


# --- a damaged store is not an empty one --------------------------------------


def test_an_unreadable_store_is_never_taken_for_empty_and_written_over(store):
    rc._save_recently_closed([{"id": "a", "title": "a", "folder": ""}])
    rc._save_recently_closed(
        [
            {"id": "b", "title": "b", "folder": ""},
            {"id": "a", "title": "a", "folder": ""},
        ]
    )
    good = store.read_text()
    # Two writers' bytes interleaved, as measured on the old code.
    store.write_text(good[: len(good) // 2] + good)
    # The last good copy stands in: the history is not "empty".
    assert [e["title"] for e in rc._load_recently_closed()] == ["a"]
    rc._record_closed(_fake_inst(title="c", folder=""))
    assert [e["title"] for e in rc._load_recently_closed()] == ["c", "a"]
    # The damaged file was kept, not written over, and did not become the backup.
    assert (
        (store.parent / (store.name + ".unreadable"))
        .read_text()
        .startswith(good[: len(good) // 2])
    )
    rc._record_closed(_fake_inst(title="d", folder=""))
    assert [e["title"] for e in rc._load_recently_closed()] == ["d", "c", "a"]


def test_an_unreadable_store_with_no_backup_is_kept_aside(store):
    store.write_text("{not json")
    assert rc._load_recently_closed() == []
    rc._record_closed(_fake_inst(title="a", folder=""))
    assert [e["title"] for e in rc._load_recently_closed()] == ["a"]
    assert (store.parent / (store.name + ".unreadable")).read_text() == "{not json"


def test_a_store_that_holds_something_else_is_unreadable_too(store):
    store.write_text('{"title": "not a list"}')
    rc._record_closed(_fake_inst(title="a", folder=""))
    assert (store.parent / (store.name + ".unreadable")).exists()
    assert [e["title"] for e in rc._load_recently_closed()] == ["a"]


def test_a_missing_store_is_simply_empty(store):
    assert rc._load_recently_closed() == []
    rc._record_closed(_fake_inst(title="a", folder=""))
    assert not (store.parent / (store.name + ".unreadable")).exists()
    assert not (store.parent / (store.name + ".bak")).exists()


def test_a_close_resolves_paths_only_for_its_own_title(store, tmp_path, monkeypatch):
    """It used to call realpath once per stored entry on every close."""
    rc._save_recently_closed(
        [
            {"id": "e%d" % i, "title": "e%d" % i, "folder": str(tmp_path / ("w%d" % i))}
            for i in range(200)
        ]
        + [{"id": "old", "title": "s", "folder": str(tmp_path / "wt")}]
    )
    calls = []
    real = os.path.realpath
    monkeypatch.setattr(
        rc.os.path,
        "realpath",
        lambda p, *a, **k: (calls.append(p), real(p, *a, **k))[1],
    )
    rc._record_closed(_fake_inst(title="s", folder=str(tmp_path / "wt")))
    monkeypatch.undo()
    mine = [p for p in calls if str(p).startswith(str(tmp_path))]
    assert len(mine) <= 2, mine


def test_the_store_is_written_whole_by_one_encoder_call(store, monkeypatch):
    # The store keeps every closed session, so it only grows: a close must
    # not pay the slow piecewise encoder for all of it (``json.dump`` to a
    # file). Same bytes as before, one ``dumps``.
    import json as _json

    calls = []
    real = _json.dumps
    monkeypatch.setattr(
        rc.json, "dumps", lambda o, *a, **k: calls.append(1) or real(o, *a, **k)
    )
    monkeypatch.setattr(
        rc.json, "dump", lambda *a, **k: pytest.fail("piecewise encoder")
    )
    items = [{"id": "e%d" % i, "title": "s%d" % i, "data": {"n": i}} for i in range(50)]
    rc._save_recently_closed(items)
    assert calls == [1]
    assert store.read_text() == real(items)
    assert rc._load_recently_closed() == items


def test_a_reopened_parent_gets_its_running_workers_back():
    import types

    from backend.web.core import recently_closed as rc

    def ses(lid, parent=""):
        return types.SimpleNamespace(LineageId=lid, Parent=parent)

    eng = types.SimpleNamespace(
        instances={
            "a": ses("1"),
            "b": ses("2", "boss"),
            "moved": ses("3", "other"),
            "again": ses("99"),
            "orch": ses("0", "boss"),
        }
    )
    entry = {
        "data": {"parent": "boss"},
        "children": [
            {"title": "a", "lineage_id": "1"},
            {"title": "b", "lineage_id": "2"},
            {"title": "moved", "lineage_id": "3"},  # given another parent since
            {"title": "again", "lineage_id": "4"},  # a new session of that name
            {"title": "gone", "lineage_id": "5"},
        ],
    }
    assert rc.give_children_back(eng, entry, "orch") == ["a", "b"]
    assert [eng.instances[t].Parent for t in ("a", "b", "moved", "again")] == [
        "orch",
        "orch",
        "other",
        "",
    ]
