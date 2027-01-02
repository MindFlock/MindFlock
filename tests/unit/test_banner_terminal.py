"""The startup banner carries the access token and the sign-in QR only on a
person's terminal. Anywhere else stdout goes (the login service's journal,
the desktop app's server log, a pipe, a file) it says where to get them."""

from __future__ import annotations

import ast
import io
import os
import subprocess
import sys
from pathlib import Path

import pytest

from backend.web import server
from backend.web.core import mobile_access

ROOT = Path(__file__).resolve().parents[2]
TOKEN = "tok-for-banner-test-5d1"


class _Stream(io.StringIO):
    def __init__(self, tty: bool):
        super().__init__()
        self._tty = tty

    def isatty(self) -> bool:
        return self._tty


class _Broken(io.StringIO):
    def isatty(self) -> bool:
        raise ValueError("I/O operation on closed file")


@pytest.fixture
def tailnet(monkeypatch):
    """Tailscale mode with the gate on: the banner that names a token."""
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH_TOKEN", TOKEN)
    monkeypatch.setattr(mobile_access._shared_link, "advertised_url", lambda: None)
    monkeypatch.setattr(server, "_tailscale_info", lambda: ("box.tail.net", ""))
    monkeypatch.setattr(server, "_tailscale_serves_port", lambda port: False)
    monkeypatch.setattr(server, "_qr_lines", lambda data: "QR-ART<%s>" % data)
    monkeypatch.setattr(server, "_under_login_service", lambda: False)
    monkeypatch.setattr(mobile_access, "pairing_live", lambda: False)


def _banner_on(monkeypatch, tty: bool) -> str:
    monkeypatch.setattr(sys, "stdout", _Stream(tty))
    return mobile_access.console_banner()


def test_a_terminal_gets_the_token_and_the_qr(monkeypatch, tailnet):
    out = _banner_on(monkeypatch, tty=True)
    assert "Access token (enter it on the sign-in page): %s" % TOKEN in out
    assert "QR-ART<" in out and "token=%s" % TOKEN in out
    assert mobile_access.TOKEN_ELSEWHERE not in out


def test_anything_else_gets_neither_and_says_where_they_are(monkeypatch, tailnet):
    out = _banner_on(monkeypatch, tty=False)
    assert TOKEN not in out
    assert "QR-ART" not in out  # the QR encodes ?token=…
    assert "`mindflock token`" in out and "Settings → Security" in out
    assert "Settings → Your phone" in out
    # The address a phone opens is still there.
    assert "Tailscale:  http://box.tail.net:" in out


def test_the_login_service_gets_neither_even_on_a_terminal(monkeypatch, tailnet):
    monkeypatch.setattr(server, "_under_login_service", lambda: True)
    out = _banner_on(monkeypatch, tty=True)
    assert TOKEN not in out and "QR-ART" not in out


def test_no_ticket_is_made_for_a_banner_nobody_sees(monkeypatch, tailnet):
    """With phone pairing on, the terminal QR carries a one-time ticket;
    the copy without a terminal makes none."""
    monkeypatch.setattr(mobile_access, "pairing_live", lambda: True)
    monkeypatch.setattr(
        mobile_access, "mint_ticket", lambda: pytest.fail("ticket made")
    )
    out = _banner_on(monkeypatch, tty=False)
    assert TOKEN not in out and "QR-ART" not in out
    monkeypatch.setattr(
        mobile_access, "mint_ticket", lambda: {"ticket": "tk-1", "expires_at": 0}
    )
    out = _banner_on(monkeypatch, tty=True)
    assert "QR-ART<" in out and "tk-1" in out


def test_with_the_gate_off_nothing_is_said_about_a_token(monkeypatch, tailnet):
    monkeypatch.delenv("MINDFLOCK_AUTH_TOKEN", raising=False)
    monkeypatch.setattr(mobile_access, "_signin_tokens", lambda shared: [])
    out = _banner_on(monkeypatch, tty=False)
    assert "Access token" not in out and "Sign-in QR" not in out


def test_the_log_file_copy_is_the_same_as_the_no_terminal_copy(monkeypatch, tailnet):
    assert _banner_on(monkeypatch, tty=False) == server._mobile_banner(for_log=True)


@pytest.mark.parametrize(
    "stream, want",
    [(_Stream(True), True), (_Stream(False), False), (_Broken(), False)],
)
def test_what_counts_as_a_terminal(stream, want):
    assert mobile_access.console_is_terminal(stream) is want


def test_a_closed_stdout_is_not_a_terminal(monkeypatch):
    monkeypatch.setattr(sys, "stdout", None)
    assert mobile_access.console_is_terminal() is False


def _asks_from_a_real_process(tmp_path, stdout) -> str:
    """What console_is_terminal says in a fresh process whose stdout is
    ``stdout`` (a pipe, a file, or a pty's other end)."""
    answer = tmp_path / "answer.txt"
    code = (
        "import sys\n"
        "from backend.web.core import mobile_access as m\n"
        "open(sys.argv[1], 'w').write(str(m.console_is_terminal()))\n"
    )
    subprocess.run(
        [sys.executable, "-c", code, str(answer)],
        cwd=str(ROOT),
        stdin=subprocess.DEVNULL,
        stdout=stdout,
        stderr=subprocess.DEVNULL,
        timeout=120,
        check=True,
    )
    return answer.read_text()


def test_a_real_pipe_and_a_real_file_are_not_terminals(tmp_path):
    assert _asks_from_a_real_process(tmp_path, subprocess.PIPE) == "False"
    with open(tmp_path / "server.log", "wb") as fh:  # as the desktop app does
        assert _asks_from_a_real_process(tmp_path, fh) == "False"


@pytest.mark.skipif(not hasattr(os, "openpty"), reason="no pty here")
def test_a_real_terminal_is_one(tmp_path):
    main, other = os.openpty()
    try:
        assert _asks_from_a_real_process(tmp_path, other) == "True"
    finally:
        os.close(other)
        os.close(main)


def test_the_server_prints_the_console_banner():
    """The startup step prints what console_banner returns: it never calls
    _mobile_banner for stdout with its own choice."""
    tree = ast.parse((ROOT / "backend/web/server.py").read_text())
    calls = [
        n
        for n in ast.walk(tree)
        if isinstance(n, ast.Call)
        and isinstance(n.func, ast.Attribute)
        and n.func.attr == "to_thread"
        and n.args
    ]
    firsts = [ast.unparse(c.args[0]) for c in calls]
    assert "_mobile_access.console_banner" in firsts
    assert "_mobile_banner" not in firsts  # the old direct call is gone
    # The log file's copy is still the one without a token.
    src = (ROOT / "backend/web/server.py").read_text()
    assert "_mobile_banner(for_log=True)" in src
