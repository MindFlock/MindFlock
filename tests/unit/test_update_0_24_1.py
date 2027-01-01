"""What the 0.24.1 update pins: which host a tracker's sign-in goes to, how
long an open socket lasts, what each caller is answered, and what a report or
a log keeps to its owner."""

from __future__ import annotations

import asyncio
import http.server
import os
import sqlite3
import stat
import threading
import time
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.config import settings as config_settings
from backend.ticket_ingestion import claude_runner
from backend.ticket_ingestion.providers import shortcut
from backend.web.core import (
    auth,
    feedback,
    fleet,
    mobile_access,
    phone_gate,
    remote,
    tailnet_trust,
)
from tests._timing import calibration_ms, cheapest
from tests.unit.test_configure_guard import (  # noqa: F401 — fixtures
    LOOPBACK,
    TAILNET,
    TOKEN,
    _client,
    app,
    untrusted,
)


# --------------------------------------------------------------------------- #
# Ticket attachments
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "url",
    [
        "https://other.example/shot.png?ref=app.shortcut.com",
        "https://other.example/app.shortcut.com/b.png",
        "https://app.shortcut.com.other.example/b.png",
        "https://otherapp.shortcut.com/b.png",
        "https://app.shortcut.com@other.example/b.png",
        "http://app.shortcut.com/b.png",
        "https://app.shortcut.com:8443/b.png",
    ],
)
def test_only_shortcuts_own_hosts_get_its_token(url):
    data = {"description": "see " + url, "comments": [], "files": [{"url": url}]}
    got = shortcut._extract_attachments(data, "TOKEN")
    assert got and not any(att.auth_headers for att in got)


@pytest.mark.parametrize(
    "host",
    [
        "app.shortcut.com",
        "api.app.shortcut.com",
        "media.app.shortcut.com",
        "files.shortcut.com",
    ],
)
def test_shortcuts_own_files_still_get_the_token(host):
    data = {"description": "see https://%s/api/x/shot.png" % host}
    (att,) = shortcut._extract_attachments(data, "TOKEN")
    assert att.auth_headers == {"Shortcut-Token": "TOKEN"}


@pytest.fixture()
def web(monkeypatch):
    """A tiny web server: ``/go?to=<url>`` redirects, all else answers "x"."""
    # 1.0 fetches nothing from this computer itself; the server here is.
    monkeypatch.setattr(claude_runner, "_on_this_computer", lambda ip: False)
    seen: list = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            seen.append((self.headers["Host"], self.headers.get("Shortcut-Token")))
            if self.path.startswith("/go?to="):
                self.send_response(302)
                self.send_header("Location", self.path[len("/go?to=") :])
                self.end_headers()
            else:
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"x")

        def log_message(self, *a):
            pass

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield SimpleNamespace(port=srv.server_port, seen=seen)
    srv.shutdown()
    srv.server_close()


async def _download(tmp_path, url, headers):
    runner = claude_runner.ClaudeCodeRunner.__new__(claude_runner.ClaudeCodeRunner)
    att = claude_runner.Attachment(name="a.png", url=url, auth_headers=headers)
    return await runner._download_attachments(
        tmp_path, SimpleNamespace(id="1", attachments=[att])
    )


async def test_a_redirect_to_another_host_leaves_the_token_behind(tmp_path, web):
    first, other = "127.0.0.1:%d" % web.port, "localhost:%d" % web.port
    url = "http://%s/go?to=http://%s/a.png" % (first, other)
    assert len(await _download(tmp_path, url, {"Shortcut-Token": "T"})) == 1
    assert web.seen == [(first, "T"), (other, None)]


async def test_a_redirect_on_the_same_host_keeps_the_token(tmp_path, web):
    url = "http://127.0.0.1:%d/go?to=/a.png" % web.port
    assert len(await _download(tmp_path, url, {"Shortcut-Token": "T"})) == 1
    assert [t for _h, t in web.seen] == ["T", "T"]


async def test_a_link_that_is_no_address_is_skipped(tmp_path):
    assert await _download(tmp_path, "http://[bad/x.png", {}) == []


# --------------------------------------------------------------------------- #
# An open socket after what it signed in with changes
# --------------------------------------------------------------------------- #
@pytest.fixture()
def gated(tmp_path, monkeypatch):
    """The gate alone, on, in front of a socket that echoes."""
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "s.json"))
    config_settings.invalidate()
    monkeypatch.delenv("MINDFLOCK_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "1")
    monkeypatch.setattr(auth, "_SOCKET_RECHECK_S", 0.1, raising=False)
    got: list = []

    async def echo(scope, receive, send):
        while True:
            msg = await receive()
            if msg["type"] == "websocket.connect":
                await send({"type": "websocket.accept"})
            elif msg["type"] == "websocket.disconnect":
                return
            elif msg["text"] == "bye":
                await send({"type": "websocket.close", "code": 1000})
                return
            else:
                got.append(msg["text"])
                await send({"type": "websocket.send", "text": msg["text"]})

    yield SimpleNamespace(client=lambda: TestClient(auth.AuthMiddleware(echo)), got=got)
    config_settings.invalidate()


def _echoes(ws, text):
    ws.send_text(text)
    assert ws.receive_text() == text


def _is_closed(ws):
    """Closed by the gate although nothing is typed. (A socket that stays
    open would block a read, so an echo is asked for after a while.)"""
    time.sleep(0.5)
    ws.send_text("late")
    with pytest.raises(WebSocketDisconnect) as ended:
        ws.receive_text()
    assert ended.value.code == 4401


@pytest.mark.parametrize("how", ["cookie", "bearer", "query"])
@pytest.mark.parametrize("kind", ["own", "fleet"])
def test_a_changed_key_closes_the_open_socket(gated, monkeypatch, how, kind):
    key = {"now": "fleet-key-old-0123456789"}
    monkeypatch.setattr(fleet, "key_valid", lambda c: c == key["now"])
    tok = auth.get_token() if kind == "own" else key["now"]
    c = gated.client()
    url = "/api/instances/alpha/terminal"
    if how == "cookie":
        c.cookies.set("mf_auth", tok)
    elif how == "bearer":
        c.headers["Authorization"] = "Bearer " + tok
    else:
        url += "?token=" + tok
    with c.websocket_connect(url) as ws:
        _echoes(ws, "before")
        time.sleep(0.3)  # rechecked, still good
        _echoes(ws, "still")
        if kind == "own":
            auth.rotate_token()
        else:
            key["now"] = "fleet-key-new-0123456789"
        _is_closed(ws)
    assert gated.got == ["before", "still"]


def test_a_phone_that_is_signed_out_is_closed(gated, monkeypatch):
    phone = {"in": True}
    monkeypatch.setattr(auth, "phone_pairing_on", lambda: True)
    who = {"id": "p1", "name": "iPhone"}
    monkeypatch.setattr(
        mobile_access, "phone_for", lambda c: who if phone["in"] and c == "P" else None
    )
    monkeypatch.setattr(
        mobile_access, "phone_by_id", lambda i: who if phone["in"] else None
    )
    monkeypatch.setattr(phone_gate, "_SOCKET_RECHECK_S", 0.1)
    c = gated.client()
    c.cookies.set("mf_auth_phone", "P")
    with c.websocket_connect("/api/events") as ws:
        time.sleep(0.3)
        _echoes(ws, "a")
        phone["in"] = False
        _is_closed(ws)


def test_a_tailscale_account_no_longer_trusted_is_closed(gated, monkeypatch):
    trusted = {"now": True}

    async def _trusted(_scope):
        return trusted["now"]

    monkeypatch.setattr(tailnet_trust, "request_trusted", _trusted)
    with gated.client().websocket_connect("/api/events") as ws:
        time.sleep(0.3)
        _echoes(ws, "a")
        trusted["now"] = False
        _is_closed(ws)


def test_turning_the_sign_in_on_closes_a_socket_without_one(gated, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    with gated.client().websocket_connect("/api/instances/a/terminal") as ws:
        time.sleep(0.3)
        _echoes(ws, "a")
        monkeypatch.setenv("MINDFLOCK_AUTH", "1")
        _is_closed(ws)


def test_the_apps_own_close_code_still_reaches_the_browser(gated):
    c = gated.client()
    c.cookies.set("mf_auth", auth.get_token())
    with c.websocket_connect("/api/events") as ws:
        ws.send_text("bye")
        with pytest.raises(WebSocketDisconnect) as ended:
            ws.receive_text()
        assert ended.value.code == 1000


def test_a_check_that_fails_once_closes_nothing(gated, monkeypatch):
    answers = [True, RuntimeError("busy")]

    async def _trusted(_scope):
        got = answers.pop(0) if answers else True
        if isinstance(got, Exception):
            raise got
        return got

    monkeypatch.setattr(tailnet_trust, "request_trusted", _trusted)
    with gated.client().websocket_connect("/api/events") as ws:
        time.sleep(0.4)
        assert not answers or "_SOCKET_RECHECK_S" not in vars(auth)
        _echoes(ws, "a")


def test_a_busy_tailscale_signs_nobody_out(monkeypatch):
    tt = tailnet_trust
    tt.clear_cache()
    me = tt.Peer(login="me@example.com", tagged=False, node="pc")
    said = {"code": 0, "out": b"{}", "err": b""}
    monkeypatch.setattr(tt, "_parse_whois", lambda data: me)
    monkeypatch.setattr(tt._tailscale_cli, "tailscale_bin", lambda: "tailscale")
    monkeypatch.setattr(
        tt._tailscale_cli,
        "run",
        lambda *a, **k: SimpleNamespace(
            returncode=said["code"], stdout=said["out"], stderr=said["err"]
        ),
    )
    monkeypatch.setattr(tt, "CACHE_TTL", 0)
    assert tt.whois("100.64.0.9") == me
    said.update(code=1, err=b"failed to connect to local tailscaled")
    assert tt.whois("100.64.0.9") == me
    assert tt.whois("100.64.0.10") is None  # never known: still nobody
    # A real "not theirs" is believed at once.
    said.update(err=b"peer not found\n")
    assert tt.whois("100.64.0.9") is None
    said.update(err=b"failed to connect to local tailscaled")
    assert tt.whois("100.64.0.9") is None
    tt.clear_cache()


async def test_an_open_sockets_address_is_looked_up_once(monkeypatch):
    asked: list = []
    peer = tailnet_trust.Peer(login="me@example.com", tagged=False, node="pc")
    monkeypatch.setattr(tailnet_trust, "trusted_logins", lambda: ["me@example.com"])
    monkeypatch.setattr(tailnet_trust, "whois", lambda ip: peer)
    monkeypatch.setattr(
        tailnet_trust, "peer_ip", lambda s: asked.append(1) or "100.64.0.9"
    )
    ws = {"type": "websocket", "headers": []}
    assert await tailnet_trust.request_trusted(ws)
    assert await tailnet_trust.request_trusted(ws)
    assert len(asked) == 1


# --------------------------------------------------------------------------- #
# A device that asks for no sign-in, linked with ones that do
# --------------------------------------------------------------------------- #
OWNER_ONLY = [
    ("PUT", "/api/ideas/settings", {"auto": True}),
    ("POST", "/api/instances/alpha/send-to-device", {"device": "other"}),
    ("POST", "/api/instances/alpha/send-files", {"device": "other", "paths": ["a"]}),
    (
        "POST",
        "/api/instances/alpha/remote-control",
        {"target": "other::b", "action": "status"},
    ),
    ("POST", "/api/instances/alpha/handoff", {"device": "other"}),
    ("POST", "/api/placement/moves/m1/undo", {}),
    ("POST", "/api/placement/proposals/p1/accept", {}),
]


@pytest.fixture()
def alpha(app, tmp_path, monkeypatch):  # noqa: F811
    """``app`` with a session called alpha and its ideas in a scratch file."""
    from backend.web import server
    from backend.web.core import idea_backlog

    inst = SimpleNamespace(Title="alpha", Path=str(tmp_path), Program="claude")
    monkeypatch.setitem(server.ENGINE.instances, "alpha", inst)
    monkeypatch.setattr(idea_backlog, "put_settings", lambda p: {"auto": True})
    return app


@pytest.mark.parametrize("method,path,body", OWNER_ONLY)
def test_acting_on_other_devices_takes_the_owner(alpha, method, path, body):
    r = _client(alpha, TAILNET).request(method, path, json=body)
    assert r.status_code == 403, r.text
    assert r.json()["error"] == auth.CONFIGURE_REFUSED


@pytest.mark.parametrize("who", ["here", "token", "fleet", "tailscale"])
@pytest.mark.parametrize("method,path,body", OWNER_ONLY)
def test_the_owner_gets_past_that_check(alpha, monkeypatch, who, method, path, body):
    """The person at this device, a signed-in phone or another of their
    devices with the shared key, and a trusted Tailscale account."""
    from backend.web import server
    from backend.web.core import placement_handoff

    # What comes after the check stops here, before any session is touched.
    stop = server.JSONResponse({"error": "past the check"}, status_code=418)
    monkeypatch.setattr(server, "git_available", lambda: False)
    monkeypatch.setattr(server, "_no_git_response", lambda: stop)
    monkeypatch.setattr(server, "_inst_or_404", lambda t: (None, stop))
    monkeypatch.setattr(server, "_closed_send_refusal", lambda t: None)
    monkeypatch.setattr(placement_handoff, "_row", lambda t: {"title": t})

    def _checks(*a, **k):
        raise placement_handoff.Refusal(418, "stop", "past the check")

    monkeypatch.setattr(placement_handoff, "checks", _checks)
    kw, peer = {}, TAILNET
    if who == "here":
        peer = LOOPBACK
    elif who == "token":
        kw["cookies"] = {"mf_auth": TOKEN}
    elif who == "fleet":
        monkeypatch.setattr(fleet, "key_valid", lambda c: c == "FLEETKEY")
        kw["headers"] = {"Authorization": "Bearer FLEETKEY"}
    else:

        async def _yes(_scope):
            return True

        monkeypatch.setattr(tailnet_trust, "request_trusted", _yes)
    r = _client(alpha, peer, **kw).request(method, path, json=body)
    assert auth.CONFIGURE_REFUSED not in r.text, r.text
    assert r.status_code != 403


@pytest.fixture()
def probe(app, monkeypatch):  # noqa: F811
    """A route that notes the credential a request to another device would
    carry: at once, in a thread, and in work that goes on by itself."""
    seen: list = []
    monkeypatch.setattr(remote, "_fleet_key_for", lambda d: "FLEETKEY")

    def _note():
        seen.append(remote._headers_for("other").get("Authorization"))

    async def _probe():
        async def later():
            await asyncio.sleep(0)
            _note()

        _note()
        await asyncio.to_thread(_note)
        await asyncio.create_task(later())
        return {"ok": True}

    async def _vouched():
        getattr(auth, "caller_vouched", lambda: None)()
        _note()
        return {"ok": True}

    paths = {"/api/mf-probe": _probe, "/api/mf-vouched": _vouched}
    paths["/api/hooks/flyway/" + "ab" * 16] = _probe
    paths["/api/notify/act/" + "ab" * 16] = _probe
    for path, fn in paths.items():
        app.add_api_route(path, fn, methods=["GET", "POST"])
        app.router.routes.insert(0, app.router.routes.pop())
    yield SimpleNamespace(app=app, seen=seen)
    del app.router.routes[: len(paths)]


def test_an_unknown_callers_request_carries_no_credential(probe):
    assert _client(probe.app, TAILNET).get("/api/mf-probe").status_code == 200
    assert probe.seen == [None] * 3
    assert not getattr(auth, "asked_by_stranger", lambda: True)()


def test_the_owners_requests_still_carry_it(probe, monkeypatch):
    here = _client(probe.app, LOOPBACK)
    phone = _client(probe.app, TAILNET, cookies={"mf_auth": TOKEN})
    monkeypatch.setattr(fleet, "key_valid", lambda c: c == "FLEETKEY")
    linked = _client(
        probe.app,
        TAILNET,
        headers={"Authorization": "Bearer FLEETKEY", "X-MindFlock-Remote": "box"},
    )
    for c in (here, phone, linked):
        probe.seen.clear()
        assert c.get("/api/mf-probe").status_code == 200
        assert probe.seen == ["Bearer FLEETKEY"] * 3


@pytest.mark.parametrize("path", ["/api/hooks/flyway/", "/api/notify/act/"])
def test_a_routes_hook_and_a_push_button_are_the_owners_work(probe, path):
    r = _client(probe.app, TAILNET).post(path + "ab" * 16)
    assert r.status_code == 200
    assert probe.seen == ["Bearer FLEETKEY"] * 3


def test_a_device_the_route_recognised_is_not_unknown(probe):
    assert _client(probe.app, TAILNET).get("/api/mf-vouched").status_code == 200
    assert probe.seen == ["Bearer FLEETKEY"]


async def test_an_unknown_callers_refresh_leaves_the_owners_lists(monkeypatch):
    monkeypatch.setattr(auth, "asked_by_stranger", lambda: True, raising=False)
    monkeypatch.setattr(remote, "_http_session", None)  # would raise if used
    dev = {"key": "other", "base_url": "http://x.invalid", "instances": [1]}
    await remote._fetch_instances(dev)
    assert dev["instances"] == [1]


# --------------------------------------------------------------------------- #
# A read-only SQLite connection
# --------------------------------------------------------------------------- #
def _sqlite(path):
    with sqlite3.connect(path) as c:
        c.execute("CREATE TABLE t (x)")
    c.close()


def test_a_read_only_sqlite_connection_stays_in_its_file(tmp_path):
    from backend.web.addons.dbclient.adapters import SqliteAdapter

    db, other = tmp_path / "a.db", tmp_path / "b.db"
    _sqlite(db)
    _sqlite(other)
    conn = SqliteAdapter().connect({"file": str(db), "read_only": True})
    try:
        assert conn.execute("SELECT count(*) FROM t").fetchall() == [(0,)]
        assert conn.execute("PRAGMA table_info(t)").fetchall()
        for sql in (
            "ATTACH DATABASE '%s' AS o" % other,
            "ATTACH DATABASE 'file:%s?mode=rw' AS o" % db,
            "VACUUM INTO '%s'" % (tmp_path / "copy.db"),
        ):
            with pytest.raises(sqlite3.DatabaseError):
                conn.execute(sql)
    finally:
        conn.close()
    assert not (tmp_path / "copy.db").exists()


def test_a_writable_sqlite_connection_may_still_attach(tmp_path):
    from backend.web.addons.dbclient.adapters import SqliteAdapter

    db, other = tmp_path / "a.db", tmp_path / "b.db"
    _sqlite(db)
    _sqlite(other)
    conn = SqliteAdapter().connect({"file": str(db)})
    try:
        conn.execute("ATTACH DATABASE '%s' AS o" % other)
        assert conn.execute("SELECT count(*) FROM o.t").fetchall() == [(0,)]
    finally:
        conn.close()


# --------------------------------------------------------------------------- #
# The engine log
# --------------------------------------------------------------------------- #
@pytest.fixture()
def engine_log(tmp_path, monkeypatch):
    from backend import log

    monkeypatch.setattr(log, "logFileName", str(tmp_path / "mf.log"))
    for attr in ("globalLogFile", "InfoLog", "WarningLog", "ErrorLog"):
        monkeypatch.setattr(log, attr, None)
    monkeypatch.setattr(log, "_bytes_written", 0)
    old = os.umask(0o022)
    yield log
    os.umask(old)
    if log.globalLogFile is not None:
        log.globalLogFile.close()


def _mode(path):
    return stat.S_IMODE(os.stat(path).st_mode)


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_a_new_log_is_its_owners(engine_log):
    engine_log.Initialize(False)
    assert _mode(engine_log.logFileName) == 0o600
    with engine_log._LOCK:
        engine_log._rotate()
    assert _mode(engine_log.logFileName) == 0o600
    assert _mode(engine_log.logFileName + ".1") == 0o600


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_an_older_versions_log_becomes_its_owners(engine_log):
    names = (engine_log.logFileName, engine_log.logFileName + ".1")
    for p in names:
        with open(p, "w") as f:
            f.write("kept\n")
        os.chmod(p, 0o644)
    engine_log.Initialize(False)
    for p in names:
        assert _mode(p) == 0o600
        with open(p) as f:
            assert f.read().startswith("kept\n")


# --------------------------------------------------------------------------- #
# What a problem report leaves out
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "line,secret",
    [
        ('{"password": "%s"}', "hunter2pw"),
        ('{"password": "%s"}', "hun ter2 pw"),
        ('{\\"password\\": \\"%s\\"}', "hunter2"),
        ("{'api_key': '%s'}", "abcd1234efgh5678"),
        ('{"client_secret": "%s"}', "abcdefghijkl"),
        ("Cookie: mf_auth=%s", "abc123" + "def456"),
        ("GET /m?token=%s", "ab-12"),
        ("aws %s", "ASIA" + "ABCDEFGH12345678"),
        ("npm %s", "npm_" + "a1B2" * 9),
        ("stripe %s", "sk_live_" + "a1B2" * 6),
        ("linear %s", "lin_api_" + "a1B2" * 10),
        ("code MF-%s", "K7QD-9X2M-PPLE"),
        ("push %s", "tk_" + "abcdefghij" * 3),
        ("POST https://ntfy.sh/%s 200", "mindflock-a8f3k2m9x1"),
        ("POST /api/hooks/flyway/%s", "a9f271d0" * 4),
        ("key %s loaded", "6c74e16d" * 8),
    ],
)
def test_a_report_leaves_the_key_out(line, secret):
    out, n = feedback.scrub(line % secret)
    assert secret not in out and n >= 1, out


@pytest.mark.parametrize(
    "line",
    [
        "at commit " + "0daddbbf2a" * 4,
        "max_tokens=4096",
        "the token is refused",
        "GET /api/instances?all=1&sizes=1",
    ],
)
def test_a_report_keeps_what_is_no_key(line):
    assert feedback.scrub(line) == (line, 0)


@pytest.mark.parametrize("known_from", ["cache", "list"])
def test_an_unknown_callers_refusal_is_not_no_claim(monkeypatch, known_from):
    """A ticket running on another device stays taken when that device refused
    the question because it was asked without the credential."""
    from backend.web.core import fleet_claims

    dev = {"key": "other", "host": "other", "instances": []}
    answers = [(200, {"claims": {"sc-1": {"kind": "session"}}})]

    async def get_json(d, path, **kw):
        return answers.pop() if answers else (401, {"error": "unauthorized"})

    fleet_claims.clear_cache()
    monkeypatch.setattr(remote, "get_json", get_json)
    monkeypatch.setattr(fleet_claims, "_claim_peers", lambda: [dev])
    if known_from == "cache":
        assert asyncio.run(fleet_claims.holder("sc-1", fresh=True))
    else:
        answers.clear()
        monkeypatch.setattr(
            fleet_claims, "_claims_from_instances", lambda d: {"sc-1": {"kind": "s"}}
        )
    monkeypatch.setattr(auth, "asked_by_stranger", lambda: True)
    assert asyncio.run(fleet_claims.holder("sc-1", fresh=True))["device"] == "other"
    fleet_claims.clear_cache()


def test_a_quoted_cookie_header_is_removed():
    assert "abc123" not in feedback.scrub('{"Cookie": "mf_auth=abc123"}')


@pytest.mark.parametrize(
    "seed",
    [
        "x-key-",
        "x-",
        "-",
        "key",
        "a.",
        "sk-",
        "MF-AAAA-",
        "password",
        "&key=",
        '\\"',
        "AIza",
    ]
    + ["cookie", "authorization: ", "token ", "eyJa.", "://a:", "a=", "' ", "SG.", "/"],
)
def test_a_long_report_is_cleaned_at_once(seed):
    """Cleaning a report costs in step with its length, never its square:
    four times the characters cost about four times as much, where a pattern
    that rescans to the end from every start costs sixteen. Both lengths are
    timed on this process's CPU clock, the cheapest of three runs each, so a
    slow or busy machine, slower at both, cannot fail the ratio. The long one
    is also a small share of the calibration loop (tests/_timing.py), taken
    before and after, the slower, as test_router_scale does."""
    short, long_ = (seed * 10000)[:10000], (seed * 40000)[:40000]
    feedback.scrub(long_)  # compiled and warm
    calib = calibration_ms(runs=3)
    t1 = cheapest(lambda: feedback.scrub(short))
    t4 = cheapest(lambda: feedback.scrub(long_))
    calib = max(calib, calibration_ms(runs=3))
    # 4 is linear, 16 the square. The slack, a tenth of the loop (about
    # 3 ms), keeps a seed cleaned in well under a millisecond from reading
    # clock noise as growth.
    assert t4 < 8 * t1 + calib / 10000, (t1, t4, calib)
    # About 18 ms at most on a loop of 31 ms; the square was over 2 s.
    assert t4 * 1000 < 10 * calib, (t4, calib)
