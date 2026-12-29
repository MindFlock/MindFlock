"""backend/session/scratch.py: MindFlock's own files in a tree are never
written through a link or into what a tree committed under their name."""

import os

import pytest

from backend.session import scratch


def test_open_append_creates_and_appends(tmp_path):
    p = tmp_path / ".mindflock_setup.log"
    with scratch.open_append(p) as f:
        f.write("a\n")
    with scratch.open_append(p) as f:
        f.write("b\n")
    assert p.read_text() == "a\nb\n"
    with scratch.open_append(p, binary=True) as f:
        f.write(b"c\n")
    assert p.read_text() == "a\nb\nc\n"


def test_open_append_never_writes_through_a_link(tmp_path):
    victim = tmp_path / "victim"
    victim.write_text("precious")
    p = tmp_path / ".mindflock_setup.log"
    os.symlink(victim, p)
    with scratch.open_append(p) as f:
        f.write("log\n")
    assert victim.read_text() == "precious"
    assert not p.is_symlink() and p.read_text() == "log\n"


def test_open_append_replaces_a_folder_or_fifo(tmp_path):
    d = tmp_path / ".mindflock_setup.log"
    (d / "x").mkdir(parents=True)
    with scratch.open_append(d) as f:
        f.write("1")
    assert d.is_file()
    fifo = tmp_path / ".mindflock_status"
    os.mkfifo(fifo)
    with scratch.open_append(fifo) as f:
        f.write("2")
    assert fifo.is_file() and fifo.read_text() == "2"


@pytest.mark.skipif(not hasattr(os, "O_NOFOLLOW"), reason="POSIX open flag")
def test_open_append_refuses_a_link_that_appears_in_between(tmp_path, monkeypatch):
    """A link put there after the clear (a racing git pull): the open
    fails rather than follow it."""
    victim = tmp_path / "victim"
    victim.write_text("precious")
    p = tmp_path / ".mindflock_setup.log"
    real = scratch._take_away

    def racing(path, folder_ok):
        real(path, folder_ok)
        os.symlink(victim, path)

    monkeypatch.setattr(scratch, "_take_away", racing)
    with pytest.raises(OSError):
        scratch.open_append(p)
    assert victim.read_text() == "precious"


def test_open_append_checks_the_file_id_where_there_is_no_nofollow(
    tmp_path, monkeypatch
):
    """The Windows form: no O_NOFOLLOW, so the opened file must be the one
    the path names."""
    victim = tmp_path / "victim"
    victim.write_text("precious")
    p = tmp_path / ".mindflock_setup.log"
    monkeypatch.delattr(os, "O_NOFOLLOW", raising=False)
    real = scratch._take_away

    def racing(path, folder_ok):
        real(path, folder_ok)
        os.symlink(victim, path)

    monkeypatch.setattr(scratch, "_take_away", racing)
    with pytest.raises(OSError):
        scratch.open_append(p)
    monkeypatch.setattr(scratch, "_take_away", real)
    with scratch.open_append(p) as f:
        f.write("ok")
    assert victim.read_text() == "precious" and p.read_text() == "ok"
