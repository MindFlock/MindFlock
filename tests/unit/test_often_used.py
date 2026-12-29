"""Recently closed's "Often used" row: :mod:`backend.web.core.often_used` and
``GET /api/often-used``.

Pinned: the score fades with age (a project used this week beats one used a
lot a month ago; nothing past the window counts); a session an agent started
adds nothing; a worktree counts for its main checkout; a folder that is not
there, a General/MindFlock/temp folder, are left out; names are told apart;
the route is the owner's (a guest is refused, as for /api/repos/suggest),
answers from a cache, and a folder that does not answer in time is left out
without holding the answer.
"""

from __future__ import annotations

import os
import threading
import time

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import guests, often_used as ou

DAY = 86400.0
NOW = 1_800_000_000.0


def _here(paths):
    """A probe that finds every folder, each its own main checkout."""
    return {p: p for p in paths}


# --------------------------------------------------------------------------- #
# the score
# --------------------------------------------------------------------------- #
def test_fade_halves_each_half_life_and_ends_at_the_window():
    assert ou.fade(0) == 1.0
    assert ou.fade(ou.HALF_LIFE_DAYS * DAY) == pytest.approx(0.5)
    assert ou.fade(2 * ou.HALF_LIFE_DAYS * DAY) == pytest.approx(0.25)
    assert ou.fade((ou.WINDOW_DAYS + 1) * DAY) == 0.0
    assert ou.fade(-5 * DAY) == 1.0  # a clock ahead counts as now


def test_this_weeks_project_beats_an_old_busy_one():
    old = [("/w/old", NOW - 30 * DAY - i * 3600, 1.0) for i in range(8)]
    new = [("/w/new", NOW - 1 * DAY - i * 3600, 1.0) for i in range(3)]
    rows = ou.rank(old + new, NOW, probe=_here)
    assert [r["path"] for r in rows] == ["/w/new", "/w/old"]
    # How often still counts when the ages are alike.
    a = [("/w/a", NOW - DAY, 1.0)] * 4
    b = [("/w/b", NOW - DAY, 1.0)]
    assert [r["path"] for r in ou.rank(a + b, NOW, probe=_here)] == ["/w/a", "/w/b"]


def test_nothing_past_the_window_counts():
    ev = [("/w/ancient", NOW - (ou.WINDOW_DAYS + 2) * DAY, 1.0)]
    assert ou.rank(ev, NOW, probe=_here) == []


def test_an_agents_workers_do_not_push_their_project_up():
    live = [
        {"title": "lead", "path": "/w/mine", "created": NOW - DAY, "updated": NOW - DAY}
    ]
    live += [
        {
            "title": f"w{i}",
            "path": "/w/theirs",
            "created": NOW - 60,
            "updated": NOW - 60,
            "spawned": True,
        }
        for i in range(12)
    ]
    closed = [
        {
            "title": "w-old",
            "closed_at": NOW - 60,
            "data": {"path": "/w/theirs", "created_at": NOW - 90, "spawned": True},
        },
        {
            "title": "x",
            "closed_at": NOW - 2 * DAY,
            "data": {"path": "/w/other", "created_at": NOW - 2 * DAY},
        },
    ]
    # A created record of a worker, and of a session already counted, add nothing.
    created = [
        {"title": "w3", "repo": "/w/theirs", "ts": NOW - 60},
        {"title": "lead", "repo": "/w/mine", "ts": NOW - DAY},
        {"title": "forgotten", "repo": "/w/third", "ts": NOW - 3 * DAY},
    ]
    events = ou.gather_events(live, closed, created)
    paths = {p for p, _ts, _w in events}
    assert "/w/theirs" not in paths
    assert sum(1 for p, _t, _w in events if p == "/w/mine") == 2  # start + work
    assert "/w/third" in paths
    rows = ou.rank(events, NOW, probe=_here)
    assert [r["path"] for r in rows] == ["/w/mine", "/w/other", "/w/third"]


def test_a_closed_sessions_project_is_its_path_not_its_worktree():
    closed = [
        {
            "title": "t",
            "folder": "/home/me/.mindflock/worktrees/t",
            "closed_at": "2027-01-15T10:00:00+00:00",
            "data": {"path": "/w/api", "created_at": "2027-01-15T09:00:00Z"},
        }
    ]
    events = ou.gather_events([], closed)
    assert {p for p, _t, _w in events} == {"/w/api"}
    # An entry with no ``path``: its worktree's repo_path, never the copy.
    bare = [
        {
            "title": "u",
            "folder": "/m/worktrees/u",
            "closed_at": NOW - 60,
            "data": {"worktree": {"repo_path": "/w/site"}},
        }
    ]
    assert {p for p, _t, _w in ou.gather_events([], bare)} == {"/w/site"}
    assert all(ts > 0 for _p, ts, _w in events)


def test_a_worktree_counts_for_its_main_checkout():
    assert ou.main_checkout("/w/wt", "gitdir: /w/api/.git/worktrees/wt\n") == "/w/api"
    assert ou.main_checkout("/w/api/sub", "gitdir: ../.git/worktrees/sub") == "/w/api"
    assert ou.main_checkout("/w/api", None) == "/w/api"
    # A submodule's .git file is not a worktree: the folder stays itself.
    assert ou.main_checkout("/w/api/lib", "gitdir: ../.git/modules/lib") == "/w/api/lib"
    ev = [
        ("/w/api", NOW - DAY, 1.0),
        ("/w/wt", NOW - DAY, 1.0),
        ("/w/b", NOW - DAY, 1.5),
    ]
    rows = ou.rank(
        ev, NOW, probe=lambda ps: {p: ("/w/api" if p == "/w/wt" else p) for p in ps}
    )
    assert [(r["path"], r["score"]) for r in rows][0] == (
        "/w/api",
        pytest.approx(2.0 * ou.fade(DAY), abs=1e-3),
    )
    assert [r["path"] for r in rows] == ["/w/api", "/w/b"]
    assert rows[0]["also"] == ["/w/wt"] and rows[1]["also"] == []


def test_the_real_look_finds_the_main_checkout_of_a_worktree(tmp_path):
    main = tmp_path / "api"
    (main / ".git" / "worktrees" / "wt").mkdir(parents=True)
    wt = tmp_path / "copies" / "wt"
    wt.mkdir(parents=True)
    (wt / ".git").write_text("gitdir: %s\n" % (main / ".git" / "worktrees" / "wt"))
    got = ou.probe_paths([str(wt), str(main), str(tmp_path / "gone")])
    assert got[str(wt)] == os.path.realpath(main)
    assert got[str(main)] == os.path.realpath(main)
    assert got[str(tmp_path / "gone")] is None


def test_a_missing_folder_is_left_out():
    ev = [("/w/here", NOW - DAY, 1.0), ("/w/gone", NOW - 60, 5.0)]
    rows = ou.rank(
        ev, NOW, probe=lambda ps: {p: (p if p == "/w/here" else None) for p in ps}
    )
    assert [r["path"] for r in rows] == ["/w/here"]


def test_mindflock_general_inbox_and_temp_folders_are_never_projects():
    home = os.path.expanduser("~")
    cfg = os.path.join(home, ".mindflock")
    ev = [
        (os.path.join(cfg, "general", "ask-1"), NOW, 9.0),
        (os.path.join(cfg, "inbox", "laptop", "x1"), NOW, 9.0),
        (os.path.join(cfg, "workspaces", "_base_api"), NOW, 9.0),
        ("/tmp/scratch", NOW, 9.0),
        (home, NOW, 9.0),
        ("/w/real", NOW - DAY, 1.0),
    ]
    rows = ou.rank(ev, NOW, probe=_here, config_dir=cfg, temp_dirs=["/tmp"])
    assert [r["path"] for r in rows] == ["/w/real"]
    # A home folder that itself sits in a temp folder (a sandbox): what is
    # under it is the person's, not temp.
    sand = "/tmp/sandbox/home"
    rows = ou.rank(
        [
            (sand + "/code/api", NOW, 1.0),
            ("/tmp/other", NOW, 1.0),
            (sand + "/.mindflock/general/x", NOW, 1.0),
        ],
        NOW,
        probe=_here,
        config_dir=sand + "/.mindflock",
        temp_dirs=["/tmp"],
        home=sand,
    )
    assert [r["path"] for r in rows] == [sand + "/code/api"]
    # The home folder reached through a link (/var → /private/var): one
    # project, under home both ways, shown in the ~ form.
    rows = ou.rank(
        [("/var/h/code/api", NOW, 1.0), ("/private/var/h/code/api", NOW, 1.0)],
        NOW,
        probe=lambda ps: {p: "/private/var/h/code/api" for p in ps},
        temp_dirs=["/var", "/private/var"],
        home="/var/h",
        homes=["/private/var/h"],
    )
    assert [(r["path"], r["short"], r["score"]) for r in rows] == [
        ("/private/var/h/code/api", "~/code/api", 2.0)
    ]
    # And after the look: a folder that resolves into one is left out too.
    rows = ou.rank(
        [("/w/link", NOW, 1.0)],
        NOW,
        probe=lambda ps: {p: "/tmp/x" for p in ps},
        temp_dirs=["/tmp"],
    )
    assert rows == []


def test_two_projects_with_one_name_are_told_apart_and_paths_are_short():
    home = "/home/me"
    ev = [
        ("/home/me/code/acme/api", NOW, 2.0),
        ("/home/me/rig/api", NOW, 1.0),
        ("/srv/web", NOW, 0.5),
    ]
    rows = ou.rank(ev, NOW, probe=_here, home=home)
    assert [(r["name"], r["short"]) for r in rows] == [
        ("acme/api", "~/code/acme/api"),
        ("rig/api", "~/rig/api"),
        ("web", "/srv/web"),
    ]


def test_the_last_folder_breaks_a_tie_and_the_list_is_capped():
    ev = [(f"/w/p{i}", NOW - DAY, 1.0) for i in range(20)]
    rows = ou.rank(ev, NOW, probe=_here, last_path="/w/p7")
    assert rows[0]["path"] == "/w/p7"
    assert len(rows) == ou.LIMIT


# --------------------------------------------------------------------------- #
# the route
# --------------------------------------------------------------------------- #
@pytest.fixture
def stores(tmp_path, monkeypatch):
    """Live sessions, the closed store and the created records, from lists;
    real folders under tmp_path."""
    ou.clear_cache()
    a = tmp_path / "code" / "acme-api"
    b = tmp_path / "code" / "site"
    for d in (a, b):
        (d / ".git").mkdir(parents=True)
    now = time.time()
    live: list = []
    closed = [
        {
            "title": "one",
            "closed_at": now - 3600,
            "data": {"path": str(a), "created_at": now - 7200},
        },
        {
            "title": "two",
            "closed_at": now - DAY,
            "data": {"path": str(b), "created_at": now - DAY},
        },
    ]
    monkeypatch.setattr(ou, "_live_rows", lambda: live)
    monkeypatch.setattr(ou, "_closed_rows", lambda: closed)
    monkeypatch.setattr(ou, "_created_rows", lambda: [])
    monkeypatch.setattr(ou, "_last_path", lambda: "")
    monkeypatch.setattr(ou, "_temp_dirs", lambda: [])
    monkeypatch.setattr(ou, "_config_dir", lambda: str(tmp_path / "mfhome"))
    yield {"a": str(a), "b": str(b), "closed": closed, "now": now}
    ou.clear_cache()


def test_the_route_answers_the_ranked_projects(stores):
    r = TestClient(server.app).get("/api/often-used")
    assert r.status_code == 200
    got = r.json()["projects"]
    assert [p["path"] for p in got] == [
        os.path.realpath(stores["a"]),
        os.path.realpath(stores["b"]),
    ]
    assert [p["name"] for p in got] == ["acme-api", "site"]


def test_the_route_keeps_its_answer_briefly(stores, monkeypatch):
    c = TestClient(server.app)
    first = c.get("/api/often-used").json()["projects"]
    stores["closed"].clear()
    assert c.get("/api/often-used").json()["projects"] == first
    ou.clear_cache()
    assert c.get("/api/often-used").json()["projects"] == []


def test_a_drive_that_does_not_answer_is_left_out_in_time(stores, monkeypatch):
    """A folder whose look hangs (a drive not mounted): the answer comes
    within the deadline without it, and the next one does not start another
    stuck look."""
    release = threading.Event()
    started: list = []
    real_look = ou._look
    slow = os.path.realpath(stores["b"])

    def look(p):
        if os.path.realpath(p) == slow:
            started.append(p)
            release.wait(10)
            return None
        return real_look(p)

    monkeypatch.setattr(ou, "_look", look)
    monkeypatch.setattr(ou, "PROBE_DEADLINE_S", 0.3)
    try:
        t0 = time.monotonic()
        got = TestClient(server.app).get("/api/often-used").json()["projects"]
        took = time.monotonic() - t0
        assert [p["path"] for p in got] == [os.path.realpath(stores["a"])]
        assert took < 3.0
        ou.clear_cache()
        TestClient(server.app).get("/api/often-used")
        assert len(started) == 1  # still stuck: not looked at again
    finally:
        release.set()


def test_a_guest_gets_what_it_gets_for_repo_suggestions(stores, monkeypatch):
    monkeypatch.setattr(
        guests,
        "_path",
        lambda: os.path.join(os.path.dirname(stores["a"]), "links.json"),
    )
    monkeypatch.setattr(guests, "_LINKS", None)
    monkeypatch.setenv("MINDFLOCK_AUTH_TOKEN", "owner-token-abc123")
    monkeypatch.delenv("MINDFLOCK_AUTH", raising=False)
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    rec = guests.create("Pat", ["alpha"])
    c = TestClient(server.app)
    c.headers["Authorization"] = "Bearer " + rec["token"]
    suggest = c.get("/api/repos/suggest").status_code
    often = c.get("/api/often-used")
    assert suggest == often.status_code == 403
    owner = TestClient(server.app)
    owner.headers["Authorization"] = "Bearer owner-token-abc123"
    assert owner.get("/api/often-used").json()["projects"]
    monkeypatch.setattr(guests, "_LINKS", None)


def test_the_route_itself_gives_a_guest_nothing(stores, monkeypatch):
    """Should a guest ever get past the gate, the route still gives nothing."""
    monkeypatch.setattr(guests, "scope_guest", lambda _r: {"label": "Pat"})
    assert TestClient(server.app).get("/api/often-used").json() == {"projects": []}
