"""Launch-line shapes a provider TOML can now say (PLAN.md #9 follow-ups).

* ``[launch] prompt_subcommand``: words right after the executable on the
  launch that carries the prompt (hermes ``chat``), nowhere else.
* ``{session}`` / ``{worktree}`` in ``[launch] env`` values: filled per
  session (jcode's ``JCODE_RUNTIME_DIR``, one daemon per session).
* ``[launch] args`` reach the provisioned launcher too (they used to stop at
  the plain launch line).
* ``[launch] session_id_flag``: MindFlock names a fresh session's id, and the
  launch command records it as it runs, so ``resume_id_flag`` has an id.

Every case also pins that a provider declaring none of them launches exactly
as before (the launch-parity goldens cover the bundled ones byte for byte).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import time

import pytest

from backend.providers import LaunchContext, launch_script, thread_markers
from backend.providers.config import (
    _config_from_toml,
    insert_subcommand,
    ready_on_screen,
    validate_session_id_flag,
)
from backend.providers.generic import GenericProvider

UUID = r"[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}"


@pytest.fixture(autouse=True)
def _scratch(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SEED_PROMPT_DIR", str(tmp_path / "seed"))
    monkeypatch.setenv("MINDFLOCK_THREAD_MARKER_DIR", str(tmp_path / "tm"))
    monkeypatch.setenv("MINDFLOCK_PROVIDERS_DIR", str(tmp_path / "prov"))
    monkeypatch.delenv("MINDFLOCK_PROVIDER_BIN_HX", raising=False)


def _prov(**launch) -> GenericProvider:
    raw = {"provider": {"name": "hx", "command": "hx --tui"}, "launch": launch}
    return GenericProvider(_config_from_toml(raw))


def _plain(p, **ctx) -> str:
    ctx.setdefault("program", "hx")
    ctx.setdefault("session_name", "s1")
    return p.build_launch_command(LaunchContext(**ctx))


# --------------------------------------------------------------------------- #
# prompt_subcommand
# --------------------------------------------------------------------------- #
SUB = dict(
    prompt_arg="--query={prompt}",
    prompt_subcommand="chat",
    skip_perms_flag="--yolo",
    resume_flag="--continue",
)


def test_subcommand_leads_the_prompt_launch_only():
    p = _prov(**SUB)
    first = _plain(p, prompt="fix it", skip_permissions=True)
    assert first.startswith("hx chat --tui --yolo --query=")
    resume = _plain(p, resume=True, prompt="fix it")
    head, _, fallback = resume.partition(" || ")
    assert head == "hx --tui --continue"
    assert "hx chat --tui --query=" in fallback  # the fresh fallback carries it
    assert _plain(p) == "hx --tui"  # no prompt: no subcommand


def test_subcommand_reaches_the_provisioned_launcher(tmp_path):
    from backend.session import provisioned

    spec = _prov(**SUB).launcher_spec()
    assert tuple(spec.prompt_subcommand) == ("chat",)
    text = open(
        provisioned.write_launcher(str(tmp_path), "do it", program="hx", spec=spec),
        encoding="utf-8",
    ).read()
    assert 'hx chat --tui --yolo --query="$(cat .mindflock_prompt.md)"' in text
    assert "hx --tui --yolo --continue" in text  # the resume chain: none
    assert "hx chat --tui --yolo --continue" not in text
    _, cmd = launch_script.launch_command("hx", "/p.md", spec=spec)
    assert cmd.startswith("hx chat --tui --query=")


def test_subcommand_keeps_a_binary_override(monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PROVIDER_BIN_HX", "/opt/hx/bin/hx")
    first = _plain(_prov(**SUB), prompt="p")
    assert first.startswith("/opt/hx/bin/hx chat --tui --query=")


def test_insert_subcommand():
    assert insert_subcommand("hermes --tui", ("chat",)) == "hermes chat --tui"
    assert insert_subcommand("hermes", ("chat",)) == "hermes chat"
    assert insert_subcommand("hermes --tui", ()) == "hermes --tui"


@pytest.mark.parametrize(
    "launch",
    [
        {"prompt_subcommand": "chat"},  # no prompt_arg: nothing to put it on
        {"prompt_arg": "{prompt}", "prompt_subcommand": "--chat"},
        {"prompt_arg": "{prompt}", "prompt_subcommand": ["a\nb"]},
    ],
)
def test_subcommand_validation(launch):
    with pytest.raises(ValueError):
        _config_from_toml({"provider": {"name": "x"}, "launch": launch})


# --------------------------------------------------------------------------- #
# {session} / {worktree} in [launch] env
# --------------------------------------------------------------------------- #
ENV = {"env": {"RT": "/tmp/mf rt-{session}", "WT": "{worktree}/x", "K": "v{x}"}}


def test_plain_launch_fills_the_placeholders():
    line = _plain(_prov(**ENV), session_name="s1", workdir="/w")
    assert line == "K='v{x}' RT='/tmp/mf rt-s1' WT=/w/x hx --tui"


def test_plain_relaunch_without_a_folder_reads_it_at_launch():
    """The relaunch path names no workdir; the pane starts in it."""
    line = _plain(_prov(**ENV), session_name="s1")
    assert 'WT="$PWD/x"' in line and "RT='/tmp/mf rt-s1'" in line


def test_the_launcher_expands_them_in_the_pane(tmp_path):
    """The provisioned launcher does not know the session's name: the shell
    asks tmux for the pane's own session (never a bare `tmux`)."""
    spec = _prov(**ENV).launcher_spec()
    word = launch_script.launch_program("hx", spec)
    assert '-t "$TMUX_PANE"' in word
    bindir = tmp_path / "bin"
    bindir.mkdir()
    fake = bindir / "tmux"
    fake.write_text('#!/bin/sh\necho "$*" >> "$LOG"\necho my-sess\n')
    fake.chmod(0o755)
    work = tmp_path / "w d"
    work.mkdir()
    out = subprocess.run(
        [
            "bash",
            "-c",
            word.replace("hx --tui", 'sh -c \'printf "%s|%s|%s" "$RT" "$WT" "$K"\''),
        ],
        cwd=str(work),
        env={
            "PATH": f"{bindir}:/usr/bin:/bin",
            "TMUX_PANE": "%7",
            "LOG": str(tmp_path / "log"),
        },
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert out == "/tmp/mf rt-my-sess|%s/x|v{x}" % work
    assert (tmp_path / "log").read_text().split() == [
        "display-message",
        "-p",
        "-t",
        "%7",
        "#S",
    ]


def test_no_placeholder_no_change():
    spec = _prov(env={"A": "b c"}).launcher_spec()
    assert launch_script.launch_program("hx", spec) == "A='b c' hx --tui"
    assert launch_script.runtime_env_assignments(
        {"A": "b c"}
    ) == launch_script.env_assignments({"A": "b c"})


# --------------------------------------------------------------------------- #
# [launch] args in the provisioned launcher
# --------------------------------------------------------------------------- #
def test_launch_args_reach_the_provisioned_launcher(tmp_path):
    from backend.session import provisioned

    p = _prov(args=["--fast", "a b"], no_update_args=["--no-update"])
    spec = p.launcher_spec()
    assert tuple(spec.fixed_args) == ("--no-update", "--fast", "a b")
    plain = _plain(p)
    text = open(
        provisioned.write_launcher(str(tmp_path), "", program="hx", spec=spec),
        encoding="utf-8",
    ).read()
    assert plain == "hx --tui --no-update --fast 'a b'"
    assert "hx --tui --no-update --fast '\"'\"'a b'\"'\"'" in text  # same order


# --------------------------------------------------------------------------- #
# session_id_flag: MindFlock names the session, the launch records it
# --------------------------------------------------------------------------- #
ID = dict(
    prompt_arg="{prompt}",
    prompt_separator=True,
    resume_flag="--continue",
    resume_id_flag="--resume {id}",
    session_id_flag="--session-id {id}",
)


def test_fresh_launch_names_the_session_and_records_it_when_it_runs(tmp_path):
    line = _plain(_prov(**ID), prompt="go")
    m = re.search(r"hx --tui --session-id (%s) -- " % UUID, line)
    assert m, line
    assert thread_markers.read("s1") == ""  # nothing yet: built, not run
    subprocess.run(["sh", "-c", line.split("; hx ")[0]], check=True)
    assert thread_markers.read("s1") == m.group(1)
    assert thread_markers.history("s1") == {m.group(1)}


def test_resume_uses_the_recorded_id_and_its_fallback_names_a_new_one():
    thread_markers.record("s1", "11111111-2222-3333-4444-555555555555")
    line = _plain(_prov(**ID), resume=True)
    by_id, _, fallback = line.partition(" || ")
    assert by_id == "hx --tui --resume 11111111-2222-3333-4444-555555555555"
    new = re.search(r"--session-id (%s)" % UUID, fallback).group(1)
    assert new != "11111111-2222-3333-4444-555555555555"
    assert fallback.index("s1.thread") < fallback.index("hx --tui --session-id")


def test_two_launches_two_ids():
    p = _prov(**ID)
    a = re.search(UUID, _plain(p)).group(0)
    b = re.search(UUID, _plain(p)).group(0)
    assert a != b


def test_record_shell_is_silent_and_safe(tmp_path, monkeypatch):
    assert thread_markers.record_shell("", "abcd-1234") == ""
    assert thread_markers.record_shell("s1", "bad id; rm -rf /") == ""
    monkeypatch.setenv("MINDFLOCK_THREAD_MARKER_DIR", "/proc/nope/never")
    sh = thread_markers.record_shell("s1", "abcd-1234")
    r = subprocess.run(["sh", "-c", sh + "; echo ok"], capture_output=True, text=True)
    assert r.stdout == "ok\n" and r.stderr == ""
    assert "'" not in sh  # fits inside a single-quoted sh -c


@pytest.mark.parametrize(
    "bad", ["--session-id", "--a {id} {id}", "--a {id}; rm", "--a={id} {x}", 5]
)
def test_session_id_flag_validation(bad):
    with pytest.raises(ValueError):
        validate_session_id_flag(bad)


def test_session_id_flag_accepts():
    assert validate_session_id_flag("--session-id {id}") == "--session-id {id}"
    assert validate_session_id_flag("--session-id={id}") == "--session-id={id}"
    assert validate_session_id_flag("") == ""


def test_absent_keys_change_nothing():
    p = _prov(prompt_arg="{prompt}", resume_flag="--continue")
    assert _plain(p) == "hx --tui"
    assert not re.search(UUID, _plain(p, prompt="x"))


# --------------------------------------------------------------------------- #
# ready_pattern read by Python (the queue's ready gate)
# --------------------------------------------------------------------------- #
def test_ready_on_screen_translates_posix_classes():
    pat = "^[[:alnum:]_-]*> ?$"
    assert ready_on_screen(pat, "Aider v0.86\nloading\ncode> ") is True
    assert ready_on_screen(pat, "Aider v0.86\nloading") is False
    assert ready_on_screen("", "x") is None
    assert ready_on_screen("^[[:space:]]+$", "a\n   \n") is True


@pytest.mark.skipif(shutil.which("grep") is None, reason="needs grep")
@pytest.mark.parametrize(
    "pat",
    ["^[[:alnum:]_-]*> ?$", "^❯ $", "[[:digit:]]+ tokens", "^[[:upper:]][[:lower:]]+:"],
)
def test_python_agrees_with_grep(pat):
    lines = ["code> ", "❯ ", "12 tokens", "Ready:", "nothing", "> x"]
    for line in lines:
        g = subprocess.run(
            ["grep", "-Eq", "-e", pat], input=line + "\n", text=True
        ).returncode
        assert ready_on_screen(pat, line) is (g == 0), (pat, line)


def test_env_for_fills_when_asked():
    cfg = _config_from_toml(
        {"provider": {"name": "x"}, "launch": {"env": {"A": "{session}:{worktree}"}}}
    )
    assert cfg.env_for() == {"A": "{session}:{worktree}"}
    assert cfg.env_for(session="s", worktree="/w") == {"A": "s:/w"}


def test_launch_line_parses_in_sh(tmp_path):
    line = _plain(_prov(**ID, **ENV), prompt="go", workdir="/w")
    r = subprocess.run(["sh", "-n", "-c", line], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
    assert os.environ.get("MINDFLOCK_THREAD_MARKER_DIR", "").startswith(str(tmp_path))


# --------------------------------------------------------------------------- #
# session_glob: the id read back from the CLI's own session files
# --------------------------------------------------------------------------- #
@pytest.fixture
def home(tmp_path, monkeypatch):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    return h


def _touch(path, mtime):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{}\n")
    os.utime(path, (mtime, mtime))
    return path


def test_reasonix_binds_the_newest_file_of_its_folder_since_launch(home):
    from backend import providers

    p = providers.get("reasonix")
    wt = "/w/repo:x"
    d = home / ".reasonix/projects/-w-repo-x/sessions"
    now = time.time()
    _touch(d / "20261201-old.jsonl", now - 3600)  # before this launch
    _touch(d / "20261209-mine.jsonl", now - 20)
    _touch(home / ".reasonix/projects/-other/sessions/z.jsonl", now)  # other folder
    p.record_thread("s1", wt, now - 30)
    assert thread_markers.read("s1") == "20261209-mine"


def test_bound_once_and_never_to_a_claimed_id(home):
    from backend import providers

    p = providers.get("reasonix")
    d = home / ".reasonix/projects/-w/sessions"
    now = time.time()
    _touch(d / "aaaa.jsonl", now - 10)
    thread_markers.record("sibling", "bbbb")
    _touch(d / "bbbb.jsonl", now - 5)  # newer, but a sibling's
    p.record_thread("s1", "/w", now - 30)
    assert thread_markers.read("s1") == "aaaa"
    _touch(d / "cccc.jsonl", now)  # a newer unclaimed file: kept as recorded
    p.record_thread("s1", "/w", now - 30)
    assert thread_markers.read("s1") == "aaaa"


def test_nothing_since_launch_records_nothing(home):
    from backend import providers

    p = providers.get("reasonix")
    _touch(home / ".reasonix/projects/-w/sessions/a.jsonl", time.time() - 600)
    p.record_thread("s1", "/w", time.time())
    assert thread_markers.read("s1") == ""


def test_auggie_slug_drops_the_leading_dash(home):
    from backend import providers

    cfg = providers.get("auggie").cfg
    f = _touch(
        home / ".augment/sessions-v2/--home-me-repo--/0193abcd-ef.jsonl", time.time()
    )
    assert cfg.session_files("/home/me/repo") == [str(f)]
    assert cfg.thread_id_from(str(f)) == "0193abcd-ef"


def test_glob_metacharacters_in_the_folder_are_literal(home):
    cfg = _config_from_toml(
        {
            "provider": {"name": "x"},
            "launch": {"session_glob": "~/s/{cwd_dashed}/*.json"},
        }
    )
    _touch(home / "s/-w-a[1]/id1.json", time.time())
    _touch(home / "s/-w-a1/id2.json", time.time())
    assert [os.path.basename(f) for f in cfg.session_files("/w/a[1]")] == ["id1.json"]


def test_id_pattern_picks_the_group():
    cfg = _config_from_toml(
        {
            "provider": {"name": "x"},
            "launch": {
                "session_glob": "~/s/*.json",
                "session_id_pattern": r"^session-(\w+)\.json$",
            },
        }
    )
    assert cfg.thread_id_from("/x/session-abc123.json") == "abc123"
    assert cfg.thread_id_from("/x/other.json") == ""


@pytest.mark.parametrize(
    "launch",
    [
        {"session_glob": "relative/*.json"},
        {"session_glob": "~/a/../b/*.json"},
        {"session_glob": "~/a\n/*.json"},
        {"session_glob": "~/a/*.json", "session_id_pattern": "no-group"},
        {"session_glob": "~/a/*.json", "session_id_pattern": "(unclosed"},
    ],
)
def test_glob_validation(launch):
    with pytest.raises(ValueError):
        _config_from_toml({"provider": {"name": "x"}, "launch": launch})


def test_a_provider_without_a_glob_records_nothing(home):
    _prov(resume_id_flag="--resume {id}").record_thread("s1", "/w", 0)
    assert thread_markers.read("s1") == ""
