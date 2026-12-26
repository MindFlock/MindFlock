"""Scrollback saved to disk and replayed into a revived pane
(core.scrollback_store + core.terminal._wrap_launch_cmd). tmux is faked: a
runner answers ``list-panes`` / ``capture-pane`` from a dict."""

from __future__ import annotations

import os
import stat
import time

import pytest

from backend.web.core import scrollback_store as sb
from backend.web.core import terminal


class FakeTmux:
    def __init__(self):
        self.panes = {}  # name -> dict(created, activity, hist, cursor, text)
        self.captures = []

    def __call__(self, argv):
        if argv[0] == "list-panes":
            rows = [
                "\t".join(
                    [
                        name,
                        str(p["created"]),
                        "0.0",
                        str(p["activity"]),
                        str(p["hist"]),
                        p.get("cursor", "0,0"),
                    ]
                )
                for name, p in self.panes.items()
            ]
            return 0, "\n".join(rows) + "\n"
        if argv[0] == "capture-pane":
            name = argv[-1].lstrip("=").rstrip(":")
            self.captures.append(name)
            p = self.panes.get(name)
            return (0, p["text"]) if p else (1, "")
        return 1, ""


@pytest.fixture
def home(tmp_path, monkeypatch):
    d = tmp_path / "mf"
    d.mkdir(mode=0o750)
    os.chmod(d, 0o750)
    monkeypatch.setenv("MINDFLOCK_HOME", str(d))
    monkeypatch.setenv(sb.ENV, "1")
    return d


def test_enabled_env_and_default(monkeypatch):
    monkeypatch.setenv(sb.ENV, "0")
    assert sb.enabled() is False
    monkeypatch.setenv(sb.ENV, "on")
    assert sb.enabled() is True
    monkeypatch.delenv(sb.ENV)
    assert sb.enabled() is True  # default on (no setting stored)


def test_clean_text_strips_controls_and_caps_at_a_line_start():
    assert sb.clean_text("\n\na\x1b[31mb  \n\x07c\n\n") == "a[31mb\nc"
    long = "\n".join("line %05d" % i for i in range(1000))
    out = sb.clean_text(long, max_bytes=100)
    assert len(out.encode()) <= 100
    assert out.split("\n")[0].startswith("line ")  # whole lines only
    assert out.endswith("line 00999")  # the newest text is kept


def test_saver_is_dirty_gated(home):
    tm = FakeTmux()
    tm.panes["mindflock_a"] = dict(
        created=100, activity=5, hist=10, text="hello\nworld\n"
    )
    tm.panes["mindflock_b"] = dict(created=200, activity=5, hist=0, text="b\n")
    tm.panes["someone_else"] = dict(created=1, activity=1, hist=1, text="private\n")
    s = sb.Saver(run=tm)
    assert s.tick() == 2
    assert sorted(tm.captures) == [
        "mindflock_a",
        "mindflock_b",
    ]  # never a non-MindFlock session
    tm.captures.clear()
    # Nothing moved: no capture at all.
    assert s.tick() == 0 and tm.captures == []
    # Output in one pane: only that one is captured.
    tm.panes["mindflock_a"]["activity"] = 6
    tm.panes["mindflock_a"]["text"] = "hello\nworld\nmore\n"
    assert s.tick() == 1 and tm.captures == ["mindflock_a"]
    p = sb.path_for("mindflock_a")
    assert p.read_text() == "hello\nworld\nmore\n"


def test_saver_bounds_captures_per_pass(home):
    tm = FakeTmux()
    for i in range(10):
        tm.panes["mindflock_%d" % i] = dict(
            created=i, activity=1, hist=1, text="x%d\n" % i
        )
    s = sb.Saver(run=tm, max_per_tick=3)
    assert s.tick() == 3
    assert s.tick() == 3
    assert s.flush() == 4  # shutdown: the rest, at once


def test_an_empty_pane_never_erases_a_saved_one(home):
    tm = FakeTmux()
    tm.panes["mindflock_a"] = dict(created=1, activity=1, hist=1, text="kept\n")
    s = sb.Saver(run=tm)
    s.tick()
    tm.panes["mindflock_a"] = dict(created=2, activity=2, hist=0, text="\n\n")
    s.tick()
    assert sb.path_for("mindflock_a").read_text() == "kept\n"


def test_file_and_dir_permissions(home):
    assert sb.save("mindflock_a", "secret output\n")
    p = sb.path_for("mindflock_a")
    assert stat.S_IMODE(p.stat().st_mode) == 0o600
    # The directory takes the config dir's own bits.
    assert stat.S_IMODE(p.parent.stat().st_mode) == stat.S_IMODE(home.stat().st_mode)


def test_render_replay_is_dimmed_with_a_dated_divider():
    at = time.mktime((2026, 12, 9, 14, 2, 0, 0, 0, -1))
    out = sb.render_replay("one\ntwo\n", at)
    assert out.startswith("\x1b[2mone\ntwo\x1b[0m\n")
    assert "earlier output, saved 2026-12-09 14:02" in out
    assert out.endswith("\x1b[0m\n\n")


def test_replay_prefix_cats_once_and_wrap_launch_cmd_prints_it_first(home, monkeypatch):
    assert sb.replay_prefix("mindflock_x") == ""  # nothing saved, nothing printed
    sb.save("mindflock_x", "build ok\n")
    pre = sb.replay_prefix("mindflock_x")
    replay = sb.path_for("mindflock_x", ".replay")
    assert pre == "cat %s 2>/dev/null; rm -f %s; " % (replay, replay)
    assert "build ok" in replay.read_text()

    monkeypatch.setattr(terminal, "_EXIT_MARKER_DIR", home / "markers")
    wrapped = terminal._wrap_launch_cmd("claude", "mindflock_x")
    # Printed into the pane (output), before the agent command; the agent's
    # argv is untouched, so none of it reaches the agent as input.
    assert wrapped.index("cat %s" % replay) < wrapped.index("claude")
    assert wrapped.startswith("rm -f ")

    monkeypatch.setenv(sb.ENV, "0")
    assert "cat " not in terminal._wrap_launch_cmd("claude", "mindflock_x")


def test_wrap_launch_cmd_unchanged_without_saved_scrollback(home, monkeypatch):
    monkeypatch.setattr(terminal, "_EXIT_MARKER_DIR", home / "markers")
    assert "cat " not in terminal._wrap_launch_cmd("claude", "mindflock_none")


def test_drop_title_and_prune(home):
    from backend.session.tmux.tmux import to_mindflock_tmux_name

    name = to_mindflock_tmux_name("my session")
    sb.save(name, "x\n")
    sb.replay_prefix(name)
    sb.drop_title("my session")
    assert not sb.path_for(name).exists()
    assert not sb.path_for(name, ".replay").exists()

    sb.save("mindflock_old", "o\n")
    sb.save("mindflock_live", "l\n")
    old = time.time() - (sb.ORPHAN_DAYS + 1) * 86400
    for n in ("mindflock_old", "mindflock_live"):
        os.utime(sb.path_for(n), (old, old))
    assert sb.prune(["mindflock_live"]) == 1
    assert sb.path_for("mindflock_live").exists()
    assert not sb.path_for("mindflock_old").exists()


def test_a_sign_in_window_is_never_saved(home):
    """What is typed into a sign-in window (a pasted code) and what it prints
    stay on its screen: an agent's sign-in (local or opened from another of
    your computers, core.remote_login) and GitHub's are never captured, and a
    file one left behind is removed at the next prune, whatever its age."""
    tm = FakeTmux()
    for name in ("mindflock_login_claude_work", "mindflock_login_gh"):
        tm.panes[name] = dict(created=1, activity=1, hist=1, text="code: SECRET-123\n")
    tm.panes["mindflock_agent"] = dict(created=2, activity=1, hist=1, text="ok\n")
    s = sb.Saver(run=tm)
    assert s.tick() == 1 and tm.captures == ["mindflock_agent"]
    assert s.flush() == 0 and tm.captures == ["mindflock_agent"]
    assert not sb.path_for("mindflock_login_claude_work").exists()
    # left by an older build: gone at once, even when "kept" and new
    sb.save("mindflock_login_claude_old", "SECRET-123\n")
    assert sb.prune(["mindflock_login_claude_old"]) == 1
    assert not sb.path_for("mindflock_login_claude_old").exists()
    assert sb.path_for("mindflock_agent").exists()
