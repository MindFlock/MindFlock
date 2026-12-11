"""The "Couldn't do" list: the store (``core.couldnt_do``), ``newer_models``,
the report_result hook in the message route, and ``/api/couldnt-do``."""

from __future__ import annotations

import json
import os

import pytest

from backend.web.core import couldnt_do as cd
from tests.unit.test_mailbox_routes import _post, env  # noqa: F401 — fixtures


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
def test_the_store_is_redirected_under_pytest():
    assert os.environ["MINDFLOCK_COULDNT_DO_FILE"].endswith("couldnt_do.json")
    assert cd.store_path() == os.environ["MINDFLOCK_COULDNT_DO_FILE"]


def test_add_list_update_and_close():
    a = cd.add("Fix the login page", "tests never ran", reason="no_check", session="s1")
    b = cd.add("Port the parser", program="claude", model="opus", now=a["created"] + 5)
    assert a["id"].startswith("cd_") and a["state"] == "open" and a["tries"] == []
    assert [i["id"] for i in cd.list_items()] == [b["id"], a["id"]]  # newest first
    assert cd.update(b["id"], reason="unclear")["reason"] == "unclear"
    assert cd.mark_done(a["id"])["state"] == "done"
    assert cd.drop(b["id"])["state"] == "dropped"
    assert cd.list_items() == []
    assert len(cd.list_items(include_closed=True)) == 2
    assert cd.update(b["id"], state="open")["state"] == "open"
    on_disk = json.loads(open(cd.store_path()).read())
    assert {i["id"] for i in on_disk["items"]} == {a["id"], b["id"]}


def test_bad_input_is_refused():
    with pytest.raises(cd.CouldntDoError):
        cd.add("   ")
    with pytest.raises(cd.CouldntDoError):
        cd.add("x", reason="nah")
    it = cd.add("x")
    with pytest.raises(cd.CouldntDoError):
        cd.update(it["id"], state="gone")
    with pytest.raises(cd.CouldntDoError):
        cd.update(it["id"], created=1)
    with pytest.raises(cd.CouldntDoError):
        cd.update(it["id"], task="")
    with pytest.raises(cd.NotFound):
        cd.update("cd_nope", reason="unclear")


def test_text_is_capped():
    it = cd.add("t" * (cd.MAX_TASK + 50), "w" * (cd.MAX_WRONG + 50))
    assert len(it["task"]) == cd.MAX_TASK and it["task"].endswith("…")
    assert len(it["what_went_wrong"]) == cd.MAX_WRONG


def test_the_list_is_capped_closed_items_go_first(monkeypatch):
    monkeypatch.setattr(cd, "MAX_ITEMS", 3)
    old = cd.add("old", now=1)
    cd.mark_done(old["id"])
    for n in range(3):
        cd.add("open %d" % n, now=10 + n)
    tasks = {i["task"] for i in cd.list_items(include_closed=True)}
    assert tasks == {"open 0", "open 1", "open 2"}


def test_record_try_moves_the_model_baseline_and_reopens():
    it = cd.add(
        "x", program="claude", model="sonnet", models_offered=["opus", "sonnet"]
    )
    cd.mark_done(it["id"])
    got = cd.record_try(
        it["id"], "x-try", model="opus-5", models_offered=["opus-5", "opus", "sonnet"]
    )
    assert got["state"] == "open"
    assert got["tries"][-1]["session"] == "x-try"
    assert got["tries"][-1]["model"] == "opus-5"
    assert got["tries"][-1]["outcome"] == "started"
    assert got["models_offered"] == ["opus-5", "opus", "sonnet"]
    with pytest.raises(cd.CouldntDoError):
        cd.record_try(it["id"], "")


def test_reason_counts_counts_open_items_only():
    a = cd.add("a", reason="unclear")
    cd.add("b", reason="unclear")
    cd.add("c", reason="no_check")
    cd.add("d")
    cd.mark_done(a["id"])
    assert cd.reason_counts(cd.list_items(include_closed=True)) == {
        "unclear": 1,
        "no_check": 1,
        "model_limit": 0,
        "unsorted": 1,
    }


def test_rename_moves_the_session_and_its_tries():
    it = cd.add("x", session="old")
    cd.record_try(it["id"], "old")
    cd.rename_session("old", "new")
    got = cd.get(it["id"])
    assert got["session"] == "new"
    assert got["tries"][0]["session"] == "new"


def test_rename_registry_reaches_the_store():
    from backend.web.core import rename, rename_stores

    rename_stores.install()
    assert "couldnt_do.json" in rename.registered_files()


# --------------------------------------------------------------------------- #
# newer_models (pure)
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "offered, now, want",
    [
        (["opus", "sonnet"], ["opus-5", "opus", "sonnet"], ["opus-5"]),
        (["opus", "sonnet"], ["opus", "sonnet"], []),
        (["opus", "sonnet"], ["sonnet"], []),  # a model withdrawn is not newer
        ([], ["opus-5", "opus"], []),  # no baseline: nothing claims newer
        (["a"], ["c", "b", "a"], ["c", "b"]),  # best first, as offered now
    ],
)
def test_newer_models(offered, now, want):
    assert cd.newer_models({"models_offered": offered}, now) == want


# --------------------------------------------------------------------------- #
# note_report (the hook's core)
# --------------------------------------------------------------------------- #
def test_a_failed_report_adds_one_item_per_session():
    got = cd.note_report("w1", "failed", "could not reach the db", task="Migrate users")
    assert got and got["source"] == "report" and got["reason"] == ""
    assert got["task"] == "Migrate users"
    assert got["what_went_wrong"] == "could not reach the db"
    assert cd.note_report("w1", "failed", "again") is None
    assert len(cd.list_items()) == 1


def test_done_and_blocked_reports_add_nothing():
    assert cd.note_report("w1", "done", "ok") is None
    assert cd.note_report("w1", "blocked", "which db?") is None
    assert cd.list_items() == []


def test_a_tries_report_lands_on_its_try():
    it = cd.add("x", session="first")
    cd.record_try(it["id"], "second")
    got = cd.note_report("second", "done", "all green")
    assert got["id"] == it["id"]
    assert got["tries"][-1]["outcome"] == "done"
    # A try that fails again is not a new item: its outcome says so.
    it2 = cd.add("y", session="a")
    cd.record_try(it2["id"], "b")
    assert cd.note_report("b", "failed", "nope")["tries"][-1]["outcome"] == "failed"
    assert len(cd.list_items()) == 2


# --------------------------------------------------------------------------- #
# The hook in POST /api/instances/{title}/messages
# --------------------------------------------------------------------------- #
def _result(st, status, text="it broke"):
    return _post(
        st, "orch", text=text, kind="result", data={"status": status}, **{"from": "w1"}
    )


def test_report_result_failed_adds_one_item(env):  # noqa: F811
    server, st = env
    server.ENGINE.instances["w1"].Task = "Make the parser faster"
    assert _result(st, "failed", "benchmarks never finished").status_code == 201
    assert _result(st, "failed", "still stuck").status_code == 201
    items = cd.list_items()
    assert len(items) == 1
    assert items[0]["session"] == "w1"
    assert items[0]["task"] == "Make the parser faster"
    assert items[0]["what_went_wrong"] == "benchmarks never finished"
    assert items[0]["program"] == "claude"


def test_report_result_done_adds_nothing(env):  # noqa: F811
    _, st = env
    assert _result(st, "done").status_code == 201
    assert cd.list_items() == []


def test_report_still_succeeds_when_the_store_raises(env, monkeypatch):  # noqa: F811
    _, st = env

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(cd, "note_report", boom)
    r = _result(st, "failed")
    assert r.status_code == 201
    assert r.json()["message"]["kind"] == "result"


# --------------------------------------------------------------------------- #
# /api/couldnt-do
# --------------------------------------------------------------------------- #
def test_routes_add_patch_try_done_drop(env, monkeypatch):  # noqa: F811
    server, st = env
    c = st.client
    monkeypatch.setattr(cd, "models_for", lambda p: ["opus", "sonnet"] if p else [])
    server.ENGINE.instances["w1"].Task = "Ship the importer"

    r = c.post(
        "/api/couldnt-do",
        json={"session": "w1", "what_went_wrong": "no tests", "reason": "no_check"},
    )
    assert r.status_code == 201, r.text
    item = r.json()["item"]
    assert item["task"] == "Ship the importer"
    assert item["program"] == "claude"
    assert item["models_offered"] == ["opus", "sonnet"]
    assert item["newer_models"] == []
    iid = item["id"]

    assert c.post("/api/couldnt-do", json={}).status_code == 400
    assert (
        c.post("/api/couldnt-do", json={"task": "x", "reason": "nah"}).status_code
        == 400
    )
    assert c.post("/api/couldnt-do", json={"task": 5}).status_code == 400

    # A newer model shows up for that agent.
    monkeypatch.setattr(
        cd, "models_for", lambda p: ["opus-5", "opus", "sonnet"] if p else []
    )
    body = c.get("/api/couldnt-do").json()
    assert body["open"] == 1
    assert body["counts"] == {
        "unclear": 0,
        "no_check": 1,
        "model_limit": 0,
        "unsorted": 0,
    }
    assert body["items"][0]["newer_models"] == ["opus-5"]

    r = c.patch("/api/couldnt-do/" + iid, json={"reason": "unclear"})
    assert r.status_code == 200 and r.json()["item"]["reason"] == "unclear"
    assert c.patch("/api/couldnt-do/" + iid, json={"created": 1}).status_code == 400
    assert c.patch("/api/couldnt-do/" + iid, json={}).status_code == 400
    assert (
        c.patch("/api/couldnt-do/cd_nope", json={"reason": "unclear"}).status_code
        == 404
    )

    r = c.post(
        "/api/couldnt-do/%s/try" % iid, json={"session": "other", "model": "opus-5"}
    )
    assert r.status_code == 200, r.text
    got = r.json()["item"]
    assert got["tries"][-1]["session"] == "other"
    assert got["newer_models"] == []  # tried with it now
    assert c.post("/api/couldnt-do/%s/try" % iid, json={}).status_code == 400
    assert (
        c.post("/api/couldnt-do/cd_nope/try", json={"session": "x"}).status_code == 404
    )

    assert c.post("/api/couldnt-do/%s/done" % iid).json()["item"]["state"] == "done"
    assert c.get("/api/couldnt-do").json()["items"] == []
    assert len(c.get("/api/couldnt-do?all=1").json()["items"]) == 1
    assert c.post("/api/couldnt-do/%s/drop" % iid).json()["item"]["state"] == "dropped"
    assert c.post("/api/couldnt-do/cd_nope/done").status_code == 404


def test_draft_reads_the_session(env, monkeypatch):  # noqa: F811
    server, st = env
    server.ENGINE.instances["w1"].Task = "Clean the cache"
    monkeypatch.setattr(
        server,
        "_agent_output",
        lambda inst, title, view: (
            "last_reply",
            "I could not find the cache dir",
            False,
            None,
            200,
        ),
    )
    body = st.client.get("/api/couldnt-do/draft", params={"session": "w1"}).json()
    assert body["task"] == "Clean the cache"
    assert body["what_went_wrong"] == "I could not find the cache dir"
    assert body["program"] == "claude"
    assert (
        st.client.get("/api/couldnt-do/draft", params={"session": "ghost"}).status_code
        == 404
    )


def test_removing_a_session_keeps_its_items(env):  # noqa: F811
    server, st = env
    cd.add("keep me", session="w1")
    server._on_session_removed("w1")
    assert [i["session"] for i in cd.list_items()] == ["w1"]
