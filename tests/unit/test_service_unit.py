"""``mindflock serve service``: unit/plist text, ownership verdict, and the
install/status/uninstall flows against a fake runner (no systemctl, launchctl
or loginctl is ever called; files land under a tmp XDG_CONFIG_HOME/HOME)."""

from __future__ import annotations

import plistlib

import pytest

from backend import cli, service

ARGV = ["/home/me/.local/bin/mindflock", "serve", "tailscale", "--port", "9000"]


def test_systemd_unit_carries_the_brake_killmode_and_marker():
    text = service.systemd_unit(ARGV, "/home/me", {"MINDFLOCK_SERVICE": "1"}, port=9000)
    lines = text.splitlines()
    assert service.MARKER in lines[0]
    assert "KillMode=process" in lines
    assert "Restart=on-failure" in lines
    assert "RestartSec=10" in lines
    assert "StartLimitBurst=5" in lines
    assert "StartLimitIntervalSec=900" in lines
    assert "TasksMax=infinity" in lines
    assert "WantedBy=default.target" in lines
    assert "Environment=MINDFLOCK_SERVICE=1" in lines
    assert (
        "ExecStart=/home/me/.local/bin/mindflock serve tailscale --port 9000" in lines
    )
    # The brake belongs to [Unit] (systemd ignores it under [Service]).
    assert lines.index("StartLimitBurst=5") < lines.index("[Service]")
    assert "Description=MindFlock server (port 9000)" in lines


def test_systemd_unit_has_no_token_or_pairing_link():
    text = service.systemd_unit(ARGV, "/home/me", service.service_env({}), port=None)
    low = text.lower()
    assert "token" not in low and "pair" not in low and "?" not in text


def test_systemd_quote_escapes_specifiers_and_spaces():
    assert service._systemd_quote("/a b/python") == '"/a b/python"'
    assert service._systemd_quote("100%") == "100%%"
    assert service._systemd_quote("$HOME") == "$$HOME"
    assert service._systemd_quote('say "hi"') == '"say \\"hi\\""'
    assert service._systemd_quote("plain") == "plain"


def test_service_env_carries_mindflock_home_only_when_set():
    assert service.service_env({}) == {
        "MINDFLOCK_SERVICE": "1",
        "PYTHONUNBUFFERED": "1",
    }
    env = service.service_env({"MINDFLOCK_HOME": "/x/home"})
    assert env["MINDFLOCK_HOME"] == "/x/home"


def test_serve_argv_installed_vs_checkout():
    assert service.serve_argv(mode="local", port=9000, exe="/bin/mf") == [
        "/bin/mf",
        "serve",
        "local",
        "--port",
        "9000",
    ]
    assert service.serve_argv(here=True, python="/py") == [
        "/py",
        "-m",
        "backend.cli",
        "serve",
    ]
    # No installed CLI found -> the checkout form.
    assert service.serve_argv(exe="", python="/py")[:3] == ["/py", "-m", "backend.cli"]


def test_launchd_plist_parses_and_abandons_the_process_group():
    data = service.launchd_plist(
        ARGV, "/Users/me", {"MINDFLOCK_SERVICE": "1"}, "/tmp/s.log"
    )
    assert service.MARKER.encode() in data
    doc = plistlib.loads(data)
    assert doc["Label"] == service.LAUNCHD_LABEL
    assert doc["ProgramArguments"] == ARGV
    assert doc["AbandonProcessGroup"] is True
    assert doc["KeepAlive"] == {"SuccessfulExit": False}
    assert doc["ThrottleInterval"] == 10
    assert doc["EnvironmentVariables"]["MINDFLOCK_SERVICE"] == "1"


def test_linger_report_never_runs_and_names_the_command():
    on = service.linger_report(True, "me")
    assert "keeps running after you log out" in on
    off = service.linger_report(False, "me")
    assert "sudo loginctl enable-linger me" in off
    unk = service.linger_report(None, "me")
    assert "sudo loginctl enable-linger me" in unk


@pytest.mark.parametrize(
    "facts, owner",
    [
        ({"pid": None, "answering": False}, "none"),
        ({"pid": None, "answering": True}, "unknown"),
        ({"pid": 10, "main_pid": 10}, "service"),
        (
            {
                "pid": 11,
                "main_pid": 0,
                "cgroup": "0::/user.slice/user@1000.service/app.slice/mindflock.service",
            },
            "service",
        ),
        (
            {
                "pid": 12,
                "main_pid": 0,
                "cgroup": "0::/user.slice/user@1000.service/app.slice/mindflock-dev.service",
            },
            "other-unit",
        ),
        ({"pid": 13, "launchd_pid": 13}, "service"),
        (
            {
                "pid": 14,
                "cgroup": "0::/init.scope",
                "stdout": "/home/me/.mindflock/desktop-server.log",
            },
            "desktop",
        ),
        (
            {
                "pid": 15,
                "cgroup": "0::/user.slice/session-2.scope",
                "tty": "/dev/pts/3",
            },
            "terminal",
        ),
        ({"pid": 16, "readable": False}, "unknown"),
        ({"pid": 17, "readable": True, "cmdline": "python run.py"}, "other"),
    ],
)
def test_classify_owner(facts, owner):
    assert service.classify_owner(facts)[0] == owner


def test_cgroup_unit_ignores_the_user_manager():
    assert (
        service.cgroup_unit(
            "0::/user.slice/user-1000.slice/user@1000.service/init.scope"
        )
        == ""
    )
    assert (
        service.cgroup_unit(
            "0::/user.slice/user-1000.slice/user@1000.service/app.slice/x.service"
        )
        == "x.service"
    )


class FakeRunner:
    """Records every command; answers from a table of prefixes."""

    def __init__(self, answers=None):
        self.calls = []
        self.answers = answers or {}

    def __call__(self, argv):
        argv = list(argv)
        self.calls.append(argv)
        for prefix, ans in self.answers.items():
            if argv[: len(prefix)] == list(prefix):
                return ans
        return 0, ""


@pytest.fixture
def sandbox(tmp_path, monkeypatch):
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "cfg"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("MINDFLOCK_HOME", str(tmp_path / "mfhome"))
    monkeypatch.setattr(service, "_user", lambda: "me")
    monkeypatch.setattr(service, "_installed_cli", lambda: "/opt/bin/mindflock")
    return tmp_path


def _facts(owner_facts):
    return lambda port, run=None, kind=None: dict(owner_facts)


def test_install_writes_enables_and_starts_when_the_port_is_free(sandbox, monkeypatch):
    monkeypatch.setattr(
        service, "gather_facts", _facts({"pid": None, "answering": False})
    )
    run = FakeRunner({("loginctl",): (0, "Linger=no\n")})
    out = []
    assert service.install(port=9100, run=run, kind="linux", out=out.append) == 0
    unit = service.unit_path()
    assert unit.is_file()
    text = unit.read_text()
    assert "ExecStart=/opt/bin/mindflock serve --port 9100" in text
    assert "KillMode=process" in text
    assert ["systemctl", "--user", "daemon-reload"] in run.calls
    assert ["systemctl", "--user", "enable", "mindflock.service"] in run.calls
    assert ["systemctl", "--user", "start", "mindflock.service"] in run.calls
    said = "\n".join(out)
    assert (
        "Wrote %s" % unit in said and "KillMode=process" in said
    )  # prints what it wrote
    assert "sudo loginctl enable-linger me" in said
    assert not any(c[:2] == ["loginctl", "enable-linger"] for c in run.calls)

    # Idempotent: the same install again writes nothing and says so.
    out2 = []
    run2 = FakeRunner()
    assert service.install(port=9100, run=run2, kind="linux", out=out2.append) == 0
    assert "already up to date" in "\n".join(out2)


def test_install_never_starts_a_second_server_on_the_port(sandbox, monkeypatch):
    monkeypatch.setattr(
        service,
        "gather_facts",
        _facts({"pid": 42, "answering": True, "readable": True, "tty": "/dev/pts/1"}),
    )
    run = FakeRunner()
    out = []
    assert service.install(run=run, kind="linux", out=out.append) == 0
    assert ["systemctl", "--user", "enable", "mindflock.service"] in run.calls
    assert not any(c[:3] == ["systemctl", "--user", "start"] for c in run.calls)
    assert "Not starting it now" in "\n".join(out)


def test_install_refuses_a_hand_made_unit_without_force(sandbox, monkeypatch):
    monkeypatch.setattr(service, "gather_facts", _facts({"pid": None}))
    unit = service.unit_path()
    unit.parent.mkdir(parents=True)
    unit.write_text("[Service]\nExecStart=/my/own\n")
    out = []
    assert service.install(run=FakeRunner(), kind="linux", out=out.append) == 1
    assert unit.read_text() == "[Service]\nExecStart=/my/own\n"
    assert (
        service.install(run=FakeRunner(), kind="linux", force=True, out=out.append) == 0
    )
    assert service.MARKER in unit.read_text()


def test_install_explains_a_missing_user_manager(sandbox):
    run = FakeRunner(
        {("systemctl", "--user", "show-environment"): (1, "Failed to connect to bus")}
    )
    out = []
    assert service.install(run=run, kind="linux", out=out.append) == 1
    assert "systemd user manager isn't reachable" in "\n".join(out)
    assert not service.unit_path().exists()


def test_status_reports_the_owner_and_exit_code(sandbox, monkeypatch):
    run = FakeRunner(
        {
            ("systemctl", "--user", "is-enabled"): (0, "enabled\n"),
            ("systemctl", "--user", "show", "mindflock.service", "-p", "ActiveState"): (
                0,
                "ActiveState=active\n",
            ),
            ("systemctl", "--user", "show", "mindflock.service", "-p", "Result"): (
                0,
                "Result=success\n",
            ),
            ("loginctl",): (0, "Linger=yes\n"),
        }
    )
    monkeypatch.setattr(service, "gather_facts", _facts({"pid": 7, "main_pid": 7}))
    out = []
    assert service.status(port=8765, run=run, kind="linux", out=out.append) == 0
    assert "the service mindflock.service (PID 7)" in "\n".join(out)

    service.unit_path().parent.mkdir(parents=True, exist_ok=True)
    service.unit_path().write_text("# " + service.MARKER + "\n")
    monkeypatch.setattr(
        service,
        "gather_facts",
        _facts({"pid": 8, "main_pid": 0, "stdout": "/h/.mindflock/desktop-server.log"}),
    )
    out = []
    assert service.status(port=8765, run=run, kind="linux", out=out.append) == 3
    said = "\n".join(out)
    assert "desktop app's launcher" in said
    assert (
        "would NOT restart this server" in said
        and "mindflock restart --port 8765" in said
    )


def test_status_names_a_tripped_brake(sandbox, monkeypatch):
    run = FakeRunner(
        {
            ("systemctl", "--user", "show", "mindflock.service", "-p", "Result"): (
                0,
                "Result=start-limit-hit\n",
            )
        }
    )
    monkeypatch.setattr(service, "gather_facts", _facts({"pid": None}))
    out = []
    service.status(run=run, kind="linux", out=out.append)
    assert "crash-loop brake tripped" in "\n".join(out)


def test_uninstall_keeps_the_server_unless_asked(sandbox, monkeypatch):
    monkeypatch.setattr(service, "gather_facts", _facts({"pid": None}))
    service.install(run=FakeRunner(), kind="linux", out=lambda s: None)
    run = FakeRunner()
    assert service.uninstall(run=run, kind="linux", out=lambda s: None) == 0
    assert not service.unit_path().exists()
    assert ["systemctl", "--user", "disable", "mindflock.service"] in run.calls
    assert not any(c[:3] == ["systemctl", "--user", "stop"] for c in run.calls)

    service.install(run=FakeRunner(), kind="linux", out=lambda s: None)
    run = FakeRunner()
    service.uninstall(stop=True, run=run, kind="linux", out=lambda s: None)
    assert ["systemctl", "--user", "stop", "mindflock.service"] in run.calls


def test_uninstall_leaves_a_hand_made_unit(sandbox):
    unit = service.unit_path()
    unit.parent.mkdir(parents=True)
    unit.write_text("[Service]\n")
    assert service.uninstall(run=FakeRunner(), kind="linux", out=lambda s: None) == 1
    assert unit.exists()


def test_macos_install_writes_the_plist_and_bootstraps(sandbox, monkeypatch):
    monkeypatch.setattr(service, "gather_facts", _facts({"pid": None}))
    run = FakeRunner()
    out = []
    assert service.install(run=run, kind="macos", out=out.append) == 0
    path = service.plist_path()
    doc = plistlib.loads(path.read_bytes())
    assert doc["AbandonProcessGroup"] is True
    assert any(c[:2] == ["launchctl", "bootstrap"] for c in run.calls)


def test_windows_is_documented_not_built():
    out = []
    assert service.install(kind="windows", out=out.append) == 1
    assert "Task Scheduler" in "\n".join(out)


def test_cli_dispatches_serve_service(monkeypatch):
    seen = {}
    monkeypatch.setattr(
        service, "main", lambda argv: seen.setdefault("argv", list(argv)) and 0
    )
    cli.main(["serve", "service", "status", "--port", "9"])
    assert seen["argv"] == ["status", "--port", "9"]


def test_listener_pid_reads_proc(tmp_path):
    root = tmp_path / "proc"
    (root / "net").mkdir(parents=True)
    hdr = "  sl  local_address rem_address   st tx_queue rx_queue tr tm->when retrnsmt   uid  timeout inode\n"
    # 127.0.0.1:9000 LISTEN, inode 555
    (root / "net" / "tcp").write_text(
        hdr
        + "   0: 0100007F:2328 00000000:0000 0A 00000000:00000000 00:00000000 00000000  1000        0 555 1\n"
    )
    (root / "net" / "tcp6").write_text(hdr)
    fd = root / "321" / "fd"
    fd.mkdir(parents=True)
    (fd / "4").symlink_to("socket:[555]")
    assert service.listener_pid(9000, root=str(root)) == 321
    assert service.listener_pid(9001, root=str(root)) is None
