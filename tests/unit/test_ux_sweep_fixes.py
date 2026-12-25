"""The UI problems a ux-sweep run found (2026-11-25) stay fixed: controls in
the app's font, symbol-only buttons named, phone keys named, phone sheets
modal and closable with Escape, tiny controls with a 24px hit area."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
FE = ROOT / "frontend" / "src"
STATIC = ROOT / "backend" / "web" / "static"


def _read(p: Path) -> str:
    return p.read_text(encoding="utf-8")


def test_controls_inherit_the_app_font():
    css = _read(FE / "styles" / "base.css")
    assert re.search(
        r"button,\s*input,\s*select,\s*textarea\s*\{\s*font-family:\s*inherit;", css
    )


def test_symbol_only_buttons_carry_a_name():
    assert (
        'aria-label={pinOpen ? "Collapse the prompt to one line" : "Show the whole prompt"}'
        in _read(FE / "components" / "grid" / "Pane.tsx")
    )
    # The bell is a ui/Popover (T-024): its one head action is named by its
    # label (aria-label and tooltip), and Notification settings is a worded
    # footer row.
    bell = _read(FE / "components" / "NotificationsBell.tsx")
    assert 'icon: "trash",\n                  label: "Clear all",' in bell
    assert 'label: "Notification settings", icon: "gear"' in bell
    assert "aria-label={action.label}" in _read(
        FE / "components" / "ui" / "Popover.tsx"
    )
    assert (
        _read(FE / "components" / "AnswerStrip.tsx").count(
            'aria-label="Open the prompt"'
        )
        == 2
    )


def test_settings_has_one_spelling():
    assert 'aria-label="Open Settings"' in _read(FE / "components" / "TopBar.tsx")


def test_phone_keys_are_named():
    html = _read(STATIC / "mobile.html")
    for key, label in (
        ("up", "Arrow up"),
        ("down", "Arrow down"),
        ("left", "Arrow left"),
        ("right", "Arrow right"),
        ("enter", "Enter"),
    ):
        assert f'data-key="{key}" aria-label="{label}"' in html


def test_phone_sheets_are_modal_and_escape_closes_them():
    html = _read(STATIC / "mobile.html")
    for sid in (
        "sessions-sheet",
        "act-sheet",
        "hub-sheet",
        "recent-sheet",
        "ask-sheet",
    ):
        tag = re.search(r'<div id="%s"[^>]*>' % sid, html).group(0)
        assert 'aria-modal="true"' in tag, sid
    assert 'id="sessions-done"' in html
    js = _read(STATIC / "mobile.js")
    assert "function dismissSheet(el)" in js
    assert re.search(
        r'ev\.key !== "Escape"[\s\S]{0,1200}dismissSheet\(open\[open\.length - 1\]\)',
        js,
    )


def test_tiny_controls_get_a_24px_hit_area():
    for path, sel in (
        (
            FE / "components" / "sidebar" / "Sidebar.css",
            "#sidebar-footer .foot-link::after",
        ),
        (FE / "components" / "sidebar" / "SidebarRow.css", ".inst .fold-kids::after"),
        (
            FE / "components" / "grid" / "Pane.css",
            ".prompt-pin .prompt-pin-mark::after",
        ),
    ):
        assert sel + " {" in _read(path), sel
    # The bars' small controls are 24 px themselves (the version word that
    # needed a hit area left the upper bar in 1.0, T-019).
    chev = _read(FE / "components" / "LowerBar.css")
    chev = chev[chev.index(".lb-chev {") :].split("}")[0]
    assert "width: 24px;" in chev and "height: var(--button-h-sm);" in chev
