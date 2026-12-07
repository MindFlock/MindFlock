"""The follow-ups' when text (addons/followup/when.py): the grammar in
docs/followups.md "When text", in LOCAL time, with a fixed clock.

The clock is Wednesday 2026-12-09 10:00 local, so "today" / "tomorrow" /
weekday arithmetic is predictable whatever day the suite runs."""

from __future__ import annotations

import datetime as dt

import pytest

from backend.web.addons.followup import when as W

NOW = dt.datetime(2026, 12, 9, 10, 0).timestamp()  # a Wednesday


def at(day: int, hour: int, minute: int = 0, month: int = 12, year: int = 2026):
    return dt.datetime(year, month, day, hour, minute).timestamp()


def one(text: str, now: float = NOW) -> float:
    times = W.parse_when(text, now)
    assert len(times) == 1, times
    return times[0]


@pytest.mark.parametrize(
    "text,minutes",
    [
        ("in 30m", 30),
        ("in 3h", 180),
        ("in 2d", 2880),
        ("in 1w", 10080),
        ("in 90 minutes", 90),
        ("in 2 hours", 120),
        ("in 3 days", 3 * 1440),
        ("in 2 weeks", 2 * 10080),
        ("3h", 180),
        ("2d", 2880),
        ("IN 45 MIN", 45),
    ],
)
def test_durations(text, minutes):
    assert one(text) == NOW + minutes * 60


def test_now():
    assert one("now") == NOW


def test_named_times():
    assert one("tonight") == at(9, 21)
    assert one("tomorrow") == at(10, 9)
    assert one("tomorrow 2pm") == at(10, 14)
    assert one("tomorrow at 14:30") == at(10, 14, 30)
    assert one("eod") == at(9, 17)
    assert one("end of day") == at(9, 17)


def test_tonight_and_eod_roll_to_tomorrow_once_past():
    late = at(9, 22)
    assert one("tonight", late) == at(10, 21)
    assert one("eod", late) == at(10, 17)


def test_weekdays():
    assert one("fri") == at(11, 9)
    assert one("friday 4pm") == at(11, 16)
    assert one("mon") == at(14, 9)
    assert one("Tuesday") == at(15, 9)


def test_today_counts_only_while_its_time_is_ahead():
    # It is Wednesday 10:00: "wed 4pm" is today, "wed" (09:00) is next week.
    assert one("wed 4pm") == at(9, 16)
    assert one("wed") == at(16, 9)
    assert one("wednesday 10:00") == at(16, 10)


def test_next_week_is_next_monday_even_on_a_monday():
    assert one("next week") == at(14, 9)
    monday = at(14, 8)
    assert one("next week", monday) == at(21, 9)


def test_bare_times_today_or_tomorrow():
    assert one("14:00") == at(9, 14)
    assert one("5:30pm") == at(9, 17, 30)
    assert one("9am") == at(10, 9)  # 09:00 has passed: tomorrow
    assert one("10:00") == at(10, 10)  # exactly now is not "ahead"
    assert one("at 11am") == at(9, 11)
    assert one("noon") == at(9, 12)
    assert one("12am") == at(10, 0)
    assert one("12pm") == at(9, 12)


def test_dates():
    assert one("2026-12-12") == at(12, 9)
    assert one("2026-12-12 14:00") == at(12, 14)
    assert one("2026-12-12T14:00") == at(12, 14)
    assert one("2027-01-05 3pm") == at(5, 15, month=1, year=2027)


def test_several_checkpoints_sorted_and_deduped():
    times = W.parse_when("fri, in 3h; tomorrow then in 3h", NOW)
    assert times == [NOW + 3 * 3600, at(10, 9), at(11, 9)]


@pytest.mark.parametrize(
    "text,needle",
    [
        ("", "say when"),
        ("   ", "say when"),
        ("soonish", "'soonish'"),
        ("tomorrow 25pm", "'tomorrow 25pm'"),
        ("fri at lunch", "'fri at lunch'"),
        ("9", "'9'"),  # a bare number is neither half of the day
        ("13pm", "'13pm'"),
        ("2026-02-30", "not a real date"),
        ("2026-12-01", "in the past"),
        ("in 0h", "not ahead"),
        ("in 3 parsecs", "'in 3 parsecs'"),
    ],
)
def test_bad_input_names_the_failing_piece(text, needle):
    with pytest.raises(ValueError) as err:
        W.parse_when(text, NOW)
    assert needle in str(err.value)


def test_one_bad_piece_fails_the_whole_text():
    with pytest.raises(ValueError, match="'blah'"):
        W.parse_when("tomorrow, blah, fri", NOW)


@pytest.mark.parametrize(
    "text,minutes",
    [
        ("30m", 30),
        ("6h", 360),
        ("1d", 1440),
        ("1w", 10080),
        ("15m", 15),
        ("every 6 hours", 360),
        ("2 days", 2880),
    ],
)
def test_every(text, minutes):
    assert W.parse_every(text) == minutes


@pytest.mark.parametrize("text", ["10m", "", "often", "in 6h", "6", "-1h"])
def test_every_rejects(text):
    with pytest.raises(ValueError):
        W.parse_every(text)


def test_labels():
    assert W.label(at(9, 14), NOW) == "today 14:00"
    assert W.label(at(10, 9), NOW) == "tomorrow 09:00"
    assert W.label(at(11, 16), NOW) == "Fri 11 Dec 16:00"
    assert W.label(at(5, 15, month=1, year=2027), NOW) == "Tue 05 Jan 2027 15:00"
    assert W.every_label(360) == "every 6 h"
    assert W.every_label(1440) == "every 1 d"
    assert W.every_label(90) == "every 90 min"
    assert W.every_label(None) == ""
