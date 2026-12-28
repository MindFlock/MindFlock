"""scripts/qa/contrast.py: every theme, dark and light, measured from the
tokens the app ships (T-120, SPEC §15.1).

The check must fail when a pair falls under its floor, must not let a new
failure hide behind the open list, and every theme must pass.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import time
from pathlib import Path

import pytest

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "qa" / "contrast.py"
_spec = importlib.util.spec_from_file_location("qa_contrast", _SCRIPT)
qa = importlib.util.module_from_spec(_spec)
sys.modules["qa_contrast"] = qa  # dataclasses resolve their module by name
_spec.loader.exec_module(qa)


@pytest.fixture(scope="module")
def pairs():
    return qa.run()


# --- the maths -------------------------------------------------------------


def test_contrast_matches_wcag():
    white, black = qa.parse_colour("#fff"), qa.parse_colour("#000000")
    assert qa.contrast(white, black) == pytest.approx(21.0)
    assert qa.contrast(white, white) == pytest.approx(1.0)
    # #767676 on white is the textbook 4.54:1.
    assert qa.contrast(qa.parse_colour("#767676"), white) == pytest.approx(
        4.54, abs=0.01
    )


def test_color_mix_with_transparent_is_a_tint_laid_over_the_surface():
    tint = qa.colour_mix(qa.parse_colour("#ffffff"), 0.06, qa.TRANSPARENT, None)
    assert tint[3] == pytest.approx(0.06)
    assert qa.to_text(qa.over(tint, qa.parse_colour("#000000"))) == "#0f0f0f"


def test_var_and_nested_color_mix_resolve():
    look = qa.Look(
        {
            "--a": "#000000",
            "--b": "#ffffff",
            "--c": "color-mix(in srgb, var(--a) 50%, var(--b))",
            "--d": "color-mix(in srgb, var(--c) 50%, var(--missing, #000000))",
        }
    )
    assert look.value("--c") == "#808080"
    assert look.value("--d") == "#404040"


# --- the shipped themes ------------------------------------------------------


def test_every_surface_set_is_measured_dark_and_light(pairs):
    sheets = qa.load()
    assert len(sheets.surfaces) == 25  # Swallow and the 24 bird sets
    assert len(sheets.accents) >= 11
    looks = {p.look.split(" + ")[0] for p in pairs}
    assert len(looks) == 50
    for look in looks:
        measured = {p.surface for p in pairs if p.look == look and p.role == "text"}
        assert measured == set(qa.SURFACES), look


def test_the_state_colours_and_the_primary_button_are_measured(pairs):
    roles = {(p.role, p.fg) for p in pairs}
    for state in ("--attn", "--danger", "--done"):
        assert ("status icon", state) in roles
    assert ("primary button text", "--accent-ink") in roles
    assert ("primary button text, hovered", "--accent-ink") in roles
    assert ("outlined Yes text", "--accent-text") in roles


def test_a_route_stop_still_to_come_is_measured_as_an_icon_and_passes(pairs):
    """Judge 9, finding 9: the legend's "still to come" dot (--border) could
    not be seen in dark. --route-future is measured on every surface a
    status icon sits on, dark and light, and holds 3:1."""
    dots = [p for p in pairs if p.role == "route stop to come"]
    assert {p.fg for p in dots} == {"--route-future"}
    assert {p.look.split("/")[1] for p in dots} == {"dark", "light"}
    assert len({p.look for p in dots}) == 50
    assert all(p.floor == qa.ICON and p.ok for p in dots), [
        p for p in dots if not p.ok
    ][:3]


def test_the_terminal_green_yellow_and_red_are_the_state_words():
    # termPalette.ts reads them from the tokens; the hex is the fallback.
    assert qa.load().ansi["tokens"] == {
        "green": "--done-text",
        "yellow": "--attn-text",
        "red": "--danger-text",
    }


def test_no_theme_has_a_failure_outside_the_open_list(pairs):
    new = qa.new_failures(pairs)
    assert new == [], "\n".join(qa._row(p) for p in new)


def test_every_open_entry_still_fails(pairs):
    """A fixed entry goes with its fix, so the list never covers a regression."""
    assert [o.key for o in qa.stale_open(pairs)] == []


def test_the_default_theme_fails_only_on_the_float_lift(pairs):
    swallow = [p for p in qa.failures(pairs) if p.look.startswith("swallow/")]
    assert {qa.open_for(p).key for p in swallow} <= {"float-lift"}


def test_it_takes_seconds_not_minutes():
    start = time.monotonic()
    qa.run()
    assert time.monotonic() - start < 5


# --- it fails when a pair falls under --------------------------------------


def _theme_with(surface: str, mode: str, name: str, value: str) -> str:
    sel = (
        f'html.light[data-surface="{surface}"]'
        if mode == "light"
        else f'html[data-surface="{surface}"]'
    )
    css = qa.THEME_CSS.read_text()
    block = re.search(re.escape(sel) + r" \{[^}]*\}", css).group(0)
    changed = re.sub(rf"{re.escape(name)}: #[0-9a-f]+;", f"{name}: {value};", block)
    assert changed != block
    return css.replace(block, changed)


def test_a_secondary_text_under_four_and_a_half_fails():
    sheets = qa.load(theme=_theme_with("raven", "dark", "--muted", "#55555f"))
    new = qa.new_failures(qa.run(sheets, [("dark", "raven")]))
    assert any(p.role == "secondary text" and p.fg == "--muted" for p in new)
    assert qa.main(["--look", "raven/dark"]) == 0  # the shipped set passes


def test_a_status_icon_under_three_fails():
    # A light page dark enough that the light amber sinks into it.
    sheets = qa.load(theme=_theme_with("wren", "light", "--bg", "#bfb6a6"))
    new = qa.new_failures(qa.run(sheets, [("light", "wren")]))
    assert any(p.role == "status icon" and p.fg == "--attn" for p in new)


def test_a_brightening_hover_on_the_primary_button_fails():
    system = qa.SYSTEM_CSS.read_text()
    brighter = re.sub(
        r"(\.btn-primary:hover[^{]*\{[^}]*brightness\()[\d.]+", r"\g<1>1.08", system
    )
    assert brighter != system
    new = qa.new_failures(qa.run(qa.load(system=brighter), [("dark", "")]))
    assert any(p.role == "primary button text, hovered" for p in new)


def test_the_top_box_words_on_a_coloured_bar_by_day_fail_without_the_window_text():
    # The box is filled with the window's --bg; with the bar's white words it
    # was blank on every coloured bar in light mode (the photographs, T-120).
    regions = qa.REGIONS_CSS.read_text()
    assert qa.read_topbox(regions) == ("--app-text", "--app-muted")
    bare = re.sub(r"#topbar \.tb-box \{[^}]*\}", "", regions)
    assert qa.read_topbox(bare) == ("--topbar-text", "--topbar-muted")
    new = qa.new_failures(qa.run(qa.load(regions=bare), [("light", "bluejay")]))
    assert {(p.surface, p.role) for p in new} == {
        ("top-box", "text"),
        ("top-box", "secondary text"),
    }
    assert qa.main(["--look", "bluejay/light"]) == 0


def test_an_outlined_yes_in_the_bare_accent_fails():
    # The bare accent as words falls under 4.5:1 on dark pages.
    tokens = qa.TOKENS_CSS.read_text().replace(
        "--accent-text: color-mix(in srgb, var(--accent) 40%, var(--text));",
        "--accent-text: var(--accent);",
    )
    new = qa.new_failures(qa.run(qa.load(tokens=tokens), [("dark", "")]))
    assert any(p.role == "outlined Yes text" for p in new)


def test_the_open_list_does_not_hide_a_new_pair_in_an_open_look():
    # Owl by day is open for its selected page only; its muted text is not.
    sheets = qa.load(theme=_theme_with("owl", "light", "--muted", "#9a9fa8"))
    new = qa.new_failures(qa.run(sheets, [("light", "owl")]))
    assert any(p.fg == "--muted" for p in new)


# --- nothing is left open -----------------------------------------------------


def test_every_theme_passes():
    left = qa.failures(qa.run(qa.load()))
    assert left == [], "\n".join(qa._row(p) for p in left)


def test_the_phone_draws_the_same_stop_to_come():
    """The phone's route dots (mobile.css .v1-dot) take the same token: the
    1 px --border ring was as hard to see as the desktop's dot."""
    css = (_SCRIPT.parents[2] / "backend/web/static/mobile.css").read_text(
        encoding="utf-8"
    )
    rule = re.search(r"^\.v1-dot \{([^}]*)\}", css, re.M).group(1)
    assert "background: var(--route-future)" in rule
    assert "--border" not in rule
    assert "--route-future: color-mix(" in css  # stamped from tokens.css
