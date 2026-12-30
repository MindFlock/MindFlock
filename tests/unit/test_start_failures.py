"""Start failures as provider DATA (backend.providers.start_failures): the
patterns each CLI declares, read against the screens the real CLIs left when a
file they read at start could not be read.

Every screen below was captured on 2026-12-15 from the real binary — HOME on a
scratch folder, the failing path on a FUSE drive inside a private user+mount
namespace answering every lookup with the errno named (nothing real touched).
"""

from __future__ import annotations

import time

import pytest

from backend import doctor, osenv, providers
from backend.providers import config as pconfig
from backend.providers import start_failures as sf
from tests._timing import cheapest
import threading

# --------------------------------------------------------------------------- #
# Screens the real CLIs left
# --------------------------------------------------------------------------- #
#: claude 2.1.347, WSL, /mnt/c/Program Files/ClaudeCode/managed-settings.json
#: answering EIO; interactive launch, exit 1 (the pane, after it exited).
CLAUDE_POLICY_EIO = """\
Unable to read managed policy settings.
This machine may require organization login enforcement, but the policy file failed to load.
Contact your administrator.
Detail: /mnt/c/Program Files/ClaudeCode/managed-settings.json: Settings file could not be read: EIO: i/o error, stat '/mnt/c/Program Files/ClaudeCode/managed-settings.json'
"""

#: The owner's screen (2026-12-15), as reported: the same lines, drawn in
#: another order and wrapped mid-detail.
OWNER_SCREEN = """\
 Contact your administrator.

  Detail: /mnt/c/Program Files/ClaudeCode/managed-settings.json: Settings file could not be read: EIO: i/o error, stat
  '/mnt/c/Program Files/ClaudeCode/managed-settings.json'
  Unable to read managed policy settings.
"""

#: claude with that file answering EACCES: a warning, and it carries on.
CLAUDE_POLICY_EACCES = """\
Managed settings failed to load; policies from the failed source are NOT in effect:
  /mnt/c/Program Files/ClaudeCode/managed-settings.json: Settings file could not be read: EACCES: permission denied, stat '/mnt/c/Program Files/ClaudeCode/managed-settings.json'
  /mnt/c/Program Files/ClaudeCode/managed-settings.d: Managed settings drop-in directory could not be read: EACCES: permission denied, scandir '/mnt/c/Program Files/ClaudeCode/managed-settings.d'
Invalid API key · Fix external API key
"""

#: claude with its user settings folder answering EIO: it stays UP on this.
CLAUDE_SETTINGS_DIALOG = """\
  Settings Error

  /home/u/.claude/settings.json
  └ Settings file could not be read: EIO: i/o error, stat '/home/u/.claude/settings.json'

  Files with errors are skipped entirely, not just the invalid settings.

  ❯ 1. Fix with Claude
    2. Exit and fix manually
    3. Continue without these settings

  enter to confirm · esc to cancel
"""

#: claude with its whole HOME answering EIO: exit 1.
CLAUDE_HOME_EIO = """\
Claude Code could not start: EIO: i/o error, open '/home/u/.config/anthropic/active_config'
Couldn't read /home/u/.claude.json: disk or network error. This run uses default settings and saves nothing to the file while it can't be read.
"""

#: codex-cli 0.164.0, ~/.codex answering EIO: exit 1.
CODEX_EIO = """\
WARNING: proceeding, even though we could not create PATH aliases: Refusing to create helper binaries under temporary dir "/tmp"
Error: exec-server protocol error: failed to read environment config `/home/u/.codex/environments.toml`: I/O error (os error 5)
"""

#: aider 0.86.2, ~/.aider answering EIO: crash report, then it waits on (Y/n).
AIDER_EIO = """\
fatal: unable to access '/home/u/.config/git/config': Input/output error
# Uncaught OSError in pathlib.py line 842
Aider version: 0.86.2
Python version: 3.12.3
Traceback (most recent call last):
  File "pathlib.py", line 842, in stat
    return os.stat(self, follow_symlinks=follow_symlinks)
           ^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^^
OSError: [Errno 5] Input/output error: '/home/u/.aider/oauth-keys.env'
```
Please consider reporting this bug to help improve aider!
Open a GitHub Issue pre-filled with the above error in your browser? (Y/n)
"""

#: opencode 1.17.15 (Bun), ~/.local/share answering EIO: exit 1.
OPENCODE_EIO = """\
EIO: i/o error, mkdir '/home/u/.local/share/opencode'
    path: "/home/u/.local/share/opencode",
 syscall: "mkdir",
   errno: -5,
    code: "EIO"

Bun v1.3.14 (Linux x64 baseline)
"""


def claude():
    return providers.resolve("claude")


# --------------------------------------------------------------------------- #
# Claude
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "screen", [CLAUDE_POLICY_EIO, OWNER_SCREEN], ids=["repro", "owner"]
)
def test_the_managed_policy_eio_is_a_retryable_io_error(screen):
    f = claude().start_failure(screen)
    assert f is not None
    assert (f.cause, f.retry, f.errno, f.kind) == (
        "io_error",
        True,
        "EIO",
        "managed-policy",
    )
    assert f.path == "/mnt/c/Program Files/ClaudeCode/managed-settings.json"


@pytest.mark.parametrize(
    "code,cause,retry",
    [
        ("ETIMEDOUT", "io_error", True),
        ("ENOTCONN", "io_error", True),
        ("ESTALE", "io_error", True),
        ("EAGAIN", "io_error", True),
        ("EBUSY", "io_error", True),
        ("EMFILE", "too_many_files", True),
        ("ENOSPC", "no_space", False),
        ("ELOOP", "missing", False),
    ],
)
def test_each_errno_claude_refuses_on_gets_its_cause(code, cause, retry):
    # All seen live: the same screen with the errno swapped.
    screen = CLAUDE_POLICY_EIO.replace("EIO: i/o error", code + ": some words")
    f = claude().start_failure(screen)
    assert (f.cause, f.retry, f.errno) == (cause, retry, code)


def test_the_eacces_warning_is_not_a_start_failure():
    # Claude carries on after it: matching it would kill a working agent.
    assert claude().start_failure(CLAUDE_POLICY_EACCES) is None


def test_the_settings_error_dialog_it_stays_up_on():
    # It stays up: a DIALOG pattern, read on the live pane only.
    f = claude().start_failure(CLAUDE_SETTINGS_DIALOG, live=True)
    assert (f.kind, f.errno, f.retry) == ("settings-dialog", "EIO", True)
    assert f.path == "/home/u/.claude/settings.json"
    assert claude().start_failure(CLAUDE_SETTINGS_DIALOG) is None  # not an exit


# --------------------------------------------------------------------------- #
# The same words in a PROMPT never read as a start failure (PR #546 review:
# the owner pasted exactly this text as a prompt on 2026-12-15)
# --------------------------------------------------------------------------- #
#: A live Claude that took a prompt quoting the error and now asks a
#: permission question: the echoed prompt is in the transcript above.
PASTED_THEN_QUESTION = (
    "> Why does this happen?\n"
    + "".join("  " + ln + "\n" for ln in CLAUDE_POLICY_EIO.splitlines())
    + """
⏺ Let me look at the policy file.

╭──────────────────────────────────────────────╮
│ Bash command                                 │
│   stat '/mnt/c/Program Files/ClaudeCode'     │
│ Do you want to proceed?                      │
│ ❯ 1. Yes                                     │
│   2. No, and tell Claude what to do          │
╰──────────────────────────────────────────────╯
"""
)

#: The settings dialog's words pasted into the input box, unsent.
PASTED_IN_THE_BOX = (
    "╭──────────────────────────────────────────────╮\n"
    + "".join(
        "│ " + ln + "\n" for ln in CLAUDE_SETTINGS_DIALOG.splitlines() if ln.strip()
    )
    + "╰──────────────────────────────────────────────╯\n"
    + "  ? for shortcuts\n"
    + "  esc to interrupt\n"
    + "  ⏵⏵ accept edits on\n"
    + "  Context left: 80%\n"
    + "  model: opus\n"
    + "  /status for more\n"
)


def test_a_pasted_error_above_a_live_question_is_no_start_failure():
    assert claude().start_failure(PASTED_THEN_QUESTION, live=True) is None


def test_a_pasted_error_in_the_transcript_of_a_dead_agent_is_no_start_failure():
    # The agent took the prompt, then exited: its own TUI frame (input box,
    # status line) sits below the quoted words.
    screen = PASTED_THEN_QUESTION.split("⏺")[0] + (
        "⏺ Done.\n\n"
        "────────────────────────────────────────────────\n"
        "> \n"
        "────────────────────────────────────────────────\n"
        "  ? for shortcuts\n"
    )
    assert claude().start_failure(screen) is None


def test_a_pasted_dialog_text_in_the_input_box_is_no_start_failure():
    assert claude().start_failure(PASTED_IN_THE_BOX, live=True) is None


def test_the_real_exit_screen_under_a_launchers_shell_prompt_still_matches():
    # A provisioned launcher drops to `exec bash -i`: its prompt follows.
    screen = CLAUDE_POLICY_EIO + "user@host:~/wt$ \n"
    f = claude().start_failure(screen)
    assert f is not None and f.errno == "EIO"


def test_matching_a_full_pane_is_fast():
    # The old leading lookahead was quadratic (0.2-0.3 s on a full pane).
    pane = ("x" * 400 + "\n") * 80

    def both():
        claude().start_failure(pane)
        claude().start_failure(pane, live=True)

    both()
    # The CPU cost of one pair, the best of five (tests/_timing.py).
    took = cheapest(both, tries=5)
    assert took < 0.02, took


def test_a_pattern_is_read_on_its_own_screen_only():
    exit_pat = sf.StartFailurePattern(pattern=r"boom (?P<errno>E[A-Z]+)")
    dialog_pat = sf.StartFailurePattern(pattern=r"ask (?P<errno>E[A-Z]+)", on="dialog")
    assert sf.match([exit_pat, dialog_pat], "boom EIO").errno == "EIO"
    assert sf.match([exit_pat, dialog_pat], "boom EIO", live=True) is None
    assert sf.match([exit_pat, dialog_pat], "ask EIO", live=True).errno == "EIO"
    assert sf.match([exit_pat, dialog_pat], "ask EIO") is None


def test_toml_on_is_validated():
    with pytest.raises(ValueError):
        sf.parse_patterns([{"pattern": "(?P<errno>E[A-Z]+)", "on": "sometimes"}])
    (p,) = sf.parse_patterns([{"pattern": "(?P<errno>E[A-Z]+)", "on": "dialog"}])
    assert p.on == "dialog"


def test_could_not_start_on_an_unreadable_home():
    f = claude().start_failure(CLAUDE_HOME_EIO)
    assert (f.kind, f.errno, f.cause) == ("could-not-start", "EIO", "io_error")
    assert f.path == "/home/u/.config/anthropic/active_config"


def test_only_the_tail_of_a_long_screen_is_read():
    old = CLAUDE_POLICY_EIO + "\n".join("line %d of later work" % i for i in range(200))
    assert claude().start_failure(old) is None


def test_ordinary_screens_are_no_start_failure():
    for screen in (
        "",
        "> \n? for shortcuts",
        'Welcome to Claude Code\n❯ Try "fix lint"',
    ):
        assert claude().start_failure(screen) is None


def test_claude_names_its_policy_file_as_a_start_path():
    assert (
        "/mnt/c/Program Files/ClaudeCode/managed-settings.json"
        in claude().start_paths()
    )


# --------------------------------------------------------------------------- #
# Other bundled CLIs (verified) — and the one that has none
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize(
    "program,screen,path",
    [
        ("codex", CODEX_EIO, "/home/u/.codex/environments.toml"),
        ("aider", AIDER_EIO, "/home/u/.aider/oauth-keys.env"),
        ("opencode", OPENCODE_EIO, "/home/u/.local/share/opencode"),
    ],
)
def test_bundled_clis_read_their_own_io_error(program, screen, path):
    # aider stays up on its "(Y/n)" question: read on the live pane.
    f = providers.resolve(program).start_failure(screen, live=program == "aider")
    assert f is not None, program
    assert (f.cause, f.retry, f.errno, f.path) == ("io_error", True, "EIO", path)


def test_goose_declares_none():
    # goose 1.41.0 treats an unreadable config as absent and carries on to its
    # first-run question: there is no start failure to read.
    assert providers.resolve("goose").start_failure_patterns() == ()


def test_a_cli_without_patterns_never_matches():
    assert providers.resolve("goose").start_failure(CLAUDE_POLICY_EIO) is None


# --------------------------------------------------------------------------- #
# The table, the parser, the words
# --------------------------------------------------------------------------- #
def test_errno_names_and_numbers():
    assert sf.errno_name("EIO") == "EIO"
    assert sf.errno_name("5") == "EIO"
    assert sf.errno_name("28") == "ENOSPC"
    assert sf.errno_name("") == ""
    assert sf.cause_of("EACCES") == ("permission", False)
    assert sf.cause_of("ENOENT") == ("missing", False)
    assert sf.cause_of("EWHATEVER") == ("other", False)


def test_a_pattern_may_override_cause_and_retry():
    pat = sf.StartFailurePattern(
        pattern=r"boom (?P<errno>E[A-Z]+)", cause="permission", retry=True
    )
    f = sf.match([pat], "boom EIO")
    assert (f.cause, f.retry) == ("permission", True)


def test_toml_start_failures_load_and_classify():
    cfg = pconfig._config_from_toml(
        {
            "provider": {"name": "mycli"},
            "classify": {
                "start_failures": [
                    {
                        "name": "cfg",
                        "pattern": r"cannot read (?P<path>\S+): (?P<errno>E[A-Z]+)",
                    },
                    {
                        "pattern": "license server down",
                        "cause": "io_error",
                        "retry": True,
                    },
                ],
                "start_paths": ["/mnt/c/mycli/policy.json"],
            },
        }
    )
    from backend.providers.generic import GenericProvider

    p = GenericProvider(cfg)
    f = p.start_failure("cannot read /x/y.json: ETIMEDOUT")
    assert (f.kind, f.path, f.cause, f.retry) == ("cfg", "/x/y.json", "io_error", True)
    f2 = p.start_failure("license server down")
    assert (f2.cause, f2.retry) == ("io_error", True)
    assert p.start_paths() == ("/mnt/c/mycli/policy.json",)


@pytest.mark.parametrize(
    "bad",
    [
        [{"pattern": "("}],
        [{"pattern": "no errno group"}],
        [{"pattern": "(?P<errno>E[A-Z]+)", "cause": "cosmic"}],
        [{"pattern": "(?P<errno>E[A-Z]+)", "retry": "yes"}],
        "not a list",
    ],
)
def test_bad_toml_start_failures_are_refused(bad):
    with pytest.raises(ValueError):
        sf.parse_patterns(bad)


def test_a_relative_start_path_is_skipped_not_fatal():
    # One bad path never fails the whole provider (its TOML would not load).
    assert sf.parse_paths(["relative/path", "/mnt/c/x.json"]) == ("/mnt/c/x.json",)


def test_windows_drive_paths_are_absolute_too():
    # A native-Windows install names its paths with a drive letter.
    paths = ["C:\\ProgramData\\x.json", "D:/y.json", "\\\\srv\\share\\z"]
    assert sf.parse_paths(paths) == tuple(paths)


def test_a_toml_provider_with_a_relative_start_path_still_loads():
    cfg = pconfig._config_from_toml(
        {"provider": {"name": "mycli"}, "classify": {"start_paths": ["nope", "/ok"]}}
    )
    assert cfg.start_paths == ("/ok",)


def test_plain_words_for_the_windows_drive():
    f = claude().start_failure(CLAUDE_POLICY_EIO)
    assert sf.short_reason(f) == "Windows drive not answering"
    assert "Windows drive isn't answering inside WSL" in sf.meaning(f)
    assert sf.fix(f) == (
        "This usually clears by itself; if it doesn't, close heavy programs or run "
        "`wsl --shutdown` from Windows and reopen MindFlock."
    )


# --------------------------------------------------------------------------- #
# Probing (never waits on a stalled stat)
# --------------------------------------------------------------------------- #
def test_probe_paths_reports_a_stall_without_waiting_for_it(monkeypatch):
    real = sf.os.stat
    stuck = threading.Event()

    def slow(path, *a, **k):
        if path == "/stalled":
            stuck.wait(60)  # waiting for it would be a minute
        return real(path, *a, **k)

    monkeypatch.setattr(sf.os, "stat", slow)
    t0 = time.monotonic()
    try:
        got = sf.probe_paths(["/stalled", "/"], timeout=0.3)
    finally:
        stuck.set()
    assert time.monotonic() - t0 < 10
    assert got["/stalled"] == ("stalled", "")
    assert got["/"] == ("ok", "")


def test_probe_paths_errors_and_absence(monkeypatch, tmp_path):
    def fail(path, *a, **k):
        raise OSError(5, "Input/output error")

    got = sf.probe_paths([str(tmp_path / "missing")], timeout=1)
    assert got[str(tmp_path / "missing")] == ("ok", "ENOENT")  # the drive answered
    monkeypatch.setattr(sf.os, "stat", fail)
    got = sf.probe_paths(["/x"], timeout=1)
    assert got["/x"] == ("error", "EIO")
    assert sf.probe_failing(*got["/x"]) is True
    assert sf.probe_failing("error", "EACCES") is False


# --------------------------------------------------------------------------- #
# mindflock doctor
# --------------------------------------------------------------------------- #
def test_doctor_is_silent_off_wsl(monkeypatch):
    monkeypatch.setattr(osenv, "os_kind", lambda: "linux")
    assert doctor.check_windows_drive() is None


def test_doctor_stats_provider_paths_and_reports_a_stalled_drive(monkeypatch):
    monkeypatch.setattr(osenv, "os_kind", lambda: "wsl")
    seen = []

    def fake_probe(paths, timeout):
        seen.extend(paths)
        return {p: ("stalled", "") for p in paths}

    monkeypatch.setattr(sf, "probe_paths", fake_probe)
    c = doctor.check_windows_drive()
    # The paths come from provider data (Claude's start_paths), not doctor.
    assert "/mnt/c/Program Files/ClaudeCode/managed-settings.json" in seen
    assert all(sf.windows_drive(p) for p in seen)
    assert c.status == "warn" and c.id == "windows-drive"
    assert "did not answer" in c.detail and "isn't answering inside WSL" in c.detail
    assert "wsl --shutdown" in c.fix


def test_doctor_ok_when_the_drive_answers(monkeypatch):
    monkeypatch.setattr(osenv, "os_kind", lambda: "wsl")
    monkeypatch.setattr(
        sf, "probe_paths", lambda paths, timeout: {p: ("ok", "ENOENT") for p in paths}
    )
    assert doctor.check_windows_drive().status == "ok"


def test_doctor_eio_is_a_warning(monkeypatch):
    monkeypatch.setattr(osenv, "os_kind", lambda: "wsl")
    monkeypatch.setattr(
        sf, "probe_paths", lambda paths, timeout: {p: ("error", "EIO") for p in paths}
    )
    c = doctor.check_windows_drive()
    assert c.status == "warn" and "answered with EIO" in c.detail


def test_doctor_registers_the_check():
    assert doctor.CHECKS_BY_ID["windows-drive"] is doctor.check_windows_drive
