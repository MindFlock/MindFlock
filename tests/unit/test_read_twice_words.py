"""Lines a first-time person read twice (docs/qa/1.0-judge3-newcomer.md,
"Words and sentences I had to read twice"), rewritten plainly: the phone's
menu (line 15) and the Judge stop's summary (line 18)."""

from __future__ import annotations

from pathlib import Path

from backend.web.core import flights as _flights  # noqa: F401 — registers kinds
from backend.web.core.flight_kinds import judge

ROOT = Path(__file__).resolve().parents[2]
MOBILE = (ROOT / "backend" / "web" / "static" / "mobile.js").read_text()


def test_the_phone_menu_says_where_sessions_open_and_what_the_reader_is():
    assert "off: sessions open on Terminal" not in MOBILE
    assert "on: sessions open on Reader" not in MOBILE
    assert (
        '"now on Terminal, and a finished one on the Reader, which shows the'
        ' conversation as plain text"' in MOBILE
    )
    assert '"now on the Reader; tap to open them on Terminal again"' in MOBILE
    # The row's own name stays: the phone parity walk taps it by name.
    assert 'row("Open sessions on the Reader"' in MOBILE


def test_the_phone_menu_says_what_extensions_are_for():
    assert "the database and the other add-ons" not in MOBILE
    assert "turn add-ons on or off, on your computer's page" in MOBILE


def test_the_judge_stop_says_what_a_later_stop_does_with_its_answer():
    _flights.install_kinds()
    summary = _flights.STEP_KINDS[judge.KIND]["summary"]
    assert "(judge is yes)" not in summary
    assert "only when the answer is yes" in summary
