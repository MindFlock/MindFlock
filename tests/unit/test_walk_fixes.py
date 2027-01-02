"""The faults the round-8 timed walk found (docs/qa/1.0-round-8.md), held
by tests: each fails without its fix."""

from __future__ import annotations

from backend.web.core import decisions as D
from tests.unit.test_decisions import NOW, _row


# --------------------------------------------------------------------------- #
# A shipped session does not come back as "Open the PR" while its PR is on
# the way (walk item 3, fault 5).
# --------------------------------------------------------------------------- #
def _pushed(title="csv-polish"):
    return _row(title, stage="pushed", activity_since=NOW - 20)


def _kinds(cards):
    return [c["kind"] for c in cards]


def test_a_pushed_session_the_autopilot_carries_to_a_pr_is_not_asked_for_again():
    for depth in ("pr", "merge"):
        ap = {"csv-polish": {"depth": depth, "state": "running", "step": "push"}}
        cards = D.build([_pushed()], [], now=NOW, autopilot=ap)
        assert "ready_for_pr" not in _kinds(cards), (depth, cards)


def test_it_comes_back_when_the_pr_failed_or_nothing_will_open_it():
    # Nothing armed: nothing will open the PR by itself.
    assert "ready_for_pr" in _kinds(D.build([_pushed()], [], now=NOW))
    # The run stopped (gh refused, no token: the halt says why).
    ap = {"csv-polish": {"depth": "pr", "state": "halted", "reason": "no gh"}}
    assert "ready_for_pr" in _kinds(D.build([_pushed()], [], now=NOW, autopilot=ap))
    # A run that goes only as far as the push opens no PR.
    ap = {"csv-polish": {"depth": "push", "state": "running"}}
    assert "ready_for_pr" in _kinds(D.build([_pushed()], [], now=NOW, autopilot=ap))


def test_a_pr_just_opened_is_not_asked_for_while_the_row_catches_up():
    """The r8 walk, again: the autopilot's own reading saw the PR and its
    run is done, while the row, read by the tick before, still says
    "pushed" with no PR. "Ready for PR · Open the PR" came back for a PR
    already open, and after the next Yes the deck went to it (then to the
    blocked group): the next card was not the next to check."""
    done = {"depth": "pr", "state": "done", "step": "pr", "updated": NOW - 5}
    for branch in ("", "csv-polish-branch"):
        row = dict(_pushed(), branch="csv-polish-branch")
        ap = {"csv-polish": dict(done, branch=branch)}
        assert "ready_for_pr" not in _kinds(D.build([row], [], now=NOW, autopilot=ap))
    row = dict(_pushed(), branch="csv-polish-branch")
    # A run done long ago, or on another branch, or that stopped before the
    # PR: nothing is opening this PR, so it is asked for.
    for rec in (
        dict(done, updated=NOW - D.PR_CATCH_UP_S - 1),
        dict(done, branch="an-older-branch"),
        dict(done, step="push"),
        dict(done, updated=0),
    ):
        ap = {"csv-polish": rec}
        assert "ready_for_pr" in _kinds(D.build([row], [], now=NOW, autopilot=ap)), rec


def test_the_count_does_not_grow_while_the_pr_is_on_the_way():
    ap = {"csv-polish": {"depth": "pr", "state": "running", "step": "push"}}
    with_run = D.build([_pushed()], [], now=NOW, autopilot=ap)
    without = D.build([_pushed()], [], now=NOW)
    assert len(with_run) == len(without) - 1


# --------------------------------------------------------------------------- #
# The phone: after Yes the next card is the next of the same group, even when
# a read lands while the answer is on its way (walk item 1, fault 6).
# --------------------------------------------------------------------------- #
def test_the_phones_next_card_after_yes_is_the_next_to_check_when_a_read_landed_meanwhile():
    import shutil

    import pytest

    from tests.unit.test_phone_stack import _body, _card, screen

    if shutil.which("node") is None:
        pytest.skip("node not installed")
    yes = {
        "label": "Looks great: mark it reviewed",
        "effect": "Marks it reviewed",
        "op": "yes",
        "outward": False,
        "careful": False,
    }
    waits = _card(cid="p1", band="blocked")
    r1 = _card(kind="review", cid="r1", band="to_check", yes=yes)
    r2 = _card(kind="review", cid="r2", band="to_check", yes=yes)
    got = screen(
        _body(waits, r1, r2),
        "S.open('r1'); await tick(); await tick();\n"
        "const out = { at: all(home, cls('v1s-card'))[0].getAttribute('data-card') };\n"
        # The answer is slow to come back; a read lands first, without r1.
        "let answer; const real = global.fetch;\n"
        "global.fetch = (url, init) => (init && init.method === 'POST')\n"
        "  ? new Promise((r) => { answer = () => r({ status: 200, json: () => Promise.resolve({ ok: true }) }); })\n"
        "  : real(url, init);\n"
        "swipeOn(S, 160, 0); await tick();\n"
        "BODY = { count: 2, cards: [BODY.cards[0], BODY.cards[2]] };\n"
        "S.open(); await tick(); await tick();\n"
        "answer(); await tick(); await tick();\n"
        "out.now = all(home, cls('v1s-card'))[0].getAttribute('data-card');\n"
        "done(out);",
    )
    assert got == {"at": "r1", "now": "r2"}


# --------------------------------------------------------------------------- #
# The wait between push and PR (walk item 2): the autopilot goes on as soon as
# the step before is known to have succeeded, and keeps every guard.
# --------------------------------------------------------------------------- #
import asyncio  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import types  # noqa: E402

import pytest  # noqa: E402

from backend.web.core import autopilot as ap  # noqa: E402
from backend.web.core import autopilot_driver as driver  # noqa: E402
from backend.web.core import turn_pause  # noqa: E402


@pytest.fixture
def armed(monkeypatch, tmp_path):
    monkeypatch.setenv("MINDFLOCK_AUTOPILOT_FILE", os.path.join(tmp_path, "ap.json"))
    monkeypatch.setattr(driver, "_run_member", lambda title: None)
    monkeypatch.setattr(driver, "_emit_autopilot", lambda title: None)
    monkeypatch.setattr(driver, "_emit_autopilot_event", lambda title: None)
    monkeypatch.setattr(turn_pause, "hold", lambda *a, **k: False)
    monkeypatch.setattr(turn_pause, "waiting", lambda *a, **k: None)
    ap.arm("s1", depth="pr", message="Add CSV export")
    ap.update("s1", commits=1, step="commit")
    return tmp_path


def _snap(**over):
    s = {
        "stage": "committed",
        "failed_step": "",
        "failed_hook": "",
        "dirty": False,
        "beyond_base": 1,
        "activity": "idle",
        "limited": False,
        "queue_pending": False,
        "background_waiting": False,
        "check": None,
        "check_required": False,
        "pr_checks": "ok",
        "merge_blockers": [],
        "on_base_branch": False,
        "branch": "feature/x",
        "has_origin": True,
        "head": "bbb",
        "now": 10_000.0,
    }
    s.update(over)
    return s


class _Git:
    """The server's push and PR routes, answering as told; the stage moves
    as a real push and PR move it."""

    ENGINE = types.SimpleNamespace(instances={"s1": object()})

    def __init__(self, push=200, pr=200):
        self.stage, self.calls, self.push, self.pr = "committed", [], push, pr

    async def instance_push_branch(self, title):
        self.calls.append("push")
        if self.push < 400:
            self.stage = "pushed"
        return types.SimpleNamespace(status_code=self.push, body=b'{"ok": true}')

    async def instance_make_pr(self, title, args):
        self.calls.append("make_pr")
        self.stage = "pr"
        body = {"ok": True, "url": "https://example.test/pr/1"}
        return types.SimpleNamespace(
            status_code=self.pr, body=json.dumps(body).encode()
        )


def _wire(monkeypatch, tmp_path, git, clock, **snap):
    monkeypatch.setattr(driver, "_server", lambda: git)
    monkeypatch.setattr(
        driver,
        "_autopilot_observe",
        lambda title: (
            ap.get(title),
            object(),
            str(tmp_path),
            _snap(stage=git.stage, now=clock[0], **snap),
        ),
    )
    monkeypatch.setattr(driver._autopilot, "all_titles", lambda: ["s1"])
    monkeypatch.setattr(driver._autopilot, "prune", lambda titles: None)
    monkeypatch.setattr(driver, "_autopilot_draft_for_approval", lambda *a: None)


def test_the_pr_opens_in_the_same_pass_as_the_push_that_succeeded(monkeypatch, armed):
    """Before: push, then 15 s (three passes of 5 s) before the PR. Now the
    PR follows the push the route took, in the same pass."""
    git, clock = _Git(), [10_000.0]
    _wire(monkeypatch, armed, git, clock)
    asyncio.run(driver._autopilot_pass())
    assert git.calls == ["push", "make_pr"]
    assert ap.get("s1")["state"] == "done"


def test_a_push_the_stage_has_not_caught_up_with_is_never_pushed_again(
    monkeypatch, armed
):
    """The guard: the stage still reads "committed" after the push, so the
    ladder asks for the push again; it waits out the cooldown as before."""
    git, clock = _Git(), [10_000.0]
    _wire(monkeypatch, armed, git, clock)
    git.stage = "committed"
    monkeypatch.setattr(git, "instance_push_branch", _stuck(git, "push"), raising=False)
    asyncio.run(driver._autopilot_pass())
    clock[0] += 5
    asyncio.run(driver._autopilot_pass())
    assert git.calls == ["push"]
    clock[0] += 11  # past the cooldown: the per-verb cap still counts it
    asyncio.run(driver._autopilot_pass())
    assert git.calls == ["push", "push"]


def _stuck(git, verb):
    async def call(title, *a):
        git.calls.append(verb)
        return types.SimpleNamespace(status_code=200, body=b'{"ok": true}')

    return call


def test_a_failed_push_stops_and_opens_no_pr(monkeypatch, armed):
    git, clock = _Git(push=409), [10_000.0]
    _wire(monkeypatch, armed, git, clock)
    asyncio.run(driver._autopilot_pass())
    assert git.calls == ["push"]
    assert ap.get("s1")["state"] == "halted"


def test_a_commit_typed_into_the_shell_waits_until_git_shows_it():
    rec = {**ap._blank(), "acted": "commit", "acted_head": "aaa"}
    # Not landed yet (HEAD unmoved, or the tree still dirty): unknown, wait.
    assert not ap.may_go_on(rec, "push", {"head": "aaa", "dirty": False})
    assert not ap.may_go_on(rec, "push", {"head": "bbb", "dirty": True})
    # Landed: a new HEAD on a clean tree.
    assert ap.may_go_on(rec, "push", {"head": "bbb", "dirty": False})
    # The same step again never skips the wait.
    assert not ap.may_go_on(rec, "commit", {"head": "bbb", "dirty": False})
    ok = {**ap._blank(), "acted": "push", "acted_ok": True}
    assert ap.may_go_on(ok, "make_pr", {}) and not ap.may_go_on(ok, "push", {})
    started = {**ap._blank(), "acted": "run_check"}
    assert not ap.may_go_on(started, "push", {"check": {"state": "running"}})
    assert ap.may_go_on(started, "push", {"check": {"state": "ok"}})
    assert not ap.may_go_on(started, "push", {"check": {"state": "ok", "stale": True}})


def test_the_marks_survive_the_store():
    rec = ap._normalize({"acted": "push", "acted_ok": True, "acted_head": "abc"})
    assert (rec["acted"], rec["acted_ok"], rec["acted_head"]) == ("push", True, "abc")
