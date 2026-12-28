"""Holes the review before 1.0 found, each closed and pinned here: a ticket's
text taking the tracker's token, a terminal outliving its sign-in, a computer
lending the devices' key to a stranger, a read-only database written through
another file, and secrets left in a problem report."""

from __future__ import annotations

import asyncio
import http.server
import os
import sqlite3
import stat
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from starlette.websockets import WebSocketDisconnect

from backend.config import settings as config_settings
from backend.ticket_ingestion import claude_runner
from backend.ticket_ingestion.providers import shortcut
from backend.web.core import auth, diagnostics, fleet, remote, unattended
from tests.unit.test_configure_guard import (  # noqa: F401 — fixtures
    TAILNET,
    _client,
    app,
    untrusted,
)


# --------------------------------------------------------------------------- #
# Ticket links
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "url",
    [
        "https://evil.example/shot.png?ref=app.shortcut.com",
        "https://evil.example/app.shortcut.com/b.png",
        "https://app.shortcut.com.evil.example/b.png",
        "https://evilapp.shortcut.com/b.png",
        "https://app.shortcut.com@evil.example/b.png",
        "http://app.shortcut.com/b.png",
        "https://app.shortcut.com:8443/b.png",
    ],
)
def test_only_shortcuts_own_host_gets_its_token(url):
    data = {"description": "see " + url, "comments": [], "files": []}
    for att in shortcut._extract_attachments(data, "TOKEN"):
        assert not att.auth_headers, att.url


@pytest.mark.parametrize("host", ["app.shortcut.com", "media.app.shortcut.com"])
def test_shortcuts_own_files_still_get_the_token(host):
    data = {"description": "see https://%s/api/x/shot.png" % host}
    (att,) = shortcut._extract_attachments(data, "TOKEN")
    assert "TOKEN" in att.auth_headers.values()


@pytest.fixture()
def web(monkeypatch):
    """A tiny web server: ``/go?to=<url>`` redirects, all else answers "x"."""
    seen: list = []

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802
            seen.append(
                (self.headers["Host"], self.path, self.headers.get("Shortcut-Token"))
            )
            if self.path.startswith("/go?to="):
                self.send_response(302)
                self.send_header("Location", self.path[len("/go?to=") :])
            else:
                self.send_response(200)
            self.end_headers()
            if not self.path.startswith("/go"):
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


async def test_a_redirect_takes_the_token_to_no_other_host(tmp_path, web, monkeypatch):
    monkeypatch.setattr(claude_runner, "_on_this_computer", lambda ip: False)
    first, other = "127.0.0.1:%d" % web.port, "localhost:%d" % web.port
    url = "http://%s/go?to=http://%s/a.png" % (first, other)
    assert len(await _download(tmp_path, url, {"Shortcut-Token": "T"})) == 1
    assert [(h, t) for h, _p, t in web.seen] == [(first, "T"), (other, None)]
    # On the host it was given for, a redirect keeps it.
    web.seen.clear()
    url = "http://%s/go?to=/a.png" % first
    assert len(await _download(tmp_path, url, {"Shortcut-Token": "T"})) == 1
    assert [t for _h, _p, t in web.seen] == ["T", "T"]


@pytest.mark.parametrize(
    "host",
    [
        "127.0.0.1",
        "localhost",
        "[::ffff:127.0.0.1]",
        "127。0。0。1",
        "１２７.０.０.１",
        "①②⑦.0.0.1",
    ],
)
async def test_a_link_to_this_computer_is_not_fetched(tmp_path, web, host):
    url = "http://%s:%d/a.png" % (host, web.port)
    assert await _download(tmp_path, url, {}) == []
    assert web.seen == []


async def test_a_link_that_is_no_address_does_not_stop_the_ticket(tmp_path):
    assert await _download(tmp_path, "http://[bad/x.png", {}) == []


async def test_the_step_up_to_https_on_one_host_keeps_the_sign_in():
    asked: list = []

    class Resp:
        def __init__(self, status, headers):
            self.status, self.headers = status, headers

        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

    class Session:
        def get(self, url, headers=None, **_kw):
            asked.append((str(url), headers))
            if url.scheme == "http":
                return Resp(301, {"Location": "https://jira.example/a.png"})
            return Resp(200, {})

    async with claude_runner._get_attachment(
        Session(), "http://jira.example/a.png", {"Authorization": "B"}
    ) as resp:
        assert resp.status == 200
    assert asked[-1] == ("https://jira.example/a.png", {"Authorization": "B"})


@pytest.mark.parametrize(
    "ip,here",
    [
        ("169.254.169.254", True),
        ("::1", True),
        ("0.0.0.0", True),
        ("fe80::1%eth0", True),
        ("93.184.216.34", False),
        # A company's own tracker may live on the private network.
        ("10.0.0.5", False),
    ],
)
def test_which_addresses_are_this_computer(ip, here):
    assert claude_runner._on_this_computer(ip) is here


# --------------------------------------------------------------------------- #
# An open socket after the credential changes
# --------------------------------------------------------------------------- #
@pytest.fixture()
def gated(tmp_path, monkeypatch):
    """The gate alone, on, in front of a socket that echoes."""
    from starlette.testclient import TestClient

    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "s.json"))
    config_settings.invalidate()
    monkeypatch.delenv("MINDFLOCK_AUTH_TOKEN", raising=False)
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "1")
    monkeypatch.setattr(auth, "_SOCKET_RECHECK_S", 0.1)
    got: list = []

    async def echo(scope, receive, send):
        while True:
            msg = await receive()
            if msg["type"] == "websocket.connect":
                await send({"type": "websocket.accept"})
            elif msg["type"] == "websocket.disconnect":
                return
            else:
                got.append(msg["text"])
                await send({"type": "websocket.send", "text": msg["text"]})

    yield SimpleNamespace(client=lambda: TestClient(auth.AuthMiddleware(echo)), got=got)
    config_settings.invalidate()


@pytest.mark.parametrize("how", ["cookie", "bearer", "query"])
@pytest.mark.parametrize("kind", ["own", "fleet"])
def test_a_changed_key_closes_the_open_terminal(gated, monkeypatch, how, kind):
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
        ws.send_text("before")
        assert ws.receive_text() == "before"
        time.sleep(0.3)  # rechecked, still good
        ws.send_text("still")
        assert ws.receive_text() == "still"
        if kind == "own":
            auth.rotate_token()
        else:
            key["now"] = "fleet-key-new-0123456789"
        # Closed though nobody types: an idle shell must not wait for a key.
        with pytest.raises(WebSocketDisconnect) as ended:
            ws.receive_text()
        assert ended.value.code == 4401
    assert gated.got == ["before", "still"]


def test_turning_the_sign_in_on_ends_an_anonymous_terminal(gated, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    with gated.client().websocket_connect("/api/instances/a/terminal") as ws:
        time.sleep(0.3)
        ws.send_text("a")
        assert ws.receive_text() == "a"
        monkeypatch.setenv("MINDFLOCK_AUTH", "1")
        with pytest.raises(WebSocketDisconnect) as ended:
            ws.receive_text()
        assert ended.value.code == 4401


def test_a_check_that_fails_once_is_made_again(gated, monkeypatch):
    from backend.web.core import tailnet_trust

    answers = [True]

    async def _trusted(_scope):
        got = answers[0]
        if got == "error":
            answers[0] = False
            raise RuntimeError("busy")
        return got

    monkeypatch.setattr(tailnet_trust, "request_trusted", _trusted)
    with gated.client().websocket_connect("/api/events") as ws:
        answers[0] = "error"
        with pytest.raises(WebSocketDisconnect):
            ws.receive_text()


def test_a_busy_tailscale_signs_nobody_out(monkeypatch):
    from backend.web.core import tailnet_trust as tt

    tt.clear_cache()
    me = tt.Peer(login="me@example.com", tagged=False, node="pc")
    monkeypatch.setattr(tt, "_whois_uncached", lambda ip: me)
    assert tt.whois("100.64.0.9") == me

    def _busy(ip):
        raise tt.NoAnswer("timeout")

    monkeypatch.setattr(tt, "_whois_uncached", _busy)
    monkeypatch.setattr(tt, "CACHE_TTL", 0)
    assert tt.whois("100.64.0.9") == me
    assert tt.whois("100.64.0.10") is None  # never known: still nobody
    # A real "not theirs" is believed at once.
    monkeypatch.setattr(tt, "_whois_uncached", lambda ip: None)
    assert tt.whois("100.64.0.9") is None
    monkeypatch.setattr(tt, "_whois_uncached", _busy)
    assert tt.whois("100.64.0.9") is None
    tt.clear_cache()


@pytest.mark.parametrize(
    "said,known",
    [(b"peer not found\n", None), (b"failed to connect to tailscaled", "x")],
)
def test_a_stopped_tailscale_is_no_answer(monkeypatch, said, known):
    from backend.web.core import tailnet_trust as tt

    monkeypatch.setattr(tt._tailscale_cli, "tailscale_bin", lambda: "tailscale")
    monkeypatch.setattr(
        tt._tailscale_cli,
        "run",
        lambda *a, **k: SimpleNamespace(returncode=1, stdout=b"", stderr=said),
    )
    if known is None:
        assert tt._whois_uncached("100.64.0.9") is None
    else:
        with pytest.raises(tt.NoAnswer):
            tt._whois_uncached("100.64.0.9")


def test_a_tailscale_account_no_longer_trusted_is_cut(gated, monkeypatch):
    from backend.web.core import tailnet_trust

    trusted = {"now": True}

    async def _trusted(_scope):
        return trusted["now"]

    monkeypatch.setattr(tailnet_trust, "request_trusted", _trusted)
    with gated.client().websocket_connect("/api/events") as ws:
        ws.send_text("a")
        assert ws.receive_text() == "a"
        trusted["now"] = False
        with pytest.raises(WebSocketDisconnect) as ended:
            ws.receive_text()
        assert ended.value.code == 4401


# --------------------------------------------------------------------------- #
# A computer with no sign-in, grouped with ones that ask for it
# --------------------------------------------------------------------------- #
@pytest.fixture()
def grouped(app, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(unattended, "stops_path", lambda: str(tmp_path / "stops.json"))
    monkeypatch.setattr(unattended, "running_rows", lambda *a, **k: [])
    asked: list = []
    dev = {"key": "gated", "name": "gated", "base_url": "http://gated.invalid"}

    async def _get(d, path, *a, **k):
        asked.append(path)
        return 200, {"rows": [{"id": "agent:secret-work"}], "items": []}

    async def _post(d, path, *a, **k):
        asked.append(path)
        return 200, {"parts": {}, "failed": [], "row": {"id": "agent:secret-work"}}

    monkeypatch.setattr(remote, "fleet_devices", lambda *a, **k: [dev])
    monkeypatch.setattr(remote, "connected_devices", lambda *a, **k: [dev])
    monkeypatch.setattr(remote, "is_linked", lambda d: True)
    monkeypatch.setattr(remote, "get_json", _get)
    monkeypatch.setattr(remote, "post_json", _post)
    return SimpleNamespace(app=app, asked=asked)


def test_a_strangers_request_never_carries_the_key_whatever_the_route(
    app, monkeypatch  # noqa: F811
):
    """Where the key is put on, so a route nobody thought of is covered too,
    as is work that goes on after the answer."""
    import asyncio

    seen: list = []
    monkeypatch.setattr(remote, "_fleet_key_for", lambda d: "FLEETKEY")

    async def _probe():
        async def later():
            await asyncio.sleep(0)
            seen.append(remote._headers_for("gated").get("Authorization"))

        seen.append(remote._headers_for("gated").get("Authorization"))
        await asyncio.create_task(later())
        return {"ok": True}

    app.add_api_route("/api/mf-probe", _probe)
    app.router.routes.insert(0, app.router.routes.pop())
    try:
        assert _client(app, TAILNET).get("/api/mf-probe").json() == {"ok": True}
        assert seen == [None, None]
        # The person at this computer, and another of their computers.
        seen.clear()
        me = _client(app, ("127.0.0.1", 5), base_url="http://127.0.0.1:8765")
        assert me.get("/api/mf-probe").status_code == 200
        monkeypatch.setattr(fleet, "key_valid", lambda c: c == "FLEETKEY")
        there = {"Authorization": "Bearer FLEETKEY", remote.REMOTE_HEADER: "1"}
        assert _client(app, TAILNET).get("/api/mf-probe", headers=there).is_success
        assert seen == ["Bearer FLEETKEY"] * 4
    finally:
        app.router.routes.pop(0)


async def test_a_strangers_refresh_leaves_the_owners_lists_alone(monkeypatch):
    monkeypatch.setattr(auth, "asked_by_stranger", lambda: True)
    dev = {"key": "gated", "base_url": "http://x", "instances": [1]}
    await remote._fetch_instances(dev)
    assert dev["instances"] == [1]


async def test_a_routes_hook_is_not_a_strangers_work(
    untrusted, monkeypatch
):  # noqa: F811
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    seen: list = []

    async def inner(scope, receive, send):
        seen.append(auth.asked_by_stranger())

    async def _no(_scope):
        return False

    monkeypatch.setattr(auth, "may_configure", _no)
    gate = auth.AuthMiddleware(inner)
    for path in ("/api/hooks/flyway/" + "ab" * 16, "/api/instances"):
        scope = {"type": "http", "method": "POST", "path": path, "headers": []}
        await gate._serve_open(scope, None, None, [])
    assert seen == [False, True] and not auth.asked_by_stranger()


_ROW = "/api/unattended/running/gated::agent:secret-work/"


def test_a_stranger_gets_nothing_on_the_other_computers(grouped):
    c = _client(grouped.app, TAILNET)
    r = c.get("/api/unattended/running")
    assert r.status_code == 200 and "secret-work" not in r.text
    assert c.post(_ROW + "stop").status_code == 403
    assert c.post(_ROW + "start").status_code == 403
    assert c.post("/api/unattended/running/stop-all").status_code == 200
    c.post("/api/unattended/gated::sched:x/dismiss")
    assert grouped.asked == []


def test_a_signed_in_caller_still_reaches_them(grouped, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_AUTH_TOKEN", "owner-token-xyz")
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    c = _client(
        grouped.app, TAILNET, headers={"Authorization": "Bearer owner-token-xyz"}
    )
    assert "secret-work" in c.get("/api/unattended/running").text
    assert c.post(_ROW + "stop").status_code == 200
    assert len(grouped.asked) == 2


@pytest.mark.parametrize(
    "method,path,body",
    [
        ("PUT", "/api/placement/come-back", {"mode": "never"}),
        ("POST", "/api/dispatch/settings", {"grace_s": 0}),
        # These act on another computer with this one's key.
        ("PUT", "/api/ideas/settings", {"auto": True}),
        ("POST", "/api/instances/alpha/send-to-device", {"device": "gated"}),
        ("POST", "/api/instances/alpha/send-files", {"device": "gated"}),
        ("POST", "/api/instances/alpha/move-to", {"device": "gated"}),
        ("POST", "/api/placement/moves/m1/undo", {}),
        ("POST", "/api/placement/proposals/p1/accept", {}),
    ],
)
def test_a_stranger_may_not_do_this(app, method, path, body):  # noqa: F811
    r = _client(app, TAILNET).request(method, path, json=body)
    assert r.status_code == 403 and r.json()["error"] == auth.CONFIGURE_REFUSED


# --------------------------------------------------------------------------- #
# A read-only SQLite connection
# --------------------------------------------------------------------------- #
def test_a_read_only_sqlite_connection_writes_no_other_file(tmp_path):
    from backend.web.addons.dbclient.adapters import SqliteAdapter

    db, other = tmp_path / "a.db", tmp_path / "b.db"
    for p in (db, other):
        with sqlite3.connect(p) as c:
            c.execute("CREATE TABLE t (x)")
        c.close()
    conn = SqliteAdapter().connect({"file": str(db), "read_only": True})
    try:
        assert conn.execute("SELECT count(*) FROM t").fetchall() == [(0,)]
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


# --------------------------------------------------------------------------- #
# What a problem report says
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "line,secret",
    [
        ('{"password": "%s"}', "hunter2pw"),
        ("{'api_key': '%s'}", "abcd1234efgh5678"),
        ('{"client_secret": "%s"}', "abcdefghijkl"),
        ('{"password": "%s"}', "hun ter2 pw"),
        ('{\\"password\\": \\"%s\\"}', "hunter2"),
        ("code MF-%s", "K7QD-9X2M-PPLE"),
        ("push tk_%s", "abcdefghijklmnopqrstuvwxyz123"),
        ("POST https://ntfy.sh/%s 200", "mindflock-a8f3k2m9x1"),
        ("POST /api/hooks/flyway/%s", "a9f271d0" * 4),
        ("key %s loaded", "6c74e16d" * 8),
    ],
)
def test_a_report_leaves_the_secret_out(line, secret):
    out, n = diagnostics.clean(line % secret)
    assert secret not in out and n >= 1, out


def test_a_report_still_names_the_commit():
    sha = "0daddbbf2" + "a1b2c3d4e5f60718293a4b5c6d7e8f9"
    assert len(sha) == 40 and sha in diagnostics.clean("at commit " + sha)[0]


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_the_log_is_the_owners_alone(tmp_path):
    subprocess.run(
        [
            sys.executable,
            "-c",
            "import os; os.umask(0o022)\n"
            "from backend import log; log.Initialize(False); print(log.logFileName)",
        ],
        check=True,
        env={**os.environ, "TMPDIR": str(tmp_path)},
    )
    (made,) = [p for p in tmp_path.rglob("*.log")]
    assert stat.S_IMODE(made.stat().st_mode) == 0o600


@pytest.mark.skipif(os.name == "nt", reason="POSIX file modes")
def test_an_older_versions_open_log_is_closed_to_others(tmp_path, monkeypatch):
    from backend import log

    name = str(tmp_path / "mf.log")
    for p in (name, name + ".1"):
        with open(p, "w"):
            pass
        os.chmod(p, 0o644)
    monkeypatch.setattr(log, "logFileName", name)
    for attr in (
        "globalLogFile",
        "InfoLog",
        "WarningLog",
        "ErrorLog",
        "_bytes_written",
    ):
        monkeypatch.setattr(log, attr, getattr(log, attr))
    log.Initialize(False)
    log.globalLogFile.close()
    for p in (name, name + ".1"):
        assert stat.S_IMODE(os.stat(p).st_mode) == 0o600


def test_a_one_shot_question_gets_no_tools():
    from backend import providers

    argv = providers.resolve("claude").oneshot_argv("what changed?")
    assert argv[argv.index("--tools") + 1] == ""
    assert argv[-2:] == ["-p", "what changed?"]


@pytest.mark.parametrize("known_from", ["cache", "list"])
def test_a_strangers_refusal_is_not_no_claim(monkeypatch, known_from):
    """A ticket running on another device stays taken when that device refused
    the question because it was asked without the key."""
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
    assert "abc123" not in diagnostics.clean('{"Cookie": "mf_auth=abc123"}')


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
    text = (seed * 20000)[:20000]
    began = time.process_time()
    diagnostics.clean(text)
    assert time.process_time() - began < 2


@pytest.mark.parametrize(
    "text, gone, stays",
    [
        ("my.AccountKey=abcdEFGH12345678", "abcdEFGH", "my.AccountKey="),
        ("OLD_CLIENT_SECRET_2: 'abcdefgh12345678'", "abcdefgh", "OLD_CLIENT_SECRET_2"),
        ("mail " + "a" * 80 + "@mail.example.co.uk now", "example", " now"),
    ],
)
def test_long_names_and_addresses_are_still_cleaned(text, gone, stays):
    out, _ = diagnostics.clean(text)
    assert gone not in out and stays in out
