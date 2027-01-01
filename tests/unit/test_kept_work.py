"""core.kept_work: a closed session kept only by unfinished work is said
once, and its two ways out never lose that work."""

from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

import pytest

from backend.web.core import finished_tidy as ft
from backend.web.core import kept_work as kw
from backend.web.core import worktree_gc as gc
from backend.web.core import worktree_gc_driver as wgd


def git(cwd, *args):
    return subprocess.run(
        ["git", "-C", str(cwd), *args], capture_output=True, text=True, check=True
    ).stdout.strip()


@pytest.fixture
def world(tmp_path, monkeypatch):
    """A repo, a worktree of a closed session under the worktrees root, and
    its Recently closed entry (closed long enough ago to be due)."""
    repo = tmp_path / "acme-api"
    repo.mkdir()
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.invalid")
    git(repo, "config", "user.name", "t")
    (repo / "a.txt").write_text("a\n")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "a")
    root = tmp_path / "worktrees"
    root.mkdir()
    wt = root / "nl-work"
    git(repo, "worktree", "add", "-q", "-b", "agent/nl-work", str(wt))
    entry = {
        "id": "rc1",
        "title": "nl-work",
        "closed_at": time.time() - 30 * 86400,
        "data": {
            "worktree": {
                "worktree_path": str(wt),
                "repo_path": str(repo),
                "branch_name": "agent/nl-work",
            }
        },
    }
    monkeypatch.setattr(gc, "worktrees_root", lambda: str(root))
    monkeypatch.setattr(wgd, "_closed_entries", lambda srv: [entry])
    monkeypatch.setattr(ft, "folder_of", lambda e: str(wt))
    monkeypatch.setattr(ft, "due", lambda e, now: True)
    monkeypatch.setattr(ft, "tidied", lambda e: None)
    monkeypatch.setattr(kw, "_refusal", _refusal_without_usage(kw._refusal))
    monkeypatch.setattr(gc, "kept_root", lambda: str(tmp_path / "kept-work"))
    kw._cache["at"] = 0.0
    return {"repo": repo, "wt": wt, "entry": entry, "tmp": tmp_path}


def _refusal_without_usage(real):
    """The real refusal, with who-uses-what (a process scan) standing in as
    one that found nothing running (no check at all refuses)."""

    def inner(e, srv=None):
        from backend.web.core import worktree_gc_driver as d

        saved = d.build_usage
        d.build_usage = lambda *a, **k: type(
            "U",
            (),
            {
                "in_use": {},
                "procs": staticmethod(lambda path: ""),
                "live_titles": set(),
                "folders": {},
            },
        )()
        try:
            return real(e, srv)
        finally:
            d.build_usage = saved

    return inner


def test_a_clean_closed_folder_is_not_listed(world):
    assert kw.scan(fresh=True) == []


def test_uncommitted_and_untracked_work_is_listed_once(world):
    (world["wt"] / "a.txt").write_text("changed\n")
    (world["wt"] / "shots").mkdir()
    (world["wt"] / "shots" / "one.png").write_bytes(b"x")
    rows = kw.scan(fresh=True)
    assert len(rows) == 1
    r = rows[0]
    assert r["title"] == "nl-work" and r["changed"] == 1 and r["untracked"] == 1
    assert r["branch"] == "agent/nl-work"


def test_save_commits_everything_to_its_own_branch_never_pushed(world):
    (world["wt"] / "a.txt").write_text("changed\n")
    (world["wt"] / "new.txt").write_text("new\n")
    before = git(world["repo"], "rev-parse", "agent/nl-work")
    out = kw.save("rc1")
    assert out["ok"], out
    assert git(world["repo"], "rev-parse", "agent/nl-work") == out["commit"] != before
    assert git(world["wt"], "status", "--porcelain") == ""
    assert kw.scan(fresh=True) == []


def _late_reads_nothing(monkeypatch, world):
    """The entry in the Recently closed store (the tidy reads it there),
    and the fixture's "never tidied" stand-in kept from reading as
    "reopened meanwhile" by the last look."""
    monkeypatch.setattr(ft, "_current", lambda entry, srv=None: entry)
    monkeypatch.setattr(ft, "_late", lambda *a, **k: "")


def test_throw_away_needs_a_yes_and_moves_it_whole(world, monkeypatch):
    """1.0 (after judge 8): Throw away moves the folder whole into the
    holding folder; Put back brings every byte back; only Empty deletes."""
    from backend.web.core import holding

    _late_reads_nothing(monkeypatch, world)
    (world["wt"] / "a.txt").write_text("changed\n")
    (world["wt"] / "new.txt").write_text("new\n")
    assert not kw.discard("rc1", confirm=False)["ok"]
    assert (world["wt"] / "new.txt").exists()
    out = kw.discard("rc1", confirm=True)
    assert out["ok"] and out["held"], out
    assert not world["wt"].exists()
    holding.put_back(holding.find(str(world["wt"]))["id"])
    assert (world["wt"] / "new.txt").read_text() == "new\n"
    assert (world["wt"] / "a.txt").read_text() == "changed\n"


def test_nothing_thrown_away_when_the_move_fails(world, monkeypatch):
    from backend.web.core import removals

    _late_reads_nothing(monkeypatch, world)
    (world["wt"] / "new.txt").write_text("new\n")
    monkeypatch.setattr(removals, "move", lambda src, dst, why: "disk full")
    out = kw.discard("rc1", confirm=True)
    assert (
        not out["ok"]
        and not out["held"]
        and "it stays" in (out.get("error") or out.get("why") or "")
    ), out
    assert (world["wt"] / "new.txt").read_text() == "new\n"


def test_a_folder_mindflock_didnt_make_is_left_alone(world, monkeypatch, tmp_path):
    elsewhere = tmp_path / "mine"
    elsewhere.mkdir()
    monkeypatch.setattr(ft, "folder_of", lambda e: str(elsewhere))
    assert kw.scan(fresh=True) == []
    assert not kw.save("rc1")["ok"]
    assert not kw.discard("rc1", confirm=True)["ok"]


def test_a_symlinked_folder_is_left_alone(world, monkeypatch):
    link = world["wt"].parent / "link"
    os.symlink(world["wt"], link)
    monkeypatch.setattr(ft, "folder_of", lambda e: str(link))
    (world["wt"] / "new.txt").write_text("new\n")
    assert kw.scan(fresh=True) == []
    assert not kw.discard("rc1", confirm=True)["ok"]
    assert (world["wt"] / "new.txt").exists()


def test_a_folder_another_session_uses_is_refused(world, monkeypatch):
    (world["wt"] / "new.txt").write_text("new\n")
    monkeypatch.setattr(
        kw, "_refusal", lambda e, srv=None: "It is in use: session other."
    )
    assert "in use" in kw.save("rc1")["error"]
    assert (world["wt"] / "new.txt").exists()


# --------------------------------------------------------------------------- #
# Every folder the tidy kept is offered, with its one reason and its size
# --------------------------------------------------------------------------- #
def test_a_folder_kept_for_ignored_files_is_listed_with_its_reason_and_size(
    world, monkeypatch
):
    from backend.web.core import finished_tidy_driver as ftd

    key = gc.norm(str(world["wt"]))
    monkeypatch.setitem(
        ftd._why_said, key, "it holds 1 file git ignores that exist nowhere else (.env)"
    )
    monkeypatch.setitem(ftd._kept_bytes, key, 4096)
    rows = kw.scan(fresh=True)
    assert len(rows) == 1
    r = rows[0]
    assert r["why"] == "It holds 1 file git ignores that exist nowhere else (.env)"
    assert r["bytes"] == 4096 and r["changed"] == 0 and "ignored" not in r


def test_a_folder_kept_only_while_in_use_is_not_offered(world, monkeypatch):
    from backend.web.core import finished_tidy_driver as ftd

    key = gc.norm(str(world["wt"]))
    monkeypatch.setitem(
        ftd._why_said, key, ft.K_IN_USE % "process 7 (vim) is running in it"
    )
    assert kw.scan(fresh=True) == []


def test_put_away_is_the_persons_door_through_the_tidy(world, monkeypatch):
    seen = {}

    def tidy(e, usage, srv=None, drop_ignored=False, *, person=False):
        seen.update(person=person, drop=drop_ignored)
        return {"ok": True, "path": str(world["wt"]), "bytes": 123}

    monkeypatch.setattr(ft, "tidy", tidy)
    monkeypatch.setattr(kw, "_find", lambda i, srv=None: world["entry"])
    r = kw.put_away("rc1")
    assert r == {"ok": True, "folder": str(world["wt"]), "bytes": 123}
    assert seen == {"person": True, "drop": False}
    monkeypatch.setattr(
        ft, "tidy", lambda *a, **k: {"ok": False, "why": "git kept it: x"}
    )
    assert kw.put_away("rc1") == {"ok": False, "error": "It was kept: git kept it: x."}


def test_a_kept_copy_a_reopen_could_not_put_back_is_listed_until_the_person_deletes_it(
    world, monkeypatch
):
    """Judge 4's fault 3: a kept copy is the only copy once a Reopen
    couldn't put it back. Nothing removes it by itself; Tidy up lists it
    (never while a tidied folder still takes it back), and only Delete, with
    the person's yes, takes it away."""
    copy = world["tmp"] / "kept-work" / ft.KEPT_SUBDIR / "abc123"
    (copy / "ignored").mkdir(parents=True)
    (copy / "ignored" / ".env.local").write_text("API_KEY=mine\n")
    monkeypatch.setattr(ft, "tidied", lambda e: {"kept": str(copy)})
    assert [r for r in kw.scan(fresh=True) if r.get("copy")] == []
    monkeypatch.setattr(ft, "tidied", lambda e: None)
    rows = [r for r in kw.scan(fresh=True) if r.get("copy")]
    assert len(rows) == 1 and rows[0]["files"] == [".env.local"], rows
    assert ".env.local" in rows[0]["why"]
    assert not kw.discard(rows[0]["id"], confirm=False)["ok"]
    assert copy.is_dir()
    assert kw.discard(rows[0]["id"], confirm=True)["ok"]
    assert not copy.exists()
