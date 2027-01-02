"""message_kind: days the words are ABOUT are never when to run them.

u10, the phone walk as a new person: the first task typed into Home,
"Change the opening hours on the bakery site to Monday to Saturday", was
held as "“Monday” is not a time I can read"; "Fix the banner that says open
Monday" became a one-off schedule with its prompt cut. The rule (the lead):
a day is a time only where a time goes (leading, after every / on / by /
next …, or with a clock); otherwise it is content, and the task runs now,
whole. Said as when, a day still schedules exactly as before.
"""

from __future__ import annotations

import pytest

from backend.web.core import message_kind as mk
from tests.unit.router_kinds_corpus import NOW  # Monday 28 Dec 2026, 10:00

#: (text, kind, "when" or the unclear word, prompt) — kind None: new work.
CASES = [
    # the walk's three lines
    ("Change the opening hours on the bakery site to Monday to Saturday", None, "", ""),
    ("Fix the banner that says open Monday", None, "", ""),
    ("Show Monday to Friday on the contact page", None, "", ""),
    # ten more of the kind
    ("Show Mon-Fri on the contact page", None, "", ""),
    ("Make the footer say we are closed on Sunday", None, "", ""),
    ('Put "Open Tuesday" on the banner', None, "", ""),
    ("Update the hours page: open Tuesday through Sunday", None, "", ""),
    ("Post the Monday update to the blog", None, "", ""),
    ("Rename the Friday job to nightly", None, "", ""),
    ("show Monday and Tuesday on the hours page", None, "", ""),
    ("send the report Monday", None, "", ""),
    (
        "every Friday change the banner to say open Monday to Saturday",
        "schedule",
        "Fridays at 9:00",
        "Change the banner to say open Monday to Saturday",
    ),
    (
        "deploy the site Monday at 9",
        "schedule",
        "Once Mon 4 Jan at 9:00",
        "Deploy the site",
    ),
    # said as when: as before
    ("every Monday run the tests", "schedule", "Mondays at 9:00", "Run the tests"),
    ("run the tests on Monday", "schedule", "Once Mon 4 Jan at 9:00", "Run the tests"),
    (
        "next Tuesday rotate the keys",
        "schedule",
        "Once Tue 5 Jan at 9:00",
        "Rotate the keys",
    ),
    (
        "friday at 3pm rotate the staging keys",
        "schedule",
        "Once Fri 1 Jan at 15:00",
        "Rotate the staging keys",
    ),
    (
        "remind me to call the bank on Monday",
        "remind",
        "Once Mon 4 Jan at 9:00",
        "Call the bank",
    ),
    # a range said as when is asked about, never guessed
    ("from Monday to Friday run the tests at 9am", "schedule", "Monday", ""),
    ("every Monday to Friday run the tests", "schedule", "Friday", ""),
]


@pytest.mark.parametrize("text,kind,when,prompt", CASES, ids=[c[0][:40] for c in CASES])
def test_a_day_is_a_time_only_where_a_time_goes(text, kind, when, prompt):
    got = mk.kind_of(text, [], now=NOW)
    if kind is None:
        assert got is None, got
        return
    assert got["kind"] == kind, got
    assert (got.get("when") or got.get("unclear")) == when, got
    assert (got.get("prompt") or got.get("text") or "") == prompt, got
