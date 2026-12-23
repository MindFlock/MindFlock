"""Phone page (/m) fixes from the user-testing sweep.

- A file attached on Home went missing when the message was sent from
  inside a session: its chip showed in the session's composer while its
  code stayed in Home's draft.
- Home's ⋯ › Decisions closed the sheet and stayed on Home: the sheet's
  history entry was popped a moment after the tap, and that traversal
  cancelled the navigation the tap had started."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

JS = (
    Path(__file__).resolve().parents[2] / "backend" / "web" / "static" / "mobile.js"
).read_text()


def _fn(name: str) -> str:
    start = JS.index("  function %s(" % name)
    return JS[start : JS.index("\n  }\n", start) + 5]


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
@pytest.mark.parametrize(
    "home, to, refs, want",
    [
        # The attached file's code leaves Home's draft and joins the session's.
        ("file:upkt ", "", ["file:upkt"], {"from": "", "to": "file:upkt "}),
        (
            "see file:upkt please",
            "look at this",
            ["file:upkt"],
            {"from": "see please", "to": "look at this file:upkt "},
        ),
        # Already there: not twice. Not attached: stays where it was typed.
        ("file:upkt ", "file:upkt ", ["file:upkt"], {"from": "", "to": "file:upkt "}),
        ("file:abcd ", "", [], {"from": "file:abcd ", "to": ""}),
        ("", "hello", ["file:upkt"], {"from": "", "to": "hello"}),
    ],
)
def test_a_file_attached_on_home_goes_into_the_session_you_open(home, to, refs, want):
    script = (
        _fn("flockCarryRefs")
        + "\nprocess.stdout.write(JSON.stringify(flockCarryRefs.apply(null, JSON.parse(process.argv[1]))));"
    )
    out = subprocess.run(
        ["node", "-e", script, json.dumps([home, to, refs])],
        capture_output=True,
        text=True,
        check=True,
    )
    assert json.loads(out.stdout) == want


def test_the_draft_swap_carries_home_attachments_and_redraws_the_chips():
    swap = _fn("flockDraftSwap")
    assert "if (!from && to) {" in swap
    assert 'flockCarryRefs(flockDrafts[""], toText, Object.keys(hubAttached))' in swap
    # The chips shown are the new draft's (they used to be the last screen's).
    assert swap.index("composeEl.value = toText;") < swap.index("hubRenderChips();")


def test_decisions_from_the_home_menu_waits_for_the_sheet_to_let_go():
    menu = _fn("flockMenu")
    assert 'flockLeaveTo("/#decisions");' in menu
    assert 'location.href = "/#decisions"' not in JS
    leave = _fn("flockLeaveTo")
    assert "if (sheetBackPending() && tries < 25)" in leave
    assert leave.index("sheetBackPending()") < leave.index("location.href = url;")


def test_looks_good_on_the_phone_can_be_undone():
    """Looks good and Dismiss were instant with no way back. Where the
    server can reopen the card, a line offers Undo for a while."""
    rv = (
        Path(__file__).resolve().parents[2]
        / "backend"
        / "web"
        / "static"
        / "mobile-review.js"
    ).read_text()
    fn = rv[
        rv.index("  function undoable(v, reply) {") : rv.index("  var UNDO_MS = 8000;")
    ]
    if shutil.which("node"):
        script = (
            fn
            + "\nprocess.stdout.write(JSON.stringify([undoable('looks_good', {}), undoable('looks_good', {shipping: 'push'}), undoable('dismiss'), undoable('send_back', {})]));"
        )
        out = subprocess.run(
            ["node", "-e", script], capture_output=True, text=True, check=True
        )
        assert json.loads(out.stdout) == [True, False, True, False]
    assert "if (undoable(v, j)) offerUndo(c, v);" in rv
    assert 'post(u.c, "/verdict", { verdict: "reopen" })' in rv
    assert 'host.classList.toggle("hidden", !list.length && !state.undo);' in rv
