"""The ``search_sessions`` MCP tool: a read tool over /api/session-search
(and /api/session-handoff), usable in every scope."""

from __future__ import annotations

import pytest

from backend.mcp.protocol import ToolError
from backend.mcp.tools import build_tools
from tests.unit._mcp_fakes import make_box, row


def _ctx():
    from tests.unit._mcp_fakes import FakeClock, FakeCtx

    return FakeCtx(FakeClock())


RESULT = {
    "key": 7,
    "title": "safari-export",
    "repo": "web",
    "branch": "fix/x",
    "provider": "claude",
    "updated_at": "2026-12-01T10:00:00+00:00",
    "state": "closed",
    "role": "assistant",
    "snippet": "…the Blob URL fix…",
    "marks": [[4, 12]],
    "first_prompt": "p" * 500,
    "open": {"kind": "reopen", "closed_id": "safari-export-1"},
    "transcript": "/x.jsonl",
}


def test_search_compacts_results_and_is_read_only_in_readonly_scope():
    box, api, _ = make_box([row("orch")], scope="readonly")
    seen = {}

    def route(payload, q):
        seen.update(q)
        return {"results": [RESULT], "status": {"enabled": True, "available": True}}

    api.top_routes[("GET", "/api/session-search")] = route
    out = box.search_sessions(
        {"query": "blob url", "limit": 5, "sort": "newest"}, _ctx()
    )
    assert seen == {"q": "blob url", "limit": "5", "sort": "newest"}
    assert out["enabled"] is True and len(out["results"]) == 1
    r = out["results"][0]
    assert r["key"] == 7 and r["open"]["kind"] == "reopen"
    assert "marks" not in r and "transcript" not in r
    assert len(r["first_prompt"]) == 200
    tool = {t.name: t for t in build_tools(box)}["search_sessions"]
    assert tool.annotations["readOnlyHint"] is True


def test_off_says_a_person_turns_it_on():
    box, api, _ = make_box([row("orch")])
    api.top_routes[("GET", "/api/session-search")] = {
        "results": [],
        "status": {"enabled": False, "available": True},
    }
    out = box.search_sessions({"query": "x"}, _ctx())
    assert out["enabled"] is False and out["results"] == []
    assert "A person can turn it on" in out["note"]


def test_handoff_and_empty_query():
    box, api, _ = make_box([row("orch")])
    api.top_routes[("GET", "/api/session-handoff")] = lambda p, q: {
        "prompt": "Continue… key=%s form=%s" % (q["key"], q["form"]),
    }
    out = box.search_sessions({"handoff": 7, "form": "full"}, _ctx())
    assert out["prompt"] == "Continue… key=7 form=full"
    with pytest.raises(ToolError):
        box.search_sessions({"query": "  "}, _ctx())
