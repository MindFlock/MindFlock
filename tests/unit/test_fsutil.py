"""backend.fsutil: the shared atomic-write and forgiving JSON-read helpers."""

import json
import os
import stat

import pytest

from backend import fsutil


def _mode(p) -> int:
    return stat.S_IMODE(os.stat(p).st_mode)


def test_atomic_write_json_house_format_and_parent_dir(tmp_path):
    p = tmp_path / "a" / "b" / "doc.json"
    fsutil.atomic_write_json(p, {"é": 1})
    assert (
        p.read_text(encoding="utf-8")
        == json.dumps({"é": 1}, indent=2, ensure_ascii=False) + "\n"
    )
    assert os.listdir(p.parent) == ["doc.json"]


def test_atomic_write_json_passes_dumps_options(tmp_path):
    p = tmp_path / "doc.json"
    fsutil.atomic_write_json(
        p,
        {"b": 1, "a": "é"},
        indent=None,
        newline=False,
        ensure_ascii=True,
        sort_keys=True,
    )
    assert p.read_text() == json.dumps({"b": 1, "a": "é"}, sort_keys=True)


def test_mode_is_exact_and_defaults_to_owner_only(tmp_path):
    old = os.umask(0o077)
    try:
        fsutil.atomic_write_text(tmp_path / "shared", "x", mode=0o644)
    finally:
        os.umask(old)
    assert _mode(tmp_path / "shared") == 0o644
    fsutil.atomic_write_text(tmp_path / "private", "x")
    assert _mode(tmp_path / "private") == 0o600


def test_a_failed_write_keeps_the_old_file_and_no_temp(tmp_path, monkeypatch):
    p = tmp_path / "doc.json"
    p.write_text("old")

    def boom(src, dst):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(fsutil.os, "replace", boom)
    with pytest.raises(OSError):
        fsutil.atomic_write_bytes(p, b"new", prefix=".x.")
    assert p.read_text() == "old"
    assert os.listdir(tmp_path) == ["doc.json"]


def test_read_json_defaults(tmp_path):
    p = tmp_path / "doc.json"
    assert fsutil.read_json(p, {}) == {}  # missing
    p.write_text('{"a": ')
    assert fsutil.read_json(p, "d") == "d"  # corrupt
    p.write_bytes(b"\xff\xfe")
    assert fsutil.read_json(p, "d") == "d"  # not UTF-8
    p.write_text("[1, 2]")
    assert fsutil.read_json(p, None) == [1, 2]
    assert fsutil.read_json(p, {}, expect=dict) == {}  # wrong shape
    assert fsutil.read_json(tmp_path, "d") == "d"  # a directory: OSError


# --- a killed save's temp file is swept by the store's next save --------------
import time as _time

from backend import fsutil as _fs


def _old(p, days=3.0):
    t = _time.time() - days * 86400
    os.utime(p, (t, t))
    return p


def test_a_killed_saves_temp_file_goes_at_the_next_save(tmp_path, monkeypatch):
    monkeypatch.setattr(_fs, "_swept", {})
    monkeypatch.delenv("MINDFLOCK_TEMP_SWEEP", raising=False)
    left = tmp_path / ".flf.ab12cd_9.tmp"
    left.write_text("half")
    _old(left)
    _fs.atomic_write_json(
        str(tmp_path / "flights.json"), {"flights": {}}, prefix=".flf."
    )
    assert not left.exists()
    assert (tmp_path / "flights.json").exists()


def test_the_sweep_takes_only_this_stores_old_plain_temp_files(tmp_path, monkeypatch):
    monkeypatch.delenv("MINDFLOCK_TEMP_SWEEP", raising=False)
    d = tmp_path
    keep = {
        "fresh": d / ".flf.aaaaaaaa.tmp",  # a save under way right now
        "other": d / ".flp.bbbbbbbb.tmp",  # another store's
        "shape": d / ".flf.notmkstemp-name.tmp",  # not mkstemp's shape
        "person": d / ".flf.my-notes.tmp",
        "future": d / ".flf.cccccccc.tmp",  # a clock that jumped
    }
    for p in keep.values():
        p.write_text("x")
    for k in ("other", "shape", "person"):
        _old(keep[k])
    t = _time.time() + 30 * 86400
    os.utime(keep["future"], (t, t))
    folder = d / ".flf.dddddddd.tmp"
    folder.mkdir()
    _old(folder)
    outside = tmp_path.parent / "outside.txt"
    outside.write_text("not ours")
    link = d / ".flf.eeeeeeee.tmp"
    os.symlink(outside, link)
    gone = d / ".flf.ffffffff.tmp"
    gone.write_text("x")
    _old(gone)
    out = _fs.sweep_stale_temps(d, ".flf.", ".tmp", force=True)
    assert out == [str(gone)]
    assert all(p.exists() for p in keep.values())
    assert (
        folder.is_dir() and os.path.islink(link) and outside.read_text() == "not ours"
    )


def test_no_sweep_with_an_empty_suffix_or_cleanup_off(tmp_path, monkeypatch):
    p = tmp_path / ".scan-abcdefgh"
    p.write_text("x")
    _old(p)
    assert _fs.sweep_stale_temps(tmp_path, ".scan-", "", force=True) == []
    q = tmp_path / ".flf.abcdefgh.tmp"
    q.write_text("x")
    _old(q)
    monkeypatch.setenv("MINDFLOCK_TEMP_SWEEP", "0")
    assert _fs.sweep_stale_temps(tmp_path, ".flf.", ".tmp", force=True) == []
    assert p.exists() and q.exists()


def test_the_target_itself_is_never_swept(tmp_path, monkeypatch):
    monkeypatch.delenv("MINDFLOCK_TEMP_SWEEP", raising=False)
    target = tmp_path / ".x.abcdefgh.tmp"
    target.write_text("the store")
    _old(target)
    assert _fs.sweep_stale_temps(tmp_path, ".x.", ".tmp", keep=target, force=True) == []
    assert target.exists()


def test_deleted_sessions_entries_are_capped_closed_ones_never():
    from backend.web.core import recently_closed as rc

    now = 1_800_000_000.0
    old = now - 30 * 86400
    items = [{"id": "c%d" % i, "closed_at": old} for i in range(3)]
    items += [
        {"id": "w%d" % i, "wiped": True, "closed_at": old}
        for i in range(rc.WIPED_KEEP + 5)
    ]
    items += [{"id": "fresh", "wiped": True, "closed_at": now - 60}]
    items += [{"id": "undated", "wiped": True}]
    out = rc.cap_wiped(items, now=now)
    ids = [e["id"] for e in out]
    assert ids[:3] == ["c0", "c1", "c2"]
    assert "w%d" % (rc.WIPED_KEEP - 1) in ids and "w%d" % rc.WIPED_KEEP not in ids
    assert "fresh" in ids and "undated" in ids
