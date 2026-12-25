"""Settings → Notifications places every alert rule in one of 8 groups.

The groups are the server's (backend/web/addons/notify.py ``NOTIFY_GROUPS``,
T-065): each rule's ``group`` rides GET /api/notify/config and the screen
(frontend/src/components/settings/screens/notifyCopy.ts) draws one matrix
row per group. A rule in no known group still shows, under a ninth row
*Other* — so a new rule is never lost, just badly placed. The vitest pin
(frontend/src/__tests__/sweepSettingsFirstrun.test.ts, ``SERVER_IDS`` and
``SERVER_GROUPS``) checks the screen against a copy of the server's lists;
this test checks that copy against the server itself, so adding a rule to
notify.py fails here until it is given a group.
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


def _server_groups_copy() -> list[tuple[str, list[str]]]:
    text = SWEEP_TEST.read_text()
    body = text.split("const SERVER_GROUPS", 1)[1].split("];\n", 1)[0]
    return [
        (gid, re.findall(r'"([a-z0-9_]+)"', ids))
        for gid, ids in re.findall(r'\["([a-z]+)", \[([^\]]*)\]\]', body)
    ]


def test_the_vitest_copy_of_the_groups_matches_the_server():
    from backend.web.addons.notify import NOTIFY_GROUPS

    assert _server_groups_copy() == [(g["id"], list(g["rules"])) for g in NOTIFY_GROUPS]


def test_every_server_rule_has_a_group_the_screen_knows():
    from backend.web.addons.notify import NOTIFY_GROUPS

    placed = {rid for g in NOTIFY_GROUPS for rid in g["rules"]}
    assert [r["id"] for r in NOTIFY_RULES if r["id"] not in placed] == []
    copy = NOTIFY_COPY.read_text()
    assert [g["id"] for g in NOTIFY_GROUPS if f'id: "{g["id"]}"' not in copy] == []
