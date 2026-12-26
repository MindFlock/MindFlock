"""The screens for notifications to the iPhone app hold the server's words.

* Settings › Notifications names, in one line under the matrix, the card
  kinds no notify rule covers (``addons/notify_app.py`` ``RULE_OF``, the
  kinds mapped to None): only the app's own switch governs those, so a kind
  added there or given a rule must change the line
  (``frontend/src/components/settings/screens/notifyCopy.ts``
  ``NO_RULE_KINDS``).
* Settings › Your phone › Advanced shows "What the push relay sees" word for
  word (``relay/mindflock_relay/disclosure.py``), and the version message is
  the computer's words from CONTRACT §2.7 (``e2e.MSG_VERSION``)
  (``frontend/src/api/phonePush.ts``).
* The app's two settings are found on Your phone, where their rows are.
"""

from __future__ import annotations

import ast
import json
import re
from pathlib import Path

from backend.web.addons.notify_app import RULE_OF

ROOT = Path(__file__).resolve().parents[2]
NOTIFY_COPY = ROOT / "frontend/src/components/settings/screens/notifyCopy.ts"
PHONE_PUSH = ROOT / "frontend/src/api/phonePush.ts"
RELAY = ROOT / "relay/mindflock_relay"


def _py_const(path: Path, name: str) -> str:
    """A module-level string constant, read without importing the relay
    (it is its own package, with its own dependencies)."""
    for node in ast.parse(path.read_text()).body:
        if isinstance(node, ast.Assign) and any(
            isinstance(t, ast.Name) and t.id == name for t in node.targets
        ):
            return ast.literal_eval(node.value)
    raise AssertionError(name)


def _ts_string(text: str, name: str) -> str:
    """The value of ``export const <name> =\\n  "...";`` as Python reads it."""
    m = re.search(r"export const %s =\s*(\"(?:[^\"\\]|\\.)*\");" % name, text)
    assert m, name
    return json.loads(m.group(1))


def test_the_no_rule_line_names_exactly_the_kinds_no_rule_covers():
    text = NOTIFY_COPY.read_text()
    body = text.split("export const NO_RULE_KINDS", 1)[1].split("];", 1)[0]
    kinds = re.findall(r'\["([a-z_]+)", "[^"]+"\]', body)
    assert kinds == [k for k, rule in RULE_OF.items() if rule is None]


def test_what_the_relay_sees_is_shown_word_for_word():
    disclosure = RELAY / "disclosure.py"
    text = PHONE_PUSH.read_text()
    assert _ts_string(text, "RELAY_SEES") == _py_const(
        disclosure, "WHAT_THE_RELAY_SEES"
    )
    assert _ts_string(text, "RELAY_SEES_TITLE") == _py_const(disclosure, "TITLE")
    # The off-switch sentence is not part of it until the phone's side ships.
    assert _py_const(disclosure, "OFF_SWITCH_SENTENCE") not in text


def test_the_version_message_is_the_contracts():
    assert _ts_string(PHONE_PUSH.read_text(), "VERSION_MESSAGE") == _py_const(
        RELAY / "e2e.py", "MSG_VERSION"
    )


def test_the_app_settings_are_found_on_your_phone():
    from backend.config.settings_schema import _PLACED

    for key in ("notifications.app_push", "notifications.app_push_relay"):
        assert _PLACED[key].section == "phone", key
