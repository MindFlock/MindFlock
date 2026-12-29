"""The words in a tile's agent input box (core.tile_draft, routes/tile_draft).

* :func:`box_text` reads the typed words off real ``capture-pane -e``
  screens (tests/fixtures/claude_input_box): typed text, not the dim
  placeholder or a grey suggestion, not a paste's placeholder; where the
  last typed character ends (the cursor check of a take).
* :func:`read` asks the provider first: a CLI that can't read its box gets
  no capture and no words.
* :func:`take` erases only the exact words, on one row, the cursor right
  after them, with no dialog on screen, and says why when it leaves them.
* The routes: 404 for an unknown session, 403 for a guest link, the words
  as read, take's answer.
"""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from backend.web.core import tile_draft

FIX = Path(__file__).resolve().parent.parent / "fixtures" / "claude_input_box"
_RULE = "\x1b[38;5;245m" + "─" * 40 + "\x1b[39m"


def _screen(name: str) -> str:
    return (FIX / name).read_text(encoding="utf-8")


def _box(line: str, *more: str) -> str:
    return "\n".join(["● Done.", "", _RULE, line, *more, _RULE, "  ? for shortcuts"])


# --------------------------------------------------------------------------- #
# box_text
# --------------------------------------------------------------------------- #


def test_reads_the_typed_words_off_a_real_screen():
    box = tile_draft.box_text(_screen("typed.ans"))
    assert box["text"] == "hello world draft"
    assert box["rows"] == 1
    assert box["end_col"] == len("❯ hello world draft")


def test_wrapped_words_are_read_whole_and_not_one_row():
    box = tile_draft.box_text(_screen("typed_wrapped.ans"))
    assert box["text"].startswith("hello world draft and a very long")
    assert box["text"].endswith("onto a second row of the input")
    assert box["rows"] == 2
    assert box["end_col"] == -1


@pytest.mark.parametrize(
    "name", ["placeholder.ans", "suggestion.ans", "empty.ans", "empty_gray_glyph.ans"]
)
def test_nothing_typed_is_no_words(name):
    assert tile_draft.box_text(_screen(name)) is None


@pytest.mark.parametrize(
    "line",
    [
        "\x1b[39m❯\xa0\x1b[38;5;240mswitch test two: say MANGO\x1b[39m",
        "\x1b[39m❯\xa0\x1b[2mwrite the fruit quiz\x1b[0m",
        "\x1b[39m❯\xa0[Pasted text #1 +39 lines]",
        "\x1b[39m❯\xa0look at [Image #1]",
        "no prompt glyph here",
    ],
)
def test_suggestions_pastes_and_odd_boxes_are_no_words(line):
    assert tile_draft.box_text(_box(line)) is None


def test_no_box_is_no_words():
    assert tile_draft.box_text("just some output\nand more") is None
    assert tile_draft.box_text("") is None


def test_a_wide_character_counts_two_cells():
    box = tile_draft.box_text(_box("\x1b[39m❯\xa0修正 the header"))
    assert box["text"] == "修正 the header"
    assert box["end_col"] == len("❯ ") + 4 + len(" the header")


def test_a_box_closed_by_one_rule_reads_to_the_end():
    screen = "\n".join(["older", _RULE, "> \x1b[39mrun the tests"])
    assert tile_draft.box_text(screen)["text"] == "run the tests"


# --------------------------------------------------------------------------- #
# read / take, with a fake terminal
# --------------------------------------------------------------------------- #


class _Term:
    """A terminal whose box holds `text` (cursor after it); BSpace erases."""

    def __init__(self, text: str, cursor_back: int = 0):
        self.text = text
        self.back = cursor_back
        self.captures = 0
        self.erased = None

    def screen(self) -> str:
        if not self.text:
            return _box("\x1b[39m❯\xa0\x1b[2mTry it\x1b[0m")
        return _box("\x1b[39m❯\xa0" + self.text)

    def capture(self, _name):
        self.captures += 1
        return self.screen()

    def cursor(self, _name):
        return (len("❯ ") + len(self.text) - self.back, 3)

    def erase(self, _name, n):
        self.erased = n
        self.text = self.text[: max(0, len(self.text) - n)]
        return True


class _Provider:
    def __init__(self, reads=True, holds=None):
        self._reads = reads
        self._holds = holds

    def reads_input_box(self):
        return self._reads

    def input_draft(self, screen):
        return tile_draft.box_text(screen) is not None

    def input_holds(self, _plain, _text):
        return self._holds


@pytest.fixture
def fake(monkeypatch):
    state = SimpleNamespace(provider=_Provider(), dialog=False, name="mf_x")
    monkeypatch.setattr(tile_draft, "_resolve", lambda inst: state.provider)
    monkeypatch.setattr(tile_draft, "_name", lambda title: state.name)
    srv = SimpleNamespace(
        _dialog_or_limit_on_screen=lambda inst, name: state.dialog,
        _note_human_input=lambda title: None,
    )
    monkeypatch.setattr(tile_draft, "_server", lambda: srv)
    return state


def test_read_gives_the_words(fake):
    term = _Term("fix the csv header in export")
    assert (
        tile_draft.read("a", object(), capture=term.capture)
        == "fix the csv header in export"
    )


def test_read_never_captures_a_box_the_cli_cannot_read(fake):
    fake.provider = _Provider(reads=False)
    term = _Term("fix it")
    assert tile_draft.read("a", object(), capture=term.capture) is None
    assert term.captures == 0


def test_read_asleep_or_stopped_is_nothing(fake):
    fake.name = None
    term = _Term("fix it")
    assert tile_draft.read("a", object(), capture=term.capture) is None
    assert term.captures == 0


def test_read_trusts_the_provider_when_it_disagrees(fake):
    fake.provider = _Provider(holds=False)
    assert tile_draft.read("a", object(), capture=_Term("fix it").capture) is None


def _take(term, text):
    return tile_draft.take(
        "a", object(), text, capture=term.capture, cursor=term.cursor, erase=term.erase
    )


def test_take_erases_exactly_the_words(fake):
    term = _Term("fix the csv header in export")
    assert _take(term, "fix the csv header in export") == (True, "")
    assert term.erased == len("fix the csv header in export")
    assert term.text == ""


def test_take_leaves_changed_words(fake):
    term = _Term("fix the csv header in export now")
    taken, why = _take(term, "fix the csv header in export")
    assert not taken and "changed" in why
    assert term.erased is None


def test_take_leaves_words_when_the_cursor_moved(fake):
    term = _Term("fix the csv header", cursor_back=3)
    taken, why = _take(term, "fix the csv header")
    assert not taken and "cursor" in why
    assert term.erased is None


def test_take_never_types_into_a_question(fake):
    fake.dialog = True
    term = _Term("fix it please")
    taken, why = _take(term, "fix it please")
    assert not taken and "question" in why
    assert term.erased is None


def test_take_leaves_words_on_two_rows(fake):
    term = _Term("")
    screen = _screen("typed_wrapped.ans")
    text = tile_draft.box_text(screen)["text"]
    taken, why = tile_draft.take(
        "a",
        object(),
        text,
        capture=lambda _n: screen,
        cursor=lambda _n: (10, 10),
        erase=term.erase,
    )
    assert not taken and "more than one line" in why
    assert term.erased is None


def test_take_says_when_part_is_left(fake):
    term = _Term("fix the csv header")

    def half(_name, n):
        term.text = term.text[: len(term.text) // 2]
        return True

    taken, why = tile_draft.take(
        "a",
        object(),
        "fix the csv header",
        capture=term.capture,
        cursor=term.cursor,
        erase=half,
    )
    assert not taken and "still in its box" in why


def test_take_from_a_box_it_cannot_read(fake):
    fake.provider = _Provider(reads=False)
    taken, why = _take(_Term("fix it"), "fix it")
    assert not taken and why


# --------------------------------------------------------------------------- #
# routes
# --------------------------------------------------------------------------- #


@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from fastapi.testclient import TestClient

    from backend.web import server

    return TestClient(server.app), server


def test_box_route_unknown_session_is_404(client):
    c, _server = client
    assert c.get("/api/instances/no-such-session-xyz/box").status_code == 404
    r = c.post("/api/instances/no-such-session-xyz/box/take", json={"text": "x"})
    assert r.status_code == 404


def test_box_routes_answer(client, monkeypatch):
    c, server = client
    inst = SimpleNamespace(Title="acme-api", Program="claude")
    monkeypatch.setattr(server, "_inst_or_404", lambda title: (inst, None))
    monkeypatch.setattr(tile_draft, "read", lambda title, i: "fix the header")
    monkeypatch.setattr(
        tile_draft,
        "take",
        lambda title, i, text: (False, "the cursor isn't at the end of them"),
    )
    monkeypatch.setattr(tile_draft, "put", lambda title, text: True)
    r = c.get("/api/instances/acme-api/box")
    assert r.status_code == 200 and r.json() == {"text": "fix the header"}
    assert r.headers.get("cache-control") == "no-store"
    r = c.post("/api/instances/acme-api/box/take", json={"text": "fix the header"})
    assert r.json() == {"taken": False, "why": "the cursor isn't at the end of them"}
    assert c.post("/api/instances/acme-api/box/take", json={}).status_code == 400
    assert c.post("/api/instances/acme-api/box/put", json={"text": "x"}).json() == {
        "put": True
    }


def test_undo_takes_it_out_of_the_queue_and_puts_it_back(client, monkeypatch):
    c, server = client
    from backend.web.routes import router as router_routes

    inst = SimpleNamespace(Title="acme-api", Program="claude")
    monkeypatch.setattr(server, "_inst_or_404", lambda title: (inst, None))
    removed = []
    monkeypatch.setattr(
        router_routes,
        "_queued_items",
        lambda t: [{"id": "q1", "text": "fix  the header"}],
    )
    monkeypatch.setattr(
        router_routes, "_unqueue_item", lambda t, i: removed.append((t, i))
    )
    put = []
    monkeypatch.setattr(
        tile_draft, "put", lambda title, text: put.append((title, text)) or True
    )
    r = c.post(
        "/api/instances/acme-api/box/undo",
        json={"text": "fix the header", "sent_to": "billing-export", "sent_at": 1},
    )
    assert r.status_code == 200
    assert r.json()["plan"] == "unqueued"
    assert "never reached it" in r.json()["words"]
    assert removed == [("billing-export", "q1")]
    assert put == [("acme-api", "fix the header")]


def test_undo_after_it_acted_changes_nothing(client, monkeypatch):
    c, server = client
    from backend.web.routes import router as router_routes

    inst = SimpleNamespace(Title="acme-api", Program="claude")
    monkeypatch.setattr(server, "_inst_or_404", lambda title: (inst, None))
    monkeypatch.setattr(router_routes, "_queued_items", lambda t: [])
    monkeypatch.setattr(
        router_routes,
        "_session_rows",
        lambda req: [
            {"title": "billing-export", "activity": "idle", "activity_since": 50}
        ],
    )
    put = []
    monkeypatch.setattr(tile_draft, "put", lambda title, text: put.append(text) or True)
    r = c.post(
        "/api/instances/acme-api/box/undo",
        json={"text": "fix the header", "sent_to": "billing-export", "sent_at": 10},
    )
    assert r.status_code == 409 and r.json()["acted"] is True
    assert put == []
