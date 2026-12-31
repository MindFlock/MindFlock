"""Pictures in the top box: the code survives the router, the agent that
gets it gets a path that exists where it runs, the file outlives what still
waits on it, and ✕ takes it back (core.route_codes, core.paste_paths,
core.hub_holds, core.session_create)."""

from __future__ import annotations

import asyncio
import time
import urllib.parse

import pytest
from starlette.requests import Request

from backend.web.core import (
    hub,
    hub_holds,
    paste_paths,
    prompt_queue,
    remote,
    route_codes,
)
from backend.web.core import session_create
from backend.web.routes import dispatch as rt
from tests.unit.test_dispatch import ROWS
from tests.unit.test_hub import PNG, client, world  # noqa: F401
from tests.unit.test_paste_paths import (
    MINI,
    SHOT,
    _items,
    _send,
    _there,
    _title,
    box,
)  # noqa: F401

H = {paste_paths.PERSON_HEADER: "1"}


def _piece(quote, text=None, to=None):
    return {"quote": quote, "text": text if text is not None else quote, "to": to}


def _add(name=SHOT, data=PNG) -> dict:
    r = client.post("/api/hub/items?name=" + urllib.parse.quote(name), content=data)
    assert r.status_code == 201, r.text
    return r.json()


# --------------------------------------------------------------------------- #
# the router: codes sit out the split and go back where they stood
# --------------------------------------------------------------------------- #
def test_codes_are_taken_out_with_one_space():
    assert (
        route_codes.take_out("fix the header file:k7m2 please")[0]
        == "fix the header please"
    )
    assert route_codes.take_out("file:k7m2 fix it")[0] == "fix it"
    assert route_codes.take_out("no code: file:line here")[1] == []  # not a code
    clean, codes = route_codes.take_out("look at file@mac-mini:k7m2")
    assert clean == "look at" and codes[0].raw == "file@mac-mini:k7m2"


def test_one_thought_keeps_its_codes_where_they_were_typed():
    clean, codes = route_codes.take_out("fix the header file:k7m2.")
    [p] = route_codes.put_back(clean, codes, [_piece("fix the header.")])
    assert p["text"] == p["quote"] == "fix the header file:k7m2."
    # The router took the addressing words off: still at its place.
    clean, codes = route_codes.take_out("tell api: look at file:abcd now")
    [p] = route_codes.put_back(clean, codes, [_piece(clean, "look at now")])
    assert p["text"] == "look at file:abcd now"
    # Reworded past finding: at the end, never lost.
    [p] = route_codes.put_back(clean, codes, [_piece("something else")])
    assert p["text"] == "something else file:abcd"


def test_several_thoughts_the_code_goes_with_its_own():
    clean, codes = route_codes.take_out(
        "fix the header file:k7m2. Also update the docs."
    )
    a, b = route_codes.put_back(
        clean, codes, [_piece("fix the header."), _piece("Also update the docs.")]
    )
    assert (
        a["text"] == "fix the header file:k7m2."
        and b["text"] == "Also update the docs."
    )
    # Right after a thought on its line: with that one.
    clean, codes = route_codes.take_out(
        "fix the header. file:k7m2 Also update the docs."
    )
    a, b = route_codes.put_back(
        clean, codes, [_piece("fix the header."), _piece("Also update the docs.")]
    )
    assert "file:k7m2" in a["text"] and "file:k7m2" not in b["text"]


def test_a_code_on_a_line_of_its_own_goes_with_all_of_them():
    clean, codes = route_codes.take_out(
        "fix the header.\nfile:k7m2\nAlso update the docs."
    )
    a, b = route_codes.put_back(
        clean, codes, [_piece("fix the header."), _piece("Also update the docs.")]
    )
    assert a["text"].endswith("file:k7m2") and b["text"].endswith("file:k7m2")


def test_a_schedule_and_a_reminder_keep_it():
    clean, codes = route_codes.take_out("every friday check file:abcd")
    [p] = route_codes.put_back(
        clean,
        codes,
        [
            _piece(
                "every friday check", "check", {"kind": "schedule", "prompt": "check"}
            )
        ],
    )
    assert p["to"]["prompt"] == "check file:abcd"
    clean, codes = route_codes.take_out("remind me to call the bank file:abcd")
    [p] = route_codes.put_back(
        clean,
        codes,
        [_piece(clean, clean, {"kind": "remind", "text": "call the bank"})],
    )
    assert p["to"]["text"] == "call the bank file:abcd"


def test_only_pictures_are_held_and_asked_about():
    [p] = route_codes.split_keeping(
        "file:abcd file:efgh", lambda t: pytest.fail("no split")
    )
    assert p["to"] is None and p["why"] == route_codes.ALONE_WHY
    assert p["text"] == "file:abcd file:efgh"
    a, b = route_codes.given_keeping(
        ["fix it file:abcd", "file:efgh"], lambda ls: [_piece(x) for x in ls]
    )
    assert a["text"] == "fix it file:abcd"
    assert b["to"] is None and b["why"] == route_codes.ALONE_WHY


def test_a_code_never_changes_where_the_words_go(monkeypatch):
    monkeypatch.setattr(
        rt, "_guess", lambda t: {"kind": "general", "path": "", "name": "General"}
    )
    words = {"model": "words"}
    for text in (
        "api-auth: the reset email link is broken",
        "rewrite the getting started guide",
    ):
        [plain] = rt._split(text, ROWS, [], words)
        [coded] = rt._split(text + " file:k7m2", ROWS, [], words)
        assert coded["to"] == plain["to"], text
        assert coded["text"] == plain["text"] + " file:k7m2"
    # A code alone: asked, not guessed.
    [p] = rt._split("file:k7m2", ROWS, [], words)
    assert p["to"] is None and p["why"] == route_codes.ALONE_WHY
    # The person's own split keeps each line's code on its line.
    a, b = rt._split_given(
        ["api-auth: fix the link file:k7m2", "file:abcd"], ROWS, words
    )
    assert a["text"].endswith("file:k7m2") and a["to"]["title"] == "api-auth"
    assert b["to"] is None


def test_a_tickets_session_gets_the_picture_on_its_queue(monkeypatch):
    queued, routes = [], []

    async def start(place, request, **route):
        # route: Start right's plan and extra_prompt (dispatch._start_ticket)
        routes.append(route)
        return 200, {"title": "sc-12"}

    async def queue(title, text):
        queued.append((title, text))
        return 200, {"queued": True}

    monkeypatch.setattr(rt, "_start_ticket", start)
    monkeypatch.setattr(rt, "_queue_to", queue)
    monkeypatch.setattr(rt, "_ours", lambda res: (None, ""))
    piece = {
        "text": "start SC-12 file:k7m2",
        "to": {"kind": "ticket", "source": "sc", "id": "12"},
    }
    state, _f = asyncio.run(rt._land(piece, None))
    assert state == "sent" and queued == [("sc-12", "file:k7m2")]
    # Once, on the queue: not also in the words the session starts with.
    assert routes and not any("file:k7m2" in str(r) for r in routes)


# --------------------------------------------------------------------------- #
# a path that exists where the agent runs
# --------------------------------------------------------------------------- #
def test_a_code_for_a_session_on_another_computer_is_carried_there(box):
    item = _add()
    r = _send(MINI + "::fix-login", "look at file:%s please" % item["id"])
    assert r.status_code == 200, r.text
    assert box.carried == [(MINI, SHOT, PNG)]
    ((_key, _path, body),) = box.sent
    assert _there(1, SHOT) in body["text"] and item["path"] not in body["text"]
    assert body["text"].startswith(
        "look at file:%s (MindFlock shared file" % item["id"]
    )
    assert (
        r.json()["paste_note"]
        == "%s is in Shared files; the agent on mac-mini gets it" % SHOT
    )
    assert [i["id"] for i in _items()] == [item["id"]]  # its code used, no copy


def test_a_code_queued_for_another_computer_is_carried_as_it_is_queued(box):
    item = _add()
    r = client.post(
        "/api/instances/%s/queue" % _title(MINI + "::fix-login"),
        json={"text": "after this, file:%s" % item["id"]},
        headers=H,
    )
    assert r.status_code == 200, r.text
    assert box.carried and _there(1, SHOT) in box.sent[-1][2]["text"]


def test_without_the_person_a_code_for_another_computer_goes_as_typed(box):
    item = _add()
    r = _send(MINI + "::fix-login", "file:%s" % item["id"], headers={})
    assert r.status_code == 200
    assert box.carried == [] and box.sent[-1][2]["text"] == "file:%s" % item["id"]


def _person_request(person=True) -> Request:
    headers = [(paste_paths.PERSON_HEADER.lower().encode(), b"1")] if person else []
    return Request(
        {
            "type": "http",
            "method": "POST",
            "path": "/api/dispatch",
            "query_string": b"",
            "headers": headers,
            "client": ("testclient", 50000),
        }
    )


def test_a_moved_sessions_queue_on_another_computer_gets_the_file(box, monkeypatch):
    item = _add()
    posted = []

    async def post_json(dev, path, body, **kw):
        posted.append((dev["key"], path, body))
        return 200, {"queued": True}

    monkeypatch.setattr(remote, "post_json", post_json)
    status, body = asyncio.run(
        rt._send_away(MINI + "::fix-login", "file:%s" % item["id"], _person_request())
    )
    assert status == 200 and box.carried == [(MINI, SHOT, PNG)]
    assert _there(1, SHOT) in posted[0][2]["text"]
    assert "the agent on mac-mini gets it" in body["paste_note"]
    # An agent's (no person header): as typed, nothing read.
    status, _b = asyncio.run(
        rt._send_away(
            MINI + "::fix-login", "file:%s" % item["id"], _person_request(False)
        )
    )
    assert posted[-1][2]["text"] == "file:%s" % item["id"] and len(box.carried) == 1


def test_a_new_sessions_first_prompt_gets_the_path_here(world):
    item = _add()
    out = session_create._first_prompt_codes("fix the header file:%s" % item["id"])
    assert out.startswith("fix the header file:%s (MindFlock shared file" % item["id"])
    assert item["path"] in out
    assert session_create._first_prompt_codes("plain words") == "plain words"
    assert (
        session_create._first_prompt_codes("file:zzzz") == "file:zzzz"
    )  # unknown: as typed


# --------------------------------------------------------------------------- #
# what still waits keeps its file; ✕ takes it back
# --------------------------------------------------------------------------- #
def test_ids_in_codes_and_expanded_paths():
    assert hub_holds.ids_in("look at file:k7m2 and /h/.mindflock/hub/abcd/x.png") == {
        "k7m2",
        "abcd",
    }
    assert hub_holds.ids_in("file@mac-mini:k7m2") == set()  # another computer's id


def test_a_queued_picture_never_expires_while_it_waits(world, monkeypatch):
    item = _add()
    prompt_queue.enqueue("alpha", "look at file:%s" % item["id"], person=True)
    later = time.time() + 400 * 86400
    assert item["id"] not in hub.prune(now=later)["expired"]
    assert any(i["id"] == item["id"] for i in _items())
    prompt_queue.clear("alpha")
    assert item["id"] in hub.prune(now=later)["expired"]


def test_ideas_reminders_and_schedules_hold_it(world, monkeypatch):
    for src, text in (
        ("_ideas", "eventually file:%s"),
        ("_reminders", '{"text": "call file:%s"}'),
        ("_schedules", "every friday file:%s"),
    ):
        item = _add(name=src + ".png")
        monkeypatch.setattr(hub_holds, "SOURCES", [lambda t=text % item["id"]: [t]])
        assert hub_holds.in_use(item["id"])
        assert item["id"] not in hub.prune(now=time.time() + 400 * 86400)["expired"]


def test_a_store_that_cant_be_read_holds_nothing(world, monkeypatch):
    def broken():
        raise OSError("gone")

    monkeypatch.setattr(hub_holds, "SOURCES", [broken])
    assert hub_holds.held_ids() == set()


def test_the_chips_x_takes_it_back_unless_something_uses_it(world):
    item = _add()
    prompt_queue.enqueue("alpha", "file:%s" % item["id"], person=True)
    r = client.delete("/api/hub/items/%s?unless_used=1" % item["id"])
    assert r.status_code == 200 and r.json()["kept"] is True
    assert any(i["id"] == item["id"] for i in _items())
    prompt_queue.clear("alpha")
    r = client.delete("/api/hub/items/%s?unless_used=1" % item["id"])
    assert r.status_code == 200 and not r.json().get("kept")
    assert not any(i["id"] == item["id"] for i in _items())
    # Taken back, it can come back (the code typed again: restore).
    assert client.post("/api/hub/items/%s/restore" % item["id"]).status_code == 200
