"""The phone's empty Not done list says "done" only when it is true (day-two
audit, e): set-aside work is counted, in the web's words
(frontend/src/lib/workOpen.ts allDoneWords)."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
PHONE = (ROOT / "backend/web/static/mobile-home.js").read_text(encoding="utf-8")
WEB = (ROOT / "frontend/src/lib/workOpen.ts").read_text(encoding="utf-8")
WORDS = '"Everything you started is done or set aside: " + aside + " set aside."'


def test_the_phone_and_the_web_count_set_aside_work_in_one_sentence():
    assert WORDS in PHONE and WORDS in WEB
    assert 'el("p", "v1-work-done", allDone(aside.length))' in PHONE
    assert 'el("p", "v1-work-done", ALL_DONE)' not in PHONE
