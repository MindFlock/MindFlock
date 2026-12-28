"""What the 0.24.1 update pins: which host a tracker's sign-in goes to, how
long an open socket lasts, what each caller is answered, and what a report or
a log keeps to its owner."""

from __future__ import annotations

import http.server
import threading
from types import SimpleNamespace

import pytest

from backend.ticket_ingestion import claude_runner
from backend.ticket_ingestion.providers import shortcut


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
