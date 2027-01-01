"""The top box reaches every computer (wave 1.35): "on ml-rig" starts the
work there, a session on another computer is reached like one here, and
nothing starts twice. ``core.computer_words`` (the words), ``core.
prompt_router.split`` (the places) and ``routes/dispatch.py`` (the start
over the link). Never a real computer: the link's calls are replaced by a
fake that answers only what MindFlock 0.24.2 answers."""

from __future__ import annotations

import asyncio
import json
import time

import pytest

from backend.web.core import computer_words as cw
from backend.web.core import prompt_router as pr

# --------------------------------------------------------------------------- #
# The words
# --------------------------------------------------------------------------- #
DEVICES = [
    {"device": "ml-rig-2023-1", "host": "ML-Rig-2023", "connected": True},
    {"device": "mac-mini", "host": "Sam's Mac mini", "connected": True},
    {"device": "build-box", "host": "build-box", "connected": True},
    {"device": "old-rig", "host": "old-rig", "connected": False},
]
ME = {"key": "laptop", "host": "laptop"}
COMPS = cw.computers(DEVICES, {}, ME)
#: A session here and a project here named like a computer.
TAKEN = ["build-box", "api-auth"]

ML, MINI, BOX, OLD, HERE = "ml-rig-2023-1", "mac-mini", "build-box", "old-rig", "laptop"

#: (words, the computer they say or None, what is left to send)
SENTENCES = [
    ("a new session on ml-rig that fixes the login page", ML, "fixes the login page"),
    (
        "fix the flaky checkout test on the mac mini",
        MINI,
        "fix the flaky checkout test",
    ),
    ("in a new session on my laptop, fix the README typo", HERE, "fix the README typo"),
    ("ml-rig: fix the cache bug", ML, "fix the cache bug"),
    ("start something on ml rig to profile the importer", ML, "profile the importer"),
    ("run this on ML-Rig-2023: npm test", ML, "npm test"),
    ("on the mac mini, bump the version", MINI, "bump the version"),
    (
        "fix the login bug on ml-rig and run the tests.",
        ML,
        "fix the login bug and run the tests.",
    ),
    ("on ml-rig-2023-1 rebuild the search index", ML, "rebuild the search index"),
    ("rebuild the search index on mlrig", ML, "rebuild the search index"),
    (
        "please start a new session on the mini to clean up the logs",
        MINI,
        "clean up the logs",
    ),
    ("over on the mac mini, upgrade node", MINI, "upgrade node"),
    ("can you run the migration on build-box", BOX, "can you run the migration"),
    ("Sam's Mac mini: rotate the keys", MINI, "rotate the keys"),
    ("kick off a new agent on ml-rig to retrain the model", ML, "retrain the model"),
    ("on my laptop: tidy the downloads folder", HERE, "tidy the downloads folder"),
    ("@ml-rig check the GPU memory", ML, "check the GPU memory"),
    ("write the release notes on the ML Rig computer", ML, "write the release notes"),
    ("spin up a session on old-rig that archives the logs", OLD, "archives the logs"),
    ("update the docs on the mac mini please", MINI, "update the docs please"),
    (
        "start something on ml-rig to: add retries to the uploader",
        ML,
        "add retries to the uploader",
    ),
    ("On ml-rig, port the parser to rust", ML, "port the parser to rust"),
    ("run the benchmarks on ml-rig-2023 tonight", ML, "run the benchmarks tonight"),
    (
        "in a fresh session on build-box, bump the base image",
        BOX,
        "bump the base image",
    ),
    ("deploy the docs site on the mac-mini", MINI, "deploy the docs site"),
    # Traps: "on" with something that is no computer stays plain text.
    ("deploy on the server", None, None),
    ("merge it on main", None, None),
    ("do it on Monday", None, None),
    ("fix the bug on the settings page", None, None),
    ("work on ml-rig's readme", None, None),
    ("rebase on top of main", None, None),
    ("the tests fail on CI", None, None),
    ("turn the feature flag on", None, None),
    ("build-box: rerun the tests", None, None),  # a session here is called that
    ("work on build-box next", None, None),  # a project here is called that
    ("the button on the mac site is broken", None, None),
    ("click on the mini map to zoom", None, None),
    ("add a comment on line 40", None, None),
    ("put the spinner on the login page", None, None),
    ("we went live on the 3rd", None, None),
]


def test_the_table_is_forty_sentences_fifteen_of_them_traps():
    assert len(SENTENCES) == 40
    assert sum(1 for _s, c, _r in SENTENCES if c is None) == 15


@pytest.mark.parametrize("words,computer,rest", SENTENCES)
def test_which_computer_the_words_say(words, computer, rest):
    got = cw.find(words, COMPS, TAKEN)
    if computer is None:
        assert got is None, got
        return
    assert got is not None, words
    assert [c["key"] for c in got["computers"]] == [computer]
    assert got["text"] == rest


def test_two_computers_that_fit_are_both_named():
    comps = cw.computers(
        [
            {"device": "ml-rig-2023-1", "host": "ML-Rig-2023", "connected": True},
            {"device": "ml-rig-2024", "host": "ML-Rig-2024", "connected": True},
        ],
        {},
        ME,
    )
    got = cw.find("on ml-rig, retrain the model", comps)
    assert [c["key"] for c in got["computers"]] == ["ml-rig-2023-1", "ml-rig-2024"]
    assert cw.which_words(got["computers"]) == (
        "Which computer: ML-Rig-2023 or ML-Rig-2024?"
    )
    # Its full name is one of them.
    got = cw.find("on ml-rig-2024, retrain the model", comps)
    assert [c["key"] for c in got["computers"]] == ["ml-rig-2024"]


def test_a_whole_name_beats_another_computers_partial_name():
    comps = [
        {
            "key": "mac-mini",
            "label": "mac-mini",
            "names": ["mac-mini"],
            "online": True,
            "here": False,
        },
        {
            "key": "sams-mac-mini",
            "label": "sams-mac-mini",
            "names": ["sams-mac-mini", "sams-mac-mini.local"],
            "online": True,
            "here": True,
        },
    ]
    got = cw.find("a new session on mac-mini that adds a toggle", comps, [])
    assert [c["key"] for c in got["computers"]] == ["mac-mini"]
    # Both partial: still asked.
    comps[0]["names"] = ["sams-mac-mini-2"]
    got = cw.find("a new session on mac-mini that adds a toggle", comps, [])
    assert len(got["computers"]) == 2


def test_a_computer_off_now_is_still_called_by_its_roster_name():
    comps = cw.computers([], {"studio": {"host": "Studio", "dns": "studio.ts.net"}}, ME)
    got = cw.find("on the studio, render the frames", comps)
    assert got["computers"][0]["key"] == "studio"
    assert got["computers"][0]["online"] is False


def test_the_names_a_computer_has():
    assert cw.forms("ml-rig-2023-1")[:1] == [("ml", "rig", "2023", "1")]
    assert ("ml", "rig") in cw.forms("ml-rig-2023-1")
    assert ("mac", "mini") in cw.forms("Sam's Mac mini")
    assert ("mini",) in cw.forms("Sam's Mac mini")
    # One word that means something else never stands for a computer...
    assert ("rig",) not in cw.forms("ml-rig-2023-1")
    # ...unless it is the computer's whole name.
    assert cw.forms("laptop") == [("laptop",)]
    assert cw.forms("main") == []


# --------------------------------------------------------------------------- #
# The places
# --------------------------------------------------------------------------- #
WORDS = {"model": "words"}

SESSIONS = [
    {"title": "api-auth", "activity": "idle", "path": "/r/shop"},
    {
        "title": "ml-rig-2023-1::trainer",
        "device": "ml-rig-2023-1",
        "device_label": "ML-Rig-2023",
        "display_title": "trainer",
        "activity": "idle",
        "task_headline": "Train the ranking model",
    },
    {
        "title": "ml-rig-2023-1::api-auth",
        "device": "ml-rig-2023-1",
        "device_label": "ML-Rig-2023",
        "display_title": "api-auth",
        "activity": "idle",
    },
    {
        "title": "mac-mini::docs-search",
        "device": "mac-mini",
        "device_label": "Sam's Mac mini",
        "display_title": "docs-search",
        "activity": "idle",
        "device_quiet": True,
    },
]


def guess(t):
    return {"path": "/r/shop", "name": "shop"} if "shop" in t else None


def one(text, sessions=SESSIONS, comps=COMPS):
    [p] = pr.split(text, sessions, settings=WORDS, guess=guess, computers=comps)
    return p


def test_new_work_on_another_computer_goes_there_with_the_project_here():
    p = one("a new session on ml-rig that fixes the login page in shop")
    assert p["to"]["kind"] == "new"
    assert p["to"]["device"] == ML and p["to"]["device_label"] == "ML-Rig-2023"
    assert p["to"]["repo_here"] == {"path": "/r/shop", "name": "shop"}
    assert "repo_path" not in p["to"]  # a path here is no path there
    assert p["text"] == "Fixes the login page in shop"
    assert p["where"] == {"key": ML, "label": "ML-Rig-2023", "here": False}
    assert p["why"] == "New work on ML-Rig-2023, as it says."
    assert pr.place_words(p["to"]) == "a new session on ML-Rig-2023"


def test_this_computer_said_is_placed_here_among_its_own_sessions():
    p = one("in a new session on my laptop, fix the README typo")
    assert p["to"]["kind"] == "new" and "device" not in p["to"]
    assert p["text"] == "Fix the README typo"
    assert p["where"]["here"] is True


def test_an_offline_computer_asks_start_here_or_when_it_is_back():
    p = one("on old-rig, archive the logs")
    assert p["to"] is None
    assert p["why"] == "old-rig is offline. Start it here, or when it is back?"
    here, later = p["choices"]
    assert here["kind"] == "new" and "device" not in here
    assert later["device"] == OLD and later["when_back"] is True


def test_two_computers_that_fit_ask_which():
    comps = cw.computers(
        DEVICES + [{"device": "ml-rig-2024", "host": "ML-Rig-2024", "connected": True}],
        {},
        ME,
    )
    p = one("on ml-rig, retrain the model", comps=comps)
    assert p["to"] is None
    assert p["why"] == "Which computer: ML-Rig-2023 or ML-Rig-2024?"
    assert [c["device"] for c in p["choices"]] == [ML, "ml-rig-2024"]


def test_a_session_on_another_computer_is_reached_by_its_name():
    p = one("tell trainer to use the bigger batch")
    assert p["to"]["title"] == "ml-rig-2023-1::trainer"
    assert p["text"] == "Use the bigger batch"
    assert p["why"] == "You named trainer on ML-Rig-2023."
    assert p["where"]["label"] == "ML-Rig-2023"
    assert pr.place_words(p["to"]) == "trainer on ML-Rig-2023"


def test_a_session_on_another_computer_is_reached_by_what_it_works_on():
    # As for a session here (brief w155): the one session that fits, by
    # three of its words and no other near it, gets it at once; its
    # computer is said where it goes, never as "ml-rig-2023-1::".
    p = one("the ranking model should train on the new clicks too")
    assert p["to"]["title"] == "ml-rig-2023-1::trainer" and not p.get("choices")
    assert p["why"] == "It works on \u201cTrain the ranking model\u201d."
    assert p["where"]["label"] == "ML-Rig-2023"
    assert pr.place_words(p["to"]) == "trainer on ML-Rig-2023"
    # A second session there that fits as well: asked, that one first.
    twin = dict(SESSIONS[1], title="ml-rig-2023-1::ranker", display_title="ranker")
    twin["task_headline"] = "Train the ranking model nightly"
    p = one("the ranking model should train on the new clicks too", SESSIONS + [twin])
    assert p["to"] is None
    assert {c.get("title") for c in p["choices"][:2]} == {
        "ml-rig-2023-1::trainer",
        "ml-rig-2023-1::ranker",
    }
    assert "::" not in p["why"]


def test_a_computer_named_with_work_a_session_there_does_goes_to_it():
    # "ml-rig: retrain the ranking model": trainer on ML-Rig-2023 works on
    # that very thing, so it goes there (as "rig: dedupe again …" goes to
    # data-dedupe in the router corpus); work no session there does is new.
    p = one("ml-rig: retrain the ranking model")
    assert p["to"]["title"] == "ml-rig-2023-1::trainer"
    assert p["why"] == (
        "On ML-Rig-2023, as you said. It works on \u201cTrain the ranking model\u201d."
    )
    p = one("ml-rig: profile the importer")
    assert p["to"]["kind"] == "new" and p["to"]["device"] == ML


def test_a_session_named_with_its_computer_is_that_one():
    p = one("tell api-auth on ml-rig to rerun the migration")
    assert p["to"]["title"] == "ml-rig-2023-1::api-auth"
    assert p["text"] == "Rerun the migration"
    assert p["why"] == "You named it: api-auth on ML-Rig-2023."


def test_a_plain_name_both_computers_have_still_asks():
    p = one("tell api-auth to rerun the migration")
    assert p["to"] is None
    assert p["why"] == "Which api-auth: here or on ML-Rig-2023?"
    assert [c["title"] for c in p["choices"]] == ["api-auth", "ml-rig-2023-1::api-auth"]
    p = one("tell api-auth here to rerun the migration")
    assert p["to"]["title"] == "api-auth"


def test_a_session_on_a_computer_not_heard_from_lately_asks_first():
    p = one("docs-search: index the changelog")
    assert p["to"] is None
    assert p["why"] == (
        "Sam's Mac mini has not answered lately. Send it when it is back, or "
        "start it here?"
    )
    there, here = p["choices"]
    assert there == {
        "kind": "session",
        "title": "mac-mini::docs-search",
        "device_label": "Sam's Mac mini",
        "when_back": True,
        "why": "Sent when Sam's Mac mini is back",
    }
    assert here["kind"] == "new"


def test_with_no_computers_given_nothing_changes():
    [p] = pr.split("fix the login bug on ml-rig", SESSIONS, settings=WORDS, guess=guess)
    assert "device" not in (p.get("to") or {})


def test_undo_says_where_it_went():
    new_there = {
        "state": "sent",
        "to": {"kind": "new", "device": ML, "device_label": "ML-Rig-2023"},
        "result": {"session": "ml-rig-2023-1::fix-cache"},
    }
    assert pr.undo_words(new_there) == {
        "can": False,
        "words": "ml-rig-2023-1::fix-cache started on ML-Rig-2023. To take it back, "
        "close it there.",
    }
    queued_there = {
        "state": "queued",
        "to": {
            "kind": "session",
            "title": "ml-rig-2023-1::trainer",
            "device_label": "ML-Rig-2023",
        },
    }
    assert pr.undo_words(queued_there)["can"] is False
    assert (
        "trainer on ML-Rig-2023's queue there" in pr.undo_words(queued_there)["words"]
    )
    later = {
        "state": "later",
        "to": {"kind": "new", "device": OLD, "device_label": "old-rig"},
    }
    assert pr.undo_words(later) == {
        "can": True,
        "words": "It goes to a new session on old-rig when old-rig is back. Undo and "
        "it never goes.",
    }


# --------------------------------------------------------------------------- #
# The route: a fake computer that answers only what 0.24.2 answers
# --------------------------------------------------------------------------- #
#: The routes of MindFlock 0.24.2 this feature may call on another computer
#: (checked against its server.py: ``git show v0.24.2:backend/web/server.py``).
V0242 = {
    ("GET", "/api/instances"),
    ("POST", "/api/instances"),
    ("POST", "/api/instances/{title}/queue"),
    ("GET", "/api/repos/find"),
    ("GET", "/api/repos/suggest"),
}


class OldComputer:
    """A computer running 0.24.2: knows no request id (it never replays a
    start), answers 404 to anything newer."""

    def __init__(self, key, names=(), repos=(), answer=True, memory_queue=False):
        self.key, self.names, self.repos = key, list(names), list(repos)
        self.answer, self.memory_queue = answer, memory_queue
        self.calls, self.created, self.queued = [], [], []
        self.dev = {"key": key, "host": key, "base_url": "http://%s.invalid" % key}

    def _route(self, method, path):
        bare = path.split("?", 1)[0]
        if bare.startswith("/api/instances/") and bare.endswith("/queue"):
            bare = "/api/instances/{title}/queue"
        return method, bare

    async def get_json(self, dev, path, timeout=10.0, **kw):
        self.calls.append(self._route("GET", path))
        if self._route("GET", path) not in V0242:
            return 404, {"detail": "Not Found"}
        if path == "/api/instances":
            return 200, [{"title": n} for n in self.names]
        if path.startswith("/api/repos/find"):
            url = path.split("url=", 1)[1]
            return 200, {
                "matches": [{"path": p} for p, u, _n in self.repos if u and u in url]
            }
        if path == "/api/repos/suggest":
            return 200, {
                "suggestions": [
                    {"path": p, "name": n, "is_git": True} for p, _u, n in self.repos
                ]
            }
        return 404, {}

    async def post_json(self, dev, path, body, timeout=10.0, **kw):
        self.calls.append(self._route("POST", path))
        if self._route("POST", path) not in V0242:
            return 404, {"detail": "Not Found"}
        if path == "/api/instances":
            if not self.answer:
                self.created.append(dict(body))  # it did start; the answer was lost
                return 0, None
            if body["title"] in self.names:
                return 409, {"error": "instance %s already exists" % body["title"]}
            self.created.append(dict(body))
            self.names.append(body["title"])
            if self.memory_queue:
                return 202, {
                    "title": body["title"],
                    "queued": True,
                    "status": "queued: waiting_for_memory",
                }
            return 200, {"title": body["title"]}
        self.queued.append((path, body.get("text")))
        return 200, {"id": "q1", "queued": True}


@pytest.fixture
def route(monkeypatch, tmp_path):
    from fastapi.testclient import TestClient

    from backend.web import server
    from backend.web.core import remote
    from backend.web.routes import dispatch as rt

    from backend.web.core import placement_apply

    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_UNSETTLED_FILE", str(tmp_path / "unsettled.json")
    )
    # A lost answer is asked about NO_ANSWER_PROBES times, 5 s apart: what is
    # checked is the outcome, not the gap (as in test_send_once). 10 s → 0.
    monkeypatch.setattr(placement_apply, "NO_ANSWER_GAP_S", 0.0)
    state = {"up": {ML: True, OLD: False}, "comps": COMPS}
    rig = OldComputer(
        ML,
        names=["trainer", "fixes-login-page-shop"],
        repos=[("/home/u/code/shop", "git@host:acme/shop.git", "shop")],
    )
    monkeypatch.setattr(rt, "_session_rows", lambda request: SESSIONS)
    monkeypatch.setattr(rt, "_guess", guess)
    monkeypatch.setattr(rt, "_likely", lambda rows: None)
    monkeypatch.setattr(rt, "_projects", lambda: [])
    monkeypatch.setattr(rt, "_computers", lambda: state["comps"])
    monkeypatch.setattr(
        rt,
        "_device",
        lambda key: (
            rig.dev
            if key == ML and state["up"][ML]
            else (old.dev if key == OLD and state["up"][OLD] else None)
        ),
    )
    monkeypatch.setattr(
        rt,
        "_git_url",
        lambda path: "git@host:acme/shop.git" if path == "/r/shop" else "",
    )
    monkeypatch.setattr(rt, "_THERE", {})
    monkeypatch.setattr(rt, "_kick_later", lambda: None)
    old = OldComputer(OLD)
    by_key = {ML: rig, OLD: old}

    async def get_json(dev, path, timeout=10.0, **kw):
        return await by_key[dev["key"]].get_json(dev, path, timeout)

    async def post_json(dev, path, body, timeout=10.0, **kw):
        return await by_key[dev["key"]].post_json(dev, path, body, timeout)

    monkeypatch.setattr(remote, "get_json", get_json)
    monkeypatch.setattr(remote, "post_json", post_json)
    monkeypatch.setattr(
        remote, "find_device", lambda name: by_key.get(name) and by_key[name].dev
    )
    monkeypatch.setattr(
        remote, "is_connected", lambda dev: state["up"].get(dev["key"], False)
    )
    c = TestClient(server.app)
    assert c.post("/api/dispatch/settings", json={"grace_s": 0}).status_code == 200
    c.rig, c.old, c.state, c.rt = rig, old, state, rt
    return c


def _send(c, text):
    r = c.post("/api/dispatch", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()["batch"]


def test_it_starts_there_in_the_same_project_under_the_next_free_name(route):
    b = _send(route, "a new session on ml-rig that fixes the login page in shop")
    [p] = b["pieces"]
    assert p["state"] == "sent", p
    [made] = route.rig.created
    assert made["repo_path"] == "/home/u/code/shop"  # found by its git remote
    assert made["prompt"] == "Fixes the login page in shop"
    assert made["title"] == "fixes-login-page-shop-2"  # the name was taken there
    assert p["result"]["session"] == "ml-rig-2023-1::fixes-login-page-shop-2"
    assert p["result"]["renamed"] == "fixes-login-page-shop-2"
    assert p["undo"]["can"] is False
    # every call it made exists on 0.24.2
    assert set(route.rig.calls) <= V0242, route.rig.calls


def test_a_project_that_computer_has_no_copy_of_is_held(route):
    route.rig.repos = []
    b = _send(route, "a new session on ml-rig that fixes the login page in shop")
    [p] = b["pieces"]
    assert p["state"] == "held"
    assert p["why"] == (
        "shop isn't on ML-Rig-2023. Start it there in another folder, or here instead?"
    )
    there, here = p["choices"]
    assert there["device"] == ML and "repo_here" not in there
    assert here == {
        "kind": "new",
        "title": "fixes-login-page-shop",
        "repo_path": "/r/shop",
        "repo_name": "shop",
        "here": True,
    }
    assert route.rig.created == []


def test_queued_for_memory_there_is_said(route):
    route.rig.memory_queue = True
    [p] = _send(route, "ml-rig: profile the importer")["pieces"]
    assert p["state"] == "sent"
    assert p["result"]["waiting_for_memory"] is True


def test_an_answer_that_never_comes_is_may_have_started_never_a_second_start(route):
    route.rig.answer = False
    [p] = _send(route, "ml-rig: profile the importer")["pieces"]
    assert p["state"] == "failed"
    assert p["maybe_started"] is True
    assert "may have started there" in p["error"]
    assert len(route.rig.created) == 1
    # Settling a lost answer asks by the start's id; 0.24.2 has no such
    # route, answers 404, and that is read as "it may have started".
    asked = {c for c in route.rig.calls if c not in V0242}
    assert all(path.startswith("/api/placement/requests/") for _m, path in asked)


def test_a_session_there_gets_it_on_its_queue(route):
    [p] = _send(route, "tell trainer to use the bigger batch")["pieces"]
    assert p["state"] == "queued"
    assert route.rig.queued == [
        ("/api/instances/trainer/queue", "Use the bigger batch")
    ]
    assert p["undo"]["can"] is False
    assert "Take it back in that session" in p["undo"]["words"]


def test_a_session_there_that_refuses_says_so_in_words(route, monkeypatch):
    async def refuse(title, text, *a, **k):
        return 501, {}

    monkeypatch.setattr(route.rt, "_send_away", refuse)
    b = _send(route, "trainer: lower the learning rate and run again")
    [p] = b["pieces"]
    assert p["state"] == "failed"
    # In a person's words, from the status it answered (whole-day judge,
    # fault 16: "(it answered 501)" was a riddle).
    assert p["error"] == (
        "trainer on ml-rig-2023-1 did not take it: ml-rig-2023-1 runs an older "
        "MindFlock that can't take messages from here. Update MindFlock there."
    )


def test_offline_then_when_it_is_back_it_starts_there_once(route):
    [p] = _send(route, "on old-rig, archive the logs")["pieces"]
    assert p["state"] == "held"
    assert p["why"] == "old-rig is offline. Start it here, or when it is back?"
    later = p["choices"][1]
    b = route.get("/api/dispatch").json()["batches"][-1]
    r = route.post("/api/dispatch/%s/%s/pick" % (b["id"], p["id"]), json={"to": later})
    assert r.status_code == 200, r.text
    route.rt._arm = route.rt._arm  # the grace is 0: it goes now
    asyncio.run(route.rt.flush_due(_request(), now=time.time() + 60))
    got = route.get("/api/dispatch/" + b["id"]).json()["batch"]["pieces"][0]
    assert got["state"] == "later", got
    assert (
        "waits for its computer"
        in route.get("/api/dispatch/" + b["id"]).json()["batch"]["head"]
    )
    assert asyncio.run(route.rt.send_later()) == 1  # still off: it waits
    assert route.old.created == []
    route.state["up"][OLD] = True
    assert asyncio.run(route.rt.send_later()) == 0
    assert asyncio.run(route.rt.send_later()) == 0
    assert len(route.old.created) == 1  # once
    got = route.get("/api/dispatch/" + b["id"]).json()["batch"]["pieces"][0]
    assert got["state"] == "sent"
    assert got["result"]["session"] == "old-rig::archive-logs"


def _keep_later(route, text):
    """``text`` held for old-rig (off), "when it is back" picked: → the
    batch id once the piece is ``later``."""
    [p] = _send(route, text)["pieces"]
    later = p["choices"][1]
    b = route.get("/api/dispatch").json()["batches"][-1]
    r = route.post("/api/dispatch/%s/%s/pick" % (b["id"], p["id"]), json={"to": later})
    assert r.status_code == 200, r.text
    asyncio.run(route.rt.flush_due(_request(), now=time.time() + 60))
    return b["id"]


@pytest.fixture
def carrying(route, monkeypatch):
    """paste_paths as the person's own page sees it, its copies recorded:
    ``prepare(scope, text, dev=…)`` puts the shot's path where it lands."""
    from backend.web.core import paste_paths as pp
    from backend.web.core import remote

    calls = []

    async def prepare(scope, text, *, dev=None, session=""):
        calls.append({"scope": scope, "dev": dev, "text": text})
        if dev is None:  # at Enter: a third computer's shared file comes here
            return pp.Outcome(text.replace("file:k7m2", "/home/me/shared/shot.png"))
        return pp.Outcome(text.replace("/home/me/shared/shot.png", "/inbox/shot.png"))

    async def lend(scope):
        return True

    monkeypatch.setattr(pp, "prepare", prepare)
    monkeypatch.setattr(pp, "wants", lambda text, remote=False: "file:" in text)
    monkeypatch.setattr(pp, "from_person", lambda request: True)
    monkeypatch.setattr(remote, "may_lend_credential", lend)
    return calls


def test_a_piece_kept_for_its_computer_carries_its_files_when_it_is_back(
    route, carrying
):
    bid = _keep_later(route, "on old-rig, match the colours in file:k7m2")
    got = route.get("/api/dispatch/" + bid).json()["batch"]["pieces"][0]
    assert got["state"] == "later", got
    # At Enter: brought here with the person's own request, nothing secret kept.
    [enter] = carrying
    assert enter["dev"] is None
    assert got["carry"] == {"text": "Match the colours in /home/me/shared/shot.png"}
    raw = json.dumps(got).lower()
    assert "cookie" not in raw and "authorization" not in raw and "token" not in raw
    route.state["up"][OLD] = True
    assert asyncio.run(route.rt.send_later()) == 0
    # When back: carried there, with a scope that lends nothing.
    back = carrying[-1]
    assert back["dev"]["key"] == OLD
    assert back["scope"]["headers"] == []
    [made] = route.old.created
    assert made["prompt"] == "Match the colours in /inbox/shot.png"
    got = route.get("/api/dispatch/" + bid).json()["batch"]["pieces"][0]
    assert got["state"] == "sent" and "carry" not in got


def test_a_file_that_cannot_be_brought_keeps_nothing_and_says_why(
    route, carrying, monkeypatch
):
    from backend.web.core import paste_paths as pp

    async def refuse(scope, text, *, dev=None, session=""):
        raise pp.Failed(409, "shot.png could not be read: gone")

    monkeypatch.setattr(pp, "prepare", refuse)
    bid = _keep_later(route, "on old-rig, match the colours in file:k7m2")
    got = route.get("/api/dispatch/" + bid).json()["batch"]["pieces"][0]
    assert got["state"] == "failed", got
    assert got["error"] == "Nothing was kept to send: shot.png could not be read: gone"
    route.state["up"][OLD] = True
    asyncio.run(route.rt.send_later())
    assert route.old.created == []


def test_a_piece_waiting_for_its_computer_can_be_undone(route):
    [p] = _send(route, "on old-rig, archive the logs")["pieces"]
    b = route.get("/api/dispatch").json()["batches"][-1]
    route.post(
        "/api/dispatch/%s/%s/pick" % (b["id"], p["id"]), json={"to": p["choices"][1]}
    )
    asyncio.run(route.rt.flush_due(_request(), now=time.time() + 60))
    r = route.post("/api/dispatch/%s/%s/undo" % (b["id"], p["id"]))
    assert r.status_code == 200 and r.json()["piece"]["state"] == "undone"
    route.state["up"][OLD] = True
    asyncio.run(route.rt.send_later())
    assert route.old.created == []


def test_the_preview_says_where_before_enter(route):
    r = route.post(
        "/api/dispatch/preview", json={"text": "ml-rig: profile the importer"}
    )
    [p] = r.json()["pieces"]
    assert p["where"] == {"key": ML, "label": "ML-Rig-2023", "here": False}
    assert p["to"]["device"] == ML
    assert route.rig.created == []  # nothing started


def test_the_place_picker_puts_new_work_on_that_computer(route):
    """The box's picker (``computer``) moves new work the words put nowhere
    in particular; it does not move a session named."""
    r = route.post(
        "/api/dispatch/preview",
        json={"text": "fix the login page in shop", "computer": ML},
    )
    [p] = r.json()["pieces"]
    assert p["to"]["kind"] == "new" and p["to"]["device"] == ML, p
    assert p["where"]["key"] == ML
    b = route.post(
        "/api/dispatch", json={"text": "fix the login page in shop", "computer": ML}
    ).json()["batch"]
    assert [m["repo_path"] for m in route.rig.created] == ["/home/u/code/shop"]
    assert b["pieces"][0]["state"] == "sent"


def _preview(route, text, computer=None):
    body = {"text": text, **({"computer": computer} if computer else {})}
    r = route.post("/api/dispatch/preview", json=body)
    assert r.status_code == 200, r.text
    return r.json()["pieces"]


def test_a_pick_in_the_picker_wins_over_the_computer_the_words_say(route):
    text = "a new session on ml-rig that fixes the login page in shop"
    [p] = _preview(route, text)
    assert p["to"]["device"] == ML and p["where"]["key"] == ML  # the words
    shop = p["to"]["repo_here"]["path"]
    [p] = _preview(route, text, "here")
    assert p["to"]["kind"] == "new" and not p["to"].get("device"), p
    assert p["to"]["repo_path"] == shop  # the same project, here
    assert p["where"]["here"] is True
    assert p["why"] == "New work on this computer, where the box says."
    [p] = _preview(route, text, HERE)  # this computer by its own key
    assert not p["to"].get("device"), p


def test_a_pick_moves_a_line_held_for_an_offline_computer(route):
    [p] = _preview(route, "on old-rig, archive the logs")
    assert p["to"] is None  # "old-rig is offline. Start it here, or …"
    [p] = _preview(route, "on old-rig, archive the logs", ML)
    assert p["to"]["kind"] == "new" and p["to"]["device"] == ML, p
    assert p["choices"] == []


def _only_here(route, monkeypatch):
    rows = [r for r in SESSIONS if r["title"] != "ml-rig-2023-1::api-auth"]
    monkeypatch.setattr(route.rt, "_session_rows", lambda request: rows)


def test_the_place_picker_leaves_a_named_session_alone(route, monkeypatch):
    _only_here(route, monkeypatch)
    r = route.post(
        "/api/dispatch/preview",
        json={"text": "@api-auth check the token refresh", "computer": ML},
    )
    [p] = r.json()["pieces"]
    assert p["to"] == dict(p["to"], kind="session", title="api-auth"), p
    assert p["to"].get("here") is True  # said: "api-auth on this computer"


def test_with_other_computers_this_computer_is_said(route, monkeypatch):
    _only_here(route, monkeypatch)
    r = route.post(
        "/api/dispatch/preview", json={"text": "@api-auth check the token refresh"}
    )
    [p] = r.json()["pieces"]
    assert p["to"]["here"] is True
    route.state["comps"] = []
    r = route.post(
        "/api/dispatch/preview", json={"text": "@api-auth check the token refresh"}
    )
    [p] = r.json()["pieces"]
    assert "here" not in p["to"]  # alone, nothing to say


def _request():
    from starlette.requests import Request

    return Request({"type": "http", "headers": [], "state": {}, "app": None})


def test_a_start_there_carries_its_files_and_starts_from_main(monkeypatch):
    """The first prompt is what the other computer can read, and the work
    starts from its main branch; files that can't be carried start nothing."""
    import asyncio
    from types import SimpleNamespace

    from backend.web.core import paste_paths, remote, send_session
    from backend.web.routes import dispatch as rt

    made = []

    async def carried(scope, dev, text, session=""):
        return paste_paths.Outcome(text.replace("file:k7m2", "/there/a.png"))

    async def create(dev, title, body, after, how="send"):
        made.append(body)
        return title, {}

    async def fresh(key):
        return None

    monkeypatch.setattr(rt, "_device", lambda key: {"key": key})
    monkeypatch.setattr(paste_paths, "for_device", carried)
    monkeypatch.setattr(send_session, "_create_once", create)
    monkeypatch.setattr(remote, "refresh_instances", fresh)
    to = {"kind": "new", "device": "rig", "title": "fix-it", "repo_path": "/r"}
    req = SimpleNamespace(scope={})
    state, _ = asyncio.run(rt._start_there(to, "fix file:k7m2", False, req))
    assert state == "sent"
    assert made[0]["prompt"] == "fix /there/a.png"
    assert made[0]["from_main"] is True

    async def refused(scope, dev, text, session=""):
        raise paste_paths.Failed(413, "a.png is too big")

    monkeypatch.setattr(paste_paths, "for_device", refused)
    state, fields = asyncio.run(rt._start_there(to, "fix file:k7m2", False, req))
    assert state == "failed" and "a.png is too big" in fields["error"]
    assert len(made) == 1


# --------------------------------------------------------------------------- #
# Typed lines never run into one sentence
# --------------------------------------------------------------------------- #
_SHOP = [{"title": "api-auth", "activity": "idle", "path": "/r/shop"}]


def _words(text):
    return pr.split(
        text,
        _SHOP,
        settings={"model": "words"},
        guess=lambda t: {"path": "/r/shop", "name": "shop"},
    )


@pytest.mark.parametrize(
    "text, first",
    [
        (
            "fix the flaky login test\nit fails on CI about once in ten runs\n"
            "update the readme",
            "Fix the flaky login test\nIt fails on CI about once in ten runs",
        ),
        (
            "in api-auth check the token refresh\nthe expiry is 3600\n"
            "add a dark mode toggle",
            "In api-auth check the token refresh\nThe expiry is 3600",
        ),
    ],
)
def test_three_typed_lines_keep_their_line_breaks(text, first):
    pieces = _words(text)
    assert [p["text"] for p in pieces][0] == first
    assert pieces[0]["quote"] == first
    # Every typed line is in some piece, never glued to the next by a space.
    said = "\n".join(p["text"] for p in pieces)
    for line in text.split("\n"):
        assert line.lower() in said.lower()


def test_a_closed_sentence_goes_on_after_a_space():
    assert pr._glue("Fix the login test.", "It fails on CI") == (
        "Fix the login test. It fails on CI"
    )
    assert pr._glue("Fix the login test", "It fails on CI") == (
        "Fix the login test\nIt fails on CI"
    )


# --------------------------------------------------------------------------- #
# Work said after "and" is still work
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "text",
    [
        "round to whole cents and add a test",
        "billing-export: round to whole cents, then add a test",
    ],
)
def test_round_to_whole_cents_and_add_a_test_is_new_work(text):
    [p] = _words(text)
    assert (p["to"] or {}).get("kind") == "new", p
    [kept] = pr.hold_unclear([p], _SHOP, {"path": "/r/shop", "name": "shop"})
    assert kept["to"] and kept["to"]["kind"] == "new", kept
    assert kept.get("why") != pr.UNCLEAR_NEW_WHY


def test_a_chore_after_and_is_still_no_new_work():
    [p] = _words("buy milk and call the accountant")
    [kept] = pr.hold_unclear([p], _SHOP, {"path": "/r/shop", "name": "shop"})
    assert (kept["to"] or {}).get("kind") != "new", kept


def test_a_session_there_whose_computer_went_away_waits_for_it(route, monkeypatch):
    """Never a sentence lost (w176): its computer went away before anything
    was sent, so the words wait for it and go once when it is back."""
    real = route.rt._send_away
    calls = []

    async def gone_first(title, text, *a, **k):
        calls.append(text)
        if len(calls) == 1:
            route.state["up"][ML] = False  # it went away as we sent
            return 503, {"error": "%s is not answering now" % ML, "unsent": True}
        return await real(title, text, *a, **k)

    monkeypatch.setattr(route.rt, "_send_away", gone_first)
    b = _send(route, "tell trainer to use the bigger batch")
    [p] = b["pieces"]
    assert p["state"] == "later", p
    assert p["to"]["when_back"] is True and p["to"]["device"] == ML
    assert route.rig.queued == []
    assert asyncio.run(route.rt.send_later()) == 1  # still away: it waits
    route.state["up"][ML] = True
    assert asyncio.run(route.rt.send_later()) == 0
    assert asyncio.run(route.rt.send_later()) == 0
    assert route.rig.queued == [
        ("/api/instances/trainer/queue", "Use the bigger batch")
    ]  # once
    got = route.get("/api/dispatch/" + b["id"]).json()["batch"]["pieces"][0]
    assert got["state"] == "queued"


def test_a_link_that_dropped_mid_send_is_never_sent_again_by_itself(route, monkeypatch):
    """It may have arrived: failed, "look there", never waiting to resend."""

    async def dropped(title, text, *a, **k):
        route.state["up"][ML] = False
        return 503, {"error": "%s did not answer; look there before resending" % ML}

    monkeypatch.setattr(route.rt, "_send_away", dropped)
    [p] = _send(route, "tell trainer to use the bigger batch")["pieces"]
    assert p["state"] == "failed"
    assert "look there before resending" in p["error"]
