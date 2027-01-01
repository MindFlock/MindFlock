"""The numbers the docs sell, computed from the code.

The README and the docs state how many agent CLIs ship, how many of them have
their screens read, and how many tools the MindFlock MCP serves. Each of those
counts went stale at least once ("43 tools" when there were 49, "19 CLIs" when
there were 44). These tests compute every count from the code and fail when a
page says another number. Fix the page, never the count.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from backend.mcp.peer_tools import PEER_TOOL_NAMES
from backend.mcp.tools import build_tools
from backend.providers import config as provider_config
from backend.providers import mcp_attach
from tests.unit._mcp_fakes import make_box

ROOT = Path(__file__).resolve().parents[2]

# The bundled CLIs whose pane MindFlock reads for activity and questions
# (Claude's provider is Python; the others carry [classify] patterns). The
# README names exactly these; when one more gains patterns, name it there too.
SCREEN_READ = {
    "claude",
    "codex",
    "antigravity",
    "aider",
    "opencode",
    "cline",
    "goose",
    "copilot",
    "gemini",
    "qwen",
}


def _read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def _bundled() -> list:
    """Every bundled agent CLI: Claude plus each config (not ``generic``,
    which is the fallback for an unknown program, not an agent)."""
    return ["claude"] + [c.name for c in provider_config.BUILTIN_CONFIGS]


def _screen_read() -> set:
    return {"claude"} | {
        c.name
        for c in provider_config.BUILTIN_CONFIGS
        if c.working_patterns or c.waiting_patterns
    }


def _tool_count() -> int:
    box, _, _ = make_box([])
    return len(build_tools(box))


def test_the_screen_read_list_matches_the_code():
    assert _screen_read() == SCREEN_READ


def test_mcp_auto_attach_list_matches_the_readme():
    assert mcp_attach.supported_providers() == ["claude", "codex", "goose", "copilot"]
    readme = " ".join(_read("README.md").split())
    assert (
        "attached by itself to Claude Code, Codex, Goose and GitHub Copilot" in readme
    )


@pytest.mark.parametrize(
    "rel,phrases",
    [
        (
            "README.md",
            lambda n, read, tools, peer: [
                "%d agent CLIs come bundled" % n,
                "The other %d" % (n - read),
                "gives agents %d tools" % tools,
            ],
        ),
        (
            "AGENTS.md",
            lambda n, read, tools, peer: [
                "(%d bundled:" % n,
                "and %d more as data" % (n - read),
                "%d agent-to-agent tools" % tools,
                "plus %d peer-only tools" % peer,
            ],
        ),
        (
            "docs/reference/overview.md",
            lambda n, read, tools, peer: [
                "%d CLIs are bundled now" % n,
                "and %d added as data" % (n - read),
                "The %d have not been run" % (n - read),
            ],
        ),
        (
            "docs/reference/index.md",
            lambda n, read, tools, peer: [
                "the %d tools (plus %d peer-only tools)" % (tools, peer),
            ],
        ),
        (
            "docs/mcp.md",
            lambda n, read, tools, peer: ["The %d tools." % tools],
        ),
        (
            "docs/development.md",
            lambda n, read, tools, peer: [
                "(%d tools + %d peer-only tools;" % (tools, peer),
            ],
        ),
        (
            "docs/architecture.md",
            lambda n, read, tools, peer: ["gives an agent %d tools" % tools],
        ),
        (
            "docs/cli.md",
            lambda n, read, tools, peer: ["the same %d tools the MCP" % tools],
        ),
    ],
)
def test_pages_state_the_computed_counts(rel, phrases):
    bundled = _bundled()
    # Every page counts CLIs as Claude + the configs; nothing else is bundled.
    assert len(bundled) == len(set(bundled))
    text = " ".join(_read(rel).split())
    want = phrases(len(bundled), len(SCREEN_READ), _tool_count(), len(PEER_TOOL_NAMES))
    missing = [p for p in want if p not in text]
    assert missing == [], "%s no longer states the count the code has" % rel
