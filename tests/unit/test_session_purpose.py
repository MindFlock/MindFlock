"""backend.web.core.session_purpose: the row's model-written purpose.

The model is always a fake here (``_RUNNER``), and the store a temp file: no
test reaches a real CLI, the owner's account or the real ``~/.mindflock``.
The proofs the feature was specified with:

(a) 100 polls of one session and prompt cause exactly ONE model call;
(b) a failing or timing-out model leaves ``purpose_source: "prompt"`` with the
    rule headline, and later polls back off instead of hammering it;
(c) a new meaningful prompt causes one new call, "continue" none;
(d) the request path never calls the model on its own thread.
"""

import threading
import time
import time as _time

import pytest

from backend import session
from backend.task_headline import task_headline
from backend.web import server
from backend.web.core import session_purpose as sp
from backend.web.core import task_headlines as th


class FakeModel:
    """``runner(prompt) -> answer``: counts calls, records their threads,
    can fail, can be held until released."""

    def __init__(self):
        self.prompts = []
        self.threads = []
        self.answer = "Add CSV export to the reports page"
        self.error = None
        self.gate = None
        self.forbid = None  # a thread the model must never run on

    def __call__(self, prompt):
        me = threading.current_thread()
        if self.forbid is not None and me is self.forbid:
            raise AssertionError("the model ran on the request thread")
        self.prompts.append(prompt)
        self.threads.append(me.name)
        if self.gate is not None:
            self.gate.wait(10)
        if self.error is not None:
            raise self.error
        return self.answer

    @property
    def calls(self):
        return len(self.prompts)


class Clock:
    """``time`` for the module under test: ``time()`` is settable, the
    rest is real (``wait_idle`` sleeps)."""

    def __init__(self):
        self.now = 1_800_000_000.0

    def time(self):
        return self.now

    monotonic = staticmethod(_time.monotonic)
    sleep = staticmethod(_time.sleep)


@pytest.fixture()
def model(tmp_path, monkeypatch):
    monkeypatch.setenv("MINDFLOCK_SESSION_PURPOSES_FILE", str(tmp_path / "sp.json"))
    monkeypatch.delenv("MINDFLOCK_SESSION_PURPOSES", raising=False)
    sp._reset_for_tests()
    fake = FakeModel()
    monkeypatch.setattr(sp, "_RUNNER", fake)
    monkeypatch.setattr(sp, "_PROBE", lambda: True)
    yield fake
    if fake.gate is not None:
        fake.gate.set()
    sp.wait_idle()
    sp._reset_for_tests()


@pytest.fixture()
def clock(monkeypatch):
    c = Clock()
    monkeypatch.setattr(sp, "time", c)
    return c


def _inputs(title="sp-1", latest="can you add a csv export to the reports page"):
    return sp.Inputs(
        title=title,
        repo="app",
        branch="me/" + title,
        task="",
        latest=latest,
        born="2026-12-13T10:00:00",
    )


def _poll(n, title="sp-1", latest="can you add a csv export to the reports page"):
    out = None
    for _ in range(n):
        out = sp.row_fields(title, task_headline(latest), _inputs(title, latest))
    return out


# --- (a) one call per (session, prompt hash) ----------------------------------
def test_a_hundred_polls_cause_one_model_call(model):
    first = _poll(100)
    # Before the answer lands the row reads the rule headline at once.
    assert first["purpose_source"] in ("prompt", "model")
    assert sp.wait_idle()
    row = _poll(100)
    assert model.calls == 1
    assert row == {
        "purpose": "Add CSV export to the reports page",
        "purpose_source": "model",
    }


def test_a_restart_does_not_ask_again(model):
    _poll(1)
    assert sp.wait_idle() and model.calls == 1
    sp._reset_for_tests()  # memory gone, the file (temp) stays
    row = _poll(50)
    assert model.calls == 1
    assert row["purpose_source"] == "model"


# --- (b) failures fall back and back off --------------------------------------
@pytest.mark.parametrize(
    "error",
    [
        TimeoutError("claude did not answer within 45s"),
        RuntimeError("claude exited 1: not logged in"),
    ],
)
def test_a_failing_model_falls_back_and_backs_off(model, clock, error):
    model.error = error
    latest = "can you add a csv export to the reports page"
    _poll(1, latest=latest)
    assert sp.wait_idle() and model.calls == 1
    row = _poll(100, latest=latest)
    assert row == {
        "purpose": task_headline(latest),
        "purpose_source": "prompt",
    }
    assert model.calls == 1, "polls inside the backoff must not ask again"
    clock.now += sp.BACKOFF_BASE_S - 1
    _poll(20, latest=latest)
    assert sp.wait_idle() and model.calls == 1
    clock.now += 2  # past the first backoff: one retry, then a longer wait
    _poll(20, latest=latest)
    assert sp.wait_idle() and model.calls == 2
    clock.now += sp.BACKOFF_BASE_S + 1  # the second backoff is doubled
    _poll(20, latest=latest)
    assert sp.wait_idle() and model.calls == 2


def test_an_unusable_answer_is_a_failure(model):
    model.answer = "I'm sorry, I can't see the session. Could you share more?"
    _poll(1)
    assert sp.wait_idle()
    assert _poll(5)["purpose_source"] == "prompt"
    assert model.calls == 1


def test_repeated_failures_back_off_every_session(model, clock):
    model.error = RuntimeError("claude exited 1")
    for n in range(sp.GLOBAL_FAILS):
        clock.now += 61  # a fresh minute: the rate cap is not what stops it
        _poll(1, title="gf-%d" % n, latest="fix the parser number %d" % n)
        assert sp.wait_idle()
    assert model.calls == sp.GLOBAL_FAILS
    _poll(10, title="gf-next", latest="fix the importer")
    assert sp.wait_idle() and model.calls == sp.GLOBAL_FAILS
    clock.now += sp.BACKOFF_BASE_S + 1
    _poll(1, title="gf-next", latest="fix the importer")
    assert sp.wait_idle() and model.calls == sp.GLOBAL_FAILS + 1


# --- (c) a new meaningful prompt asks once; "continue" never ------------------
def test_a_new_meaningful_prompt_asks_once_and_continue_never(model):
    _poll(10)
    assert sp.wait_idle() and model.calls == 1
    for prompt in ("continue", "yes", "i verified", "Continue."):
        _poll(10, latest=prompt)
    assert sp.wait_idle() and model.calls == 1
    model.answer = "Add CSV and PDF export to the reports page"
    model.gate = threading.Event()
    row = _poll(10, latest="now add a pdf export next to the csv one")
    assert row["purpose"] == "Add CSV export to the reports page"  # old, until…
    model.gate.set()
    assert sp.wait_idle() and model.calls == 2
    assert _poll(10, latest="continue")["purpose"] == (
        "Add CSV and PDF export to the reports page"
    )
    assert model.calls == 2


def test_the_server_row_asks_once_and_continue_never(model, probes):
    inst = _inst("sp-row-1")
    try:
        probes["prompt"] = "can you add a csv export to the reports page"
        for _ in range(100):
            server._forget_probes("sp-row-1")  # every poll a full recompute
            row = server._session_snapshot(inst, {})
        assert sp.wait_idle()
        server._forget_probes("sp-row-1")
        row = server._session_snapshot(inst, {})
        assert model.calls == 1
        assert row["purpose"] == "Add CSV export to the reports page"
        assert row["purpose_source"] == "model"
        probes["prompt"] = "continue"
        for _ in range(20):
            server._forget_probes("sp-row-1")
            row = server._session_snapshot(inst, {})
        assert sp.wait_idle() and model.calls == 1
        probes["prompt"] = "also add a pdf export"
        server._forget_probes("sp-row-1")
        server._session_snapshot(inst, {})
        assert sp.wait_idle() and model.calls == 2
    finally:
        server._forget_probes("sp-row-1")
        th.drop("sp-row-1")


# --- (d) never on the request path --------------------------------------------
def test_the_request_path_never_runs_the_model(model, probes):
    model.forbid = threading.current_thread()
    model.gate = threading.Event()  # the model "takes forever"
    inst = _inst("sp-row-2")
    try:
        probes["prompt"] = "can you add a csv export to the reports page"
        t0 = time.monotonic()
        row = server._session_snapshot(inst, {})
        cheap = server._session_snapshot_cheap(inst, {}, None)
        took = time.monotonic() - t0
        assert took < 2.0, "a row waited %.1fs on the model" % took
        assert row["purpose_source"] == "prompt"
        assert row["purpose"] == row["task_headline"]
        assert cheap["purpose_source"] == "prompt"
        model.gate.set()
        assert sp.wait_idle()
        assert model.calls == 1
        assert all(n.startswith("session-purpose") for n in model.threads)
    finally:
        server._forget_probes("sp-row-2")
        th.drop("sp-row-2")


def test_the_cheap_path_only_reads(model):
    inst = _inst("sp-row-3", prompt="make the importer faster")
    for _ in range(10):
        server._session_snapshot_cheap(inst, {}, None)
    assert sp.wait_idle() and model.calls == 0
    prev = {"purpose": "Speed up the nightly importer", "purpose_source": "model"}
    warm = server._session_snapshot_cheap(inst, {}, prev)
    assert warm["purpose"] == "Speed up the nightly importer"
    assert "purpose" in server._SNAPSHOT_PROBE_KEYS
    assert "purpose_source" in server._SNAPSHOT_PROBE_KEYS


# --- the budget -----------------------------------------------------------------
def test_calls_are_capped_per_minute_and_in_flight(model, clock):
    model.gate = threading.Event()
    for n in range(10):
        _poll(1, title="cap-%d" % n, latest="fix the parser number %d" % n)
    assert len(sp._IN_FLIGHT) == sp.MAX_IN_FLIGHT
    model.gate.set()
    assert sp.wait_idle()
    for n in range(10):  # one at a time: only the per-minute cap stops them
        _poll(1, title="cap-%d" % n, latest="fix the parser number %d" % n)
        assert sp.wait_idle()
    assert model.calls == sp.MAX_PER_MINUTE
    clock.now += 61
    for n in range(10):
        _poll(1, title="cap-%d" % n, latest="fix the parser number %d" % n)
        sp.wait_idle()
    assert model.calls == 10


# --- what the model reads -------------------------------------------------------
def test_the_prompt_skips_machine_text():
    from backend.web.core import mailbox
    from backend.web.core.worker_order import fence_text

    fence = fence_text({"only": ["env.py"]}, "orch")
    note, _ = mailbox.render_delivery(
        {"id": "m1", "from": "", "text": "fix lab jobs running out of memory"}
    )
    compaction = (
        "This session is being continued from a previous conversation that ran "
        "out of context. Summary: the user asked me to fix the bell counts."
    )
    text = sp.build_prompt(
        sp.Inputs(
            title="lab-logo",
            repo="lab",
            branch="me/lab-logo",
            task=fence + "\n\nredraw the lab logo as an svg",
            latest=note,
        ),
        first=sp._cut("redraw the lab logo as an svg"),
    )
    assert "redraw the lab logo as an svg" in text
    assert text.count("redraw the lab logo") == 1  # first == task: said once
    assert "MindFlock fence" not in text and "report_result" not in text
    assert "lab jobs" not in text  # a MindFlock message is not the task
    assert "Session name: lab-logo" in text and "Branch: me/lab-logo" in text
    for machine in (compaction, "continue", "yes", note, fence):
        assert sp._th.task_text(machine) == "", machine


def test_the_prompt_asks_for_a_verb_and_its_named_object_and_no_bookkeeping():
    """Pass-1 judge m9: purposes like "Split it across workers" or "Colours
    as design tokens", and ones ending "stop 2 of 3: Let CI settle · +4 −0".
    The rules say the shape, ban the pronoun and the bookkeeping."""
    text = sp.build_prompt(sp.Inputs(title="t", task="export invoices as csv"))
    rules = text.split("Created to:")[0]
    assert "a verb, then the concrete thing it acts on" in rules
    assert "never 'it', 'them', 'this', 'that' or 'things'" in rules
    assert "no route stop or step numbers ('stop 2 of 3')" in rules
    assert "no diff stats ('+4 -0')" in rules
    assert "Reply with the sentence only." in rules
    assert "at most %d characters" % sp.MAX_CHARS in rules
    assert "Created to: export invoices as csv" in text


def test_nothing_but_machine_text_asks_nothing(model):
    sp.row_fields("sp-m", "Continue", sp.Inputs(title="sp-m", latest="continue"))
    assert sp.wait_idle() and model.calls == 0


@pytest.mark.parametrize(
    "raw, want",
    [
        ("Add CSV export to the reports page.", "Add CSV export to the reports page"),
        ('"fix the login redirect loop"\n', "Fix the login redirect loop"),
        ("Purpose: Speed up the importer", "Speed up the importer"),
        ("- Ship the bell count fix", "Ship the bell count fix"),
        (
            "\n\nRun the MindFlock marketing engine daily\nmore text",
            "Run the MindFlock marketing engine daily",
        ),
        ("I'm not sure what this session is for", ""),
        ("What is this session for?", ""),
        ('Session name is "followups", so the goal is', ""),
        ("", ""),
        # Bookkeeping off the end (pass-1 judge m9): route stop numbers and
        # diff stats belong to the session view, not the purpose.
        (
            "Fix the flaky login test · stop 2 of 3: Let CI settle · +4 −0",
            "Fix the flaky login test",
        ),
        ("Draft the 1.4 release notes · +2 −0", "Draft the 1.4 release notes"),
        ("Draft the 1.4 release notes (+12 -3)", "Draft the 1.4 release notes"),
        ("Stop 2 of 3: Let CI settle", ""),
        # A bare pronoun says nothing in a list of 40.
        ("Split it across workers", ""),
        ("Move them to the new schema", ""),
        (
            "Split the billing export across three workers",
            "Split the billing export across three workers",
        ),
        # "it" inside a word is not the pronoun.
        (
            "Edit the item list on the settings page",
            "Edit the item list on the settings page",
        ),
    ],
)
def test_clean_purpose(raw, want):
    assert sp.clean_purpose(raw) == want


def test_a_long_answer_is_cut_at_a_word():
    raw = (
        "Rework the mobile view so the tables and lists made by agents stop "
        "overwhelming the person reading them on a phone"
    )
    got = sp.clean_purpose(raw)
    assert len(got) <= sp.MAX_CHARS
    assert raw.startswith(got) and raw[len(got)] == " "
    dangling = sp.clean_purpose(
        "Make the mobile view calmer by cutting the Claude-generated tables and "
        "lists down"
    )
    assert (
        dangling == "Make the mobile view calmer by cutting the Claude-generated tables"
    )


# --- the switch -----------------------------------------------------------------
def test_off_means_the_rule_headline_and_no_calls(model, monkeypatch):
    sp.set_enabled(False)
    row = _poll(10)
    assert sp.wait_idle() and model.calls == 0
    assert row["purpose_source"] == "prompt"
    assert sp.settings()["setting"] is False
    sp.set_enabled(None)
    assert sp.settings()["enabled"] is True
    monkeypatch.setenv("MINDFLOCK_SESSION_PURPOSES", "0")
    assert sp.enabled() is False


def test_no_model_path_means_off_by_default(model, monkeypatch):
    monkeypatch.setattr(sp, "_PROBE", lambda: False)
    row = _poll(5)
    assert sp.wait_idle() and model.calls == 0
    assert row["purpose_source"] == "prompt"
    assert sp.settings() == {
        "enabled": False,
        "setting": None,
        "available": False,
        "env": "",
    }


def test_the_real_cli_never_runs_under_tests(tmp_path, monkeypatch):
    """No fake injected: the guard keeps the real CLI out of a test."""
    monkeypatch.setenv("MINDFLOCK_SESSION_PURPOSES_FILE", str(tmp_path / "sp.json"))
    sp._reset_for_tests()
    try:
        assert sp.available() is False
        with pytest.raises(RuntimeError):
            sp._run_model("hello")
    finally:
        sp._reset_for_tests()


def test_a_namesake_starts_fresh(model):
    _poll(1)
    assert sp.wait_idle() and model.calls == 1
    other = _inputs()._replace(born="2026-12-14T09:00:00", latest="fix the importer")
    row = sp.row_fields("sp-1", "Fix importer", other)
    assert row["purpose_source"] == "prompt"  # never the old session's purpose
    assert sp.wait_idle() and model.calls == 2


def test_the_settings_routes(model):
    from fastapi.testclient import TestClient

    client = TestClient(server.app)
    got = client.get("/api/session-purposes/settings").json()
    assert got["enabled"] is True and got["setting"] is None
    assert (
        client.put(
            "/api/session-purposes/settings", json={"enabled": "nope"}
        ).status_code
        == 400
    )
    off = client.put("/api/session-purposes/settings", json={"enabled": False})
    assert off.json()["enabled"] is False
    back = client.put("/api/session-purposes/settings", json={"enabled": None})
    assert back.json()["setting"] is None


def test_rows_from_other_devices_pass_through():
    rows = [
        {"title": "rig::a", "task_headline": "Fix A", "purpose": "Fix the rig's A"},
        {"title": "rig::b", "task_headline": "Fix B"},
    ]
    server._purpose_passthrough(rows)
    assert rows[0]["purpose"] == "Fix the rig's A"
    assert "purpose_source" not in rows[0]  # whatever the other server sent
    assert rows[1]["purpose"] == "Fix B" and rows[1]["purpose_source"] == "prompt"


# --- helpers ----------------------------------------------------------------------
def _inst(title, prompt=""):
    # Never registered in ENGINE: these tests must not touch the live state.
    return session.NewInstance(
        session.InstanceOptions(
            title=title, path=".", program="claude", in_place=True, prompt=prompt
        )
    )


@pytest.fixture()
def probes(monkeypatch):
    said = {"prompt": None, "conversation": "c1"}
    monkeypatch.setattr(
        server,
        "_session_last_prompt",
        lambda i: (said["prompt"] or "").split("\n")[0] or None,
    )
    monkeypatch.setattr(server, "_session_last_prompt_full", lambda i: said["prompt"])
    monkeypatch.setattr(server, "_session_conversation", lambda i: said["conversation"])
    monkeypatch.setattr(server, "_session_stage", lambda i: {"stage": "agent"})
    monkeypatch.setattr(server, "_session_tokens", lambda i: {})
    monkeypatch.setattr(server, "_memory_low", lambda: False)
    return said
