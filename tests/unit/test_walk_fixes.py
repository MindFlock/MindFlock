"""The faults the round-8 timed walk found (docs/qa/1.0-round-8.md), held
by tests: each fails without its fix."""

from __future__ import annotations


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
