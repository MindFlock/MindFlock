"""Add a device over SSH (backend.web.core.ssh_device + routes/ssh_device.py).

No network and no real ssh: a fake ``ssh`` executable on PATH records every
argv and the script fed on stdin, plays canned outputs per step
(``# mindflock-ssh: <step>`` is the first line of every script), and for
``-N -L`` is a real TCP forward from the local port to a fake MindFlock on
loopback. The store, the forward logs and the pasted-token store
(``remote_devices.json``) all live in ``tmp_path``; ``~/.ssh`` is never read
(the fake ssh never looks at it, and HOME is redirected).
"""

from __future__ import annotations

import asyncio
import json
import os
import socket
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from backend.web.core import remote
from backend.web.core import ssh_device as sd

TOKEN = "tok-Abc123_secret-value"

FAKE_SSH = r"""#!%(python)s
import json, os, re, socket, sys, threading
log = os.environ["FAKE_SSH_LOG"]
args = sys.argv[1:]
with open(log, "a") as f:
    f.write(json.dumps(args) + "\n")
cfg = json.load(open(os.environ["FAKE_SSH_CONFIG"]))
if "-N" in args:
    fwd = cfg.get("forward", {})
    if fwd.get("rc"):
        sys.stderr.write(fwd.get("err", ""))
        sys.exit(fwd["rc"])
    spec = args[args.index("-L") + 1]
    _, lport, _rhost, rport = spec.split(":")
    rport = int(fwd.get("remote_port") or rport)
    srv = socket.socket()
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", int(lport)))
    srv.listen(16)
    def pipe(a, b):
        try:
            while True:
                d = a.recv(65536)
                if not d:
                    break
                b.sendall(d)
        except OSError:
            pass
        finally:
            for s in (a, b):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
    while True:
        c, _ = srv.accept()
        try:
            u = socket.create_connection(("127.0.0.1", rport))
        except OSError:
            c.close()
            continue
        threading.Thread(target=pipe, args=(c, u), daemon=True).start()
        threading.Thread(target=pipe, args=(u, c), daemon=True).start()
script = sys.stdin.read()
m = re.search(r"# mindflock-ssh: (\w+)", script)
step = m.group(1) if m else "?"
with open(log + ".scripts", "a") as f:
    f.write(json.dumps({"step": step, "script": script}) + "\n")
c = cfg.get(step, {})
sys.stdout.write(c.get("out", "").replace("@HELLO@", cfg.get("hello", "")))
sys.stderr.write(c.get("err", ""))
sys.exit(c.get("rc", 0))
"""


class FakeMindFlock:
    """A MindFlock that answers hello and, with the right bearer, /api/instances."""

    def __init__(self, remote_control: bool = True):
        self.remote_control = remote_control
        self.seen_auth: list = []
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):  # quiet
                pass

            def _send(self, code, body):
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                if self.path == "/api/remote/hello":
                    return self._send(200, outer.hello())
                if self.path == "/api/instances":
                    auth = self.headers.get("Authorization") or ""
                    outer.seen_auth.append(auth)
                    if not outer.remote_control:
                        return self._send(403, {"error": "remote control is disabled"})
                    if auth != "Bearer " + TOKEN:
                        return self._send(401, {"error": "no"})
                    return self._send(200, [{"title": "fix-auth"}])
                return self._send(404, {})

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.port = self.srv.server_address[1]
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def hello(self):
        return {
            "app": "mindflock",
            "version": "9.9.9",
            "device": "box",
            "host": "Box",
            "remote_control": self.remote_control,
            "auth": True,
        }

    def close(self):
        self.srv.shutdown()
        self.srv.server_close()


@pytest.fixture
def fake(tmp_path, monkeypatch):
    """Fake ssh on PATH, the store + token store in tmp_path, clean globals."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    ssh = bindir / "ssh"
    ssh.write_text(FAKE_SSH % {"python": sys.executable})
    ssh.chmod(0o755)
    cfg_path = tmp_path / "fake-ssh.json"
    log_path = tmp_path / "fake-ssh.log"
    monkeypatch.setenv("PATH", str(bindir) + os.pathsep + os.environ.get("PATH", ""))
    monkeypatch.setenv("FAKE_SSH_CONFIG", str(cfg_path))
    monkeypatch.setenv("FAKE_SSH_LOG", str(log_path))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv(
        "MINDFLOCK_SSH_DEVICES_FILE", str(tmp_path / "mf" / "ssh_devices.json")
    )
    monkeypatch.setattr(
        remote, "_tokens_path", lambda: str(tmp_path / "mf" / "remote_devices.json")
    )
    monkeypatch.setattr(remote, "_TOKENS", None)
    monkeypatch.setattr(remote, "_DEVICES", {})
    monkeypatch.setattr(remote, "_PROBES", {})
    monkeypatch.setattr(sd, "_FORWARD_WAIT_S", 8.0)

    class F:
        path = cfg_path
        log = log_path
        cfg: dict = {}

        def set(self, **kw):
            self.cfg.update(kw)
            cfg_path.write_text(json.dumps(self.cfg))

        def argvs(self):
            if not log_path.exists():
                return []
            return [json.loads(x) for x in log_path.read_text().splitlines() if x]

        def scripts(self):
            p = str(log_path) + ".scripts"
            if not os.path.exists(p):
                return []
            return [json.loads(x) for x in open(p).read().splitlines() if x]

    f = F()
    f.set()
    yield f
    for dev_id in list(sd._FORWARDS):
        sd._FORWARDS[dev_id].kill()
    sd._FORWARDS.clear()
    for t in list(sd._TASKS.values()):
        t.cancel()
    sd._TASKS.clear()
    t = sd._LOOP.get("task")
    if t is not None:
        t.cancel()
    sd._LOOP["task"] = None


def _probe_out(mindflock=True, running=True, os_name="Linux", hello_json=None):
    lines = [
        "os=%s" % os_name,
        "arch=x86_64",
        "python=3.12.3",
        "tmux=tmux 3.4",
        "git=git version 2.43.0",
        "curl=yes",
        "systemd_user=yes",
    ]
    if mindflock:
        lines.append("mindflock=mindflock 9.9.9")
    if running:
        lines.append("hello=" + (hello_json or "@HELLO@"))
    lines.append("done=1")
    return "\n".join(lines) + "\n"


async def _settle():
    """Wait for the step task of every device to finish."""
    for _ in range(400):
        if not any(not t.done() for t in sd._TASKS.values()):
            return
        await asyncio.sleep(0.05)
    raise AssertionError("a step never finished")


def _free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


# --------------------------------------------------------------------------- #
# The target and the argv: nothing the person typed reaches a shell
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "good",
    [
        "box",
        "me@box",
        "me@box.example.com",
        "me@10.0.0.7",
        "me@fe80::1",
        "my_alias",
        "  me@box\t",
    ],
)
def test_parse_target_accepts(good):
    assert sd.parse_target(good) == good.strip()


@pytest.mark.parametrize(
    "bad",
    [
        "",
        "-oProxyCommand=sh -c id",
        "-p",
        "me@-oProxyCommand=id",
        "me@box -oProxyCommand=id",
        "me@box;id",
        "me@box|id",
        "$(id)@box",
        "`id`@box",
        "me@box\nid",
        "me@box\x00",
        "me@bo\x1bx",
        "me@box/..",
        "me@'box'",
        "a@b@c",
        "me@",
        "@box",
        None,
        42,
    ],
)
def test_parse_target_refuses_injection(bad):
    with pytest.raises(sd.TargetError):
        sd.parse_target(bad)


@pytest.mark.parametrize("bad", ["0", "70000", "abc", "-1", True, "22;id"])
def test_parse_port_refuses(bad):
    with pytest.raises(sd.TargetError):
        sd.parse_port(bad, None, "the SSH port")


def test_oneshot_argv_is_batch_and_ends_options_before_the_target():
    argv = sd.remote_argv("me@box", 2222, ssh="ssh")
    assert argv[:1] == ["ssh"]
    assert "BatchMode=yes" in argv
    assert argv[argv.index("--") + 1] == "me@box"
    assert argv[-2:] == ["sh", "-s"]
    assert argv[argv.index("-p") + 1] == "2222"
    with pytest.raises(sd.TargetError):
        sd.remote_argv("-oProxyCommand=id", ssh="ssh")


def test_forward_argv_loopback_both_ends_own_connection():
    argv = sd.forward_argv("me@box", 40001, 8765, ssh="ssh")
    assert argv[argv.index("-L") + 1] == "127.0.0.1:40001:127.0.0.1:8765"
    for opt in (
        "BatchMode=yes",
        "ExitOnForwardFailure=yes",
        "ControlPath=none",
        "ControlMaster=no",
    ):
        assert opt in argv
    assert argv[-2:] == ["--", "me@box"]


def test_host_key_checking_is_never_weakened():
    plan = sd.plan("me@box", 22, 8765)
    every = " ".join(s["command"] + "\n" + s["script"] for s in plan["steps"])
    every += " ".join(
        sd.forward_argv("me@box", 1, 2, ssh="ssh") + sd.remote_argv("me@box", ssh="ssh")
    )
    assert "StrictHostKeyChecking" not in every
    assert "UserKnownHostsFile" not in every
    assert "PasswordAuthentication" not in every


def test_scripts_carry_no_typed_value_and_install_is_the_documented_one():
    plan = sd.plan("evil.example@box", None, 8765)
    for st in plan["steps"]:
        assert "evil.example" not in st["script"]
    url, ref = sd.install_command()
    from backend.web.core import bootstrap

    assert ref == bootstrap.install_ref()
    assert url.endswith("/%s/install.sh" % ref) and url.startswith(
        "https://raw.githubusercontent.com/"
    )
    inst = next(s for s in plan["steps"] if s["name"] == "install")
    assert "curl -LsSf %s | MINDFLOCK_INSTALL_REF=%s" % (url, ref) in inst["script"]
    assert inst["changes_remote"] is True
    start = next(s for s in plan["steps"] if s["name"] == "start")
    assert "mindflock serve service install local --port 8765" in start["script"]


def test_classify_failure_words():
    k = sd.classify_failure(255, "Host key verification failed.\n", "me@box")
    assert k["state"] == "host_key" and k["fix"] == "ssh me@box"
    k = sd.classify_failure(
        255, "@@@ WARNING: REMOTE HOST IDENTIFICATION HAS CHANGED! @@@", "me@box", 2222
    )
    assert k["state"] == "host_key_changed" and k["fix"] == "ssh -p 2222 me@box"
    assert (
        sd.classify_failure(255, "me@box: Permission denied (publickey).", "me@box")[
            "state"
        ]
        == "auth_failed"
    )
    k = sd.classify_failure(
        255, "ssh: Could not resolve hostname box: Name or service not known", "me@box"
    )
    assert k["state"] == "unreachable" and "resolve" in k["text"]
    assert (
        sd.classify_failure(127, "ssh is not installed on this computer", "me@box")[
            "state"
        ]
        == "no_ssh"
    )


# --------------------------------------------------------------------------- #
# Steps through the fake ssh
# --------------------------------------------------------------------------- #
async def test_probe_records_facts_and_runs_one_batch_call(fake):
    fake.set(probe={"out": _probe_out(mindflock=False, running=False)})
    rec = sd.add("me@box")
    sd.start_step(rec["id"], "probe")
    await _settle()
    rec = sd.get(rec["id"])
    assert rec["state"] == "needs_install" and rec["next"] == "install"
    assert rec["facts"]["tmux"] == "tmux 3.4"
    assert rec["steps"]["probe"]["state"] == "ok"
    (argv,) = fake.argvs()
    assert "BatchMode=yes" in argv and argv[argv.index("--") + 1] == "me@box"
    (s,) = fake.scripts()
    assert s["step"] == "probe"


@pytest.mark.parametrize(
    "err,state",
    [
        ("Host key verification failed.\n", "host_key"),
        ("me@box: Permission denied (publickey,password).\n", "auth_failed"),
        ("ssh: connect to host box port 22: Connection refused\n", "unreachable"),
    ],
)
async def test_probe_failures_are_honest_states(fake, err, state):
    fake.set(probe={"rc": 255, "err": err})
    rec = sd.add("me@box")
    sd.start_step(rec["id"], "probe")
    await _settle()
    rec = sd.get(rec["id"])
    assert rec["state"] == state and rec["next"] == "probe"
    assert rec["steps"]["probe"]["state"] == "failed"
    assert rec["fix"] == "ssh me@box"


async def test_windows_remote_is_unsupported(fake):
    fake.set(
        probe={
            "out": _probe_out(mindflock=False, running=False, os_name="MINGW64_NT-10.0")
        }
    )
    rec = sd.add("me@win")
    sd.start_step(rec["id"], "probe")
    await _settle()
    rec = sd.get(rec["id"])
    assert rec["state"] == "unsupported" and rec["next"] == ""


async def test_install_failure_shows_remote_output_then_retry_succeeds(fake):
    fake.set(
        probe={"out": _probe_out(mindflock=False, running=False)},
        install={
            "rc": 1,
            "out": "[mindflock] installing uv…\n",
            "err": "[mindflock] ERROR: download failed\n",
        },
    )
    rec = sd.add("me@box")
    sd.start_step(rec["id"], "probe")
    await _settle()
    sd.start_step(rec["id"], "install")
    await _settle()
    rec = sd.get(rec["id"])
    assert rec["state"] == "install_failed" and rec["next"] == "install"
    assert "download failed" in rec["steps"]["install"]["output"]
    # Fixed there: the install works, the re-probe sees it installed, not running.
    fake.set(
        install={"rc": 0, "out": "done\n"},
        probe={"out": _probe_out(mindflock=True, running=False)},
    )
    sd.start_step(rec["id"], "install")
    await _settle()
    rec = sd.get(rec["id"])
    assert rec["steps"]["install"]["state"] == "ok"
    assert rec["state"] == "needs_start" and rec["next"] == "start"
    assert [s["step"] for s in fake.scripts()] == [
        "probe",
        "install",
        "install",
        "probe",
    ]


async def test_install_without_python_says_so(fake):
    fake.set(
        probe={"out": _probe_out(mindflock=False, running=False)},
        install={"rc": 1, "err": "error: No interpreter found for Python 3.12\n"},
    )
    rec = sd.add("me@box")
    sd.start_step(rec["id"], "probe")
    await _settle()
    sd.start_step(rec["id"], "install")
    await _settle()
    assert sd.get(rec["id"])["state"] == "no_python"


async def test_start_records_what_it_started(fake):
    fake.set(
        probe={"out": _probe_out(mindflock=True, running=False)},
        start={"out": "started=service\nup=1\n"},
    )
    rec = sd.add("me@box")
    sd.start_step(rec["id"], "probe")
    await _settle()
    fake.set(
        probe={"out": _probe_out(mindflock=True, running=True)},
        hello=json.dumps({"app": "mindflock", "version": "9.9.9"}),
    )
    sd.start_step(rec["id"], "start")
    await _settle()
    rec = sd.get(rec["id"])
    assert rec["started"] == "service"
    assert rec["state"] == "needs_pair" and rec["next"] == "pair"
    start_script = [s for s in fake.scripts() if s["step"] == "start"][0]["script"]
    assert "serve service install local --port 8765" in start_script


# --------------------------------------------------------------------------- #
# Forward + pair over the existing token path
# --------------------------------------------------------------------------- #
async def test_pair_end_to_end_token_never_in_argv_store_or_output(fake, tmp_path):
    mf = FakeMindFlock()
    try:
        fake.set(
            probe={"out": _probe_out(mindflock=True, running=True)},
            hello=json.dumps(mf.hello()),
            token={"out": TOKEN + "\n"},
            forward={"remote_port": mf.port},
        )
        rec = sd.add("me@box")
        sd.start_step(rec["id"], "probe")
        await _settle()
        assert sd.get(rec["id"])["next"] == "pair"
        sd.start_step(rec["id"], "pair")
        await _settle()
        rec = sd.get(rec["id"])
        assert rec["state"] == "paired", rec
        assert rec["device"] == "box"
        dev = remote._DEVICES["box"]
        assert dev["via"] == "ssh" and dev["reachable"]
        assert dev["base_url"] == "http://127.0.0.1:%d" % rec["local_port"]
        # The EXISTING pasted-token store holds it, and the device accepted it.
        assert remote.token_for("box") == TOKEN
        assert mf.seen_auth[-1] == "Bearer " + TOKEN
        # ... and nowhere else: not in any ssh argv, the store, or the API.
        assert all(TOKEN not in " ".join(a) for a in fake.argvs())
        assert TOKEN not in open(os.environ["MINDFLOCK_SSH_DEVICES_FILE"]).read()
        assert TOKEN not in json.dumps(sd.status())
        logs = tmp_path / "mf" / "logs"
        for p in logs.glob("*"):
            assert TOKEN not in p.read_text()
        # The forward is a plain device now: hello through it answers.
        assert (await sd._hello(sd._base(rec)))["device"] == "box"
    finally:
        await remote.shutdown()
        mf.close()


async def test_remote_control_off_is_its_own_state(fake):
    mf = FakeMindFlock(remote_control=False)
    try:
        fake.set(
            probe={"out": _probe_out(mindflock=True, running=True)},
            hello=json.dumps(mf.hello()),
            token={"out": TOKEN + "\n"},
            forward={"remote_port": mf.port},
        )
        rec = sd.add("me@box")
        sd.start_step(rec["id"], "pair")
        await _settle()
        rec = sd.get(rec["id"])
        assert rec["state"] == "remote_control_off"
        assert "Allow remote control" in rec["text"]
        assert "box" not in remote._DEVICES
        assert remote.token_for("box") == ""
    finally:
        await remote.shutdown()
        mf.close()


async def test_forward_that_cannot_connect_fails_with_the_reason(fake):
    try:
        fake.set(forward={"rc": 255, "err": "Host key verification failed.\n"})
        rec = sd.add("me@box")
        sd.start_step(rec["id"], "forward")
        await _settle()
        rec = sd.get(rec["id"])
        assert rec["state"] == "host_key"
        assert rec["id"] not in sd._FORWARDS
        assert sd.load()[rec["id"]]["forward"]["wanted"] is False
    finally:
        await remote.shutdown()


async def test_forward_up_but_no_server_there_asks_to_start(fake):
    try:
        fake.set(forward={"remote_port": _free_port()})
        rec = sd.add("me@box")
        sd.start_step(rec["id"], "forward")
        await _settle()
        rec = sd.get(rec["id"])
        assert rec["state"] == "needs_start" and rec["next"] == "start"
        assert rec["id"] not in sd._FORWARDS
    finally:
        await remote.shutdown()


# --------------------------------------------------------------------------- #
# Supervisor: restart with backoff, teardown, orphans
# --------------------------------------------------------------------------- #
def _wanted_record(fake, port):
    fake.set(forward={"remote_port": port})
    rec = sd.add("me@box")
    return sd.load()[rec["id"]]


def _wait_listening(port, alive=True, budget=5.0):
    deadline = time.time() + budget
    while time.time() < deadline:
        try:
            with socket.create_connection(("127.0.0.1", port), timeout=0.2):
                if alive:
                    return True
        except OSError:
            if not alive:
                return True
        time.sleep(0.05)
    return False


async def test_supervisor_restarts_a_dead_forward_with_backoff(fake, monkeypatch):
    mf = FakeMindFlock()
    try:
        rec = _wanted_record(fake, mf.port)
        fw = sd._start_forward(rec)
        assert _wait_listening(sd.load()[rec["id"]]["local_port"])
        clock = [time.time()]
        monkeypatch.setattr(sd, "_now", lambda: clock[0])
        first = fw.pid
        os.kill(first, 9)
        fw.proc.wait()
        await sd.supervise_once()
        assert fw.state == "retrying" and fw.fails == 1
        assert sd.public(sd.load()[rec["id"]])["forward"]["retry_in"] == 1
        await sd.supervise_once()  # not yet: the backoff holds
        assert fw.pid == first
        clock[0] += 1.5
        await sd.supervise_once()
        assert fw.pid != first and fw.alive()
        assert sd.load()[rec["id"]]["forward"]["pid"] == fw.pid
        assert _wait_listening(sd.load()[rec["id"]]["local_port"])
        assert sum(1 for a in fake.argvs() if "-N" in a) == 2
        # The ladder climbs on repeated deaths.
        os.kill(fw.pid, 9)
        fw.proc.wait()
        await sd.supervise_once()
        assert fw.fails == 2 and fw.next_at == pytest.approx(clock[0] + sd.BACKOFF_S[1])
    finally:
        await remote.shutdown()
        mf.close()


async def test_remove_tears_down_forward_and_unpairs(fake):
    mf = FakeMindFlock()
    try:
        fake.set(
            probe={"out": _probe_out()},
            hello=json.dumps(mf.hello()),
            token={"out": TOKEN + "\n"},
            forward={"remote_port": mf.port},
        )
        rec = sd.add("me@box")
        sd.start_step(rec["id"], "pair")
        await _settle()
        rec = sd.get(rec["id"])
        assert rec["state"] == "paired"
        pid = sd.load()[rec["id"]]["forward"]["pid"]
        out = await sd.remove(rec["id"])
        assert out["removed"] and not out["stopped"]
        assert sd._alive(pid) is False
        assert "box" not in remote._DEVICES and remote.token_for("box") == ""
        assert sd.load() == {}
        # No stop script ran: stopping the server there is opt-in.
        assert [s["step"] for s in fake.scripts()] == ["token"]
    finally:
        await remote.shutdown()
        mf.close()


async def test_remove_with_stop_server_stops_only_what_it_started(fake):
    fake.set(stop={"out": "stopped=1\n"})
    rec = sd.add("me@box")
    out = await sd.remove(rec["id"], stop_server=True)
    assert out["stopped"] is False and "already running" in out["text"]
    assert fake.scripts() == []
    rec = sd.add("me@box")
    sd._update(rec["id"], lambda r: r.update(started="background", remote_pid=4242))
    out = await sd.remove(rec["id"], stop_server=True)
    assert out["stopped"] is True
    (s,) = fake.scripts()
    assert s["step"] == "stop" and "kill 4242" in s["script"]
    assert "uninstall" not in s["script"]


async def test_shutdown_stops_forwards_and_boot_starts_them_again(fake):
    mf = FakeMindFlock()
    try:
        rec = _wanted_record(fake, mf.port)
        fw = sd._start_forward(rec)
        port = sd.load()[rec["id"]]["local_port"]
        assert _wait_listening(port)
        pid = fw.pid
        await sd.shutdown()
        assert sd._alive(pid) is False and not sd._FORWARDS
        f = sd.load()[rec["id"]]["forward"]
        assert f["wanted"] is True and f["pid"] == 0
        out = sd.boot()
        assert out["started"] == [rec["id"]]
        assert _wait_listening(sd.load()[rec["id"]]["local_port"])
    finally:
        await remote.shutdown()
        mf.close()


async def test_boot_adopts_a_forward_left_by_a_crash(fake):
    mf = FakeMindFlock()
    try:
        rec = _wanted_record(fake, mf.port)
        fw = sd._start_forward(rec)
        assert _wait_listening(sd.load()[rec["id"]]["local_port"])
        # The server died without its shutdown: the ssh outlives it.
        sd._FORWARDS.clear()
        out = sd.boot()
        assert out["adopted"] == [rec["id"]]
        adopted = sd._FORWARDS[rec["id"]]
        assert adopted.adopted and adopted.pid == fw.pid and adopted.alive()
        assert sum(1 for a in fake.argvs() if "-N" in a) == 1  # no second one
        sd.stop_forward(rec["id"])
        fw.proc.wait(timeout=5)
        assert fw.proc.returncode is not None
    finally:
        await remote.shutdown()
        mf.close()


async def test_boot_cleans_up_an_orphan_nobody_wants(fake):
    mf = FakeMindFlock()
    try:
        rec = _wanted_record(fake, mf.port)
        fw = sd._start_forward(rec)
        assert _wait_listening(sd.load()[rec["id"]]["local_port"])
        sd._FORWARDS.clear()
        sd._update(rec["id"], lambda r: r["forward"].update(wanted=False))
        out = sd.boot()
        assert out["cleaned"] == [rec["id"]]
        fw.proc.wait(timeout=5)
        assert fw.proc.returncode is not None
    finally:
        await remote.shutdown()
        mf.close()


async def test_boot_never_kills_a_reused_pid(fake):
    other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
    try:
        rec = sd.add("me@box")
        argv = sd.forward_argv("me@box", 40001, 8765)
        sd._update(
            rec["id"],
            lambda r: r.update(
                forward={"wanted": False, "pid": other.pid, "argv": argv}
            ),
        )
        out = sd.boot()
        assert out["cleaned"] == [] and other.poll() is None
        sd._update(rec["id"], lambda r: r["forward"].update(wanted=True))
        fake.set(forward={"remote_port": _free_port()})
        out = sd.boot()
        assert out["started"] == [rec["id"]] and other.poll() is None
    finally:
        other.kill()
        other.wait()


# --------------------------------------------------------------------------- #
# Routes: owner-only, confirm before anything changes there
# --------------------------------------------------------------------------- #
@pytest.fixture
def api(fake):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from backend.web.routes import ssh_device as routes

    app = FastAPI()
    app.include_router(routes.router)
    with TestClient(app) as c:
        yield c


def test_routes_dry_run_runs_nothing(api, fake):
    r = api.post("/api/devices/ssh/plan", json={"target": "me@box", "ssh_port": 2222})
    assert r.status_code == 200
    names = [s["name"] for s in r.json()["steps"]]
    assert names == list(sd.STEPS)
    assert "-p 2222" in r.json()["steps"][0]["command"]
    assert fake.argvs() == []


def test_routes_refuse_bad_targets(api):
    r = api.post("/api/devices/ssh/plan", json={"target": "-oProxyCommand=id"})
    assert r.status_code == 400
    r = api.post("/api/devices/ssh", json={"target": "me@box; reboot"})
    assert r.status_code == 400


def test_routes_install_and_start_need_confirm(api, fake):
    fake.set(probe={"out": _probe_out(mindflock=False, running=False)})
    rec = sd.add("me@box")
    for step in ("install", "start"):
        r = api.post("/api/devices/ssh/%s/step" % rec["id"], json={"step": step})
        assert r.status_code == 428 and r.json()["code"] == "needs_confirm"
    assert fake.scripts() == []
    r = api.post("/api/devices/ssh/%s/step" % rec["id"], json={"step": "nope"})
    assert r.status_code == 400
    r = api.post("/api/devices/ssh/zzz/step", json={"step": "probe"})
    assert r.status_code == 404


def test_routes_refuse_another_mindflock(api):
    h = {remote.REMOTE_HEADER: "other-device"}
    assert api.get("/api/devices/ssh", headers=h).status_code == 403
    assert (
        api.post(
            "/api/devices/ssh/plan", json={"target": "me@box"}, headers=h
        ).status_code
        == 403
    )
    assert (
        api.post("/api/devices/ssh", json={"target": "me@box"}, headers=h).status_code
        == 403
    )


def test_routes_refuse_when_not_allowed_to_configure(api, monkeypatch):
    from backend.web.core import auth

    async def _no(scope):
        return False

    monkeypatch.setattr(auth, "may_configure", _no)
    assert api.get("/api/devices/ssh").status_code == 403


def test_status_lists_devices_without_internals(api, fake):
    sd.add("me@box", ssh_port=2222)
    body = api.get("/api/devices/ssh").json()
    assert body["ssh"] is True
    (d,) = body["devices"]
    assert d["id"] == "me-box-p2222" and d["next"] == "probe"
    assert "argv" not in json.dumps(d["forward"])


def test_no_mcp_tool_reaches_it():
    """Owner-only by construction: no MCP tool, no agent path names it."""
    root = os.path.join(os.path.dirname(__file__), "..", "..", "backend", "mcp")
    for dirpath, _, files in os.walk(root):
        for name in files:
            if name.endswith(".py"):
                text = open(os.path.join(dirpath, name), encoding="utf-8").read()
                assert "/api/devices/ssh" not in text and "ssh_device" not in text


# --------------------------------------------------------------------------- #
# CLI: `mindflock device add-ssh` / `devices add-ssh`
# --------------------------------------------------------------------------- #
def _cli_server(monkeypatch, records):
    """Fake the CLI's own server: /plan answers the real plan, the record
    walks through ``records`` one GET at a time; every POST is recorded."""
    from backend import cli

    posts = []
    seq = list(records)

    def _post(base, path, payload=None, timeout=0):
        posts.append((path, payload))
        if path.endswith("/plan"):
            return sd.plan(
                payload["target"],
                payload.get("ssh_port"),
                payload.get("remote_port") or 8765,
            )
        return seq[0]

    def _get(base, path, timeout=0):
        return seq.pop(0) if len(seq) > 1 else seq[0]

    monkeypatch.setattr(cli.client, "discover", lambda h, p: "http://mf")
    monkeypatch.setattr(cli.client, "post", _post)
    monkeypatch.setattr(cli.client, "get", _get)
    return posts


def _cli_rec(**kw):
    rec = sd._new_record("me@box", None, 8765)
    rec.update(kw)
    rec["running"] = ""
    return rec


def test_cli_dry_run_prints_commands_and_runs_nothing(monkeypatch, capsys):
    from backend import cli

    posts = _cli_server(monkeypatch, [_cli_rec()])
    assert (
        cli.main(["device", "add-ssh", "me@box", "--dry-run", "--ssh-port", "2222"])
        == 0
    )
    out = capsys.readouterr().out
    assert "nothing was run" in out
    assert "ssh -o BatchMode=yes" in out and "-p 2222 -- me@box sh -s" in out
    assert "# mindflock-ssh: install" in out
    assert [p for p, _ in posts] == ["/api/devices/ssh/plan"]


def test_cli_asks_before_installing_there(monkeypatch, capsys):
    from backend import cli

    rec = _cli_rec(
        state="needs_install", next="install", text="MindFlock isn't installed there"
    )
    rec["steps"]["probe"] = {
        "state": "ok",
        "text": "Linux x86_64",
        "output": "",
        "at": 1.0,
    }
    posts = _cli_server(monkeypatch, [rec])
    monkeypatch.setattr(cli, "_confirm", lambda q: False)
    assert cli.main(["devices", "add-ssh", "me@box"]) == 1
    out = capsys.readouterr().out
    assert "✓ probe: Linux x86_64" in out
    assert "# mindflock-ssh: install" in out
    assert "stopped before install" in out
    assert not any(p.endswith("/step") for p, _ in posts)


def test_cli_reports_host_key_with_the_command_to_run(monkeypatch, capsys):
    from backend import cli

    rec = _cli_rec(
        state="host_key",
        next="probe",
        text="me@box's host key isn't accepted yet.",
        fix="ssh me@box",
    )
    rec["steps"]["probe"] = {
        "state": "failed",
        "text": "host key",
        "output": "",
        "at": 1.0,
    }
    _cli_server(monkeypatch, [rec])
    assert cli.main(["devices", "add-ssh", "me@box"]) == 1
    err = capsys.readouterr().err
    assert "host key isn't accepted" in err and "    ssh me@box" in err


def test_cli_walks_to_paired(monkeypatch, capsys):
    from backend import cli

    a = _cli_rec(state="needs_pair", next="pair")
    a["steps"]["probe"] = {"state": "ok", "text": "Linux", "output": "", "at": 1.0}
    b = dict(
        a, state="paired", next="", device="box", forward={"local": "127.0.0.1:40001"}
    )
    b["steps"] = dict(
        a["steps"],
        pair={"state": "ok", "text": "paired as box", "output": "", "at": 2.0},
    )
    posts = _cli_server(monkeypatch, [a, b])
    assert cli.main(["devices", "add-ssh", "me@box"]) == 0
    out = capsys.readouterr().out
    assert "connected: box" in out and "box::<title>" in out
    steps = [pl for p, pl in posts if p.endswith("/step")]
    assert steps == [{"step": "pair"}]
