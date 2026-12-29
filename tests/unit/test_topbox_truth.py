"""The top box says where a message goes and sends it there (judge 10,
docs/qa/1.0-judge10-newcomer.md N1-N2 and docs/qa/1.0-judge10-daily.md
D3, D9, D11).

The rows are what the scratch app's ``GET /api/instances`` served for the
v1-fleet scenario (``fixtures/v1_fleet_instances.json``, paths shortened):
billing-export waits on a permission to add redis, worker-schema on a
question-tool menu (Postgres / SQLite / Redis). The dialogs are what its
``GET /api/instances/{title}/dialog`` served.
"""

from __future__ import annotations

import asyncio
import json
import os

from starlette.requests import Request

from backend.web.core import prompt_router as pr
from backend.web.core import repo_guess as rg
from backend.web.routes import dispatch as dsp
from backend.web.routes import router as rr

HERE = os.path.dirname(__file__)
WORDS = {"model": "words"}
PROJECTS = [
    {"path": "/scratch/repos/acme-web", "name": "acme-web"},
    {"path": "/scratch/repos/acme-api", "name": "acme-api"},
]
#: GET /api/instances/billing-export/dialog in the scratch app.
BILLING_DIALOG = {
    "kind": "dialog",
    "id": "78158422e230",
    "parsed": True,
    "options": [
        {"label": "Yes", "kind": "yes", "keys": None, "key": "1"},
        {
            "label": "Yes, and don't ask again for this command",
            "kind": "always",
            "keys": None,
            "key": "2",
        },
        {
            "label": "No, and tell Claude what to do differently",
            "kind": "no",
            "keys": None,
            "key": "3",
        },
    ],
}


def _rows():
    with open(os.path.join(HERE, "fixtures", "v1_fleet_instances.json")) as f:
        return json.load(f)


def _general(_t):
    """repo_guess with no clue: General, "no project folder"."""
    return {"kind": "general", "path": "", "name": "General", "why": rg.NOTHING_WHY}


def _one(text, rows=None, **kw):
    kw.setdefault("guess", _general)
    [p] = pr.split(text, rows if rows is not None else _rows(), settings=WORDS, **kw)
    return p


def _given(text, rows=None, **kw):
    kw.setdefault("guess", _general)
    [p] = pr.split_as_given(
        [text], rows if rows is not None else _rows(), settings=WORDS, **kw
    )
    return p


def test_the_rows_are_the_scratch_apps():
    by = {r["title"]: r for r in _rows()}
    assert by["billing-export"]["activity"] == "clarify"
    assert "redis" in by["billing-export"]["asking"]["text"].lower()
    assert by["worker-schema"]["asking"]["select"] is True


# --------------------------------------------------------------------------- #
# D3: a reply goes to the session that asks, never to a new session
# --------------------------------------------------------------------------- #
def test_no_dont_add_redis_answers_billing_exports_permission_with_no():
    for split in (_one, _given):
        p = split("no, don't add redis, use the cache we already have")
        assert p["to"] == {
            "kind": "session",
            "title": "billing-export",
            "deny": True,
            "note": True,
        }
        assert p["why"].startswith("billing-export asked “")
        assert p["why"].endswith("this answers No and tells it why.")


def test_a_no_never_picks_from_a_menu():
    # worker-schema's menu offers Redis: a no to redis is not that pick.
    assert _one("nope, not redis")["to"]["title"] == "billing-export"
    # ... but a no that names another option does pick it.
    assert _one("no use sqlite")["to"] == {
        "kind": "session",
        "title": "worker-schema",
        "answer": True,
        "choice": "SQLite",
    }


def test_a_bare_reply_with_two_sessions_asking_asks_which():
    for text in ("yes", "nope", "no"):
        p = _one(text)
        assert p["to"] is None, text
        assert p["why"] == (
            "worker-schema and billing-export wait on you. Which one is this for?"
        )
        assert [c["title"] for c in p["choices"]] == ["worker-schema", "billing-export"]


def test_a_bare_yes_with_one_session_asking_is_its_answer():
    rows = _rows()
    for r in rows:
        if r["title"] == "billing-export":
            r["activity"] = "idle"
            r["asking"] = None
        if r["title"] == "worker-schema":
            r["asking"] = dict(r["asking"], select=False, kind="question", choices=[])
    p = _one("yes", rows)
    assert p["to"] == {"kind": "session", "title": "worker-schema", "answer": True}


def test_a_yes_to_a_permission_is_never_given_for_you():
    rows = [r for r in _rows() if r["title"] != "worker-schema"]
    p = _one("yes", rows)
    assert p["to"] is None
    assert p["why"] == "billing-export is waiting for your OK; answer it there."


def test_a_reply_naming_nothing_asked_offers_a_new_session_too():
    p = _one("don't forget to update the changelog")
    assert p["to"] is None
    # Asked quickly: at most three sessions, each with its fact, then new.
    kinds = [c["kind"] for c in p["choices"]]
    assert kinds[0] == "session" and kinds[-1] == "new", kinds
    assert 1 <= kinds.count("session") <= 3
    assert all(c.get("why") for c in p["choices"] if c["kind"] == "session")


# --------------------------------------------------------------------------- #
# D3: "later" is an idea, and filler words are never a session's name
# --------------------------------------------------------------------------- #
def test_later_notes_are_kept_as_ideas():
    for text in (
        "later: bump the node version in CI",
        "for later: look into moving CI to arm runners",
        "later, check why the docs build is slow",
        "Later - try the new runner image",
        "save this for later: dark mode for the emails",
        "save it for later",
    ):
        assert _one(text)["to"] == {"kind": "idea"}, text


def test_a_session_named_after_filler_words_pulls_nothing_in():
    rows = _rows() + [
        dict(
            _rows()[2],
            title="later-bump-node-version-ci",
            name="later-bump-node-version-ci",
            asking=None,
            activity="idle",
        ),
        dict(
            _rows()[2],
            title="no-don-t-add-redis-use",
            name="no-don-t-add-redis-use",
            asking=None,
            activity="idle",
        ),
    ]
    assert _one("for later: look into moving CI to arm runners", rows)["to"] == {
        "kind": "idea"
    }
    assert pr.addressed("later: look at the arm runners", rows) is None
    assert pr.addressed("no: keep the cache", rows) is None
    p = _one("no, don't add redis, use the cache we already have", rows)
    assert p["to"]["title"] == "billing-export"
    # Its whole name still names it.
    assert _one("later-bump-node-version-ci: use node 22", rows)["to"]["title"] == (
        "later-bump-node-version-ci"
    )


# --------------------------------------------------------------------------- #
# D3: a repository task with several projects and none named asks which
# --------------------------------------------------------------------------- #
def test_a_repo_task_with_no_project_asks_which_never_general():
    p = _one("fix the typo in the README footer", projects=PROJECTS)
    assert p["to"] is None
    assert p["why"] == pr.WHICH_PROJECT
    assert [(c["kind"], c.get("repo_name")) for c in p["choices"]] == [
        ("new", "acme-web"),
        ("new", "acme-api"),
    ]
    # The person's split, sent as seen, asks the same.
    assert _given("fix the typo in the README footer", projects=PROJECTS)["to"] is None


def test_a_repo_task_in_front_of_a_project_runs_there():
    # The project you are in: the route passes it as the guess, and no list
    # of projects to ask among (dispatch._where).
    here = {"path": "/scratch/repos/acme-api", "name": "acme-api", "kind": "repo"}
    p = _one("fix the typo in the README footer", guess=lambda t: here)
    assert p["to"]["kind"] == "new"
    assert p["to"]["repo_name"] == "acme-api"


def test_update_the_readme_is_work_not_a_vague_reply():
    assert not pr.vague("update the README in")
    assert not pr.vague("fix the typo in the README footer")
    assert pr.vague("fix it")


def test_the_router_asks_which_project_through_the_real_route(monkeypatch):
    monkeypatch.setattr(dsp, "_session_rows", lambda request: _rows())
    monkeypatch.setattr(dsp, "_likely", lambda rows: None)
    monkeypatch.setattr(dsp, "_projects", lambda: list(PROJECTS))
    monkeypatch.setattr(dsp, "_guess", _general)
    monkeypatch.setattr(rr, "_guess", _general)
    req = Request({"type": "http", "headers": [], "state": {}, "app": None})
    resp = asyncio.run(
        dsp.dispatch_preview({"text": "fix the typo in the README footer"}, req)
    )
    [p] = json.loads(resp.body)["pieces"]
    assert p["to"] is None and p["why"] == pr.WHICH_PROJECT


# --------------------------------------------------------------------------- #
# The door: a "no, …" presses the permission's No, then leaves the words
# --------------------------------------------------------------------------- #
class _Resp:
    def __init__(self, body, status=200):
        self.body = json.dumps(body).encode()
        self.status_code = status


def test_answer_no_presses_the_no_and_queues_the_words(monkeypatch):
    pressed, queued = [], []

    class Srv:
        async def instance_dialog(self, title):
            return _Resp(BILLING_DIALOG)

        async def instance_answer(self, title, request, body):
            pressed.append((title, body))
            return _Resp({"ok": True})

    monkeypatch.setattr(rr, "_server", lambda: Srv())
    monkeypatch.setattr(
        rr, "_queue_to", lambda t, x: (queued.append((t, x)), (200, {"id": "q1"}))[1]
    )
    status, body = asyncio.run(rr._answer_no("billing-export", "use the cache", None))
    assert status == 200 and body["queued"] is True
    assert pressed == [
        ("billing-export", {"keys": ["3"], "dialog_id": "78158422e230", "by": "user"})
    ]
    assert queued == [("billing-export", "use the cache")]


def test_answer_no_presses_nothing_on_a_menu(monkeypatch):
    class Srv:
        async def instance_dialog(self, title):
            return _Resp({"kind": "select", "id": "x", "options": []})

        async def instance_answer(self, *a):  # pragma: no cover — must not run
            raise AssertionError("pressed")

    monkeypatch.setattr(rr, "_server", lambda: Srv())
    status, body = asyncio.run(rr._answer_no("worker-schema", "no", None))
    assert status == 409


def test_a_deny_piece_lands_through_answer_no(monkeypatch):
    calls = []

    async def no(title, note, request):
        calls.append((title, note))
        return 200, {"ok": True}

    monkeypatch.setattr(dsp, "_answer_no", no)
    monkeypatch.setattr(dsp, "_is_live", lambda t: True)
    monkeypatch.setattr(dsp, "_record", lambda *a, **k: None)
    piece = _one("no, don't add redis, use the cache we already have")
    state, fields = asyncio.run(dsp._land(piece, None))
    assert state == "sent"
    assert fields["result"]["answered"] == ["billing-export"]
    # The words as the split keeps them (its first letter capitalised).
    assert calls == [
        ("billing-export", "No, don't add redis, use the cache we already have")
    ]


# --------------------------------------------------------------------------- #
# N2: the project a line showed is the project it is sent to
# --------------------------------------------------------------------------- #
def test_a_shown_project_is_kept_on_enter(monkeypatch):
    monkeypatch.setattr(dsp, "_guess", _general)
    web = {
        "kind": "new",
        "repo_path": "/scratch/repos/acme-web",
        "repo_name": "acme-web",
    }
    api = {
        "kind": "new",
        "repo_path": "/scratch/repos/acme-api",
        "repo_name": "acme-api",
    }
    assert not dsp._same_spot(web, api)
    assert dsp._same_spot(web, dict(web, title="x"))
    # Placed afresh in acme-api (the session in front changed), the line
    # said acme-web: acme-web it is.
    fresh = _one(
        "update the README",
        guess=lambda t: {
            "kind": "repo",
            "path": "/scratch/repos/acme-api",
            "name": "acme-api",
        },
    )
    assert fresh["to"]["repo_path"] == "/scratch/repos/acme-api"
    [got], why = dsp._with_places([fresh], [(dict(web, title="t"), False)], _rows())
    assert why == ""
    assert got["to"]["repo_path"] == "/scratch/repos/acme-web"
    assert got["to"]["repo_name"] == "acme-web"


# --------------------------------------------------------------------------- #
# N1: a line shown held is sent held
# --------------------------------------------------------------------------- #
def test_a_line_shown_held_stays_held_whatever_changed():
    lines, places, why = dsp._given_pieces(
        [{"quote": "yes", "held": True}, {"quote": "later: arm runners"}]
    )
    assert why == "" and lines == ["yes", "later: arm runners"]
    assert places == [dsp.HELD, None]
    # Meanwhile only billing-export asks: placed afresh, "yes" would be held
    # anyway; worker-schema asking alone would take it. It stays held.
    rows = _rows()
    for r in rows:
        if r["title"] == "billing-export":
            r["activity"], r["asking"] = "idle", None
        if r["title"] == "worker-schema":
            r["asking"] = dict(r["asking"], select=False, kind="question", choices=[])
    fresh = pr.split_as_given(lines, rows, settings=WORDS, guess=_general)
    assert fresh[0]["to"] == {
        "kind": "session",
        "title": "worker-schema",
        "answer": True,
    }
    got, why = dsp._with_places(fresh, places, rows)
    assert why == ""
    assert got[0]["to"] is None
    assert [c["title"] for c in got[0]["choices"]][:1] == ["worker-schema"]
    assert got[1]["to"] == {"kind": "idea"}


def test_a_held_line_past_the_cap_is_no_refused_place():
    many = [{"quote": "line %d" % i} for i in range(pr.PIECES_MAX + 2)]
    many[-1]["held"] = True
    lines, places, why = dsp._given_pieces(many)
    assert why == "" and places[-1] == dsp.HELD


# --------------------------------------------------------------------------- #
# Found by the owner-style run: three loose messages the router got wrong
# --------------------------------------------------------------------------- #
def test_words_naming_a_session_on_another_computer_go_to_it_there():
    # The fixture's mac-mini::docs-search: "docs search" shares "search,
    # index" with search-index's task, which once took it. Wave 1.35: that
    # session is reachable, so it goes to its queue there, never here.
    for split in (_one, _given):
        p = split("the docs search on the mac mini should index the changelog too")
        assert p["to"]["title"] == "mac-mini::docs-search"
        assert "docs-search on mac-mini" in p["why"]
        assert p["where"]["key"] == "mac-mini"
    # a session here by that name too: the same question the router asks
    rows = _rows() + [{"title": "docs-search", "activity": "idle", "path": "/x"}]
    p = _one("docs-search: index the changelog", rows)
    assert p["to"] is None
    assert p["why"] == "Which docs-search: here or on mac-mini?"
    assert [c["title"] for c in p["choices"]] == [
        "docs-search",
        "mac-mini::docs-search",
    ]
    # said with "here", it is this computer's
    p = _one("tell docs-search here to index the changelog", rows)
    assert p["to"]["title"] == "docs-search"
    # a short remote name names nothing
    assert pr.remote_names(
        [{"title": "mini::api"}, {"title": "mini::docs-search"}]
    ) == [("docs-search", "mini")]


def test_pls_after_an_answer_is_still_the_answer():
    p = _one("postgres pls")
    assert p["to"] == {
        "kind": "session",
        "title": "worker-schema",
        "answer": True,
        "choice": "Postgres",
    }


def test_a_question_that_names_its_project_is_new_work_there():
    # It was held "It doesn't say which work it is about": with acme-api
    # taken off, "slow" was its one telling word.
    api = {"path": "/scratch/repos/acme-api", "name": "acme-api", "kind": "repo"}
    for split in (_one, _given):
        p = split(
            "can u look at why the build is slow in acme-api",
            projects=PROJECTS,
            guess=lambda t: api,
        )
        assert p["to"]["kind"] == "new", p
        assert p["to"]["repo_name"] == "acme-api"
    # with no project named, still asked: it names no work
    assert _one("why is it so slow", projects=PROJECTS)["to"] is None
    # a project and a pointing back names no work either
    assert _one("it still doesn't work in acme-api", projects=PROJECTS)["to"] is None
