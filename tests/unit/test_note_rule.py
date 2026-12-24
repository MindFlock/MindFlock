"""The note rule (SPEC §6.3, OD-5; ticket T-032).

A person's No that sends work back to an agent needs a note, and the server
refuses one without (HTTP 400 ``note_required``, with a line a person can
read); MindFlock's own questions (switch account, move a session, bring it
back, leave a failed scheduled run) are two one-click answers.
"""

from __future__ import annotations

import pytest

from backend.web.core import decisions as D

from tests.unit.test_decisions import NOW, _seven

AGENT_BOUND = ("permission", "question", "review", "failed_stop", "approval")
OWN = ("scheduled_failure", "agent_closed")


def test_every_agent_bound_no_needs_a_note_and_mindflocks_own_never():
    by = {c["kind"]: c for c in _seven()}
    for kind in AGENT_BOUND:
        no = by[kind]["no"]
        assert no["note_required"] is True, kind
        # A No that opens the note form ends in "…" (SPEC §6.2).
        assert no["label"].endswith("…"), (kind, no["label"])
    for kind in OWN:
        assert by[kind]["no"]["note_required"] is False, kind
        assert not by[kind]["no"]["label"].endswith("…"), kind


@pytest.mark.parametrize("kind", sorted(D.OWN_ASKS))
def test_an_own_ask_is_one_click_whatever_its_builder_said(kind):
    ctx = D._Ctx({}, {}, {}, "friendly", NOW)
    card = D._card(
        ctx,
        kind,
        "k",
        "",
        NOW - 60,
        "Personal is out until 3:40 pm",
        "blocked",
        yes=D._yes("Continue on Work", "4 sessions continue"),
        no=D._no("Wait for Personal (3:40 pm)", "They wait", note=True),
        acts={"no": [D._post("/api/accounts/wait")]},
    )
    assert card["no"]["note_required"] is False
    assert card["no"]["label"] == "Wait for Personal (3:40 pm)"


def test_the_refusal_says_who_reads_the_note_and_what_comes_of_it():
    by = {c["kind"]: c for c in _seven()}
    assert D.note_refusal(by["review"]) == (
        "Say why: csv-export reads your note and fixes it"
    )
    assert D.note_refusal(by["permission"]) == (
        "Say why not: api-auth reads your note and carries on without it"
    )
    assert D.note_refusal(by["failed_stop"]) == (
        "Say why you stop the route here: docs-refresh reads your note"
    )
    # An approval's "Not needed…" closes a to-do: nobody fixes anything.
    line = D.note_refusal(by["approval"])
    assert line == "Say why it isn't needed: your note is kept with the to-do it closes"
    assert "fixes" not in line
    # A card about no session still reads as a sentence.
    assert D.note_refusal({"kind": "stop", "session": None}) == (
        "Say why: the agent reads your note and fixes it"
    )


# --------------------------------------------------------------------------- #
# POST /api/decisions/{id}/no
# --------------------------------------------------------------------------- #
@pytest.fixture
def client(monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from fastapi.testclient import TestClient

    from backend.web import server

    return TestClient(server.app)


@pytest.fixture
def cards(monkeypatch):
    out = _seven()
    ctx = D._Ctx({}, {}, {}, "friendly", NOW)
    out.append(
        D._card(
            ctx,
            "account",
            "personal-out",
            "",
            NOW - 30,
            "Personal hit its limit; 4 sessions wait",
            "blocked",
            yes=D._yes("Continue on Work", "4 sessions continue"),
            no=D._no("Wait for Personal (3:40 pm)", "They wait and carry on"),
            acts={"no": [D._post("/api/accounts/wait")]},
        )
    )
    monkeypatch.setattr(D, "decisions", lambda session="": out)
    monkeypatch.setattr(D, "button_words", lambda: "friendly")
    monkeypatch.setattr(D, "poke", lambda: None)
    return out


@pytest.fixture
def calls(monkeypatch):
    from backend.web.routes import decisions as R

    seen = []

    async def fake(request, method, path, body):
        seen.append((method, path, body))
        return 200, {"ok": True}

    monkeypatch.setattr(R, "_call", fake)
    return seen


@pytest.mark.parametrize("kind", AGENT_BOUND)
def test_a_no_without_a_note_is_400_with_a_readable_line(client, cards, calls, kind):
    card = next(c for c in cards if c["kind"] == kind)
    for body in ({}, {"note": ""}, {"note": "   \n "}, {"note": None}):
        r = client.post("/api/decisions/%s/no" % card["id"], json=body)
        assert r.status_code == 400, (kind, body, r.text)
        out = r.json()
        assert out["code"] == "note_required"
        assert out["error"] == D.note_refusal(card)
        assert out["error"].startswith("Say why")
    assert calls == []


def test_the_note_goes_along_once_written(client, cards, calls):
    card = next(c for c in cards if c["kind"] == "failed_stop")
    r = client.post(
        "/api/decisions/%s/no" % card["id"], json={"note": "I don't like it, try again"}
    )
    assert r.status_code == 200, r.text
    assert any("I don't like it, try again" in str(b) for _, _, b in calls)


def test_wait_for_personal_goes_in_one_click(client, cards, calls):
    card = next(c for c in cards if c["kind"] == "account")
    r = client.post("/api/decisions/%s/no" % card["id"])
    assert r.status_code == 200, r.text
    assert calls == [("POST", "/api/accounts/wait", {})]


def test_the_list_says_which_no_needs_a_note(client, cards):
    out = client.get("/api/decisions").json()["cards"]
    need = {c["kind"]: c["no"]["note_required"] for c in out if c.get("no")}
    assert need["account"] is False and need["scheduled_failure"] is False
    assert need["review"] is True and need["permission"] is True
