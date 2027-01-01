"""Sign in another of your computers' accounts from here (core.remote_login).

* Who the far side takes a sign-in from: only a member computer, proven by
  the fleet key as the bearer, over a link that says it is that computer —
  never a cookie or ``?token=``, this computer's own access token, a stranger
  on the roster, a phone's tailnet address, a LAN address or a proxy hop.
* What it runs: only the agent's own sign-in command, for an account it makes
  itself from a name it checks; the window ends with the command.
* How it ends by itself: signed in (typing stops at once), closed, the link
  dropped, never opened, the time limit; one at a time per account.
* The near side: the person here only, the key only to a member on this key,
  the answer only with the proof; an older computer says "Open <name>'s
  settings".
* A real PTY run with a stand-in sign-in command: the login lands in the
  account's folder, the pasted code is written nowhere.

Never a real agent sign-in: the login command is a stand-in shell line.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import shutil
import time

import pytest
from fastapi.testclient import TestClient

from backend.config import settings as S
from backend.providers import auth_profiles as ap
from backend.web import server
from backend.web.core import auth, fleet, phone_gate, provider_login, remote
from backend.web.core import remote_login as rl
from tests import short_tmp

KEY = "fleet-key-0123456789abcdefABCDEF"
OWN_TOKEN = "own-token-0123456789abcdef"
FAR = "mac-mini"
NEAR = "studio-laptop"


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("MINDFLOCK_HOME", str(home / ".mindflock"))
    for var in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "MINDFLOCK_AUTH_PROFILE"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("MINDFLOCK_PROFILE_HOME_FILE", str(tmp_path / "opts.json"))
    monkeypatch.setenv("MINDFLOCK_CLAUDE_JSON", str(home / ".claude.json"))
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    monkeypatch.setattr(
        remote,
        "_SELF",
        {"key": FAR, "host": FAR, "dns": "", "ip": "", "os": "darwin"},
    )
    monkeypatch.setattr(remote, "_DEVICES", {})
    monkeypatch.setattr(fleet, "key_valid", lambda c: bool(c) and c == KEY)
    monkeypatch.setattr(fleet, "is_member", lambda k: k in {FAR, NEAR})
    monkeypatch.setattr(fleet, "fleet_key", lambda: KEY)
    monkeypatch.setattr(auth, "get_token", lambda: OWN_TOKEN)
    monkeypatch.setattr(rl, "_LOGINS", {})
    monkeypatch.setattr(rl, "_FAR", {})
    S.invalidate()
    yield home
    S.invalidate()


def _scope(client=("127.0.0.1", 50123), headers=None, **extra) -> dict:
    hs = [(k.lower().encode(), v.encode()) for k, v in (headers or {}).items()]
    s = {"type": "http", "headers": hs, "client": client, "server": ("127.0.0.1", 9)}
    s.update(extra)
    return s


def _member(key=KEY, who=NEAR) -> dict:
    return {"Authorization": "Bearer " + key, "X-MindFlock-Remote": who}


def _accounts() -> dict:
    return {p.id: p for p in ap.load_profiles()}


# --------------------------------------------------------------------------- #
# Who the far side takes it from
# --------------------------------------------------------------------------- #
def test_a_member_computer_on_this_machine_is_taken():
    assert rl.member_caller(_scope(headers=_member())) == NEAR


def test_only_the_fleet_key_as_the_bearer_counts():
    # this computer's own access token, a wrong key, no key
    assert rl.member_caller(_scope(headers=_member(OWN_TOKEN))) == ""
    assert rl.member_caller(_scope(headers=_member("nope"))) == ""
    assert rl.member_caller(_scope(headers={"X-MindFlock-Remote": NEAR})) == ""
    # the fleet key as a cookie (a phone signed in with the QR holds it so)
    # or as ?token= is not the bearer
    cookie = {"Cookie": "mf_auth=" + KEY, "X-MindFlock-Remote": NEAR}
    assert rl.member_caller(_scope(headers=cookie)) == ""
    q = _scope(headers={"X-MindFlock-Remote": NEAR})
    q["query_string"] = ("token=" + KEY).encode()
    assert rl.member_caller(q) == ""


def test_the_marker_must_name_another_live_member():
    for who in (FAR, "stranger", "", "Studio-Laptop!", "a" * 80):
        assert rl.member_caller(_scope(headers=_member(who=who))) == "", who


def test_a_tailnet_address_must_be_that_computer():
    remote._DEVICES.update(
        {
            NEAR: {"key": NEAR, "ip": "100.64.0.7", "ips": ["100.64.0.7"]},
            "rig": {"key": "rig", "ip": "100.64.0.9", "ips": ["100.64.0.9"]},
        }
    )
    assert rl.member_caller(_scope(("100.64.0.7", 4000), _member())) == NEAR
    # another computer, a phone (never discovered), an unknown node
    assert rl.member_caller(_scope(("100.64.0.9", 4000), _member())) == ""
    assert rl.member_caller(_scope(("100.64.0.42", 4000), _member())) == ""


def test_a_lan_address_or_a_proxy_hop_is_refused():
    assert rl.member_caller(_scope(("192.168.1.5", 4000), _member())) == ""
    hop = dict(_member(), **{"X-Forwarded-For": "100.64.0.7"})
    assert rl.member_caller(_scope(headers=hop)) == ""


def test_the_devices_tunnel_is_taken():
    s = _scope(("devices-tunnel", 0), _member(), mf_tunnel=True)
    assert rl.member_caller(s) == NEAR


def test_a_broken_fleet_store_refuses(monkeypatch):
    def boom(_c):
        raise RuntimeError("store")

    monkeypatch.setattr(fleet, "key_valid", boom)
    assert rl.member_caller(_scope(headers=_member())) == ""


# --------------------------------------------------------------------------- #
# The name and the account, checked and made on the far side
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "raw,ok",
    [
        ("Work", "Work"),
        ("  Work   laptop ", "Work laptop"),
        ("$(rm -rf ~)", "$(rm -rf ~)"),  # a name, never a command
        ("", ""),
        ("---", ""),
        ("bad\x1b[2J", ""),
        ("bad\nname", ""),
        ("right\u202eleft", ""),
        ("x" * 61, ""),
        (42, ""),
    ],
)
def test_clean_label(raw, ok):
    label, why = rl.clean_label(raw)
    assert label == ok
    assert bool(why) == (not ok)


def test_account_ids_are_safe_and_unique():
    assert rl.account_id_for("Work laptop", []) == "work-laptop"
    assert rl.account_id_for("Work", ["work"]) == "work-2"
    assert rl.account_id_for("../../etc", []) == "etc"
    assert rl.account_id_for("$(rm -rf ~)", []) == "rm--rf"
    assert rl.account_id_for("default", []) == "default-2"


@pytest.fixture
def started(monkeypatch):
    """The window is faked: what was asked for is recorded."""
    calls = {"ensure": [], "kill": [], "live": False}

    def ensure(name, profile_id="", then_shell=True):
        calls["ensure"].append((name, profile_id, then_shell))
        return provider_login.login_session_name(name, profile_id), None

    monkeypatch.setattr(provider_login, "ensure_login_session", ensure)

    def kill(session):
        calls["kill"].append(session)
        calls["live"] = False  # the window is gone

    monkeypatch.setattr(provider_login, "kill_session", kill)
    monkeypatch.setattr(
        provider_login, "login_session_live", lambda *a, **k: calls["live"]
    )
    return calls


def _client() -> TestClient:
    return TestClient(
        server.app, base_url="http://127.0.0.1", client=("127.0.0.1", 50123)
    )


def _start_body(label="Work", agent="claude", nonce="ab" * 16) -> dict:
    return {"agent": agent, "label": label, "nonce": nonce}


def test_host_start_refuses_everyone_but_a_member(started):
    c = _client()
    for headers in (
        {},
        {"Authorization": "Bearer " + OWN_TOKEN},  # a plain access token
        {"Authorization": "Bearer " + OWN_TOKEN, "X-MindFlock-Remote": NEAR},
        {"Cookie": "mf_auth=" + KEY, "X-MindFlock-Remote": NEAR},
        _member(who="stranger"),
    ):
        r = c.post(rl.HOST_START, json=_start_body(), headers=headers)
        assert r.status_code == 403, headers
        # this route's own refusal, or the remote-control gate's before it
        # (a relayed request without the fleet key)
        assert r.json()["error"] in (
            rl.NOT_YOURS,
            "remote control is disabled on this computer",
        )
    assert started["ensure"] == [] and _accounts() == {}


def test_host_start_makes_the_account_and_runs_only_its_sign_in(started):
    c = _client()
    nonce = "cd" * 16
    r = c.post(
        rl.HOST_START, json=_start_body("$(rm -rf ~)", nonce=nonce), headers=_member()
    )
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["account"] == "rm--rf" and body["label"] == "$(rm -rf ~)"
    assert body["proof"] == rl.proof(KEY, nonce, FAR, NEAR, body["id"])
    acct = _accounts()["rm--rf"]
    assert (acct.kind, acct.provider, acct.config_dir) == ("account", "claude", "")
    # the agent's own sign-in, in the account made here, with no shell after
    assert started["ensure"] == [("claude", "rm--rf", False)]
    # the line that runs is built from the provider and the stored account:
    # the name sent is nowhere in it, the folder is under this MindFlock home
    line, err = provider_login.login_command_line("claude", "rm--rf")
    assert err is None
    assert "rm -rf" not in line and "$(" not in line
    assert os.path.join(".mindflock", "accounts", "rm--rf") in line
    assert line.endswith("; claude")
    rl._LOGINS[body["id"]].task.cancel()


@pytest.mark.parametrize(
    "body,status",
    [
        (_start_body(agent="aider"), 400),
        # Codex's sign-in calls back to its own computer's localhost
        (_start_body(agent="codex"), 400),
        (_start_body(agent="sh -c id"), 400),
        (_start_body(label="bad\x1bname"), 400),
        (_start_body(label=""), 400),
        (_start_body(nonce="short"), 400),
        ({"agent": "claude", "label": "Work"}, 400),
    ],
)
def test_host_start_checks_what_it_is_sent(started, body, status):
    r = _client().post(rl.HOST_START, json=body, headers=_member())
    assert r.status_code == status
    assert started["ensure"] == [] and _accounts() == {}


def test_a_name_already_there_is_refused(started):
    S.set_auth_profiles(
        [{"id": "work", "label": "Work", "kind": "account", "provider": "claude"}]
    )
    r = _client().post(rl.HOST_START, json=_start_body("work"), headers=_member())
    assert r.status_code == 409
    assert "already an account named Work" in r.json()["error"]
    assert started["ensure"] == []


def test_one_sign_in_at_a_time_per_account(started):
    started["live"] = True  # a window of that account's name is open
    r = _client().post(rl.HOST_START, json=_start_body(), headers=_member())
    assert r.status_code == 409
    assert "already open" in r.json()["error"]
    assert started["ensure"] == [] and _accounts() == {}  # nothing left behind


def test_at_most_max_open_at_once(started, monkeypatch):
    monkeypatch.setattr(rl, "MAX_OPEN", 1)
    c = _client()
    first = c.post(rl.HOST_START, json=_start_body("One"), headers=_member())
    assert first.status_code == 200
    second = c.post(rl.HOST_START, json=_start_body("Two"), headers=_member())
    assert second.status_code == 429
    assert set(_accounts()) == {"one"}
    rl._LOGINS[first.json()["id"]].task.cancel()


def test_state_and_close_belong_to_the_computer_that_started_it(started, monkeypatch):
    monkeypatch.setattr(rl, "_discard", lambda a: "")
    c = _client()
    lid = c.post(rl.HOST_START, json=_start_body(), headers=_member()).json()["id"]
    mine = dict(_member(), **{rl.HEADER: lid})
    assert c.get(rl.HOST_STATE, headers=mine).json()["state"] == "open"
    # another member of the roster can't see or close it
    monkeypatch.setattr(fleet, "is_member", lambda k: k in {FAR, NEAR, "rig"})
    theirs = dict(_member(who="rig"), **{rl.HEADER: lid})
    assert c.get(rl.HOST_STATE, headers=theirs).status_code == 404
    assert c.post(rl.HOST_CLOSE, headers=theirs).status_code == 404
    # without the key nobody gets that far
    assert c.get(rl.HOST_STATE, headers={rl.HEADER: lid}).status_code == 403
    out = c.post(rl.HOST_CLOSE, headers=mine).json()
    assert (out["state"], out["reason"]) == ("ended", "closed")
    assert started["kill"] == [provider_login.login_session_name("claude", "work")]


def test_the_terminal_refuses_a_stranger_before_the_handshake(started):
    c = _client()
    lid = c.post(rl.HOST_START, json=_start_body(), headers=_member()).json()["id"]
    from starlette.websockets import WebSocketDisconnect

    for headers in (
        {rl.HEADER: lid},
        {
            rl.HEADER: lid,
            "Authorization": "Bearer " + OWN_TOKEN,
            "X-MindFlock-Remote": NEAR,
        },
        dict(_member(), **{rl.HEADER: "0" * 32}),
    ):
        with pytest.raises(WebSocketDisconnect):
            with c.websocket_connect(rl.HOST_TERMINAL, headers=headers) as ws:
                ws.receive_bytes()
    rl._LOGINS[lid].task.cancel()


# --------------------------------------------------------------------------- #
# It ends by itself
# --------------------------------------------------------------------------- #
def _run_watch(monkeypatch, started, sign_in=None, until=3.0, **knobs):
    """Start one sign-in in a fresh loop and let its watch run."""
    monkeypatch.setattr(rl, "POLL", 0.02)
    monkeypatch.setattr(rl, "SIGNED_IN_GRACE", 0.01)
    for k, v in knobs.items():
        monkeypatch.setattr(rl, k, v)
    if sign_in is not None:
        monkeypatch.setattr(rl, "_sign_in_state", sign_in)
    started["live"] = False

    async def go():
        out, status = await rl.host_start(NEAR, _start_body())
        assert status == 200, out
        rec = rl._LOGINS[out["id"]]
        started["live"] = True  # the window is up now
        rec.attached = knobs.pop("_attached", True)
        t0 = time.time()
        while rec.state not in ("signed_in", "ended") and time.time() - t0 < until:
            await asyncio.sleep(0.02)
        return rec

    return asyncio.run(go())


def test_it_ends_after_the_time_limit_and_leaves_nothing(monkeypatch, started):
    rec = _run_watch(monkeypatch, started, TTL=0.2)
    assert (rec.state, rec.reason) == ("ended", "time")
    assert rec.input_closed
    assert started["kill"] == [rec.session]
    assert _accounts() == {}  # the account it made is gone again


def test_it_ends_when_nobody_opens_the_terminal(monkeypatch, started):
    monkeypatch.setattr(rl, "ATTACH_GRACE", 0.1)

    async def go():
        monkeypatch.setattr(rl, "POLL", 0.02)
        out, _ = await rl.host_start(NEAR, _start_body())
        rec = rl._LOGINS[out["id"]]
        started["live"] = True
        for _ in range(100):
            if rec.state == "ended":
                break
            await asyncio.sleep(0.02)
        return rec

    rec = asyncio.run(go())
    assert (rec.state, rec.reason) == ("ended", "never_opened")
    assert _accounts() == {}


def test_signed_in_keeps_the_account_and_stops_typing(monkeypatch, started):
    rec = _run_watch(monkeypatch, started, sign_in=lambda a: (True, True, []))
    assert (rec.state, rec.reason) == ("signed_in", "signed_in")
    assert rec.input_closed
    assert started["kill"] == [rec.session]  # the window closes by itself
    assert "work" in _accounts()


def test_a_second_login_of_one_account_is_removed(monkeypatch, started):
    monkeypatch.setattr(rl, "_discard", lambda a: "")
    rec = _run_watch(monkeypatch, started, sign_in=lambda a: (True, True, ["Personal"]))
    assert (rec.state, rec.reason, rec.same) == ("ended", "same_account", ["Personal"])


def test_it_ends_when_the_sign_in_command_ends(monkeypatch, started):
    async def go():
        monkeypatch.setattr(rl, "POLL", 0.02)
        out, _ = await rl.host_start(NEAR, _start_body())
        rec = rl._LOGINS[out["id"]]
        rec.attached = True
        started["live"] = False  # the window went away by itself
        for _ in range(100):
            if rec.state == "ended":
                break
            await asyncio.sleep(0.02)
        return rec

    rec = asyncio.run(go())
    assert (rec.state, rec.reason) == ("ended", "finished")
    assert _accounts() == {}


def test_closed_just_as_it_signed_in_counts_as_signed_in(monkeypatch, started):
    monkeypatch.setattr(rl, "_sign_in_state", lambda a: (True, True, []))

    async def go():
        out, _ = await rl.host_start(NEAR, _start_body())
        rec = rl._LOGINS[out["id"]]
        rec.task.cancel()
        await rl.end(rec, "link")
        return rec

    rec = asyncio.run(go())
    assert rec.state == "signed_in" and "work" in _accounts()


def test_typing_stops_once_the_sign_in_is_over():
    class Sock:
        def __init__(self, msgs):
            self.msgs = list(msgs)

        async def receive(self):
            return self.msgs.pop(0)

    rec = rl.Login("x", "claude", "work", "Work", NEAR, "s", 0, 0)
    sock = Sock(
        [
            {"type": "websocket.receive", "text": "typed"},
            {"type": "websocket.receive", "bytes": b"\x03"},
            {
                "type": "websocket.receive",
                "text": '{"type": "resize", "rows": 9, "cols": 9}',
            },
            {"type": "websocket.disconnect"},
        ]
    )
    gated = rl._GatedSocket(sock, rec)

    async def read_all():
        rec.input_closed = True
        out = []
        while True:
            m = await gated.receive()
            out.append(m)
            if m["type"] == "websocket.disconnect":
                return out

    got = asyncio.run(read_all())
    assert [m.get("text") or m["type"] for m in got] == [
        '{"type": "resize", "rows": 9, "cols": 9}',
        "websocket.disconnect",
    ]


# --------------------------------------------------------------------------- #
# A real run: a PTY, a stand-in sign-in command, the code written nowhere
# --------------------------------------------------------------------------- #
SECRET = "PASTED-CODE-7f3e9a"
STAND_IN = (
    "printf 'Paste the code: '; read -r code; "
    'printf \'{"oauthAccount":{"emailAddress":"work@example.com",'
    '"accountUuid":"u-work"}}\' > "$CLAUDE_CONFIG_DIR/.claude.json"; '
    "echo; echo 'Login successful'; sleep 30"
)


def test_a_real_pty_sign_in_lands_there_and_the_code_is_written_nowhere(
    monkeypatch, tmp_path, caplog
):
    from backend.session import mux

    monkeypatch.setattr(mux, "available", lambda: False)  # a plain PTY
    monkeypatch.setattr(
        provider_login,
        "_login_command_for",
        lambda name: STAND_IN if name == "claude" else None,
    )
    monkeypatch.setattr(rl, "POLL", 0.1)
    monkeypatch.setattr(rl, "SIGNED_IN_GRACE", 0.2)
    caplog.set_level(logging.DEBUG)
    seen = b""
    with _client() as c:
        r = c.post(rl.HOST_START, json=_start_body(), headers=_member())
        assert r.status_code == 200, r.text
        lid = r.json()["id"]
        headers = dict(_member(), **{rl.HEADER: lid})
        with c.websocket_connect(rl.HOST_TERMINAL, headers=headers) as ws:
            while b"Paste the code" not in seen:
                seen += ws.receive_bytes()
            ws.send_bytes((SECRET + "\r").encode())
            t0 = time.time()
            while time.time() - t0 < 10:
                m = ws.receive()
                if m["type"] == "websocket.close":
                    break
                seen += m.get("bytes") or b""
        state = c.get(rl.HOST_STATE, headers=headers).json()
    assert (state["state"], state["reason"]) == ("signed_in", "signed_in")
    acct = _accounts()["work"]
    folder = ap.account_dir(acct)
    assert os.path.isfile(os.path.join(folder, ".claude.json"))
    assert b"Login successful" in seen
    # typing is off and the window is gone
    rec = rl._LOGINS[lid]
    assert rec.input_closed and rec.ws is None
    # the code went into the terminal and nowhere else: no log line, no file
    assert SECRET not in caplog.text
    for root, _dirs, files in os.walk(tmp_path):
        for f in files:
            p = os.path.join(root, f)
            try:
                with open(p, "rb") as fh:
                    assert SECRET.encode() not in fh.read(), p
            except OSError:
                pass


@pytest.mark.skipif(
    os.name == "nt" or not shutil.which("tmux"), reason="needs a real tmux"
)
@pytest.mark.parametrize("locked", [True, False])
def test_tmux_keys_open_no_shell_beside_the_sign_in(monkeypatch, locked):
    """The window runs one command. tmux's own keys (Ctrl+B then c), its
    prompt (Ctrl+B then :) and a key the person's tmux.conf binds reach that
    command, not tmux: no second window or pane. The unlocked half proves the
    keys do open one when nothing stops them."""
    import pty
    import subprocess
    import tempfile

    monkeypatch.delenv("TMUX", raising=False)
    # A short folder: a tmux socket path has a length limit.
    with tempfile.TemporaryDirectory(prefix="mfrl-", dir=short_tmp.root()) as tmp:
        monkeypatch.setenv("TMUX_TMPDIR", tmp)
        if not locked:
            monkeypatch.setattr(provider_login, "_lock_window", lambda s: True)
        name = "mindflock_login_claude_lock"
        run = ["tmux", "-f", "/dev/null"]
        try:
            assert (
                provider_login.ensure_command_session(name, "cat", then_shell=False)
                is None
            )
            # Never handed out twice: one open window has one caller.
            assert provider_login.ensure_command_session(name, "cat", then_shell=False)
            subprocess.run(["tmux", "bind-key", "-n", "C-t", "new-window"], check=True)
            pid, fd = pty.fork()
            if pid == 0:  # pragma: no cover - the attached client
                os.environ["TERM"] = "xterm-256color"
                os.execvp("tmux", ["tmux", "attach-session", "-t", "=" + name])
            try:
                time.sleep(1.0)
                for keys in (b"\x02c", b"\x02:split-window\r", b"\x14"):
                    os.write(fd, keys)
                    time.sleep(0.4)
                panes = subprocess.run(
                    ["tmux", "list-panes", "-s", "-t", "=" + name],
                    capture_output=True,
                    text=True,
                ).stdout.splitlines()
            finally:
                os.close(fd)
                os.waitpid(pid, 0)
            assert (len(panes) == 1) is locked, panes
        finally:
            subprocess.run(run + ["kill-server"], capture_output=True)


def test_a_window_that_cannot_be_closed_off_is_not_opened(monkeypatch):
    killed = []
    monkeypatch.setattr(provider_login, "_have_tmux", lambda: True)
    monkeypatch.setattr(provider_login, "_lock_window", lambda s: False)
    monkeypatch.setattr(provider_login, "kill_session", killed.append)

    class Done:
        stderr = b""

        def __init__(self, rc):
            self.returncode = rc

    monkeypatch.setattr(
        provider_login.mux,
        "run",
        lambda argv, **kw: Done(1 if argv[1] == "has-session" else 0),
    )
    err = provider_login.ensure_command_session("s1", "cat", then_shell=False)
    assert err and killed == ["s1"]


# --------------------------------------------------------------------------- #
# The near side
# --------------------------------------------------------------------------- #
@pytest.fixture
def near(monkeypatch):
    monkeypatch.setattr(
        remote,
        "_SELF",
        {"key": NEAR, "host": NEAR, "dns": "", "ip": "", "os": "darwin"},
    )
    dev = {
        "key": FAR,
        "host": FAR,
        "base_url": "http://127.0.0.1:1",
        "reachable": True,
        "remote_login": 1,
    }
    state = {"devs": [dev], "key": KEY, "posts": []}
    monkeypatch.setattr(
        remote, "fleet_devices", lambda: [dict(d) for d in state["devs"]]
    )
    monkeypatch.setattr(
        remote, "fleet_key_for", lambda d: state["key"] if d == FAR else ""
    )

    async def post_json(dev, path, body, timeout=10.0, *, auth=True, bearer=None):
        state["posts"].append((dev["key"], path, dict(body), bearer))
        return state["answer"](body)

    monkeypatch.setattr(remote, "post_json", post_json)
    return state


def _good_answer(body):
    lid = "e" * 32
    return 200, {
        "id": lid,
        "account": "work",
        "label": body["label"],
        "proof": rl.proof(KEY, body["nonce"], FAR, NEAR, lid),
    }


def test_near_opens_it_with_the_key_and_believes_only_the_proof(near):
    near["answer"] = _good_answer
    r = _client().post(
        "/api/remote-login", json={"device": FAR, "agent": "claude", "label": "Work"}
    )
    assert r.status_code == 200, r.text
    out = r.json()
    assert (out["name"], out["label"], out["state"]) == (FAR, "Work", "open")
    [(dev, path, body, bearer)] = near["posts"]
    assert (dev, path, bearer) == (FAR, rl.HOST_START, KEY)
    assert set(body) == {"agent", "label", "nonce"}
    # the far side's id stays here, never sent to the browser
    assert "e" * 32 not in r.text


def test_near_refuses_an_answer_without_the_proof(near):
    near["answer"] = lambda b: (
        200,
        {"id": "e" * 32, "proof": "0" * 64, "label": "Work"},
    )
    r = _client().post(
        "/api/remote-login", json={"device": FAR, "agent": "claude", "label": "Work"}
    )
    assert r.status_code == 502
    assert "couldn't prove it is one of your computers" in r.json()["error"]
    assert rl._FAR == {}


def test_near_only_to_a_member_on_this_key(near):
    near["answer"] = _good_answer
    near["key"] = ""  # another key epoch, or no longer on the roster
    r = _client().post(
        "/api/remote-login", json={"device": FAR, "agent": "claude", "label": "Work"}
    )
    assert r.status_code == 404 and near["posts"] == []
    near["key"], near["devs"] = KEY, []  # not reachable as a member
    r = _client().post(
        "/api/remote-login", json={"device": FAR, "agent": "claude", "label": "Work"}
    )
    assert r.status_code == 404 and near["posts"] == []


def test_an_older_computer_says_open_its_settings(near):
    near["devs"][0]["remote_login"] = 0
    r = _client().post(
        "/api/remote-login", json={"device": FAR, "agent": "claude", "label": "Work"}
    )
    assert r.status_code == 409
    assert r.json() == {
        "error": "Open mac-mini's settings to add an account there.",
        "older": True,
    }
    assert near["posts"] == []


def test_near_is_for_the_person_here_only(near, monkeypatch):
    near["answer"] = _good_answer
    body = {"device": FAR, "agent": "claude", "label": "Work"}
    # relayed by another MindFlock
    r = _client().post(
        "/api/remote-login", json=body, headers={"X-MindFlock-Remote": "rig"}
    )
    assert r.status_code == 403
    # from elsewhere on the tailnet with no credential (gate off)
    far_away = TestClient(
        server.app, base_url="http://127.0.0.1", client=("100.64.0.5", 1)
    )
    assert far_away.post("/api/remote-login", json=body).status_code == 403
    # a paired phone
    monkeypatch.setattr(phone_gate, "is_phone", lambda scope: True)
    assert _client().post("/api/remote-login", json=body).status_code == 403
    assert near["posts"] == []


def test_near_outcome_words():
    f = rl.Far(
        "r",
        FAR,
        "Work",
        "work",
        "claude",
        "e" * 32,
        0,
        0,
        state="signed_in",
        reason="signed_in",
    )
    assert (
        rl.outcome_text(f, "mac-mini")
        == "Signed in. mac-mini's accounts list shows Work."
    )
    f.state, f.reason = "ended", "link"
    assert rl.outcome_text(f, "mac-mini") == (
        "The link to mac-mini dropped, so the sign-in ended. Nothing was added on mac-mini."
    )
    f.reason, f.same = "same_account", ["Personal"]
    assert "same account as Personal on mac-mini" in rl.outcome_text(f, "mac-mini")


# --------------------------------------------------------------------------- #
# The hello, the computers list, the window with no shell after it
# --------------------------------------------------------------------------- #
def test_the_hello_says_it_takes_a_sign_in():
    assert remote.hello_json()["remote_login"] == rl.PROTO


def test_discovery_records_it_and_the_list_offers_it_to_members_only(monkeypatch):
    dev = remote._device_state(FAR)
    remote._apply_probe(
        dev,
        ("http://127.0.0.1:1", {"app": "mindflock", "remote_login": 1}),
        time.time(),
    )
    assert dev["remote_login"] == 1
    monkeypatch.setattr(remote, "_fleet_key_for", lambda d: KEY)
    row = next(d for d in remote.devices_json()["devices"] if d["device"] == FAR)
    assert row["remote_login"] is True
    monkeypatch.setattr(remote, "_fleet_key_for", lambda d: "")
    row = next(d for d in remote.devices_json()["devices"] if d["device"] == FAR)
    assert row["remote_login"] is False
    old = remote._device_state("old-box")
    remote._apply_probe(old, ("http://127.0.0.1:2", {"app": "mindflock"}), time.time())
    assert old["remote_login"] == 0


def test_a_window_with_no_shell_after_its_command(monkeypatch):
    from backend.session import mux

    ran = []

    class CP:
        def __init__(self, rc):
            self.returncode, self.stderr, self.stdout = rc, b"", b""

    def run(argv, **kw):
        ran.append(argv)
        return CP(1 if argv[1] == "has-session" else 0)

    monkeypatch.setattr(mux, "available", lambda: True)
    monkeypatch.setattr(mux, "run", run)
    assert (
        provider_login.ensure_command_session("s", "the-command", then_shell=False)
        is None
    )
    new = next(a for a in ran if a[1] == "new-session")
    assert new[-1] == "the-command"
    ran.clear()
    provider_login.ensure_command_session("s", "the-command")
    new = next(a for a in ran if a[1] == "new-session")
    assert "exec ${SHELL:-/bin/sh}" in new[-1]  # the local window keeps its shell
