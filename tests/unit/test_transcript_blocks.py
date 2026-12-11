"""core.transcript_blocks: a Claude / Codex transcript as typed blocks, read
incrementally by byte offset, plus the /conversation route."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from backend.web.core import transcript_blocks as tb


def _line(obj) -> str:
    # The CLIs write compact JSON (no spaces); the indexer's pre-filter
    # relies on that, so the fixtures do too.
    return json.dumps(obj, separators=(",", ":")) + "\n"


def claude_records():
    ts = "2026-12-01T10:00:00.000Z"
    return [
        {
            "type": "user",
            "timestamp": ts,
            "message": {"role": "user", "content": "Fix the login bug"},
        },
        {
            "type": "user",
            "isMeta": True,
            "timestamp": ts,
            "message": {"content": "meta noise"},
        },
        {
            "type": "user",
            "timestamp": ts,
            "message": {"content": "<command-name>/model</command-name>"},
        },
        {
            "type": "assistant",
            "timestamp": ts,
            "message": {
                "content": [
                    {"type": "thinking", "thinking": "private"},
                    {"type": "text", "text": "Looking at auth.py"},
                    {
                        "type": "tool_use",
                        "id": "t1",
                        "name": "Bash",
                        "input": {"command": "pytest -q tests/test_auth.py"},
                    },
                    {
                        "type": "tool_use",
                        "id": "t2",
                        "name": "Edit",
                        "input": {
                            "file_path": "/w/auth.py",
                            "old_string": "a = 1\nb = 2\n",
                            "new_string": "a = 1\nb = 3\n",
                        },
                    },
                    {
                        "type": "tool_use",
                        "id": "t3",
                        "name": "TodoWrite",
                        "input": {
                            "todos": [
                                {
                                    "content": "Reproduce",
                                    "status": "completed",
                                    "activeForm": "x",
                                },
                                {
                                    "content": "Fix it",
                                    "status": "in_progress",
                                    "activeForm": "y",
                                },
                            ]
                        },
                    },
                ]
            },
        },
        {
            "type": "user",
            "timestamp": ts,
            "toolUseResult": {
                "filePath": "/w/auth.py",
                "structuredPatch": [
                    {
                        "oldStart": 10,
                        "oldLines": 1,
                        "newStart": 10,
                        "newLines": 1,
                        "lines": ["-b = 2", "+b = 3"],
                    }
                ],
            },
            "message": {
                "content": [
                    {
                        "type": "tool_result",
                        "tool_use_id": "t2",
                        "content": "edited",
                        "is_error": False,
                    }
                ]
            },
        },
        {
            "type": "user",
            "timestamp": ts,
            "message": {
                "content": [
                    {"type": "text", "text": "see this"},
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": "image/png",
                            "data": "QUFBQQ==",
                        },
                    },
                ]
            },
        },
        {
            "type": "queue-operation",
            "operation": "enqueue",
            "content": "and also the logout",
            "timestamp": ts,
        },
        {
            "type": "queue-operation",
            "operation": "remove",
            "content": "and also the logout",
            "timestamp": ts,
        },
    ]


@pytest.fixture
def claude_file(tmp_path):
    p = tmp_path / "abc-123.jsonl"
    p.write_text("".join(_line(r) for r in claude_records()))
    return str(p)


def test_claude_blocks_keep_tool_calls_edits_checklist_and_images(claude_file):
    got = tb.read_blocks(claude_file, "claude")
    kinds = [b["kind"] for b in got["blocks"]]
    assert kinds == [
        "user",
        "assistant",
        "tool_call",
        "edit",
        "todo",
        "tool_result",
        "user",
        "image",
        "user",
    ]
    b = got["blocks"]
    assert b[0]["text"] == "Fix the login bug"
    assert b[0]["ts"] == pytest.approx(1796119200.0)
    assert b[2] == {
        **b[2],
        "tool": "Bash",
        "summary": "pytest -q tests/test_auth.py",
        "id": "t1",
    }
    edit = b[3]
    assert edit["path"] == "/w/auth.py" and edit["tool"] == "Edit"
    assert edit["hunks"][0]["lines"] == [" a = 1", "-b = 2", "+b = 3"]
    assert b[4]["items"] == [
        {"text": "Reproduce", "status": "completed"},
        {"text": "Fix it", "status": "in_progress"},
    ]
    res = b[5]
    assert res["id"] == "t2" and res["path"] == "/w/auth.py"
    assert res["hunks"][0]["old_start"] == 10
    assert b[7] == {**b[7], "media_type": "image/png", "bytes": 6}
    assert b[8]["queued"] is True and b[8]["text"] == "and also the logout"
    # no thinking, no meta, no slash-command echo
    assert not any("private" in json.dumps(x) for x in b)
    assert got["offset"] == got["size"] and got["more"] is False


def test_text_only_is_the_conversation(claude_file):
    texts = []
    for off, obj, _ in tb.iter_records(claude_file):
        texts += [
            (x["kind"], x["text"]) for x in tb.claude_blocks(obj, off, text_only=True)
        ]
    assert texts == [
        ("user", "Fix the login bug"),
        ("assistant", "Looking at auth.py"),
        ("user", "see this"),
        ("user", "and also the logout"),
    ]


def test_incremental_read_by_offset_and_partial_last_line(claude_file):
    first = tb.read_blocks(claude_file, "claude")
    end = first["offset"]
    with open(claude_file, "a") as f:
        f.write(
            _line(
                {
                    "type": "assistant",
                    "message": {"content": [{"type": "text", "text": "Done"}]},
                }
            )
        )
        f.write('{"type":"user","message":{"content":"half wri')  # still being written
    nxt = tb.read_blocks(claude_file, "claude", after=end)
    assert [b["text"] for b in nxt["blocks"]] == ["Done"]
    assert nxt["blocks"][0]["offset"] == end
    assert nxt["offset"] < nxt["size"] and nxt["more"] is False
    # Nothing new until the line is finished.
    again = tb.read_blocks(claude_file, "claude", after=nxt["offset"])
    assert again["blocks"] == [] and again["offset"] == nxt["offset"]


def test_offset_past_end_resets_and_mid_line_offset_aligns(claude_file):
    got = tb.read_blocks(claude_file, "claude", after=10**9)
    assert got["reset"] is True and got["blocks"][0]["text"] == "Fix the login bug"
    mid = tb.read_blocks(claude_file, "claude", after=5)
    assert (
        mid["blocks"][0]["kind"] != "user"
        or mid["blocks"][0]["text"] != "Fix the login bug"
    )


def test_max_bytes_pages_through(claude_file):
    got = tb.read_blocks(claude_file, "claude", max_bytes=1)
    assert len(got["blocks"]) == 1 and got["more"] is True
    seen = list(got["blocks"])
    while got["more"]:
        got = tb.read_blocks(claude_file, "claude", after=got["offset"], max_bytes=1)
        seen += got["blocks"]
    assert [b["kind"] for b in seen] == [
        b["kind"] for b in tb.read_blocks(claude_file, "claude")["blocks"]
    ]


def test_codex_rollout_blocks(tmp_path):
    ts = "2026-12-02T09:00:00Z"
    recs = [
        {"timestamp": ts, "type": "session_meta", "payload": {"id": "x"}},
        {
            "timestamp": ts,
            "type": "response_item",
            "payload": {
                "type": "message",
                "role": "user",
                "content": [
                    {
                        "type": "input_text",
                        "text": "<environment_context>cwd</environment_context>",
                    }
                ],
            },
        },
        {
            "timestamp": ts,
            "type": "response_item",
            "payload": {
                "type": "message",
                "role": "user",
                "content": [{"type": "input_text", "text": "Add a retry"}],
            },
        },
        {
            "timestamp": ts,
            "type": "event_msg",
            "payload": {"type": "user_message", "message": "Add a retry"},
        },
        {
            "timestamp": ts,
            "type": "response_item",
            "payload": {"type": "reasoning", "summary": []},
        },
        {
            "timestamp": ts,
            "type": "response_item",
            "payload": {
                "type": "function_call",
                "name": "shell",
                "call_id": "c1",
                "arguments": json.dumps({"command": ["bash", "-lc", "ls"]}),
            },
        },
        {
            "timestamp": ts,
            "type": "response_item",
            "payload": {
                "type": "function_call_output",
                "call_id": "c1",
                "output": json.dumps({"output": "a\nb", "metadata": {}}),
            },
        },
        {
            "timestamp": ts,
            "type": "response_item",
            "payload": {
                "type": "custom_tool_call",
                "name": "apply_patch",
                "call_id": "c2",
                "input": "*** Begin Patch\n*** Update File: src/x.py\n@@\n-old\n+new\n context\n*** End Patch",
            },
        },
        {
            "timestamp": ts,
            "type": "response_item",
            "payload": {
                "type": "function_call",
                "name": "update_plan",
                "call_id": "c3",
                "arguments": json.dumps(
                    {
                        "plan": [
                            {"step": "write test", "status": "completed"},
                            {"step": "fix", "status": "pending"},
                        ]
                    }
                ),
            },
        },
        {
            "timestamp": ts,
            "type": "response_item",
            "payload": {
                "type": "message",
                "role": "assistant",
                "content": [{"type": "output_text", "text": "Retry added"}],
            },
        },
    ]
    p = (
        tmp_path
        / "rollout-2026-12-02T09-00-00-0193aaaa-bbbb-cccc-dddd-eeeeffff0000.jsonl"
    )
    p.write_text("".join(_line(r) for r in recs))
    b = tb.read_blocks(str(p), "codex")["blocks"]
    assert [x["kind"] for x in b] == [
        "user",
        "tool_call",
        "tool_result",
        "edit",
        "todo",
        "assistant",
    ]
    assert b[1]["summary"] == "bash -lc ls"
    assert b[2]["summary"] == "a b" and b[2]["chars"] == 3
    assert b[3]["path"] == "src/x.py" and b[3]["hunks"][0]["lines"] == [
        "-old",
        "+new",
        " context",
    ]
    assert b[4]["items"][1] == {"text": "fix", "status": "pending"}


def test_route_returns_blocks_and_resets_on_a_new_conversation(
    tmp_path, monkeypatch, claude_file
):
    from backend.web import server
    from tests.unit.test_mailbox_routes import _mk_inst

    monkeypatch.setattr(server.ENGINE, "instances", {})
    server.ENGINE.instances["s1"] = _mk_inst("s1", str(tmp_path))
    current = {"path": claude_file}
    monkeypatch.setattr(
        tb, "session_transcript", lambda program, wt, name: current["path"]
    )
    c = TestClient(server.app)
    r = c.get("/api/instances/s1/conversation").json()
    assert r["provider"] == "claude" and r["conversation_id"] == "abc-123"
    assert r["blocks"][0]["text"] == "Fix the login bug"
    end = r["offset"]
    r2 = c.get(
        "/api/instances/s1/conversation",
        params={"after": end, "conversation": "abc-123"},
    ).json()
    assert r2["blocks"] == [] and r2["reset"] is False
    other = tmp_path / "def-456.jsonl"
    other.write_text(_line({"type": "user", "message": {"content": "new chat"}}))
    current["path"] = str(other)
    r3 = c.get(
        "/api/instances/s1/conversation",
        params={"after": end, "conversation": "abc-123"},
    ).json()
    assert r3["reset"] is True and r3["blocks"][0]["text"] == "new chat"
    assert c.get("/api/instances/nope/conversation").status_code == 404


def test_history_text_endpoint_is_unchanged(tmp_path, monkeypatch, claude_file):
    """The flattened text route keeps its exact output (the phone reader and
    Copy all read it)."""
    from backend.web.core import session_stats

    monkeypatch.setattr(
        "backend.providers.claude._session_transcript",
        lambda wd, name="": (0, 0, claude_file),
    )
    assert session_stats._agent_transcript_text(str(tmp_path), "s") == (
        "## User\nFix the login bug\n\n## Claude\nLooking at auth.py\n\n"
        "## User\nsee this\n\n## User\nand also the logout\n"
    )
