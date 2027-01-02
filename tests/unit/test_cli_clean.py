"""``mindflock clean`` (backend/cli_clean.py), run in-process with ``--local``
against a throwaway home and repository: the listing is a dry run,
``--collect`` moves the safe set to Left over, ``--remove`` of an item that holds work
asks first and refuses without a terminal, and ``--yes`` saves the work."""

from __future__ import annotations

import json
import os
import subprocess
import time

import pytest

from backend import cli, cli_clean
from backend.web.core import worktree_gc as gc
from backend.web.core import worktree_gc_driver as drv

DAY = 24 * 3600.0


def _git(cwd, *a):
    subprocess.run(["git", "-C", str(cwd), *a], check=True, capture_output=True)


def _old_git(monkeypatch, days=60):
    """Make every commit and reflog entry from here on ``days`` old: the
    collector's clock is the worktree's HEAD reflog, not file mtimes."""
    stamp = "@%d +0000" % int(time.time() - days * DAY)
    monkeypatch.setenv("GIT_COMMITTER_DATE", stamp)
    monkeypatch.setenv("GIT_AUTHOR_DATE", stamp)


@pytest.fixture
def setup(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    gcfg = tmp_path / "gitconfig"
    gcfg.write_text("[user]\n\tname = t\n\temail = t@example.com\n")
    monkeypatch.setenv("MINDFLOCK_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gcfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    monkeypatch.setattr(drv, "_clone_roots", lambda: [])
    drv._report.clear()
    # A removal closes editor windows on the folder (xdotool, by title):
    # never let a test reach the real desktop.
    from backend.web.core import cursor_windows

    monkeypatch.setattr(cursor_windows, "_close_cursor_window", lambda path: None)
    gc._caches.clear()
    _old_git(monkeypatch)
    repo = tmp_path / "repo"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "f").write_text("1")
    _git(repo, "add", "f")
    _git(repo, "commit", "-q", "-m", "c")
    root = home / "worktrees" / "u"
    safe, wip = root / "safe", root / "wip"
    _git(repo, "worktree", "add", "-q", "-b", "u/safe", str(safe))
    _git(repo, "worktree", "add", "-q", "-b", "u/wip", str(wip))
    (wip / "draft.txt").write_text("unsaved idea\n")
    return {"home": home, "safe": safe, "wip": wip}


def test_the_listing_is_a_dry_run(setup, capsys):
    assert cli.main(["clean", "--local"]) == 0
    out = capsys.readouterr().out
    assert "can go" in out and "u/safe" in out
    assert "1 untracked file" in out
    assert "1 can go to Left over" in out and "mindflock clean --collect" in out
    assert setup["safe"].is_dir() and setup["wip"].is_dir()


def test_the_table_says_own_not_frees(setup, capsys):
    """A folder that goes moves to Left over on the same disk: nothing is
    freed until it is moved to the Trash and the Trash is emptied, so the
    column is the space only it takes (OWN), never FREES."""
    assert cli.main(["clean", "--local"]) == 0
    out = capsys.readouterr().out
    head = next(ln for ln in out.splitlines() if ln.startswith("STATE"))
    assert head.split()[:3] == ["STATE", "SIZE", "OWN"] and "FREES" not in out


def test_collect_removes_only_the_safe_set(setup, capsys):
    assert cli.main(["clean", "--local", "--collect"]) == 0
    out = capsys.readouterr().out
    assert "1 put away in Left over" in out and "freed" not in out
    # The summary fits 80 columns (the per-folder lines carry a full path).
    summary = [
        ln
        for ln in out.splitlines()
        if not ln.startswith(("put away ", "kept ", "deleted "))
    ]
    assert summary and max(len(ln) for ln in summary) <= 80, summary
    assert "Nothing is deleted" in out
    assert not setup["safe"].exists() and setup["wip"].is_dir()


def test_remove_of_work_asks_and_refuses_without_a_terminal(setup, capsys, monkeypatch):
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    assert cli.main(["clean", "--local", "--remove", "u/wip"]) == 1
    out = capsys.readouterr().out
    assert "1 untracked file" in out and "Nothing put away." in out
    assert "(No terminal to ask: add --yes.)" in out
    assert setup["wip"].is_dir()


def test_remove_yes_moves_the_work_whole_and_says_where(setup, capsys):
    """1.0 (after judge 8): the folder moves whole to the holding folder,
    its unsaved work with it; no patch is made."""
    from backend.web.core import holding

    assert cli.main(["clean", "--local", "--remove", "u/wip", "--yes"]) == 0
    out = capsys.readouterr().out
    assert not setup["wip"].exists()
    assert "put away %s in Left over" % setup["wip"] in out
    assert "in Left over" in out and "Put back there returns it" in out
    rec = holding.find(str(setup["wip"]))
    # Left over says who moved it: this command, not Disk cleanup.
    assert holding.WHY[rec["kind"]] == "Put away by mindflock clean"
    held = rec["folder"]
    assert any(
        "unsaved idea" in open(os.path.join(d, f), errors="replace").read()
        for d, _s, fs in os.walk(held)
        if ".git" not in d
        for f in fs
    )


def _left(setup, work=True):
    """A folder under the worktrees root whose repository is unknown (no
    .git): its files can't be checked."""
    path = setup["home"] / "worktrees" / "u" / "left_18e2d220aa03c9e5"
    (path / "web" / ".vite").mkdir(parents=True)
    (path / "web" / ".vite" / "dep.js").write_text("cache\n")
    if work:
        (path / "notes.md").write_text("an idea\n")
    return path


def test_the_listing_says_what_cant_be_checked_and_how(setup, capsys):
    _left(setup)
    assert cli.main(["clean", "--local", "--no-fetch"]) == 0
    out = capsys.readouterr().out
    assert "can't check" in out and "no .git" in out
    assert "1 can't be checked" in out and "--even-unchecked" in out


def test_inspect_prints_what_is_inside(setup, capsys):
    path = _left(setup)
    assert (
        cli.main(
            ["clean", "--local", "--no-fetch", "--inspect", "u/left_18e2d220aa03c9e5"]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "2 files" in out and "1 file looks like work" in out
    assert (
        "notes.md" in out
        and "(dependencies/caches)" not in out.split("notes.md")[1][:0]
    )
    assert "web/" in out and path.is_dir()


def test_remove_without_even_unchecked_prints_the_facts_and_keeps_it(setup, capsys):
    path = _left(setup)
    assert (
        cli.main(
            [
                "clean",
                "--local",
                "--no-fetch",
                "--remove",
                "left_18e2d220aa03c9e5",
                "--yes",
            ]
        )
        == 1
    )
    out = capsys.readouterr().out
    assert "notes.md" in out and "--even-unchecked" in out and "Left over" in out
    assert path.is_dir()


def test_even_unchecked_asks_and_refuses_without_a_terminal(setup, capsys, monkeypatch):
    path = _left(setup)
    monkeypatch.setattr("sys.stdin.isatty", lambda: False, raising=False)
    argv = [
        "clean",
        "--local",
        "--no-fetch",
        "--remove",
        "left_18e2d220aa03c9e5",
        "--even-unchecked",
    ]
    assert cli.main(argv) == 1
    assert "Nothing put away." in capsys.readouterr().out and path.is_dir()
    assert cli.main(argv + ["--yes"]) == 0
    out = capsys.readouterr().out
    assert "put away %s in Left over (2 files" % path in out
    assert not path.exists()


def test_a_folder_of_only_caches_goes_without_even_unchecked(setup, capsys):
    path = _left(setup, work=False)
    assert (
        cli.main(
            ["clean", "--local", "--no-fetch", "--remove", "left_18e2d220aa03c9e5"]
        )
        == 0
    )
    out = capsys.readouterr().out
    assert "Nothing in it looks like work" in out and not path.exists()


def test_even_unchecked_needs_remove(setup, capsys):
    assert cli.main(["clean", "--local", "--even-unchecked"]) == 2


def test_mode_and_days_are_set(setup, capsys):
    assert cli.main(["clean", "--local", "--mode", "auto", "--after-days", "30"]) == 0
    assert "cleanup: auto, after 30 days unused" in capsys.readouterr().out
    assert drv.settings() == {"mode": "auto", "after_days": 30}


# ------------------------------------------------------- a listing that talks


def test_the_scan_publishes_the_list_before_the_sizes(setup):
    seen = []

    def on_listed(rep):
        # What the screen (and the CLI) gets while the walks still run.
        seen.append([(i["state"], i["size_bytes"]) for i in rep["items"]])
        assert rep["sizing"] is True
        assert drv.report()["items"] is not None  # GET /api/cleanup has it too

    final = drv.scan(None, fetch=False, on_listed=on_listed)
    assert seen and all(size is None for _, size in seen[0])
    assert final["sizing"] is False
    assert all(i["size_bytes"] for i in final["items"])
    # Next time the sizes come from the cache: nothing left to walk.
    seen.clear()
    again = drv.scan(
        None, fetch=False, on_listed=lambda rep: seen.append(rep["sizing"])
    )
    assert seen == [False] and again["summary"] == final["summary"]


def test_json_stays_clean_while_progress_goes_to_a_terminal(setup, capsys, monkeypatch):
    monkeypatch.setattr("sys.stderr.isatty", lambda: True, raising=False)
    assert cli.main(["clean", "--local", "--json"]) == 0
    cap = capsys.readouterr()
    rep = json.loads(cap.out)  # stdout is the report and nothing else
    assert rep["sizing"] is False and rep["summary"]["bytes"] > 0
    assert all(i["size_bytes"] is not None for i in rep["items"])
    assert "checking…" in cap.err and "measuring sizes…" in cap.err


def test_no_progress_on_a_pipe(setup, capsys):
    assert cli.main(["clean", "--local"]) == 0
    assert capsys.readouterr().err == ""


def test_the_table_comes_first_on_a_terminal_then_the_sizes(setup, capsys, monkeypatch):
    monkeypatch.setattr("sys.stdout.isatty", lambda: True, raising=False)
    assert cli.main(["clean", "--local"]) == 0
    out = capsys.readouterr().out
    table, rest = out.split("Sizes measured since:", 1)
    assert "u/safe" in table and "1 untracked file" in table
    assert "u/safe" in rest and "1 can go to Left over" in rest
    # Warm: one table with its sizes, nothing measured after it.
    assert cli.main(["clean", "--local"]) == 0
    assert "Sizes measured since:" not in capsys.readouterr().out


def test_no_size_lists_at_once_with_what_is_known(setup, capsys):
    assert cli.main(["clean", "--local", "--no-size"]) == 0
    out = capsys.readouterr().out
    assert "1 can go to Left over" in out
    assert "isn't fully measured; without --no-size it is" in out
    assert cli.main(["clean", "--local"]) == 0  # measures (and caches)
    capsys.readouterr()
    assert cli.main(["clean", "--local", "--no-size"]) == 0
    out = capsys.readouterr().out
    assert "isn't fully measured" not in out and " on disk." in out


def test_no_fetch_is_passed_through(setup, monkeypatch, capsys):
    seen = []
    real = drv.scan
    monkeypatch.setattr(
        drv, "scan", lambda *a, **k: seen.append(k.get("fetch")) or real(*a, **k)
    )
    assert cli.main(["clean", "--local", "--no-fetch"]) == 0
    assert cli.main(["clean", "--local"]) == 0
    assert seen == [False, True]


def test_a_stale_base_is_said_under_the_listing(capsys):
    rep = {
        "items": [],
        "summary": {"count": 0, "bytes": 0, "safe_count": 0},
        "bases": [
            {
                "repo": "/r/_base_x",
                "names": ["staging"],
                "status": "failed",
                "error": "Could not read from remote repository.",
                "last_fetched": time.time() - 25 * 3600,
                "stale": True,
            },
            {"repo": "/r/y", "names": ["main"], "status": "fetched", "stale": False},
        ],
    }
    out = cli_clean.render(rep)
    assert (
        "origin/staging of /r/_base_x: last fetched 25 hours ago, couldn't be "
        "refreshed: Could not read from remote repository." in out
    )
    assert "Base branches fetched just now for 1 repository." in out


def test_through_the_server_the_list_comes_before_the_sizes(monkeypatch):
    """`mindflock clean` against a running server: it asks for a fresh scan
    (passing --no-fetch / --no-size on), shows the list on the first report
    that has it while sizes are measured, and returns the finished one."""
    item = {"id": "a", "state": "safe", "size_bytes": None}
    replies = [
        {"scanning": True, "items": None, "progress": {"phase": "check", "done": 1, "total": 2}},
        {"scanning": True, "sizing": True, "items": [item]},
        {"scanning": True, "sizing": True, "items": [item],
         "progress": {"phase": "size", "done": 0, "total": 1}},
        {"scanning": False, "sizing": False, "items": [dict(item, size_bytes=5)]},
    ]  # fmt: skip
    asked = []

    def get(base, path):
        asked.append(path)
        return replies.pop(0)

    monkeypatch.setattr(cli_clean.client, "get", get)
    monkeypatch.setattr(cli_clean.time, "sleep", lambda s: None)
    listed, steps = [], []
    rep = cli_clean._Server("http://x").report(
        fetch=False,
        on_listed=lambda r: listed.append([i["size_bytes"] for i in r["items"]]),
        progress=lambda *a: steps.append(a),
    )
    assert asked[0] == "/api/cleanup?refresh=1&fetch=0"
    assert listed == [[None]]  # once, before the sizes
    assert steps == [("check", 1, 2), ("size", 0, 1)]
    assert rep["items"][0]["size_bytes"] == 5


def test_a_path_is_shown_as_the_person_spells_it(tmp_path, monkeypatch):
    # git lists a worktree by where it really is; the person knows it by the
    # link they go through (/var on macOS is /private/var).
    # tmp_path itself is under /private/var on macOS: spell it plainly too.
    base = type(tmp_path)(cli_clean.plain_path(str(tmp_path)))
    real = base / "real"
    (real / "worktrees" / "u").mkdir(parents=True)
    link = base / "home"
    link.symlink_to(real)
    monkeypatch.setenv("MINDFLOCK_HOME", str(link))
    got = os.path.realpath(real / "worktrees" / "u")
    assert cli_clean.plain_path(got) == str(link / "worktrees" / "u")
    assert cli_clean.plain_path(str(link / "x")) == str(link / "x")
    assert cli_clean.plain_path("/nowhere/else") == "/nowhere/else"
    assert cli_clean.plain_path("") == ""
    # The table names it relative to the worktrees folder, whatever the
    # spelling of either, and --remove finds it by the person's spelling.
    rep = {
        "worktrees_root": str(link / "worktrees"),
        "items": [{"id": "i1", "path": got, "state": "recent", "kept": []}],
    }
    assert cli_clean._name(rep["items"][0], rep["worktrees_root"]) == "u"
    assert cli_clean._find(rep, str(link / "worktrees" / "u"))["id"] == "i1"
    assert cli_clean._find(rep, got)["id"] == "i1"
    # ... and `mindflock leftovers` says the same spelling.
    from backend import cli_leftovers

    assert cli_leftovers.home_short(got).endswith(
        os.path.join("home", "worktrees", "u")
    )


@pytest.mark.parametrize(
    "state,codes,head",
    [
        ("holds_work", ["uncommitted", "recent"], "holds work:"),
        ("not_ours", ["not_ours"], "isn't MindFlock's:"),
        (
            "not_ours",
            ["not_ours", "untracked"],
            "isn't MindFlock's, and it holds work:",
        ),
        ("recent", ["recent"], "doesn't go by itself yet:"),
        ("in_use", ["in_use"], "doesn't go by itself yet:"),
    ],
)
def test_remove_says_which_reason_it_asks(state, codes, head):
    it = {"path": "/w/x", "state": state, "blockers": codes}
    assert cli_clean._refusal_head(it) == "/w/x " + head


def test_the_table_says_the_age_once(monkeypatch):
    now = 1_798_800_000.0
    monkeypatch.setattr(cli_clean.time, "time", lambda: now)
    rep = {
        "settings": {"after_days": 14},
        "items": [
            {
                "id": "i1",
                "path": "/w/x",
                "state": "holds_work",
                "last_used": now - 60,
                "kept": ["1 untracked file", "used just now"],
                "blockers": ["untracked", "recent"],
            }
        ],
    }
    out = cli_clean.render_table(rep)
    assert "today" in out and "used just now" not in out
    assert "1 untracked file; used in the last 14 days" in out


def test_through_the_server_it_says_the_command_asked(monkeypatch):
    # The server can't tell `mindflock clean` from Disk cleanup's buttons
    # unless it is told: both calls say so.
    sent = []
    monkeypatch.setattr(
        cli_clean.client,
        "post",
        lambda base, path, body, timeout=None: sent.append((path, body)) or {},
    )
    be = cli_clean._Server("http://127.0.0.1:1")
    be.collect()
    be.remove("i1", True)
    assert sent == [
        ("/api/cleanup/collect", {"via": "cli"}),
        ("/api/cleanup/remove", {"id": "i1", "confirm": True, "via": "cli"}),
    ]
