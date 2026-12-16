"""To-dos that wait on an event and check themselves (addons/todo/waits.py).

Same harness as test_todo_check: the store in a tmp dir, the mailbox
redirected by the root conftest, the session create replaced (nothing
starts: each "start" is one recorded create payload). The PR read is a fake
(``waits.fetch_pr``): no test talks to GitHub. The clock is passed to
``waits.tick(now)``.

The numbered proofs of the feature brief are marked ``# proof a`` … ``h``."""

from __future__ import annotations

import asyncio
import json

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.addons import assistant as A
from backend.web.addons.todo import check as check_mod
from backend.web.addons.todo import store, waits
from backend.web.core import events as E
from backend.web.core import mailbox
from backend.web.core import session_create

PR = "https://github.com/acme/widgets/pull/3931"
PR2 = "https://github.com/acme/widgets/pull/77"
T0 = 1_800_000_000.0
MIN = 60.0


@pytest.fixture()
def files(tmp_path, monkeypatch):
    d = tmp_path / "assistant"
    d.mkdir()
    monkeypatch.setattr(A, "ASSIST_DIR", d)
    monkeypatch.setattr(A, "ASSIST_TODOS", d / "todos.json")
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    closed = tmp_path / "recently_closed.json"
    closed.write_text("[]", encoding="utf-8")
    monkeypatch.setattr(server, "_recently_closed_path", lambda: str(closed))
    monkeypatch.setattr(check_mod, "_offline", lambda title: False)
    waits.reset()

    class F:
        todos = d / "todos.json"

        @staticmethod
        def write(items):
            F.todos.write_text(json.dumps(items), encoding="utf-8")

        @staticmethod
        def get(tid):
            return next(i for i in store.list_items() if i["id"] == tid)

    yield F
    waits.reset()


@pytest.fixture()
def created(monkeypatch):
    """Replace the create: record each payload (one check start each)."""
    calls = []

    async def fake(payload, **kw):
        calls.append(dict(payload))
        return 202, {"title": payload["title"]}

    monkeypatch.setattr(session_create, "create_result", fake)
    return calls


class FakePRs:
    """``waits.fetch_pr``: a PR's state by URL, every read counted."""

    def __init__(self):
        self.state = {}
        self.reads = []

    async def __call__(self, url):
        self.reads.append(url)
        return dict(self.state.get(url) or {"state": "OPEN", "number": 1})

    def set(self, url, state, merged_at=0.0, number=3931):
        self.state[url] = {"state": state, "merged_at": merged_at, "number": number}


@pytest.fixture()
def prs(monkeypatch):
    fake = FakePRs()
    monkeypatch.setattr(waits, "fetch_pr", fake)
    return fake


@pytest.fixture()
def bus():
    seen = []
    unsub = E.BUS.subscribe(lambda env: seen.append(env))
    yield seen
    unsub()


@pytest.fixture()
def client(files):
    return TestClient(server.app)


def tick(now):
    return asyncio.run(waits.tick(now))


def _item(tid="w1", text="After it merges, confirm the cron fires", **kw):
    return dict({"id": tid, "text": text, "done": False, "source": "agent"}, **kw)


def _wait(on="pr_merged", **kw):
    base = {"on": on, "state": "waiting", "since": T0}
    if on != "time":
        base["pr_url"] = PR
    return dict(base, **kw)


# --------------------------------------------------------------------------- #
# The watcher
# --------------------------------------------------------------------------- #
def test_a_pr_merge_starts_exactly_one_check(files, created, prs):  # proof a
    files.write([_item(wait=_wait())])
    for n in range(100):
        tick(T0 + n * MIN)
    assert created == []  # 0 starts over 100 ticks before the flip
    assert files.get("w1")["wait"]["state"] == "waiting"
    prs.set(PR, "MERGED", merged_at=T0 + 100 * MIN)
    now = T0 + 103 * MIN  # past the 120 s read cache
    out = tick(now)
    assert out["met"] == ["w1"] and out["started"] == ["w1"]
    assert len(created) == 1
    item = files.get("w1")
    assert item["wait"]["state"] == "met" and item["wait"]["met_at"] == now
    assert item["wait"]["seen"].startswith("PR #3931 merged ")
    assert item["check"]["state"] == "working"
    prompt = created[0]["prompt"]
    assert "MindFlock started this check itself" in prompt
    assert "PR #3931 merged" in prompt
    assert "The person approved" not in prompt
    for n in range(20):
        tick(now + (n + 1) * MIN)
    assert len(created) == 1


def test_items_without_a_wait_never_start_a_check(files, created, prs):  # proof b
    files.write(
        [
            _item("agent1", "Deploy the board once its PR merges", kind="needs_you"),
            {"id": "mine", "text": "Buy a new keyboard", "done": False},
        ]
    )
    for n in range(100):
        tick(T0 + n * MIN)
    assert created == [] and prs.reads == []
    assert all("check" not in i for i in store.list_items())


def test_exactly_once_across_a_reload(files, created, prs):  # proof c
    files.write([_item(wait=_wait())])
    prs.set(PR, "MERGED", merged_at=T0)
    tick(T0 + MIN)
    assert len(created) == 1
    # A restart: the module's memory gone, the store re-read from disk.
    saved = files.todos.read_text(encoding="utf-8")
    waits.reset()
    files.todos.write_text(saved, encoding="utf-8")
    for n in range(50):
        tick(T0 + (n + 2) * 3 * MIN)
    assert len(created) == 1


def test_the_check_can_start_then_an_approval_holds_it(
    files, created, prs, client, bus
):  # proof d
    # First the control: the same wait WITHOUT an approval starts a check.
    files.write([_item("plain", wait=_wait())])
    prs.set(PR, "MERGED", merged_at=T0)
    tick(T0 + MIN)
    assert len(created) == 1
    # Now an item whose one action needs the person's approval.
    what = "run ops rejudge on production"
    files.write(
        store.list_items()
        + [
            _item(
                "gated", "Rejudge after deploy", wait=_wait(), approval={"what": what}
            )
        ]
    )
    waits.reset()
    out = tick(T0 + 5 * MIN)
    assert out["met"] == ["gated"] and out["asked"] == ["gated"]
    assert out["started"] == []
    assert len(created) == 1  # NO session for the gated one
    assert mailbox.fetch("zz-none", unread_only=False, limit=5)["messages"] == []
    item = files.get("gated")
    assert item["kind"] == "needs_you" and "check" not in item
    line = item["thread"][-1]["text"]
    assert line.startswith("Ready: PR #3931 merged ")
    assert line.endswith("Approve to have an agent %s." % what)
    wanted = [e for e in bus if e["event"] == "todo.approval_wanted"]
    assert len(wanted) == 1 and wanted[0]["data"]["what"] == what
    for n in range(30):
        tick(T0 + (n + 6) * 3 * MIN)
    assert len(created) == 1  # still nothing until the person approves
    assert len([e for e in bus if e["event"] == "todo.approval_wanted"]) == 1

    r = client.post("/api/todo/items/gated/approve", json={})
    assert r.status_code == 200, r.text
    assert len(created) == 2
    prompt = created[1]["prompt"]
    assert (
        'The person approved exactly this one action: "%s". Do that one action '
        "and nothing beyond it" % what
    ) in prompt
    after = r.json()["todo"]
    assert after["approval"]["approved_at"] > 0
    assert after["check"]["state"] == "working"
    # Approving twice is refused; the watcher never starts it again.
    assert client.post("/api/todo/items/gated/approve", json={}).status_code == 409
    for n in range(10):
        tick(T0 + (n + 50) * 3 * MIN)
    assert len(created) == 2


def test_live_waits_for_the_deploy_delay(files, created, prs):  # proof e
    files.write([_item(wait=_wait("live", delay_min=5))])
    merged = T0 + 10 * MIN
    prs.set(PR, "MERGED", merged_at=merged)
    out = tick(merged + 4 * MIN)
    assert out["met"] == [] and created == []
    assert files.get("w1")["wait"]["state"] == "waiting"
    out = tick(merged + 5 * MIN)
    assert out["met"] == ["w1"] and len(created) == 1
    assert "live from" in files.get("w1")["wait"]["seen"]


def test_live_without_a_delay_uses_the_deploy_delay_setting(
    files, created, prs, monkeypatch
):
    monkeypatch.setattr(waits, "_deploy_delay_min", lambda: 20.0)
    files.write([_item(wait=_wait("live"))])
    prs.set(PR, "MERGED", merged_at=T0)
    assert tick(T0 + 19 * MIN)["met"] == []
    assert tick(T0 + 20 * MIN)["met"] == ["w1"]


def test_a_time_wait(files, created, prs):
    at = "2027-01-04T09:00"
    files.write([_item(wait=_wait("time", at=at))])
    epoch = store.due_epoch({"due": at})
    assert tick(epoch - MIN)["met"] == []
    assert tick(epoch)["met"] == ["w1"] and len(created) == 1
    assert prs.reads == []


def test_closed_unmerged_needs_you_once(files, created, prs, bus):  # proof f
    files.write([_item(wait=_wait())])
    prs.set(PR, "CLOSED")
    for n in range(20):
        tick(T0 + n * 3 * MIN)
    item = files.get("w1")
    assert created == []
    assert item["wait"]["state"] == "waiting"
    assert item["wait"]["error"] == "closed without merging"
    assert item["kind"] == "needs_you"
    lines = [m["text"] for m in item["thread"] if "closed without merging" in m["text"]]
    assert lines == ["Still waiting: the PR was closed without merging. It needs you."]
    assert store.counts([item])["needs_you"] == 1  # the person's now
    # Reopened and merged later: the wait goes on and fires once.
    prs.set(PR, "MERGED", merged_at=T0 + 100 * MIN)
    tick(T0 + 103 * MIN)
    assert len(created) == 1


def test_a_stuck_check_times_out_to_needs_you(files, created, prs, bus):  # proof h
    started = T0
    files.write(
        [
            _item(
                "stuck",
                "Confirm the board loads",
                check={"session": "zz-gone", "state": "working", "at": started},
            )
        ]
    )
    assert tick(started + 179 * MIN)["stopped"] == []
    assert files.get("stuck")["check"]["state"] == "working"
    out = tick(started + 181 * MIN)
    assert out["stopped"] == ["stuck"]
    item = files.get("stuck")
    assert item["check"]["state"] == "stopped" and item["kind"] == "needs_you"
    assert item["thread"][-1]["text"].startswith("The check never reported")
    checked = [e for e in bus if e["event"] == "todo.checked"]
    assert len(checked) == 1 and checked[0]["data"]["state"] == "stopped"
    tick(started + 200 * MIN)
    assert len([e for e in bus if e["event"] == "todo.checked"]) == 1


def test_an_orphan_after_a_crash_becomes_needs_you_once(files, created, prs, bus):
    """The server went down between the flip to met and the start: the
    item is marked with the reason, once, and nothing starts late."""
    files.write([_item(wait=_wait())])
    claimed = store.wait_met("w1", T0, "PR #3931 merged 14:02", T0)
    assert claimed is not None and claimed[1] == "check"  # start never called
    saved = files.todos.read_text(encoding="utf-8")  # a restart: reload
    waits.reset()
    files.todos.write_text(saved, encoding="utf-8")
    prs.set(PR, "MERGED", merged_at=T0)
    stopped = []
    for n in range(20):
        stopped += tick(T0 + (n + 6) * MIN)["stopped"]
    assert created == []  # 0 checks started
    assert stopped == ["w1"]
    item = files.get("w1")
    assert item["kind"] == "needs_you"
    assert item["check"]["state"] == "stopped"
    assert item["check"]["error"] == store.ORPHAN_ERROR
    assert store.ORPHAN_ERROR == "the check didn't start (the server restarted)"
    lines = [m["text"] for m in item["thread"] if store.ORPHAN_ERROR in m["text"]]
    assert len(lines) == 1 and lines[0].startswith("Ready: PR #3931 merged 14:02")
    checked = [e for e in bus if e["event"] == "todo.checked"]
    assert len(checked) == 1 and checked[0]["data"]["state"] == "stopped"
    assert store.counts([item])["needs_you"] == 1


def test_a_met_item_four_minutes_old_is_left_alone(files, created, prs):
    files.write([_item(wait=_wait(state="met", met_at=T0, seen="PR #3931 merged"))])
    for s in range(0, 4 * 60 + 1, 30):
        assert tick(T0 + s)["stopped"] == []
    item = files.get("w1")
    assert "check" not in item and item.get("kind") != "needs_you"
    assert created == []


def test_a_met_item_awaiting_approval_is_never_an_orphan(files, created, prs):
    met = _wait(state="met", met_at=T0, seen="PR #3931 merged")
    files.write(
        [
            _item("ask", wait=met, approval={"what": "publish it"}),
            _item("no", wait=met, approval={"what": "publish it", "declined_at": T0}),
        ]
    )
    for n in range(20):
        assert tick(T0 + (n + 6) * 10 * MIN)["stopped"] == []
    assert all("check" not in i for i in store.list_items())
    assert created == []


def test_a_met_item_with_a_working_check_is_left_alone(files, created, prs):
    files.write(
        [
            _item(
                wait=_wait(state="met", met_at=T0, seen="PR #3931 merged"),
                check={"session": "zz-checker", "state": "working", "at": T0},
            )
        ]
    )
    for n in range(20):
        assert tick(T0 + (n + 6) * MIN)["stopped"] == []
    item = files.get("w1")
    assert item["check"]["state"] == "working" and item.get("kind") != "needs_you"
    assert created == []


def test_an_approved_met_item_without_a_check_is_an_orphan(files, created, prs):
    files.write(
        [
            _item(
                wait=_wait(state="met", met_at=T0, seen="approved early"),
                approval={"what": "publish it", "approved_at": T0},
            )
        ]
    )
    assert tick(T0 + 6 * MIN)["stopped"] == ["w1"]
    assert files.get("w1")["check"]["error"] == store.ORPHAN_ERROR
    assert created == []


def test_one_read_per_pr_per_two_minutes_shared_across_items(files, created, prs):
    files.write(
        [
            _item("a", wait=_wait()),
            _item("b", wait=_wait()),
            _item("c", wait=_wait(pr_url=PR2)),
        ]
    )
    for s in range(0, 120, 10):
        tick(T0 + s)
    assert prs.reads.count(PR) == 1 and prs.reads.count(PR2) == 1
    tick(T0 + 120)
    assert prs.reads.count(PR) == 2


def test_no_waiting_items_means_no_reads(files, created, prs):
    files.write([_item(wait=_wait(state="cancelled"))])
    for n in range(10):
        tick(T0 + n * 3 * MIN)
    assert prs.reads == [] and created == []


def test_a_read_error_is_recorded_not_met(files, created, monkeypatch):
    async def broken(url):
        return {"error": "can't read the PR: no GitHub login (gh or a token)"}

    monkeypatch.setattr(waits, "fetch_pr", broken)
    files.write([_item(wait=_wait())])
    tick(T0)
    item = files.get("w1")
    assert (
        item["wait"]["state"] == "waiting"
        and "no GitHub login" in item["wait"]["error"]
    )
    assert item.get("kind") != "needs_you" and created == []


def test_a_failed_start_is_written_on_the_item_once(files, prs, monkeypatch):
    calls = []

    async def failing(payload, **kw):
        calls.append(payload)
        return 503, {"error": "memory is critical"}

    monkeypatch.setattr(session_create, "create_result", failing)
    files.write([_item(wait=_wait())])
    prs.set(PR, "MERGED", merged_at=T0)
    for n in range(10):
        tick(T0 + n * 3 * MIN)
    assert len(calls) == 1  # no retry loop
    item = files.get("w1")
    assert item["check"]["state"] == "stopped" and item["kind"] == "needs_you"
    assert "memory is critical" in item["check"]["error"]
    assert "memory is critical" in item["thread"][-1]["text"]


def test_done_or_deleted_cancels_the_wait(files, created, prs, client):
    files.write([_item("x", wait=_wait()), _item("y", wait=_wait())])
    client.patch("/api/todo/items/x", json={"done": True})
    assert client.delete("/api/todo/items/y").status_code == 200
    assert files.get("x")["wait"]["state"] == "cancelled"
    hist = client.get("/api/todo/history").json()["history"]
    assert next(h for h in hist if h["id"] == "y")["wait"]["state"] == "cancelled"
    prs.set(PR, "MERGED", merged_at=T0)
    for n in range(5):
        tick(T0 + n * 3 * MIN)
    assert created == []


# --------------------------------------------------------------------------- #
# Counts
# --------------------------------------------------------------------------- #
def test_a_waiting_item_is_not_needs_you(files):
    items = [
        _item("w", kind="needs_you", wait=_wait()),
        _item(
            "m",
            kind="needs_you",
            wait=_wait(state="met"),
            check={"session": "s", "state": "working", "at": T0},
        ),
        _item("e", kind="needs_you", wait=_wait(error="closed without merging")),
        _item(
            "n",
            kind="needs_you",
            wait=_wait(),
            check={"session": "s", "state": "needs_you", "at": T0},
        ),
        _item("p", kind="needs_you"),
    ]
    files.write(items)
    c = store.counts(store.list_items())
    assert c == {"open": 5, "needs_you": 3, "high": 0, "waiting": 1}
    badge = store.badge()
    assert badge["waiting"] == 1 and badge["needs_you"] == 3
    assert "1 waiting" in badge["title"]


# --------------------------------------------------------------------------- #
# The routes
# --------------------------------------------------------------------------- #
def test_set_replace_and_cancel_a_wait(files, client):
    files.write([_item("x", pr_url=PR)])
    r = client.post("/api/todo/items/x/wait", json={"on": "pr_merged"})
    assert r.status_code == 200, r.text
    wait = r.json()["todo"]["wait"]
    assert wait["pr_url"] == PR and wait["state"] == "waiting" and wait["since"] > 0
    r = client.post(
        "/api/todo/items/x/wait",
        json={
            "on": "live",
            "pr_url": PR2,
            "delay_min": 15,
            "approval": {"what": "publish it"},
        },
    )
    todo = r.json()["todo"]
    assert todo["wait"]["on"] == "live" and todo["wait"]["delay_min"] == 15
    assert todo["wait"]["pr_url"] == PR2 and todo["approval"] == {"what": "publish it"}
    r = client.post("/api/todo/items/x/wait", json={"cancel": True})
    assert r.json()["todo"]["wait"]["state"] == "cancelled"
    assert (
        client.post("/api/todo/items/nope/wait", json={"on": "pr_merged"}).status_code
        == 404
    )


@pytest.mark.parametrize(
    "body",
    [
        {"on": "pr_merged"},  # no PR on the item or the body
        {"on": "live"},
        {"on": "time"},  # no at
        {"on": "time", "at": "next week"},
        {"on": "soon"},
        {"on": "pr_merged", "pr_url": PR, "delay_min": 5},  # delay is for live
        {"on": "live", "pr_url": PR, "delay_min": -1},
        {"on": "pr_merged", "pr_url": PR, "approval": {"what": ""}},
    ],
)
def test_a_wait_missing_what_it_needs_is_a_400(files, client, body):
    files.write([_item("x")])
    r = client.post("/api/todo/items/x/wait", json=body)
    assert r.status_code == 400, r.text
    assert "wait" not in files.get("x")


def test_add_and_patch_accept_a_wait(files, client):
    r = client.post(
        "/api/todo/items",
        json={
            "text": "Confirm the cron fires",
            "pr_url": PR,
            "wait": {"on": "pr_merged"},
            "approval": {"what": "rerun the producers on production"},
        },
    )
    assert r.status_code == 200, r.text
    added = r.json()["added"][0]
    assert added["wait"]["pr_url"] == PR and added["wait"]["state"] == "waiting"
    assert added["approval"] == {"what": "rerun the producers on production"}
    assert r.json()["counts"]["waiting"] == 1
    bad = client.post("/api/todo/items", json={"text": "x", "wait": {"on": "live"}})
    assert bad.status_code == 400 and "pr_url" in bad.json()["error"]
    tid = added["id"]
    r = client.patch(
        "/api/todo/items/" + tid,
        json={"wait": {"on": "time", "at": "2027-01-04T09:00"}},
    )
    assert r.status_code == 200 and r.json()["todo"]["wait"]["on"] == "time"
    r = client.patch("/api/todo/items/" + tid, json={"wait": ""})
    assert "wait" not in r.json()["todo"]


def test_approve_before_it_happened_is_a_409_unless_now(files, client, created):
    files.write([_item("g", wait=_wait(), approval={"what": "publish it"})])
    r = client.post("/api/todo/items/g/approve", json={})
    assert r.status_code == 409 and created == []
    r = client.post("/api/todo/items/g/approve", json={"now": True})
    assert r.status_code == 200, r.text
    assert len(created) == 1
    todo = r.json()["todo"]
    assert todo["wait"]["state"] == "met" and todo["approval"]["approved_at"] > 0
    assert client.post("/api/todo/items/zz/approve", json={}).status_code == 404
    files.write([_item("plain")])
    assert client.post("/api/todo/items/plain/approve", json={}).status_code == 409


def test_decline_leaves_it_the_persons(files, client, created, prs):
    files.write(
        [_item("g", kind="needs_you", wait=_wait(), approval={"what": "publish it"})]
    )
    r = client.post("/api/todo/items/g/decline")
    assert r.status_code == 200
    todo = r.json()["todo"]
    assert todo["approval"]["declined_at"] > 0 and todo["done"] is False
    assert todo["wait"]["state"] == "cancelled"
    prs.set(PR, "MERGED", merged_at=T0)
    tick(T0 + MIN)
    assert created == []
    assert client.post("/api/todo/items/g/approve", json={}).status_code == 200
    assert client.post("/api/todo/items/g/decline").status_code == 409


def test_the_list_carries_a_suggest_only_where_it_applies(files, client):
    files.write(
        [
            _item("s", "Deploy the board to production once its PR merges", pr_url=PR),
            _item("w", "Deploy the board once its PR merges", wait=_wait()),
            {"id": "d", "text": "Deploy it once it merges", "done": True},
            _item("p", "Ask Dana: is the notice subject fine"),
        ]
    )
    todos = {t["id"]: t for t in client.get("/api/todo").json()["todos"]}
    assert todos["s"]["suggest"] == {
        "on": "pr_merged",
        "approval": True,
        "pr_url": PR,
        "why": todos["s"]["suggest"]["why"],
    }
    assert all("suggest" not in todos[k] for k in ("w", "d", "p"))
    assert "suggest" not in json.loads(files.todos.read_text())[0]  # never stored


# --------------------------------------------------------------------------- #
# The PR read by URL (github_pr.pr_by_url): gh, then REST — both stubbed
# --------------------------------------------------------------------------- #
def test_pr_by_url_falls_back_to_rest(monkeypatch):
    from backend.web.core import github_pr as G

    monkeypatch.setattr(G.shutil, "which", lambda name: None)  # no gh

    async def token():
        return "t0ken"

    seen = []

    async def request(method, path, *, token, params=None, body=None):
        seen.append(path)
        return 200, {
            "state": "closed",
            "merged_at": "2026-12-16T14:02:00Z",
            "number": 3931,
        }

    monkeypatch.setattr(G, "api_token", token)
    monkeypatch.setattr(G, "_request", request)
    got = asyncio.run(G.pr_by_url(PR))
    assert got["state"] == "MERGED" and got["number"] == 3931 and got["merged_at"] > 0
    assert seen == ["/repos/acme/widgets/pulls/3931"]

    async def closed(method, path, *, token, params=None, body=None):
        return 200, {"state": "closed", "merged_at": None, "number": 3931}

    monkeypatch.setattr(G, "_request", closed)
    assert asyncio.run(G.pr_by_url(PR))["state"] == "CLOSED"

    async def missing(method, path, *, token, params=None, body=None):
        return 404, {"message": "Not Found"}

    monkeypatch.setattr(G, "_request", missing)
    assert "Not Found" in asyncio.run(G.pr_by_url(PR))["error"]
    assert "not a GitHub" in asyncio.run(G.pr_by_url("https://example.com/x"))["error"]

    async def no_token():
        return ""

    monkeypatch.setattr(G, "api_token", no_token)
    assert "no GitHub login" in asyncio.run(G.pr_by_url(PR))["error"]


def test_pr_by_url_asks_gh_first(monkeypatch):
    import subprocess

    from backend.web.core import github_pr as G

    monkeypatch.setattr(G.shutil, "which", lambda name: "/usr/bin/gh")
    calls = []

    def run(argv, **kw):
        calls.append(argv)
        out = '{"state": "MERGED", "mergedAt": "2026-12-16T14:02:00Z", "number": 7}'
        return subprocess.CompletedProcess(argv, 0, stdout=out, stderr="")

    async def no_rest(*a, **k):
        raise AssertionError("REST must not be asked when gh answered")

    monkeypatch.setattr(G.subprocess, "run", run)
    monkeypatch.setattr(G, "_request", no_rest)
    got = asyncio.run(G.pr_by_url(PR))
    assert got == {"state": "MERGED", "merged_at": got["merged_at"], "number": 7}
    assert calls[0][1:4] == ["pr", "view", PR]
