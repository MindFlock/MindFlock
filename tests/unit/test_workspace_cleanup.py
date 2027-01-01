"""Unit tests for startup workspace cleanup."""

import time

import pytest

from backend.ticket_ingestion.workspace_cleanup import prune_stale_workspaces
from backend.workspace_setup import refresher_dirname

REFRESHER_DIRNAME = refresher_dirname("testmon")

_THREE_DAYS = 3 * 24 * 60 * 60


@pytest.fixture(autouse=True)
def _scratch_home(tmp_path_factory, monkeypatch):
    """may_go asks where MindFlock's worktrees are: a scratch home."""
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path_factory.mktemp("home")))


@pytest.fixture(autouse=True)
def auto(monkeypatch):
    """cleanup.mode = auto: the only setting under which anything goes by
    itself ("List, one click"); the first test says what the default does."""
    from backend.web.core import finished_tidy_driver as ftd

    monkeypatch.setattr(ftd, "automatic", lambda: True)


def test_the_default_removes_nothing(tmp_path, monkeypatch):
    from backend.web.core import finished_tidy_driver as ftd

    monkeypatch.setattr(ftd, "automatic", lambda: False)
    empty = tmp_path / "pr-empty"
    empty.mkdir()
    assert prune_stale_workspaces(tmp_path, now=time.time() + 5 * 86400) == 0
    assert empty.is_dir()


def test_only_what_can_lose_nothing_goes_by_itself(tmp_path):
    """Judge 5: a stale folder goes by itself only when it can lose nothing
    (finished_tidy.may_go: empty). One with anything in it (a run's clone
    and its work) and a loose file stay; Disk cleanup offers the clones."""
    stale_dir = tmp_path / "pr-1"
    stale_dir.mkdir()
    (stale_dir / "checkout.txt").write_text("x")
    stale_file = tmp_path / "old.log"
    stale_file.write_text("y")
    empty = tmp_path / "pr-empty"
    empty.mkdir()

    # Simulate booting 5 days after these entries were created.
    now = time.time() + 5 * 24 * 60 * 60
    removed = prune_stale_workspaces(tmp_path, now=now)

    assert removed == 1
    assert not empty.exists()
    assert (stale_dir / "checkout.txt").read_text() == "x"
    assert stale_file.read_text() == "y"


def test_keeps_entries_within_three_days(tmp_path):
    """Freshly created entries are left untouched."""
    fresh_dir = tmp_path / "pr-2"
    fresh_dir.mkdir()
    fresh_file = tmp_path / "recent.log"
    fresh_file.write_text("z")

    removed = prune_stale_workspaces(tmp_path)

    assert removed == 0
    assert fresh_dir.exists()
    assert fresh_file.exists()


def test_only_removes_entries_past_the_cutoff(tmp_path):
    """An entry just under three days old survives; just over is removed."""
    import os

    keep = tmp_path / "pr-keep"
    keep.mkdir()
    drop = tmp_path / "pr-drop"
    drop.mkdir()

    now = time.time() + 30 * 24 * 60 * 60  # fixed boot reference in the future
    day = 24 * 60 * 60
    os.utime(keep, (now - 2.9 * day, now - 2.9 * day))
    os.utime(drop, (now - 3.1 * day, now - 3.1 * day))

    removed = prune_stale_workspaces(tmp_path, now=now)

    assert removed == 1
    assert keep.exists()
    assert not drop.exists()


def test_preserves_testmon_refresher_workspace(tmp_path):
    """The long-lived testmon refresher workspace is never pruned, even when old."""
    refresher = tmp_path / REFRESHER_DIRNAME
    refresher.mkdir()
    (refresher / ".testmondata").write_text("seed")
    stale = tmp_path / "pr-9"
    stale.mkdir()

    # Boot 10 days later: both entries are well past the cutoff.
    now = time.time() + 10 * 24 * 60 * 60
    removed = prune_stale_workspaces(tmp_path, now=now)

    assert removed == 1
    assert refresher.exists()
    assert (refresher / ".testmondata").exists()
    assert not stale.exists()


def test_missing_workspace_dir_is_a_noop(tmp_path):
    """A non-existent workspace directory returns 0 without raising."""
    assert prune_stale_workspaces(tmp_path / "does-not-exist") == 0


def test_live_tmux_session_workspace_is_kept(tmp_path, monkeypatch):
    """A workspace with a live tmux pane working inside it survives cleanup
    regardless of age (a detached long-running agent must not be rmtree'd)."""
    from backend.ticket_ingestion import workspace_cleanup

    busy = tmp_path / "pr-busy"
    busy.mkdir()
    (busy / "src").mkdir()
    stale = tmp_path / "pr-stale"
    stale.mkdir()

    monkeypatch.setattr(
        workspace_cleanup,
        "_live_session_paths",
        lambda: {str((busy / "src").resolve())},
    )

    now = time.time() + 10 * 24 * 60 * 60
    removed = prune_stale_workspaces(tmp_path, now=now)

    assert removed == 1
    assert busy.exists()
    assert not stale.exists()


def test_nested_edit_counts_as_recent(tmp_path, monkeypatch):
    """Recency comes from the newest file in the tree, not the top-level dir
    mtime (which does not change for nested edits)."""
    import os

    from backend.ticket_ingestion import workspace_cleanup

    monkeypatch.setattr(workspace_cleanup, "_live_session_paths", lambda: set())

    ws = tmp_path / "pr-active"
    nested = ws / "src" / "pkg"
    nested.mkdir(parents=True)
    fresh_file = nested / "edited.py"
    fresh_file.write_text("recent work")

    now = time.time() + 10 * 24 * 60 * 60
    day = 24 * 60 * 60
    old = now - 9 * day
    # Everything looks 9 days old EXCEPT one deeply nested recent edit.
    for p in (ws, ws / "src", nested):
        os.utime(p, (old, old))
    os.utime(fresh_file, (now - 0.5 * day, now - 0.5 * day))

    removed = prune_stale_workspaces(tmp_path, now=now)

    assert removed == 0
    assert fresh_file.exists()


def test_does_not_follow_symlinked_dirs(tmp_path):
    """A stale symlink stays, and nothing is deleted through its target."""
    target = tmp_path / "real"
    target.mkdir()
    (target / "keep.txt").write_text("important")

    links = tmp_path / "links"
    links.mkdir()
    link = links / "pr-link"
    link.symlink_to(target)

    now = time.time() + 5 * 24 * 60 * 60
    removed = prune_stale_workspaces(links, now=now)

    assert removed == 0
    assert link.is_symlink()
    # The symlink target and its contents are untouched.
    assert (target / "keep.txt").read_text() == "important"
