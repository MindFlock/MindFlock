"""Every way of saying a clock, with every way of saying a day, in every
order: a reminder or a run is set for exactly that, or it is asked. Never
another time (judge 14 found them one by one; this tries them all)."""

from __future__ import annotations

import collections
import time

import pytest

from backend.web.core import message_kind as mk

#: Tuesday 29 December 2026, 14:10.
NOW = time.mktime((2026, 12, 29, 14, 10, 0, 0, 0, -1))
#: words → every right answer (a bare hour is read as the likely half).
CLOCKS = {
    "at 3": ["15:00"],
    "at 3pm": ["15:00"],
    "3pm": ["15:00"],
    "at 3:30": ["15:30"],
    "at 3.30": ["15:30"],
    "at 15:30": ["15:30"],
    "at 9": ["09:00", "21:00"],
    "at 9am": ["09:00"],
    "9:15am": ["09:15"],
    "at noon": ["12:00"],
    "noon": ["12:00"],
    "at midnight": ["23:59"],
    "at half past 4": ["16:30"],
    "at quarter to 5": ["16:45"],
    "around 5": ["17:00"],
    "at 5ish": ["17:00"],
    "at 12": ["12:00"],
    "": ["09:00"],
}
DAYS = {
    "tomorrow": "2026-12-30",
    "tmrw": "2026-12-30",
    "tomorow": "2026-12-30",
    "the day after tomorrow": "2026-12-31",
    "friday": "2027-01-01",
    "on friday": "2027-01-01",
    "this friday": "2027-01-01",
    "next monday": "2027-01-04",
    "on monday": "2027-01-04",
    "on thurs": "2026-12-31",
    "on jan 5": "2027-01-05",
    "on 5 jan": "2027-01-05",
    "on the 5th": "2027-01-05",
    "in 2 days": "2026-12-31",
}
ORDERS = [
    "{lead}{day} {clock} to {do}",
    "{lead}{clock} {day} to {do}",
    "{lead}to {do} {day} {clock}",
    "{lead}to {do} {clock} {day}",
    "{lead}{day} to {do} {clock}",
]
RUNS = [
    "{do} {day} {clock}",
    "{do} {clock} {day}",
    "{day} {clock} {do}",
    "{clock} {day} {do}",
]


def _sweep(orders, do, lead=""):
    wrong, asked, right = [], [], 0
    for order in orders:
        for day, date in DAYS.items():
            for clock, hours in CLOCKS.items():
                t = " ".join(
                    order.format(lead=lead, day=day, clock=clock, do=do).split()
                )
                k = mk.kind_of(t, [], now=NOW) or {}
                due = k.get("due") or (k.get("schedule") or {}).get("once") or ""
                if due in [date + "T" + h for h in hours]:
                    right += 1
                elif due:
                    wrong.append((t, due))
                else:
                    asked.append(t)
    return wrong, asked, right


@pytest.mark.parametrize(
    "orders, do, lead",
    [
        (ORDERS, "call sam", "remind me "),
        (ORDERS, "read chapter 7 of the book", "remind me "),
        (RUNS, "run the tests on acme-api", ""),
        (RUNS, "call the bank", ""),
    ],
)
def test_the_time_said_or_a_question(orders, do, lead):
    wrong, asked, right = _sweep(orders, do, lead)
    assert not wrong, "%d wrong, first: %s" % (len(wrong), wrong[:12])
    # And it does read them: a question for all would pass the line above.
    assert right > 9 * len(asked), "%d right, %d asked, %s" % (
        right,
        len(asked),
        collections.Counter(asked).most_common(8),
    )


@pytest.mark.parametrize(
    "wait, due",
    [
        ("in 20 min", "14:30"),
        ("in 20 minutes", "14:30"),
        ("in an hour", "15:10"),
        ("in half an hour", "14:40"),
        ("in an hour and a half", "15:40"),
        ("in 2 hours", "16:10"),
        ("in 1 hour 15 min", "15:25"),
        ("in an hour and 15", "15:25"),
        ("in 2 hours and 30 minutes", "16:40"),
        ("in 2h30", "16:40"),
        ("in 90m", "15:40"),
    ],
)
@pytest.mark.parametrize(
    "order",
    [
        "remind me {wait} to call sam",
        "remind me to call sam {wait}",
        "{wait} remind me to call sam",
        "todo: call sam {wait}",
        "call the bank {wait}",
        "run the tests on acme-api {wait}",
        "{wait} run the tests on acme-api",
    ],
)
def test_a_wait_is_counted_from_now(order, wait, due):
    k = mk.kind_of(order.format(wait=wait), [], now=NOW)
    got = k.get("due") or k["schedule"]["once"]
    assert got == "2026-12-29T" + due, k


@pytest.mark.parametrize(
    "words",
    [
        "acme-api: the link should expire in 20 min",
        "make the build run in 5 minutes",
        "the export takes too long, it must finish in an hour",
    ],
)
def test_how_long_a_thing_takes_is_not_when_to_do_it(words):
    k = mk.kind_of(words, [], now=NOW)
    assert k is None or not (k.get("due") or k.get("schedule")), k
