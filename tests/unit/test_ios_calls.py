"""Every call the iPhone app makes still exists, with the shape it reads (w156).

The app (``ios/``) talks to the computer over a handful of HTTP calls; the
server changes under it. This file lists each call once — method, the path
as the server routes it, the path as the Swift writes it — and fails when:

- the app makes a call that is not on the list (a new call gets listed here),
- a listed call is no longer in the app (the list stays true),
- the server no longer routes one (method and path),
- the phone gate stops letting an answer-only phone make a call it needs,
- a field the app reads goes away from the server's answer.

The push relay's own calls (``v1/register`` …) are the relay's contract
(relay/contract/), not the computer's, and are not listed here.
Runs anywhere: no Xcode needed.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.routing import Match, Mount

from backend.web.core import decisions as D
from backend.web.core import phone_gate
from backend.web.core import phone_summary as S
from backend.web.server import app
from tests.unit.test_decisions import _seven
from tests.unit.test_phone_summary import quiet, seven  # noqa: F401 — fixtures

ROOT = Path(__file__).resolve().parents[2]
IOS = ROOT / "ios"
#: The folders the app and its extensions are built from (not the tests).
SOURCES = (
    "MindFlock",
    "Shared",
    "NotificationService",
    "Glance",
    "WidgetExtension",
    "ShareExtension",
)

#: (method, path as the server routes it, path as the Swift writes it,
#: whether an answer-only phone makes it). An answer-only phone's other
#: calls are refused by the gate (403), and the app reads that as refused.
CALLS = [
    ("GET", "/api/remote/hello", "/api/remote/hello", True),
    ("GET", "/api/mobile/hello", "/api/mobile/hello", True),
    ("POST", "/api/mobile/pair", "/api/mobile/pair", True),
    ("GET", "/api/mobile/pairing", "/api/mobile/pairing", False),
    ("POST", "/api/mobile/phones/{pid}/revoke", "/api/mobile/phones/{}/revoke", True),
    ("GET", "/api/instances", "/api/instances", True),
    ("GET", "/api/decisions", "/api/decisions", True),
    ("GET", "/api/mobile/summary", "/api/mobile/summary", True),
    ("POST", "/api/mobile/follow", "/api/mobile/follow", True),
    ("POST", "/api/mobile/cards/answer", "/api/mobile/cards/answer", True),
    ("GET", "/api/dispatch", "/api/dispatch", False),
    ("POST", "/api/dispatch", "/api/dispatch", False),
    ("POST", "/api/mobile/push/registered", "/api/mobile/push/registered", True),
    ("POST", "/api/mobile/push/none", "/api/mobile/push/none", True),
    ("GET", "/m", "/m", True),
]

#: Calls made before the phone holds a sign-in: public on the server.
PUBLIC = {"/api/remote/hello", "/api/mobile/hello", "/api/mobile/pair"}


def swift_sources() -> list[Path]:
    return sorted(p for d in SOURCES for p in (IOS / d).rglob("*.swift"))


def app_paths() -> set[str]:
    """Every server path a Swift string literal names: ``"/api/…"`` and the
    phone page ``"/m"``, with its query cut off and each interpolation
    written ``{}``."""
    out: set[str] = set()
    lit = re.compile(r'"(/api/(?:[^"\\]|\\\([^)]*\))*|/m)(?=[?#"])')
    for p in swift_sources():
        for m in lit.finditer(p.read_text(encoding="utf-8")):
            path = re.sub(r"\\\([^)]*\)", "{}", m.group(1)).split("?")[0]
            out.add(path)
    return out


def routed(method: str, path: str) -> bool:
    """Whether the server has a route for ``method path``, matched the way a
    request is (included routers too: FastAPI keeps them as one route each).
    The static files' catch-all mount answers any path, so it never counts."""
    scope = {
        "type": "http",
        "method": method,
        "path": path,
        "root_path": "",
        "headers": [],
    }
    return any(
        r.matches(scope)[0] == Match.FULL
        for r in app.router.routes
        if not isinstance(r, Mount)
    )


def test_every_call_the_app_makes_is_listed():
    listed = {swift for _m, _p, swift, _a in CALLS}
    unlisted = app_paths() - listed
    assert not unlisted, (
        "the app makes calls this list doesn't name: %s — add each to CALLS "
        "with the method the Swift uses" % sorted(unlisted)
    )


def test_every_listed_call_is_still_in_the_app():
    gone = {swift for _m, _p, swift, _a in CALLS} - app_paths()
    assert not gone, "listed but no longer in the app: %s" % sorted(gone)


def _sample(path: str) -> str:
    return path.replace("{pid}", "ph_0123")


@pytest.mark.parametrize("method,path,_swift,_ao", CALLS)
def test_the_server_still_routes_it(method, path, _swift, _ao):
    assert routed(method, _sample(path)), "%s %s is gone from the server" % (
        method,
        path,
    )


def test_a_call_that_is_gone_is_seen():
    assert not routed("GET", "/api/mobile/no-such-call")
    assert not routed("DELETE", "/api/mobile/summary"), "the method counts too"


@pytest.mark.parametrize("method,path,_swift,answer_only", CALLS)
def test_the_phone_gate_lets_an_answer_only_phone_make_its_calls(
    method, path, _swift, answer_only
):
    if path in PUBLIC:
        pytest.skip("made before there is a sign-in: public, not the gate's")
    allowed = phone_gate.answer_only_allowed("http", method, _sample(path))
    assert (
        allowed == answer_only
    ), "%s %s: the gate says %s for an answer-only phone, the app expects %s" % (
        method,
        path,
        allowed,
        answer_only,
    )


# --- the fields the app reads -------------------------------------------------


def test_remote_hello_says_it_is_mindflock_and_its_version():
    r = TestClient(app).get("/api/remote/hello")
    assert r.status_code == 200
    doc = r.json()
    assert doc.get("app") == "mindflock"  # AppModel+Reach.remoteVersion
    assert isinstance(doc.get("version"), str) and doc["version"]


def test_the_summary_has_every_field_the_widgets_read(seven, quiet):  # noqa: F811
    doc = S.summary()
    # Shared/Summary.swift FlockSummary.parse
    assert doc["v"] == 1
    for k in ("at", "computer", "count", "counts", "top", "usage", "computers"):
        assert k in doc, k
    assert isinstance(doc["computer"].get("name"), str)
    # needYou: counts.needs/need_you/needs_you, else the one count (v1
    # sends the four groups in counts: blocked, trouble, to_check, yours).
    assert isinstance(doc["count"], int)
    top = doc["top"]
    assert top and {"id", "kind", "headline"} <= set(top)
    for c in doc["computers"]:
        assert "name" in c and c.get("state") in (None, "on", "off", "no_access")


def test_every_card_has_what_the_phone_reads():
    cards = [D.public(c) for c in _seven()]
    assert cards
    for c in cards:
        # AppModel+Reach.refreshSnapshot (prune), LastSeen.from, NotificationsScreen
        assert isinstance(c.get("id"), str) and c["id"], c
        assert isinstance(c.get("kind"), str) and c["kind"]
        assert isinstance(c.get("headline"), str)
        s = c.get("session")
        assert (
            isinstance(s, dict) and isinstance(s.get("title"), str) or c.get("subject")
        )
        for side in ("yes", "no"):
            if c.get(side) is not None:
                assert isinstance(c[side].get("label"), str), (c["kind"], side)
    over = D.summary(_seven())
    assert isinstance(over.get("count"), int)
    assert isinstance(over.get("parts"), str)


def test_the_answer_kinds_are_the_kinds_the_phone_answers():
    """The phone answers from a notification only the relay kinds it knows
    (Shared/CardNote.swift ``alertKinds``); any other kind only opens. The
    two lists must be the same, or a known kind is refused or a new one is
    answered blind."""
    from backend.web.core import card_answer

    swift = (IOS / "Shared" / "CardNote.swift").read_text(encoding="utf-8")
    m = re.search(r"static let alertKinds = \[([^\]]*)\]", swift)
    assert m
    phone = set(re.findall(r'"(k-[a-z-]+)"', m.group(1)))
    only = re.search(r"static let openOnlyKinds = \[([^\]]*)\]", swift)
    assert only
    open_only = set(re.findall(r'"(k-[a-z-]+)"', only.group(1)))
    # An open-only kind (k-finish) is delivered but never answered from a
    # notification: card_answer.RELAY_KINDS, the list
    # /api/mobile/cards/answer accepts, must not hold it (it may still, until
    # the server drops it: then the phone simply never sends it).
    assert phone == set(card_answer.RELAY_KINDS) - open_only
