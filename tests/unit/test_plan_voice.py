"""Voice on a plan waiting for a go (core.plan_card; judge finding 1).

Voice read a plan prompt as "Ready to code? Would you like to proceed? Say
yes, no, or always.", and "always" picked the first standing way to start
(edit without asking). Now it says what the agent wants and what yes and no
do, never "permission", and a yes is the careful one: it asks before each
edit. The phone's own voice (mobile.js) says and picks the same; it runs
here under node.
"""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.web.core import voice_router as vr

STATIC = Path(__file__).resolve().parents[2] / "backend" / "web" / "static"

PLAN = [
    {"key": "1", "label": "Yes, clear context and auto-accept edits", "kind": "always"},
    {"key": "2", "label": "Yes, auto-accept edits", "kind": "always"},
    {"key": "3", "label": "Yes, manually approve edits", "kind": "yes"},
    {"key": "4", "label": "No, keep planning", "kind": "no"},
]
ONLY_STANDING = [
    {"key": "1", "label": "Yes, and auto-accept edits", "kind": "always"},
    {"key": "2", "label": "No, keep planning", "kind": "no"},
]
DIALOG = {
    "id": "d1",
    "parsed": True,
    "question": "Ready to code? Would you like to proceed?",
    "options": PLAN,
    "plan": {
        "title": "Per-key rate limiter",
        "text": "# Per-key rate limiter",
        "choices": [],
    },
}


def _key(text, options):
    got = vr.parse_answer(text, options)
    return got and got["key"]


def test_voice_says_what_the_plan_wants_and_never_permission():
    said = vr.dialog_speech("rate-limit-plan", DIALOG)
    assert said == (
        "rate-limit-plan wants to start on its plan: Per-key rate limiter. "
        "Say yes to start, asking before each edit, or no to keep planning."
    )
    assert "permission" not in said.lower()
    assert "always" not in said.lower()


def test_yes_and_always_are_the_careful_choice_no_keeps_planning():
    assert _key("yes", PLAN) == "3"
    assert _key("always", PLAN) == "3"
    assert _key("yes, always", PLAN) == "3"
    assert _key("no", PLAN) == "4"
    assert _key("option one", PLAN) is None


def test_with_only_standing_ways_to_start_a_yes_picks_nothing():
    assert _key("yes", ONLY_STANDING) is None
    assert _key("always", ONLY_STANDING) is None
    assert _key("no", ONLY_STANDING) == "2"
    only = dict(DIALOG, options=ONLY_STANDING)
    assert (
        vr.dialog_choices(only)
        == "Say no to keep planning, or answer it on the screen."
    )


def test_a_permission_prompt_still_takes_always():
    opts = [
        {"key": "1", "label": "Yes", "kind": "yes"},
        {"key": "2", "label": "Yes, and don't ask again", "kind": "always"},
        {"key": "3", "label": "No", "kind": "no"},
    ]
    assert _key("always", opts) == "2"
    assert vr.dialog_choices({"options": opts}) == "Say yes, no, or always."


@pytest.mark.skipif(shutil.which("node") is None, reason="needs node")
def test_the_phone_says_and_picks_the_same():
    js = (STATIC / "mobile.js").read_text()
    text_fns = js[js.index("  function sentenceChunks(") : js.index("  var voice = {")]
    cmd_fns = js[
        js.index("  function voiceNorm(") : js.index("  function voiceRunCommand(")
    ]
    dialog_fns = js[
        js.index('  var VOICE_ORD = ["one"') : js.index("  function voiceDialog() {")
    ]
    script = (
        'var voice = { session: "s" }; function nameOf(t) { return t; }\n'
        "function askSelReview() { return false; }\n"
        + text_fns
        + cmd_fns
        + dialog_fns
        + "\nvar PLAN = %s; var ONLY = %s; var D = %s;\n"
        % (json.dumps(PLAN), json.dumps(ONLY_STANDING), json.dumps(DIALOG))
        + "function k(t, o) { var x = voiceParseAnswer(t, o); return x ? x.key : null; }\n"
        "console.log(JSON.stringify({ speech: voiceDialogSpeech(D), yes: k('yes', PLAN), always: k('always', PLAN), no: k('no', PLAN), onlyYes: k('yes', ONLY), onlyNo: k('no', ONLY) }));\n"
    )
    res = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert res.returncode == 0, res.stderr
    out = json.loads(res.stdout)
    assert out == {
        "speech": "Wants to start on its plan: Per-key rate limiter. "
        "Say yes to start, asking before each edit, or no to keep planning.",
        "yes": "3",
        "always": "3",
        "no": "4",
        "onlyYes": None,
        "onlyNo": "2",
    }
