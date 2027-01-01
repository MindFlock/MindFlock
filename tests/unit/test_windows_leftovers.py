"""Left over on Windows: the moves into the holding folder and the Recycle
Bin, a folder a program holds open, a junction inside a held folder.

The windows-latest job runs this file (ci.yml: tests/unit/test_windows_*.py).
The first half runs everywhere with stand-ins for what Windows answers; the
second half asks Windows itself and runs only there: a real open file, a
real junction, the real SHFileOperationW.
"""

from __future__ import annotations

import os
import shutil
import sys

import pytest

from backend.web.core import holding, os_trash, removals
from backend.web.core import worktree_gc as gc

on_windows = pytest.mark.skipif(sys.platform != "win32", reason="asks Windows itself")


def _winerr(code: int, text: str = "Access is denied") -> OSError:
    exc = PermissionError(13, text)
    exc.winerror = code  # what Windows' OSError carries
    return exc


class _Shell32:
    """SHFileOperationW as a stand-in: answers ``rc``, moves nothing."""

    def __init__(self, rc=0, aborted=False, delete=True):
        self.rc, self.aborted, self.delete = rc, aborted, delete

    def SHFileOperationW(self, ref):  # noqa: N802 — Windows' name
        op = ref._obj
        if self.aborted:
            op.fAnyOperationsAborted = True
        if self.rc == 0 and not self.aborted and self.delete:
            shutil.rmtree(op.pFrom.rstrip("\0"))
        return self.rc


# ------------------------------------------------ what Windows answers, in words


def test_a_rename_windows_refuses_says_why_in_words():
    # "Access is denied" read as a permission fault; it is most often a
    # program with the folder (or a file in it) open.
    assert removals.rename_words(_winerr(5)) == removals.K_WIN_DENIED
    assert "a program has it or a file in it open" in removals.K_WIN_DENIED
    for code in (32, 33):
        assert removals.rename_words(_winerr(code, "in use")) == removals.K_WIN_IN_USE
    assert removals.rename_words(_winerr(206, "too long")) == removals.K_WIN_LONG
    # ERROR_PATH_NOT_FOUND is a long path only when one is that long.
    assert (
        removals.rename_words(_winerr(3, "not found"), "C:\\" + "x" * 300)
        == removals.K_WIN_LONG
    )
    assert removals.rename_words(
        _winerr(3, "The system cannot find the path specified"), "C:\\w"
    ) == ("The system cannot find the path specified")
    # Elsewhere (no winerror) the system's own words, as before.
    assert (
        removals.rename_words(OSError(18, "Invalid cross-device link"))
        == "Invalid cross-device link"
    )


def test_the_move_into_the_holding_folder_gives_those_words(tmp_path, monkeypatch):
    src, dst = tmp_path / "w", tmp_path / "held"
    src.mkdir()
    monkeypatch.setattr(removals, "_log", lambda *a, **k: None)

    def refuse(a, b):
        raise _winerr(32, "The process cannot access the file")

    monkeypatch.setattr(removals.os, "rename", refuse)
    assert removals.move(str(src), str(dst), "test") == removals.K_WIN_IN_USE
    assert src.is_dir() and not dst.exists()


def test_the_recycle_bins_answers_read_as_words(tmp_path):
    d = tmp_path / "w"
    d.mkdir()
    none = lambda p: (None, None)  # noqa: E731
    cases = {
        0x78: "access is denied, which most often means a program has it or a file in it open",
        0x79: "a path in it is too deep for the Recycle Bin",
        32: removals.K_WIN_IN_USE,
        5: removals.K_WIN_DENIED,
        0x402: "Windows answered code 1026",
    }
    for rc, words in cases.items():
        dest, why = os_trash._move_windows(str(d), shell32=_Shell32(rc=rc), policy=none)
        assert dest == "" and why == os_trash.K_WIN_NOT % words, rc
        assert why.startswith(
            "Windows didn't move it to the Recycle Bin: "
        ) and why.endswith(". It stays")
        assert "code" not in why or rc == 0x402
        assert d.is_dir()
    assert os_trash._move_windows(
        str(d), shell32=_Shell32(aborted=True), policy=none
    ) == ("", os_trash.K_WIN_STOPPED)
    assert os_trash._move_windows(
        str(d), shell32=_Shell32(delete=False), policy=none
    ) == ("", os_trash.K_WIN_STILL)
    assert os_trash._move_windows(str(d), shell32=_Shell32(), policy=none) == (
        "Recycle Bin",
        "",
    )


def test_a_link_is_never_put_away_as_a_folder(tmp_path, monkeypatch):
    target = tmp_path / "target"
    target.mkdir()
    link = tmp_path / "link"
    try:
        os.symlink(target, link, target_is_directory=True)
    except (OSError, NotImplementedError):
        pytest.skip("this account can't make a symlink")
    monkeypatch.setattr(holding, "root", lambda: str(tmp_path / "held"))
    assert removals.is_link(str(link)) and not removals.is_link(str(target))
    assert holding.put(str(link), "test")[1] == holding.K_LINK
    assert target.is_dir() and link.exists()


# ------------------------------------------------------ Windows itself


def _junction(target, link) -> None:
    import _winapi  # type: ignore[import-not-found]

    _winapi.CreateJunction(str(target), str(link))


@pytest.fixture
def folder_with_a_junction(tmp_path):
    """``w`` (4 KB of its own) holding a junction to ``big`` (8 MB)."""
    big = tmp_path / "big"
    big.mkdir()
    (big / "blob.bin").write_bytes(b"x" * (8 * 1024 * 1024))
    w = tmp_path / "w"
    w.mkdir()
    (w / "own.txt").write_bytes(b"y" * 4096)
    _junction(big, w / "cache")
    return w, big


@on_windows
def test_a_junction_is_a_link_to_every_walk(folder_with_a_junction):
    w, big = folder_with_a_junction
    j = str(w / "cache")
    assert not os.path.islink(j), "Windows: islink says no to a junction"
    assert removals.is_link(j)
    # The Recycle Bin's size check counts only w's own bytes, not big's 8 MB.
    assert os_trash._size_mb(str(w)) == 0
    # Left over's size of the held folder: nowhere near 8 MB.
    m = gc.walk_sizes(str(w))
    assert m is not None and m["size"] < 1024 * 1024, m
    # "Nobody touched it since": the junction is one entry, big not read.
    names = [row[0] for row in removals._shape(str(w))[1:]]
    assert "cache" in names and not any("blob.bin" in n for n in names), names
    assert (big / "blob.bin").is_file()


@on_windows
def test_a_junction_is_not_put_away(folder_with_a_junction, tmp_path, monkeypatch):
    w, big = folder_with_a_junction
    monkeypatch.setattr(holding, "root", lambda: str(tmp_path / "held"))
    assert holding.put(str(w / "cache"), "test")[1] == holding.K_LINK
    assert (big / "blob.bin").is_file()


@on_windows
def test_a_folder_with_a_file_open_in_it_stays_and_says_why(tmp_path, monkeypatch):
    monkeypatch.setattr(removals, "_log", lambda *a, **k: None)
    w = tmp_path / "w"
    (w / "src").mkdir(parents=True)
    f = w / "src" / "open.txt"
    f.write_text("held")
    with open(f, encoding="utf-8") as fh:
        err = removals.move(str(w), str(tmp_path / "moved"), "test")
        assert err in (removals.K_WIN_IN_USE, removals.K_WIN_DENIED), err
        assert fh.read() == "held"
    assert f.is_file() and not (tmp_path / "moved").exists()


@on_windows
def test_the_recycle_bin_refuses_a_folder_with_a_file_open_and_leaves_it_whole(
    tmp_path,
):
    w = tmp_path / "w"
    (w / "a").mkdir(parents=True)
    names = ["a/one.txt", "a/two.txt", "three.txt"]
    for n in names:
        (w / n).write_text(n)
    keep = lambda p: (False, None)  # noqa: E731 — a Recycle Bin that takes it
    with open(w / "a" / "one.txt", encoding="utf-8"):
        dest, why = os_trash._move_windows(str(w), policy=keep)
    assert dest == "", "Windows moved a folder with a file open in it"
    assert (
        why.startswith("Windows didn't move it to the Recycle Bin: ")
        or why == os_trash.K_WIN_STILL
    ), why
    assert "code" not in why, why
    # Whole: not one file went to the Recycle Bin on its own.
    assert all((w / n).is_file() for n in names)


@on_windows
def test_the_recycle_bin_takes_a_plain_folder(tmp_path):
    w = tmp_path / "w"
    w.mkdir()
    (w / "f.txt").write_text("x")
    assert os_trash._move_windows(str(w), policy=lambda p: (False, None)) == (
        "Recycle Bin",
        "",
    )
    assert not w.exists()
