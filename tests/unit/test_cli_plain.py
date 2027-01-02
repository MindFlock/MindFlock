"""The plain CLI verbs (SPEC §17.3, T-172): logs, diff, wait, answer, plus
``new --from FILE`` and ``msg NAME... -- TEXT``.

``answer`` is tested through the REAL card route (``POST
/api/decisions/{id}/{op}`` in a TestClient): the CLI's ``client.get`` /
``client.post`` are bridged into the app, so the note rule, the "question
changed" refusal and the effect line are the server's own.
"""

from __future__ import annotations

import subprocess
import io
import json
import time

import pytest

from backend import cli, cli_plain, client
from backend.web.core import decisions as D

from tests.unit.test_decisions import NOW, _review, _row, _seven
from types import SimpleNamespace

BASE = "http://127.0.0.1:8765"


# --------------------------------------------------------------------------- #
# A fake server for the reading verbs
# --------------------------------------------------------------------------- #
class _Api:
    def __init__(self, monkeypatch, instances, routes=None, texts=None):
        self.instances = instances  # a list, or a callable → list
        self.routes = dict(routes or {})
        self.texts = dict(texts or {})
        self.gets, self.posts = [], []
        monkeypatch.setattr(client, "discover", lambda *a, **k: BASE)
        monkeypatch.setattr(client, "get", self._get)
        monkeypatch.setattr(client, "get_text", self._get_text)
        monkeypatch.setattr(client, "post", self._post)

    def _get(self, base, path, timeout=None):
        self.gets.append(path)
        if path == "/api/instances":
            rows = self.instances
            return rows() if callable(rows) else rows
        got = self.routes.get(path)
        if got is None:
            for key, val in self.routes.items():
                if path.startswith(key):
                    got = val
                    break
        if isinstance(got, Exception):
            raise got
        return got() if callable(got) else got

    def _get_text(self, base, path, timeout=None):
        self.gets.append(path)
        got = self.texts[path]
        if isinstance(got, Exception):
            raise got
        return got() if callable(got) else got

    def _post(self, base, path, payload=None, timeout=None):
        self.posts.append((path, payload))
        got = self.routes.get(("POST", path), {})
        if isinstance(got, Exception):
            raise got
        return got


@pytest.fixture(autouse=True)
def _fast(monkeypatch):
    monkeypatch.setattr(cli_plain, "POLL_S", 0.01)


# --------------------------------------------------------------------------- #
# Small parts
# --------------------------------------------------------------------------- #
def test_durations_read_as_a_person_writes_them():
    assert cli_plain.parse_duration("30m") == 1800
    assert cli_plain.parse_duration("10s") == 10
    assert cli_plain.parse_duration("2h") == 7200
    assert cli_plain.parse_duration("90") == 90
    with pytest.raises(Exception):
        cli_plain.parse_duration("soon")


def test_the_terminal_text_has_no_control_codes():
    raw = "\x1b[1;32mok\x1b[0m done\r\nnext\x07 \x1b]0;title\x07line\rover\x1b[2K"
    assert cli_plain.clean_text(raw) == "ok done\nnext line\nover"


def test_the_exit_codes_are_named_and_distinct():
    codes = [
        cli_plain.EXIT_REFUSED,
        cli_plain.EXIT_USAGE,
        cli_plain.EXIT_NOTHING,
        cli_plain.EXIT_CHANGED,
        cli_plain.EXIT_NOT_CONFIRMED,
        cli_plain.EXIT_TIMEOUT,
    ]
    assert codes == [1, 2, 3, 4, 5, 124]


def test_the_help_lists_the_four_verbs_and_the_exit_codes(capsys):
    with pytest.raises(SystemExit):
        cli.main(["--help"])
    out = capsys.readouterr().out
    for verb in ("logs", "diff", "wait", "answer", "status"):
        assert "\n  %s " % verb in out
    with pytest.raises(SystemExit):
        cli.main(["wait", "--help"])
    out = capsys.readouterr().out
    assert "124" in out and "--for" in out


# --------------------------------------------------------------------------- #
# logs
# --------------------------------------------------------------------------- #
def test_logs_prints_the_last_lines_as_text(monkeypatch, capsys):
    text = "\n".join("line %d" % i for i in range(10)) + "\n\x1b[31mred\x1b[0m\n\n"
    _Api(
        monkeypatch,
        [_row("api-auth")],
        texts={"/api/instances/api-auth/history?pane=agent": text},
    )
    assert cli.main(["logs", "api", "-n", "3"]) == 0
    assert capsys.readouterr().out == "line 8\nline 9\nred\n"


def test_logs_of_several_sessions_head_each_one(monkeypatch, capsys):
    _Api(
        monkeypatch,
        [_row("a"), _row("b")],
        texts={
            "/api/instances/a/history?pane=agent": "one\n",
            "/api/instances/b/history?pane=agent": "two\n",
        },
    )
    assert cli.main(["logs", "a", "b"]) == 0
    assert capsys.readouterr().out == "==> a <==\none\n\n==> b <==\ntwo\n"


def test_logs_by_state_reads_every_session_in_it(monkeypatch, capsys):
    api = _Api(
        monkeypatch,
        [_row("a", activity="working"), _row("b"), _row("c", activity="working")],
        texts={
            "/api/instances/a/history?pane=agent": "A\n",
            "/api/instances/c/history?pane=agent": "C\n",
        },
    )
    assert cli.main(["logs", "--state", "working", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [(o["session"], o["state"], o["lines"]) for o in out] == [
        ("a", "working", ["A"]),
        ("c", "working", ["C"]),
    ]
    assert not any("/b/" in g for g in api.gets)


def test_logs_since_reads_the_timed_transcript(monkeypatch, capsys):
    now = time.time()
    blocks = [
        {"kind": "user", "ts": now - 3600, "text": "old ask"},
        {"kind": "user", "ts": now - 120, "text": "add a CSV export"},
        {
            "kind": "tool_call",
            "ts": now - 100,
            "tool": "Bash",
            "summary": "uv run pytest",
        },
        {
            "kind": "assistant",
            "ts": now - 60,
            "text": "Done: \x1b[1mexport\x1b[0m works",
        },
    ]
    _Api(
        monkeypatch,
        [_row("csv-export")],
        routes={
            "/api/instances/csv-export/conversation": {
                "provider": "claude",
                "conversation_id": "c1",
                "blocks": blocks,
                "offset": 10,
                "more": False,
            }
        },
    )
    assert cli.main(["logs", "csv-export", "--since", "10m"]) == 0
    assert capsys.readouterr().out == (
        "> add a CSV export\n  [Bash] uv run pytest\nDone: export works\n"
    )


def test_logs_since_without_a_transcript_says_so_and_prints_the_lines(
    monkeypatch, capsys
):
    _Api(
        monkeypatch,
        [_row("aider-one")],
        routes={
            "/api/instances/aider-one/conversation": {"provider": "", "blocks": []}
        },
        texts={"/api/instances/aider-one/history?pane=agent": "x\ny\n"},
    )
    assert cli.main(["logs", "aider-one", "--since", "5m"]) == 0
    got = capsys.readouterr()
    assert got.out == "x\ny\n"
    assert "keeps no transcript" in got.err


def test_logs_follow_prints_only_new_lines_until_ctrl_c(monkeypatch, capsys):
    screens = iter(["a\nb\n", "a\nb\nc\n", "a\nb\nc\nd\n"])

    def text():
        try:
            return next(screens)
        except StopIteration:
            raise KeyboardInterrupt

    _Api(
        monkeypatch,
        [_row("api-auth")],
        texts={"/api/instances/api-auth/history?pane=agent": text},
    )
    assert cli.main(["logs", "api-auth", "--follow"]) == 130
    assert capsys.readouterr().out == "a\nb\nc\nd\n"


def test_logs_of_an_unknown_name_is_a_usage_error(monkeypatch, capsys):
    _Api(monkeypatch, [_row("api-auth")])
    assert cli.main(["logs", "nope"]) == 2
    assert "no session named 'nope'" in capsys.readouterr().err


def test_new_lines_finds_where_a_redrawn_screen_goes_on():
    assert cli_plain._new_lines([], ["a"]) == ["a"]
    assert cli_plain._new_lines(["a", "b"], ["a", "b", "c"]) == ["c"]
    # Scrolled: the old top is gone, the old tail is found again.
    assert cli_plain._new_lines(["x", "a", "b"], ["a", "b", "c", "d"]) == ["c", "d"]


# --------------------------------------------------------------------------- #
# diff
# --------------------------------------------------------------------------- #
DIFF = (
    "diff --git a/src/export.py b/src/export.py\n"
    "--- a/src/export.py\n+++ b/src/export.py\n@@ -1 +1 @@\n-a\n+b\n"
    "diff --git a/docs/csv.md b/docs/csv.md\n"
    "--- a/docs/csv.md\n+++ b/docs/csv.md\n@@ -0,0 +1 @@\n+hello\n"
)


def test_diff_is_against_the_base_branch_and_takes_files(monkeypatch, capsys):
    api = _Api(
        monkeypatch,
        [_row("csv-export")],
        routes={"/api/instances/csv-export/diff?base=fork": {"content": DIFF}},
    )
    assert cli.main(["diff", "csv-export"]) == 0
    assert capsys.readouterr().out == DIFF
    assert cli.main(["diff", "csv-export", "docs/"]) == 0
    out = capsys.readouterr().out
    assert out.startswith("diff --git a/docs/csv.md") and "export.py" not in out
    assert cli.main(["diff", "csv-export", "*.py"]) == 0
    out = capsys.readouterr().out
    assert "src/export.py" in out and "csv.md" not in out
    assert api.gets.count("/api/instances/csv-export/diff?base=fork") == 3


def test_diff_stat_prints_the_two_facts(monkeypatch, capsys):
    facts = {
        "files": [
            {
                "path": "src/export.py",
                "added": 40,
                "removed": 2,
                "also_changed_by": ["billing-export"],
                "also_more": 0,
                "imported_by": 3,
            },
            {"path": "docs/csv.md", "added": 9, "removed": 0, "imported_by": 0},
        ],
        "imports_partial": False,
    }
    _Api(
        monkeypatch,
        [_row("csv-export"), _row("billing-export")],
        routes={"/api/instances/csv-export/diff/facts": facts},
    )
    assert cli.main(["diff", "csv-export", "--stat"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert out[0].startswith("src/export.py")
    assert out[0].split("  ", 1)[1].split() == (
        "+40 -2 also changed by billing-export · 3 files import it".split()
    )
    assert out[1].split() == ["docs/csv.md", "+9", "-0"]
    assert out[2] == "2 files changed, +49 -2"


def test_diff_a_second_word_that_is_a_session_is_a_session(monkeypatch, capsys):
    _Api(
        monkeypatch,
        [_row("a"), _row("b")],
        routes={
            "/api/instances/a/diff?base=fork": {"content": ""},
            "/api/instances/b/diff?base=fork": {"content": DIFF},
        },
    )
    assert cli.main(["diff", "a", "b", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [o["session"] for o in out] == ["a", "b"]


def test_diff_an_error_from_git_is_exit_1(monkeypatch, capsys):
    _Api(
        monkeypatch,
        [_row("a")],
        routes={"/api/instances/a/diff?base=fork": {"content": "", "error": "bad ref"}},
    )
    assert cli.main(["diff", "a"]) == 1
    assert "bad ref" in capsys.readouterr().err


# --------------------------------------------------------------------------- #
# wait
# --------------------------------------------------------------------------- #
REVIEW_HEADLINE = "You can now download invoices as a CSV file"


def _review_card(title="csv-export"):
    return {
        "id": "review-abc",
        "kind": "review",
        "session": {"title": title},
        "headline": REVIEW_HEADLINE,
    }


def test_wait_for_review_returns_with_the_headline(monkeypatch, capsys):
    state = {"n": 0}

    def rows():
        state["n"] += 1
        done = state["n"] >= 3
        return [_row("csv-export", activity="idle" if done else "working")]

    def decisions():
        return {"cards": [_review_card()] if state["n"] >= 3 else []}

    _Api(monkeypatch, rows, routes={"/api/decisions": decisions})
    assert cli.main(["wait", "csv-export", "--for", "review"]) == 0
    assert capsys.readouterr().out == 'csv-export  review   "%s"\n' % REVIEW_HEADLINE


def test_wait_returns_within_two_seconds_of_the_finish(monkeypatch, capsys):
    """Acceptance: `wait csv-export --for review` returns within 2 s of the
    session finishing, at the real poll interval."""
    monkeypatch.setattr(cli_plain, "POLL_S", 1.0)
    # The command's clock is virtual: its sleeps move it on, nothing else
    # does, so "within 2 s" counts the polls it chose, not how busy the
    # runner was (on the wall clock 1.5 s of room was all there was).
    now = [1000.0]
    monkeypatch.setattr(
        cli_plain,
        "time",
        SimpleNamespace(
            monotonic=lambda: now[0],
            time=lambda: now[0],
            sleep=lambda s: now.__setitem__(0, now[0] + s),
        ),
    )
    finish = now[0] + 0.5

    def done():
        return now[0] >= finish

    _Api(
        monkeypatch,
        lambda: [_row("csv-export", activity="idle" if done() else "working")],
        routes={
            "/api/decisions": lambda: {"cards": [_review_card()] if done() else []}
        },
    )
    assert cli.main(["wait", "csv-export", "--for", "review"]) == 0
    assert 0 <= now[0] - finish < 2.0
    assert REVIEW_HEADLINE in capsys.readouterr().out


def test_wait_default_is_until_it_needs_you(monkeypatch, capsys):
    asking = {"kind": "question", "ts": NOW, "text": "Skip archived projects too?"}
    calls = {"n": 0}

    def rows():
        calls["n"] += 1
        if calls["n"] < 2:
            return [_row("search-index", activity="working")]
        return [_row("search-index", asking=asking)]

    _Api(monkeypatch, rows, routes={"/api/decisions": {"cards": []}})
    assert cli.main(["wait", "search-index", "--json"]) == 0
    line = json.loads(capsys.readouterr().out)
    assert line["session"] == "search-index"
    assert line["state"] == "asks" and line["state_id"] == "asks"
    assert line["headline"] == "Skip archived projects too?"


def test_wait_for_several_prints_one_line_each_and_waits_for_all(monkeypatch, capsys):
    calls = {"n": 0}

    def rows():
        calls["n"] += 1
        return [
            _row("a", activity="idle"),
            _row("b", activity="idle" if calls["n"] >= 3 else "working"),
        ]

    _Api(monkeypatch, rows, routes={"/api/decisions": {"cards": []}})
    assert cli.main(["wait", "a", "b", "--for", "idle"]) == 0
    out = capsys.readouterr().out.splitlines()
    assert [x.split()[:2] for x in out] == [["a", "idle"], ["b", "idle"]]


def test_wait_times_out_with_124(monkeypatch, capsys):
    _Api(
        monkeypatch,
        [_row("api-auth", activity="working")],
        routes={"/api/decisions": {"cards": []}},
    )
    assert cli.main(["wait", "api-auth", "--timeout", "0.1"]) == 124
    assert "still waiting on api-auth" in capsys.readouterr().err


def test_wait_for_any_stops_wherever_it_stops(monkeypatch, capsys):
    _Api(
        monkeypatch,
        [_row("a", activity="idle"), _row("b", pr_merged=True)],
        routes={"/api/decisions": {"cards": []}},
    )
    assert cli.main(["wait", "a", "b", "--for", "any"]) == 0
    out = capsys.readouterr().out.split()
    assert "idle" in out and "landed" in out


def test_wait_on_a_session_that_goes_away_is_exit_1(monkeypatch, capsys):
    calls = {"n": 0}

    def rows():
        calls["n"] += 1
        return [_row("a", activity="working")] if calls["n"] < 2 else []

    _Api(monkeypatch, rows, routes={"/api/decisions": {"cards": []}})
    assert cli.main(["wait", "a"]) == 1
    assert "a is gone" in capsys.readouterr().err


# --------------------------------------------------------------------------- #
# answer, through the real card route
# --------------------------------------------------------------------------- #
@pytest.fixture
def app(monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    from fastapi.testclient import TestClient

    from backend.web import server

    return TestClient(server.app)


class _Bridge:
    """The CLI's client calls answered by the real app (instances faked)."""

    def __init__(self, monkeypatch, tc, rows):
        self.tc, self.rows = tc, rows
        self.posts = []
        monkeypatch.setattr(client, "discover", lambda *a, **k: BASE)
        monkeypatch.setattr(client, "get", self.get)
        monkeypatch.setattr(client, "post", self.post)

    def _out(self, r):
        body = r.json() if r.content else None
        if r.status_code >= 400:
            msg = (body or {}).get("error") if isinstance(body, dict) else ""
            raise client.ApiError(r.status_code, str(msg or r.status_code), body)
        return body

    def get(self, base, path, timeout=None):
        if path == "/api/instances":
            return self.rows
        return self._out(self.tc.get(path))

    def post(self, base, path, payload=None, timeout=None):
        self.posts.append((path, payload))
        return self._out(self.tc.post(path, json=payload or {}))


@pytest.fixture
def steps(monkeypatch):
    """The card's own steps (in-process calls to other endpoints), recorded;
    a review's verdict answers with its detail, as the real one does."""
    from backend.web.routes import decisions as R

    seen = []

    async def fake(request, method, path, body):
        seen.append((method, path, body))
        if path.endswith("/verdict"):
            return 200, {"ok": True, "detail": "On its way: commit, push, open PR"}
        return 200, {"ok": True}

    monkeypatch.setattr(R, "_call", fake)
    return seen


def _serve(monkeypatch, *lists):
    """``D.decisions`` answers each list in turn (the last one after that)."""
    lists = list(lists)

    def decisions(session=""):
        return lists.pop(0) if len(lists) > 1 else lists[0]

    monkeypatch.setattr(D, "decisions", decisions)
    monkeypatch.setattr(D, "button_words", lambda: "friendly")
    monkeypatch.setattr(D, "poke", lambda: None)


def _shipping_review():
    """csv-export's review whose Yes commits, pushes and opens a PR."""
    rows = [_row("csv-export")]
    cards = D.build(
        rows,
        [],
        now=NOW,
        reviews=[_review()],
        autopilot={"csv-export": {"depth": "pr", "base": "main"}},
    )
    return rows, cards


def test_a_no_without_a_note_exits_with_the_servers_reason(
    monkeypatch, capsys, app, steps
):
    cards = _seven()
    _serve(monkeypatch, cards)
    rows = [_row("billing-export", activity="offline"), _row("csv-export")]
    bridge = _Bridge(monkeypatch, app, rows)
    review = next(c for c in cards if c["kind"] == "review")
    assert cli.main(["answer", "csv-export", "no"]) == 1
    err = capsys.readouterr().err
    assert D.note_refusal(review) in err  # "Say why: csv-export reads your note…"
    assert steps == []  # nothing reached the agent
    assert bridge.posts == [("/api/decisions/%s/no" % review["id"], {})]


def test_a_no_with_a_note_gets_the_note_to_the_agent(monkeypatch, capsys, app, steps):
    cards = _seven()
    _serve(monkeypatch, cards)
    _Bridge(monkeypatch, app, [_row("csv-export")])
    note = "keep the old column names"
    assert cli.main(["answer", "csv-export", "no", "--note", note]) == 0
    assert [b for _, p, b in steps if p.endswith("/verdict")] == [
        {"verdict": "send_back", "note": note}
    ]
    out = capsys.readouterr().out
    assert out.startswith("csv-export: Invoices can now be downloaded")
    assert "You say why and the agent fixes it" in out


def test_an_outward_yes_asks_first_and_waits_for_y(monkeypatch, capsys, app, steps):
    rows, cards = _shipping_review()
    _serve(monkeypatch, cards)
    bridge = _Bridge(monkeypatch, app, rows)
    monkeypatch.setattr(cli_plain, "_stdin_is_tty", lambda: True)
    asked = []
    monkeypatch.setattr("builtins.input", lambda q: asked.append(q) or "n")  # first: no
    assert cli.main(["answer", "csv-export", "yes"]) == 5
    assert asked == [
        "This pushes feat/csv-export and opens a PR into main. Go on? [y/N] "
    ]
    assert bridge.posts == [] and steps == []
    monkeypatch.setattr("builtins.input", lambda q: "y")
    assert cli.main(["answer", "csv-export", "yes"]) == 0
    out = capsys.readouterr().out
    assert "Commits, pushes and opens a PR into main" in out
    assert "On its way: commit, push, open PR" in out
    assert [p for _, p, _ in steps] == ["/api/todo/review/c_csv/verdict"]


def test_an_outward_yes_with_no_terminal_needs_yes(monkeypatch, capsys, app, steps):
    rows, cards = _shipping_review()
    _serve(monkeypatch, cards)
    bridge = _Bridge(monkeypatch, app, rows)
    monkeypatch.setattr(cli_plain, "_stdin_is_tty", lambda: False)
    assert cli.main(["answer", "csv-export", "yes"]) == 5
    assert "--yes" in capsys.readouterr().err
    assert bridge.posts == []
    assert cli.main(["answer", "csv-export", "yes", "--yes"]) == 0
    assert len(steps) == 1


def test_far_moves_this_cards_chip_then_presses_it(monkeypatch, capsys, app, steps):
    """`--far` is the card's chip and then its one button (T-177): the same
    two requests the app makes, and the server's words for the new end."""
    from backend.web.core import carry

    rows = [_row("csv-export")]

    def decisions(session=""):
        return D.build(
            rows,
            [],
            now=NOW,
            reviews=[_review()],
            autopilot={"csv-export": {"depth": "pr", "base": "main"}},
            carry=carry.snapshot([]),
        )

    monkeypatch.setattr(D, "decisions", decisions)
    monkeypatch.setattr(D, "button_words", lambda: "friendly")
    monkeypatch.setattr(D, "poke", lambda: None)
    bridge = _Bridge(monkeypatch, app, rows)
    (card,) = decisions()
    assert cli.main(["answer", "csv-export", "yes", "--far", "commit", "--yes"]) == 0
    assert [p for p, _ in bridge.posts] == [
        "/api/carry/cards/%s" % card["id"],
        "/api/decisions/%s/yes" % card["id"],
    ]
    assert bridge.posts[0][1] == {"far": "commit"}
    sent = bridge.posts[1][1]
    assert sent["far"] == "commit"
    assert sent["words"] == {
        "label": "Looks great: commit",
        "effect": "Commits the work on feat/csv-export",
    }
    # …and the verdict got exactly that far, which the server checks.
    (verdict,) = [b for _, p, b in steps if p.endswith("/verdict")]
    assert verdict["far"] == "commit"
    out = capsys.readouterr().out
    assert "After Yes: commit · this card only" in out


def test_far_that_matches_presses_without_touching_the_chip(
    monkeypatch, capsys, app, steps
):
    rows, cards = _shipping_review()
    _serve(monkeypatch, cards)
    bridge = _Bridge(monkeypatch, app, rows)
    assert cli.main(["answer", "csv-export", "yes", "--far", "pr", "--yes"]) == 0
    assert [p for p, _ in bridge.posts] == ["/api/decisions/%s/yes" % cards[0]["id"]]
    assert bridge.posts[0][1]["far"] == "pr"


def test_a_question_that_changed_is_never_answered(monkeypatch, capsys, app, steps):
    """The card read is not the card when the answer lands: the server
    refuses (404 gone) and nothing is pressed."""
    asking = lambda seq: {  # noqa: E731
        "kind": "dialog",
        "ts": NOW - 60,
        "seq": seq,
        "dialog": {
            "question": "Do you want to proceed?",
            "command": "ls build",
            "parsed": True,
            "options": [
                {"label": "Yes", "kind": "yes", "key": "1"},
                {"label": "No", "kind": "no", "key": "3"},
            ],
        },
        "dialog_id": "d%d" % seq,
    }

    def cards_for(seq):
        rows = [_row("api-auth", activity="clarify", asking=asking(seq))]
        from backend.web.core import outbox

        waiting = outbox.build(rows, [], {}, now=NOW, today_start=NOW - 3600)["groups"][
            "waiting"
        ]
        return rows, D.build(rows, waiting, now=NOW)

    rows, first = cards_for(4)
    _rows, second = cards_for(5)
    assert first[0]["id"] != second[0]["id"]
    _serve(monkeypatch, first, second)
    _Bridge(monkeypatch, app, rows)
    assert cli.main(["answer", "api-auth", "yes"]) == 4
    assert "no longer waiting" in capsys.readouterr().err
    assert steps == []


def test_a_permission_held_by_its_command_says_the_command_and_its_risk():
    """Round 2: an rm is careful by its command, not by a failed check; the
    CLI's question says what runs and what can't be taken back."""
    card = {
        "kind": "permission",
        "yes": {"label": "Yes", "effect": "Runs this one command", "careful": True},
        "answer": {
            "what": {"command": "rm -rf build"},
            "risk": "That can't be undone.",
        },
    }
    said = cli_plain._outward_question(card, {})
    assert said == "This runs rm -rf build. That can't be undone. Go on?"
    assert "check failed" not in said


def test_a_prompt_that_moved_on_under_the_card_exits_changed(monkeypatch, capsys, app):
    """The card is still listed, but the prompt on screen is already the
    next one (the row a poll behind): /answer refuses the press, the CLI
    says so in the server's words and exits "changed", not "refused"."""
    from backend.web.core import agent_io
    from backend.web.routes import decisions as R

    async def moved_on(request, method, path, body):
        return 409, {"error": agent_io.PROMPT_CHANGED_TEXT, "dialog_changed": True}

    monkeypatch.setattr(R, "_call", moved_on)
    cards = _seven()
    _serve(monkeypatch, cards)
    _Bridge(monkeypatch, app, [_row("csv-export")])
    assert cli.main(["answer", "csv-export", "yes"]) == cli_plain.EXIT_CHANGED
    err = capsys.readouterr().err
    assert "Not answered: The prompt changed before this answer arrived" in err
    assert "nothing was typed" in err


def test_card_pins_the_answer_to_the_question_seen(monkeypatch, capsys, app, steps):
    cards = _seven()
    _serve(monkeypatch, cards)
    bridge = _Bridge(monkeypatch, app, [_row("csv-export")])
    assert cli.main(["answer", "csv-export", "no", "--note", "x", "--card", "old"]) == 4
    assert "changed since you saw it" in capsys.readouterr().err
    assert bridge.posts == []


def test_answer_takes_whole_names_and_never_a_state(monkeypatch, capsys, app, steps):
    _serve(monkeypatch, _seven())
    bridge = _Bridge(monkeypatch, app, [_row("csv-export")])
    assert cli.main(["answer", "csv", "no", "--note", "x"]) == 2
    assert "did you mean csv-export" in capsys.readouterr().err
    with pytest.raises(SystemExit) as exc:
        cli.main(["answer", "--state", "review", "yes"])
    assert exc.value.code == 2
    assert bridge.posts == [] and steps == []


def test_nothing_to_answer_is_exit_3(monkeypatch, capsys, app, steps):
    _serve(monkeypatch, [])
    _Bridge(monkeypatch, app, [_row("api-auth", activity="working")])
    assert cli.main(["answer", "api-auth", "yes"]) == 3
    assert "no card waits on you there" in capsys.readouterr().err


def test_pick_chooses_a_row_of_a_choice(monkeypatch, capsys, app, steps):
    ctx = D._Ctx({}, {}, {}, "friendly", NOW)
    card = D._card(
        ctx,
        "choice",
        "pick:add-redis",
        "add-redis",
        NOW - 30,
        "Which cache should it use?",
        "blocked",
        yes=None,
        no=None,
        acts={
            "pick_1": [D._post("/api/instances/add-redis/answer", {"keys": ["1"]})],
            "pick_2": [D._post("/api/instances/add-redis/answer", {"keys": ["2"]})],
        },
        choice={
            "options": [
                {"key": "1", "label": "Redis", "op": "pick_1"},
                {"key": "2", "label": "Memcached", "op": "pick_2"},
            ],
            "more": False,
        },
    )
    _serve(monkeypatch, [card])
    _Bridge(monkeypatch, app, [_row("add-redis")])
    assert cli.main(["answer", "add-redis", "yes"]) == 3
    assert "--pick N (1) Redis; 2) Memcached)" in capsys.readouterr().err
    assert cli.main(["answer", "add-redis", "--pick", "2"]) == 0
    assert steps == [("POST", "/api/instances/add-redis/answer", {"keys": ["2"]})]
    assert "Memcached" in capsys.readouterr().out


def test_undo_takes_back_a_review_yes_that_shipped_nothing(monkeypatch, capsys):
    review = dict(_review(), verdict={"state": "looks_good"})
    card_id = cli_plain._review_card_id(review)
    assert card_id == D._card_id(
        "review", "check:%s@%s" % (review["id"], review["finished_at"])
    )
    api = _Api(
        monkeypatch,
        [_row("csv-export")],
        routes={
            "/api/decisions?answers=1": {
                "answers": [
                    {
                        "card": card_id,
                        "kind": "review",
                        "op": "yes",
                        "session": "csv-export",
                        "said": "Looks great: mark it reviewed",
                    }
                ]
            },
            "/api/todo/review?all=1": {"cards": [review]},
        },
    )
    assert cli.main(["answer", "csv-export", "--undo"]) == 0
    assert api.posts == [
        ("/api/todo/review/c_csv/verdict", {"verdict": "reopen"}),
        ("/api/decisions/answers", {"card": card_id, "undone": True}),
    ]
    assert "back on your list" in capsys.readouterr().out


def test_undo_of_an_answer_already_sent_says_so(monkeypatch, capsys):
    api = _Api(
        monkeypatch,
        [_row("api-auth")],
        routes={
            "/api/decisions?answers=1": {
                "answers": [
                    {
                        "card": "permission-1",
                        "kind": "permission",
                        "op": "yes",
                        "session": "api-auth",
                        "said": "Sure, just this once",
                    }
                ]
            }
        },
    )
    assert cli.main(["answer", "--undo"]) == 1
    assert "it was sent already" in capsys.readouterr().err
    assert api.posts == []


# --------------------------------------------------------------------------- #
# msg NAME... -- TEXT, new --from FILE
# --------------------------------------------------------------------------- #
def _mail(monkeypatch, titles):
    return _Api(
        monkeypatch,
        [_row(t) for t in titles],
        routes={},
    )


def test_msg_with_dashes_reaches_every_name_and_counts(monkeypatch, capsys):
    api = _mail(monkeypatch, ["api-auth", "flaky-ci"])
    argv = ["msg", "api-auth", "flaky-ci", "--", "use", "the", "new", "error", "format"]
    assert cli.main(argv) == 0
    body = {"text": "use the new error format", "from": "", "delivery": "auto"}
    assert api.posts == [
        ("/api/instances/api-auth/messages", body),
        ("/api/instances/flaky-ci/messages", body),
    ]
    assert "2 of 2 sessions got it" in capsys.readouterr().out


def test_msg_text_after_dashes_that_names_a_session_stays_text(monkeypatch):
    api = _mail(monkeypatch, ["api-auth", "flaky-ci"])
    assert cli.main(["msg", "api", "--", "flaky-ci", "is", "broken"]) == 0
    assert [(p, b["text"]) for p, b in api.posts] == [
        ("/api/instances/api-auth/messages", "flaky-ci is broken")
    ]


def test_msg_by_state(monkeypatch, capsys):
    api = _Api(
        monkeypatch,
        [_row("a", activity="working"), _row("b"), _row("c", activity="working")],
    )
    assert cli.main(["msg", "--state", "working", "--", "rebase on main"]) == 0
    assert [p for p, _ in api.posts] == [
        "/api/instances/a/messages",
        "/api/instances/c/messages",
    ]
    assert "2 of 2 sessions got it" in capsys.readouterr().out


def test_msg_names_are_all_checked_before_any_is_sent(monkeypatch, capsys):
    api = _mail(monkeypatch, ["api-auth"])
    assert cli.main(["msg", "api-auth", "nope", "--", "hi"]) == 2
    assert api.posts == []


def test_msg_without_text_is_a_usage_error(monkeypatch, capsys):
    _mail(monkeypatch, ["api-auth"])
    assert cli.main(["msg", "api-auth"]) == 2


def test_new_from_file_starts_one_session_per_line(monkeypatch, capsys, tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)  # a project
    f = tmp_path / "tasks.txt"
    f.write_text(
        "# tonight\nAdd a CSV export to invoices\n\nFix the flaky CI job\n"
        "Add a CSV export to invoices\n"
    )
    api = _Api(monkeypatch, [_row("fix-the-flaky-ci")])
    assert cli.main(["new", str(tmp_path), "--from", str(f)]) == 0
    titles = [b["title"] for _, b in api.posts]
    assert titles == [
        "add-a-csv-export",
        "fix-the-flaky-ci-2",
        "add-a-csv-export-2",
    ]
    assert [b["prompt"] for _, b in api.posts][1] == "Fix the flaky CI job"
    assert all(b["repo_path"] == str(tmp_path) for _, b in api.posts)
    out = capsys.readouterr().out
    assert "started add-a-csv-export\n" in out and "3 of 3 sessions started" in out


def test_new_from_stdin(monkeypatch, capsys, tmp_path):
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)  # a project
    api = _Api(monkeypatch, [])
    monkeypatch.setattr("sys.stdin", io.StringIO("one task\n"))
    assert cli.main(["new", str(tmp_path), "--from", "-"]) == 0
    assert [b["prompt"] for _, b in api.posts] == ["one task"]


# --------------------------------------------------------------------------- #
# status: T-173's, still the one count line
# --------------------------------------------------------------------------- #
def test_status_is_still_the_one_count_line(monkeypatch, capsys):
    _Api(
        monkeypatch,
        [],
        routes={
            "/api/decisions": {"count": 2, "counts": {"blocked": 1, "to_check": 1}}
        },
    )
    assert cli.main(["status"]) == 0
    assert capsys.readouterr().out == "2 need you: 1 waiting · 1 to check\n"
