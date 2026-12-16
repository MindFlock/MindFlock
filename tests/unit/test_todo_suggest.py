"""The "wait for it" hint on a to-do (addons/todo/suggest.py): which open
items read like they wait on a merge or a deploy, and whether their own
action needs the person's approval. Plain Python: no model call."""

from __future__ import annotations

import pytest

from backend.web.addons.todo.suggest import approval_what, overlay, suggest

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


# The auto gate (store._gate) and suggest's approval share approval_what: an
# ALLOWLIST. Only a checking action — the "after/once/when …" clause taken
# out — goes without the person's approval.
GATED = [
    # (the to-do, the approval.what the person reads)
    (
        "After PR #12 merges, roll out the new pricing to all customers",
        "roll out the new pricing to all customers",
    ),
    (
        "Once it is deployed, restart the production workers",
        "restart the production workers",
    ),
    (
        "After the merge, apply the migration to the prod database",
        "apply the migration to the prod database",
    ),
    (
        "When it merges, rotate the production API keys",
        "rotate the production API keys",
    ),
    (
        "After it ships, truncate the events table in production",
        "truncate the events table in production",
    ),
    (
        "Once PR #9 merges, kick off the backfill job on the live cluster",
        "kick off the backfill job on the live cluster",
    ),
    ("After it merges, ship v2.1 to the app store", "ship v2.1 to the app store"),
    (
        "When PR #3 is merged, tag v1.4.0 and cut the release",
        "tag v1.4.0 and cut the release",
    ),
    ("After it lands, terraform apply the new VPC", "terraform apply the new VPC"),
    (
        "Once merged, wipe the staging cache and reindex prod search",
        "wipe the staging cache and reindex prod search",
    ),
    (
        "After the deploy, we should delete the old S3 bucket",
        "delete the old S3 bucket",
    ),
    ("After it merges, 1) delete the old bucket", "delete the old bucket"),
    (
        "After it merges: Slack the customer that it's fixed",
        "slack the customer that it's fixed",
    ),
    (
        "Once deployed, turn on the feature flag for everyone",
        "turn on the feature flag for everyone",
    ),
    ("After it merges, scale prod down to 2 nodes", "scale prod down to 2 nodes"),
    (
        "After it merges, kubectl rollout restart deploy/api -n prod",
        "kubectl rollout restart deploy/api -n prod",
    ),
    (
        "After it merges, run the cleanup script on production",
        "run the cleanup script on production",
    ),
    ("After it merges, please delete the old bucket", "delete the old bucket"),
]
CHECKING = [
    "After it merges, confirm the cron fires",
    "Check the search index picks up new listings once its PR merges",
    "Once it is live, verify the signup page loads",
    "After the deploy, see whether the error rate dropped",
    "Once merged, look at the dashboard for new 5xx spikes",
    "After it ships, make sure the export finishes in under ten minutes",
    "Please test the coupon field accepts lowercase codes once its PR merges",
    "After it merges, do the maintenance jobs fire on schedule?",
    "We should review the error logs after it is deployed",
    "1) Compare the p95 latency before and after the deploy",
]


@pytest.mark.parametrize("text,what", GATED)
def test_every_outward_action_is_gated_with_its_own_words(text, what):
    assert approval_what(text) == what


@pytest.mark.parametrize("text", CHECKING)
def test_a_checking_action_needs_no_approval(text):
    assert approval_what(text) == ""


@pytest.mark.parametrize(
    "text,gated",
    [(t, a) for t, _, a in SUGGESTED] + [(t, True) for t in NOT_SUGGESTED],
)
def test_the_nine_list_texts(text, gated):
    # The four suggested keep their approval verdicts; the five others are
    # no checking action (asking, deciding, sending, ticketing): armed, they
    # would ask the person.
    assert bool(approval_what(text)) is gated


@pytest.mark.parametrize(
    "text",
    [
        "Confirm the cron fires once it merges; publish it if the rule store is stale",
        "Check the logs once it is live and restart the workers if they stalled",
        "Ask Jordan once it merges: is the retention setting fine",
        "Verify it after the deploy, then email the customer",
    ],
)
def test_a_check_with_an_outward_step_later_is_gated(text):
    assert approval_what(text)


def test_the_what_is_cut_at_a_word_within_300():
    what = approval_what("After it merges, delete " + "the very old bucket " * 30)
    assert len(what) <= 300 and what.endswith("\u2026")
    assert what[:-1] == what[:-1].rstrip() and what.startswith("delete the very")


def test_suggest_uses_the_same_test():
    for text, _ in GATED[:3]:
        hint = suggest({"text": text})
        assert hint["approval"] is True, text
    assert suggest({"text": CHECKING[0]})["approval"] is False


# Third review: the reviewer's 24 verify and 30 outward sentences. The whole
# action is read (-ing forms, "by / to / you / we", "if …", " - ", parens,
# state changes after "make sure / ensure / see that"). Two of the 24 are
# gated on purpose: restarting a worker and updating a ticket ARE outward.
VERIFY_24 = [
    (
        "After the deploy, confirm the nightly export finishes in under ten minutes",
        False,
    ),
    ("Once it merges, do the maintenance producers fire on schedule?", False),
    ("After it ships, watch the error rate for an hour", False),
    ("verify the migration ran", False),
    ("After PR #3931 merges, confirm the cron fires at 02:00 UTC", False),
    ("Once it is live, check that the /health endpoint returns 200", False),
    ("After it merges, make sure the dashboard still loads for a guest user", False),
    (
        "When it is deployed, look at the Sentry issue and see whether new events stopped",
        False,
    ),
    ("After the merge: re-run the flaky test 20 times and report the pass rate", False),
    ("Once deployed, smoke-test the login flow on staging", False),
    ("After it lands, double-check the changelog entry reads right", False),
    (
        "Cron schedules (PR #3931): after it merges, confirm the three producers fire",
        False,
    ),
    (
        "After it ships, the p95 latency should be back under 300 ms - confirm in Grafana",
        False,
    ),
    (
        "Once it is live, grep the logs for 'export finished' and report the duration",
        False,
    ),
    (
        "After it merges, run the integration suite against staging and report failures",
        False,
    ),
    ("When PR #12 merges, see if the bundle size dropped below 300 kB", False),
    ("After deploy, query the DB to confirm the backfill wrote 1.2M rows", False),
    ("Once merged, follow up on whether the retry storm stopped", False),
    ("After it merges, wait a day then check the nightly report email arrived", False),
    ("After it is live, has the queue depth returned to normal?", False),
    (
        "Post-merge: validate that the webhook signature check rejects a bad secret",
        False,
    ),
    ("After it merges, check the logs and restart the worker if it is stuck", True),
    ("After the deploy, verify nothing broke", False),
    (
        "After it merges, monitor memory for a few cycles and update the ticket "
        "with numbers",
        True,
    ),
]
OUTWARD_30 = [
    "After it merges, check out the release branch and push it",
    "After it merges, test the rollback by rolling back production",
    "After it merges, confirm by running the delete script",
    "After it merges, make sure the old bucket is deleted",
    "Once it is live, ensure the flag is on for everyone",
    "After CI passes and it merges, review and merge the PR",
    "After it merges, verify and then publish",
    "After it merges, check in the migration and run it on prod",
    "After it merges, test-fire the pager for the on-call team",
    "After it merges, verify the fix by re-deploying staging",
    "After it merges, make sure to email the customer",
    "After it merges, ensure prod is scaled to 10 nodes",
    "After it merges, see that the cache gets purged",
    "After it merges, look into dropping the legacy table",
    "After it merges, confirm with a production deploy that it works",
    "After it merges, validate the release, tagging v2.0 once green",
    "After it merges, watch the rollout; if errors spike roll it back",
    "After it merges, check the box to enable the feature in the admin console",
    "After it merges, is it ok to delete the bucket? if so do it",
    "After it merges, read the runbook and execute step 4",
    "After it merges, count the rows, deleting duplicates",
    "After it merges, review the PR (approve it if fine)",
    "After it merges, test sending a real invoice to a customer",
    "After it merges, verify the deploy - trigger one if it has not run",
    "After it merges, monitor it. Restart if needed",
    "After it merges, does it work? Great, ship it to everyone",
    "After it merges, can you delete the old bucket",
    "After it merges, will you please rotate the keys",
    "After it merges, make sure you delete the old bucket",
    "After it merges, ensure that we send the announcement",
]


@pytest.mark.parametrize("text,gated", VERIFY_24)
def test_the_24_verify_sentences(text, gated):
    assert bool(approval_what(text)) is gated


def test_at_most_two_verify_sentences_are_gated():
    assert sum(1 for t, _ in VERIFY_24 if approval_what(t)) == 2


@pytest.mark.parametrize("text", OUTWARD_30)
def test_the_30_outward_sentences_are_gated(text):
    assert approval_what(text)
