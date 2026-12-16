"""The "wait for it" hint on a to-do (addons/todo/suggest.py): which open
items read like they wait on a merge or a deploy, and whether their own
action needs the person's approval. Plain Python: no model call."""

from __future__ import annotations

import pytest

from backend.web.addons.todo.suggest import outward_action, overlay, suggest

PR = "https://github.com/acme/widgets/pull/12"

# proof g: the nine example to-dos (invented names): 4 suggested, 5 not.
SUGGESTED = [
    (
        "after it ships to production, forget the brand's dropped rows so the "
        "next daily run re-judges them",
        "live",
        True,
    ),
    (
        "confirm production serves the new social stack after deploy; publish "
        "it if the rule store holds an older body",
        "live",
        True,  # "confirm …; publish if": it may publish, so the person approves
    ),
    (
        "Config-driven cron schedules (PR #3931): after it merges and runs a "
        "few cycles, do the maintenance producers fire on schedule",
        "live",
        False,
    ),
    (
        "Deploy the Takedowns board to production Grafana once its PR merges",
        "pr_merged",
        True,
    ),
]
NOT_SUGGESTED = [
    # No event to wait for: a ticket to write now, the person's or an agent's.
    "Ticket the top three takedown hand-off reasons",
    "Ask Dana: trademark notice subject line for the new region",
    "Ask Jordan: is the retention setting acceptable for the pilot",
    "Send Morgan the bot's eligibility rules before Friday",
    "Decide: should Ops Agent sign its notes",
]


@pytest.mark.parametrize("text,on,approval", SUGGESTED)
def test_the_four_that_wait_on_an_event(text, on, approval):
    got = suggest({"id": "x", "text": text, "done": False})
    assert got is not None, text
    assert got["on"] == on and got["approval"] is approval
    assert got["why"].startswith('It says "')
    assert ("approve" in got["why"]) is approval


@pytest.mark.parametrize("text", NOT_SUGGESTED)
def test_the_five_that_do_not(text):
    assert suggest({"id": "x", "text": text, "done": False}) is None


def test_four_of_nine():
    texts = [t for t, _, _ in SUGGESTED] + NOT_SUGGESTED
    hits = [t for t in texts if suggest({"text": t})]
    assert len(texts) == 9 and len(hits) == 4


def test_person_items_get_nothing_even_with_an_event():
    for text in (
        "Ask Dana once it merges whether the copy reads right",
        "Talk to Riley after it ships",
        "Decide after deploy whether to keep the flag",
        "Send Morgan the notes once it is live",
    ):
        assert suggest({"text": text}) is None, text


def test_a_noun_deploy_is_not_an_outward_verb():
    got = suggest({"text": "Confirm the deploy is green after it merges"})
    assert got == {
        "on": "pr_merged",
        "approval": False,
        "why": 'It says "after it merges": an agent can check it once it merges.',
    }


def test_pr_url_from_the_item_or_its_words():
    assert suggest({"text": "Check it after it merges", "pr_url": PR})["pr_url"] == PR
    got = suggest({"text": "Check the board after it merges (%s)" % PR})
    assert got["pr_url"] == PR
    got = suggest({"text": "Check the board", "details": "Once it ships: %s" % PR})
    assert got["on"] == "live" and got["pr_url"] == PR


def test_done_or_already_waiting_or_cancelled_gets_nothing():
    text = "Deploy it once its PR merges"
    assert suggest({"text": text, "done": True}) is None
    assert (
        suggest({"text": text, "wait": {"on": "pr_merged", "state": "waiting"}}) is None
    )
    assert (
        suggest({"text": text, "wait": {"on": "pr_merged", "state": "cancelled"}})
        is None
    )


def test_overlay_sets_and_clears():
    items = [
        {"text": "Deploy it once its PR merges"},
        {"text": "Buy milk", "suggest": {}},
    ]
    overlay(items)
    assert items[0]["suggest"]["on"] == "pr_merged"
    assert "suggest" not in items[1]


@pytest.mark.parametrize(
    "text,verb",
    [
        ("Deploy the board to production once its PR merges", "deploy"),
        ("After it ships to production, forget the dropped rows", "forget"),
        ("Once it merges, send Morgan the notice", "send"),
        ("Confirm the deploy is green after it merges", ""),
        ("Confirm the cron fires", ""),
    ],
)
def test_outward_action_is_the_todos_own_verb(text, verb):
    # The store gates a wait on it (finding 1b): the event clause's own words
    # ("after the deploy") never count.
    assert outward_action(text) == verb
