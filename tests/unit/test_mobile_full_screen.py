"""The phone's session view: full screen, and the "Tap to hear" chip.

The owner, on an iPhone: "i want to be able to full screen agent", and "the
listen playback thing takes up too much space". Seen working in the preview
(scripts/preview.py, 390 × 844): the bar, tabs and cards leave and come back,
the choice survives a reload, leaving the browser's own full screen leaves
ours; the chip sits in the message row and the strip takes no row for it.
These pin the wiring."""

from __future__ import annotations

from pathlib import Path

STATIC = Path(__file__).resolve().parents[2] / "backend" / "web" / "static"


def _read(name: str) -> str:
    return (STATIC / name).read_text()


def test_full_screen_button_exit_and_what_it_hides():
    html, css, js = _read("mobile.html"), _read("mobile.css"), _read("mobile.js")
    bar = html.split('<header id="bar">')[1].split("</header>")[0]
    assert 'id="full-btn"' in bar and 'aria-pressed="false"' in bar
    assert 'id="full-exit"' in html and 'id="full-exit"' not in bar
    on = '#app.full:not([data-screen="home"])'
    for hidden in ("#bar", "#actions", "#flight-card", "#plan-card", "#verify-card"):
        assert "%s > %s," % (on, hidden) in css, hidden
    # The way back shows only in full screen, never on Home.
    assert "#full-exit { display: none; }" in css
    assert on + " > #full-exit {" in css
    # The browser's full screen where it has one; ours stands alone.
    assert "el.requestFullscreen || el.webkitRequestFullscreen" in js
    assert "p.catch(function () {});   // refused: the in-page mode stands" in js
    # Leaving the browser's full screen leaves ours; kept for the visit.
    assert "if (fullNativeHeld && fullOn()) fullSet(false, true);" in js
    assert 'sessionStorage.getItem(FULL_STORE) === "1"' in js


def test_tap_to_hear_is_a_chip_in_the_message_row():
    css, js = _read("mobile.css"), _read("mobile.js")
    assert "composerRow.insertBefore(voiceHearBtn, voiceBtn)" in js
    rule = css.split("#composer > #voice-hear {")[1].split("}")[0]
    assert "white-space: nowrap;" in rule and "text-overflow: ellipsis;" in rule
    assert "#app.typing #composer > #voice-hear { display: none; }" in css
    # Its name and tooltip keep the whole sentence; the chip says the name.
    show = js.split("function voiceHearShow(label, run) {")[1].split("\n  }\n")[0]
    assert 'voiceHearBtn.setAttribute("aria-label", label);' in show
    assert '.replace(/^Tap to hear /, "")' in show
