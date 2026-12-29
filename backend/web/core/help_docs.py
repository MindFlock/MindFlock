"""Which docs help may answer from: the text written for people who use
MindFlock, never the text written for whoever builds it.

Written help (:mod:`core.help_ask`), voice help and the voice assistant
(:mod:`core.voice_help`) all search one index over ``docs/*.md``. Only the
passages :func:`served` lets through go into it.

Every doc under ``docs/`` is named in :data:`HELP_DOCS`, so a new doc is
never served by accident: a doc missing from the list is left out, and
``tests/unit/test_help_docs.py`` fails until someone decides. Each doc is:

- :data:`ALL`: the whole page is for people using MindFlock;
- a tuple of headings: only those sections (and what is under them) are; the
  :data:`INTRO` marker adds the page's opening, before its first ``##``;
- :data:`NONE`: nothing in it is (code, contracts, design notes, API
  references, rules for whoever changes the screens).

Inside a served section, a subsection whose heading says it is for builders
(:data:`BUILDER_RE`: a contract, as-built notes, a round, CSS classes, a file
name, "for developers") is still left out.
"""

from __future__ import annotations

import re
from typing import Dict, Sequence, Tuple, Union

__all__ = ["ALL", "INTRO", "NONE", "HELP_DOCS", "BUILDER_RE", "served"]

#: The whole doc is for people using MindFlock.
ALL = "all"
#: Nothing in the doc is.
NONE: Tuple[str, ...] = ()
#: In a list of headings: the doc's opening, before its first section.
INTRO = "(intro)"

#: A heading written for whoever builds a feature, not whoever uses it.
BUILDER_RE = re.compile(
    r"(?i)\bcontract\b|\bas built\b|\bas-built\b|worker notes|\bround \d+|css classes|"
    r"\bseams?\b|threat[- ]model|host changes|known gaps|\((?:frontend|backend)\)|"
    r"for developers|for the integrator|\breference\b|"
    r"`[^`]*\.(?:py|ts|tsx|css|json|toml)`"
)

Rule = Union[str, Tuple[str, ...]]

#: Every ``docs/*.md``: what help may answer from (see the module's doc).
HELP_DOCS: Dict[str, Rule] = {
    # The short version; the rest is told through settings files and the API.
    "accounts.md": ("In short",),
    "architecture.md": NONE,
    "behaviors.md": NONE,  # a design contract
    "cli.md": NONE,  # the command reference; the user pages name the few commands
    "coming-from.md": ALL,
    "configuration.md": NONE,
    "desktop-update-test.md": NONE,  # a manual test
    "desktop-updates.md": ("Running sessions", "When something goes wrong"),
    "development.md": NONE,
    "devices-anywhere.md": NONE,  # a design: record format, tunnel, threat model
    "devices.md": ("Moving work between your computers",),
    "epics.md": (INTRO, "The Epics tab", "Starting epics by themselves"),
    "extensions.md": NONE,
    "first-session.md": ALL,
    "flights-loop-agent-sky.md": NONE,  # a contract
    "flights-loop-agent.md": NONE,  # a contract
    "flights-reopen.md": NONE,  # as-built notes
    "flights.md": (
        INTRO,
        "Put a session on a route",
        "The four short routes: Commit, Push, Open a PR, Merge when green",
        "Watch it",
        "Answer a stop",
        "Run it again",
        "Save a route",
        "Schedule a route",
        "On the Canvas",
        "When a route starts on another computer",
    ),
    "followups.md": (INTRO, "Lifecycle"),
    "herdr.md": (
        INTRO,
        "Choosing it",
        "What you see in herdr",
        "What differs from tmux",
    ),
    "ingestion-pipeline.md": NONE,
    "ios-bridge.md": NONE,
    # The iPhone app is not out yet: web-ui.md's "The phone page and the
    # iPhone app" says so; these pages describe it as if it were.
    "ios-privacy.md": NONE,
    "iphone.md": NONE,
    "mcp.md": NONE,  # the agents' tools
    "moving-to-1.0.md": ALL,
    "peer-link.md": NONE,  # contracts, after a "How to use" that names internals
    "people.md": NONE,  # the record, ids and roles, written for the server
    "placement.md": ("When this computer runs short: the short version",),
    "pr-review-rounds.md": NONE,  # told through the server's code and settings
    "providers.md": NONE,
    "push-relay.md": NONE,  # not running yet
    "queue-waits-on-workers.md": NONE,  # a fix's notes
    "scheduling.md": NONE,  # a design and measurements
    "session-engine.md": NONE,
    "team-runs.md": NONE,  # told through the API and the server's code
    "ui-rules.md": NONE,  # rules for whoever changes the screens
    "vocabulary.md": NONE,  # the words table, for whoever writes the screens
    "voice-assistant.md": (
        INTRO,
        "How to talk to it",
        "What it can do",
        "How much it talks",
        "Privacy",
    ),
    "voice-wake.md": NONE,  # how a clip is judged, measurements, benches
    "web-api.md": NONE,
    # The short tour for a person; everything after it is the reference.
    "web-ui.md": (
        INTRO,
        "The window",
        "What the colours and icons mean",
        "Terminals and a session's tile",
        "Needs you",
        "Starting work: New and the top box",
        "Incoming",
        "Your list",
        "Routes",
        "Reports",
        "Settings",
        "Connect GitHub and your tracker",
        "Your computers: adding one, and moving a session",
        "When memory or CPU is tight",
        "Your phone: the phone page and the iPhone app",
        "Voice",
        "The bell",
        "Working with other people",
        "Help, and telling us about a problem",
        "Keys and keyboard shortcuts",
    ),
    "windows.md": NONE,  # the port's design and phases
}


def _norm(heading: str) -> str:
    return " ".join(str(heading).split()).casefold()


_LISTS: Dict[str, frozenset] = {
    doc: frozenset(_norm(h) for h in rule)
    for doc, rule in HELP_DOCS.items()
    if not isinstance(rule, str)
}


def served(doc: str, headings: Sequence[str]) -> bool:
    """Whether help may answer from a passage of ``doc`` under ``headings``
    (its heading path, the page's title first)."""
    rule = HELP_DOCS.get(doc)
    if not rule:
        return False
    if any(BUILDER_RE.search(h) for h in headings):
        return False
    if rule == ALL:
        return True
    wanted = _LISTS[doc]
    below = headings[1:]
    if not below:
        return _norm(INTRO) in wanted
    return any(_norm(h) in wanted for h in below)
