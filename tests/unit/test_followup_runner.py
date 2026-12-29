"""The follow-ups scheduler (addons/followup/runner.py): a tick claims due
checks and fires them by mode — the origin session gets a message, else a
new ``check-<slug>`` session starts; a command runs (for real, ``sh -c``); a
reminder comes due — and a silent check turns stalled. The check prompt is
read as text.

Session work is faked through the runner's module attributes (``deliver``,
``start_session``, ``origin_state``, ``title_taken``); nothing reaches the
engine. Files live in tmp (see test_followup_store.py)."""

from __future__ import annotations

import asyncio

import pytest

from backend.web.addons import assistant as A
from backend.web.addons.followup import runner as R
from backend.web.addons.followup import store as S
from backend.web.core import events as E

NOW = 1_800_000_000.0
H = 3600.0


@pytest.fixture()
def fakes(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_FOLLOWUPS_FILE", str(tmp_path / "followups.json"))
    d = tmp_path / "assistant"
    d.mkdir()
    monkeypatch.setattr(A, "ASSIST_DIR", d)
    monkeypatch.setattr(A, "ASSIST_TODOS", d / "todos.json")
    monkeypatch.setattr(A, "ASSIST_CLAUDE_MD", d / "CLAUDE.md")
    monkeypatch.setattr(A, "ASSIST_USER_MD", d / "user_instructions.md")

    class F:
        origins = {}  # title -> origin_state answer
        delivered = []
        deliver_ok = (True, "")
        started = []
        start_answers = []  # (status, body) popped per call; default 202
        taken = set()

    async def deliver(title, text):
        F.delivered.append((title, text))
        return F.deliver_ok

    async def start(payload):
        F.started.append(payload)
        if F.start_answers:
            return F.start_answers.pop(0)
        return 202, {"title": payload["title"]}

    monkeypatch.setattr(R, "origin_state", lambda t: F.origins.get(t, "gone"))
    monkeypatch.setattr(R, "deliver", deliver)
    monkeypatch.setattr(R, "start_session", start)
    monkeypatch.setattr(R, "title_taken", lambda t: t in F.taken)
    monkeypatch.setattr(R, "port", lambda: 9000)
    F.repo = tmp_path / "repo"
    F.repo.mkdir()
    return F


@pytest.fixture()
def events():
    seen = []

    def cb(env):
        if env["event"].startswith("followup."):
            seen.append((env["event"], env["data"]))

    unsub = E.BUS.subscribe(cb)
    yield seen
    unsub()


def new(fakes, **body):
    body.setdefault("title", "Proxy: halve request rate")
    body.setdefault("question", "Did errors stay flat?")
    body.setdefault("repo_path", str(fakes.repo))
    body.setdefault("when", "in 1h")
    return S.create(S.clean_new(body, NOW), NOW)


def tick(now):
    return asyncio.run(R.tick(now))


# --------------------------------------------------------------------------- #
# Agent mode
# --------------------------------------------------------------------------- #
def test_nothing_due_fires_nothing(fakes):
    new(fakes)
    assert tick(NOW) == []
    assert fakes.started == [] and fakes.delivered == []


def test_origin_session_gets_the_message(fakes, events):
    row = new(fakes, session="api-worker")
    fakes.origins["api-worker"] = "ok"
    assert tick(NOW + 2 * H) == [row["id"]]
    [(title, text)] = fakes.delivered
    assert title == "api-worker" and row["id"] in text
    assert fakes.started == []
    got = S.get(row["id"])
    assert got["status"] == "checking"
    assert got["checking"]["via"] == "origin"
    assert got["checking"]["session"] == "api-worker"
    assert (
        "followup.checking",
        {
            "id": row["id"],
            "title": row["title"],
            "via": "origin",
            "session": "api-worker",
        },
    ) in events
    assert tick(NOW + 2 * H) == []  # claimed once


@pytest.mark.parametrize("state", ["asleep", "offline", "gone"])
def test_unavailable_origin_starts_a_new_session(fakes, state):
    row = new(fakes, session="api-worker")
    fakes.origins["api-worker"] = state
    tick(NOW + 2 * H)
    assert fakes.delivered == []
    [payload] = fakes.started
    assert payload["title"] == "check-proxy-halve-request-rate"
    assert payload["repo_path"] == str(fakes.repo)
    assert payload["program"] == "claude" and payload["in_place"] is True
    assert row["id"] in payload["prompt"]
    got = S.get(row["id"])
    assert got["checking"]["via"] == "new"
    assert got["checking"]["session"] == "check-proxy-halve-request-rate"


def test_prefer_origin_false_skips_it(fakes):
    new(fakes, session="api-worker", prefer_origin=False)
    fakes.origins["api-worker"] = "ok"
    tick(NOW + 2 * H)
    assert fakes.delivered == [] and len(fakes.started) == 1


def test_a_refused_message_falls_back_to_a_new_session(fakes):
    new(fakes, session="api-worker")
    fakes.origins["api-worker"] = "ok"
    fakes.deliver_ok = (False, "unknown session")
    tick(NOW + 2 * H)
    assert len(fakes.delivered) == 1 and len(fakes.started) == 1


def test_unique_title_and_worktree_fallback(fakes):
    row = new(fakes)
    fakes.taken |= {"check-proxy-halve-request-rate"}
    fakes.start_answers = [(400, {"error": "in place refused"}), (202, {"title": "x"})]
    tick(NOW + 2 * H)
    first, second = fakes.started
    assert first["title"] == "check-proxy-halve-request-rate-2"
    assert first["in_place"] is True and "in_place" not in second
    assert S.get(row["id"])["checking"]["session"] == "x"


def test_a_queued_start_counts_as_started(fakes):
    row = new(fakes)
    fakes.start_answers = [(202, {"title": "check-q", "queued": True})]
    tick(NOW + 2 * H)
    assert S.get(row["id"])["checking"] == {
        "since": NOW + 2 * H,
        "via": "new",
        "session": "check-q",
    }


def test_a_failed_start_is_stalled_now(fakes, events):
    row = new(fakes)
    fakes.start_answers = [(409, {"error": "a"}), (409, {"error": "taken"})]
    tick(NOW + 2 * H)
    got = S.get(row["id"])
    assert got["status"] == "needs_you"
    assert got["checks"][-1]["verdict"] == "stalled"
    assert "taken" in got["checks"][-1]["summary"]
    assert any(e == "followup.needs_you" for e, _ in events)


def test_missing_folder_is_stalled(fakes):
    row = new(fakes, repo_path="/nonexistent/followup-test")
    tick(NOW + 2 * H)
    got = S.get(row["id"])
    assert got["status"] == "needs_you" and fakes.started == []
    assert "doesn't exist" in got["checks"][-1]["summary"]


def test_report_lands_while_checking(fakes):
    row = new(fakes, every="6h")
    tick(NOW + 2 * H)
    got = S.record_check(
        row["id"],
        S.clean_check({"verdict": "not_yet", "summary": "6 h of data"}),
        NOW + 3 * H,
    )
    assert got["status"] == "watching" and got["schedule"]["next_at"] == NOW + 9 * H
    assert got["checks"][0]["via"] == "new"
    assert got["checks"][0]["session"] == "check-proxy-halve-request-rate"


# --------------------------------------------------------------------------- #
# Stalled timeout
# --------------------------------------------------------------------------- #
def test_silent_check_turns_stalled_after_timeout(fakes):
    row = new(fakes, timeout_min=30)
    tick(NOW + 2 * H)
    tick(NOW + 2 * H + 29 * 60)
    assert S.get(row["id"])["status"] == "checking"
    tick(NOW + 2 * H + 31 * 60)
    got = S.get(row["id"])
    assert got["status"] == "needs_you"
    assert got["checks"][-1]["verdict"] == "stalled"
    assert "30 minutes" in got["checks"][-1]["summary"]


# --------------------------------------------------------------------------- #
# You + command modes
# --------------------------------------------------------------------------- #
def test_you_mode_comes_due(fakes, events):
    row = new(fakes, mode="you")
    tick(NOW + 2 * H)
    got = S.get(row["id"])
    assert got["status"] == "needs_you" and got["checks"][-1]["verdict"] == "due"
    assert fakes.started == [] and fakes.delivered == []
    assert [d["verdict"] for e, d in events if e == "followup.needs_you"] == ["due"]


def _fire_command(row):
    claimed = S.claim_due(NOW + 2 * H)
    assert [r["id"] for r in claimed] == [row["id"]]
    asyncio.run(R.fire(claimed[0]))
    return S.get(row["id"])


def test_command_mode_real_shell_failure(fakes, events):
    row = new(fakes, mode="command", command="echo hi; exit 1")
    got = _fire_command(row)
    c = got["checks"][-1]
    assert c["verdict"] == "didnt_work" and c["by"] == "command"
    assert c["via"] == "command" and c["evidence"].strip() == "hi"
    assert c["summary"] == "Exit 1: hi"
    assert got["status"] == "needs_you"
    assert (
        "followup.checking",
        {"id": row["id"], "title": row["title"], "via": "command", "session": ""},
    ) in events


def test_command_mode_success_runs_in_cwd(fakes, tmp_path):
    (fakes.repo / "marker.txt").write_text("x")
    row = new(fakes, mode="command", command="ls; echo err >&2", auto_close=True)
    got = _fire_command(row)
    assert got["status"] == "closed" and got["outcome"] == "worked"
    ev = got["checks"][-1]["evidence"]
    assert "marker.txt" in ev and "err" in ev


def test_command_evidence_is_the_tail(fakes):
    row = new(fakes, mode="command", command="python3 -c \"print('a'*9000 + 'END')\"")
    got = _fire_command(row)
    ev = got["checks"][-1]["evidence"]
    assert len(ev) == R.EVIDENCE_TAIL and ev.rstrip().endswith("END")


def test_command_timeout(fakes, monkeypatch):
    monkeypatch.setattr(R, "COMMAND_TIMEOUT_S", 0.2)
    code, out = R._run_command("echo start; sleep 5", str(fakes.repo))
    assert code == 124 and "timed out" in out and "start" in out


def test_tick_runs_command_checks_in_the_background(fakes):
    row = new(fakes, mode="command", command="true")

    async def go():
        fired = await R.tick(NOW + 2 * H)
        await asyncio.gather(*list(R._BACKGROUND))
        return fired

    assert asyncio.run(go()) == [row["id"]]
    assert S.get(row["id"])["checks"][-1]["verdict"] == "worked"


# --------------------------------------------------------------------------- #
# The prompt + the title
# --------------------------------------------------------------------------- #
def test_check_prompt_carries_everything(fakes):
    row = new(
        fakes,
        session="api-worker",
        success="4xx <= last week",
        baseline="1.2M req/day, 0.8% 4xx",
        how="Grafana dashboard X",
        branch="u/halve",
        pr_url="https://github.com/o/r/pull/9",
        links=["https://grafana/x"],
    )
    S.record_check(
        row["id"],
        S.clean_check(
            {
                "verdict": "not_yet",
                "summary": "Only 6 h of data.",
                "evidence": "e" * 2000,
                "next_check": "in 1h",
            }
        ),
        NOW,
    )
    text = R.check_prompt(S.get(row["id"]), 9000)
    for needle in (
        row["id"],
        "Proxy: halve request rate",
        "Did errors stay flat?",
        "4xx <= last week",
        "1.2M req/day, 0.8% 4xx",
        "Grafana dashboard X",
        "api-worker",
        "u/halve",
        "https://github.com/o/r/pull/9",
        "https://grafana/x",
        "Only 6 h of data.",
        "not_yet",
        "WITHOUT changing any files",
        "report_check",
        "worked | didnt_work | inconclusive | not_yet",
        "next_check",
        "http://127.0.0.1:9000/api/followups/%s/checks" % row["id"],
    ):
        assert needle in text, needle
    assert "e" * (R.PROMPT_EVIDENCE + 1) not in text  # earlier evidence cut short
    assert text.rstrip().endswith("/checks instead.")


def test_check_prompt_stays_under_the_mailbox_cap(fakes):
    row = new(fakes, how="h" * 8000, baseline="b" * 4000)
    row = dict(S.get(row["id"]))
    row["question"] = "q" * 9000  # a hand-edited monster
    text = R.check_prompt(row, 9000)
    assert len(text) <= R.PROMPT_MAX
    assert "report_check" in text and "/checks instead." in text


def test_command_summary_reads_the_output_not_the_command():
    assert R.command_summary(0, "build ok\n\np95 212 ms\n") == "Passed: p95 212 ms"
    assert R.command_summary(2, "") == "Exit 2: no output"
    assert R.command_summary(124, "partial").startswith("Timed out after")


def test_command_check_in_a_missing_folder_is_stalled_not_failed(fakes, events):
    row = new(fakes, mode="command", command="true", cwd="/nonexistent/followup-x")
    got = _fire_command(row)
    c = got["checks"][-1]
    assert c["verdict"] == "stalled" and "doesn't exist" in c["summary"]


def test_check_title():
    assert R.check_title("Proxy: halve!", lambda t: False) == "check-proxy-halve"
    assert (
        R.check_title("Auto-changelog from PR labels", lambda t: False)
        == "check-auto-changelog-from-pr"
    )
    assert R.check_title("!!!", lambda t: False) == "check-followup"
    taken = {"check-x", "check-x-2"}
    assert R.check_title("X", taken.__contains__) == "check-x-3"
    assert len(R.check_title("a" * 100, lambda t: False)) <= len("check-") + 32


# --------------------------------------------------------------------------- #
# The real server-facing helpers, over a patched engine
# --------------------------------------------------------------------------- #
class _Wt:
    def __init__(self, root):
        self.root = root

    def GetRepoPath(self):
        return self.root


class _Inst:
    def __init__(self, root="", wt="", branch=""):
        self._root, self._wt, self.Branch, self.Path = root, wt, branch, wt

    def GetGitWorktree(self):
        if not self._root:
            raise RuntimeError("not started")
        return _Wt(self._root)

    def GetWorktreePath(self):
        return self._wt


@pytest.fixture()
def engine(monkeypatch):
    from backend.web import server

    insts = {}
    monkeypatch.setattr(server.ENGINE, "instances", insts)
    monkeypatch.setattr(
        E,
        "sessions_snapshot",
        lambda: [{"title": "s1", "pr_url": "https://github.com/o/r/pull/3"}],
    )
    return insts


def test_session_context_prefers_the_repo_root(engine):
    engine["s1"] = _Inst(root="/repo", wt="/wt/s1", branch="u/s1")
    assert R.session_context("s1") == {
        "repo_path": "/repo",
        "branch": "u/s1",
        "pr_url": "https://github.com/o/r/pull/3",
    }
    engine["s2"] = _Inst(wt="/wt/s2")  # only the worktree is known
    assert R.session_context("s2") == {"repo_path": "/wt/s2"}
    assert R.session_context("gone") == {} and R.session_context("") == {}


def test_origin_state(engine, monkeypatch):
    from backend.web import server
    from backend.web.core import sleep

    engine["s1"] = _Inst()
    activity = {"s1": "idle"}
    asleep = set()
    monkeypatch.setattr(server, "_snapshot_activity", lambda t: activity[t])
    monkeypatch.setattr(sleep, "is_sleeping", lambda t: t in asleep)
    assert R._origin_state("s1") == "ok"
    activity["s1"] = "offline"
    assert R._origin_state("s1") == "offline"
    asleep.add("s1")
    assert R._origin_state("s1") == "asleep"
    assert R._origin_state("gone") == "gone" and R._origin_state("") == "gone"


def test_deliver_goes_through_the_messages_route(monkeypatch):
    from fastapi.responses import JSONResponse

    from backend.web import server

    calls = []

    async def post_message(title, payload, request=None):
        calls.append((title, payload))
        if title == "bad":
            return JSONResponse({"error": "unknown session"}, status_code=404)
        return JSONResponse({"delivery": "pending"}, status_code=201)

    monkeypatch.setattr(server, "post_message", post_message)
    assert asyncio.run(R._deliver("s1", "hello")) == (True, "")
    assert calls == [("s1", {"text": "hello", "delivery": "auto"})]
    assert asyncio.run(R._deliver("bad", "x")) == (False, "unknown session")


def test_a_command_check_held_for_approval_says_it_waits_for_it(fakes, monkeypatch):
    """Someone else's code in the folder (core.setup_trust): the check is
    stalled and says "Waits for your approval", the state's one word."""
    monkeypatch.setattr(
        R, "_command_waits", lambda command, cwd: "the code there isn't yours"
    )
    row = new(fakes, mode="command", command="touch RAN")
    got = _fire_command(row)
    c = got["checks"][-1]
    assert c["verdict"] == "stalled"
    assert c["summary"] == "Waits for your approval: the code there isn't yours"
    assert not (fakes.repo / "RAN").exists()
