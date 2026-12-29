"""Guest links (:mod:`backend.web.core.guests`): someone else types into a FEW
of this device's sessions through the access-token gate.

Covers the store, the per-request policy (own session yes, other session no,
owner-only routes no), the gate's second token kind (cookie, bearer, the
``?token=`` redirect that never hands out the owner's cookie), the stubbed
``GET /api/instances`` rows, the ``/api/config`` flag, the event filter, and
the owner's ``/api/guests`` routes (gate-off 409, a guest can't reach them).
"""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from backend.session import mux
from backend.web import server
from backend.web.core import auth, guests

TOKEN = "owner-token-abc123"


@pytest.fixture(autouse=True)
def _isolated_store(tmp_path, monkeypatch):
    from backend.web.core import guest_tunnel

    monkeypatch.setattr(guests, "_path", lambda: str(tmp_path / "guest_links.json"))
    monkeypatch.setattr(guests, "_LINKS", None)
    # Never a real cloudflared here: a route that ensures the tunnel must not
    # start a process (or touch the real config dir) under pytest.
    monkeypatch.setattr(guest_tunnel, "_binary", lambda: None)
    for k, v in {
        "_TUNNEL": None,
        "_TASK": None,
        "_HOST": "",
        "_ERROR": "",
        "_REASON": "",
        "_WANTED": False,
        "_WATCH": None,
    }.items():
        monkeypatch.setattr(guest_tunnel, k, v)
    yield
    monkeypatch.setattr(guests, "_LINKS", None)


@pytest.fixture
def gate(monkeypatch):
    """The access gate on with a known owner token (no settings I/O)."""
    monkeypatch.setenv("MINDFLOCK_AUTH_TOKEN", TOKEN)
    monkeypatch.delenv("MINDFLOCK_AUTH", raising=False)
    monkeypatch.delenv("CS_WEB_MODE", raising=False)


@pytest.fixture
def owner(gate):
    c = TestClient(server.app)
    c.headers["Authorization"] = "Bearer " + TOKEN
    return c


@pytest.fixture
def link(gate):
    """One link for sessions a and b; returns (record, token)."""
    rec = guests.create("Mauricio", ["alpha", "beta"])
    return rec, rec["token"]


def _guest_client(token: str) -> TestClient:
    c = TestClient(server.app)
    c.headers["Authorization"] = "Bearer " + token
    return c


# --------------------------------------------------------------------------- #
# the store
# --------------------------------------------------------------------------- #
def test_create_persists_and_reloads(monkeypatch):
    rec = guests.create("  Pat  ", ["one", "one", "", "two"])
    assert rec["label"] == "Pat" and rec["sessions"] == ["one", "two"]
    assert guests.guest_for(rec["token"])["id"] == rec["id"]
    monkeypatch.setattr(guests, "_LINKS", None)  # "restart"
    assert guests.guest_for(rec["token"])["sessions"] == ["one", "two"]
    assert [r["id"] for r in guests.list_links()] == [rec["id"]]
    assert "token" not in guests.list_links()[0]


def test_create_needs_a_session():
    with pytest.raises(ValueError):
        guests.create("x", [])


def test_update_and_revoke():
    rec = guests.create("x", ["one"])
    assert guests.update(rec["id"], sessions=["two"])["sessions"] == ["two"]
    assert guests.guest_for(rec["token"])["sessions"] == ["two"]
    with pytest.raises(ValueError):
        guests.update(rec["id"], sessions=[])
    assert guests.update("nope", label="y") is None
    assert guests.revoke(rec["id"]) is True
    assert guests.revoke(rec["id"]) is False
    assert guests.guest_for(rec["token"]) is None


def test_guest_for_unknown_is_none():
    guests.create("x", ["one"])
    assert guests.guest_for("") is None
    assert guests.guest_for("not-a-token") is None
    assert guests.any_links() is True


# --------------------------------------------------------------------------- #
# the policy
# --------------------------------------------------------------------------- #
G = {"id": "g", "label": "", "sessions": ["alpha"]}


@pytest.mark.parametrize(
    "method,path,ok",
    [
        ("GET", "/", True),
        ("GET", "/m", True),
        ("GET", "/api/events", True),
        ("GET", "/api/instances", True),
        ("POST", "/api/instances", False),
        ("GET", "/api/instances/alpha", True),
        ("GET", "/api/instances/alpha/diff", True),
        ("POST", "/api/instances/alpha/send", True),
        ("POST", "/api/instances/alpha/queue/edit", True),
        ("POST", "/api/instances/alpha/chat", True),
        ("POST", "/api/instances/beta/chat", False),
        ("GET", "/api/instances/alpha/terminal", True),
        ("POST", "/api/instances/alpha/close", False),
        ("POST", "/api/instances/alpha/commit", False),
        ("POST", "/api/instances/alpha/make-pr", False),
        ("DELETE", "/api/instances/alpha", False),
        ("GET", "/api/instances/beta", False),
        ("POST", "/api/instances/beta/send", False),
        ("GET", "/api/config", True),
        ("GET", "/api/settings", False),
        ("GET", "/api/settings/auth-token", False),
        ("POST", "/api/settings", False),
        ("GET", "/api/guests", False),
        ("POST", "/api/guests", False),
        ("POST", "/api/voice/transcribe", True),
        ("POST", "/api/aliases", False),
        ("GET", "/api/fleet", False),
    ],
)
def test_path_allowed(method, path, ok):
    assert guests.path_allowed(method, path, G) is ok


def test_stub_rows_keep_own_sessions_whole_and_drop_the_rest(monkeypatch):
    monkeypatch.setattr(guests, "_live_instances", lambda: {})
    rows = [
        {"title": "alpha", "status": "running", "branch": "x", "folder": "/w"},
        {
            "title": "beta",
            "status": "paused",
            "branch": "y",
            "folder": "/v",
            "diff_stat": {},
        },
        {"title": "mac::alpha", "status": "running", "device": "mac", "branch": "z"},
    ]
    out = guests.stub_rows(rows, G)
    # Their session as is; another session simply absent — not crossed out,
    # not a stub; another device's same-titled session is not the one on the
    # link.
    assert out == [rows[0]]


def test_event_allowed(monkeypatch):
    monkeypatch.setattr(guests, "_live_instances", lambda: {})
    assert guests.event_allowed({"session": ""}, G)
    assert guests.event_allowed({"session": "alpha"}, G)
    assert not guests.event_allowed({"session": "beta"}, G)


def test_a_guest_is_not_told_which_session_wrote_or_what():
    env = {
        "event": "session.message",
        "session": "alpha",
        "data": {"id": "m1", "from": "payroll-fix", "text": "x", "kind": "result"},
    }
    assert guests.event_view(env)["data"] == {"id": "m1", "kind": "result"}
    assert env["data"]["from"] == "payroll-fix"  # the owner's stays whole


@pytest.mark.parametrize(
    "event",
    [
        "system.memory_eased",
        "system.sessions_slept",
        "system.turns_resumed",
        "template.usage_skipped",
        "run.unattended_failed",
        "decisions.changed",
        "something.added_later",
    ],
)
def test_events_about_the_owners_computer_never_reach_a_guest(monkeypatch, event):
    """They name other sessions and computers in their data."""
    monkeypatch.setattr(guests, "_live_instances", lambda: {})
    assert not guests.event_allowed({"event": event, "session": ""}, G)


@pytest.mark.parametrize(
    "event", ["placement.decision", "placement.moved", "placement.move_proposed"]
)
@pytest.mark.parametrize("session", ["", "alpha"])
def test_placement_events_never_reach_a_guest(monkeypatch, event, session):
    """Review #10: which of the owner's devices runs what, and why, is the
    owner's — also a session-less decision, and one about the guest's own
    session."""
    monkeypatch.setattr(guests, "_live_instances", lambda: {})
    assert not guests.event_allowed({"event": event, "session": session}, G)


class _Inst:
    def __init__(self, parent=""):
        self.Parent = parent


#: alpha (named) → w1 → w1a; beta → w2 (not reached); orphan has a dead parent.
LIVE = {
    "alpha": _Inst(),
    "w1": _Inst("alpha"),
    "w1a": _Inst("w1"),
    "beta": _Inst(),
    "w2": _Inst("beta"),
    "orphan": _Inst("gone"),
}


def test_reach_follows_lineage_down_from_the_named_sessions(monkeypatch):
    # Sub-sessions ride with their parent, however deep, whenever spawned;
    # a session under another root does not, nor one whose parent is gone.
    assert guests.reach(G, LIVE) == ["alpha", "w1", "w1a"]
    assert guests.reach({"sessions": []}, LIVE) == []
    # Named titles stay first, in the link's order; descendants sorted after.
    assert guests.reach({"sessions": ["beta", "alpha"]}, LIVE) == [
        "beta",
        "alpha",
        "w1",
        "w1a",
        "w2",
    ]
    # The policy functions use the live reach, not the stored list.
    monkeypatch.setattr(guests, "_live_instances", lambda: dict(LIVE))
    assert guests.path_allowed("GET", "/api/instances/w1a/diff", G)
    assert guests.path_allowed("POST", "/api/instances/w1/send", G)
    assert not guests.path_allowed("GET", "/api/instances/w2/diff", G)
    assert guests.event_allowed({"session": "w1"}, G)
    assert not guests.event_allowed({"session": "orphan"}, G)
    rows = [{"title": t, "status": "running"} for t in LIVE]
    assert [r["title"] for r in guests.stub_rows(rows, G)] == ["alpha", "w1", "w1a"]
    assert guests.aliases_for(G, {"alpha": "A", "w1": "W", "beta": "B"}) == {
        "alpha": "A",
        "w1": "W",
    }


def test_a_guest_sees_the_owners_renames_for_its_sessions_only(link, monkeypatch):
    from backend.web.core import aliases as _aliases

    _, tok = link
    monkeypatch.setattr(guests, "_live_instances", lambda: {})
    monkeypatch.setattr(
        _aliases, "all_aliases", lambda: {"alpha": "Login fix", "gamma": "Secret"}
    )
    c = _guest_client(tok)
    assert c.get("/api/aliases").json() == {"aliases": {"alpha": "Login fix"}}
    # A guest may not rename: the owner's names are the names.
    assert (
        c.post("/api/aliases", json={"title": "alpha", "alias": "x"}).status_code == 403
    )


def test_a_guest_names_themselves_once_and_uniquely(link, owner, monkeypatch):
    from backend.web.core import person as _person

    monkeypatch.setattr(guests, "_live_instances", lambda: {})
    monkeypatch.setattr(guests, "_FOCUS", {})
    monkeypatch.setattr(_person, "current", lambda: {"id": "o", "name": "Erik"})
    rec, tok = link
    other = guests.create("", ["gamma"])
    guests.set_name(other["id"], "Pat")
    c = _guest_client(tok)
    # Unnamed so far: config says so (the page asks), the owner's row too.
    assert c.get("/api/config").json()["guest"]["name"] == ""
    assert owner.get("/api/guests").json()["links"][0]["name"] == ""
    # Empty is a 400; another guest's name or the owner's own is a 409.
    assert c.post("/api/guest/name", json={"name": "   "}).status_code == 400
    r = c.post("/api/guest/name", json={"name": "pat"})
    assert r.status_code == 409 and r.json()["taken"] is True
    assert c.post("/api/guest/name", json={"name": "erik"}).status_code == 409
    # A free name sticks — whitespace squeezed — survives a restart, and is
    # what config, the owner's row and the pill say.
    r = c.post("/api/guest/name", json={"name": "  Sam   Lee "})
    assert r.status_code == 200 and r.json() == {"name": "Sam Lee"}
    monkeypatch.setattr(guests, "_LINKS", None)
    assert c.get("/api/config").json()["guest"]["name"] == "Sam Lee"
    assert owner.get("/api/guests").json()["links"][0]["name"] == "Sam Lee"
    seen = []
    unsub = server._events.BUS.subscribe(
        lambda e: seen.append(e) if e["event"] == "guest.focus_changed" else None
    )
    try:
        c.post("/api/instances/alpha/focus", json={})
        assert seen[-1]["data"]["label"] == "Sam Lee"
        # Renaming while on the rail re-announces the pill under the new name.
        c.post("/api/guest/name", json={"name": "Sam"})
        assert seen[-1]["data"] == {
            "link": rec["id"],
            "label": "Sam",
            "title": "alpha",
            "joined": False,
        }
    finally:
        unsub()
    # One's own name again is fine; the owner's browser has no link to name.
    assert c.post("/api/guest/name", json={"name": "SAM"}).status_code == 200
    assert owner.post("/api/guest/name", json={"name": "x"}).status_code == 403


def test_a_guests_focus_moves_a_pill_on_the_owners_rail(link, owner, monkeypatch):
    rec, tok = link
    monkeypatch.setattr(guests, "_live_instances", lambda: {})
    monkeypatch.setattr(guests, "_FOCUS", {})
    seen = []
    unsub = server._events.BUS.subscribe(
        lambda e: seen.append(e) if e["event"] == "guest.focus_changed" else None
    )
    try:
        c = _guest_client(tok)
        # Nobody here yet.
        assert owner.get("/api/guests").json()["links"][0]["focus"] is None
        r = c.post("/api/instances/alpha/focus", json={})
        assert r.status_code == 200 and r.json()["guest"] is True
        assert r.json()["focus"]["title"] == "alpha"
        # Arriving is an event (joined); staying put (the heartbeat) is not;
        # moving is.
        assert [e["data"]["title"] for e in seen] == ["alpha"]
        assert seen[0]["data"] == {
            "link": rec["id"],
            "label": "Mauricio",
            "title": "alpha",
            "joined": True,
        }
        c.post("/api/instances/alpha/focus", json={})
        assert len(seen) == 1
        c.post("/api/instances/beta/focus", json={})
        assert [e["new"] for e in seen] == ["alpha", "beta"] and seen[1][
            "old"
        ] == "alpha"
        assert seen[1]["data"]["joined"] is False
        # The owner's listing says where they are …
        assert owner.get("/api/guests").json()["links"][0]["focus"]["title"] == "beta"
        # … a session off the link is the invite's 403 …
        assert c.post("/api/instances/gamma/focus", json={}).status_code == 403
        # … and a stale report means they left.
        guests._FOCUS[rec["id"]]["ts"] -= guests.FOCUS_TTL_S + 1
        assert owner.get("/api/guests").json()["links"][0]["focus"] is None
        # The owner's own browser reporting is nobody's business.
        assert owner.post("/api/instances/alpha/focus", json={}).json() == {
            "ok": True,
            "guest": False,
        }
    finally:
        unsub()


def test_a_guest_chats_on_its_session_and_not_another(link, owner, monkeypatch):
    """The session chat (core.chat): a guest reads and writes the chat of a
    session their link reaches, as themselves; another session's is the
    invite's 403."""
    from backend.web.core import chat
    from backend.web.core import person as _person

    chat._reset()
    monkeypatch.setattr(guests, "_live_instances", lambda: {})
    monkeypatch.setattr(_person, "current", lambda: {"id": "o", "name": "Erik"})
    for t in ("alpha", "gamma"):
        monkeypatch.setitem(server.ENGINE.instances, t, object())
    rec, tok = link
    guests.set_name(rec["id"], "Sam")
    c = _guest_client(tok)
    try:
        r = c.get("/api/instances/alpha/chat")
        assert r.status_code == 200
        assert r.json()["me"] == {"id": "guest:" + rec["id"], "name": "Sam"}
        r = c.post("/api/instances/alpha/chat", json={"text": "hi Erik"})
        assert r.status_code == 201 and r.json()["from"] == "guest:" + rec["id"]
        owner.post("/api/instances/alpha/chat", json={"text": "hi Sam"})
        said = [
            (m["name"], m["text"])
            for m in c.get("/api/instances/alpha/chat").json()["messages"]
        ]
        assert said == [("Sam", "hi Erik"), ("Erik", "hi Sam")]
        assert c.get("/api/instances/gamma/chat").status_code == 403
        assert (
            c.post("/api/instances/gamma/chat", json={"text": "x"}).status_code == 403
        )
    finally:
        chat._reset()


def test_a_guests_message_needs_session_chat_for_guests_on(link, owner, monkeypatch):
    """Settings › Experimental › Session chat for guests (T-162): off, a
    guest's message is refused and says why; the owner still writes."""
    from backend.config import settings as settings_store
    from backend.web.core import chat

    chat._reset()
    monkeypatch.setattr(guests, "_live_instances", lambda: {})
    monkeypatch.setitem(server.ENGINE.instances, "alpha", object())
    settings_store.update_settings(
        ui={"experimental": {"items": {"guest-chat": False}}}
    )
    rec, tok = link
    c = _guest_client(tok)
    try:
        r = c.post("/api/instances/alpha/chat", json={"text": "hi"})
        assert r.status_code == 403
        assert r.json()["error"] == "Session chat for guests is off on this computer"
        assert (
            owner.post("/api/instances/alpha/chat", json={"text": "hi"}).status_code
            == 201
        )
        settings_store.update_settings(
            ui={"experimental": {"items": {"guest-chat": True}}}
        )
        assert (
            c.post("/api/instances/alpha/chat", json={"text": "hi"}).status_code == 201
        )
    finally:
        chat._reset()


# --------------------------------------------------------------------------- #
# the gate
# --------------------------------------------------------------------------- #
def test_guest_bearer_reaches_its_session_and_not_another(link, monkeypatch):
    _, tok = link
    c = _guest_client(tok)
    # The list is served (stubbed) …
    r = c.get("/api/instances")
    assert r.status_code == 200
    # … a session on the link answers for itself (404: no such session here) …
    r = c.get("/api/instances/alpha/diff")
    assert r.status_code != 401 and r.status_code != 403
    # … one off the link is the invite's 403, not the session's answer.
    r = c.get("/api/instances/gamma/diff")
    assert r.status_code == 403 and r.json()["error"] == guests.REFUSAL
    # The owner's surfaces are closed.
    assert c.get("/api/settings").status_code == 403
    assert c.post("/api/instances", json={"title": "x"}).status_code == 403
    assert c.get("/api/guests").status_code == 403


def test_guest_sees_itself_in_config(link):
    _, tok = link
    r = _guest_client(tok).get("/api/config")
    assert r.status_code == 200
    assert r.json()["guest"] == {
        "label": "Mauricio",
        "name": "",
        "sessions": ["alpha", "beta"],
    }


def test_owner_config_has_no_guest(owner):
    assert owner.get("/api/config").json()["guest"] is None


def test_query_token_redirect_sets_only_the_guest_cookie(link):
    _, tok = link
    c = TestClient(server.app)
    r = c.get("/?token=" + tok, follow_redirects=False, headers={"accept": "text/html"})
    assert r.status_code == 302 and r.headers["location"] == "/"
    cookies = r.headers.get_list("set-cookie")
    assert any(auth.cookie_name_for(tok) + "=" in ck for ck in cookies)
    # Never the owner's plain cookie, never the owner's token.
    assert not any(ck.startswith(auth.COOKIE_NAME + "=") for ck in cookies)
    assert not any(TOKEN in ck for ck in cookies)
    # The cookie signs the next request in, as a guest.
    r = c.get("/api/config")
    assert r.status_code == 200 and r.json()["guest"]["label"] == "Mauricio"
    assert c.get("/api/settings").status_code == 403


def test_revoked_link_is_a_401(link):
    rec, tok = link
    c = _guest_client(tok)
    assert c.get("/api/config").status_code == 200
    guests.revoke(rec["id"])
    assert (
        c.get("/api/config", headers={"accept": "application/json"}).status_code == 401
    )


def test_guest_token_is_not_the_owners(link):
    _, tok = link
    assert auth.token_valid(tok) is False
    assert auth.own_token_valid(tok) is False


def test_instances_rows_are_only_the_guests_own(link, monkeypatch):
    _, tok = link
    monkeypatch.setattr(guests, "_live_instances", lambda: {})
    monkeypatch.setattr(
        server,
        "_guest_rows",
        lambda request, rows: guests.stub_rows(
            [
                {"title": "alpha", "branch": "b", "status": "running"},
                {"title": "zeta", "branch": "z", "status": "idle"},
            ],
            guests.scope_guest(request),
        ),
    )
    rows = _guest_client(tok).get("/api/instances").json()
    assert rows == [{"title": "alpha", "branch": "b", "status": "running"}]


# --------------------------------------------------------------------------- #
# the owner's routes
# --------------------------------------------------------------------------- #
def test_owner_creates_lists_and_revokes(owner, monkeypatch):

    async def _yes(scope):
        return True

    monkeypatch.setattr(auth, "may_configure", _yes)
    r = owner.post("/api/guests", json={"label": "Pat", "sessions": ["alpha"]})
    assert r.status_code == 201, r.text
    row = r.json()
    assert row["label"] == "Pat" and row["sessions"] == ["alpha"]
    # No tunnel in tests: the public URLs are null, the on-your-network one
    # carries the token (test_urls_come_from_the_tunnel covers the tunnel).
    assert row["url"] is None and row["phone_url"] is None
    assert row["local_url"].endswith("/?token=" + guests.token_of(row["id"]))
    assert "token" not in row

    r = owner.get("/api/guests")
    assert r.status_code == 200 and r.json()["gate_on"] is True
    assert [l["id"] for l in r.json()["links"]] == [row["id"]]
    assert r.json()["links"][0]["local_url"] == row["local_url"]

    r = owner.post("/api/guests/" + row["id"], json={"sessions": ["alpha", "beta"]})
    assert r.status_code == 200 and r.json()["sessions"] == ["alpha", "beta"]
    assert (
        owner.post("/api/guests/" + row["id"], json={"sessions": []}).status_code == 400
    )
    assert owner.post("/api/guests", json={"sessions": []}).status_code == 400

    assert owner.delete("/api/guests/" + row["id"]).status_code == 200
    assert owner.delete("/api/guests/" + row["id"]).status_code == 404
    assert owner.get("/api/guests").json()["links"] == []


def test_create_refused_while_the_gate_is_off(monkeypatch):
    monkeypatch.delenv("MINDFLOCK_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("MINDFLOCK_AUTH", raising=False)
    monkeypatch.delenv("CS_WEB_MODE", raising=False)

    async def _yes(scope):
        return True

    monkeypatch.setattr(auth, "may_configure", _yes)
    c = TestClient(server.app)
    r = c.post("/api/guests", json={"sessions": ["alpha"]})
    assert r.status_code == 409 and "gate" in r.json()["error"]
    assert c.get("/api/guests").json()["gate_on"] is False


def test_relayed_device_cannot_manage_links(owner):
    r = owner.get("/api/guests", headers={"X-MindFlock-Remote": "1"})
    assert r.status_code in (403,)


# --------------------------------------------------------------------------- #
# the public address and the kill switch
# --------------------------------------------------------------------------- #
@pytest.fixture
def no_tunnel(monkeypatch):
    """No cloudflared, no process: the tunnel module reports 'off/not installed'."""
    from backend.web.core import guest_tunnel

    monkeypatch.setattr(guest_tunnel, "_binary", lambda: None)
    monkeypatch.setattr(guest_tunnel, "_HOST", "")
    monkeypatch.setattr(guest_tunnel, "_ERROR", "")
    monkeypatch.setattr(guest_tunnel, "_TASK", None)
    monkeypatch.setattr(guest_tunnel, "_WANTED", False)
    yield guest_tunnel
    monkeypatch.setattr(guest_tunnel, "_HOST", "")


def _make_link(owner, monkeypatch):
    async def _yes(scope):
        return True

    monkeypatch.setattr(auth, "may_configure", _yes)
    r = owner.post("/api/guests", json={"sessions": ["alpha"]})
    assert r.status_code == 201, r.text
    return r.json()


def test_local_link_not_live_while_only_on_this_computer(owner, no_tunnel, monkeypatch):
    """Local mode + Tailscale up: the tailnet URL is right but nothing answers
    it (bound to 127.0.0.1), so the row says so — the UI asks for Make
    reachable instead of copying a link that hangs."""
    from backend.web.core import mobile_access

    monkeypatch.setattr(
        mobile_access, "tailnet_url", lambda: ("http://box.tail1.ts.net:8765/m", False)
    )
    row = _make_link(owner, monkeypatch)
    assert row["local_url"].startswith("http://box.tail1.ts.net:8765/?token=")
    assert row["local_live"] is False
    assert owner.get("/api/guests").json()["links"][0]["local_live"] is False


def test_local_link_live_once_reachable(owner, no_tunnel, monkeypatch):
    from backend.web.core import mobile_access

    monkeypatch.setattr(
        mobile_access, "tailnet_url", lambda: ("https://box.tail1.ts.net/m", True)
    )
    row = _make_link(owner, monkeypatch)
    assert row["local_url"].startswith("https://box.tail1.ts.net/?token=")
    assert row["local_live"] is True


def test_local_link_from_a_loopback_origin_is_not_live(owner, no_tunnel, monkeypatch):
    # No Tailscale: the fallback is the request's own origin, and 127.0.0.1
    # on someone else's machine is their machine.
    from backend.web.core import mobile_access

    monkeypatch.setattr(mobile_access, "tailnet_url", lambda: (None, False))
    owner.base_url = "http://127.0.0.1:8765"
    row = _make_link(owner, monkeypatch)
    assert row["local_url"].startswith("http://127.0.0.1:8765/?token=")
    assert row["local_live"] is False
    owner.base_url = "http://192.168.1.20:8765"
    assert owner.get("/api/guests").json()["links"][0]["local_live"] is True


def test_urls_come_from_the_tunnel(owner, no_tunnel, monkeypatch):
    async def _yes(scope):
        return True

    monkeypatch.setattr(auth, "may_configure", _yes)
    r = owner.post("/api/guests", json={"sessions": ["alpha"]})
    assert r.status_code == 201, r.text
    row = r.json()
    tok = guests.token_of(row["id"])
    # No tunnel: no public URL, the on-your-network one, and why.
    assert row["url"] is None and row["phone_url"] is None
    assert row["local_url"].endswith("/?token=" + tok)
    assert row["tunnel"]["installed"] is False
    # The tunnel up: the public address carries the token, at / and /m.
    monkeypatch.setattr(no_tunnel, "_HOST", "quiet-fox-1234.trycloudflare.com")
    r = owner.get("/api/guests").json()
    assert (
        r["tunnel"]["state"] == "up"
        and r["tunnel"]["url"] == "https://quiet-fox-1234.trycloudflare.com/"
    )
    assert (
        r["links"][0]["url"] == "https://quiet-fox-1234.trycloudflare.com/?token=" + tok
    )
    assert (
        r["links"][0]["phone_url"]
        == "https://quiet-fox-1234.trycloudflare.com/m?token=" + tok
    )


def test_kill_revokes_everything_and_stops_the_tunnel(owner, no_tunnel, monkeypatch):
    async def _yes(scope):
        return True

    monkeypatch.setattr(auth, "may_configure", _yes)
    stopped = []

    async def _stop():
        stopped.append(True)

    monkeypatch.setattr(no_tunnel, "stop", _stop)
    a = guests.create("a", ["alpha"])
    b = guests.create("b", ["beta"])
    ca, cb = _guest_client(a["token"]), _guest_client(b["token"])
    assert ca.get("/api/config").status_code == 200
    r = owner.delete("/api/guests/tunnel")
    assert r.status_code == 200 and r.json() == {"ok": True, "revoked": 2}
    assert stopped == [True]
    assert guests.list_links() == []
    assert (
        ca.get("/api/config", headers={"accept": "application/json"}).status_code == 401
    )
    assert (
        cb.get("/api/config", headers={"accept": "application/json"}).status_code == 401
    )


def test_tunnel_start_route_wants_and_reports(owner, no_tunnel, monkeypatch):
    async def _yes(scope):
        return True

    monkeypatch.setattr(auth, "may_configure", _yes)
    r = owner.post("/api/guests/tunnel", json={})
    assert r.status_code == 200
    assert r.json()["installed"] is False and r.json()["state"] in ("off", "failed")
    assert no_tunnel.wanted() is True


def test_tunnel_refused_while_gate_off(monkeypatch, no_tunnel):
    monkeypatch.delenv("MINDFLOCK_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("MINDFLOCK_AUTH", raising=False)
    monkeypatch.delenv("CS_WEB_MODE", raising=False)

    async def _yes(scope):
        return True

    monkeypatch.setattr(auth, "may_configure", _yes)
    assert TestClient(server.app).post("/api/guests/tunnel", json={}).status_code == 409


def test_revoke_closes_an_open_guest_socket(link):
    """The middleware's socket guard: a revoked link's terminal closes on the
    next frame in either direction, with the unauthorized close code."""
    import asyncio

    from starlette.websockets import WebSocketDisconnect

    rec, tok = link
    guest = guests.guest_for(tok)
    sent = []

    async def receive():
        return {"type": "websocket.receive", "text": "x"}

    async def send(msg):
        sent.append(msg)

    g_recv, g_send = auth._guest_socket_guard(
        "/api/instances/alpha/terminal", guest, receive, send
    )

    async def run():
        await g_send({"type": "websocket.send", "text": "out"})
        assert (await g_recv())["text"] == "x"
        guests.revoke(rec["id"])
        with pytest.raises(WebSocketDisconnect):
            await g_send({"type": "websocket.send", "text": "more"})
        with pytest.raises(WebSocketDisconnect):
            await g_recv()

    asyncio.run(run())
    assert sent[0]["type"] == "websocket.send"
    assert sent[1] == {"type": "websocket.close", "code": 4401}
    assert len(sent) == 2  # closed once, "more" never went out


def test_narrowing_a_link_closes_the_socket_it_lost(link):
    import asyncio

    from starlette.websockets import WebSocketDisconnect

    rec, tok = link
    guest = guests.guest_for(tok)

    async def receive():
        return {"type": "websocket.receive", "text": "x"}

    async def send(msg):
        pass

    g_recv, _ = auth._guest_socket_guard(
        "/api/instances/beta/terminal", guest, receive, send
    )

    async def run():
        await g_recv()
        guests.update(rec["id"], sessions=["alpha"])  # beta dropped
        with pytest.raises(WebSocketDisconnect):
            await g_recv()

    asyncio.run(run())


def test_public_scope_never_carries_the_token(link):
    _, tok = link
    g = guests.guest_for(tok)
    assert g["_token"] == tok
    scope = {"state": {"guest": g}}
    assert guests.public_scope(scope) == {
        "label": "Mauricio",
        "name": "",
        "sessions": ["alpha", "beta"],
    }


def test_doctor_wants_cloudflared_for_guest_links(monkeypatch):
    from backend import doctor
    from backend.web.core import guest_tunnel

    monkeypatch.setattr(
        doctor, "_peer_settings", lambda: {"relay": "auto", "enabled": False}
    )
    monkeypatch.setattr(
        "backend.peer.tunnel.find_cloudflared", lambda configured="": None
    )
    monkeypatch.setattr(
        doctor,
        "_cloudflared_install",
        lambda: ("brew install cloudflared", "cloudflared"),
    )
    monkeypatch.setattr(guest_tunnel, "_WANTED", False)
    assert doctor.check_cloudflared().status == "info"
    guests.create("x", ["alpha"])
    c = doctor.check_cloudflared()
    assert c.status == "warn" and c.install is True and "guest link" in c.detail


# --------------------------------------------------------------------------- #
# the guest's terminal: read-only attach, keystrokes by send-keys
# --------------------------------------------------------------------------- #
class _Pty:
    """A PTY stand-in: the server reads/writes ``fd``; ``received`` is what
    reached the attach client."""

    def __init__(self, argv) -> None:
        import socket

        self.argv = argv
        self.mine, self.peer = socket.socketpair()
        self.fd = self.mine.fileno()
        self.peer.setblocking(False)

    def setwinsize(self, rows, cols):
        pass

    def terminate(self, force=False):
        pass

    def received(self, wait=0.3) -> bytes:
        import time

        end, got = time.time() + wait, b""
        while time.time() < end:
            try:
                got += self.peer.recv(65536)
            except BlockingIOError:
                time.sleep(0.02)
        return got


class _Inst:
    def GetWorktreePath(self):
        return "/nonexistent/wt"


@pytest.fixture
def ptys(monkeypatch, tmp_path):
    """Both attach kinds and send-keys captured; nothing reaches tmux."""
    from backend.web.core import ownership

    got = {"owner": [], "readonly": [], "keys": []}

    def owner_spawn(argv, **kw):
        got["owner"].append(_Pty(argv))
        return got["owner"][-1]

    def readonly_spawn(name, rows, cols):
        got["readonly"].append(_Pty(["attach-session", "-r", "=" + name]))
        return got["readonly"][-1]

    monkeypatch.setattr(mux, "spawn_pty", owner_spawn)
    monkeypatch.setattr(server._guest_terminal, "spawn_readonly_attach", readonly_spawn)
    monkeypatch.setattr(
        server._guest_terminal,
        "send_keys",
        lambda name, data: got["keys"].append((name, data)),
    )
    monkeypatch.setattr(server.ENGINE, "instances", {"alpha": _Inst()})
    monkeypatch.setattr(guests, "_live_instances", lambda: {})
    monkeypatch.setattr(
        server, "ensure_terminal_session", lambda inst, t: ("mf_" + t, None)
    )
    monkeypatch.setattr(
        server, "_ensure_shell_session", lambda t, wt: ("mf_" + t + "_sh", None)
    )
    monkeypatch.setattr(server, "_budget_locked", lambda title: False)
    monkeypatch.setattr(server, "_note_human_input", lambda *a: None)
    ownership._reset_for_tests()
    monkeypatch.setattr(ownership, "_path", lambda: str(tmp_path / "owners.json"))
    monkeypatch.setattr(ownership, "caller", lambda scope: ("", "laptop"))
    yield got
    ownership._reset_for_tests()


def _until(cond, timeout=3.0):
    import time

    end = time.time() + timeout
    while not cond():
        assert time.time() < end, "timed out"
        time.sleep(0.02)


@pytest.mark.parametrize("pane", ["terminal", "shell"])
def test_a_guests_socket_is_read_only_and_types_by_send_keys(link, ptys, pane):
    """The tmux prefix on a writable client would hand a guest tmux itself
    (prefix c: a new window running a plain shell). A guest's socket attaches
    READ-ONLY; their keystrokes go into the exact pane by send-keys; only the
    terminal's answers to tmux's probes reach the attach client."""
    _, tok = link
    name = "mf_alpha" if pane == "terminal" else "mf_alpha_sh"
    with _guest_client(tok).websocket_connect("/api/instances/alpha/" + pane) as ws:
        ws.receive_text()  # who drives
        ws.send_bytes(b"\x02c")  # Ctrl+B c
        ws.send_text("ls\r")
        _until(lambda: b"".join(d for _n, d in ptys["keys"]) == b"\x02cls\r")
        ws.send_bytes(b"\x1b[?1;2c")  # the browser answering tmux's DA1
        assert ptys["readonly"][0].received() == b"\x1b[?1;2c"
    assert ptys["owner"] == []
    assert {n for n, _d in ptys["keys"]} == {name}


@pytest.mark.parametrize("pane", ["terminal", "shell"])
def test_the_owners_socket_keeps_its_writable_attach(owner, link, ptys, pane):
    with owner.websocket_connect("/api/instances/alpha/" + pane) as ws:
        ws.receive_text()
        ws.send_bytes(b"pwd\r")
        assert ptys["owner"][0].received() == b"pwd\r"
    assert "-r" not in ptys["owner"][0].argv
    assert ptys["readonly"] == [] and ptys["keys"] == []


@pytest.mark.parametrize(
    "reason, retried", [("failed", False), ("timeout", False), ("exited", True)]
)
def test_a_failed_tunnel_is_not_restarted_by_every_look(
    owner, no_tunnel, monkeypatch, reason, retried
):
    """The People screen polls GET /api/guests every 2 s while the tunnel says
    ``starting``. A start that failed must stay ``failed`` (with its reason)
    until Try again — restarting it from the GET respawned cloudflared on
    every poll and the screen read "Starting…" for ever. A tunnel that was up
    and dropped (``exited``) is still brought back by a look."""
    guests.create("a", ["alpha"])
    monkeypatch.setattr(no_tunnel, "_binary", lambda: "/usr/bin/cloudflared")
    monkeypatch.setattr(no_tunnel, "_ERROR", "the Cloudflare tunnel didn't start")
    monkeypatch.setattr(no_tunnel, "_REASON", reason)
    starts = []

    def _ensure():
        starts.append(True)
        return no_tunnel.status()

    monkeypatch.setattr(no_tunnel, "ensure", _ensure)
    for _ in range(3):
        r = owner.get("/api/guests")
        assert r.status_code == 200
        assert r.json()["tunnel"]["state"] == "failed"
        assert r.json()["tunnel"]["error"] == "the Cloudflare tunnel didn't start"
    assert bool(starts) is retried

    # Try again is the owner's way back.
    async def _yes(scope):
        return True

    monkeypatch.setattr(auth, "may_configure", _yes)
    starts.clear()
    assert owner.post("/api/guests/tunnel", json={}).status_code == 200
    assert starts == [True]


def test_event_filter_follows_a_narrowed_or_revoked_link(monkeypatch):
    # The events socket captures the guest at connect time; the owner then
    # narrows the link (or revokes it). The socket guard keeps /api/events
    # open after a narrowing (the path is still allowed), so the filter
    # itself must read the link as it stands NOW: a session taken off the
    # link must stop streaming its events to the guest at once.
    monkeypatch.setattr(guests, "_live_instances", lambda: {})
    rec = guests.create("x", ["alpha", "beta"])
    g = guests.guest_for(rec["token"])  # what the middleware hands the socket
    assert guests.event_allowed({"session": "beta"}, g)
    guests.update(rec["id"], sessions=["alpha"])
    assert not guests.event_allowed({"session": "beta"}, g)
    assert guests.event_allowed({"session": "alpha"}, g)
    guests.revoke(rec["id"])
    assert not guests.event_allowed({"session": "alpha"}, g)
    assert not guests.event_allowed({"session": ""}, g)


class _PasteInst:
    def __init__(self, folder):
        self.Path = str(folder)

    def Started(self):
        return True

    def GetWorktreePath(self):
        return self.Path


def test_a_guest_cannot_paste_into_a_session_off_its_link(link, tmp_path, monkeypatch):
    # /api/paste-image is a GLOBAL guest POST (a pasted image for the guest's
    # own pane), so the gate never sees its ?session= — and the handler writes
    # into THAT session's worktree. A guest must not be able to drop files
    # into (or learn the path of) a session that is not on their link.
    _, tok = link
    monkeypatch.setattr(guests, "_live_instances", lambda: {})
    monkeypatch.setattr(server, "_exclude_artifacts", lambda folder: None)
    other = tmp_path / "gamma-worktree"
    other.mkdir()
    monkeypatch.setitem(server.ENGINE.instances, "gamma", _PasteInst(other))
    c = _guest_client(tok)
    r = c.post(
        "/api/paste-image?session=gamma",
        content=b"\x89PNG not really",
        headers={"Content-Type": "image/png"},
    )
    written = [p for p in other.rglob("*") if p.is_file()]
    assert r.status_code == 403 and not written


def test_a_guest_pastes_into_a_session_on_its_link_and_nowhere_else(
    link, tmp_path, monkeypatch
):
    _, tok = link
    monkeypatch.setattr(guests, "_live_instances", lambda: {})
    monkeypatch.setattr(server, "_exclude_artifacts", lambda folder: None)
    mine = tmp_path / "alpha-worktree"
    mine.mkdir()
    monkeypatch.setitem(server.ENGINE.instances, "alpha", _PasteInst(mine))
    c = _guest_client(tok)
    png = {"Content-Type": "image/png"}
    r = c.post("/api/paste-image?session=alpha", content=b"\x89PNG", headers=png)
    assert r.status_code == 200, r.text
    assert [p for p in mine.rglob("*") if p.is_file()]
    # No session named: that would land under the owner's config dir.
    r = c.post("/api/paste-image", content=b"\x89PNG", headers=png)
    assert r.status_code == 403


def test_a_guest_cannot_speak_as_a_session_off_its_link(link, monkeypatch):
    _, tok = link
    monkeypatch.setattr(guests, "_live_instances", lambda: {})
    for t in ("alpha", "beta", "gamma"):
        monkeypatch.setitem(server.ENGINE.instances, t, _PasteInst("/nowhere"))
    c = _guest_client(tok)
    r = c.post("/api/instances/alpha/messages", json={"text": "hi", "from": "gamma"})
    assert r.status_code == 403, r.text
    # The same call with no sender, or one on the link, is not refused here.
    for sender in ("", "beta"):
        r = c.post("/api/instances/alpha/messages", json={"text": "hi", "from": sender})
        assert r.status_code != 403, (sender, r.text)


def test_a_guest_thread_shows_only_the_links_family(link):
    rec, _ = link
    body = {
        "title": "alpha",
        "parent": "owner-main",
        "members": [
            {"title": "alpha", "role": "self"},
            {"title": "owner-main", "role": "parent", "branch": "secret/plan"},
        ],
        "items": [
            {"type": "spawn", "from": "owner-main", "to": "alpha", "text": "seed"},
            {"type": "message", "from": "alpha", "to": "owner-main", "text": "done"},
            {"type": "message", "from": "alpha", "to": "beta", "text": "fyi"},
            {"type": "message", "from": "", "to": "alpha", "text": "from the cli"},
        ],
        "more": False,
    }
    seen = server._guest_thread(body, {"sessions": ["alpha", "beta"]})
    assert seen["parent"] is None
    assert [m["title"] for m in seen["members"]] == ["alpha"]
    assert [i["text"] for i in seen["items"]] == ["fyi", "from the cli"]
    assert "secret/plan" not in json.dumps(seen)


def test_a_guest_sees_no_other_devices(link, monkeypatch):
    _, tok = link
    monkeypatch.setattr(
        server._remote,
        "devices_json",
        lambda: {
            "self": {"device": "laptop", "host": "Laptop", "os": "linux"},
            "remote_control": True,
            "devices": [{"device": "mini", "host": "Mac mini", "ip": "100.1.2.3"}],
        },
    )
    body = _guest_client(tok).get("/api/devices").json()
    assert body["devices"] == [] and body["remote_control"] is False
    assert "100.1.2.3" not in json.dumps(body)
    # The owner still sees them.
    assert (
        server.list_devices(None).body
        and b"100.1.2.3" in server.list_devices(None).body
    )
