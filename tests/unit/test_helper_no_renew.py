"""T-117: MindFlock's own helper runs never renew a Claude login (SPEC §13.2).

Before a helper ``claude -p`` (titles, commit messages, the work box) or
``claude agents --json``, the login's expiry is READ (never written, never
refreshed); when it expires within 10 minutes the run is skipped and logged.

Every login here is a fake ``.credentials.json`` under ``tmp_path``; no test
reads the real ``~/.claude`` or keychain, and no real ``claude`` ever runs:
``subprocess.run`` / ``Popen`` are replaced by functions that fail the test.
"""

from __future__ import annotations

import json
import logging
import os
import subprocess
import sys
import time

import pytest

from backend.config import settings as S
from backend.peer import paths as peer_paths
from backend.providers import claude
from backend.web.core import commit_message as cm
from backend.web.core import prompt_router as pr
from backend.web.core import session_purpose as sp
from backend.web.core import voice_assistant as va

#: The real reader, captured before tests/conftest.py stubs it per test.
REAL_EXPIRY = claude.claude_login_expiry
REAL_MAY_BE_COPIED = claude.claude_login_may_be_copied

CLAUDE_ARGV = ["claude", "--strict-mcp-config", "--mcp-config", "{}", "-p", "hi"]


@pytest.fixture
def login(tmp_path, monkeypatch):
    """A scratch claude config dir; ``login(minutes)`` writes a login whose
    access token expires that many minutes from now."""
    cfg = tmp_path / "claude-config"
    cfg.mkdir()
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(cfg))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setattr(claude, "claude_login_expiry", REAL_EXPIRY)
    monkeypatch.setattr(claude, "_skip_logged", {})
    monkeypatch.setattr(
        claude, "_keychain_cache", {"at": float("-inf"), "doc": None, "until": 0.0}
    )
    # Most tests here pin the skip itself, so a second copy of the login is
    # assumed; the "one copy" tests below put the real check back.
    monkeypatch.setattr(claude, "claude_login_may_be_copied", lambda: True)
    path = cfg / ".credentials.json"

    def write(minutes=None, oauth=None):
        if oauth is None:
            oauth = {
                "accessToken": "sk-ant-oat-fake",
                "refreshToken": "sk-ant-ort-fake",
                "expiresAt": int((time.time() + minutes * 60) * 1000),
                "scopes": ["user:inference"],
            }
        path.write_text(json.dumps({"claudeAiOauth": oauth}))
        return path

    write.path = path
    write.cfg = cfg
    return write


@pytest.fixture
def no_subprocess(monkeypatch):
    """Fail the test if anything is spawned; record what would have been."""
    spawned = []

    def boom(argv, *a, **k):
        spawned.append(list(argv))
        raise AssertionError("a helper was spawned: %r" % (argv,))

    monkeypatch.setattr(subprocess, "run", boom)
    monkeypatch.setattr(subprocess, "Popen", boom)
    return spawned


def _fingerprint(path):
    st = os.stat(path)
    return path.read_bytes(), st.st_mtime_ns, st.st_size


# --------------------------------------------------------------------------- #
# The acceptance line: a token 5 min from expiry skips the title summary
# --------------------------------------------------------------------------- #
def test_title_summary_is_skipped_and_logged_5_min_before_expiry(
    login, no_subprocess, monkeypatch, caplog
):
    path = login(5)
    before = _fingerprint(path)
    monkeypatch.setattr(sp, "_guarded", lambda: False)
    monkeypatch.setattr(sp, "_argv", lambda prompt: CLAUDE_ARGV[:-1] + [prompt])
    with caplog.at_level(logging.WARNING, logger=claude.__name__):
        with pytest.raises(cm.CommitMessageError, match="skipped a helper run"):
            sp._run_model("You label coding-agent sessions ...")
    assert no_subprocess == []
    lines = [r.getMessage() for r in caplog.records if r.name == claude.__name__]
    assert len(lines) == 1
    assert "skipped a helper run (claude -p)" in lines[0]
    assert "within 10 min" in lines[0]
    # The token file is untouched: same bytes, same mtime.
    assert _fingerprint(path) == before


def test_title_summary_skip_backs_off_and_keeps_the_rule_headline(
    login, no_subprocess, monkeypatch, tmp_path
):
    """Through the real worker: the skip is an ordinary failed attempt, so the
    row keeps its rule headline and the entry backs off."""
    login(5)
    monkeypatch.setenv("MINDFLOCK_SESSION_PURPOSES_FILE", str(tmp_path / "sp.json"))
    sp._reset_for_tests()
    monkeypatch.setattr(sp, "_RUNNER", None)
    monkeypatch.setattr(sp, "_guarded", lambda: False)
    monkeypatch.setattr(sp, "_argv", lambda prompt: CLAUDE_ARGV)
    sp._work("fix-auth", "h1", "prompt")
    e = sp._ENTRIES["fix-auth"]
    assert e.purpose == "" and e.fails == 1 and e.retry_at > 0
    assert no_subprocess == []
    sp._reset_for_tests()


# --------------------------------------------------------------------------- #
# Plenty of time: the helper runs
# --------------------------------------------------------------------------- #
def test_helper_runs_when_the_token_has_plenty_of_time(login, monkeypatch, caplog):
    path = login(120)
    before = _fingerprint(path)
    ran = []

    def fake_run(argv, *a, **k):
        ran.append(list(argv))
        return subprocess.CompletedProcess(argv, 0, b"Add CSV export", b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    with caplog.at_level(logging.WARNING, logger=claude.__name__):
        assert cm._run(CLAUDE_ARGV, "", 5) == "Add CSV export"
    assert ran == [CLAUDE_ARGV]
    assert not [r for r in caplog.records if r.name == claude.__name__]
    assert _fingerprint(path) == before


def test_eleven_minutes_runs_nine_minutes_skips(login):
    login(11)
    assert claude.helper_skip_reason(CLAUDE_ARGV) == ""
    login(9)
    assert claude.helper_skip_reason(CLAUDE_ARGV) != ""
    login(-30)  # already expired: the CLI would renew it on start
    assert claude.helper_skip_reason(CLAUDE_ARGV) != ""


def test_only_claude_is_guarded(login):
    login(5)
    assert claude.helper_skip_reason(["codex", "exec", "hi"]) == ""
    assert claude.helper_skip_reason(["/opt/bin/claude", "-p", "hi"]) != ""
    assert claude.helper_skip_reason([]) == ""


# --------------------------------------------------------------------------- #
# Missing or unreadable expiry
# --------------------------------------------------------------------------- #
def test_a_renewable_login_with_no_readable_expiry_is_skipped(login):
    """The safe default: a stored login that could be renewed but whose expiry
    cannot be read counts as "expires soon" — a skipped title costs nothing,
    a renewal can sign another copy of the login out."""
    login(oauth={"accessToken": "a", "refreshToken": "r"})
    assert claude.claude_login_expires_within() is True
    login(oauth={"accessToken": "a", "refreshToken": "r", "expiresAt": "soon"})
    assert claude.claude_login_expires_within() is True
    login.path.write_text("{not json")
    assert claude.claude_login_expires_within() is True
    assert claude.helper_skip_reason(CLAUDE_ARGV) != ""


@pytest.mark.skipif(
    sys.platform == "win32" or getattr(os, "geteuid", lambda: 1)() == 0,
    reason="needs a file the test user cannot read",
)
def test_an_unreadable_credentials_file_is_skipped(login):
    path = login(120)
    path.chmod(0)
    try:
        assert claude.claude_login_expires_within() is True
    finally:
        path.chmod(0o600)


def test_no_renewable_login_runs(login):
    """Nothing stored that could be renewed (signed out, an API key, a
    ``CLAUDE_CODE_OAUTH_TOKEN``, an access-token-only copy): nothing to renew,
    so the helper runs."""
    assert not login.path.exists()
    assert claude.claude_login_expiry() == (False, None)
    assert claude.helper_skip_reason(CLAUDE_ARGV) == ""
    login(oauth={"accessToken": "a", "expiresAt": 1})  # no refresh token
    assert claude.helper_skip_reason(CLAUDE_ARGV) == ""


def test_default_dir_is_home_dot_claude(login, monkeypatch, tmp_path):
    monkeypatch.delenv("CLAUDE_CONFIG_DIR")
    home = tmp_path / "home"
    (home / ".claude").mkdir(parents=True)
    exp = int((time.time() + 300) * 1000)
    (home / ".claude" / ".credentials.json").write_text(
        json.dumps({"claudeAiOauth": {"refreshToken": "r", "expiresAt": exp}})
    )
    assert claude.claude_login_expiry() == (True, exp / 1000.0)


def test_macos_keychain_is_read_only_and_unknown_skips(login, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    calls = []
    answer = {}

    def fake_run(argv, *a, **k):
        calls.append(list(argv))
        return subprocess.CompletedProcess(argv, answer["rc"], answer["out"], b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    exp = int((time.time() + 300) * 1000)
    answer.update(
        rc=0,
        out=json.dumps(
            {"claudeAiOauth": {"refreshToken": "r", "expiresAt": exp}}
        ).encode(),
    )
    assert claude.claude_login_expiry() == (True, exp / 1000.0)
    assert calls[0][:2] == ["/usr/bin/security", "find-generic-password"]
    assert "-w" in calls[0] and not any("add" in c or "delete" in c for c in calls[0])
    # Cached: the agents poll does not start `security` every few seconds.
    claude.claude_login_expiry()
    assert len(calls) == 1
    # No item (exit 44): nothing to renew.
    claude._keychain_cache["at"] = float("-inf")
    answer.update(rc=44, out=b"")
    assert claude.claude_login_expiry() == (False, None)
    # Any other failure: unknown, so skipped.
    claude._keychain_cache["at"] = float("-inf")
    answer.update(rc=36, out=b"")
    assert claude.claude_login_expires_within() is True


def test_macos_keychain_read_is_kept_until_the_expiry_is_near(login, monkeypatch):
    """The agents poll asks every few seconds: a login with two hours left is
    read once and reused until it is within the renew margin, not every 30 s.
    Then it is read again (a session may have renewed it)."""
    monkeypatch.setattr(sys, "platform", "darwin")
    calls = []
    exp = {"at": time.time() + 2 * 3600}

    def fake_run(argv, *a, **k):
        calls.append(list(argv))
        doc = {"claudeAiOauth": {"refreshToken": "r", "expiresAt": exp["at"] * 1000}}
        return subprocess.CompletedProcess(argv, 0, json.dumps(doc).encode(), b"")

    monkeypatch.setattr(subprocess, "run", fake_run)
    assert claude.helper_skip_reason(CLAUDE_ARGV) == ""
    claude._keychain_cache["at"] = float("-inf")  # the 30 s are long gone
    assert claude.helper_skip_reason(CLAUDE_ARGV) == ""
    assert len(calls) == 1
    # Within the margin of that expiry: read again.
    claude._keychain_cache["at"] = float("-inf")
    claude._keychain_cache["until"] = time.time() - 1
    exp["at"] = time.time() + 5 * 60
    assert claude.helper_skip_reason(CLAUDE_ARGV) != ""
    assert len(calls) == 2
    # A near expiry is not kept past the 30 s: a renewal is seen soon.
    claude._keychain_cache["at"] = float("-inf")
    exp["at"] = time.time() + 3 * 3600
    assert claude.helper_skip_reason(CLAUDE_ARGV) == ""
    assert len(calls) == 3


# --------------------------------------------------------------------------- #
# Every helper path goes through the guard
# --------------------------------------------------------------------------- #
def test_work_box_falls_back_to_word_matching(login, no_subprocess, monkeypatch):
    login(5)
    monkeypatch.setattr(pr, "_guarded", lambda: False)
    monkeypatch.setattr(pr, "_argv", lambda prompt: CLAUDE_ARGV[:-1] + [prompt])
    rows = [
        {
            "title": "login-fix",
            "repo": "app",
            "task_headline": "Fix the OAuth login button",
        },
        {"title": "docs", "repo": "app", "task_headline": "Write the docs site"},
    ]
    out = pr.route("the oauth button still looks wrong", rows)  # the real ask_model
    assert out["how"] == "words"
    assert out["target"] == "login-fix"
    assert no_subprocess == []


def test_agents_json_poll_is_skipped(login, no_subprocess, monkeypatch, caplog):
    login(5)
    monkeypatch.delenv("MINDFLOCK_DISABLE_AGENTS_JSON", raising=False)
    monkeypatch.setattr(
        claude,
        "_agents_cache",
        {"at": float("-inf"), "map": {}, "good": {}, "good_at": float("-inf")},
    )
    with caplog.at_level(logging.WARNING, logger=claude.__name__):
        assert claude._agents_state_map() == {}
        claude._agents_cache["at"] = float("-inf")
        assert claude._agents_state_map() == {}
    assert no_subprocess == []
    lines = [r.getMessage() for r in caplog.records if r.name == claude.__name__]
    assert len(lines) == 1  # once a minute, not once a poll
    assert "(claude agents)" in lines[0]


def test_agents_json_poll_runs_with_plenty_of_time(login, monkeypatch):
    login(120)
    monkeypatch.delenv("MINDFLOCK_DISABLE_AGENTS_JSON", raising=False)
    monkeypatch.setattr(
        claude,
        "_agents_cache",
        {"at": float("-inf"), "map": {}, "good": {}, "good_at": float("-inf")},
    )
    out = json.dumps([{"sessionId": "s", "status": "busy"}]).encode()
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda argv, **k: subprocess.CompletedProcess(argv, 0, out, b""),
    )
    assert claude._agents_state_map() == {"s": "working"}


def test_voice_chat_process_is_skipped(login, no_subprocess, monkeypatch):
    login(5)
    monkeypatch.setattr(va, "_under_pytest", lambda: False)
    with pytest.raises(va.AssistantError, match="skipped a helper run"):
        va.spawn_process(["claude", "-p", "--input-format", "stream-json"], "")
    assert no_subprocess == []


def test_every_one_shot_goes_through_the_guarded_runner():
    """The one-shot helpers all run through ``commit_message._run`` (the guard's
    one door): titles, the work box, commit messages, session plans, ticket
    drafts, voice help and the voice condenser. A new caller that spawns
    ``oneshot_argv`` some other way would bypass the guard."""
    import pathlib

    root = pathlib.Path(claude.__file__).resolve().parents[1]
    callers = set()
    for p in root.rglob("*.py"):
        text = p.read_text(encoding="utf-8", errors="replace")
        if "oneshot_argv(" in text and "def oneshot_argv" not in text:
            callers.add(p.relative_to(root).as_posix())
    allowed = {
        "web/core/prompt_router.py",
        "web/core/session_purpose.py",
        "web/core/commit_message.py",
        "web/core/voice_help.py",
        "web/core/voice_assistant.py",
        "web/core/session_plan.py",
    }
    assert callers <= allowed, callers - allowed


# --------------------------------------------------------------------------- #
# One margin for both rules (T-127): helper runs and usage reads
# --------------------------------------------------------------------------- #
def test_helper_check_and_usage_reader_share_one_margin(login, monkeypatch):
    """The helper check and the usage reader read ONE constant
    (``claude_usage_api.LOGIN_RENEW_MARGIN_S``): moving it moves both, so
    they cannot drift apart. Their readers stay separate."""
    from backend.providers import claude_usage_api as api

    assert api.LOGIN_RENEW_MARGIN_S == 600
    assert not hasattr(claude, "HELPER_RENEW_MARGIN_S")
    assert not hasattr(api, "TOKEN_SKIP_WITHIN")
    path = login(30)  # 30 minutes left
    doc = json.loads(path.read_text())
    assert claude.claude_login_expires_within() is False
    assert api._oauth_token(doc)[1] == "ok"
    monkeypatch.setattr(api, "LOGIN_RENEW_MARGIN_S", 60 * 60)
    assert claude.claude_login_expires_within() is True
    assert api._oauth_token(doc)[1] == "expiring"
    assert "within 60 min" in claude.helper_skip_reason(CLAUDE_ARGV)
    # An explicit margin still wins over the shared one.
    assert claude.claude_login_expires_within(seconds=60) is False


# --------------------------------------------------------------------------- #
# One copy of the login: nothing a renewal could sign out, so helpers run
# --------------------------------------------------------------------------- #
@pytest.fixture
def one_copy(login, monkeypatch, tmp_path):
    """The real "is there a second copy" check, on scratch homes: no account
    profiles, no shared folder, ``~/.codex`` absent."""
    monkeypatch.setattr(claude, "claude_login_may_be_copied", REAL_MAY_BE_COPIED)
    monkeypatch.delenv("CODEX_HOME", raising=False)
    S.invalidate()
    yield login
    S.invalidate()


def test_one_copy_near_expiry_runs_after_an_idle_night(one_copy, monkeypatch):
    """The review's case: the token is 5 min from expiry (or already expired
    overnight) and only one copy of the login exists. The helper runs: a
    renewal has no other copy to sign out."""
    one_copy(5)
    assert claude.claude_login_expires_within() is True
    assert claude.claude_login_may_be_copied() is False
    assert claude.helper_skip_reason(CLAUDE_ARGV) == ""
    one_copy(-8 * 60)
    ran = []
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda argv, *a, **k: ran.append(list(argv))
        or subprocess.CompletedProcess(argv, 0, b"Add CSV export", b""),
    )
    assert cm._run(CLAUDE_ARGV, "", 5) == "Add CSV export"
    assert ran == [CLAUDE_ARGV]


def _claude_account(tmp_path, pid, refresh):
    d = tmp_path / "acct" / pid
    d.mkdir(parents=True)
    (d / ".credentials.json").write_text(
        json.dumps({"claudeAiOauth": {"refreshToken": refresh}})
    )
    return dict(id=pid, kind="account", provider="claude", config_dir=str(d))


def test_a_copied_login_keeps_the_guard(one_copy, tmp_path):
    """A Claude account holding a copy of the server's own login (same refresh
    token, ``profile_home.copied_logins``): near expiry the helper is skipped."""
    path = one_copy(5)
    refresh = json.loads(path.read_text())["claudeAiOauth"]["refreshToken"]
    S.set_auth_profiles([_claude_account(tmp_path, "work", refresh)])
    assert claude.claude_login_may_be_copied() is True
    assert claude.helper_skip_reason(CLAUDE_ARGV) != ""


def test_separate_accounts_are_not_copies(one_copy, tmp_path):
    """Two accounts with their own logins are not a copy of anything."""
    one_copy(5)
    S.set_auth_profiles(
        [
            _claude_account(tmp_path, "work", "rt-work"),
            _claude_account(tmp_path, "spare", "rt-spare"),
        ]
    )
    assert claude.claude_login_may_be_copied() is False
    assert claude.helper_skip_reason(CLAUDE_ARGV) == ""


def test_a_copied_codex_login_does_not_hold_claude_helpers(one_copy, tmp_path):
    """Only Claude logins count: a Codex account copied from ``~/.codex`` has
    nothing to do with a claude renewal."""
    one_copy(5)
    cx = tmp_path / "home" / ".codex"
    cx.mkdir(parents=True)
    tokens = json.dumps({"tokens": {"refresh_token": "rt-cx"}})
    (cx / "auth.json").write_text(tokens)
    d = tmp_path / "acct" / "cx"
    d.mkdir(parents=True)
    (d / "auth.json").write_text(tokens)
    S.set_auth_profiles(
        [dict(id="cx", kind="account", provider="codex", config_dir=str(d))]
    )
    from backend.providers import auth_profiles as ap
    from backend.providers import profile_home as ph

    assert "cx" in ph.copied_logins(ap.load_profiles())  # it IS a copy
    assert claude.claude_login_may_be_copied() is False


def _seed_share(expires_ms):
    home = peer_paths.share_paths("ab" * 16)["home"]
    cred = os.path.join(home, ".claude", ".credentials.json")
    os.makedirs(os.path.dirname(cred))
    with open(cred, "w") as fh:
        json.dump({"claudeAiOauth": {"accessToken": "a", "expiresAt": expires_ms}}, fh)
    return cred


def test_a_live_sandbox_seed_keeps_the_guard(one_copy):
    """A shared folder's sandbox holds an unexpired access token seeded from
    this login: a renewal here could cut it off, so helpers are skipped."""
    one_copy(5)
    _seed_share(int((time.time() + 3600) * 1000))
    assert claude.claude_login_may_be_copied() is True
    assert claude.helper_skip_reason(CLAUDE_ARGV) != ""


def test_an_expired_sandbox_seed_counts_for_nothing(one_copy):
    one_copy(5)
    _seed_share(int((time.time() - 3600) * 1000))
    assert claude.claude_login_may_be_copied() is False
    assert claude.helper_skip_reason(CLAUDE_ARGV) == ""


def test_a_failing_copy_check_keeps_the_guard(one_copy, monkeypatch):
    from backend.peer import sandbox

    one_copy(5)

    def boom():
        raise PermissionError("shares dir")

    monkeypatch.setattr(sandbox, "claude_login_seeded", boom)
    assert claude.claude_login_may_be_copied() is True
    assert claude.helper_skip_reason(CLAUDE_ARGV) != ""


def test_the_copy_check_only_runs_near_expiry(login, monkeypatch):
    """Plenty of time: the copy check (a few file reads) is not even made, so
    the agents poll pays nothing for it."""
    login(120)
    called = []
    monkeypatch.setattr(
        claude, "claude_login_may_be_copied", lambda: called.append(1) or True
    )
    assert claude.helper_skip_reason(CLAUDE_ARGV) == ""
    assert called == []
