"""The ``todo_approval_wanted`` push (addons/notify.py): a to-do's wait
happened and its one action waits for the person's approval
(``todo.approval_wanted``, emitted by addons/todo/waits.py). On by default,
in generic words — the to-do's text and its action never ride the push
server — and placed under "Routes and to-dos" in Settings → Notifications
(test_settings_sweep_notify_groups.py checks every rule has a heading)."""

from __future__ import annotations

from pathlib import Path

from backend.web.addons import notify
from backend.web.core import events as E

ROOT = Path(__file__).resolve().parents[2]


def _rule() -> dict:
    return {r["id"]: r for r in notify.NOTIFY_RULES}["todo_approval_wanted"]


def test_the_rule_is_on_by_default_for_the_event():
    rule = _rule()
    assert rule["event"] == "todo.approval_wanted"
    assert "todo.approval_wanted" in E.EVENT_NAMES
    assert rule["default_enabled"] is True
    assert rule["label"] == "A to-do is ready for your approval"


def test_it_matches_the_event_and_nothing_else():
    rule = _rule()
    assert notify._matches(rule, {"event": "todo.approval_wanted"})
    assert not notify._matches(rule, {"event": "todo.checked"})
    others = [r for r in notify.NOTIFY_RULES if r["id"] != "todo_approval_wanted"]
    assert not any(
        notify._matches(r, {"event": "todo.approval_wanted"}) for r in others
    )


def test_the_push_says_it_in_generic_words():
    envelope = {
        "event": "todo.approval_wanted",
        "session": "",
        "data": {
            "id": "abc",
            "text": "Publish the new pricing rules once the deploy is live",
            "what": "publish the pricing rules to production",
            "seen": "PR #398 merged 14:02, live from 14:07",
            "detail": "Ready: PR #398 merged 14:02, live from 14:07. Approve to "
            "have an agent publish the pricing rules to production.",
        },
    }
    body, spoken = notify.push_body(_rule(), envelope, None)
    assert body == "A to-do is ready for your approval" and spoken is False
    assert "pricing" not in body and "pricing" not in _rule()["title"]


def test_settings_places_it_with_the_other_to_do_pushes():
    copy = (ROOT / "frontend/src/components/settings/screens/notifyCopy.ts").read_text()
    line = next(ln for ln in copy.splitlines() if '"todo_checked"' in ln)
    assert '"todo_approval_wanted"' in line
