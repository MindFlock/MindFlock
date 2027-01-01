"""Two ways a person's sentence could be lost, now closed (w176).

Both were pinned as ``xfail(strict=True)`` before the fix; the marks came off
in the commit that fixed them.

1. A failed enqueue of the first prompt for a CLI with no ``prompt_arg``
   (``backend/web/core/session_create.py``, the ``hold_prompt`` branch). The
   old fallback set ``inst.Prompt`` and called it "seeding it directly", but
   a plain session's launch command only carries a prompt through
   ``prompt_arg``. Now a launch that can't carry it KEEPS the prompt
   (``send_outcome.keep``: on the row, in Needs you) and the drain puts it in
   the queue the moment the queue takes it.

2. An UNCONFIRMED queue send (``backend/web/core/queue_driver.py``,
   ``_send_queued_item``) was popped like a sent one. Now it stays in the
   queue, marked ``unsure``, never typed again by itself, until evidence or
   the person settles it (``queue_driver.resolve_unsure``).
"""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient

from backend import providers, session
from backend.providers import LaunchContext
from backend.session.storage import Status
from backend.web import server
from backend.web.core import prompt_queue, queue_driver, send_outcome, thread
from backend.web.server import app

client = TestClient(app)

PROMPT = "Rename the config loader and keep the old name as an alias"


@pytest.fixture(autouse=True)
def _queue_file(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_PROMPT_QUEUE_FILE", str(tmp_path / "queue.json"))
    monkeypatch.setenv("MINDFLOCK_SEED_PROMPT_DIR", str(tmp_path / "seeds"))
    send_outcome._reset_for_tests()
    yield
    send_outcome._reset_for_tests()


# --------------------------------------------------------------------------- #
# 1. The first prompt of a CLI with no prompt_arg, when the queue refuses it
# --------------------------------------------------------------------------- #
class _NewInst:
    def __init__(self, opts):
        self.opts = opts
        self.Title = opts.title
        self.Branch = ""
        self.Program = opts.program
        self.Path = opts.path
        self.Prompt = opts.prompt
        self.Parent = opts.parent
        self.Spawned = opts.spawned
        self.Status = Status.Loading
        self.ExtraEnv = {}
        self.CreatedAt = None

    def SetStatus(self, s):  # noqa: N802
        self.Status = s

    def Started(self):  # noqa: N802
        return False

    def GetWorktreePath(self):  # noqa: N802
        return ""


@pytest.fixture
def create(monkeypatch, tmp_path):
    """``POST /api/instances`` with every side effect stubbed; the route's own
    prompt handling runs for real (test_hidden_sessions' fixture)."""
    instances: dict = {}
    monkeypatch.setattr(server.ENGINE, "instances", instances)
    monkeypatch.setattr(server.ENGINE, "save", lambda **kw: None)
    monkeypatch.setattr(server._events.BUS, "emit", lambda name, **kw: None)
    monkeypatch.setattr(server, "_register_task", lambda coro: coro.close())
    monkeypatch.setattr(thread, "_SEEDS", {})
    monkeypatch.setattr(session, "NewInstance", _NewInst)
    monkeypatch.setattr(server, "_instance_json", lambda i, **k: {"title": i.Title})
    monkeypatch.setattr(server, "_mark_onboarded", lambda: None)
    monkeypatch.setattr(server._ports, "env_for", lambda t: {})
    monkeypatch.setattr(server, "_budget_locked", lambda t: False)
    monkeypatch.setattr(
        server, "_prepare_plain_repo", lambda repo, init: (str(tmp_path), True)
    )
    monkeypatch.setattr(
        server, "_agent_mcp_caps", lambda: {"enabled": True, "providers": ["claude"]}
    )
    monkeypatch.setattr(server, "_red_zone_prompt", lambda p, *a, **k: p)

    def post(**body):
        body.setdefault("repo_path", str(tmp_path))
        return client.post("/api/instances", json=body)

    return SimpleNamespace(post=post, instances=instances)


def _launch_carries(program: str, title: str, prompt: str) -> bool:
    """Whether the plain-session launch command of ``program`` delivers
    ``prompt`` (by argument or by a keystroke seeder)."""
    cmd = providers.resolve(program).build_launch_command(
        LaunchContext(program=program, workdir="/w", prompt=prompt, session_name=title)
    )
    return bool(cmd) and ("$(cat " in cmd or "mf_seed_prompt" in cmd)


def test_a_cli_without_prompt_arg_is_held_in_the_queue_when_it_works(create):
    """The ordinary path, for contrast: the queue holds the first prompt."""
    assert not providers.resolve("aider").launcher_spec().prompt_arg
    r = create.post(title="held-ok", program="aider", prompt=PROMPT)
    assert r.status_code == 202, r.text
    queued = [i["text"] for i in prompt_queue.list_queue("held-ok")]
    # The route may append a line about MindFlock's tools; the sentence leads.
    assert len(queued) == 1 and queued[0].startswith(PROMPT)


def test_a_failed_enqueue_still_delivers_the_first_prompt(create, monkeypatch):
    real_enqueue = server._prompt_queue.enqueue

    def _full(*a, **k):
        raise ValueError("queue is full")

    monkeypatch.setattr(server._prompt_queue, "enqueue", _full)
    r = create.post(title="held-lost", program="aider", prompt=PROMPT)
    assert r.status_code == 202, r.text
    assert r.json().get("prompt_delivery") == "kept"
    inst = create.instances["held-lost"]
    assert prompt_queue.list_queue("held-lost") == []  # the queue refused it
    # Nothing pretends a plain aider launch carries it (it can't).
    assert inst.Prompt == ""
    assert not _launch_carries("aider", "held-lost", PROMPT)
    # Kept, whole, and said on the row in plain words with its two answers.
    kept = send_outcome.kept("held-lost")
    assert len(kept) == 1 and kept[0]["text"].startswith(PROMPT)
    assert kept[0]["why"] == send_outcome.WHY_NOT_QUEUED
    row = send_outcome.row_fields("held-lost")["kept"][0]
    assert "first message couldn't be queued" in row["words"]
    assert [a["op"] for a in row["actions"]] == ["again", "arrived"]
    # The agent working proves nothing about text it was never given.
    assert send_outcome.kept("held-lost", worked_at=time.time() + 60)
    # The queue takes it again: the drain's retry puts it first in line.
    monkeypatch.setattr(server._prompt_queue, "enqueue", real_enqueue)
    queue_driver._retry_kept("held-lost")
    queued = prompt_queue.list_queue("held-lost")
    assert len(queued) == 1 and queued[0]["text"].startswith(PROMPT)
    assert queued[0].get("carries") is True
    assert send_outcome.kept("held-lost") == []


def test_a_failed_enqueue_seeds_a_launch_that_carries_the_prompt(create, monkeypatch):
    """A CLI whose launch carries a prompt (``prompt_arg``), held only because
    its worktree setup holds prompts, is seeded at launch when its queue
    refuses: nothing kept, nothing lost."""
    monkeypatch.setattr(
        server._wt_setup,
        "load_setup_config",
        lambda path: SimpleNamespace(holds_prompts=True),
    )
    monkeypatch.setattr(server._wt_setup, "dependency_plan", lambda path, cfg: [])
    refused = []

    def _full(*a, **k):
        refused.append(a)
        raise ValueError("queue is full")

    monkeypatch.setattr(server._prompt_queue, "enqueue", _full)
    assert providers.resolve("codex").launcher_spec().prompt_arg
    r = create.post(title="held-seeded", program="codex", prompt=PROMPT)
    assert r.status_code == 202, r.text
    assert refused, "the hold branch was not reached"
    assert r.json().get("prompt_delivery") == "seeded"
    assert create.instances["held-seeded"].Prompt.startswith(PROMPT)
    assert _launch_carries("codex", "held-seeded", PROMPT)
    assert send_outcome.kept("held-seeded") == []


# --------------------------------------------------------------------------- #
# 2. An UNCONFIRMED queue send
# --------------------------------------------------------------------------- #
def _send_once(monkeypatch, outcome: str) -> dict:
    monkeypatch.setattr(server.ENGINE, "instances", {})
    monkeypatch.setattr(queue_driver, "_dialog_on_screen", lambda i, n: False)

    def _send(name, text, submit=True):
        send_outcome.note(outcome)
        return True

    monkeypatch.setattr(server, "_send_to_agent", _send)
    prompt_queue.enqueue("q1", PROMPT)
    item = prompt_queue.list_queue("q1")[0]
    assert queue_driver._send_queued_item("q1", "mf_q1", item, {}, time.time())
    return item


def test_a_confirmed_send_leaves_the_queue(monkeypatch):
    """The ordinary path, for contrast: a send that showed is popped."""
    _send_once(monkeypatch, send_outcome.SENT)
    assert prompt_queue.list_queue("q1") == []


def test_an_unconfirmed_send_keeps_the_sentence_in_the_queue(monkeypatch):
    _send_once(monkeypatch, send_outcome.UNCONFIRMED)
    # Kept (held, for the person to send again or drop), not popped.
    assert [i["text"] for i in prompt_queue.list_queue("q1")] == [PROMPT]
    # And it can't expire: the record is gone after SHOW_FOR_S either way.
    later = time.time() + send_outcome.SHOW_FOR_S + 1
    assert send_outcome.unconfirmed("q1", now=later) is None
