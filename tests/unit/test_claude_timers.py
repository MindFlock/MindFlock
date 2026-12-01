"""Timers a Claude Code session armed inside itself (``providers.claude_timers``).

The record shapes are the ones Claude Code 2.1.333 wrote on 2026-12-01 for a
real ``ScheduleWakeup`` and ``CronCreate`` (``toolUseResult.scheduledFor``;
``{id, recurring, nextFireAt}``; ``system``/``scheduled_task_fire`` with
``taskId``). Synthetic transcripts in tmp, nothing read from ~/.claude.
"""

from __future__ import annotations

import datetime as _dt
import json

import pytest

from backend.providers import claude_timers as ct

NOW = 1_800_000_000.0


def _iso(t):
    return (
        _dt.datetime.fromtimestamp(t, _dt.timezone.utc)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _use(tid, name, inp, t, sidechain=False):
    return {
        "type": "assistant",
        "isSidechain": sidechain,
        "timestamp": _iso(t),
        "message": {
            "role": "assistant",
            "content": [{"type": "tool_use", "id": tid, "name": name, "input": inp}],
        },
    }


def _res(tid, result, t, text="ok"):
    return {
        "type": "user",
        "isSidechain": False,
        "timestamp": _iso(t),
        "message": {
            "role": "user",
            "content": [{"type": "tool_result", "tool_use_id": tid, "content": text}],
        },
        "toolUseResult": result,
    }


def _wakeup(tid, at, t):
    return [
        _use(
            tid, "ScheduleWakeup", {"delaySeconds": int(at - t), "prompt": "/loop"}, t
        ),
        _res(tid, {"scheduledFor": int(at * 1000), "clampedDelaySeconds": 60}, t),
    ]


def _cron(tid, cid, at, t, recurring=False):
    return [
        _use(tid, "CronCreate", {"cron": "4 12 1 12 *", "prompt": "p"}, t),
        _res(
            tid,
            {
                "id": cid,
                "humanSchedule": "4 12 1 12 *",
                "recurring": recurring,
                "durable": False,
                "nextFireAt": int(at * 1000),
            },
            t,
        ),
    ]


def _fire(cid, t):
    return {
        "type": "system",
        "subtype": "scheduled_task_fire",
        "isSidechain": False,
        "timestamp": _iso(t),
        "taskId": cid,
    }


@pytest.fixture
def transcript(tmp_path):
    p = tmp_path / "s.jsonl"

    def write(*records):
        lines = []
        for r in records:
            for x in r if isinstance(r, list) else [r]:
                lines.append(json.dumps(x))
        # Unrelated noise around them.
        lines.insert(0, json.dumps({"type": "user", "message": {"content": "hi"}}))
        p.write_text("\n".join(lines) + "\nnot json\n")
        ct._CACHE.clear()
        return str(p)

    return write


def test_no_transcript_or_no_timers_is_nothing(transcript, tmp_path):
    assert ct.pending(None, NOW) == []
    assert ct.pending(str(tmp_path / "missing.jsonl"), NOW) == []
    assert ct.pending(transcript(), NOW) == []


def test_a_wakeup_is_pending_until_its_time(transcript):
    p = transcript(_wakeup("t1", NOW + 600, NOW - 10))
    assert ct.pending(p, NOW) == [{"kind": "wakeup", "at": NOW + 600}]
    # It fired (and the agent did not re-arm): nothing pending.
    assert ct.pending(p, NOW + 600 + ct.WAKEUP_SLACK_S + 1) == []


def test_the_newest_wakeup_call_rules(transcript):
    p = transcript(
        _wakeup("t1", NOW + 600, NOW - 100),
        _use("t2", "ScheduleWakeup", {"stop": True}, NOW - 50),
        _res("t2", {}, NOW - 50),
    )
    assert ct.pending(p, NOW) == []  # /loop stopped
    p = transcript(
        _wakeup("t1", NOW - 300, NOW - 900),  # fired long ago
        _wakeup("t3", NOW + 1200, NOW - 5),  # re-armed after it
    )
    assert ct.pending(p, NOW) == [{"kind": "wakeup", "at": NOW + 1200}]


def test_a_one_shot_cron_is_pending_until_it_fires(transcript):
    p = transcript(_cron("t1", "c1", NOW + 300, NOW - 60))
    assert ct.pending(p, NOW) == [{"kind": "cron", "id": "c1", "at": NOW + 300}]
    p = transcript(_cron("t1", "c1", NOW - 60, NOW - 600), _fire("c1", NOW - 60))
    assert ct.pending(p, NOW) == []
    # Never fired and long past its time: the CLI that held it is gone.
    p = transcript(_cron("t1", "c1", NOW - ct.ONESHOT_LATE_S - 5, NOW - 7200))
    assert ct.pending(p, NOW) == []


def test_a_recurring_cron_is_pending_until_deleted_or_expired(transcript):
    p = transcript(
        _cron("t1", "c1", NOW + 60, NOW - 3600, recurring=True),
        _fire("c1", NOW - 1800),
    )
    assert ct.pending(p, NOW) == [{"kind": "cron", "id": "c1", "at": NOW + 60}]
    p = transcript(
        _cron("t1", "c1", NOW + 60, NOW - 3600, recurring=True),
        _use("t2", "CronDelete", {"id": "c1"}, NOW - 10),
    )
    assert ct.pending(p, NOW) == []
    p = transcript(_cron("t1", "c1", NOW + 60, NOW - ct.RECURRING_MAX_S - 1, True))
    assert ct.pending(p, NOW) == []


def test_a_subagents_or_a_failed_calls_timers_do_not_count(transcript):
    side = _wakeup("t1", NOW + 600, NOW - 10)
    side[0]["isSidechain"] = side[1]["isSidechain"] = True
    assert ct.pending(transcript(side), NOW) == []
    failed = _cron("t2", "c2", NOW + 300, NOW - 10)
    failed[1]["message"]["content"][0]["is_error"] = True
    assert ct.pending(transcript(failed), NOW) == []


def test_the_scan_is_cached_by_the_files_size_and_mtime(transcript, monkeypatch):
    p = transcript(_wakeup("t1", NOW + 600, NOW - 10))
    calls = []
    real = ct._parse
    monkeypatch.setattr(ct, "_parse", lambda path: calls.append(path) or real(path))
    ct.scan_file(p)
    ct.scan_file(p)
    assert len(calls) == 1


def test_the_claude_provider_reads_this_windows_transcript(monkeypatch, tmp_path):
    from backend.providers import claude as claude_mod
    from backend.providers import resolve

    p = tmp_path / "x.jsonl"
    p.write_text(
        "\n".join(json.dumps(r) for r in _wakeup("t1", 4_000_000_000, NOW)) + "\n"
    )
    ct._CACHE.clear()
    seen = []

    def _found(workdir, session_name=""):
        seen.append((workdir, session_name))
        return (0.0, 0, str(p))

    monkeypatch.setattr(claude_mod, "_session_transcript", _found)
    got = resolve("claude").pending_timers("mindflock_w", "/wt")
    assert got == [{"kind": "wakeup", "at": 4_000_000_000.0}]
    assert seen == [("/wt", "mindflock_w")]
    # No transcript for this window: nothing (never someone else's).
    monkeypatch.setattr(claude_mod, "_session_transcript", lambda w, s="": None)
    assert resolve("claude").pending_timers("mindflock_w", "/wt") == []
    # Another CLI has no such notion.
    assert resolve("aider").pending_timers("mindflock_w", "/wt") is None
