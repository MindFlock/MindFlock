"""Notifications about a plan waiting for a go (core.plan_card; judge
finding 1). A phone push said the agent's "Ready to code? Would you like to
proceed?" with a bare "Yes" button. Now it says what the plan card says
("Wants to start on this plan: <title>"), its Yes button names the careful
way to start and presses it (never a standing one), and its No reads
"Keep planning…". The phone page's own alert says the same.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.web.addons import notify as notify_addon
from backend.web.core import voice_actions

STATIC = Path(__file__).resolve().parents[2] / "backend" / "web" / "static"
PLAN = {
    "title": "Per-key rate limiter",
    "text": "# Per-key rate limiter",
    "found": True,
}
OPTIONS = [
    {"key": "1", "label": "Yes, clear context and auto-accept edits", "kind": "always"},
    {"key": "2", "label": "Yes, auto-accept edits", "kind": "always"},
    {"key": "3", "label": "Yes, manually approve edits", "kind": "yes"},
    {"key": "4", "label": "No, keep planning", "kind": "no"},
]


def _dialog(**over) -> dict:
    body = {
        "id": "d7",
        "parsed": True,
        "question": "Ready to code? Would you like to proceed?",
        "options": OPTIONS,
        "plan": dict(PLAN),
    }
    body.update(over)
    return body


def test_the_push_says_what_the_plan_card_says():
    assert (
        notify_addon.dialog_body(_dialog())
        == "Wants to start on this plan: Per-key rate limiter"
    )
    assert notify_addon.dialog_body(_dialog(plan={"found": False})) == (
        "Wants to start on this plan"
    )


def test_the_push_yes_names_and_presses_the_careful_start(monkeypatch):
    issued = []
    monkeypatch.setattr(
        voice_actions, "issue", lambda t, d, k: issued.append((t, d, k)) or "a" * 32
    )
    acts = notify_addon.dialog_actions(
        "http://box.tail.net:8765",
        "http://box/m?s=x",
        "alpha",
        _dialog(),
        "http://box/m?s=x&no=1",
    )
    assert [a["label"] for a in acts] == [
        "Start, and ask before each edit",
        "Keep planning…",
        "Open",
    ]
    # Bound to this prompt and to its careful choice.
    assert issued == [("alpha", "d7", "3")]


def test_a_plan_with_only_standing_ways_to_start_gets_no_one_tap_yes(monkeypatch):
    monkeypatch.setattr(voice_actions, "issue", lambda t, d, k: "a" * 32)
    only = [
        {"key": "1", "label": "Yes, and auto-accept edits", "kind": "yes"},
        {"key": "2", "label": "No, keep planning", "kind": "no"},
    ]
    acts = notify_addon.dialog_actions(
        "http://box.tail.net:8765", "http://box/m", "alpha", _dialog(options=only), "x"
    )
    assert acts == []


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_phone_pages_own_alert_says_the_same():
    js = (STATIC / "mobile.js").read_text()
    body = js[js.index("  function askLineText(e) {") :]
    body = body[: body.index("\n  }\n") + 4]
    script = (
        "var ask = { entry: { key: 'k' }, dialog: %s };\n%s\n"
        "console.log(JSON.stringify([askLineText({ key: 'k', kind: 'dialog' }),"
        " askLineText({ key: 'other', kind: 'dialog' })]));"
        % (json.dumps(_dialog()), body)
    )
    out = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    assert json.loads(out.stdout) == [
        "Wants to start on this plan: Per-key rate limiter",
        "It's waiting on a prompt.",
    ]
