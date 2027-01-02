"""Shared test fixtures for the ticket-ingestion-pipeline test suite."""

import os
import subprocess
import sys
import tempfile
import warnings
from pathlib import Path

# No boot-time model warm-up under the suite: a daemon thread left by one
# app's lifespan would load a model into a later test's cache.
os.environ.setdefault("MINDFLOCK_VOICE_WARM", "0")
# No agent scopes (systemd-run) and no gitnexus shim in launch strings: tests
# pin those strings, and must never start a real systemd scope. The tests of
# backend.providers.agent_limits turn them back on with fakes.
os.environ.setdefault("MINDFLOCK_AGENT_SCOPE", "0")
os.environ.setdefault("MINDFLOCK_GITNEXUS_GATE", "0")
# Sessions run in tmux whatever this machine's own setting says (a herdr test
# sets it for itself).
os.environ["MINDFLOCK_MULTIPLEXER"] = "tmux"
# No heavy-job gate config written by a launch, and no hook rewriting a
# command (backend.providers.agent_limits / _tool_hook_src): the tests of the
# gate turn it back on with a tmp run dir.
os.environ.setdefault("MINDFLOCK_HEAVY_GATE", "0")
# `mindflock` commands with no --port look for a server on 8765 and then on
# the ports MindFlock server processes listen on (backend.client.discover):
# under the suite that scan would find the owner's REAL server. The tests of
# the scan turn it back on with a fake process list.
os.environ.setdefault("MINDFLOCK_DISCOVER_SCAN", "0")
# run.main() lowers the SERVER's oom_score_adj; under pytest that process is
# the test runner, which must stay killable.
os.environ.setdefault("MINDFLOCK_SERVER_OOM_PROTECT", "0")
# No automatic dependency install in a session worktree a test creates (a
# fixture repo with a lockfile would run uv / npm for real). The tests of
# backend.worktree_prepare turn it back on.
os.environ.setdefault("MINDFLOCK_WORKTREE_DEPS", "0")

import pytest

# psutil decides which platform it is on ONCE, at its first import. Several
# tests fake ``os.name = "nt"`` and then reach a lazy ``import psutil``
# (memory_pressure, winmux): when that was psutil's first import in a worker
# process it came up half-Windows (WINDOWS and LINUX both true, the Linux
# backend loaded) and every later ``psutil.Process(pid)`` in that process
# raised ``create_time() got an unexpected keyword argument 'fast_only'`` —
# seven winmux tests and two others, in whichever worker drew that order
# (4 workers: none; 5 workers: ten). Imported here, it is always the real one.
try:
    import psutil  # noqa: F401
except ImportError:  # pragma: no cover — an optional dependency somewhere
    pass

# Make the unified ``backend`` package (at the repo root, not pip-installed)
# importable under a plain ``pytest`` / ``uv run pytest`` invocation, so the
# engine parity tests and the pipeline tests run from one environment without a
# bespoke PYTHONPATH.
_REPO_ROOT = Path(__file__).resolve().parent.parent
for _p in (_REPO_ROOT,):
    _ps = str(_p)
    if _p.is_dir() and _ps not in sys.path:
        sys.path.insert(0, _ps)

# Point extension discovery at an EMPTY directory before anything can import
# backend.web.server. Discovery runs once at server import (register_addons at
# module scope), so this cannot be a fixture: by the time any fixture runs, the
# first ``from backend.web import server`` in a collected module has already
# scanned — and without this it would execute whatever the developer keeps in
# their real ``~/.mindflock/extensions/``. setdefault, not overwrite, so a run
# that deliberately targets a fixture tree can still export its own. Ad-hoc
# TestClient scripts need the same var set alongside MINDFLOCK_SETTINGS_FILE.
#
# The folder is this process's own: it goes when the process exits, and a
# run that crashed leaves it for the next run's sweep (core.made_by_us: the
# name carries the pid, so only a folder whose process is gone goes; 1,995
# of them had piled up on one machine before).
if "MINDFLOCK_EXTENSIONS_DIR" not in os.environ:
    import atexit as _atexit
    import shutil as _shutil

    from backend.web.core import made_by_us as _made_by_us

    # A person started this run: it sweeps its own kind's crashed runs.
    _made_by_us.sweep_temp((_made_by_us.TEST,), pressed=True)
    _ext = tempfile.mkdtemp(prefix=_made_by_us.temp_name("mindflock-test-extensions-"))
    _atexit.register(_shutil.rmtree, _ext, True)
    os.environ["MINDFLOCK_EXTENSIONS_DIR"] = _ext
# The pipeline's repo root (``state.json``, ``automation_here.json``, the
# pipeline lock) resolves ``$MINDFLOCK_REPO_ROOT`` first — and the live server
# exports it into every agent shell, naming the owner's REAL checkout. The
# ingestion controller reads it once, at server import (before any fixture),
# so a status read in any TestClient test wrote the real hand-over file. Drop
# it here, at import, like CI never sets it; tests that need it set their own.
os.environ.pop("MINDFLOCK_REPO_ROOT", None)

# Every variable that points ``git`` at a repository, index, object store, ref
# namespace or config OTHER than the one its cwd / ``-C`` names.
_GIT_REDIRECT_VARS = (
    "GIT_DIR",
    "GIT_WORK_TREE",
    "GIT_INDEX_FILE",
    "GIT_OBJECT_DIRECTORY",
    "GIT_ALTERNATE_OBJECT_DIRECTORIES",
    "GIT_COMMON_DIR",
    "GIT_NAMESPACE",
    "GIT_QUARANTINE_PATH",
    "GIT_PREFIX",
    "GIT_TEMPLATE_DIR",
    "GIT_CONFIG",
    "GIT_CONFIG_PARAMETERS",
)


def _scrub_git_env(environ):
    """Drop every git-redirecting variable from *environ* (a mapping)."""
    for var in _GIT_REDIRECT_VARS:
        environ.pop(var, None)
    # GIT_CONFIG_COUNT=n is read together with GIT_CONFIG_KEY_i/VALUE_i.
    count = environ.pop("GIT_CONFIG_COUNT", "")
    if count.isdigit():
        for i in range(int(count)):
            environ.pop("GIT_CONFIG_KEY_{}".format(i), None)
            environ.pop("GIT_CONFIG_VALUE_{}".format(i), None)


# Scrub them from the PROCESS env now, at import of the root conftest — before
# collection, before any test module is imported, before any session fixture.
# A git hook runs with these exported: a pre-commit hook in a linked worktree
# gets GIT_DIR=<app>/.git/worktrees/<name> and an absolute GIT_INDEX_FILE, so a
# suite launched from the local ``run-tests`` hook inherits them. The per-test
# scrub in ``_isolate_git_config`` comes too late for anything that captured or
# used os.environ earlier — test_flight_triggers built its git env with
# ``dict(os.environ, ...)`` at module import, so its ``git -C <tmp> init``
# re-initialised the REAL repo (``core.bare = true`` in the shared .git/config,
# or ``core.worktree = <tmp>/upstream``) and its ``git add -A`` rewrote the
# committing worktree's index to the tmp repo's one file (``a.txt``). Both
# scrubs stay: this one covers import/collection/session scope, the per-test
# one covers a test or fixture that set its own.
# GIT_CEILING_DIRECTORIES / GIT_DISCOVERY_ACROSS_FILESYSTEM are left alone: they
# only ever NARROW repo discovery, and git hooks do not set them.
_scrub_git_env(os.environ)

# The person's real home, read once before any test points HOME elsewhere:
# what _no_real_transcripts keeps every test out of.
_REAL_HOME = os.path.realpath(os.path.expanduser("~"))


def pytest_addoption(parser):
    parser.addoption(
        "--record-ids",
        metavar="FILE",
        default=None,
        help="write the node id of every collected test to FILE (CI's parts: "
        "scripts/check_parts.py verify proves they ran the suite exactly once)",
    )


def pytest_collection_finish(session):
    path = session.config.getoption("--record-ids")
    if not path:
        return
    # Under xdist every worker collects the same ids; one of them writes.
    worker = getattr(session.config, "workerinput", {}).get("workerid")
    if worker not in (None, "gw0"):
        return
    Path(path).write_text("".join(item.nodeid + "\n" for item in session.items))


@pytest.fixture(autouse=True)
def _multiplexer_asked_afresh():
    """backend.muxchoice keeps its answer for the life of a process; a test
    that sets MINDFLOCK_MULTIPLEXER (or fakes what is installed) gets a fresh
    one, and leaves none behind for the next test."""
    from backend import muxchoice

    muxchoice.reset()
    yield
    muxchoice.reset()


#: The person's folders no launch a test builds may name: MindFlock's and
#: Claude Code's state under the real home. The checkout under test and its
#: interpreter may sit under one of them (a MindFlock worktree is under
#: ~/.mindflock/worktrees), so those are allowed first.
_REAL_STATE = tuple(
    os.path.join(_REAL_HOME, n)
    for n in (
        ".mindflock-assistant",
        ".mindflock",
        "MindFlock",
        ".claude.json",
        ".claude",
    )
)
_ALLOWED_UNDER = tuple(
    sorted(
        {
            os.path.realpath(str(Path(__file__).resolve().parents[1])),
            str(Path(__file__).resolve().parents[1]),
            os.path.realpath(sys.prefix),
            sys.prefix,
            os.path.dirname(os.path.realpath(sys.executable)),
            os.path.dirname(sys.executable),
        },
        key=len,
        reverse=True,
    )
)


def names_real_folder(text: str) -> str:
    """The person's real MindFlock or Claude folder that ``text`` (a launch
    line or script) names, or "". Paths in the checkout under test and its
    interpreter are allowed."""
    for ok in _ALLOWED_UNDER:
        text = text.replace(ok, "<allowed>")
    for real in _REAL_STATE:
        i = text.find(real)
        while i != -1:
            after = text[i + len(real) : i + len(real) + 1]
            if after in ("", "/", "'", '"', " ", ";", "\n", ":", ")"):
                return real
            i = text.find(real, i + 1)
    return ""


#: What :func:`_launches_name_no_real_folder` found in the running test.
_LAUNCH_HITS: list = []


@pytest.fixture(autouse=True)
def _launches_name_no_real_folder(monkeypatch):
    """A test fails when a launch it starts names one of the person's real
    MindFlock or Claude folders (:func:`names_real_folder`). A test's real
    agent once ran ``rm -f ~/.mindflock-assistant/.exit-markers/…`` in the
    person's home.

    Checked at the one door each kind goes through, whoever built it and
    under whatever name it was imported (no name is rebound):

    * a line tmux is given: every tmux argv passes ``mux._check`` (``mux.run``
      and ``mux.popen``, so ``proc.run_capped``, the command executor and the
      Windows session host too), or ``osflags.tmux_run`` / ``tmux_exec``,
      which run tmux without the session engine on POSIX (the heavy slot,
      the ticket pipeline's PR runner);
    * the script a provisioned launch writes: ``scratch.write`` of the
      launcher file (``provisioned.write_launcher``'s one write).

    Such a launch is refused there (it never runs, the script is never
    written) and the test fails at its end."""
    bad = _LAUNCH_HITS
    bad.clear()
    try:
        from backend import osflags as _osflags
        from backend.session import mux as _mux
        from backend.session import provisioned as _provisioned
        from backend.session import scratch as _scratch
    except Exception:  # noqa: BLE001 — nothing to guard without them
        yield
        return
    check = _mux._check
    write = _scratch.write
    launcher = _provisioned.LAUNCHER_BASENAME

    def _check(argv):
        check(argv)
        line = " ".join(str(a) for a in argv)
        hit = names_real_folder(line)
        if hit:
            bad.append("tmux was given %s: %s" % (hit, line))
            raise RuntimeError("test isolation: tmux was given " + hit)

    def _write(path, text, *a, **k):
        if Path(path).name == launcher:
            hit = names_real_folder(str(text))
            if hit:
                bad.append("launcher %s names %s" % (path, hit))
                raise RuntimeError("test isolation: a launcher names " + hit)
        return write(path, text, *a, **k)

    tmux_run, tmux_exec = _osflags.tmux_run, _osflags.tmux_exec

    def _tmux_run(argv, *a, **k):
        _check(list(argv))
        return tmux_run(argv, *a, **k)

    async def _tmux_exec(*argv, **k):
        _check(list(argv))
        return await tmux_exec(*argv, **k)

    monkeypatch.setattr(_mux, "_check", _check)
    monkeypatch.setattr(_osflags, "tmux_run", _tmux_run)
    monkeypatch.setattr(_osflags, "tmux_exec", _tmux_exec)
    monkeypatch.setattr(_scratch, "write", _write)
    yield
    if bad:
        pytest.fail("\n".join(bad[:5]), pytrace=False)


@pytest.fixture(autouse=True)
def _redirect_tempfiles(tmp_path, monkeypatch):
    """Keep every test's real filesystem writes inside pytest's ``tmp_path``.

    Several pipeline paths write real files (e.g. ``ClaudeCodeRunner.invoke``
    writes a prompt ``.md``). Without this the suite accretes stray files — and
    the ingestion pipeline's testmon refresher runs the full suite on every
    start, so they accumulate forever. We (1) point ``tempfile`` at ``tmp_path``
    and (2) point ``MINDFLOCK_ASSISTANT_DIR`` (prompts, pricing/usage caches, exit
    markers, scroll-speed, etc.) at ``tmp_path`` so both land in auto-cleaned space.
    """
    monkeypatch.setattr(tempfile, "tempdir", str(tmp_path))
    # A suite run from INSIDE a MindFlock session inherits the server's own
    # ``UVICORN_PORT`` / ``PORT`` (``run.py`` exports them so the MCP attach
    # finds its server), and every test that reads "this server's port"
    # without setting it then answers with that server's port instead of the
    # default: two tests failed on :9000 and nowhere else. CI has neither set.
    monkeypatch.delenv("UVICORN_PORT", raising=False)
    monkeypatch.delenv("PORT", raising=False)
    # The same for the server port every session's env carries for
    # `mindflock agent` (backend.web.core.ports.env_for): a test must never
    # reach the live server through it.
    monkeypatch.delenv("MINDFLOCK_AGENT_SERVER_PORT", raising=False)
    monkeypatch.setenv("MINDFLOCK_ASSISTANT_DIR", str(tmp_path / "assistant"))
    # ...but the Assistant module reads that once, at import, and the To-do
    # store resolves todos.json through its ASSIST_TODOS: without this, any
    # test that raises a To-do (a setup approval, an add_todo) wrote it into
    # the person's REAL ~/.mindflock-assistant/todos.json. Same folder.
    try:
        from backend.web.addons import assistant as _assistant

        _adir = tmp_path / "assistant"
        monkeypatch.setattr(_assistant, "ASSIST_DIR", _adir)
        monkeypatch.setattr(_assistant, "ASSIST_TODOS", _adir / "todos.json")
        monkeypatch.setattr(_assistant, "ASSIST_CLAUDE_MD", _adir / "CLAUDE.md")
        monkeypatch.setattr(
            _assistant, "ASSIST_USER_MD", _adir / "user_instructions.md"
        )
    except Exception:  # noqa: BLE001 — import is best-effort here
        pass
    # Exit markers (core.terminal): the launch line of every session runs
    # ``rm -f <marker>; …; echo $? > <marker>``, and the folder is fixed at
    # import from the REAL home (~/.mindflock-assistant/.exit-markers), not
    # from MINDFLOCK_ASSISTANT_DIR: every test that built a launch named the
    # person's real folder, and a real agent a test started wrote there. A
    # test that points it elsewhere itself still wins.
    _markers = tmp_path / "assistant" / ".exit-markers"
    monkeypatch.setenv("MINDFLOCK_EXIT_MARKER_DIR", str(_markers))
    try:
        from backend.web.core import terminal as _terminal

        monkeypatch.setattr(_terminal, "_EXIT_MARKER_DIR", _markers)
    except Exception:  # noqa: BLE001 — import is best-effort here
        pass
    # Point Claude pre-trust seeding (providers.claude.pre_trust_workdir, F2)
    # at a per-test file so no test can ever read or write the user's real
    # ``~/.claude.json``.
    monkeypatch.setenv("MINDFLOCK_CLAUDE_JSON", str(tmp_path / "claude-user.json"))
    # The helper guard (providers.claude.helper_skip_reason) reads the login's
    # expiry before every helper run: no test may read the real ~/.claude or
    # keychain through it, so every test sees "no stored login" unless it
    # restores the real reader (tests/unit/test_helper_no_renew.py).
    try:
        from backend.providers import claude as _claude_mod

        monkeypatch.setattr(
            _claude_mod, "claude_login_expiry", lambda env=None: (False, None)
        )
    except Exception:  # noqa: BLE001 — import is best-effort here
        pass
    # Point the user settings store (``~/.mindflock/settings.json``) at a per-test
    # tmp path so (a) no test reads or writes the real user store, and (b) the
    # settings layer stays empty for config-parsing tests unless a test
    # explicitly populates it — keeping config.toml-only behaviour deterministic.
    monkeypatch.setenv(
        "MINDFLOCK_SETTINGS_FILE", str(tmp_path / "mindflock" / "settings.json")
    )
    # Point the O4 port-block allocation store (``~/.mindflock/ports.json``) at a
    # per-test tmp file — create_instance allocates a block for every session,
    # so any test that creates one would otherwise write the real user store.
    monkeypatch.setenv(
        "MINDFLOCK_PORTS_FILE", str(tmp_path / "mindflock" / "ports.json")
    )
    # Open work (core.work_open, wave 1.28): every session's branch until done.
    monkeypatch.setenv(
        "MINDFLOCK_WORK_OPEN_FILE", str(tmp_path / "mindflock" / "work_open.json")
    )
    # What each session is about (core.session_topics): records and the
    # person's corrections, per test, never the real store.
    monkeypatch.setenv(
        "MINDFLOCK_TOPICS_FILE", str(tmp_path / "mindflock" / "session_topics.json")
    )
    try:
        from backend.web.core import session_topics as _session_topics

        _session_topics.reset()
    except Exception:  # noqa: BLE001 — import is best-effort here
        pass
    # Long commands (core.long_commands): what was announced / left.
    monkeypatch.setenv(
        "MINDFLOCK_LONG_COMMANDS_FILE",
        str(tmp_path / "mindflock" / "long_commands.json"),
    )
    # Quiet sessions (core.quiet_sessions): the to-do / follow-up check
    # creators mark what they start; a per-test file keeps one test's mark
    # from reaching the next (or the real store).
    monkeypatch.setenv(
        "MINDFLOCK_QUIET_SESSIONS_FILE",
        str(tmp_path / "mindflock" / "quiet_sessions.json"),
    )
    # Ending a session (core.session_teardown): the journal goes to a
    # per-test file, and every teardown runs in the caller's thread, so a
    # test can look at what a close left as soon as the route answers. The
    # teardown's own tests turn INLINE off again. Nothing pending or failed
    # carries over from the test before.
    monkeypatch.setenv(
        "MINDFLOCK_TEARDOWNS_FILE", str(tmp_path / "mindflock" / "teardowns.json")
    )
    try:
        from backend.web.core import session_teardown as _session_teardown

        monkeypatch.setattr(_session_teardown, "INLINE", True)
        monkeypatch.setattr(_session_teardown, "BACKOFF_S", (0.0, 0.0))
        _session_teardown.ENDING.clear()
        _session_teardown._FAILED.clear()
    except Exception:  # noqa: BLE001 — import is best-effort here
        pass
    # Peer links (``~/.mindflock/peer``): identity key, links, shared folders.
    # The engine and the shell pane consult the peer root on every launch.
    monkeypatch.setenv("MINDFLOCK_PEER_HOME", str(tmp_path / "mindflock" / "peer"))
    # The ticket pipeline spaces its automatic launches a minute apart
    # (session_runner._wait_for_launch_room); a suite launching many sessions
    # in one process would sit out that minute between tests. The pacing tests
    # set it themselves.
    monkeypatch.setenv("MINDFLOCK_LAUNCH_SPACING", "0")
    # Point the Verify test-plan store (``~/.mindflock/test_plans.json``) at a
    # per-test tmp file. This one is not merely hygiene: the lifespan registers
    # ``_test_plans_due_loop``, which does its first pass *immediately* (work
    # first, sleep after), so every ``with TestClient(server.app)`` in the suite
    # would otherwise read the developer's real plans — and, for any plan whose
    # branch had reached the live branch, write ``state="due"`` back to that real
    # file and fire a real ntfy push at their phone.
    monkeypatch.setenv(
        "MINDFLOCK_TEST_PLANS_FILE", str(tmp_path / "mindflock" / "test_plans.json")
    )
    # The autopilot store, for the same reason as the rest: server code that
    # consults _autopilot.get() (the turn-end announcement gate does) must read
    # an empty per-test store, never the developer's live ~/.mindflock/
    # autopilot.json — a real armed run on this machine would silently gate a
    # test's events. Tests that fake their own store re-set this themselves.
    monkeypatch.setenv(
        "MINDFLOCK_AUTOPILOT_FILE", str(tmp_path / "mindflock" / "autopilot.json")
    )
    # The prompt queue (``~/.mindflock/prompt_queues.json``): a team run nudges
    # and hands fix prompts to its members through it, and a live server's
    # drain loop rewrites (and prunes) the real file — a test enqueuing there
    # races the owner's own queued prompts.
    monkeypatch.setenv(
        "MINDFLOCK_PROMPT_QUEUE_FILE",
        str(tmp_path / "mindflock" / "prompt_queues.json"),
    )
    # The sleep records (``~/.mindflock/sleeping.json``, core.sleep): every
    # row reads them, and _ensure_agent_session RESUMES a session they name —
    # a real record must never steer a test, nor a test write one.
    monkeypatch.setenv(
        "MINDFLOCK_SLEEP_FILE", str(tmp_path / "mindflock" / "sleeping.json")
    )
    # Running by itself's stops (``~/.mindflock/unattended_stopped.json``,
    # core.unattended): every row reads its turn-end mark (stops_at_turn_end).
    monkeypatch.setenv(
        "MINDFLOCK_UNATTENDED_STOPPED_FILE",
        str(tmp_path / "mindflock" / "unattended_stopped.json"),
    )
    # The auto-close records (``~/.mindflock/auto_close.json``, core.
    # auto_close): every agent-spawned row reads them (Keep open, orphans).
    monkeypatch.setenv(
        "MINDFLOCK_AUTO_CLOSE_FILE", str(tmp_path / "mindflock" / "auto_close.json")
    )
    # Measured runs of scheduled jobs (``~/.mindflock/job_usage.json``,
    # core.job_usage): every template / route start opens one.
    monkeypatch.setenv(
        "MINDFLOCK_JOB_USAGE_FILE", str(tmp_path / "mindflock" / "job_usage.json")
    )
    # Favorite sessions (``~/.mindflock/favorites.json``, core.favorites):
    # every row reads them.
    monkeypatch.setenv(
        "MINDFLOCK_FAVORITES_FILE", str(tmp_path / "mindflock" / "favorites.json")
    )
    # The idea backlog (``~/.mindflock/ideas.json``, core.idea_backlog).
    monkeypatch.setenv(
        "MINDFLOCK_IDEAS_FILE", str(tmp_path / "mindflock" / "ideas.json")
    )
    # Where sessions another device started came from (``~/.mindflock/
    # remote_origin.json``, core.remote_origin): every row reads it.
    monkeypatch.setenv(
        "MINDFLOCK_REMOTE_ORIGIN_FILE",
        str(tmp_path / "mindflock" / "remote_origin.json"),
    )
    # Placement (docs/placement.md): this device's Auto settings and per-repo
    # rules, and the decision log every placed create and move writes to.
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_FILE", str(tmp_path / "mindflock" / "placement.json")
    )
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_LOG", str(tmp_path / "mindflock" / "placement_log.jsonl")
    )
    # Moves under way (core.placement_handoff), persisted for a restart.
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_MOVES_FILE",
        str(tmp_path / "mindflock" / "placement_moves.json"),
    )
    # Memory episodes (core.memory_episode): the open one and the recent ones.
    monkeypatch.setenv(
        "MINDFLOCK_MEMORY_EPISODES_FILE",
        str(tmp_path / "mindflock" / "memory_episodes.json"),
    )
    try:
        from backend.web.core import memory_episode as _memory_episode

        _memory_episode._reset_for_tests()
    except Exception:  # noqa: BLE001 — import is best-effort here
        pass
    # The decision log fair share and placement share (core.fair_share).
    monkeypatch.setenv(
        "MINDFLOCK_SCHEDULER_LOG", str(tmp_path / "mindflock" / "scheduler.jsonl")
    )
    # The held-offline records (``~/.mindflock/held.json``, core.held): every
    # row reads them and _ensure_agent_session REFUSES a session they name.
    monkeypatch.setenv("MINDFLOCK_HELD_FILE", str(tmp_path / "mindflock" / "held.json"))
    # MindFlock's own memory record (core.self_watch: who acts for the
    # machine, the person's choices about shared servers, their restarts).
    monkeypatch.setenv(
        "MINDFLOCK_SELF_WATCH_FILE", str(tmp_path / "mindflock" / "self_watch.json")
    )
    # The first prompts kept until an agent is proven started
    # (core.start_guard): a launch in a test must never write the owner's
    # real file, nor inherit another test's in-memory start records.
    monkeypatch.setenv(
        "MINDFLOCK_START_SEEDS_FILE", str(tmp_path / "mindflock" / "start_seeds.json")
    )
    from backend.web.core import start_guard as _start_guard

    _start_guard._reset_for_tests()
    # Usage-limit holds kept across a restart (core.limit_holds): a server
    # booted in a test reads and writes a per-test file, starting empty.
    monkeypatch.setenv(
        "MINDFLOCK_LIMIT_HOLDS_FILE", str(tmp_path / "mindflock" / "limit_holds.json")
    )
    from backend.web.core import limit_holds as _limit_holds

    _limit_holds._reset_for_tests()
    # Paired phones (core.mobile_access): their hashed sign-ins and names —
    # a pairing test must never add a phone to the owner's real list.
    monkeypatch.setenv(
        "MINDFLOCK_PHONES_FILE", str(tmp_path / "mindflock" / "phones.json")
    )
    # The Diff tab's review notes and the PR watch are per-session stores that
    # a session delete / rename reaches: never the owner's real ones.
    monkeypatch.setenv(
        "MINDFLOCK_SSH_DEVICES_FILE", str(tmp_path / "mindflock" / "ssh_devices.json")
    )
    monkeypatch.setenv(
        "MINDFLOCK_REVIEW_NOTES_FILE", str(tmp_path / "mindflock" / "review_notes.json")
    )
    # Hand edits waiting to be told to the agent (core.hand_edits) and the
    # ticket each session came from (core.session_tickets).
    monkeypatch.setenv(
        "MINDFLOCK_HAND_EDITS_FILE", str(tmp_path / "mindflock" / "hand_edits.json")
    )
    monkeypatch.setenv(
        "MINDFLOCK_SESSION_TICKETS_FILE",
        str(tmp_path / "mindflock" / "session_tickets.json"),
    )
    monkeypatch.setenv(
        "MINDFLOCK_PR_WATCH_FILE", str(tmp_path / "mindflock" / "pr_watch.json")
    )
    # The "Couldn't do" list (core.couldnt_do): a failed report_result in a
    # test adds an item — never to the owner's real list.
    monkeypatch.setenv(
        "MINDFLOCK_COULDNT_DO_FILE", str(tmp_path / "mindflock" / "couldnt_do.json")
    )
    # The Router window's history (core.prompt_router): never the real one.
    monkeypatch.setenv(
        "MINDFLOCK_ROUTER_FILE", str(tmp_path / "mindflock" / "router.json")
    )
    # Home's thread (core.home): never the real one.
    monkeypatch.setenv("MINDFLOCK_HOME_FILE", str(tmp_path / "mindflock" / "home.json"))
    # Start right's notes kept per repository (core.start_right).
    monkeypatch.setenv(
        "MINDFLOCK_START_RIGHT_FILE", str(tmp_path / "mindflock" / "start_right.json")
    )
    # Projects (core.projects): never the real store, and no board left
    # over from another test.
    monkeypatch.setenv(
        "MINDFLOCK_PROJECTS_FILE", str(tmp_path / "mindflock" / "projects.json")
    )
    from backend.web.core import projects as _projects_store

    _projects_store._reset_for_tests()
    # Unattended runs that didn't succeed (core.unattended): a test's alert
    # must never land in, or be read from, the owner's real store.
    monkeypatch.setenv(
        "MINDFLOCK_UNATTENDED_FILE", str(tmp_path / "mindflock" / "unattended.json")
    )
    # The person's guard hooks (and, beside it, their last runs): a test's
    # hooks must never land in, or run from, the owner's real config.
    monkeypatch.setenv(
        "MINDFLOCK_USER_GUARDS_FILE", str(tmp_path / "mindflock" / "user_guards.json")
    )
    # The memory history (``~/.mindflock/logs/memory.jsonl``) and the
    # clean-stop marker: the boot pass (core.revive.stop_evidence) reads both
    # to tell a crash from a shutdown, and the owner's real history would
    # decide a test's sessions held or asleep.
    from backend.web.core import memory_watch as _memory_watch
    from backend.web.core import revive as _revive

    monkeypatch.setattr(
        _memory_watch,
        "HISTORY_PATH",
        str(tmp_path / "mindflock" / "logs" / "memory.jsonl"),
    )
    monkeypatch.setattr(
        _revive, "CLEAN_STOP_PATH", str(tmp_path / "mindflock" / "clean_stop.json")
    )
    # The Usage Optimizer's sample store (``~/.mindflock/usage_optimizer.jsonl``):
    # a live server's sampler appends there every minute, and a test that
    # forces a sample would otherwise land in the owner's real history.
    monkeypatch.setenv(
        "MINDFLOCK_OPTIMIZER_FILE",
        str(tmp_path / "mindflock" / "usage_optimizer.jsonl"),
    )
    # The Workflow Optimizer's timeline (``~/.mindflock/workflow_optimizer.jsonl``).
    monkeypatch.setenv(
        "MINDFLOCK_WORKFLOW_FILE",
        str(tmp_path / "mindflock" / "workflow_optimizer.jsonl"),
    )
    # The "Sent back" records (``~/.mindflock/rework.jsonl``): a Send back,
    # a Verify answer or a merge a test drives would land in the owner's own.
    monkeypatch.setenv(
        "MINDFLOCK_REWORK_FILE", str(tmp_path / "mindflock" / "rework.jsonl")
    )
    # The ingestion ledger a forced ticket start writes (``<repo root>/
    # state.json``, resolved once at import — in a checkout under the app
    # that is the owner's REAL pipeline ledger): a team run reserves queued
    # tickets there. Tests that exercise the ledger re-point it themselves.
    try:
        from backend.web.core import ticket_start as _ticket_start

        monkeypatch.setattr(_ticket_start, "_REPO_ROOT", tmp_path / "pipeline")
    except Exception:  # noqa: BLE001 — import is best-effort here
        pass
    # Team runs (``~/.mindflock/runs/``): one file per run plus its lease. The
    # row builder reads the run index for every session, and a run-driving
    # test must never see — or write — the owner's real groups.
    monkeypatch.setenv("MINDFLOCK_RUNS_DIR", str(tmp_path / "mindflock" / "runs"))
    try:
        from backend.web.core import team_runs as _team_runs

        monkeypatch.setitem(_team_runs._INDEX, "at", 0.0)
    except Exception:  # noqa: BLE001 — import is best-effort here
        pass
    # The inter-agent mailbox (``~/.mindflock/mailbox.json``): the drain loop a
    # lifespan test starts runs the delivery lane, which reads — and prunes —
    # this store, so it must never be the developer's live one.
    monkeypatch.setenv(
        "MINDFLOCK_MAILBOX_FILE", str(tmp_path / "mindflock" / "mailbox.json")
    )
    # Finished sub-sessions an orchestrator's Thread keeps showing
    # (``~/.mindflock/finished_children.json``): every session removal writes it.
    monkeypatch.setenv(
        "MINDFLOCK_FINISHED_CHILDREN_FILE",
        str(tmp_path / "mindflock" / "finished_children.json"),
    )
    # Worker order (``~/.mindflock/worker_order.json``): every spawn by an
    # orchestrator that ordered or fenced anything writes it.
    monkeypatch.setenv(
        "MINDFLOCK_WORKER_ORDER_FILE",
        str(tmp_path / "mindflock" / "worker_order.json"),
    )
    try:
        from backend.web.core import worker_order as _worker_order

        monkeypatch.setitem(_worker_order._CACHE, "key", None)
    except Exception:  # noqa: BLE001 — import is best-effort here
        pass
    # Red-zone stores (roadmap: Code Map + red zones). Point the zone store, the
    # per-root guard-file dir and the per-session tool-feed dir at tmp so the
    # suite never reads or writes the owner's real ~/.mindflock /
    # ~/.mindflock-assistant, and any reconcile loop a lifespan test starts sees
    # an empty store.
    monkeypatch.setenv(
        "MINDFLOCK_RED_ZONES_FILE", str(tmp_path / "mindflock" / "red_zones.json")
    )
    monkeypatch.setenv("MINDFLOCK_RED_ZONE_DIR", str(tmp_path / "red-zones"))
    # What this device mirrored onto tickets (tracker_claims): the
    # session-removed hook reads it on every removal.
    monkeypatch.setenv(
        "MINDFLOCK_TRACKER_CLAIMS_FILE",
        str(tmp_path / "mindflock" / "tracker_claims.json"),
    )
    # Template run record (core.template_schedule): GET /api/templates reads it.
    monkeypatch.setenv(
        "MINDFLOCK_TEMPLATE_RUNS_FILE",
        str(tmp_path / "mindflock" / "template_runs.json"),
    )
    # Follow-ups (addons/followup/store.py): GET /api/followups reads it.
    monkeypatch.setenv(
        "MINDFLOCK_FOLLOWUPS_FILE", str(tmp_path / "mindflock" / "followups.json")
    )
    # Setup trust (core.setup_trust): approvals of the commands a repository
    # asks MindFlock to run start empty in every test, never the real home.
    monkeypatch.setenv(
        "MINDFLOCK_SETUP_TRUST_FILE", str(tmp_path / "mindflock" / "setup_trust.json")
    )
    # ...and its upgrade step never scans the real provisioning dirs nor the
    # live engine from inside a gate; its tests switch it back on.
    monkeypatch.setenv("MINDFLOCK_SETUP_TRUST_AUTO_MIGRATE", "0")
    monkeypatch.setenv(
        "MINDFLOCK_PROVISIONING_ROOTS", str(tmp_path / "no-provisioning")
    )
    monkeypatch.setenv("MINDFLOCK_TOOL_FEED_DIR", str(tmp_path / "tool-feed"))
    # User event hooks (``~/.mindflock/hooks/<event>/*`` + ``hooks/all/*``): the
    # events bus runs them on EVERY emit, so without this a developer's real
    # Slack-ping / desktop-notify hooks fire with the suite's fake envelopes
    # ("rz-c: red zone breached", "session.created rz-new", ...). Point the root
    # at an empty per-test dir; tests that exercise hooks re-set it themselves.
    monkeypatch.setenv("MINDFLOCK_HOOKS_DIR", str(tmp_path / "no-hooks"))
    # MindFlock MCP auto-attach run files (``~/.mindflock/run/mcp-*.json``):
    # every launch path writes one for a Claude session, so a test that starts
    # a session would otherwise drop files into the owner's real run dir.
    monkeypatch.setenv("MINDFLOCK_RUN_DIR", str(tmp_path / "mindflock" / "run"))
    # The holding folder (core/holding.py): every removal MOVES a folder
    # there, so a test that removes one would otherwise make it in the
    # owner's real config dir. Same volume as the test's tmp worktrees.
    monkeypatch.setenv("MINDFLOCK_HELD_DIR", str(tmp_path / "mindflock-held"))
    # The Trash (core/os_trash.py): "Move to Trash" in Left over renames a
    # held folder into the system's Trash. Never the owner's: a Trash folder
    # of the test's own, freedesktop layout, same volume (os_trash refuses a
    # test run that names none).
    monkeypatch.setenv("MINDFLOCK_TRASH_DIR", str(tmp_path / "trash"))
    # Per-session hook markers (``~/.mindflock-assistant/.activity-markers`` and
    # ``.thread-markers``): the stores refuse the real dirs under pytest
    # (backend.config.home_guard), so every test starts with empty ones.
    monkeypatch.setenv(
        "MINDFLOCK_ACTIVITY_MARKER_DIR", str(tmp_path / "assistant" / "activity")
    )
    monkeypatch.setenv(
        "MINDFLOCK_THREAD_MARKER_DIR", str(tmp_path / "assistant" / "threads")
    )
    # Voice: the per-session flag files the prompt hook reads, and the local
    # speech models' dir — both home-guarded stores, both start empty.
    monkeypatch.setenv(
        "MINDFLOCK_VOICE_FLAG_DIR", str(tmp_path / "assistant" / "voice")
    )
    monkeypatch.setenv("MINDFLOCK_VOICE_DIR", str(tmp_path / "mindflock" / "voice"))
    # ...and each launch records whether it attached (the row's
    # ``mcp_attached``), in process memory: start every test with none seen.
    try:
        from backend.providers import mcp_attach as _mcp_attach

        monkeypatch.setattr(_mcp_attach, "_LAUNCHED", {})
    except Exception:  # noqa: BLE001 — import is best-effort here
        pass
    # The memory guard (backend.memory_pressure) reads the REAL machine: a
    # suite running beside a dozen agents would see "low" and refuse every
    # agent-spawned create. Off by default; its tests feed it readings.
    monkeypatch.setenv("MINDFLOCK_MEMORY_GUARD", "0")
    try:
        from backend import memory_pressure as _memory_pressure

        _memory_pressure._reset_for_tests()
    except Exception:  # noqa: BLE001 — import is best-effort here
        pass
    # A session moving between devices holds its input (core.input_hold) —
    # and its handoff records (core.placement_handoff) — process-wide: no
    # hold carried over from the test before.
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_RECEIVED_FILE",
        str(tmp_path / "mindflock" / "placement_received.json"),
    )
    monkeypatch.setenv(
        "MINDFLOCK_PLACEMENT_MOVES_FILE",
        str(tmp_path / "mindflock" / "placement_moves.json"),
    )
    try:
        from backend.web.core import placement_handoff as _placement_handoff

        _placement_handoff._reset_for_tests()
    except Exception:  # noqa: BLE001 — import is best-effort here
        pass
    # ...and the launch gate (core.launch_gate) counts the REAL tmux agents
    # against its live cap: no agents, an empty queue, no spacing carried
    # over from the test before. Its tests feed it their own.
    monkeypatch.setenv("MINDFLOCK_AUTO_LAUNCH_SPACING", "0")
    monkeypatch.setenv(
        "MINDFLOCK_LAUNCH_QUEUE_FILE", str(tmp_path / "mindflock" / "launch_queue.json")
    )
    try:
        from backend.web.core import launch_gate as _launch_gate

        _launch_gate._reset_for_tests()
        _launch_gate.set_probe(lambda: [])
        monkeypatch.setattr(_launch_gate, "AUTO_DRAIN", False)
    except Exception:  # noqa: BLE001 — import is best-effort here
        pass
    # ``/answer`` remembers the dialog it just answered (a repeat within a
    # few seconds is refused): start every test with nothing answered.
    try:
        from backend.web.core import agent_io as _agent_io

        monkeypatch.setattr(_agent_io, "_ANSWERED", {})
    except Exception:  # noqa: BLE001 — import is best-effort here
        pass
    # Neutralize the web auth gate's enable signals so the suite never depends on
    # the ambient shell. auth.auth_enabled() turns on when CS_WEB_MODE is a
    # non-local mode (a dev shell often exports CS_WEB_MODE=tailscale), when an
    # env token is set, or when MINDFLOCK_AUTH is truthy — any of which makes
    # every TestClient call 401. The auth module's own contract says the test
    # suite must run with the gate OFF (see auth._exposed_mode); enforce it here
    # instead of relying on the inherited environment. A test that needs the gate
    # on sets these itself.
    for _var in ("CS_WEB_MODE", "MINDFLOCK_AUTH", "MINDFLOCK_AUTH_TOKEN"):
        monkeypatch.delenv(_var, raising=False)
    try:
        from backend.config import settings as _settings

        _settings.invalidate()  # drop any cached parse from a prior test
    except Exception:  # noqa: BLE001 — settings module import is best-effort here
        pass


@pytest.fixture
def no_tailscale(monkeypatch):
    """No Tailscale CLI anywhere this machine would look (tailscale_cli.resolve):
    not on PATH, not the override variable, not a Mac's app bundle, not WSL's
    Windows client. Blanking ``shutil.which`` alone left a Mac with the
    Tailscale app answering "installed"."""
    import shutil as _shutil

    from backend import tailscale_cli

    real_which = _shutil.which
    monkeypatch.setattr(
        _shutil,
        "which",
        lambda name, *a, **k: (
            None if "tailscale" in str(name) else real_which(name, *a, **k)
        ),
    )
    monkeypatch.delenv(tailscale_cli.BIN_ENV, raising=False)
    monkeypatch.setattr(tailscale_cli, "APP_BUNDLE_CLI", "/nonexistent/Tailscale")
    monkeypatch.setattr(tailscale_cli, "windows_tailscale", lambda: "")


@pytest.fixture
def trust_all(monkeypatch):
    """Every repository command counts as approved — for tests about what
    happens AFTER approval (the gate itself: tests/unit/test_setup_trust.py)."""
    from backend.web.core import setup_trust

    monkeypatch.setattr(setup_trust, "gate", lambda *a, **k: None)


@pytest.fixture
def plain_linux(monkeypatch):
    """This machine is a plain Linux box, whatever the suite runs on. On a WSL
    laptop ``backend.osenv`` says ``wsl``, and an install, ``init --steps`` or
    ``update`` then adds the Windows drive repair notice
    (``backend.wsl_drvfs``) to what it prints and runs: a test that pins that
    output fails there and passes in CI. The notice's own tests fake WSL
    themselves (tests/unit/test_wsl_drvfs.py)."""
    from backend import osenv

    monkeypatch.setattr(osenv, "_detect", lambda: "linux")


@pytest.fixture(autouse=True)
def _no_real_agent_helper(monkeypatch, tmp_path_factory):
    """A one-shot helper (``commit_message._run_whole``) runs an agent CLI on
    the developer's own account. A test that forgets its fake, or fakes a
    function the code no longer calls, must fail rather than ask the real one:
    only a script the test wrote itself, or a plain shell, is really run."""
    try:
        from backend.web.core import commit_message as cm
    except Exception:  # noqa: BLE001
        return
    real = cm._run_whole
    base = Path(tmp_path_factory.getbasetemp()).resolve()

    def guarded(argv, **kw):
        exe = str(argv[0])
        ours = os.path.isabs(exe) and base in Path(exe).resolve().parents
        if not ours and exe not in ("/bin/sh", sys.executable):
            raise AssertionError("a test reached a real agent CLI: %s" % exe)
        return real(argv, **kw)

    monkeypatch.setattr(cm, "_run_whole", guarded)


@pytest.fixture(autouse=True)
def _no_real_checkout_fetch(monkeypatch, tmp_path_factory):
    """A suite run from a development checkout reports ``kind: editable``, so
    ``GET /api/update/check`` asks the checkout's remote what is new
    (``dev_update._sync_remote``: ``git ls-remote``, then a fetch into the
    REAL repository). Only repos the tests made themselves (under pytest's
    temp dir, with a local bare "origin") get the real look."""
    try:
        from backend.web.core import dev_update
    except Exception:  # noqa: BLE001
        return
    real = dev_update._sync_remote
    base = Path(tmp_path_factory.getbasetemp()).resolve()

    def _guarded(checkout, *a, **kw):
        try:
            Path(checkout).resolve().relative_to(base)
        except ValueError:
            return None
        return real(checkout, *a, **kw)

    monkeypatch.setattr(dev_update, "_sync_remote", _guarded)


@pytest.fixture(autouse=True)
def _no_real_base_fetch(monkeypatch, tmp_path_factory):
    """Disk cleanup fetches each repository's base branches before it
    classifies (``worktree_gc._fetch_bases``, a network call into the
    repository). Only repos the tests made themselves (under pytest's temp
    dir, with a local directory as ``origin``) are ever fetched; any other
    answers "failed" without running git."""
    try:
        from backend.web.core import worktree_gc
    except Exception:  # noqa: BLE001
        return
    real = worktree_gc._fetch_bases
    base = Path(tmp_path_factory.getbasetemp()).resolve()

    def _guarded(repo, *a, **kw):
        try:
            Path(repo).resolve().relative_to(base)
        except ValueError:
            return False, "not fetched under the test suite"
        return real(repo, *a, **kw)

    monkeypatch.setattr(worktree_gc, "_fetch_bases", _guarded)


@pytest.fixture(autouse=True)
def _no_real_remote_probe(monkeypatch, tmp_path_factory):
    """The base-branch resolver asks a repository's remote for its branches
    (``repo_base.probe_remote``: ``git ls-remote``, a network call). Only a
    remote that is a local directory under pytest's temp dir is really asked;
    any other answers "could not ask" (None) without running git, so a test's
    fake ``git@github.com:o/r`` origin never reaches the network. The
    in-process probe cache is emptied around every test."""
    try:
        from backend import repo_base
    except Exception:  # noqa: BLE001
        return
    real = repo_base.probe_remote
    base = Path(tmp_path_factory.getbasetemp()).resolve()

    def _guarded(remote, *a, **kw):
        try:
            Path(str(remote).replace("file://", "", 1)).resolve().relative_to(base)
        except (ValueError, OSError):
            return None
        return real(remote, *a, **kw)

    repo_base.forget()
    monkeypatch.setattr(repo_base, "probe_remote", _guarded)
    # The PR monitor's twin (``PRMonitor._branch_exists``, a GitHub call):
    # "unknown" keeps the configured base filter, as it was before the probe
    # existed; a test that wants an answer stubs it. Its cache is emptied too.
    try:
        from backend.ticket_ingestion import pr_monitor
    except Exception:  # noqa: BLE001
        pr_monitor = None
    if pr_monitor is not None:

        async def _unknown(self, repo, branch):
            return None

        monkeypatch.setattr(pr_monitor.PRMonitor, "_branch_exists", _unknown)
        monkeypatch.setattr(pr_monitor, "_BASE_SEEN", {})
    yield
    repo_base.forget()


@pytest.fixture(autouse=True)
def _no_ambient_github_token(monkeypatch):
    """A developer's own ``$GH_TOKEN``/``$GITHUB_TOKEN`` must not reach the
    suite: with one, every session would launch "connected to GitHub" (the
    git sign-in overlay on its tmux env, backend/git_auth_hints.py) and the
    tests that pin a session's exact env would fail on that machine alone.
    A test that wants one sets it itself."""
    for var in ("GH_TOKEN", "GITHUB_TOKEN"):
        monkeypatch.delenv(var, raising=False)


@pytest.fixture(autouse=True)
def _no_own_github_login(monkeypatch):
    """A Reviews stop asks GitHub who MindFlock's token is (so the agent's own
    replies are never handed back to it). ``gh auth token`` still answers on
    a developer's machine, so unstubbed that would be a real api.github.com
    call from any test that drives a Reviews stop. Tests of the lookup itself
    re-patch it."""
    from backend.web.core import flight_driver

    async def _nobody() -> str:
        return ""

    monkeypatch.setattr(flight_driver, "_own_login", _nobody)


@pytest.fixture(autouse=True)
def _no_tailnet_side_effects(monkeypatch):
    """No test machine has a tailnet, and no test fires a phone-URL push.

    Two escapes this closes, both introduced by the "here's your phone URL"
    notification (backend.web.core.mobile_announce):

    * the probes shell out to ``tailscale``, so on a developer's own machine the
      suite would pick up their real tailnet name — and take seconds doing it;
    * ``announce_soon`` is fire-and-forget on a thread of its own, so a test that
      merely enables ntfy could outlive its own monkeypatches and land a *real*
      push (or a stray call into the next test's fake transport).

    Tests that exercise either path re-patch these themselves — see
    tests/unit/test_mobile_announce.py.
    """
    from backend import tailscale_cli
    from backend.web import server
    from backend.web.core import mobile_access, mobile_announce

    # The shared ``status --json`` snapshot is cached for seconds: start every
    # test without one, so a fake (or real) status never leaks across tests.
    tailscale_cli.invalidate()
    from backend.web.core import tailnet_bind

    monkeypatch.setattr(server, "_tailscale_info", lambda: (None, None))
    # run.main's tailscale-mode bind plan: no tailnet (the 0.0.0.0 fallback),
    # and the fallback flag it exports never outlives the test.
    monkeypatch.setattr(tailnet_bind, "tailnet_ips", lambda: [])
    monkeypatch.setenv(tailnet_bind.FALLBACK_ENV, "")
    # Nor do run.main's other exports: the bind reason (/api/fleet's `bind`)
    # and the "the preflight prints the phone line" flag.
    monkeypatch.setenv("MINDFLOCK_BIND_WHY", "")
    monkeypatch.setenv("MINDFLOCK_PREFLIGHT_PHONE_HINT", "")
    # No machine MTUs either: the tailnet MSS clamp (and its doctor row) see
    # no Tailscale interface unless a test hands in a fake tree.
    from backend.web.core import tailnet_mtu

    monkeypatch.setattr(tailnet_mtu, "detect", lambda **_kw: tailnet_mtu.Plan())
    monkeypatch.setattr(tailnet_mtu, "_CURRENT", None)
    monkeypatch.setattr(server, "_tailscale_serves_port", lambda port: False)
    monkeypatch.setattr(mobile_access, "_tailscale_login", lambda: "")
    # auth.host_ok's own names in an exposed mode: never read from the real
    # tailscale. The test node answers as TestClient's default Host
    # (``testserver``) and a tailnet IP of its own; tests that pin the
    # rebinding guard re-patch this.
    from backend.web.core import auth as _auth

    monkeypatch.setattr(
        _auth,
        "_NODE",
        {
            "hosts": frozenset({"testserver", "100.64.0.1"}),
            "lan": frozenset(),
            "unbindable": False,
            "at": float("inf"),
            "pending": False,
        },
    )
    monkeypatch.setattr(mobile_announce, "announce_soon", lambda reason: None)
    monkeypatch.setattr(mobile_announce, "_refresh_cache_soon", lambda: None)
    monkeypatch.setattr(mobile_announce, "_CACHED_URL", None)
    monkeypatch.setattr(mobile_announce, "_CACHED_AT", 0.0)


@pytest.fixture(autouse=True)
def _no_pending_pipeline_reconcile():
    """A synced ``github.*``/``ticketing.*`` change reconciles the ticket
    pipeline :data:`~backend.web.core.settings_hooks.PIPELINE_DEBOUNCE` (2 s)
    later, on a timer thread — long enough to outlive the test that scheduled
    it and land its event inside a later test's bus. Cancel it on the way out.
    Never imports the module (a test that didn't load it can't have a timer)."""
    yield
    hooks = sys.modules.get("backend.web.core.settings_hooks")
    if hooks is None:
        return
    with hooks._TIMER_LOCK:
        if hooks._pipeline_timer is not None:
            hooks._pipeline_timer.cancel()
            hooks._pipeline_timer = None


@pytest.fixture(autouse=True)
def _no_real_transcripts(monkeypatch):
    """Usage history reads every Claude transcript under each config root
    (``usage_history._roots``: ``~/.claude*`` and the auth profiles). Under
    the suite those were the person's REAL transcripts: ``GET /api/usage`` in
    a test parsed 1,303 of them on a dev Mac (22 s in one test, private data
    in the middle of a run; on CI there are none). A root inside the real
    home is dropped; a test that builds its own fake home (HOME=tmp_path) or
    patches ``_roots`` itself is unchanged."""
    try:
        from backend.providers import usage_history as _uh
    except Exception:  # noqa: BLE001 — import is best-effort here
        return
    real_roots = _uh._roots

    def _roots():
        return {
            root: account
            for root, account in real_roots().items()
            if os.path.realpath(root) != _REAL_HOME
            and not os.path.realpath(root).startswith(_REAL_HOME + os.sep)
        }

    monkeypatch.setattr(_uh, "_roots", _roots)


@pytest.fixture(autouse=True)
def _no_ambient_usage_sampler(monkeypatch):
    """Every ``with TestClient(server.app)`` starts the lifespan, and the Usage
    Optimizer addon registers ``sampler.loop`` there — whose first pass parses
    every transcript under the developer's REAL ``~/.claude*/projects`` (via
    usage_history.current_window). On a dev machine that is ~10 s of JSON in
    a background thread that the lifespan's shutdown then waits out (the first
    TestClient teardown in each process took 10-15 s), and it reads real user
    data in the middle of a test. No test drives the loop itself — the
    sampler tests call ``sample_once``/``collect`` directly — so start a
    dormant one instead."""
    try:
        from backend.web.addons.optimizer import sampler as _sampler
    except Exception:  # noqa: BLE001 — addon import is best-effort here
        return

    async def _dormant():
        import asyncio

        await asyncio.Event().wait()

    monkeypatch.setattr(_sampler, "loop", _dormant)


@pytest.fixture(autouse=True)
def _no_boot_quiet(monkeypatch):
    """Tests run within seconds of importing the server module, which is
    exactly the post-launch quiet window that swallows *_changed events and the
    boot budget re-announce (server._BOOT_QUIET_SECONDS) — so every test would
    silently sit inside it. Disable it; the quiet-window tests re-arm it
    themselves (see tests/unit/test_events.py)."""
    from backend.web import server

    monkeypatch.setattr(server, "_BOOT_QUIET_SECONDS", 0.0)


@pytest.fixture
def isolate_settings_store(tmp_path, monkeypatch):
    """Point the user settings store at a flat per-test ``settings.json`` and
    drop the parse cache around the test.

    The single, canonical settings-store isolation, shared by the settings-
    focused test modules (each requests it from a thin autouse shim) instead of
    every file re-declaring the same ``_isolate_store`` fixture. The autouse
    ``_redirect_tempfiles`` above already isolates the store under a
    ``mindflock/`` subdir; this re-points it straight at ``tmp_path`` because a
    few tests read or write the store *at its exact path*
    (``tmp_path / "settings.json"``). It runs after ``_redirect_tempfiles`` (it
    is requested by a module-local autouse fixture), so this flat path wins.
    """
    from backend.config import settings as _settings

    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(tmp_path / "settings.json"))
    _settings.invalidate()
    yield
    _settings.invalidate()


@pytest.fixture(scope="session")
def _isolated_gitconfig_path(tmp_path_factory):
    """A private, static global git config shared by the whole session.

    Kept in a session-scoped directory of its own — deliberately *not* under any
    test's ``tmp_path`` — so it never litters a directory a test enumerates
    (workspace-cleanup / no-temp-litter assertions scan ``tmp_path`` children).
    """
    base = tmp_path_factory.mktemp("gitconfig-isolation")
    gitconfig = base / "gitconfig"
    gitconfig.write_text(
        "[user]\n"
        "\tname = MindFlock Test\n"
        "\temail = test@example.invalid\n"
        "[commit]\n"
        "\tgpgsign = false\n"
        "[init]\n"
        "\tdefaultBranch = main\n"
        "[core]\n"
        # Point at a path with no hook files so no ambient global/system hook runs.
        "\thooksPath = %s\n" % (base / "no-git-hooks").as_posix(),
    )
    return gitconfig


@pytest.fixture(autouse=True)
def _isolate_git_config(_isolated_gitconfig_path, monkeypatch):
    """Insulate every real-``git`` subprocess from ambient, mutable git state.

    A large share of the suite (worktree setup, diff-stat, preflight, the wave4
    backend) creates real throwaway repos and shells out to ``git``. Those
    subprocesses would otherwise read the developer's ``~/.gitconfig`` and the
    system ``/etc/gitconfig`` — both shared, mutable, and outside the test's
    control. A global ``commit.gpgsign = true``, a ``core.hooksPath`` pointing at
    a slow or failing hook, an ``includeIf`` rule, or a *concurrent* process
    rewriting global config (the ingestion pipeline's testmon refresher runs the
    full suite on every start, so two runs can overlap) can make these otherwise
    hermetic tests flake en masse.

    Pin ``git`` to a private, empty global config that carries only a committer
    identity, and skip system config entirely, so ``git`` behaviour becomes a pure
    function of each test's own repo. A test that needs different global config
    (e.g. ``test_git_ops`` probing origin state) still overrides these via its own
    ``monkeypatch.setenv`` in the test body — which runs after this fixture.

    Config does not only arrive in FILES. ``git -c k=v`` re-exports its options
    to every child process as ``GIT_CONFIG_PARAMETERS``, and
    ``GIT_CONFIG_COUNT``/``KEY_n``/``VALUE_n`` inject config the same way — so a
    suite launched from inside any git process (a hook, a ``!`` alias, a wrapper)
    silently inherits that repo's overrides no matter what the file variables
    say. That hole has bitten once already: an inherited
    ``safe.bareRepository=explicit`` makes every ``git -C <bare repo>`` in the
    suite fail, which surfaced as five provisioning tests reporting that a push
    never reached its (bare) test forge.
    """
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(_isolated_gitconfig_path))
    monkeypatch.setenv("GIT_CONFIG_SYSTEM", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    # A stray process/shell must not be able to redirect these subprocesses at the
    # repo, index, object-store or ref-namespace level either — nor inject config
    # through the environment, which bypasses the file variables set above.
    # The same list was scrubbed at import (see _GIT_REDIRECT_VARS); this pass
    # catches anything set since, by a test module or an earlier fixture.
    for _var in _GIT_REDIRECT_VARS:
        monkeypatch.delenv(_var, raising=False)
    # GIT_CONFIG_COUNT=n is read together with GIT_CONFIG_KEY_i/VALUE_i; dropping
    # the count alone disarms the pairs, but they are cheap to clear too.
    _count = os.environ.get("GIT_CONFIG_COUNT", "")
    monkeypatch.delenv("GIT_CONFIG_COUNT", raising=False)
    if _count.isdigit():
        for _i in range(int(_count)):
            monkeypatch.delenv("GIT_CONFIG_KEY_{}".format(_i), raising=False)
            monkeypatch.delenv("GIT_CONFIG_VALUE_{}".format(_i), raising=False)


def _real_repo_worktree_paths():
    """Set of worktree paths registered in the *real* repo, or ``None``.

    Returns ``None`` when the working directory is not a git repo or ``git`` is
    unavailable — the guard simply no-ops in that case.
    """
    try:
        out = subprocess.run(
            ["git", "-C", str(_REPO_ROOT), "worktree", "list", "--porcelain"],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=15,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if out.returncode != 0:
        return None
    paths = set()
    for line in out.stdout.decode("utf-8", "replace").splitlines():
        if line.startswith("worktree "):
            paths.add(line[len("worktree ") :].strip())
    return paths


@pytest.fixture(scope="session", autouse=True)
def _guard_real_repo_worktrees():
    """Detect (and self-heal) worktrees leaked into the real repo by the suite.

    Every git test is supposed to be hermetic — its repos and its
    ``$HOME/.mindflock/worktrees`` live under ``tmp_path``. If a regression ever
    lets a test register a worktree in the *actual* checkout, that stale entry is
    exactly what makes later runs (and the running MindFlock app, which iterates
    real worktrees) flake. Snapshot the real repo's worktrees at session start;
    at teardown, prune and report any newly-appeared paths.

    This is intentionally a *warning*, not a hard failure: the user's stated goal
    is resilience against a concurrent MindFlock app, and that app can legitimately
    add worktrees mid-run — hard-failing on those would defeat the purpose. A real
    test leak still surfaces loudly in the run output, and the prune keeps the
    checkout clean for the next run.
    """
    before = _real_repo_worktree_paths()
    yield
    if before is None:
        return
    # Prune administrative refs for worktrees whose dirs are already gone, then
    # compare what remains against the starting snapshot.
    subprocess.run(
        ["git", "-C", str(_REPO_ROOT), "worktree", "prune"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        timeout=15,
    )
    after = _real_repo_worktree_paths()
    if after is None:
        return
    leaked = after - before
    if leaked:
        warnings.warn(
            "Test suite left new worktree(s) registered in the real repo — a test "
            "is not fully isolated (or a concurrent MindFlock app added them): "
            + ", ".join(sorted(leaked)),
            stacklevel=1,
        )


@pytest.fixture(autouse=True)
def _carry_store(monkeypatch, tmp_path_factory):
    """How far "looks good" goes (core.carry) keeps its rules in the
    MindFlock home: each test gets its own, seeded as an updating home with
    no rule (Looks good goes as far as the session's own route, as in 0.24),
    so a test that wants the 1.0 default says so."""
    try:
        from backend.web.core import carry
    except Exception:  # noqa: BLE001
        return
    # Its own folder, not the test's tmp_path (a test that lists that folder
    # sees only what it put there). Made at the first read: most tests never
    # touch carry, and a folder per test for 35,000 tests was ~35 s of work.
    made: list = []

    def _store_path():
        if not made:
            path = tmp_path_factory.mktemp("carry") / "carry.json"
            path.write_text('{"seed": "before", "seed_at": 1}\n', encoding="utf-8")
            made.append(path)
        return made[0]

    monkeypatch.setattr(carry, "store_path", _store_path)


@pytest.fixture(autouse=True)
def _no_real_model_spent(monkeypatch, tmp_path):
    """Spent models (``providers.model_spent``) live in the real config dir:
    while the developer's Fable is used up, every launch-command test would
    grow a ``--model opus``. Each test gets its own empty store."""
    try:
        from backend.providers import model_spent
    except Exception:  # noqa: BLE001
        return
    monkeypatch.setattr(
        model_spent, "_path", lambda: str(tmp_path / "model-spent.json")
    )


@pytest.fixture(autouse=True)
def _no_connection_from_an_ended_loop():
    """core.remote keeps one HTTP session for the server's one event loop. A
    test that ran its own loop leaves the session tied to a loop that has
    ended, and the next test's request in the same process fails with
    "unreachable": each test starts without such a leftover."""
    remote = sys.modules.get("backend.web.core.remote")
    http = getattr(remote, "_HTTP", None)
    loop = getattr(http, "_loop", None)
    if loop is not None and loop.is_closed():
        remote._HTTP = None
    yield
