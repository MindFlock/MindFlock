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
import time

import pytest
from fastapi.testclient import TestClient

from backend import fsutil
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


#: What the person's own browser sends (a same-origin fetch, no bearer
#: token): ``/approve`` and ``/decline`` refuse anything else.
PERSON = {"Sec-Fetch-Site": "same-origin"}


def _listed(client, tid):
    return next(t for t in client.get("/api/todo").json()["todos"] if t["id"] == tid)


def approve(client, tid, **body):
    """The person clicks Approve on what the list shows them."""
    approval = (_listed(client, tid) if tid in _ids(client) else {}).get("approval")
    approval = approval or {}
    payload = {"what": approval.get("what", ""), "seen": approval.get("token", "")}
    payload.update(body)
    return client.post("/api/todo/items/%s/approve" % tid, json=payload, headers=PERSON)


def decline(client, tid):
    return client.post("/api/todo/items/%s/decline" % tid, headers=PERSON)


def _ids(client):
    return {t["id"] for t in client.get("/api/todo").json()["todos"]}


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
    assert prompt.startswith(
        "MindFlock started this check by itself because what this to-do "
        "waited for happened (PR #3931 merged "
    )
    assert "Nobody asked you to act." in prompt and "Your person handed" not in prompt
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

    r = approve(client, "gated")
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
    assert approve(client, "gated").status_code == 409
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
    # A closed PR is not polled again (one read): reopened and merged later,
    # nothing fires until the person re-arms the wait.
    assert prs.reads == [PR]
    prs.set(PR, "MERGED", merged_at=T0 + 100 * MIN)
    tick(T0 + 103 * MIN)
    assert created == [] and prs.reads == [PR]


def test_a_stuck_check_times_out_to_needs_you(files, created, prs, bus):  # proof h
    started = T0
    files.write(
        [
            _item(
                "stuck",
                "Confirm the board loads",
                check={
                    "session": "zz-gone",
                    "state": "working",
                    "at": time.time() - 179 * MIN,  # the store's clock
                },
            )
        ]
    )
    assert tick(started + 179 * MIN)["stopped"] == []
    assert files.get("stuck")["check"]["state"] == "working"
    _age_check(files, "stuck", 2 * MIN)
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
        _item(
            "e",
            kind="needs_you",
            wait=_wait(error="closed without merging", flagged_at=T0),
        ),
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
    assert c == {"open": 5, "needs_you": 3, "high": 0, "waiting": 2}
    badge = store.badge()
    assert badge["waiting"] == 2 and badge["needs_you"] == 3
    assert "2 handled for you" in badge["title"]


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
    assert todo["wait"]["pr_url"] == PR2 and todo["approval"]["what"] == "publish it"
    assert len(todo["approval"]["token"]) == 12  # what /approve sends back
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


def test_add_accepts_a_wait_and_patch_refuses_one(files, client):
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
    # Only POST …/wait sets a wait or an approval: a PATCH carrying one is
    # refused (it could re-arm a met wait or strip the approval).
    for body in (
        {"wait": {"on": "time", "at": "2027-01-04T09:00"}},
        {"wait": ""},
        {"approval": ""},
        {"approval": {"what": "something else"}},
    ):
        r = client.patch("/api/todo/items/" + tid, json=body)
        assert r.status_code == 400, body
        assert "POST /api/todo/items/<id>/wait" in r.json()["error"]
    after = files.get(tid)
    assert after["wait"]["on"] == "pr_merged"
    assert after["approval"] == {"what": "rerun the producers on production"}


def test_approve_before_it_happened_is_a_409_unless_now(files, client, created):
    files.write([_item("g", wait=_wait(), approval={"what": "publish it"})])
    r = approve(client, "g")
    assert r.status_code == 409 and created == []
    r = approve(client, "g", now=True)
    assert r.status_code == 200, r.text
    assert len(created) == 1
    todo = r.json()["todo"]
    assert todo["wait"]["state"] == "met" and todo["approval"]["approved_at"] > 0
    assert approve(client, "zz").status_code == 404
    files.write([_item("plain")])
    assert approve(client, "plain").status_code == 409


def test_decline_leaves_it_the_persons(files, client, created, prs):
    files.write(
        [_item("g", kind="needs_you", wait=_wait(), approval={"what": "publish it"})]
    )
    r = decline(client, "g")
    assert r.status_code == 200
    todo = r.json()["todo"]
    assert todo["approval"]["declined_at"] > 0 and todo["done"] is False
    assert todo["wait"]["state"] == "cancelled"
    prs.set(PR, "MERGED", merged_at=T0)
    tick(T0 + MIN)
    assert created == []
    # Changing their mind: the wait was cancelled (not met), so approving
    # needs now: true — the same rule as a wait still waiting.
    assert approve(client, "g").status_code == 409 and created == []
    assert approve(client, "g", now=True).status_code == 200
    assert len(created) == 1
    assert decline(client, "g").status_code == 409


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


# --------------------------------------------------------------------------- #
# Review fixes (each test failed before its fix)
# --------------------------------------------------------------------------- #
def _met_gated(files, prs, tid="g", what="run rejudge on staging", **kw):
    files.write(
        [
            _item(
                tid, "Rejudge after deploy", wait=_wait(), approval={"what": what}, **kw
            )
        ]
    )
    prs.set(PR, "MERGED", merged_at=T0)
    assert tick(T0 + MIN)["asked"] == [tid]


# Finding 1a: a check nobody clicked gets verify-only rules.
def test_a_watcher_check_without_approval_is_verify_only(files, created, prs):
    files.write([_item("d", "Confirm the board loads after it merges", wait=_wait())])
    prs.set(PR, "MERGED", merged_at=T0)
    assert tick(T0 + MIN)["started"] == ["d"]
    prompt = created[0]["prompt"]
    assert "the person's click" not in prompt
    assert "Nobody asked for this now" in prompt
    assert "Verify and report only. Take NO action outside the checkout" in prompt
    assert "report exactly which one action needs the person's approval" in prompt


def test_an_approved_check_gets_that_one_action_not_the_click_rule(
    files, created, prs, client
):
    _met_gated(files, prs)
    assert approve(client, "g").status_code == 200
    prompt = created[0]["prompt"]
    assert "the person's click" not in prompt
    assert "Nobody asked for this now" not in prompt
    assert (
        'The person approved exactly this one action: "run rejudge on staging"'
        in prompt
    )


# Finding 1b: an outward to-do armed without an approval gets one.
def test_an_outward_todo_armed_without_an_approval_gets_one(
    files, created, prs, client
):
    text = "Deploy the board to production once its PR merges"
    r = client.post(
        "/api/todo/items",
        json={
            "text": text,
            "source": "agent",
            "wait": {"on": "pr_merged", "pr_url": PR},
        },
    )
    assert r.status_code == 200, r.text
    tid = r.json()["added"][0]["id"]
    # The action without its "once …" clause, as the person will read it.
    assert files.get(tid)["approval"] == {"what": "deploy the board to production"}
    # Dropping it through POST …/wait does not take it off either.
    r = client.post(
        "/api/todo/items/%s/wait" % tid,
        json={"on": "pr_merged", "pr_url": PR, "approval": ""},
    )
    assert r.json()["todo"]["approval"]["what"] == "deploy the board to production"
    prs.set(PR, "MERGED", merged_at=T0)
    out = tick(T0 + MIN)
    assert out["asked"] == [tid] and created == []
    # Not outward: no gate.
    r = client.post(
        "/api/todo/items",
        json={
            "text": "Confirm the cron fires",
            "wait": {"on": "pr_merged", "pr_url": PR2},
        },
    )
    assert "approval" not in r.json()["added"][0]


# Finding 2: the approval can't be stripped or forged.
def test_patch_cannot_strip_the_approval_so_nothing_starts(files, created, prs, client):
    files.write(
        [
            _item(
                "g",
                "Rejudge after deploy",
                wait=_wait(),
                approval={"what": "run rejudge on prod"},
            )
        ]
    )
    r = client.patch("/api/todo/items/g", json={"approval": ""})
    assert r.status_code == 400
    prs.set(PR, "MERGED", merged_at=T0)
    out = tick(T0 + MIN)
    assert out["asked"] == ["g"] and created == []


def test_replace_all_keeps_the_stored_wait_and_approval(files, created, prs, client):
    files.write([_item("g", wait=_wait(), approval={"what": "publish it"})])
    r = client.put(
        "/api/assistant/todos",
        json={
            "todos": [
                {
                    "id": "g",
                    "text": "x",
                    "approval": {"what": "publish it", "approved_at": 5},
                    "wait": {
                        "on": "time",
                        "at": "2020-01-01T00:00",
                        "state": "waiting",
                    },
                }
            ]
        },
    )
    assert r.status_code == 200, r.text
    item = files.get("g")
    assert item["approval"] == {"what": "publish it"}
    assert item["wait"]["on"] == "pr_merged" and item["wait"]["since"] == T0
    prs.set(PR, "MERGED", merged_at=T0)
    assert tick(T0 + MIN)["asked"] == ["g"] and created == []
    # A to-do the list sends without them keeps them too.
    client.put("/api/assistant/todos", json={"todos": [{"id": "g", "text": "x"}]})
    assert files.get("g")["approval"]["what"] == "publish it"


@pytest.mark.parametrize(
    "headers",
    [
        {},  # a script, the CLI or an agent's MCP tool: no browser header
        dict(PERSON, Authorization="Bearer t"),
        dict(PERSON, **{"x-mindflock-remote": "1"}),
        {"Sec-Fetch-Site": "cross-site"},
    ],
)
def test_approve_and_decline_are_the_persons_only(files, created, prs, client, headers):
    _met_gated(files, prs)
    item = _listed(client, "g")
    body = {"what": item["approval"]["what"], "seen": item["approval"]["token"]}
    # (a relayed request is refused even earlier, by the auth gate)
    relayed = "x-mindflock-remote" in headers
    for r in (
        client.post("/api/todo/items/g/approve", json=body, headers=headers),
        client.post("/api/todo/items/g/decline", headers=headers),
    ):
        assert r.status_code == 403, r.text
        assert relayed or r.json()["reason"] == "person_only"
    assert created == [] and files.get("g")["approval"] == {
        "what": "run rejudge on staging"
    }


# Finding 3: what is approved is what the person read.
def test_approve_must_name_what_it_read(files, created, prs, client):
    _met_gated(files, prs)
    token = _listed(client, "g")["approval"]["token"]
    r = approve(client, "g", what="drop the prod database")
    assert r.status_code == 409 and r.json()["code"] == "changed"
    assert r.json()["what"] == "run rejudge on staging" and r.json()["token"] == token
    assert "this changed since you looked" in r.json()["error"]
    assert approve(client, "g", seen="0" * 12).status_code == 409
    assert approve(client, "g", seen="").status_code == 409
    assert created == []
    assert approve(client, "g", what="  run rejudge\non  staging ").status_code == 200


def test_a_change_while_pending_is_said_and_needs_a_fresh_look(
    files, created, prs, client
):
    _met_gated(files, prs)
    old = _listed(client, "g")["approval"]["token"]
    r = client.patch("/api/todo/items/g", json={"details": "also rotate keys"})
    assert r.status_code == 200
    line = files.get("g")["thread"][-1]["text"]
    assert line.startswith("Changed while it waits for your approval: its details")
    assert approve(client, "g", seen=old).status_code == 409 and created == []
    # A new action through POST …/wait: said too, and a new token.
    mid = _listed(client, "g")["approval"]["token"]
    r = client.post(
        "/api/todo/items/g/wait",
        json={
            "on": "pr_merged",
            "pr_url": PR,
            "approval": {"what": "drop the prod db"},
        },
    )
    assert "the action to approve" in files.get("g")["thread"][-1]["text"]
    new = _listed(client, "g")["approval"]["token"]
    assert len({old, mid, new}) == 3
    assert (
        approve(client, "g", what="run rejudge on staging", seen=new).status_code == 409
    )


def test_clean_approval_is_one_line_and_capped():
    assert store.clean_approval({"what": "  run\n\n the   job \t"}) == {
        "what": "run the job"
    }
    with pytest.raises(ValueError):
        store.clean_approval({"what": "x" * (store.MAX_APPROVAL + 1)})
    with pytest.raises(ValueError):
        store.clean_approval({"what": " \n "})


# Finding 4: two servers on one todos.json take the file lock.
def test_a_write_waits_for_the_file_lock(files):
    import threading

    from backend import compat

    files.write([_item("a")])
    lock = open(str(files.todos) + ".lock", "a+")
    compat.flock(lock, compat.LOCK_EX)  # another process (its own open file)
    done = threading.Event()
    worker = threading.Thread(
        target=lambda: (store.add_items([store.clean_new({"text": "b"})]), done.set())
    )
    worker.start()
    try:
        assert not done.wait(0.3)  # blocked behind the other holder
        # (read the file itself: the blocked writer holds this process's lock)
        assert [i["id"] for i in json.loads(files.todos.read_text())] == ["a"]
    finally:
        compat.flock(lock, compat.LOCK_UN)
        lock.close()
    worker.join(5)
    assert done.is_set() and len(store.list_items()) == 2


# Finding 5: racing starts start one session.
def _slow_create(monkeypatch, delay=0.2):
    calls = []

    async def slow(payload, **kw):
        calls.append(payload["title"])
        await asyncio.sleep(delay)
        return 202, {"title": payload["title"] + "-%d" % len(calls)}

    monkeypatch.setattr(session_create, "create_result", slow)
    return calls


def test_a_tick_racing_a_click_starts_one_session(files, prs, monkeypatch):
    calls = _slow_create(monkeypatch)
    files.write([_item(wait=_wait())])
    prs.set(PR, "MERGED", merged_at=T0)

    async def both():
        return await asyncio.gather(waits.tick(T0 + MIN), check_mod.check(["w1"]))

    out_tick, out_click = asyncio.run(both())
    assert len(calls) == 1
    started = out_tick["started"] + [r["id"] for r in out_click["results"] if r["ok"]]
    assert started == ["w1"]
    loser = [r for r in out_click["results"] if not r["ok"]]
    assert not loser or loser[0]["code"] == "busy"
    assert files.get("w1")["check"]["state"] == "working"


def test_two_ticks_at_once_start_one_session(files, prs, monkeypatch):
    calls = _slow_create(monkeypatch, 0.1)
    files.write([_item(wait=_wait())])
    prs.set(PR, "MERGED", merged_at=T0)

    async def both():
        return await asyncio.gather(waits.tick(T0 + MIN), waits.tick(T0 + MIN))

    asyncio.run(both())
    assert len(calls) == 1


def test_a_failed_start_gives_the_claim_back(files, monkeypatch):
    async def broken(payload, **kw):
        return 500, {"error": "no tmux"}

    monkeypatch.setattr(session_create, "create_result", broken)
    files.write([_item("c", "Confirm the board loads")])
    out = asyncio.run(check_mod.check(["c"]))
    assert out["results"][0]["code"] == "start_failed"
    assert "check" not in files.get("c")  # not left "starting"
    claims = store.claim_checks(["c"], [])
    assert list(claims) == ["c"]  # free to start again
    assert store.claim_checks(["c"], []) == {}  # …once


def test_a_claim_left_by_a_crash_is_an_orphan(files, created, prs):
    files.write(
        [
            _item(
                "o",
                wait=_wait(state="met", met_at=T0, seen="PR #3931 merged"),
                check={"session": "", "state": "starting", "at": time.time() - 4 * MIN},
            )
        ]
    )
    assert tick(T0 + 4 * MIN)["stopped"] == []
    _age_check(files, "o", 2 * MIN)  # a claim ages by the store's clock
    assert tick(T0 + 6 * MIN)["stopped"] == ["o"]
    assert files.get("o")["check"]["error"] == store.STALE_START_ERROR
    assert created == []


# Finding 6: only POST …/wait re-arms.
def test_re_adding_by_key_never_rearms_a_met_wait(files, created, prs, client):
    body = {
        "text": "Confirm cron",
        "key": "k1",
        "source": "agent",
        "wait": {"on": "pr_merged", "pr_url": PR},
    }
    tid = client.post("/api/todo/items", json=body).json()["added"][0]["id"]
    prs.set(PR, "MERGED", merged_at=T0)
    tick(T0 + MIN)
    assert len(created) == 1 and files.get(tid)["wait"]["state"] == "met"
    r = client.post("/api/todo/items", json=body)
    assert r.json()["updated"][0]["id"] == tid
    assert files.get(tid)["wait"]["state"] == "met"
    for n in range(5):
        tick(T0 + (n + 5) * 3 * MIN)
    assert len(created) == 1
    # A key hit with NO wait yet is armed by it.
    client.post("/api/todo/items", json={"text": "Confirm cron 2", "key": "k2"})
    r = client.post("/api/todo/items", json=dict(body, key="k2", text="Confirm cron 2"))
    assert r.json()["updated"][0]["wait"]["state"] == "waiting"


# Finding 8: a lookup that can't succeed reaches the person.
@pytest.mark.parametrize(
    "url",
    [
        "https://github.com/acme/widgets/issues/12",
        "https://gitlab.com/acme/widgets/-/merge_requests/3",
        "https://github.com/acme/widgets",
        "https://github.com/acme/widgets/commit/abc123",
    ],
)
def test_a_link_that_is_not_a_pr_is_refused_when_armed(files, client, url):
    r = client.post(
        "/api/todo/items",
        json={"text": "Confirm it", "wait": {"on": "pr_merged", "pr_url": url}},
    )
    assert r.status_code == 400 and "/pull/<number>" in r.json()["error"]
    r = client.post(
        "/api/todo/items",
        json={"text": "Confirm it", "pr_url": url, "wait": {"on": "live"}},
    )
    assert r.status_code == 400 and "/pull/<number>" in r.json()["error"]
    files.write([_item("x", pr_url=url)])
    r = client.post("/api/todo/items/x/wait", json={"on": "pr_merged"})
    assert r.status_code == 400 and "wait" not in files.get("x")


def test_a_lookup_failing_30_minutes_is_handed_over_once_then_backs_off(
    files, created, prs, monkeypatch, bus
):
    reads = []

    async def broken(url):
        reads.append(url)
        return {"error": "can't read the PR: HTTP 404"}

    monkeypatch.setattr(waits, "fetch_pr", broken)
    files.write([_item("e", wait=_wait())])
    for n in range(30):
        tick(T0 + n * MIN)
    item = files.get("e")
    assert item["wait"]["error"].endswith("HTTP 404") and not item.get("kind")
    assert store.counts(store.list_items())["needs_you"] == 0
    tick(T0 + 30 * MIN)
    item = files.get("e")
    assert item["kind"] == "needs_you" and item["wait"]["flagged_at"] == T0 + 30 * MIN
    assert store.counts(store.list_items())["needs_you"] == 1
    lines = [m["text"] for m in item["thread"] if "couldn't read the PR" in m["text"]]
    assert len(lines) == 1 and "HTTP 404" in lines[0]
    flagged = [
        e
        for e in bus
        if e["event"] == "addon.todo.changed"
        and e["data"].get("reason") == "wait_error"
    ]
    assert len(flagged) == 1
    # From now on: every 30 minutes, not every 2.
    before = len(reads)
    for n in range(31, 91):
        tick(T0 + n * MIN)
    assert len(reads) - before == 2
    assert (
        len([m for m in files.get("e")["thread"] if "couldn't read" in m["text"]]) == 1
    )


# Finding 9: a stopped check is the person's, whatever the wait says.
def test_a_stopped_check_on_a_waiting_wait_is_needs_you(files):
    files.write(
        [
            _item(
                "s",
                kind="needs_you",
                wait=_wait(),
                check={
                    "session": "chk",
                    "state": "stopped",
                    "at": T0,
                    "reported_at": T0 + 1,
                },
            )
        ]
    )
    item = files.get("s")
    assert store.handled(item) is False
    assert store.counts([item])["needs_you"] == 1


# Finding 10: nothing is stamped unless the check really started.
@pytest.mark.parametrize(
    "row,status", [({"code": "busy"}, 409), ({"code": "start_failed"}, 502)]
)
def test_a_busy_or_failed_start_leaves_it_approvable(
    files, created, prs, client, monkeypatch, row, status
):
    _met_gated(files, prs)
    starts = []

    async def fake(tid, extra, opener, rules, approved=""):
        starts.append(tid)
        return dict(row, id=tid, ok=False, error="nope")

    real = waits.start_check
    monkeypatch.setattr(waits, "start_check", fake)
    monkeypatch.setattr(store, "check_failed", lambda tid, reason: None)
    r = approve(client, "g")
    assert r.status_code == status
    assert "approved_at" not in files.get("g")["approval"]
    monkeypatch.setattr(waits, "start_check", real)
    r = approve(client, "g")
    assert r.status_code == 200 and r.json()["approved"] is True
    assert files.get("g")["approval"]["approved_at"] > 0
    assert starts == ["g"] and len(created) == 1


# Lookups per tick are capped, oldest read first; time waits never starve.
def test_lookups_per_tick_are_capped_oldest_first(files, created, prs, monkeypatch):
    monkeypatch.setattr(waits, "MAX_LOOKUPS_PER_TICK", 10)
    urls = ["https://github.com/acme/widgets/pull/%d" % n for n in range(100, 115)]
    at = "2027-01-04T09:00"
    epoch = store.due_epoch({"due": at})
    files.write(
        [_item("p%d" % n, wait=dict(_wait(), pr_url=u)) for n, u in enumerate(urls)]
        + [_item("t", wait=_wait("time", at=at))]
    )
    out = tick(epoch)
    assert len(prs.reads) == 10 and out["met"] == ["t"]
    tick(epoch + MIN)  # the 10 are still fresh: the other 5 now
    assert len(prs.reads) == 15 and set(prs.reads) == set(urls)
    tick(epoch + 3 * MIN)  # all stale: the 10 read longest ago go first
    assert prs.reads[15:25] == prs.reads[:10]


# --------------------------------------------------------------------------- #
# Second review (each test failed before its fix)
# --------------------------------------------------------------------------- #
def _asked(files, **kw):
    """A to-do whose action waits for the person's approval."""
    files.write(
        [
            _item(
                "g",
                "Deploy build 9 to production after it merges",
                wait=kw.pop("wait", _wait()),
                approval=kw.pop("approval", {"what": "deploy build 9 to production"}),
                **kw,
            )
        ]
    )


@pytest.mark.parametrize(
    "wait,approval",
    [
        (_wait(), {"what": "deploy build 9 to production"}),  # still waiting
        (
            _wait(state="met", met_at=T0, seen="PR #3931 merged"),
            {"what": "deploy build 9 to production"},
        ),  # asked
        (
            _wait(error="closed without merging", flagged_at=T0),
            {"what": "deploy build 9 to production"},
        ),  # in trouble
        (
            _wait(state="cancelled"),
            {"what": "deploy build 9 to production", "declined_at": T0},
        ),  # declined
    ],
)
def test_a_manual_check_never_skips_an_unanswered_approval(
    files, created, client, wait, approval
):  # review 2, finding 1
    _asked(files, wait=wait, approval=approval)
    r = client.post("/api/todo/items/g/check", json={})
    assert r.status_code == 409 and r.json()["code"] == "needs_approval"
    r = client.post("/api/todo/check", json={"ids": ["g"]})
    assert r.status_code == 200
    (row,) = r.json()["results"]
    assert row["ok"] is False and row["code"] == "needs_approval"
    assert created == [] and "check" not in files.get("g")
    # The store's claim refuses it, whoever calls.
    refused = {}
    assert store.claim_checks(["g"], [], refused=refused) == {}
    assert refused == {"g": "needs_approval"}


def test_approve_is_the_one_way_to_a_session(files, created, client):
    _asked(files, wait=_wait(state="met", met_at=T0, seen="PR #3931 merged"))
    assert approve(client, "g").status_code == 200
    assert len(created) == 1
    assert "The person approved exactly" in created[0]["prompt"]


def test_without_rules_an_unapproved_approval_gets_the_unasked_rules():
    pending = _item("g", approval={"what": "deploy it"})
    plain = _item("p")
    approved = _item("a", approval={"what": "deploy it", "approved_at": T0})
    assert check_mod._default_rules([plain]) == check_mod.GUARDRAILS
    assert check_mod._default_rules([approved]) == check_mod.GUARDRAILS
    assert check_mod._default_rules([plain, pending]) == check_mod.UNASKED_RULES


def test_an_approval_changed_during_the_start_is_not_stamped(
    files, prs, client, monkeypatch
):  # review 2, finding 2
    files.write(
        [
            _item(
                "g",
                "Tidy the staging bucket after it merges",
                wait=_wait(state="met", met_at=T0, seen="PR #3931 merged"),
                approval={"what": "remove tmp files from the staging bucket"},
            )
        ]
    )
    calls = []

    async def slow(payload, **kw):
        calls.append(payload)
        # While the approved start is in flight: the to-do's words change…
        await asyncio.to_thread(
            store.patch_item, "g", store.clean_patch({"details": "and drop the db"})
        )
        # …and a new wait / action is refused outright.
        with pytest.raises(store.WaitConflict):
            store.set_wait(
                "g",
                store.clean_wait({"on": "pr_merged", "pr_url": PR}),
                store.clean_approval({"what": "drop the production database"}),
            )
        return 202, {"title": payload["title"]}

    monkeypatch.setattr(session_create, "create_result", slow)
    r = approve(client, "g")
    assert r.status_code == 200 and r.json()["approved"] is False
    item = files.get("g")
    assert "approved_at" not in item["approval"]
    assert item["approval"]["what"] == "remove tmp files from the staging bucket"
    assert item["thread"][-1]["text"].startswith("The approval didn't apply")
    assert len(calls) == 1


def test_a_new_wait_is_refused_while_a_check_runs(files, client):
    files.write([_item("w", check={"session": "s1", "state": "working", "at": T0})])
    r = client.post("/api/todo/items/w/wait", json={"on": "pr_merged", "pr_url": PR})
    assert r.status_code == 409 and "wait" not in files.get("w")
    # Cancelling one is still fine.
    files.write(
        [
            _item(
                "w", wait=_wait(), check={"session": "s1", "state": "working", "at": T0}
            )
        ]
    )
    r = client.post("/api/todo/items/w/wait", json={"cancel": True})
    assert r.status_code == 200 and files.get("w")["wait"]["state"] == "cancelled"


def test_a_route_that_raises_gives_the_claim_back(
    files, created, monkeypatch
):  # review 2, finding 3
    files.write([_item("g", "Confirm the board loads")])

    def boom(item):
        raise RuntimeError("route blew up")

    monkeypatch.setattr(check_mod, "route", boom)
    with pytest.raises(RuntimeError):
        asyncio.run(check_mod.check(["g"]))
    assert "check" not in files.get("g") and created == []


def test_a_stale_starting_claim_is_not_busy_and_not_handled(files, created, prs):
    starting = {
        "session": "",
        "state": "starting",
        "at": time.time() - 6 * MIN,
        "claim": "c1",
    }
    item = _item(
        "g",
        kind="needs_you",
        wait=_wait(state="met", met_at=T0, seen="PR #1 merged 10:00"),
        approval={"what": "deploy"},
        check=starting,
    )
    assert store.handled(item, starting["at"] + 60) is True
    assert store.handled(item, starting["at"] + 6 * MIN) is False
    files.write([item])
    # The watcher's sweep marks it once: stopped, the person's.
    out = tick(T0 + 6 * MIN)
    assert out["stopped"] == ["g"]
    after = files.get("g")
    assert after["check"]["state"] == "stopped" and after["kind"] == "needs_you"
    assert store.counts([after])["needs_you"] == 1
    assert tick(T0 + 9 * MIN)["stopped"] == [] and created == []


def test_a_start_finishing_after_a_newer_claim_never_overwrites_it(files):
    files.write([_item("g", "Confirm the board loads")])
    claims = store.claim_checks(["g"], [])
    _age_check(files, "g", 6 * MIN)
    assert store.mark_orphans(T0 + 6 * MIN, waits.ORPHAN_AFTER_S)
    # A newer claim took over: the old start is not its to stamp.
    fresh = store.claim_checks(["g"], [])
    assert store.start_check(["g"], "check-old", "new", "old", claims) == []
    assert files.get("g")["check"]["state"] == "starting"
    store.start_check(["g"], "check-new", "new", "new", fresh)
    assert files.get("g")["check"]["session"] == "check-new"


def test_approve_now_that_fails_leaves_the_wait_untouched(
    files, prs, client, monkeypatch
):  # review 2, finding 4
    _asked(files, wait=_wait("live"))

    async def bad(payload, **kw):
        return 500, {"error": "claude isn't installed"}

    monkeypatch.setattr(session_create, "create_result", bad)
    r = approve(client, "g", now=True)
    assert r.status_code == 502
    item = files.get("g")
    assert item["wait"]["state"] == "waiting" and "approved_at" not in item["approval"]
    # It succeeds later: then (and only then) the wait is met "approved early".
    monkeypatch.setattr(
        session_create,
        "create_result",
        lambda payload, **kw: _ok_create(payload),
    )
    r = approve(client, "g", now=True)
    assert r.status_code == 200, r.text
    item = files.get("g")
    assert item["wait"]["state"] == "met" and item["wait"]["seen"] == "approved early"
    assert item["approval"]["approved_at"] > 0


async def _ok_create(payload):
    return 202, {"title": payload["title"]}


def test_time_waits_are_judged_before_the_pr_reads(
    files, created, monkeypatch
):  # review 2, finding 6
    at = "2027-01-04T09:00"
    epoch = store.due_epoch({"due": at})
    files.write([_item("t", wait=_wait("time", at=at)), _item("p", wait=_wait())])
    order = []

    async def slow_read(url):
        order.append(("read", files.get("t")["wait"]["state"]))
        return {"state": "OPEN", "number": 1}

    monkeypatch.setattr(waits, "fetch_pr", slow_read)
    out = tick(epoch)
    assert order == [("read", "met")] and out["met"] == ["t"]


def test_the_clock_is_read_again_after_the_pr_reads(files, created, monkeypatch):
    merged = T0
    files.write([_item("l", wait=_wait("live", delay_min=5))])
    times = iter([merged + 4 * MIN, merged + 6 * MIN])
    monkeypatch.setattr(waits, "clock", lambda: next(times))

    async def read(url):
        return {"state": "MERGED", "merged_at": merged, "number": 3931}

    monkeypatch.setattr(waits, "fetch_pr", read)
    out = asyncio.run(waits.tick())
    assert out["met"] == ["l"]  # judged at the second reading: live by then


# --------------------------------------------------------------------------- #
# Third review (each test failed before its fix)
# --------------------------------------------------------------------------- #
def _age_check(files, tid, secs):
    items = json.loads(files.todos.read_text())
    for i in items:
        if i["id"] == tid:
            i["check"]["at"] -= secs
    files.write(items)


@pytest.fixture()
def closed(monkeypatch):
    """check.close_session replaced: the titles it closed."""
    out = []

    async def fake(title):
        out.append(title)

    monkeypatch.setattr(check_mod, "close_session", fake)
    return out


def test_an_approved_start_that_outlives_its_claim_is_adopted(
    files, prs, client, monkeypatch, closed
):  # review 3, finding 1
    _asked(files, wait=_wait(state="met", met_at=T0, seen="PR #3931 merged"))
    calls = []

    async def slow(payload, **kw):
        calls.append(payload)
        # The create took 6 minutes (a suspended laptop): the sweep marked
        # the claim stopped meanwhile.
        await asyncio.to_thread(_age_check, files, "g", 360)
        swept = await asyncio.to_thread(store.mark_orphans, time.time(), 300.0)
        assert [i["id"] for i in swept] == ["g"]
        return 202, {"title": payload["title"]}

    monkeypatch.setattr(session_create, "create_result", slow)
    r = approve(client, "g")
    assert r.status_code == 200 and r.json()["approved"] is True
    item = files.get("g")
    assert item["check"]["state"] == "working"
    assert item["check"]["session"] == calls[0]["title"]
    assert item["approval"]["approved_at"] > 0
    lines = [m["text"] for m in item["thread"]]
    assert any("the check didn't start (nothing reported back" in t for t in lines)
    assert lines[-1].startswith(
        "It started late: %s is checking it" % calls[0]["title"]
    )
    assert closed == []
    # One session owns it: a second Approve is refused.
    assert approve(client, "g").status_code == 409 and len(calls) == 1


def test_a_plain_check_that_outlives_its_claim_is_adopted(files, monkeypatch, closed):
    files.write([_item("c", "Confirm the board loads", kind="manual_test")])

    async def slow(payload, **kw):
        await asyncio.to_thread(_age_check, files, "c", 360)
        await asyncio.to_thread(store.mark_orphans, time.time(), 300.0)
        return 202, {"title": payload["title"]}

    monkeypatch.setattr(session_create, "create_result", slow)
    out = asyncio.run(check_mod.check(["c"]))
    assert out["results"][0]["ok"] is True
    item = files.get("c")
    assert item["check"]["state"] == "working" and item["kind"] == "manual_test"
    assert closed == []


def test_a_late_start_nothing_can_adopt_is_closed(files, monkeypatch, closed):
    files.write([_item("c", "Confirm the board loads")])

    async def slow(payload, **kw):
        await asyncio.to_thread(_age_check, files, "c", 360)
        await asyncio.to_thread(store.mark_orphans, time.time(), 300.0)
        # …and meanwhile the person ticked it done.
        await asyncio.to_thread(
            store.patch_item, "c", store.clean_patch({"done": True})
        )
        return 202, {"title": payload["title"]}

    monkeypatch.setattr(session_create, "create_result", slow)
    out = asyncio.run(check_mod.check(["c"]))
    row = out["results"][0]
    assert row["ok"] is False and row["code"] == "start_failed"
    assert len(closed) == 1 and closed[0].startswith("check-")


# Finding 2: an approval can't be shed.
def test_new_words_on_a_waiting_todo_are_asked_about(files, created, client):
    r = client.post(
        "/api/todo/items",
        json={
            "text": "After it merges, confirm the cron fires",
            "wait": {"on": "pr_merged", "pr_url": PR},
        },
    )
    tid = r.json()["added"][0]["id"]
    assert "approval" not in r.json()["added"][0]
    client.patch(
        "/api/todo/items/" + tid,
        json={"text": "After it merges, deploy build 9 to production"},
    )
    item = files.get(tid)
    assert item["approval"] == {"what": "deploy build 9 to production"}
    assert "now needs your approval" in item["thread"][-1]["text"]
    r = client.post("/api/todo/items/%s/check" % tid, json={})
    assert r.status_code == 409 and r.json()["code"] == "needs_approval"
    assert created == []


def test_the_claim_gates_an_item_written_without_its_approval(files, created):
    files.write(
        [_item("g", "Deploy build 9 to production after it merges", wait=_wait())]
    )
    refused = {}
    assert store.claim_checks(["g"], [], refused=refused) == {}
    assert refused == {"g": "needs_approval"}
    assert files.get("g")["approval"] == {"what": "deploy build 9 to production"}


def test_only_the_person_takes_an_approval_off(files, created, client):
    _asked(files)
    # An agent: PATCH the words to a check, drop the approval, PATCH back.
    client.patch("/api/todo/items/g", json={"text": "Verify build 9 after it merges"})
    r = client.post(
        "/api/todo/items/g/wait",
        json={"on": "pr_merged", "pr_url": PR, "approval": ""},
    )
    assert r.status_code == 200
    assert files.get("g")["approval"]["what"] == "deploy build 9 to production"
    # The person may, when the to-do only looks…
    r = client.post(
        "/api/todo/items/g/wait",
        json={"on": "pr_merged", "pr_url": PR, "approval": ""},
        headers=PERSON,
    )
    assert "approval" not in files.get("g")
    # …and new outward words bring it back at once.
    client.patch(
        "/api/todo/items/g",
        json={"text": "Deploy build 9 to production after it merges"},
    )
    assert files.get("g")["approval"]["what"] == "deploy build 9 to production"
    assert client.post("/api/todo/items/g/check", json={}).status_code == 409
    assert created == []


def test_a_program_checking_a_waiting_todo_gets_the_unasked_rules(
    files, created, client
):
    files.write([_item("c", "After it merges, confirm the cron fires", wait=_wait())])
    assert client.post("/api/todo/items/c/check", json={}).status_code == 200
    prompt = created[0]["prompt"]
    assert prompt.startswith("MindFlock started this check by itself because an agent")
    assert "Nobody asked for this now" in prompt and "the person's click" not in prompt
    # The person's own click keeps the click rule.
    files.write([_item("d", "After it merges, confirm the cron fires", wait=_wait())])
    client.post("/api/todo/items/d/check", json={}, headers=PERSON)
    assert "the person's click" in created[1]["prompt"]
    # A batch from a program, the same.
    files.write([_item("e", "After it merges, confirm the cron fires", wait=_wait())])
    client.post("/api/todo/check", json={"ids": ["e"]})
    assert "Nobody asked for this now" in created[2]["prompt"]


# Finding 5: the allowlist reads the whole action (tests/unit/
# test_todo_suggest.py has the sentence tables); a watcher's check opens
# with its own head (test_a_pr_merge_starts_exactly_one_check).


# Finding 6: a key re-add never arms a wait while a check runs.
def test_a_key_re_add_waits_for_a_running_check(files, client):
    files.write(
        [
            _item(
                "g",
                "Confirm the cron fires",
                key="k1",
                check={"session": "s1", "state": "working", "at": T0},
            )
        ]
    )
    r = client.post(
        "/api/todo/items",
        json={
            "text": "Confirm the cron fires",
            "key": "k1",
            "wait": {"on": "pr_merged", "pr_url": PR},
        },
    )
    assert r.status_code == 200 and "wait" not in files.get("g")


# Finding 7: the stopped event names the item's own reason.
def test_a_stale_claim_event_says_why_it_stopped(files, created, bus):
    files.write(
        [
            _item(
                "g",
                "Confirm the board loads",
                check={
                    "session": "",
                    "state": "starting",
                    "at": time.time() - 6 * MIN,
                    "claim": "c1",
                },
            )
        ]
    )
    tick(T0 + 6 * MIN)
    (event,) = [e for e in bus if e["event"] == "todo.checked"]
    assert "server restarted" not in event["data"]["detail"]
    assert "nothing reported back within 5 minutes" in event["data"]["detail"]


# --------------------------------------------------------------------------- #
# One clock for claims (the racing-test flake): a claim is stamped and judged
# by the store's clock only; a tick's ``now`` judges waits, never claims.
# --------------------------------------------------------------------------- #
@pytest.fixture(autouse=True)
def _no_real_close(monkeypatch):
    """No test here closes a session on the real engine, nor resolves the
    agent CLI through the developer's real shell rc file (a check start
    asks ``ENGINE.default_program``: ``$SHELL -c "source ~/.zshrc; which
    claude"`` — seconds under load, up to its 15 s timeout)."""

    async def fake(title):
        return None

    monkeypatch.setattr(check_mod, "close_session", fake)
    monkeypatch.setattr(server.ENGINE, "default_program", lambda: "claude")


def test_a_tick_judging_its_own_clock_never_takes_a_fresh_claim(
    files, prs, monkeypatch
):
    # The click claims (stamped by the store's clock); a tick whose ``now`` is
    # far from it runs while the click's create is still in flight.
    files.write([_item(wait=_wait())])
    prs.set(PR, "MERGED", merged_at=T0)
    calls = []

    async def create(payload, **kw):
        calls.append(payload["title"])
        if len(calls) == 1:
            out["tick"] = await waits.tick(T0 + MIN)
        return 202, {"title": payload["title"] + "-%d" % len(calls)}

    out: dict = {}
    monkeypatch.setattr(session_create, "create_result", create)
    click = asyncio.run(check_mod.check(["w1"]))
    assert len(calls) == 1 and click["results"][0]["ok"] is True
    assert out["tick"]["met"] == ["w1"] and out["tick"]["started"] == []
    assert out["tick"]["stopped"] == []
    item = files.get("w1")
    assert item["check"]["state"] == "working"
    assert not any("didn't start" in m["text"] for m in item.get("thread", []))


def _live_engine(monkeypatch) -> dict:
    """A session list of the test's own (``ENGINE.instances``): a fake
    create registers its session there, as the real one does before it
    returns, so a check's session is live the way it is in the server."""
    instances: dict = {}
    monkeypatch.setattr(server.ENGINE, "instances", instances)
    return instances


def _racing_create(monkeypatch, rng, calls, instances=None):
    # Durability is not what these loops test: skip the fsync of each write
    # (the locks and the order are untouched).
    monkeypatch.setattr(fsutil.os, "fsync", lambda fd: None)
    if instances is None:
        instances = _live_engine(monkeypatch)

    async def create(payload, **kw):
        calls.append(payload["title"])
        await asyncio.sleep(rng.uniform(0, 0.004))
        title = payload["title"] + "-%d" % len(calls)
        instances[title] = object()  # live before the create returns
        return 202, {"title": title}

    monkeypatch.setattr(session_create, "create_result", create)


def test_a_claim_reads_the_live_sessions_when_it_claims(files, monkeypatch):
    # Click B lists the live sessions, then waits for the store; meanwhile
    # click A's session is created and stamped "working". B must see that
    # session as live (busy), not judge it by the list it made before.
    import threading

    files.write([_item("c", "Confirm the board loads")])
    calls: list = []
    instances = _live_engine(monkeypatch)
    monkeypatch.setattr(fsutil.os, "fsync", lambda fd: None)

    async def create(payload, **kw):
        calls.append(payload["title"])
        await asyncio.sleep(0.05)  # B lists the sessions meanwhile
        title = payload["title"] + "-%d" % len(calls)
        instances[title] = object()
        return 202, {"title": title}

    monkeypatch.setattr(session_create, "create_result", create)
    stamped = threading.Event()
    real_claim, real_start = store.claim_checks, store.start_check
    n = {"claims": 0}

    def claim(*a, **kw):
        n["claims"] += 1
        if n["claims"] == 2:
            assert stamped.wait(5)  # B's claim runs after A's stamp
        return real_claim(*a, **kw)

    def start(*a, **kw):
        out = real_start(*a, **kw)
        stamped.set()
        return out

    monkeypatch.setattr(store, "claim_checks", claim)
    monkeypatch.setattr(store, "start_check", start)

    async def both():
        return await asyncio.gather(
            check_mod.check(["c"]), _after_s(0.01, check_mod.check(["c"]))
        )

    a, b = asyncio.run(both())
    rows = a["results"] + b["results"]
    assert len(calls) == 1, calls
    assert sorted(r["ok"] for r in rows) == [False, True]
    assert [r["code"] for r in rows if not r["ok"]] == ["busy"]


async def _after_s(secs, coro):
    await asyncio.sleep(secs)
    return await coro


async def _after(rng, coro):
    await asyncio.sleep(rng.uniform(0, 0.004))
    return await coro


def test_200_ticks_racing_200_clicks_start_one_session_each(files, prs, monkeypatch):
    import random

    prs.set(PR, "MERGED", merged_at=T0)
    for n in range(200):
        rng = random.Random(n)
        calls: list = []
        _racing_create(monkeypatch, rng, calls)
        files.write([_item(wait=_wait())])

        async def both():
            return await asyncio.gather(
                _after(rng, waits.tick(T0 + MIN)),
                _after(rng, check_mod.check(["w1"])),
            )

        asyncio.run(both())
        item = files.get("w1")
        assert len(calls) == 1, (n, calls)
        assert item["check"]["state"] == "working", (n, item["check"])
        assert not any("didn't start" in m["text"] for m in item.get("thread", [])), n


def test_200_approvals_racing_200_ticks_start_one_session_each(files, prs, monkeypatch):
    import random

    prs.set(PR, "MERGED", merged_at=T0)
    for n in range(200):
        rng = random.Random(1000 + n)
        calls: list = []
        _racing_create(monkeypatch, rng, calls)
        _asked(files)  # waiting, its approval asked: Approve now races the merge
        token = store.approval_token(files.get("g"))
        item = store.approve_check(
            "g", "deploy build 9 to production", token, early=True
        )

        async def both():
            return await asyncio.gather(
                _after(rng, waits.tick(T0 + MIN)),
                _after(rng, waits.start_approved(item, True)),
            )

        _, row = asyncio.run(both())
        got = files.get("g")
        assert len(calls) == 1, (n, calls)
        assert row["ok"] is True and row["approved"] is True, (n, row)
        assert got["check"]["state"] == "working", (n, got["check"])
        assert got["approval"].get("approved_at"), n
        assert not any("didn't start" in m["text"] for m in got.get("thread", [])), n
