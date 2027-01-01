"""The phone's Projects list speaks as the desktop's does: mobile-projects.js
run under node, its words held against FirstSort.tsx's."""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PROJECTS = ROOT / "backend" / "web" / "static" / "mobile-projects.js"
FIRST_SORT = ROOT / "frontend" / "src" / "components" / "projects" / "FirstSort.tsx"

pytestmark = pytest.mark.skipif(
    shutil.which("node") is None, reason="node not installed"
)


def _offer_heads(*counts):
    code = (
        "const P = require(%s);\n"
        "process.stdout.write(JSON.stringify(%s.map(P.offerHead)));"
        % (json.dumps(str(PROJECTS)), json.dumps(list(counts)))
    )
    out = subprocess.run(
        ["node", "-e", code], capture_output=True, text=True, timeout=30
    )
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_one_session_is_a_piece_of_work_of_its_own_never_these_1_sessions():
    # The phone walk: "These 1 sessions look like one piece of work".
    assert _offer_heads(1, 3) == [
        "This session looks like a piece of work of its own:",
        "These 3 sessions look like one piece of work:",
    ]


def test_the_offer_words_are_the_desktops():
    src = FIRST_SORT.read_text()
    one = re.search(r'n === 1 \? "(This session[^"]+)"', src).group(1)
    many = re.search(r"`(These \$\{n\} sessions[^`]+)`", src).group(1)
    assert _offer_heads(1, 4) == [one, many.replace("${n}", "4")]
