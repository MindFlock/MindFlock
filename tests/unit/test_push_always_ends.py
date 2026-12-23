"""A push always ends with a word (core.live_stage).

The Push button types ``git push`` into the session's shell and returns; a
watcher says ``session.pushed`` when the branch is on origin. A push git
refused for a reason that is not a sign-in, or one that never landed, said
nothing: the header read "pushing" until the browser's own limit. Both end
with ``session.push_failed`` now, with where to look."""

from __future__ import annotations

import asyncio
import time

from backend.web.core import events, live_stage


def _rec(tmp_path, text=None):
    log = tmp_path / "push.log"
    if text is not None:
        log.write_text(text)
    return {
        "wt": "/wt",
        "reason": "push",
        "push_log": str(log),
        "last_sig": None,
        "until": 0.0,
    }


def test_a_rejected_push_is_read_from_its_log(tmp_path):
    rec = _rec(
        tmp_path,
        "To example.test:team/app.git\n"
        " ! [rejected]        HEAD -> fix (fetch first)\n"
        "error: failed to push some refs to 'example.test:team/app.git'\n",
    )
    hint = live_stage._push_refused(rec)
    assert hint["id"] == "git"
    assert hint["message"].startswith("! [rejected]")
    assert "Shell tab" in hint["fix"]
    assert "failed to push some refs" in hint["detail"]


def test_a_push_still_running_or_done_is_not_a_refusal(tmp_path):
    assert live_stage._push_refused(_rec(tmp_path)) is None  # no log yet
    ok = _rec(
        tmp_path,
        "Enumerating objects: 5, done.\nremote: Resolving deltas: 100%\n * [new branch]      HEAD -> fix\n",
    )
    assert live_stage._push_refused(ok) is None


def test_the_watcher_says_so_when_its_time_runs_out(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(events.BUS, "emit", lambda name, **kw: seen.append((name, kw)))
    rec = _rec(tmp_path)
    rec["until"] = time.monotonic() - 1  # the deadline has passed
    asyncio.run(live_stage._loop("s1", rec))
    assert [n for n, _ in seen] == ["session.push_failed"]
    data = seen[0][1]["data"]
    assert data["reason"] == "no_word"
    assert "did not reach origin" in data["message"]
    assert "Push again" in data["fix"]


def test_a_commit_watch_running_out_says_nothing(tmp_path, monkeypatch):
    seen = []
    monkeypatch.setattr(events.BUS, "emit", lambda name, **kw: seen.append(name))
    rec = _rec(tmp_path)
    rec["reason"] = "commit"
    rec["until"] = time.monotonic() - 1
    asyncio.run(live_stage._loop("s1", rec))
    assert seen == []
