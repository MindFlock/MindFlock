"""User-rebindable keyboard shortcuts: the docs.

Settings › Keyboard is the editor (the "?" sheet only reads) — click a row's
keys, press the new combo — with per-row reset (↺) and a Reset all button. Overrides
live per-device in localStorage ("mf_keymap"). The JS/CSS hooks are pinned
against their source modules in
frontend/src/__tests__/keymapRebindWiring.test.ts; this checks the user docs.
"""

from __future__ import annotations


def test_docs_describe_rebinding():
    with open("docs/web-ui.md", encoding="utf-8") as f:
        text = f.read()
    # Settings › Keyboard (T-070): its "Reset all" clears every rebind.
    assert "**Reset all**" in text
    assert "Settings › Keyboard" in text
    assert "localStorage" in text
