"""A line naming a session is never held because that session counted
twice (the owner's laptop check: "More than one session is called …" a
minute after the start, with one session and one choice). Each shape that
can list one session twice on one computer is one place; a tie whose rows
are all one place goes there. All names are invented."""

from __future__ import annotations

import time

from backend.web.core import prompt_router as P

NOW = time.time()
LINE = "scratch-notes: add the January entry"


def live(title, **kw):
    row = {
        "title": title,
        "lineage_id": "lin-" + title.replace("::", "-"),
        "activity": "idle",
        "status": "ready",
        "repo": "acme-app",
        "path": "/work/" + title,
        "created_at": NOW - 20,
    }
    row.update(kw)
    return row


def closed(title, live_titles, **kw):
    entry = {
        "title": title,
        "closed_at_s": NOW - 600,
        "folder": "/work/" + title,
        "data": {"path": "/work/" + title},
    }
    entry.update(kw)
    return P.closed_rows([entry], now=NOW, live=live_titles, exists=lambda p: True)


def sent_to(rows):
    """Where the line goes: the split piece's session, or None if held."""
    to = P.split(LINE, rows)[0].get("to")
    return (
        to.get("title")
        if isinstance(to, dict) and to.get("kind") == "session"
        else None
    )


def test_a_starting_row_beside_its_live_row_is_one_place():
    for starting in (
        live("scratch-notes", status="loading", pending=True),
        # A starting row that lost its pending mark is still the same name.
        live("scratch-notes", status="loading", started=False),
    ):
        rows = [starting, live("scratch-notes")]
        assert len(P.candidates(rows)) == 1
        got = P.addressed(LINE, rows)
        assert got["row"] is not None and got["row"]["status"] == "ready"
        assert sent_to(rows) == "scratch-notes"


def test_a_recently_closed_entry_under_the_live_name_is_no_second_place():
    # The check makes its scratch session under the same name each run.
    for old in ("scratch-notes", "Scratch-Notes"):
        rows = [live("scratch-notes")] + closed(old, ["scratch-notes"])
        assert [r["title"] for r in P.candidates(rows)] == ["scratch-notes"], old
        assert P.addressed(LINE, rows)["row"]["title"] == "scratch-notes"
        assert sent_to(rows) == "scratch-notes", old


def test_a_closed_row_of_the_name_is_kept_when_nothing_live_has_it():
    rows = [live("release-notes")] + closed("scratch-notes", ["release-notes"])
    got = P.addressed(LINE, rows)
    assert got["row"]["title"] == "scratch-notes" and got["row"].get("closed")


def test_another_computers_echo_of_this_session_is_this_one():
    # A row another computer lists for the session this one runs (the same
    # lineage: an older peer, a move's copy not marked arriving).
    rows = [
        live("scratch-notes"),
        live(
            "mini::scratch-notes",
            device="mini",
            device_label="mini",
            display_title="scratch-notes",
            lineage_id="lin-scratch-notes",
        ),
    ]
    assert [r["title"] for r in P.candidates(rows)] == ["scratch-notes"]
    assert sent_to(rows) == "scratch-notes"


def test_a_moved_session_is_still_the_copy_there():
    # Closed here because it moved: the live one there keeps its lineage and
    # stays a place (the closed row is not live, so it never hides it).
    rows = closed("scratch-notes", []) + [
        live(
            "mini::scratch-notes",
            device="mini",
            device_label="mini",
            display_title="scratch-notes",
            lineage_id="lin-scratch-notes",
        )
    ]
    titles = [r["title"] for r in P.candidates(rows)]
    assert "mini::scratch-notes" in titles


def test_two_sessions_of_one_name_on_two_computers_are_still_asked():
    rows = [
        live("scratch-notes"),
        live(
            "mini::scratch-notes",
            device="mini",
            device_label="mini",
            display_title="scratch-notes",
            lineage_id="lin-other",
        ),
    ]
    assert len(P.candidates(rows)) == 2
    assert sent_to(rows) is None


def test_two_different_sessions_the_name_fits_are_still_asked():
    rows = [live("scratch-notes-api"), live("scratch-notes-web")]
    got = P.addressed(LINE, rows)
    assert got["row"] is None and len(got["cands"]) == 2
    assert P._one_place(got["cands"]) is None


def test_a_tie_of_one_place_is_sent_there():
    same = [live("scratch-notes", status="loading"), live("scratch-notes")]
    assert P._one_place(same)["status"] == "ready"
    assert P._one_place([live("a"), live("b")]) is None
    assert P._one_place([]) is None
