"""Startup update prompts kept off the first Enter, for the CLIs where one was
seen live (2026-12-09, against a mock model in a private tmux server):

* codex 0.164.0 installed through npm shows "Update available" with
  "1. Update now (runs `npm install -g @openai/codex`)" preselected and
  "enter continue"; ``-c check_for_update_on_startup=false`` and it never
  shows.
* aider 0.86.2, first run of a version: ``--yes-always`` answers "what's
  new?" with yes and opens a browser at the release notes; without it the
  question waits for input. ``--no-show-release-notes`` and it never asks;
  ``--no-check-update`` keeps "Run pip install?" (an upgrade-and-exit under
  ``--yes-always``) away the same way.

Plus opencode's ``--session <id>`` (``opencode --help``, 1.17.15) as its
resume-by-id flag.
"""

from __future__ import annotations

import pytest

from backend import providers
from backend.providers import LaunchContext
from backend.providers.launch_script import unless_start_failed

CODEX_OFF = ("-c", "check_for_update_on_startup=false")
AIDER_OFF = ("--no-check-update", "--no-show-release-notes")
KILL = "if [ $? -eq 137 ]; then (exit 137); else %s; fi"


@pytest.fixture(autouse=True)
def _isolate(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SEED_PROMPT_DIR", str(tmp_path / "seed"))
    monkeypatch.setenv("MINDFLOCK_THREAD_MARKER_DIR", str(tmp_path / "threads"))
    for name in ("CODEX", "AIDER", "OPENCODE"):
        monkeypatch.delenv("MINDFLOCK_PROVIDER_BIN_" + name, raising=False)


@pytest.mark.parametrize("name,off", [("codex", CODEX_OFF), ("aider", AIDER_OFF)])
def test_declared_and_in_the_launcher_vocabulary(name, off):
    p = providers.get(name)
    assert tuple(p.cfg.no_update_args) == off
    assert tuple(p.launcher_spec().fixed_args) == off


@pytest.mark.parametrize("name,off", [("codex", CODEX_OFF), ("aider", AIDER_OFF)])
def test_every_launch_of_the_chain_carries_it(name, off):
    """Fresh, skip-permissions and every command of a resume chain: an update
    prompt can show on a relaunch as easily as on the first start."""
    p = providers.get(name)
    lead = "%s %s" % (name, " ".join(off))
    for ctx in (
        LaunchContext(program=name),
        LaunchContext(program=name, skip_permissions=True),
        LaunchContext(program=name, resume=True),
    ):
        cmd = p.build_launch_command(ctx)
        parts = [part for part in cmd.split(" || ")]
        assert all(lead in part for part in parts), cmd


def test_codex_switch_precedes_the_resume_subcommand():
    """-c is a global option: it must come before `resume`, never after."""
    cmd = providers.get("codex").build_launch_command(
        LaunchContext(program="codex", resume=True)
    )
    assert cmd.startswith("codex -c check_for_update_on_startup=false resume --last")


def test_opencode_resumes_by_a_recorded_session_id():
    from backend.providers import thread_markers

    p = providers.get("opencode")
    assert p.cfg.resume_id_flag == "--session {id}"
    env = "OPENCODE_DISABLE_AUTOUPDATE=true "
    # No id recorded: the bulk --continue, as before.
    bulk = p.build_launch_command(
        LaunchContext(program="opencode", resume=True, session_name="mindflock_w")
    )
    assert bulk.startswith(env + "opencode --continue || ")
    thread_markers.record("mindflock_w", "ses_7")
    by_id = p.build_launch_command(
        LaunchContext(program="opencode", resume=True, session_name="mindflock_w")
    )
    # opencode declares start failures: its fresh fallback asks first.
    assert by_id == "%sopencode --session ses_7 || %s" % (
        env,
        KILL % unless_start_failed(env + "opencode"),
    )
