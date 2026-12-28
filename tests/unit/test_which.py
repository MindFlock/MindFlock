"""backend.which: shutil.which's answers, without searching every Windows
folder on WSL for a program that isn't there."""

from __future__ import annotations

import os

import pytest

from backend import which as W


@pytest.fixture
def world(tmp_path, monkeypatch):
    monkeypatch.setattr(W, "_LISTED", {})
    linux, win, late = tmp_path / "bin", tmp_path / "win", tmp_path / "late"
    for d in (linux, win, late):
        d.mkdir()
    monkeypatch.setattr(W, "_windows_folder", lambda p: p == str(win))
    monkeypatch.setenv("PATH", os.pathsep.join(map(str, (linux, win, late))))

    def put(folder, name):
        f = folder / name
        f.write_text("#!/bin/sh\n")
        f.chmod(0o755)
        return str(f)

    return linux, win, late, put


def test_a_missing_program_never_searches_the_windows_folder(world, monkeypatch):
    _linux, win, _late, _put = world
    seen = []
    real = os.stat
    monkeypatch.setattr(
        os, "stat", lambda p, *a, **k: (seen.append(str(p)), real(p, *a, **k))[1]
    )
    assert W.which("nothere") is None
    assert not [p for p in seen if p.startswith(str(win) + os.sep)]


def test_order_and_answers_are_those_of_path(world):
    linux, win, late, put = world
    there = put(win, "tool")
    put(late, "tool")
    assert W.which("tool") == there  # the Windows folder comes first in PATH
    first = put(linux, "tool")
    assert W.which("tool") == first  # a Linux install counts at once
    assert W.which(there) == there  # a path is looked at as is


def test_a_program_installed_on_windows_is_found_after_the_listing_ages(
    world, monkeypatch
):
    _linux, win, _late, put = world
    assert W.which("newtool") is None
    made = put(win, "newtool")
    monkeypatch.setattr(W, "LISTED_FOR_S", 0.0)
    assert W.which("newtool") == made


def test_a_folder_that_cannot_be_listed_is_searched(world, monkeypatch):
    _linux, win, _late, put = world
    made = put(win, "tool")

    def refuse(_p):
        raise PermissionError("no")

    monkeypatch.setattr(W.os, "listdir", refuse)
    assert W.which("tool") == made


def test_a_replaced_shutil_which_is_asked(world, monkeypatch):
    monkeypatch.setattr(W.shutil, "which", lambda name: "/x/" + name)
    assert W.which("tool") == "/x/tool"
