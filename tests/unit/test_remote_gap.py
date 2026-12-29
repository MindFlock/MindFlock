"""Where shipping stops when the work can't leave this computer (judge 7
daily 2, ``backend.web.core.remote_gap``).

A card that says "pushes it to origin" in a repository with no remote is not
true; a failed push for want of a remote or a sign-in is not something an
agent can fix. The server's one helper says both, and the cards read it.
"""

from __future__ import annotations

import shutil
import subprocess

import pytest

from backend.web.core import carry
from backend.web.core import decisions as D
from backend.web.core import remote_gap as G

NOW = 500_000.0
needs_git = pytest.mark.skipif(not shutil.which("git"), reason="needs git")


def _repo(tmp_path, name="acme-api", remote=False):
    path = tmp_path / name
    path.mkdir()
    subprocess.run(["git", "init", "-q", str(path)], check=True)
    if remote:
        subprocess.run(
            [
                "git",
                "-C",
                str(path),
                "remote",
                "add",
                "origin",
                "https://example.invalid/x.git",
            ],
            check=True,
        )
    carry._REMOTE_CACHE.clear()
    return str(path)


def _row(title, path, **kw):
    base = {
        "title": title,
        "repo": "acme-api",
        "path": path,
        "branch": "feat/" + title,
        "provider": "claude",
        "program": "claude",
        "status": "running",
        "started": True,
        "activity": "idle",
        "activity_since": NOW - 300,
    }
    base.update(kw)
    return base


def _flight(state, *, reason="", note="", cursor=2):
    return {
        "id": "f1",
        "session": "search-index",
        "state": state,
        "plan_name": "Reindex and push",
        "cursor": cursor,
        "reason": reason,
        "updated": NOW - 60,
        "steps": [
            {"id": "s1", "kind": "agent", "title": "Do the work", "config": {}},
            {"id": "s2", "kind": "check", "title": "Run the tests", "config": {}},
            {"id": "s3", "kind": "ship", "title": "Push", "config": {"lane": "push"}},
        ],
        "step_states": {
            "s1": {"state": "done", "note": "", "since": NOW - 300, "detail": {}},
            "s2": {"state": "done", "note": "", "since": NOW - 200, "detail": {}},
            "s3": {
                "state": "failed" if state == "halted" else "pending",
                "note": note,
                "since": NOW - 60,
                "detail": {"failed_reason": reason} if reason else {},
            },
        },
    }


# --------------------------------------------------------------------------- #
# The helper
# --------------------------------------------------------------------------- #
@needs_git
def test_a_repository_with_no_remote_says_it_stops_at_commit(tmp_path):
    gap = G.of_path(_repo(tmp_path))
    assert gap["kind"] == G.NO_REMOTE
    assert gap["says"] == "acme-api has no remote, so it stops at commit"
    assert gap["why"] == "acme-api has no remote"
    assert "git remote add origin" in gap["how"]


@needs_git
def test_a_repository_with_a_remote_or_no_git_has_no_gap(tmp_path):
    assert G.of_path(_repo(tmp_path, remote=True)) is None
    assert G.of_path(str(tmp_path / "nowhere")) is None
    assert G.of_path("") is None
    assert G.of_row({"title": "x", "general": True, "path": str(tmp_path)}) is None


@pytest.mark.parametrize(
    "text, kind",
    [
        ("no origin remote · add one to push", G.NO_REMOTE),
        ("Shipping failed on search-index: no origin remote", G.NO_REMOTE),
        ("fatal: 'origin' does not appear to be a git repository", G.NO_REMOTE),
        ("fatal: No configured push destination.", G.NO_REMOTE),
        (
            "fatal: Authentication failed for 'https://github.com/acme/api.git/'",
            G.NO_SIGN_IN,
        ),
        ("git@github.com: Permission denied (publickey).", G.NO_SIGN_IN),
        (
            "fatal: could not read Username for 'https://github.com': terminal prompts disabled",
            G.NO_SIGN_IN,
        ),
        (
            "gh: To get started with GitHub CLI, please run:  gh auth login",
            G.NO_SIGN_IN,
        ),
        ("! [rejected] feat/x -> feat/x (non-fast-forward)", None),
        ("pre-push hook failed: lint", None),
        ("", None),
    ],
)
def test_a_failure_names_the_gap_an_agent_cant_fix(text, kind):
    gap = G.of_failure(text, "acme-api")
    assert (gap or {}).get("kind") == kind


# --------------------------------------------------------------------------- #
# The cards read it
# --------------------------------------------------------------------------- #
@needs_git
def test_paused_before_push_with_no_remote_offers_skip_and_how(tmp_path):
    path = _repo(tmp_path)
    (card,) = D.build(
        [_row("search-index", path)],
        [],
        now=NOW,
        flights=[_flight("paused", reason="halt point")],
    )
    assert card["kind"] == "paused"
    assert card["yes"]["label"] == "Skip this stop"
    assert (
        card["yes"]["effect"]
        == "acme-api has no remote: “Push” can't run. Skips it; the route finishes; nothing is pushed"
    )
    assert "origin" not in card["yes"]["effect"].replace("remote add origin", "")
    assert card["_acts"]["yes"] == card["_acts"]["skip"]
    assert "git remote add origin" in card["look_at"]["text"]
    assert card["gap"]["kind"] == G.NO_REMOTE
    assert [e["op"] for e in card["extras"]] == ["open"]
    # The served copy carries it (the phone, the corner card and the voice
    # read this copy).
    assert (
        D.public(card)["gap"]["says"] == "acme-api has no remote, so it stops at commit"
    )


@needs_git
def test_paused_before_push_with_a_remote_is_unchanged(tmp_path):
    path = _repo(tmp_path, remote=True)
    (card,) = D.build(
        [_row("search-index", path)],
        [],
        now=NOW,
        flights=[_flight("paused", reason="halt point")],
    )
    assert card["yes"]["label"] == "Carry on"
    assert card["yes"]["effect"] == "Commits and pushes it to origin"
    assert "gap" not in card


@needs_git
def test_a_push_that_failed_for_no_remote_never_offers_please_fix_it(tmp_path):
    path = _repo(tmp_path)
    fl = _flight("halted", reason="no origin remote · add one to push")
    (card,) = D.build([_row("search-index", path)], [], now=NOW, flights=[fl])
    assert card["kind"] == "failed_stop"
    assert card["yes"]["label"] == "Skip this stop"
    assert "Please fix it" not in str(card["yes"]) + str(card["extras"])
    assert [c["path"] for c in card["_acts"]["yes"]] == [
        "/api/flights/f1/steps/s3/skip"
    ]
    assert "git remote add origin" in card["look_at"]["text"]
    assert [e["op"] for e in card["extras"]] == ["open"]


def test_a_push_that_failed_for_a_sign_in_offers_run_it_again_after_signing_in():
    fl = _flight(
        "halted",
        reason="fatal: Authentication failed for 'https://github.com/acme/api.git/'",
    )
    (card,) = D.build(
        [_row("search-index", "/nowhere/acme-api")], [], now=NOW, flights=[fl]
    )
    assert card["yes"]["label"] == "Run it again"
    assert card["yes"]["outward"] is True
    assert "Sign in first" in card["yes"]["effect"]
    assert "Please fix it" not in str(card["yes"]) + str(card["extras"])
    assert [c["path"] for c in card["_acts"]["yes"]] == [
        "/api/flights/f1/steps/s3/retry"
    ]
    assert "Settings › Connections › GitHub" in card["look_at"]["text"]
    assert card["gap"]["kind"] == G.NO_SIGN_IN


def test_a_push_that_failed_for_another_reason_still_goes_to_the_agent():
    fl = _flight("halted", reason="! [rejected] feat/x -> feat/x (non-fast-forward)")
    (card,) = D.build(
        [_row("search-index", "/nowhere/acme-api")], [], now=NOW, flights=[fl]
    )
    assert card["yes"]["label"] == "Please fix it"
    assert "gap" not in card


@needs_git
def test_a_ship_you_asked_to_see_first_with_no_remote_commits_only_and_says_so(
    tmp_path,
):
    path = _repo(tmp_path)
    ap = {
        "search-index": {
            "state": "awaiting",
            "lane": "pr",
            "ask_first": True,
            "base": "main",
        }
    }
    waiting = [
        {
            "key": "k",
            "title": "search-index",
            "kind": "approve",
            "step": "push",
            "lane": "pr",
            "since": NOW - 30,
            "armed_at": NOW - 600,
            "preview": {"commit_message": "Reindex", "files": 1, "add": 2, "del": 0},
        }
    ]
    (card,) = D.build([_row("search-index", path)], waiting, now=NOW, autopilot=ap)
    assert card["yes"]["label"] == "Commit"
    assert card["yes"]["effect"].startswith(
        "acme-api has no remote, so it stops at commit. Commits the work"
    )
    assert card["yes"]["outward"] is False
    assert card["_acts"]["yes"][0]["json"] == {"lane": "commit"}
    assert card["headline"] == "Ready to commit: Reindex"


def test_the_rows_route_step_carries_the_gap_of_a_failed_push():
    """The session row's ``flight.step`` (the phone's tile, the desktop's
    Running by itself rows) says it too, so they never offer the agent fix."""
    from backend.web.core import flights

    def step_of(f, i):
        return dict(f["steps"][i], state="failed", actor="mindflock")

    f = _flight("halted", reason="no origin remote · add one to push")
    got = flights._row_step(f, step_of(f, 2))
    assert got["gap"]["kind"] == G.NO_REMOTE
    assert "git remote add origin" in got["gap"]["how"]
    f = _flight("halted", reason="fatal: Authentication failed for 'https://x/y.git/'")
    assert flights._row_step(f, step_of(f, 2))["gap"]["kind"] == G.NO_SIGN_IN
    f = _flight("halted", reason="! [rejected] feat/x -> feat/x (non-fast-forward)")
    assert "gap" not in flights._row_step(f, step_of(f, 2))


def test_a_push_set_to_go_to_the_agent_halts_for_you_when_no_agent_can_fix_it():
    """on_fail "agent" is "Please fix it" without asking: a push that failed
    for want of a remote or a sign-in halts for the person instead (the card
    says what to do); another failure still goes to the agent."""
    from backend.web.core import flights as F

    flight = {"session": "search-index"}
    step = {"id": "s3", "kind": "ship", "on_fail": "agent", "config": {}}
    ss = {"rounds": 0}
    sess = {"present": True}
    for reason, then in (
        ("ship failed: no origin remote", "halt"),
        ("git push: Authentication failed for 'https://github.com/a/b.git'", "halt"),
        ("ship failed: the tests failed on push", "agent"),
    ):
        out = F._resolve_fail(flight, step, ss, {"reason": reason}, sess)
        assert out["then"] == then, reason
    # A command stop's failure is never a remote gap.
    cmd = dict(step, kind="command")
    out = F._resolve_fail(flight, cmd, ss, {"reason": "no origin remote"}, sess)
    assert out["then"] == "agent"
