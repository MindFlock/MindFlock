"""``mindflock leftovers``: Left over's Put away from a terminal, over the
server's routes (a stand-in server here), read as a new person reads it:
80 columns, nothing said deleted or freed that only moved."""

from __future__ import annotations

import io
import textwrap

import pytest

from backend import cli, cli_leftovers, client

#: The pinned clock (the fixture sets cli_leftovers._clock to it): an age
#: is never read off the real clock, which under xdist or on a slow CI part
#: runs minutes after the module was collected ("just now" read "1 min ago"
#: on Linux part 4).
NOW = 1_798_800_000.0


def _item(hid, title, bytes_=300 * 1024, age=7200, **kw):
    """One held record, ``age`` seconds before NOW."""
    it = {
        "id": hid,
        "title": title,
        "path": "/home/sam/.mindflock/worktrees/acme/%s_18f5d6ae8bf5" % title,
        "bytes": bytes_,
        "at": NOW - age,
        "why": "Its session was deleted",
        "commits": "Its commits stay in the acme-api repository",
        "trash": True,
        "trash_words": "",
    }
    it.update(kw)
    return it


HELD = {
    "items": [
        _item("20270101-101500_a1_3f9a1c", "release-notes"),
        _item(
            "20270101-101400_b2_94cc1d",
            "search-index",
            bytes_=2 * 1024**3,
            age=3 * 86400,
        ),
        _item(
            "20270101-101300_c3_5016f9",
            "a-very-long-folder-name-that-goes-on-and-on-past-any-room-it-has",
            age=30,
        ),
    ],
    "count": 3,
    "bytes": 2 * 1024**3 + 600 * 1024,
}


class _Server:
    def __init__(self, held=HELD, empty=None, put_back=None):
        self.held, self.posts = held, []
        self.empty = empty or (
            lambda body: {
                "emptied": [{"id": i, "bytes": 1024} for i in body["ids"]],
                "kept": {},
                "bytes": 1024 * len(body["ids"]),
            }
        )
        self.put_back = put_back or (
            lambda body: {
                "back": [
                    {"id": i, "path": "/elsewhere/" + i, "note": ""}
                    for i in body["ids"]
                ],
                "kept": {},
            }
        )

    def get(self, base, path, timeout=None):
        assert path == "/api/leftovers"
        return {"held": self.held}

    def post(self, base, path, body, timeout=None):
        self.posts.append((path, body))
        if path == "/api/leftovers/empty":
            return self.empty(body)
        if path == "/api/leftovers/put-back":
            return self.put_back(body)
        if path == "/api/leftovers/forget":
            return {"forgot": list(body["ids"]), "kept": {}}
        raise AssertionError(path)


@pytest.fixture
def server(monkeypatch):
    s = _Server()
    monkeypatch.setattr(cli_leftovers, "_clock", lambda: NOW)
    monkeypatch.setattr(client, "discover", lambda host, port: "http://stand-in")
    monkeypatch.setattr(client, "get", s.get)
    monkeypatch.setattr(client, "post", s.post)
    return s


def _run(args, capsys, tty=False, answer=""):
    import sys

    sys.stdin = io.StringIO(answer)
    sys.stdin.isatty = lambda: tty  # type: ignore[method-assign]
    try:
        code = cli.main(["leftovers", *args])
    finally:
        sys.stdin = sys.__stdin__
    out = capsys.readouterr()
    return code, out.out, out.err


def test_the_list_fits_80_columns_and_says_nothing_was_deleted(server, capsys):
    code, out, _err = _run([], capsys)
    assert code == 0 and not server.posts
    assert max(len(ln) for ln in out.splitlines()) <= 80, out
    assert out.startswith("Put away: 3 folders, 2.0 GB.")
    assert "  3f9a1c  release-notes" in out and "300.0 KB  2 hours ago" in out
    assert "2.0 GB  3 days ago" in out and "just now" in out
    assert "a-very-long-folder-name" in out and "…" in out  # cut, not wrapped
    assert (
        "Its session was deleted. Its commits stay in the acme-api repository." in out
    )
    assert "MindFlock deleted none of them." in out
    assert "moved to the Trash and you empty the Trash" in out.replace("\n", " ")
    assert (
        "mindflock leftovers put-back ID" in out
        and "mindflock leftovers trash ID" in out
    )
    assert "freed" not in out and "removed" not in out
    # "list" is the same; --json is the route's own answer.
    assert _run(["list"], capsys)[1] == out
    assert '"release-notes"' in _run(["list", "--json"], capsys)[1]


def test_an_empty_list_says_what_would_be_there(server, capsys):
    server.held = {"items": [], "count": 0, "bytes": 0}
    code, out, _ = _run([], capsys)
    assert code == 0 and out.strip() == textwrap.fill(
        cli_leftovers.K_NONE, cli_leftovers.WIDTH
    )


def test_a_folder_is_named_by_its_id_its_short_id_or_its_one_name():
    items = HELD["items"]
    assert cli_leftovers.pick(items, "3f9a1c")[0]["title"] == "release-notes"
    assert (
        cli_leftovers.pick(items, "20270101-101400_b2_94cc1d")[0]["title"]
        == "search-index"
    )
    assert cli_leftovers.pick(items, "search-index")[0]["id"].endswith("94cc1d")
    twice = items + [_item("20270101-100000_d4_aaaaaa", "search-index")]
    h, why = cli_leftovers.pick(twice, "search-index")
    assert (
        h is None
        and why == "2 folders are named search-index: use the ID the list shows"
    )
    assert cli_leftovers.pick(items, "nope")[1].startswith(
        "nothing put away matches nope"
    )


def test_put_back_says_where_each_folder_is(server, capsys):
    code, out, err = _run(["put-back", "3f9a1c", "search-index"], capsys)
    assert code == 0 and not err
    path, body = server.posts[0]
    assert path == "/api/leftovers/put-back"
    assert body == {"ids": ["20270101-101500_a1_3f9a1c", "20270101-101400_b2_94cc1d"]}
    assert "release-notes is back in /elsewhere/20270101-101500_a1_3f9a1c." in out


def test_put_back_that_stays_says_why_and_fails(server, capsys):
    server.put_back = lambda body: {
        "back": [],
        "kept": {body["ids"][0]: "something is at its path now"},
    }
    code, out, err = _run(["put-back", "3f9a1c"], capsys)
    assert (
        code == 1
        and "release-notes stays put away: something is at its path now." in err
    )


def test_an_unknown_id_moves_nothing(server, capsys):
    code, _out, err = _run(["put-back", "3f9a1c", "nope"], capsys)
    assert code == 1 and not server.posts and "nothing put away matches nope" in err


def test_trash_asks_first_and_never_without_a_terminal(server, capsys):
    code, out, _ = _run(["trash", "3f9a1c"], capsys, tty=False)
    assert code == 1 and not server.posts
    assert "release-notes  (300.0 KB)" in out
    assert "it leaves your disk when you empty the Trash" in out
    assert "Nothing moved. (No terminal to ask: add --yes.)" in out
    code, out, _ = _run(["trash", "3f9a1c"], capsys, tty=True, answer="n\n")
    assert code == 1 and not server.posts and "Nothing moved." in out


def test_trash_with_a_yes_moves_it_and_says_where_the_space_comes_back(server, capsys):
    code, out, _ = _run(["trash", "3f9a1c"], capsys, tty=True, answer="y\n")
    assert code == 0
    path, body = server.posts[0]
    assert path == "/api/leftovers/empty"
    assert body == {
        "ids": ["20270101-101500_a1_3f9a1c"],
        "seen": {"20270101-101500_a1_3f9a1c": 0},
    }
    assert (
        "Moved release-notes to the Trash (1.0 KB). It leaves your disk when you empty the Trash."
        in out
    )
    code, out, _ = _run(["trash", "3f9a1c", "94cc1d", "--yes"], capsys)
    assert code == 0 and "Moved 2 folders to the Trash (2.0 KB)." in out
    assert "anyway" not in server.posts[-1][1]


def test_trash_while_a_program_works_in_it_moves_nothing(server, capsys):
    def busy(body):
        if body.get("anyway"):
            return {
                "emptied": [{"id": body["ids"][0], "bytes": 5}],
                "kept": {},
                "bytes": 5,
            }
        raise client.ApiError(
            409, "in use", payload={"error": "in use", "others": ["vim"], "in_use": {}}
        )

    server.empty = busy
    code, _out, err = _run(["trash", "3f9a1c", "--yes"], capsys)
    assert (
        code == 1
        and "Nothing moved: vim is working in it. Close it, or add --anyway." in err
    )
    code, out, _ = _run(["trash", "3f9a1c", "--yes", "--anyway"], capsys)
    assert (
        code == 0
        and server.posts[-1][1]["anyway"] is True
        and "Moved release-notes" in out
    )


def test_a_folder_with_no_trash_on_its_disk_says_so(server, capsys):
    server.held = {
        "items": [
            _item(
                "20270101-101500_a1_3f9a1c",
                "w",
                trash=False,
                trash_words="There is no Trash on the same disk as this folder (/mnt/x), so MindFlock can't move it there. It is at /mnt/x/held/w: remove it yourself when you are sure",
            )
        ],
        "count": 1,
        "bytes": 1,
    }
    code, _out, err = _run(["trash", "w", "--yes"], capsys)
    assert (
        code == 1
        and not server.posts
        and "w: There is no Trash on the same disk" in err
    )


def test_the_help_says_nothing_is_deleted(capsys):
    with pytest.raises(SystemExit):
        cli.main(["leftovers", "--help"])
    out = capsys.readouterr().out.replace("\n", " ")
    assert "MindFlock deletes nothing" in " ".join(out.split())
    assert "put-back" in out and "trash" in out and "list" in out


@pytest.mark.parametrize(
    "secs, said",
    [
        (0, "just now"),
        (59, "just now"),
        (60, "1 min ago"),
        (3599, "59 min ago"),
        (3600, "1 hour ago"),
        (7199, "1 hour ago"),
        (86399, "23 hours ago"),
        (86400, "1 day ago"),
        (2 * 86400 - 1, "1 day ago"),
        (3 * 86400, "3 days ago"),
        (-5, "just now"),  # the server's clock a little ahead of this one
    ],
)
def test_the_age_rounds_down_at_every_boundary(secs, said):
    """Whole units, rounded down: never "1 day ago" before a full day, and
    only the difference counts (no timezone, no calendar day)."""
    assert cli_leftovers.ago(NOW - secs, NOW) == said


@pytest.mark.parametrize("ts", [None, 0, "", "soon", float("nan")])
def test_an_unreadable_time_is_a_dash(ts):
    assert cli_leftovers.ago(ts, NOW) == "-"


def test_one_clock_reading_for_the_whole_list(monkeypatch):
    """Every row's age comes from the same reading, so two rows can't
    straddle a boundary while the list is drawn."""
    reads = []

    def clock():
        reads.append(1)
        return NOW + len(reads)  # moves on every read: a 2nd read gives 60 s

    monkeypatch.setattr(cli_leftovers, "_clock", clock)
    held = {
        "items": [_item("a_1", "one", age=58), _item("b_2", "two", age=58)],
        "bytes": 2,
    }
    out = cli_leftovers.render(held)
    assert len(reads) == 1 and out.count("just now") == 2, out


LOST = {
    "id": "20270101-101000_d4_ac322d",
    "name": "csv-export_18f6c2f1aae04c28",
    "title": "csv-export",
    "path": "/home/sam/.mindflock/worktrees/acme/csv-export_18f6c2f1aae04c28",
    "words": "csv-export_18f6c2f1aae04c28: no longer where MindFlock put it in "
    "the Trash (emptied, moved or can't be read)",
    "repo": "/home/sam/src/acme-api",
}


def test_a_folder_no_longer_in_the_trash_is_listed_as_the_app_lists_it(server, capsys):
    # The app's "No longer in the Trash" group: the terminal said "Nothing is
    # put away" while git still kept the folder's note locked.
    server.held = {"items": [], "count": 0, "bytes": 0, "lost": [LOST]}
    code, out, _ = _run([], capsys)
    assert code == 0 and cli_leftovers.K_NONE[:20] not in out
    assert out.startswith("No longer in the Trash: 1.")
    assert "  ac322d  csv-export" in out
    assert (
        "No longer where MindFlock put it in the Trash (emptied, moved or can't be "
        "read). Its commits stay in the acme-api repository."
    ) in " ".join(out.split())
    assert "mindflock leftovers forget ID" in out
    assert "put-back ID" not in out  # nothing put away to put back
    assert max(len(ln) for ln in out.splitlines()) <= 80, out
    # Beside folders put away: both groups, each with its own commands.
    server.held = dict(HELD, lost=[LOST])
    code, out, _ = _run([], capsys)
    assert out.startswith("Put away: 3 folders")
    assert "No longer in the Trash: 1." in out
    assert "put-back ID" in out and "forget ID" in out


def test_forget_asks_first_and_sends_the_name_the_row_showed(server, capsys):
    server.held = {"items": [], "count": 0, "bytes": 0, "lost": [LOST]}
    code, out, _ = _run(["forget", "ac322d"], capsys, tty=False)
    assert code == 1 and not server.posts
    assert "stops being a git checkout" in " ".join(out.split())
    assert "Nothing forgotten. (No terminal to ask: add --yes.)" in out
    code, out, _ = _run(["forget", "csv-export"], capsys, tty=True, answer="y\n")
    assert code == 0
    assert server.posts == [
        (
            "/api/leftovers/forget",
            {"ids": [LOST["id"]], "seen": {LOST["id"]: LOST["name"]}},
        )
    ]
    assert "Forgot csv-export. Its commits stay in the acme-api repository." in out
    # A folder put away is not forgotten by its ID: forget is for the lost.
    server.posts.clear()
    code, _out, err = _run(["forget", "3f9a1c", "--yes"], capsys)
    assert code == 1 and not server.posts and "nothing put away matches" in err


def _back(body, reopen):
    return {
        "back": [
            {
                "id": body["ids"][0],
                "path": "/home/sam/.mindflock/worktrees/acme/release-notes_18f5",
                "shown": "~/.mindflock/worktrees/acme/release-notes_18f5",
                "note": "On its branch acme/release-notes again.",
                "title": "release-notes",
                "start": True,
                "reopen": reopen,
            }
        ],
        "kept": {},
    }


def test_put_back_names_reopen_while_its_row_is_in_recently_closed(server, capsys):
    """The lead's cleanup story, T2-1: a deleted session's row stays in
    Recently closed, and Reopen (its agent resumes) is the next step."""
    row = {"id": "release-notes-17", "title": "release notes"}
    server.put_back = lambda body: _back(body, row)
    code, out, _err = _run(["put-back", "3f9a1c"], capsys)
    assert code == 0
    assert (
        "release-notes is back in ~/.mindflock/worktrees/acme/release-notes_18f5. "
        "On its branch acme/release-notes again."
    ) in out
    assert "To carry on with its agent: mindflock reopen 'release notes'" in out
    assert "--in-place" not in out and "stays deleted" not in out


def test_put_back_names_a_new_session_there_when_its_row_is_gone(server, capsys):
    server.put_back = lambda body: _back(body, None)
    code, out, _err = _run(["put-back", "3f9a1c"], capsys)
    assert code == 0
    assert (
        "Its session is no longer in Recently closed. To carry on there: "
        "mindflock new --in-place -t release-notes "
        "~/.mindflock/worktrees/acme/release-notes_18f5"
    ) in out
    assert "mindflock reopen" not in out
