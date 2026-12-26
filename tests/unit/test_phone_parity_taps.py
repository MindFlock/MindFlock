"""Nothing the 0.24 phone page did is missing from the 1.0 page (T-168).

SPEC §12.2's ledger rows PH4–PH16, each walked as taps at 390 px in headless
Chrome on the real page (``backend/web/static/mobile.html`` and its scripts),
every ``/api`` route mocked (``tests/unit/data/phone_parity/phone_parity.js``):

* PH4 "Your list · 2" under the Needs you block, its list on the phone
  (and ⋯ More › Your list); an item's text stays text.
* PH5 the + opens New session. PH6 a session opens on Terminal, Reader is
  the second tab (OD-76), and "Open sessions on the Reader" is kept.
* PH7 the Reader's A+ (⋯ › Reader text). PH8 the key bar, ⋯ › Edit keys….
* PH9 ⋯ Commit… · Push · Open PR · Merge; Push and Merge ask once first;
  the Diff tab. PH10 Stop, full screen. PH11 the paperclip in "Tell it
  something…" and in Dispatch (the code expanded before Dispatch places
  it). PH12 Verify. PH13 Shared files, Recently closed, Paired phones.
  PH14 page notifications. PH15 Voice. PH16 Classic layout under
  Experimental.
* The iPhone app's Follow: a followed session's ⋯ offers Stop following.
* An answer-only phone, held to the gate's own allow-list
  (``core.phone_gate.ANSWER_ONLY_ALLOWED``): its list reads with no button,
  ⋯ More holds nothing the gate refuses, no Shell tab, Reader and Diff leave
  "Loading…", and no tap sends anything the gate refuses.
* 44 px controls; nothing cut at 390 px, light and dark, with large text.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from backend.web.core import phone_gate

ROOT = Path(__file__).resolve().parents[2]
HARNESS = ROOT / "tests" / "unit" / "data" / "phone_parity" / "phone_parity.js"
PLAYWRIGHT = ROOT / "frontend" / "node_modules" / "playwright-core" / "package.json"


def _chrome() -> str:
    return os.environ.get("MF_CHROME") or "/usr/bin/google-chrome"


def _gate() -> str:
    """The answer-only allow-list's HTTP rows, for the harness's mock gate."""
    return json.dumps(
        [[m, p] for m, p, _why in phone_gate.ANSWER_ONLY_ALLOWED if m != "WS"]
    )


@pytest.mark.skipif(shutil.which("node") is None, reason="node is not installed")
@pytest.mark.skipif(
    not PLAYWRIGHT.exists(), reason="frontend/node_modules has no playwright-core"
)
@pytest.mark.skipif(
    not Path(_chrome()).exists(), reason="no Chrome binary (set MF_CHROME)"
)
def test_the_phone_keeps_every_024_feature_at_390px():
    env = dict(os.environ, MF_ROOT=str(ROOT), MF_CHROME=_chrome(), MF_GATE=_gate())
    res = subprocess.run(
        ["node", str(HARNESS)],
        capture_output=True,
        text=True,
        timeout=300,
        env=env,
        cwd=str(ROOT),
    )
    lines = res.stdout.splitlines()
    failed = [ln for ln in lines if ln.startswith("FAIL ")]
    passed = [ln for ln in lines if ln.startswith("PASS ")]
    assert res.returncode == 0 and not failed, "harness exit %d\n%s\n%s" % (
        res.returncode,
        "\n".join(failed) or res.stdout[-3000:],
        res.stderr[-2000:],
    )
    # Every path ran (a harness that stops early prints fewer lines).
    assert len(passed) >= 70, "only %d checks ran\n%s" % (len(passed), res.stdout)


def test_the_harness_gate_is_the_real_one():
    """The mock gate is phone_gate's list, and it refuses what the page's
    hidden buttons would send (so the harness's "nothing refused" means
    something)."""
    rows = json.loads(_gate())
    assert rows and all(m in ("GET", "POST") for m, _p in rows)
    for method, path in (
        ("PATCH", "/api/todo/items/t1"),
        ("POST", "/api/instances/a/push-branch"),
        ("POST", "/api/mobile/phones/p2/rename"),
        ("GET", "/api/voice"),
        ("POST", "/api/dispatch"),
        ("POST", "/api/hub/items"),
    ):
        assert not phone_gate.answer_only_allowed("http", method, path), path
    assert not phone_gate.answer_only_allowed("websocket", "", "/api/instances/a/shell")
    for method, path in (
        ("GET", "/api/todo"),
        ("GET", "/api/instances/a/conversation"),
        ("GET", "/api/instances/a/history"),
        ("GET", "/api/instances/a/diff"),
        ("POST", "/api/mobile/phones/p1/revoke"),
    ):
        assert phone_gate.answer_only_allowed("http", method, path), path
