"""How far "looks good" carries the work (core.carry, T-177, SPEC §6.1.1).

The words on the check card's one button and what the press does come from
the same place; the press never goes further than the words it showed.
"""

from __future__ import annotations

import json

import pytest

from backend.web.core import carry as C
from backend.web.core import decisions as D
from backend.web.core import phone_gate

NOW = 500_000.0


def _row(title="csv-export", **kw):
    base = {
        "title": title,
        "repo": "/src/acme-api",
        "branch": "feat/" + title,
        "provider": "claude",
        "status": "running",
        "started": True,
        "activity": "idle",
        "activity_since": NOW - 300,
    }
    base.update(kw)
    return base


def _review(session="csv-export", **kw):
    base = {
        "id": "c_csv",
        "session": session,
        "title": "Add CSV export",
        "branch": "feat/csv-export",
        "base": "main",
        "diff": {"files": 2, "added": 71, "removed": 4},
        "finished_at": NOW - 360,
        "summary": "Invoices can now be downloaded as a CSV file.",
        "claims": [
            {
                "text": "Its tests pass",
                "evidence": {"result": "pass", "how": "14 passed"},
            },
            {"text": "Amounts keep two decimals", "evidence": {"result": "pass"}},
        ],
        "steps": [],
        "verdict": {"state": "open"},
        "closed": None,
        "live": True,
    }
    base.update(kw)
    return base


FAILED = [
    {"text": "Its tests pass", "evidence": {"result": "pass", "how": "14 passed"}},
    {
        "text": "Amounts keep two decimals",
        "evidence": {"result": "fail", "how": "its own test of this failed"},
    },
]


def _seed(seed, rules=None, cards=None):
    path = C.store_path()
    path.write_text(
        json.dumps({"seed": seed, "rules": rules or {}, "cards": cards or {}}),
        encoding="utf-8",
    )


@pytest.fixture()
def acme(monkeypatch):
    """Sessions in /src/acme-api are the project acme/acme-api."""
    monkeypatch.setattr(
        C, "project_key", lambda path: "acme/" + str(path).rstrip("/").split("/")[-1]
    )


def _card(*, review=None, autopilot=None, rows=None):
    rows = rows or [_row()]
    (card,) = D.build(
        rows,
        [],
        now=NOW,
        reviews=[review or _review()],
        autopilot=autopilot or {},
        carry=C.snapshot(rows),
    )
    return card


# --------------------------------------------------------------------------- #
# How far, and the words
# --------------------------------------------------------------------------- #
def test_a_new_install_carries_to_commit_push_open_pr_by_the_projects_rule(acme):
    _seed("new")
    card = _card()
    assert card["yes"]["label"] == "Looks great: commit, push, open PR"
    assert card["yes"]["effect"] == "Commits, pushes and opens a PR into main"
    assert card["yes"]["outward"] is True and card["yes"]["careful"] is False
    rv = card["review"]
    assert rv["far"] == "pr" and rv["far_rule"] == "set for acme-api"
    assert rv["far_source"] == "default" and rv["project"] == "acme/acme-api"
    assert [o["label"] for o in rv["far_options"]] == [
        "mark it reviewed",
        "commit",
        "commit, push",
        "commit, push, open PR",
        "commit, push, open PR, merge when green",
    ]
    assert rv["checks_head"] == "all 2 passed"


@pytest.mark.parametrize(
    "far,label,effect,outward",
    [
        (
            "",
            "Looks great: mark it reviewed",
            "Marks it reviewed — nothing ships",
            False,
        ),
        ("commit", "Looks great: commit", "Commits the work on feat/csv-export", False),
        ("push", "Looks great: commit, push", "Commits and pushes it to origin", True),
        (
            "merge",
            "Looks great: commit, push, open PR, merge when green",
            "Commits, pushes, opens a PR into main and merges it when checks pass",
            True,
        ),
    ],
)
def test_the_projects_rule_names_the_end(acme, far, label, effect, outward):
    _seed("new", rules={"acme/acme-api": far})
    card = _card()
    assert card["yes"]["label"] == label
    assert card["yes"]["effect"] == effect
    assert card["yes"]["outward"] is outward
    assert card["review"]["far_source"] == "project"


def test_nothing_merges_unless_the_rule_says_merge(acme):
    for far in ("", "commit", "push", "pr"):
        _seed("new", rules={"acme/acme-api": far})
        card = _card(autopilot={"csv-export": {"depth": "merge"}})
        assert "merge" not in card["yes"]["label"]
        assert "merge" not in card["yes"]["effect"]


def test_the_chip_changes_this_card_only(acme):
    _seed("new", rules={"acme/acme-api": "pr"})
    first = _card()
    other_review = _review(session="billing-export", id="c_bill")
    C.set_card(C.card_key("c_csv", NOW - 360), "")
    card = _card()
    assert card["id"] == first["id"]  # the same ask
    assert card["yes"]["label"] == "Looks great: mark it reviewed"
    assert card["yes"]["outward"] is False
    assert card["review"]["far_rule"] == "this card only"
    # The project's rule and other cards are as they were.
    assert C.rules() == {"acme/acme-api": "pr"}
    other = _card(review=other_review, rows=[_row("billing-export")])
    assert other["yes"]["label"] == "Looks great: commit, push, open PR"
    # A new report on the same session is a new ask: no chip.
    newer = _card(review=_review(finished_at=NOW - 10))
    assert newer["yes"]["label"] == "Looks great: commit, push, open PR"


def test_a_failed_check_says_do_it_anyway_and_has_no_key(acme):
    _seed("new")
    card = _card(review=_review(claims=FAILED))
    assert card["yes"]["label"] == "Do it anyway: commit, push, open PR"
    assert card["yes"]["careful"] is True and card["yes"]["outward"] is True
    assert card["review"]["checks_head"] == "1 of 2 failed"
    (bad,) = [k for k in card["review"]["checks"] if k["passed"] is False]
    assert bad["detail"] == "its own test of this failed"


def test_a_failed_check_on_mark_it_reviewed_keeps_its_y_key(acme):
    _seed("new", rules={"acme/acme-api": ""})
    card = _card(review=_review(claims=FAILED))
    assert card["yes"]["label"] == "Looks great: mark it reviewed"
    assert card["yes"]["careful"] is False and card["yes"]["outward"] is False


def test_a_check_still_running_is_shown(acme):
    _seed("new")
    card = _card(review=_review(check={"session": "csv-check", "state": "working"}))
    running = [k for k in card["review"]["checks"] if k.get("running")]
    assert running and running[0]["passed"] is None
    assert "still running" in card["review"]["checks_head"]


def test_a_closed_session_ships_nothing_and_has_no_chip(acme):
    _seed("new")
    card = _card(review=_review(live=False), rows=[_row("other")])
    assert card["yes"]["label"] == "Looks great: mark it reviewed"
    assert card["review"]["far_options"] == []


def test_the_compact_and_phone_words_are_the_cards(acme):
    """One contract: the phone and compact card read yes.label/effect."""
    _seed("new")
    card = D.public(_card())
    assert card["yes"]["label"] == "Looks great: commit, push, open PR"
    assert "_acts" not in card


# --------------------------------------------------------------------------- #
# Updating from 0.24: the reach they had, never more
# --------------------------------------------------------------------------- #
def test_an_updating_home_keeps_its_sessions_reach(acme):
    _seed("before")
    # 0.24: Looks good went as far as the session's own Fast-track …
    card = _card(autopilot={"csv-export": {"depth": "push"}})
    assert card["yes"]["label"] == "Looks great: commit, push"
    assert card["review"]["far_source"] == "before"
    assert card["review"]["far_rule"] == "this session's route, as before 1.0"
    # … and nothing without one: updating does not make it ship.
    card = _card()
    assert card["yes"]["label"] == "Looks great: mark it reviewed"
    assert card["yes"]["outward"] is False


def test_a_rule_picked_after_updating_wins(acme):
    _seed("before", rules={"acme/acme-api": "commit"})
    card = _card(autopilot={"csv-export": {"depth": "merge"}})
    assert card["yes"]["label"] == "Looks great: commit"


def test_the_seed_is_decided_once(monkeypatch, tmp_path):
    path = tmp_path / "carry.json"
    monkeypatch.setattr(C, "store_path", lambda: path)
    assert C.seed(used_before=False) == "new"
    assert C.seed(used_before=True) == "new"  # never decided again
    path.unlink()
    assert C.seed(used_before=True) == "before"
    # Unknown reads as used: the side where nobody's reach grows.
    path.unlink()
    monkeypatch.setattr(C, "_prior_use", lambda: True)
    assert C.seed() == "before"


def test_saved_024_defaults_are_offered_not_applied(acme, monkeypatch):
    from backend.config import settings as S

    st = S.Settings()
    st.github.repo_settings = {"acme/acme-api": {"depth": "merge"}}
    monkeypatch.setattr(S, "load_settings", lambda *a, **k: st)
    _seed("before")
    assert C.saved_before("acme/acme-api") == [
        {
            "what": "pull requests",
            "far": "merge",
            "words": "commit, push, open PR, merge when green",
        }
    ]
    assert C.rule_of("acme/acme-api")["source"] == "before"
    assert _card()["yes"]["label"] == "Looks great: mark it reviewed"


# --------------------------------------------------------------------------- #
# The press: never further than the words said
# --------------------------------------------------------------------------- #
def _now(far):
    return {"far": far, "label": "Looks great: x", "effect": "e"}


def test_a_press_that_saw_the_same_far_goes():
    C.check_seen(_now("pr"), "pr", {"label": "Looks great: x", "effect": "e"})


def test_a_rule_changed_between_showing_and_pressing_asks_again():
    with pytest.raises(C.CarryError) as e:
        C.check_seen(_now("merge"), "pr")
    assert e.value.status == 409 and e.value.code == "changed"
    assert e.value.extra["far"] == "merge"
    assert "Nothing was sent" in e.value.message
    # Narrower than shown is a change too: the words would be wrong.
    with pytest.raises(C.CarryError):
        C.check_seen(_now(""), "pr")


def test_changed_words_ask_again_even_at_the_same_far():
    with pytest.raises(C.CarryError) as e:
        C.check_seen(_now("pr"), "pr", {"label": "Looks great: x", "effect": "other"})
    assert e.value.code == "changed"


def test_a_press_that_does_not_say_how_far_never_leaves_this_computer():
    for far in ("push", "pr", "merge"):
        with pytest.raises(C.CarryError) as e:
            C.check_seen(_now(far), None)
        assert e.value.code == "say_far"
    C.check_seen(_now(""), None)
    C.check_seen(_now("commit"), None)


# --------------------------------------------------------------------------- #
# Half done
# --------------------------------------------------------------------------- #
def test_steps_done_reads_the_record():
    assert C.steps_done({"commits": 1, "step": "commit"}) == ["commit"]
    assert C.steps_done({"step": "push"}) == ["commit", "push"]
    assert C.steps_done({"step": "pr", "url": "u"}) == ["commit", "push", "pr"]
    # A PR that was open before is not one this carry opened.
    assert C.steps_done({"step": "push", "url": "u"}, pr_before="u") == [
        "commit",
        "push",
    ]
    assert C.rest_of("pr", ["commit", "push"]) == ["pr"]
    assert C.rest_of("merge", ["commit"]) == ["push", "pr", "merge"]


def test_a_half_done_card_says_what_happened_and_offers_the_rest(acme):
    _seed("new")
    half = {
        "far": "pr",
        "done": ["commit", "push"],
        "rest": ["pr"],
        "reason": "needs gh or a GitHub token",
        "at": NOW,
    }
    card = _card(review=_review(verdict={"state": "open", "half": half}))
    assert card["headline"] == (
        "Committed and pushed. Not done: open the PR (needs gh or a GitHub token)."
    )
    assert card["yes"]["label"] == "Do the rest: open PR"
    assert card["yes"]["effect"] == (
        "Opens a PR into main; the commit and the push stay as they are"
    )
    assert card["yes"]["outward"] is True
    assert card["no"]["label"] == "Leave it here" and not card["no"]["note_required"]
    assert card["review"]["far_options"] == []
    assert card["id"] != _card()["id"]  # a new ask: an old press can't land


# --------------------------------------------------------------------------- #
# Keys and the phone
# --------------------------------------------------------------------------- #
def test_yes_keys_review_is_decided_by_the_card():
    assert D.YES_KEYS["review"] == "by_card"


def test_an_answer_only_phone_cannot_change_how_far():
    assert not phone_gate.answer_only_allowed(
        "http", "POST", "/api/carry/cards/review-abc"
    )
    assert not phone_gate.answer_only_allowed("http", "PUT", "/api/carry/rules")
    # It still answers the card the way it could before.
    assert phone_gate.answer_only_allowed(
        "http", "POST", "/api/decisions/review-abc/yes"
    )


# --------------------------------------------------------------------------- #
# No remote: the reach stops at commit, and the card says why
# --------------------------------------------------------------------------- #
def _git(*a):
    import subprocess

    subprocess.run(["git", *a], check=True, capture_output=True)


def test_a_project_with_no_remote_stops_at_commit_and_says_why(tmp_path):
    repo = tmp_path / "acme-api"
    _git("init", "-q", "-b", "main", str(repo))
    C._REMOTE_CACHE.clear()
    assert C.has_remote(str(repo)) is False
    C.set_rule(str(repo), "pr")
    snap = C.snapshot([{"title": "api-auth", "repo": str(repo)}])
    got = C.reach(snap, title="api-auth", key="k", session_depth="", live=True)
    assert got["far"] == "commit"
    assert got["wanted"] == "pr"
    # N1: a rule that reaches main (a PR, a merge) commits and then merges
    # into main on this computer (core.merge_here), and says so; nothing
    # goes outward, Y presses it.
    assert got["here"] is True
    assert got["rule"] == "acme-api has no remote, so it merges here"
    assert C.label(got["far"], "Looks good", False) == "Looks good: commit"
    # A chip on the card is stopped the same way.
    C.set_card("k", "merge")
    snap = C.snapshot([{"title": "api-auth", "repo": str(repo)}])
    got = C.reach(snap, title="api-auth", key="k", session_depth="", live=True)
    assert got["far"] == "commit" and got["here"] is True
    # A push only ever meant the branch: it stops at commit, nothing merges.
    C.set_card("k", "push")
    snap = C.snapshot([{"title": "api-auth", "repo": str(repo)}])
    got = C.reach(snap, title="api-auth", key="k", session_depth="", live=True)
    assert got["far"] == "commit" and got["here"] is False
    assert got["rule"] == "acme-api has no remote to push to"


def test_a_local_bare_repository_counts_as_a_remote(tmp_path):
    repo, bare = tmp_path / "acme-web", tmp_path / "acme-web.git"
    _git("init", "-q", "--bare", str(bare))
    _git("init", "-q", "-b", "main", str(repo))
    _git("-C", str(repo), "remote", "add", "origin", str(bare))
    C._REMOTE_CACHE.clear()
    assert C.has_remote(str(repo)) is True
    C.set_rule(str(repo), "pr")
    snap = C.snapshot([{"title": "release-notes", "repo": str(repo)}])
    got = C.reach(snap, title="release-notes", key="k2", session_depth="", live=True)
    assert got["far"] == "pr" and "wanted" not in got


def test_git_that_cannot_say_never_stops_the_reach(tmp_path):
    C._REMOTE_CACHE.clear()
    assert C.has_remote(str(tmp_path / "not-a-repo")) is None
    snap = {
        "seed": "new",
        "rules": {},
        "cards": {},
        "projects": {"t": "p"},
        "remotes": {"t": None},
    }
    assert C.reach(snap, title="t", key="k", session_depth="", live=True)["far"] == "pr"


def test_a_session_s_project_is_keyed_as_settings_keys_it(tmp_path):
    """The live row's ``repo`` is the name; ``path`` is the folder Settings ›
    Projects (repo_bases: the session's Path) keys the project by. A rule set
    on the project's page is the one its cards read."""
    import os

    repo = tmp_path / "acme-api"
    _git("init", "-q", "-b", "main", str(repo))
    C._PROJECT_CACHE.clear()
    snap = C.snapshot([{"title": "api-auth", "repo": "acme-api", "path": str(repo)}])
    assert snap["projects"]["api-auth"] == os.path.realpath(str(repo))
    C.set_rule(os.path.realpath(str(repo)), "commit")
    snap = C.snapshot([{"title": "api-auth", "repo": "acme-api", "path": str(repo)}])
    got = C.reach(snap, title="api-auth", key="k", session_depth="", live=True)
    assert (got["far"], got["rule"]) == ("commit", "set for acme-api")
    # A bare name is never read as a folder of the server's own.
    assert C.snapshot([{"title": "x", "repo": "acme-api"}])["projects"] == {}


# --------------------------------------------------------------------------- #
# Already committed by its agent (judge 10, daily 4)
# --------------------------------------------------------------------------- #
#: What the server's row says for a session whose agent committed its work
#: (seen in the scratch app, trip-export).
COMMITTED = {
    "stage": "committed",
    "diff_stat": {
        "files": 2,
        "additions": 4,
        "deletions": 0,
        "uncommitted": {"files": 0, "additions": 0, "deletions": 0},
    },
}


@pytest.mark.parametrize(
    "far,label,effect",
    [
        (
            "commit",
            "Looks great: already committed",
            "Already committed on feat/csv-export",
        ),
        ("push", "Looks great: commit, push", "Already committed; pushes it to origin"),
        (
            "pr",
            "Looks great: commit, push, open PR",
            "Already committed; pushes it and opens a PR into main",
        ),
    ],
)
def test_a_yes_on_work_its_agent_committed_says_already_committed(
    acme, far, label, effect
):
    _seed("new", rules={"acme/acme-api": far})
    card = _card(rows=[_row(**COMMITTED)])
    assert card["yes"]["label"] == label
    assert card["yes"]["effect"] == effect
    assert "Commits" not in card["yes"]["effect"]


@pytest.mark.parametrize(
    "rows_extra,effect",
    [
        (
            COMMITTED,
            "Already committed; merges feat/csv-export into main on this computer",
        ),
        ({}, "Commits it, then merges feat/csv-export into main on this computer"),
    ],
)
def test_a_yes_on_a_project_with_no_remote_merges_into_main_here(
    acme, monkeypatch, rows_extra, effect
):
    """N1: "Looks great: already committed" only answered the card and left
    the work on its branch; with no remote a Yes whose rule reaches main
    says it merges into main here (core.merge_here), committed or not."""
    monkeypatch.setattr(C, "has_remote", lambda path: False)
    _seed("new", rules={"acme/acme-api": "pr"})
    card = _card(rows=[_row(**rows_extra)])
    assert card["yes"]["label"] == "Looks great: merge into main here"
    assert card["yes"]["effect"] == effect


def test_uncommitted_changes_left_still_commit(acme):
    _seed("new", rules={"acme/acme-api": "commit"})
    dirty = dict(COMMITTED, diff_stat={"uncommitted": {"files": 1}})
    card = _card(rows=[_row(**dirty)])
    assert card["yes"]["effect"] == "Commits the work on feat/csv-export"
    assert D.committed(_row(**COMMITTED)) is True
    assert D.committed(_row(stage="agent")) is False


def test_the_press_on_committed_work_says_already_committed_never_nothing_was_done():
    from backend.web.addons.todo import review as R

    card = {"branch": "feat/csv-export", "base": "main", "verdict": {}}
    assert R._on_its_way("commit", card, True) == (
        "Marked reviewed. Already committed on feat/csv-export"
    )
    assert "Committing" not in R._on_its_way("push", card, True)
    done = dict(card, verdict={"shipping": "commit", "committed_before": True})
    assert R.outcome_line(done, {"state": "done"}) == (
        "Already committed on feat/csv-export",
        True,
    )
    # Stopped later (a push that failed): the commit counts as done.
    got = C.steps_done({"commits": 0, "step": ""})
    assert got == []  # the record alone: nothing this run did
