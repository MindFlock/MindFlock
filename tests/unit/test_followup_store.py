"""The follow-ups store (addons/followup/store.py): validation, the verdict
table, the schedule (queue / every / max_checks / until), auto_close, the
stalled timeout, order / counts / badge, and the To-do bridge.

The file is ``$MINDFLOCK_FOLLOWUPS_FILE`` in tmp; the To-do store is pointed
at a tmp dir through the Assistant module (as tests/unit/test_todo_store.py
does) — never the real ``~/.mindflock`` or ``~/.mindflock-assistant``. Every
write takes a fixed ``now``."""

from __future__ import annotations

import json

import pytest

from backend.web.addons import assistant as A
from backend.web.addons.followup import store as S
from backend.web.addons.todo import store as T
from backend.web.core import events as E

NOW = 1_800_000_000.0
H = 3600.0


@pytest.fixture()
def files(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FOLLOWUPS_FILE", str(tmp_path / "followups.json"))
    d = tmp_path / "assistant"
    d.mkdir()
    monkeypatch.setattr(A, "ASSIST_DIR", d)
    monkeypatch.setattr(A, "ASSIST_TODOS", d / "todos.json")
    monkeypatch.setattr(A, "ASSIST_CLAUDE_MD", d / "CLAUDE.md")
    monkeypatch.setattr(A, "ASSIST_USER_MD", d / "user_instructions.md")

    class F:
        path = tmp_path / "followups.json"

        @staticmethod
        def todos():
            p = d / "todos.json"
            return json.loads(p.read_text()) if p.exists() else []

        @staticmethod
        def open_todos():
            return [t for t in F.todos() if not t.get("done")]

    return F


@pytest.fixture()
def events():
    seen = []

    def cb(env):
        if env["event"].startswith(("addon.followup.", "followup.")):
            seen.append((env["event"], env["data"]))

    unsub = E.BUS.subscribe(cb)
    yield seen
    unsub()


def new(now=NOW, **body):
    body.setdefault("title", "Halve the request rate")
    body.setdefault("question", "Did errors stay flat?")
    body.setdefault("repo_path", "/tmp/repo")
    body.setdefault("when", "in 1h")
    return S.create(S.clean_new(body, now), now)


def report(fid, verdict, now, **extra):
    body = {"verdict": verdict, "summary": extra.pop("summary", "s-" + verdict)}
    body.update(extra)
    return S.record_check(fid, S.clean_check(body), now)


def claim(now):
    return S.claim_due(now)


# --------------------------------------------------------------------------- #
# Validation
# --------------------------------------------------------------------------- #
def test_create_defaults_and_file_shape(files):
    row = S.create(
        S.clean_new({"title": " T ", "question": "Q", "repo_path": "/r"}, NOW), NOW
    )
    assert row["title"] == "T" and row["mode"] == "agent"
    # auto_close defaults ON for an agent / command check (a worked verdict
    # closes it; the person still sees it under closed), OFF for "Just remind
    # me" (mode you), which never reports worked.
    assert row["prefer_origin"] is True and row["auto_close"] is True
    assert row["timeout_min"] == 180 and row["priority"] == "normal"
    assert row["status"] == "watching" and row["created_by"] == "you"
    assert len(row["id"]) == 8 and int(row["id"], 16) >= 0
    # Default when: tomorrow 09:00 local.
    assert row["schedule"]["next_at"] > NOW and row["schedule"]["queue"] == []
    assert row["created_at"] == row["updated_at"] == NOW
    data = json.loads(files.path.read_text())
    assert [r["id"] for r in data["followups"]] == [row["id"]]


def test_create_schedule_fields(files):
    row = new(when="in 1h, in 3h; in 2d", every="6h", max_checks=4, until="in 1w")
    s = row["schedule"]
    assert s["next_at"] == NOW + H
    assert s["queue"] == [NOW + 3 * H, NOW + 48 * H]
    assert s["every_min"] == 360 and s["max_checks"] == 4
    assert s["until"] == NOW + 7 * 24 * H


@pytest.mark.parametrize(
    "body,needle",
    [
        ({"question": "q"}, "title is required"),
        ({"title": "t"}, "question is required"),
        ({"title": "x" * 201, "question": "q"}, "title is too long"),
        ({"title": "t", "question": "q" * 2001}, "question is too long"),
        ({"title": "t", "question": "q", "how": "h" * 8001}, "how is too long"),
        ({"title": "t", "question": "q", "baseline": "b" * 4001}, "baseline"),
        ({"title": "t", "question": "q", "mode": "robot"}, "mode must be"),
        ({"title": "t", "question": "q", "mode": "command"}, "needs a command"),
        ({"title": "t", "question": "q", "priority": "urgent"}, "priority"),
        ({"title": "t", "question": "q", "links": ["a"] * 21}, "at most 20 links"),
        ({"title": "t", "question": "q", "tags": "x"}, "tags must be a list"),
        ({"title": "t", "question": "q", "timeout_min": 1}, "timeout_min"),
        ({"title": "t", "question": "q", "auto_close": "yes"}, "auto_close"),
        ({"title": "t", "question": "q", "when": "someday"}, "'someday'"),
        ({"title": "t", "question": "q", "every": "5m"}, "at least 15"),
        ({"title": "t", "question": "q", "max_checks": 0}, "max_checks"),
        ({"title": "t", "question": "q", "created_by": "robot"}, "created_by"),
    ],
)
def test_create_rejects(body, needle):
    with pytest.raises(ValueError) as err:
        S.clean_new(body, NOW)
    assert needle in str(err.value)


def test_patch_refuses_created_by():
    with pytest.raises(ValueError, match="created_by"):
        S.clean_patch({"created_by": "agent"}, NOW)


@pytest.mark.parametrize(
    "body,needle",
    [
        ({"summary": "s"}, "verdict is required"),
        ({"verdict": "stalled", "summary": "s"}, "verdict must be"),
        ({"verdict": "worked"}, "summary is required"),
        ({"verdict": "worked", "summary": "s", "evidence": 3}, "evidence"),
    ],
)
def test_check_rejects(body, needle):
    with pytest.raises(ValueError) as err:
        S.clean_check(body)
    assert needle in str(err.value)


# --------------------------------------------------------------------------- #
# Claim + the verdict table
# --------------------------------------------------------------------------- #
def test_claim_flips_due_ones_once(files, events):
    a = new(when="in 1h")
    b = new(when="in 5h")
    assert claim(NOW) == []
    got = claim(NOW + 2 * H)
    assert [r["id"] for r in got] == [a["id"]]
    assert got[0]["status"] == "checking"
    assert got[0]["checking"] == {"since": NOW + 2 * H, "via": "", "session": ""}
    assert claim(NOW + 2 * H) == []  # a second tick finds nothing
    assert S.get(b["id"])["status"] == "watching"
    assert (
        "addon.followup.changed",
        {"reason": "checking", "id": a["id"], "status": "checking"},
    ) in events


def test_set_checking_emits(files, events):
    a = new()
    claim(NOW + 2 * H)
    S.set_checking(a["id"], "new", "check-halve", NOW + 2 * H)
    row = S.get(a["id"])
    assert (
        row["checking"]["via"] == "new" and row["checking"]["session"] == "check-halve"
    )
    assert (
        "followup.checking",
        {"id": a["id"], "title": a["title"], "via": "new", "session": "check-halve"},
    ) in events


def test_worked_closes_by_default_with_the_evidence(files, events):
    for mode, extra in (("agent", {}), ("command", {"command": "true"})):
        a = new(mode=mode, **extra)
        row = report(a["id"], "worked", NOW + H, summary="p95 -30%")
        assert row["status"] == "closed" and row["outcome"] == "worked", mode
        assert row["outcome_note"] == "p95 -30%"
        assert row["checks"][-1]["verdict"] == "worked"
    assert new(mode="you")["auto_close"] is False


def test_didnt_work_still_needs_you_by_default(files, events):
    a = new()
    row = report(a["id"], "didnt_work", NOW + H)
    assert row["status"] == "needs_you" and row["needs_you_reason"] == "it didn't work"


def test_worked_is_needs_you_with_auto_close_off(files, events):
    a = new(auto_close=False)
    claim(NOW + 2 * H)
    S.set_checking(a["id"], "new", "check-x", NOW + 2 * H)
    row = report(a["id"], "worked", NOW + 3 * H, evidence="4xx 0.7%")
    assert row["status"] == "needs_you" and row["needs_you_reason"] == "it worked"
    assert row["checking"] is None and row["schedule"]["next_at"] is None
    c = row["checks"][0]
    assert c["n"] == 1 and c["verdict"] == "worked" and c["by"] == "agent"
    assert c["via"] == "new" and c["session"] == "check-x"
    assert c["evidence"] == "4xx 0.7%" and c["at"] == NOW + 3 * H
    pushes = [d for e, d in events if e == "followup.needs_you"]
    assert pushes == [
        {
            "id": a["id"],
            "title": a["title"],
            "verdict": "worked",
            "detail": "Halve the request rate — it worked: s-worked",
        }
    ]


def test_worked_with_auto_close_closes(files, events):
    a = new(auto_close=True)
    row = report(a["id"], "worked", NOW)
    assert row["status"] == "closed" and row["outcome"] == "worked"
    assert row["outcome_note"] == "s-worked" and row["closed_at"] == NOW
    assert not [e for e, _ in events if e == "followup.needs_you"]
    assert files.open_todos() == []


def test_auto_close_on_worked_says_so_without_a_push(files, events):
    a = new(auto_close=True)
    report(a["id"], "worked", NOW + H, summary="p95 -30%, errors flat")
    closed = [d for e, d in events if e == "followup.closed_worked"]
    assert closed == [
        {
            "id": a["id"],
            "title": a["title"],
            "summary": "p95 -30%, errors flat",
            "detail": "Worked, so it closed: %s" % a["title"],
        }
    ]
    assert not [e for e, _ in events if e == "followup.needs_you"]
    # Closed by the person (or a verdict that leaves it open): no such event.
    b = new(auto_close=False)
    report(b["id"], "worked", NOW + H)
    S.close(b["id"], "worked", "", NOW + 2 * H)
    assert len([e for e, _ in events if e == "followup.closed_worked"]) == 1


def test_didnt_work_is_needs_you(files):
    a = new(auto_close=True)
    row = report(a["id"], "didnt_work", NOW)
    assert row["status"] == "needs_you" and row["needs_you_reason"] == "it didn't work"


def test_inconclusive_watches_the_next_checkpoint(files):
    a = new(when="in 1h, in 5h")
    row = report(a["id"], "inconclusive", NOW + 2 * H)
    assert row["status"] == "watching" and row["schedule"]["next_at"] == NOW + 5 * H
    assert row["schedule"]["queue"] == []
    row = report(a["id"], "inconclusive", NOW + 6 * H)
    assert row["status"] == "needs_you"
    assert row["needs_you_reason"] == "couldn't tell — no later check scheduled"


def test_not_yet_uses_its_next_check(files):
    a = new(when="in 1h, in 10h")
    row = report(a["id"], "not_yet", NOW + 2 * H, next_check="in 2h, in 4h")
    assert row["status"] == "watching" and row["schedule"]["next_at"] == NOW + 4 * H
    # The extra time joins the queue beside the original checkpoint.
    assert row["schedule"]["queue"] == [NOW + 6 * H, NOW + 10 * H]
    assert row["checks"][-1]["next_at"] == NOW + 4 * H


def test_not_yet_falls_back_to_queue_then_every_then_needs_you(files):
    a = new(when="in 1h, in 3h")
    row = report(a["id"], "not_yet", NOW + 2 * H)
    assert row["schedule"]["next_at"] == NOW + 3 * H
    assert row["checks"][-1]["next_at"] == NOW + 3 * H
    row = report(a["id"], "not_yet", NOW + 4 * H)
    assert row["status"] == "needs_you"
    S.patch(
        a["id"],
        S.clean_patch({"when": "in 1h", "every": "6h"}, NOW + 4 * H),
        NOW + 4 * H,
    )
    row = report(a["id"], "not_yet", NOW + 5 * H)
    assert row["status"] == "watching" and row["schedule"]["next_at"] == NOW + 11 * H


def test_bad_next_check_is_a_value_error(files):
    a = new()
    with pytest.raises(ValueError, match="'whenever'"):
        report(a["id"], "not_yet", NOW, next_check="whenever")
    assert S.get(a["id"])["checks"] == []


def test_overdue_queue_collapses_to_one_catch_up(files):
    a = new(when="in 1h, in 2h, in 3h, in 9h")
    row = report(a["id"], "not_yet", NOW + 4 * H)
    assert row["schedule"]["next_at"] == NOW + 4 * H
    assert row["schedule"]["queue"] == [NOW + 9 * H]


def test_max_checks_runs_out(files):
    a = new(every="1h", max_checks=2)
    row = report(a["id"], "not_yet", NOW + H)
    assert row["status"] == "watching"
    row = report(a["id"], "not_yet", NOW + 2 * H)
    assert row["status"] == "needs_you" and row["needs_you_reason"] == "out of checks"


def test_max_checks_also_caps_an_explicit_next_check(files):
    a = new(max_checks=1)
    row = report(a["id"], "not_yet", NOW, next_check="in 2h")
    assert row["needs_you_reason"] == "out of checks"


def test_until_runs_out(files):
    a = new(every="1d", until="in 30h")
    row = report(a["id"], "inconclusive", NOW + H)
    assert row["status"] == "watching" and row["schedule"]["next_at"] == NOW + 25 * H
    row = report(a["id"], "inconclusive", NOW + 26 * H)
    assert row["status"] == "needs_you" and row["needs_you_reason"] == "out of checks"
    b = new(until="in 3h")
    row = report(b["id"], "not_yet", NOW, next_check="in 5h")
    assert row["needs_you_reason"] == "out of checks"


def test_server_verdicts(files):
    a = new()
    claim(NOW + 2 * H)
    row = S.record_server_verdict(a["id"], "stalled", "No report.", NOW + 9 * H)
    assert row["status"] == "needs_you" and row["checks"][-1]["by"] == "server"
    assert row["needs_you_reason"] == "the check never reported"
    b = new(mode="you")
    row = S.record_server_verdict(b["id"], "due", "Time.", NOW)
    assert row["status"] == "needs_you" and row["checks"][-1]["verdict"] == "due"


def test_only_if_checking_never_overwrites_a_report(files):
    a = new()
    claim(NOW + 2 * H)
    report(a["id"], "worked", NOW + 3 * H)
    row = S.record_server_verdict(
        a["id"], "stalled", "late", NOW + 9 * H, only_if_checking=True
    )
    assert [c["verdict"] for c in row["checks"]] == ["worked"]


def test_stalled_ids(files):
    a = new(timeout_min=30)
    new(when="in 9h")
    claim(NOW + 2 * H)
    assert S.stalled_ids(NOW + 2 * H + 29 * 60) == []
    assert S.stalled_ids(NOW + 2 * H + 31 * 60) == [(a["id"], 30)]


def test_closed_refuses_a_report(files):
    a = new()
    S.close(a["id"], "dropped", "", NOW)
    with pytest.raises(S.StateError):
        report(a["id"], "worked", NOW)


# --------------------------------------------------------------------------- #
# Person actions
# --------------------------------------------------------------------------- #
def test_check_now_snooze_close_reopen(files):
    a = new(when="in 5h")
    row = S.check_now(a["id"], NOW)
    assert row["status"] == "watching" and row["schedule"]["next_at"] == NOW
    claim(NOW)
    with pytest.raises(S.StateError, match="already running"):
        S.check_now(a["id"], NOW)
    with pytest.raises(S.StateError):
        S.snooze(a["id"], [NOW + H], NOW)
    report(a["id"], "didnt_work", NOW + H)
    row = S.snooze(a["id"], [NOW + 2 * H, NOW + 4 * H], NOW + H)
    assert row["status"] == "watching" and row["schedule"]["next_at"] == NOW + 2 * H
    assert row["schedule"]["queue"] == [NOW + 4 * H] and row["needs_you_reason"] == ""
    row = S.close(a["id"], "didnt_work", "rolled back", NOW + H)
    assert row["status"] == "closed" and row["outcome_note"] == "rolled back"
    assert row["schedule"]["next_at"] is None
    with pytest.raises(S.StateError):
        S.close(a["id"], "worked", "", NOW + H)
    with pytest.raises(S.StateError):
        S.check_now(a["id"], NOW + H)
    row = S.reopen(a["id"], [NOW + 3 * H], NOW + H)
    assert row["status"] == "watching" and row["outcome"] is None
    assert row["closed_at"] is None and row["schedule"]["next_at"] == NOW + 3 * H
    with pytest.raises(S.StateError):
        S.reopen(a["id"], [NOW + 3 * H], NOW + H)


def test_patch_fields_and_when(files):
    a = new()
    row = S.patch(
        a["id"], S.clean_patch({"how": "grafana", "when": "in 2h, in 4h"}, NOW), NOW
    )
    assert row["how"] == "grafana" and row["schedule"]["next_at"] == NOW + 2 * H
    assert row["schedule"]["queue"] == [NOW + 4 * H]
    with pytest.raises(ValueError, match="needs a command"):
        S.patch(a["id"], S.clean_patch({"mode": "command"}, NOW), NOW)
    claim(NOW + 3 * H)
    row = S.patch(a["id"], S.clean_patch({"when": "in 9h"}, NOW + 3 * H), NOW + 3 * H)
    assert row["status"] == "checking" and row["schedule"]["queue"] == [NOW + 12 * H]
    S.close(a["id"], "dropped", "", NOW + 3 * H)
    with pytest.raises(S.StateError):
        S.patch(a["id"], S.clean_patch({"when": "in 1h"}, NOW), NOW)
    row = S.patch(a["id"], S.clean_patch({"title": "Renamed"}, NOW), NOW)
    assert row["title"] == "Renamed"
    assert S.patch("nope", S.clean_patch({}, NOW), NOW) is None


def test_delete(files, events):
    a = new()
    assert S.delete(a["id"], NOW) is True
    assert S.get(a["id"]) is None and S.delete(a["id"], NOW) is False
    assert (
        "addon.followup.changed",
        {"reason": "removed", "id": a["id"], "status": "watching"},
    ) in events


# --------------------------------------------------------------------------- #
# To-do bridge
# --------------------------------------------------------------------------- #
def test_needs_you_opens_one_todo_and_leaving_closes_it(files):
    a = new(session="api-worker", auto_close=False)
    claim(NOW + 2 * H)
    S.set_checking(a["id"], "new", "check-halve", NOW + 2 * H)
    report(a["id"], "didnt_work", NOW + 3 * H, summary="4xx doubled")
    [item] = files.open_todos()
    assert item["key"] == "followup:" + a["id"]
    assert item["kind"] == "needs_you" and item["source"] == "agent"
    assert item["session"] == "check-halve"
    assert item["text"] == "Follow-up: Halve the request rate — it didn't work"
    assert item["details"] == "Did errors stay flat?\n\n4xx doubled"
    # A second verdict while still needs_you updates the same item.
    report(a["id"], "worked", NOW + 4 * H, by="you")
    [item] = files.open_todos()
    assert item["text"].endswith("— it worked") and item["source"] == "you"
    assert item["session"] == "api-worker"  # no check session: the origin
    S.snooze(a["id"], [NOW + 9 * H], NOW + 5 * H)
    assert files.open_todos() == []
    [done] = files.todos()
    assert done["done"] is True and done[T.AUTO_CLOSED] is True


@pytest.mark.parametrize("leave", ["close", "check_now", "delete", "patch_when"])
def test_every_way_out_of_needs_you_closes_the_todo(files, leave):
    a = new(mode="you")
    S.record_server_verdict(a["id"], "due", "Time.", NOW)
    [item] = files.open_todos()
    assert item["source"] == "you" and item["text"].endswith("— time to check")
    if leave == "close":
        S.close(a["id"], "worked", "", NOW)
    elif leave == "check_now":
        S.check_now(a["id"], NOW)
    elif leave == "delete":
        S.delete(a["id"], NOW)
    else:
        S.patch(a["id"], S.clean_patch({"when": "in 1h"}, NOW), NOW)
    assert files.open_todos() == []


def test_reopened_then_needs_you_again_opens_a_fresh_todo(files):
    a = new(auto_close=False)
    report(a["id"], "worked", NOW)
    S.close(a["id"], "worked", "", NOW)
    S.reopen(a["id"], [NOW + H], NOW)
    report(a["id"], "didnt_work", NOW + 2 * H)
    assert len(files.open_todos()) == 1 and len(files.todos()) == 2


def test_ticking_the_todo_does_not_close_the_followup(files):
    a = new(auto_close=False)
    report(a["id"], "worked", NOW)
    [item] = files.open_todos()
    T.patch_item(item["id"], {"done": True})
    assert S.get(a["id"])["status"] == "needs_you"


# --------------------------------------------------------------------------- #
# Order, counts, badge, broken file
# --------------------------------------------------------------------------- #
def test_order_and_counts(files):
    w_late = new(title="w-late", when="in 30h")
    w_soon = new(title="w-soon", when="in 2h")
    chk = new(title="chk", when="in 1h")
    n_low = new(title="n-low", priority="low")
    n_high = new(title="n-high", priority="high")
    closed = new(title="closed")
    claim(NOW + 1.5 * H)
    for r in (n_low, n_high):
        report(r["id"], "didnt_work", NOW + 1.6 * H)
    S.close(closed["id"], "dropped", "", NOW + 1.7 * H)
    rows = S.list_rows()
    titles = [r["title"] for r in S.ordered(rows)]
    assert titles == ["n-high", "n-low", "chk", "w-soon", "w-late"]
    assert [r["title"] for r in S.ordered(rows, closed=True)][-1] == "closed"
    c = S.counts(rows, NOW + 1.7 * H)
    assert c == {
        "watching": 2,
        "checking": 1,
        "needs_you": 2,
        "closed": 1,
        "due_24h": 1,
    }
    snap = S.snapshot(closed=False, limit=2, now=NOW)
    assert [r["title"] for r in snap["followups"]] == ["n-high", "n-low"]
    assert snap["counts"]["needs_you"] == 2
    assert S.badge() == {"count": 2, "title": "2 follow-ups need you"}
    assert chk and w_late and w_soon


def test_badge_empty(files):
    assert S.badge() == {"count": 0, "title": ""}
    new()
    assert S.badge() == {"count": 0, "title": "1 watching"}


def test_broken_file_refuses_writes_reads_empty(files):
    files.path.write_text("{nope")
    assert S.list_rows() == []
    with pytest.raises(S.StoreError):
        new()
    assert files.path.read_text() == "{nope"


def test_hand_written_row_is_normalised(files):
    files.path.write_text(json.dumps({"followups": [{"id": "abcd1234", "title": "t"}]}))
    [row] = S.list_rows()
    assert row["status"] == "watching" and row["schedule"]["queue"] == []
    assert row["checks"] == [] and row["mode"] == "agent"


def test_concurrent_claims_fire_each_check_once(files):
    import threading

    rows = [new(title="t%d" % i) for i in range(5)]
    got = []
    threads = [
        threading.Thread(target=lambda: got.extend(claim(NOW + 2 * H)))
        for _ in range(8)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert sorted(r["id"] for r in got) == sorted(r["id"] for r in rows)
    assert (files.path.parent / "followups.json.lock").exists()


def test_a_check_that_couldnt_start_says_so_not_never_reported():
    row = {
        "checks": [],
        "checking": None,
        "auto_close": False,
        "status": "checking",
        "schedule": {
            "next_at": None,
            "queue": [],
            "every_min": None,
            "until": None,
            "max_checks": None,
        },
        "needs_you_reason": "",
    }
    S.apply_verdict(
        row,
        {
            "verdict": "stalled",
            "summary": S.START_FAILED + "the folder /x doesn't exist",
        },
        0.0,
        [],
    )
    assert row["status"] == "needs_you" and row["needs_you_reason"] == S.COULDNT_START
    row2 = dict(row, checks=[], status="checking", needs_you_reason="")
    S.apply_verdict(
        row2, {"verdict": "stalled", "summary": "No report after 60 min"}, 0.0, []
    )
    assert row2["needs_you_reason"] == S.VERDICT_WORDS["stalled"]
