"""What the 0.24.1 update pins: which host a tracker's sign-in goes to, how
long an open socket lasts, what each caller is answered, and what a report or
a log keeps to its owner."""

from __future__ import annotations

import http.server
import threading
import time
from types import SimpleNamespace

import pytest
from starlette.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from backend.config import settings as config_settings
from backend.ticket_ingestion import claude_runner
from backend.ticket_ingestion.providers import shortcut
from backend.web.core import auth, fleet, mobile_access, tailnet_trust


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
def web():
    """A tiny web server: ``/go?to=<url>`` redirects, all else answers "x"."""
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
    monkeypatch.setattr(
        mobile_access, "phone_credential_valid", lambda c: phone["in"] and c == "P"
    )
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
