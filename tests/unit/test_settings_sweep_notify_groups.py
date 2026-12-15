"""Settings → Notifications places every alert rule under a heading.

The screen groups the server's rules in frontend/src/components/settings/
screens/notifyCopy.ts (``RULE_GROUPS`` up top, ``MORE_SUBGROUPS`` in the
folded *More alerts*). A rule id it does not name still shows, under
*Other* — so a new rule is never lost, just badly placed. The vitest pin
(frontend/src/__tests__/sweepSettingsFirstrun.test.ts, ``SERVER_IDS``)
checks the groups against a copy of the server's list; this test checks
that copy against the server itself, so adding a rule to notify.py fails
here until it is given a heading (and its row words).
"""

from __future__ import annotations

import re
from pathlib import Path

from backend.web.addons.notify import NOTIFY_RULES

ROOT = Path(__file__).resolve().parents[2]
SWEEP_TEST = ROOT / "frontend/src/__tests__/sweepSettingsFirstrun.test.ts"
NOTIFY_COPY = ROOT / "frontend/src/components/settings/screens/notifyCopy.ts"


def _server_ids_copy() -> list[str]:
    text = SWEEP_TEST.read_text()
    body = text.split("const SERVER_IDS = [", 1)[1].split("];", 1)[0]
    return re.findall(r'"([a-z0-9_]+)"', body)


def test_the_vitest_copy_of_the_rule_ids_matches_the_server():
    ids = [r["id"] for r in NOTIFY_RULES]
    assert len(ids) == len(set(ids))
    assert sorted(_server_ids_copy()) == sorted(ids)


def test_every_server_rule_is_named_in_notify_copy():
    copy = NOTIFY_COPY.read_text()
    missing = [
        r["id"]
        for r in NOTIFY_RULES
        if f'"{r["id"]}"' not in copy and f"{r['id']}:" not in copy
    ]
    assert missing == []
