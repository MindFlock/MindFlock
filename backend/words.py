"""The one table of words (SPEC §17), for the CLI and the server.

``frontend/src/words/words.json`` is the table; the block between the two
``generated`` lines below is a copy of it that ``scripts/check_words.py
--write`` writes (``npm run build`` runs it, CI checks it is current). Edit
the JSON, never the block.

Below the block, the CLI's reading of a session row (``GET /api/instances``):
:func:`row_status` gives the same state id the sidebar's status icon shows
(frontend ``components/sidebar/rowStatus.ts`` over ``lib/sessionState.ts
deriveSessionState``). ``frontend/src/words/states.fixture.json`` holds rows
in every state with the id both sides must give; vitest and pytest both read
it, so the two readings cannot drift apart.

The agent install check (not installed here, not signed in) is the row's
``agent_block`` (``backend/web/core/agent_block.py``), read here and in the
sidebar alike. What the browser knows and the server does not stays out: the
debounce of the live activity. A row the sidebar reads through it can differ
until the next poll.
"""

from __future__ import annotations

import json
import re
import time
from typing import Dict, Iterable, List, Optional

# --- generated from frontend/src/words/words.json by scripts/check_words.py --write; do not edit ---
_TABLE_JSON = r"""
{
  "about": "The one table of words for states and actions (SPEC §17), and the About this page texts of each view (SPEC §10.3). The web reads it directly; scripts/check_words.py --write copies it into backend/words.py, the phone files' stamped words and docs/vocabulary.md. Edit this file, then run that script (npm run build runs it).",
  "states": [
    {
      "id": "working",
      "word": "Working",
      "cli": "working",
      "icon": "st-working",
      "group": null,
      "means": "the agent is in a turn"
    },
    {
      "id": "asks",
      "word": "Asks you",
      "cli": "asks",
      "icon": "st-asks",
      "group": "waiting",
      "means": "it stopped on a question, a permission, a plan or a choice"
    },
    {
      "id": "paused",
      "word": "Paused",
      "cli": "paused",
      "icon": "st-paused",
      "group": "waiting",
      "means": "it stopped before a stop because you asked it to"
    },
    {
      "id": "review",
      "word": "Review it",
      "cli": "review",
      "icon": "st-review",
      "group": "check",
      "means": "it finished and there is work to check"
    },
    {
      "id": "failed",
      "word": "Failed",
      "cli": "failed",
      "icon": "st-failed",
      "group": "stopped",
      "means": "a stop failed and it will not go on by itself"
    },
    {
      "id": "offline",
      "word": "Agent closed",
      "cli": "closed",
      "icon": "st-offline",
      "group": "stopped",
      "means": "the agent process ended; it will not start by itself"
    },
    {
      "id": "waiting",
      "word": "Waits",
      "cli": "waits",
      "icon": "st-waiting",
      "group": null,
      "means": "it will start or go on by itself (account reset, memory, its turn)",
      "handwritten": [
        "Waiting"
      ]
    },
    {
      "id": "idle",
      "word": "Idle",
      "cli": "idle",
      "icon": "st-idle",
      "group": null,
      "means": "nothing to do; your turn if you want one"
    },
    {
      "id": "asleep",
      "word": "Asleep",
      "cli": "asleep",
      "icon": "st-waiting",
      "group": null,
      "means": "idle and put to sleep; wakes on your next message",
      "handwritten": [
        "Sleeping"
      ]
    },
    {
      "id": "landed",
      "word": "Landed",
      "cli": "landed",
      "icon": "st-landed",
      "group": null,
      "means": "its work is merged or closed out"
    },
    {
      "id": "moving",
      "word": "Moving",
      "cli": "moving",
      "icon": "st-waiting",
      "group": null,
      "means": "on its way to another computer"
    }
  ],
  "groups": [
    {
      "id": "waiting",
      "word": "Waiting on you",
      "short": "waiting",
      "band": "blocked"
    },
    {
      "id": "stopped",
      "word": "Stopped or failing",
      "short": "stopped",
      "band": "trouble"
    },
    {
      "id": "check",
      "word": "To check",
      "short": "to check",
      "band": "to_check"
    },
    {
      "id": "yours",
      "word": "From your list",
      "short": "from your list",
      "band": "yours"
    }
  ],
  "waits": [
    {
      "id": "limit",
      "why": "account limit",
      "means": "its account hit its usage limit; it goes on when the window resets"
    },
    {
      "id": "memory",
      "why": "memory",
      "means": "its start waits until this computer has memory for one more agent"
    },
    {
      "id": "slot",
      "why": "free slot",
      "means": "the agent limit is reached; it starts when a running agent finishes or sleeps"
    },
    {
      "id": "warming",
      "why": "agents starting",
      "means": "other agents are still starting; it starts once they settle"
    },
    {
      "id": "spacing",
      "why": "a few seconds",
      "means": "automatic starts are spaced out; it starts in a few seconds"
    },
    {
      "id": "queue",
      "why": "in line",
      "word": "Waits its turn",
      "means": "it starts after the ones ahead of it; with how many: \"Waits its turn · 2 ahead\""
    },
    {
      "id": "turn",
      "why": "its turn",
      "word": "Waits its turn",
      "means": "a worker that starts when the workers before it finish"
    },
    {
      "id": "drive",
      "why": "the drive",
      "means": "a drive agents read at start isn't answering; it starts once it does"
    },
    {
      "id": "signin",
      "why": "sign-in",
      "word": "Waits for sign-in",
      "means": "its agent isn't signed in on this computer; it can't start or go on until you sign in, so it is a card in Needs you (Stopped)"
    },
    {
      "id": "approval",
      "why": "your approval",
      "word": "Waits for your approval",
      "means": "MindFlock held back a command, an install or an agent in a folder whose code may not be yours; it goes on when you answer its card in Needs you (Waiting on you)"
    }
  ],
  "pressure": [
    {
      "id": "memory",
      "word": "Memory tight",
      "short": "memory tight",
      "means": "this computer runs short of memory: new starts wait, idle sessions sleep, some move"
    },
    {
      "id": "cpu",
      "word": "CPU busy",
      "short": "CPU busy",
      "means": "this computer runs short of CPU: new starts wait, some sessions move"
    }
  ],
  "actions": [
    {
      "id": "new",
      "word": "New",
      "key": "Alt+N",
      "consequence": "Starts a session on its own branch",
      "cli": "mindflock new [--from FILE]",
      "note": "one line of FILE per session"
    },
    {
      "id": "message",
      "word": "Message…",
      "key": null,
      "consequence": "Types your words into the session; queued if it is busy",
      "cli": "mindflock msg NAME... -- TEXT",
      "note": "several names: each gets it; the receipt counts \"2 of 2 sessions got it\""
    },
    {
      "id": "answer",
      "word": "the card's Yes / No",
      "key": "Y / N",
      "consequence": null,
      "cli": "mindflock answer NAME yes|no [--note TEXT] [--pick N]",
      "note": "the consequence is the effect line on the card"
    },
    {
      "id": "sleep",
      "word": "Sleep",
      "key": null,
      "consequence": "Frees its memory. Wakes on your next message",
      "cli": "mindflock sleep NAME...",
      "note": null
    },
    {
      "id": "wake",
      "word": "Wake",
      "key": null,
      "consequence": null,
      "cli": "mindflock wake NAME...",
      "note": null
    },
    {
      "id": "pause",
      "word": "Pause",
      "key": null,
      "consequence": "Stops at the end of its turn. Nothing is lost",
      "cli": "mindflock pause NAME...",
      "note": null
    },
    {
      "id": "resume",
      "word": "Resume",
      "key": null,
      "consequence": null,
      "cli": "mindflock resume NAME...",
      "note": null
    },
    {
      "id": "move",
      "word": "Move to ›",
      "key": null,
      "consequence": "Continues on {computer} at its next pause",
      "cli": "mindflock send NAME COMPUTER",
      "note": "alias move"
    },
    {
      "id": "bring-back",
      "word": "Bring back",
      "key": null,
      "consequence": "Returns it to this computer",
      "cli": "mindflock send NAME --back",
      "note": null
    },
    {
      "id": "route",
      "word": "Put on a route ›",
      "key": "0–9 in the picker",
      "consequence": "Starts {route} at its first stop, at once",
      "cli": "mindflock route NAME ROUTE",
      "note": null
    },
    {
      "id": "stop-route",
      "word": "Stop",
      "key": null,
      "consequence": "Ends the route where it is; the session, its work and its branch stay",
      "cli": "mindflock route NAME --stop",
      "note": "on Running by itself the button reads End route, beside a card's Stop here (SPEC §7.2)"
    },
    {
      "id": "run-again",
      "word": "Run it again",
      "key": "R",
      "consequence": "Runs the stop again as it is",
      "cli": "mindflock route NAME --again",
      "note": null
    },
    {
      "id": "skip",
      "word": "Skip this stop",
      "key": null,
      "consequence": "Moves on; the stop is marked skipped, not done",
      "cli": "mindflock route NAME --skip",
      "note": null
    },
    {
      "id": "restart",
      "word": "Restart it",
      "key": null,
      "consequence": "Starts the agent again in the same session, with its history",
      "cli": "mindflock restart NAME",
      "note": null
    },
    {
      "id": "close",
      "word": "Close",
      "key": "Ctrl+W",
      "consequence": "Closes the session. Its branch stays; Recently closed brings it back",
      "cli": "mindflock close NAME... [--yes]",
      "note": null
    },
    {
      "id": "delete",
      "word": "Delete…",
      "key": null,
      "consequence": "Ends it and puts its folder away; Reopen brings it all back",
      "cli": "mindflock delete NAME... [--yes]",
      "note": null
    },
    {
      "id": "carry",
      "word": "{word}: commit, push, open PR",
      "key": "click",
      "consequence": null,
      "cli": "mindflock answer NAME yes --far review|commit|push|pr|merge",
      "note": "the review Yes; its consequence is the project's rule, as a sentence; the CLI asks to confirm when it sends work out, unless --yes"
    },
    {
      "id": "undo",
      "word": "Undo",
      "key": "Z",
      "consequence": "Takes back your last answer, while that is still possible",
      "cli": "mindflock answer --undo",
      "note": null
    },
    {
      "id": "select",
      "word": "Select ▾",
      "key": "Ctrl+click",
      "consequence": null,
      "cli": "--state asks|working|idle|asleep|review",
      "note": "names or --state on any verb that takes NAME..."
    }
  ],
  "banned": [
    {
      "not": "Asks permission",
      "say": "Asks you"
    },
    {
      "not": "Ready to check",
      "say": "Review it"
    },
    {
      "not": "Step failed",
      "say": "Failed"
    },
    {
      "not": "Halted",
      "say": "Failed"
    },
    {
      "not": "Awaiting task",
      "say": "Idle"
    },
    {
      "not": "Retry",
      "say": "Run it again"
    },
    {
      "not": "Rerun",
      "say": "Run it again"
    },
    {
      "not": "Ask agent to fix",
      "say": "Let the agent fix it"
    },
    {
      "not": "Approve & ship",
      "say": "Looks great: commit, push, open PR"
    },
    {
      "not": "Autopilot",
      "say": "Running by itself"
    },
    {
      "not": "Running routes",
      "say": "Running by itself"
    },
    {
      "not": "background jobs",
      "say": "Running by itself"
    },
    {
      "not": "Kill",
      "say": "Stop"
    },
    {
      "not": "Decisions",
      "say": "Needs you"
    },
    {
      "not": "Inbox",
      "say": "Needs you"
    },
    {
      "not": "waiting for you",
      "say": "Needs you"
    },
    {
      "not": "Perched",
      "say": "Needs you"
    },
    {
      "not": "this device",
      "say": "This computer"
    },
    {
      "not": "This device",
      "say": "This computer"
    },
    {
      "not": "Your devices",
      "say": "Your computers"
    },
    {
      "not": "Add a device",
      "say": "Add a computer"
    },
    {
      "not": "your devices",
      "say": "your computers"
    },
    {
      "not": "add a device",
      "say": "Add a computer"
    },
    {
      "not": "another device",
      "say": "another computer"
    },
    {
      "not": "your other devices",
      "say": "your other computers"
    },
    {
      "not": "my devices",
      "say": "my computers"
    },
    {
      "not": "My devices",
      "say": "My computers"
    },
    {
      "not": "every device",
      "say": "every computer"
    },
    {
      "not": "each device",
      "say": "each computer"
    },
    {
      "not": "device name",
      "say": "computer name"
    },
    {
      "not": "Devices & people",
      "say": "Computers & people"
    },
    {
      "not": "DEVICE",
      "say": "COMPUTER"
    },
    {
      "not": "low on memory",
      "say": "Memory: tight"
    },
    {
      "not": "short on memory",
      "say": "Memory: tight"
    },
    {
      "not": "under pressure",
      "say": "runs short"
    },
    {
      "not": "overloaded",
      "say": "CPU: busy"
    },
    {
      "not": "Flew",
      "say": "Moved to"
    },
    {
      "not": "offload",
      "say": "Move to"
    },
    {
      "not": "Offload",
      "say": "Move to"
    },
    {
      "not": "offloaded",
      "say": "moved for memory"
    },
    {
      "not": "Offloaded",
      "say": "Moved for memory"
    },
    {
      "not": "send away",
      "say": "Move to"
    },
    {
      "not": "Move it back",
      "say": "Bring back"
    },
    {
      "not": "Keep it here",
      "say": "Don't move it"
    },
    {
      "not": "Repo stats",
      "say": "Reports"
    },
    {
      "not": "Optimizer",
      "say": "Reports"
    },
    {
      "not": "To-dos",
      "say": "Your list"
    },
    {
      "not": "agent mark",
      "say": "the agent's logo"
    },
    {
      "not": "agent icon",
      "say": "the agent's logo"
    },
    {
      "not": "Flight",
      "say": "Route"
    },
    {
      "not": "Flyway",
      "say": "Route"
    },
    {
      "not": "Cancel flight",
      "say": "Stop"
    },
    {
      "not": "the Sky",
      "say": "Routes › Canvas"
    },
    {
      "not": "the Overview",
      "say": "Routes › Canvas"
    },
    {
      "not": "the Router",
      "say": "the top box"
    },
    {
      "not": "Intake",
      "say": "New"
    },
    {
      "not": "New work",
      "say": "New"
    },
    {
      "not": "the status bar",
      "say": "the bottom bar"
    },
    {
      "not": "Mem",
      "say": "Memory"
    },
    {
      "not": "blast radius",
      "say": "N files import it"
    },
    {
      "not": "the Map",
      "say": "also changed by <session>"
    },
    {
      "not": "swarm",
      "say": "a team"
    },
    {
      "not": "Swarm",
      "say": "A team"
    },
    {
      "not": "sub-agents",
      "say": "workers"
    },
    {
      "not": "Catch up",
      "say": "While you were away"
    },
    {
      "not": "Digest",
      "say": "While you were away"
    },
    {
      "not": "Recap",
      "say": "While you were away"
    },
    {
      "not": "Tour",
      "say": "About this page"
    },
    {
      "not": "Coach",
      "say": "About this page"
    },
    {
      "not": "running time",
      "say": "since"
    }
  ],
  "pages": [
    {
      "id": "terminals",
      "name": "Terminals",
      "docs": "web-ui.md",
      "for": "Every session as a pane: the agent's own terminal, where you type to it as you would in a shell.",
      "rule": "Keys typed into a focused pane go to the agent, so ? there is the agent's own help; Ctrl+/ opens MindFlock's shortcuts from anywhere.",
      "numbers": "Auto shows up to 4 panes: the session you are in and the ones that have waited on you longest. The sidebar lists every session; the rest keep running.",
      "legend": {
        "signs": "Each row's sign is its state:",
        "dots": "Route dots, one per stop:",
        "tones": [
          {
            "tone": "done",
            "word": "done"
          },
          {
            "tone": "working",
            "word": "working on it"
          },
          {
            "tone": "attn",
            "word": "needs you"
          },
          {
            "tone": "danger",
            "word": "failed"
          },
          {
            "tone": "future",
            "word": "still to come"
          }
        ],
        "usage": "The percentages at the bottom right: how much of each agent's 5-hour limit is used (the week's, on a plan with only a weekly limit). At most two agents, the one with the least room first; an amber dot at 80% or more."
      }
    },
    {
      "id": "incoming",
      "name": "Incoming",
      "docs": "ingestion-pipeline.md",
      "for": "Work that arrived: tickets, pull requests and issues from the sources you connected, and what runs on a timer (Scheduled).",
      "rule": "Nothing here starts by itself unless you turn on Auto-start for its source, or a schedule on Scheduled starts it.",
      "numbers": "Arrived counts the new tickets, pull requests and issues; Scheduled counts what runs on a timer. A count hides at 0."
    },
    {
      "id": "routes",
      "name": "Routes",
      "docs": "flights.md",
      "for": "A route is a list of stops a session goes through by itself: write the code, run the tests, open a pull request, and so on.",
      "rule": "A stop that needs you holds the route and puts a card in Needs you; the route goes on once you answer.",
      "numbers": "The number on the Routes tab is the sessions on a route now. Saved counts your saved routes; Running by itself counts everything that works or starts without you, not only sessions."
    },
    {
      "id": "canvas",
      "name": "Canvas",
      "docs": "flights.md",
      "for": "The Canvas draws every session's route on one board: each line is a session, each dot a stop, and the bird flies over the stop it is on now.",
      "rule": "Picking a route here starts it at once, with Undo in the toast. A stop you add here is for that session only; to change a saved route, edit it on Saved.",
      "numbers": "It has no counts: a line is as long as its route, so a longer line has more stops, and the solid part is how far it has come."
    },
    {
      "id": "needs-you",
      "name": "Needs you",
      "docs": "web-ui.md",
      "for": "Everything that waits on you, in one list: questions, stopped sessions, work to check, and items from your own list.",
      "rule": "Keys answer only the card in front of you. A Yes that sends work off this computer is never plain Y: Shift+Y on a clean card, or a click.",
      "numbers": "The count is every card in the list: the same number as the bell, the phone and the app's badge."
    },
    {
      "id": "your-list",
      "name": "Your list",
      "docs": "web-ui.md",
      "for": "Your own to-dos, notes and ideas, kept beside what the agents ask of you.",
      "rule": "Couldn't do and Left over live here too: what a session could not finish, and finished sessions you can tidy up.",
      "numbers": "The count beside Your list is the items still open."
    },
    {
      "id": "projects",
      "name": "Projects",
      "docs": "web-ui.md",
      "for": "Each piece of work and its finish line: which one is slipping, why, and what to tell the person waiting for it.",
      "rule": "A project is Done only when every point of its finish line has proof: merged, deployed, checked live, or you saying it works. Stuck always means nobody's move.",
      "numbers": "Every state word and count comes from facts MindFlock already has (merges, deploys, live checks, cards, your answers), across your computers; each fact shows its age."
    },
    {
      "id": "reports",
      "name": "Numbers",
      "docs": "web-ui.md",
      "for": "Projects' numbers: Repositories, Work, Sent back, Usage and Couldn't do.",
      "rule": "Export, at the right of the tabs, saves the open tab as a CSV file.",
      "numbers": "Counted across your computers and kept for 180 days."
    }
  ]
}
"""
# --- end generated ---

TABLE: dict = json.loads(_TABLE_JSON)
STATES: Dict[str, dict] = {s["id"]: s for s in TABLE.get("states", [])}
ACTIONS: Dict[str, dict] = {a["id"]: a for a in TABLE.get("actions", [])}
GROUPS: Dict[str, dict] = {g["id"]: g for g in TABLE.get("groups", [])}
BANNED: List[dict] = list(TABLE.get("banned", []))
WAITS: Dict[str, dict] = {w["id"]: w for w in TABLE.get("waits", [])}
PRESSURE: Dict[str, dict] = {p["id"]: p for p in TABLE.get("pressure", [])}

__all__ = [
    "ACTIONS",
    "BANNED",
    "GROUPS",
    "PRESSURE",
    "STATES",
    "TABLE",
    "WAITS",
    "action_consequence",
    "action_word",
    "count_line",
    "groups_of_bands",
    "groups_of_rows",
    "row_status",
    "since_text",
    "state_cli",
    "state_of",
    "state_word",
    "wait_word",
    "wait_turn_word",
    "pressure_word",
]


def state_word(state: str) -> str:
    """The state's word on the web and the phone ("Agent closed")."""
    return STATES[state]["word"]


def wait_word(why: str) -> str:
    """A session that waits, with why: "Waits · account limit" (the state's
    word first, then the table's ``waits`` reason), or the wait's own word
    when the table gives one ("Waits its turn")."""
    own = WAITS[why].get("word")
    if own:
        return own
    return "%s · %s" % (STATES["waiting"]["word"], WAITS[why]["why"])


def wait_turn_word(ahead: int = 0) -> str:
    """A session waiting its turn: "Waits its turn · 2 ahead" (the web's
    words/index.ts waitTurnWord says the same)."""
    n = max(0, int(ahead or 0))
    return wait_word("queue") + (" · %d ahead" % n if n else "")


def pressure_word(kind: str) -> str:
    """A computer that runs short: "Memory tight", "CPU busy"."""
    return PRESSURE[kind]["word"]


def state_cli(state: str) -> str:
    """The state's word in the CLI and ``--json`` ("closed")."""
    return STATES[state]["cli"]


def action_word(action: str) -> str:
    """The action's word ("Run it again")."""
    return ACTIONS[action]["word"]


def action_consequence(action: str) -> str:
    """The action's consequence line, "" when it has none of its own."""
    return ACTIONS[action].get("consequence") or ""


# --- reading a row -----------------------------------------------------------


def _d(value) -> dict:
    return value if isinstance(value, dict) else {}


def _num(value) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return 0.0


def _one_line(text) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()


def _asked_in_words(inst: dict) -> bool:
    return _d(inst.get("asking")).get("kind") == "question"


def _is_permission(inst: dict) -> bool:
    a = _d(inst.get("asking"))
    return a.get("kind") == "dialog" and not a.get("select")


def _setup_holds(setup: dict) -> bool:
    if setup.get("state") not in ("running", "failed"):
        return False
    return setup.get("hold") is not False


def _verify_needs_you(inst: dict) -> Optional[str]:
    verify = _d(inst.get("verify"))
    if verify.get("live"):
        # Open work's live check (core.work_open ``overlay``): the work's
        # state speaks ("Live check failed: ..."), not a Verify reason.
        return None
    state = verify.get("state")
    return {
        "needs_you": "verify_confirm",
        "failed": "verify_failed",
        "blocked": "verify_blocked",
    }.get(state)


def _derive(inst: dict) -> dict:
    """The parts of ``deriveSessionState`` the row's state reads: ``state``
    (starting · working · needs_you · idle · limit · offline), ``reason``
    and the flags rowStatus looks at. Same order as the TS, step for step."""

    def out(state: str, reason: str = "", **flags) -> dict:
        return dict(flags, state=state, reason=reason)

    if inst.get("workspace_missing"):
        return out("offline", missing=True)
    if inst.get("status") == "paused":
        return out("idle")
    if inst.get("moving"):
        return out("starting", moving=True)
    if inst.get("waiting_for_memory"):
        return out("starting", waiting=True)
    if inst.get("start_failed"):
        return out("offline", start_failed=True)
    agent_start = inst.get("agent_start")
    if agent_start:
        gave_up = _d(agent_start).get("state") == "gave_up"
        return out("offline") if gave_up else out("starting")
    if inst.get("pending") or inst.get("status") == "loading":
        return out("starting")
    if inst.get("activity") == "starting":
        # Listed before its agent was ever read (server.UNREAD_ACTIVITY):
        # not idle, not free for work.
        return out("starting")
    # Its agent isn't installed here or isn't signed in (the row's
    # ``agent_block``, core.agent_block): nothing starts until you act.
    block = _d(inst.get("agent_block"))
    if block.get("why") == "signed_out":
        return out("needs_you", "signin", block=block)
    if block.get("why") == "missing":
        return out("needs_you", "agent_missing", block=block)
    if inst.get("held_offline") and not inst.get("device"):
        return out("offline", held=True)
    if inst.get("sleeping"):
        return out("idle")
    setup = _d(inst.get("setup"))
    if setup.get("state") == "running" and _setup_holds(setup):
        return out("starting")
    if setup.get("state") == "failed" and _setup_holds(setup):
        return out("needs_you", "setup_failed")
    act = str(inst.get("activity") or "idle")
    if act == "clarify":
        return out("needs_you", "question")
    fl = _d(inst.get("flight"))
    step = _d(fl.get("step"))
    verify_speaks = step.get("kind") == "verify" and bool(_verify_needs_you(inst))
    if (
        fl
        and fl.get("state") == "waiting_you"
        and step
        and (step.get("actor") == "you" or not verify_speaks)
    ):
        return out("needs_you", "flight_you")
    asked = _asked_in_words(inst)
    if fl.get("id") and fl.get("state") == "halted" and not asked:
        return out("needs_you", "flight_halted")
    if (
        fl.get("id")
        and fl.get("state") == "paused"
        and fl.get("reason") == "halt point"
        and not asked
    ):
        return out("needs_you", "flight_paused")
    verify_state = _d(inst.get("verify")).get("state")
    if verify_state == "verifying" and act not in ("limit", "offline"):
        return out("working")
    if act == "working":
        return out("working")
    if act == "limit":
        return out("limit")
    if act == "offline" and _d(inst.get("order")).get("state") == "held":
        return out("starting")
    if act == "offline":
        return out("offline")
    verify_reason = _verify_needs_you(inst)
    if verify_reason:
        return out("needs_you", verify_reason)
    if asked:
        return out("needs_you", "question")
    if inst.get("stage") == "interrupt":
        return out("needs_you", "precommit_failed")
    check = _d(inst.get("check"))
    if check.get("state") == "failed" and not check.get("stale"):
        return out("needs_you", "checks_failing")
    if act == "idle" and _num(inst.get("stopped_by_you")) > 0:
        return out("idle", end="stopped")
    if act == "idle" and inst.get("end_unconfirmed"):
        return out("idle", end="unconfirmed")
    ready = _d(inst.get("ready_to_check"))
    if ready.get("card"):
        return out("idle", ready_to_check=True)
    return out("idle")


def _failed_count(reason) -> str:
    m = re.search(r"\b(\d+) (?:tests? )?failed\b", str(reason or ""), re.I)
    if not m:
        return ""
    return m.group(1) + (" test failed" if m.group(1) == "1" else " tests failed")


def _ask_line(inst: dict) -> str:
    """Line 2 of a session that asks: "Allow uv add redis?" or its question."""
    a = _d(inst.get("asking"))
    d = _d(a.get("dialog"))
    if _is_permission(inst):
        plan = d.get("plan")
        if isinstance(plan, dict):
            # A plan waiting for a go (core.plan_card): what it wants.
            title = _one_line(plan.get("title"))
            return "Plan: " + title if title else "Wants to start on its plan"
        cmd = _one_line(d.get("command"))
        if cmd:
            return "Allow %s?" % cmd
        said = re.sub(
            r"\s*Do you want to (proceed|continue)\?\s*$",
            "",
            _one_line(d.get("question")),
            flags=re.I,
        )
        return said or _one_line(d.get("heading")) or "Answer its question"
    return _one_line(d.get("question") or a.get("text")) or "Answer its question"


_REASON_LINE = {
    "precommit_failed": "Pre-commit failed",
    "checks_failing": "Checks failed",
    "setup_failed": "Setup failed",
    "verify_confirm": "Confirm verified",
    "verify_failed": "Verify failed",
    "verify_blocked": "Verify blocked",
}


#: A sleeping session's line while it has work to check.
ASLEEP_REVIEW_LINE = "Ready to review · asleep"


def row_status(inst: dict) -> dict:
    """``{state, needs_you, line}`` of one row: the state id of the sidebar's
    status icon, whether it waits on you, and line 2 while it does (the
    card's short line, "" otherwise). ``merged``: its work is merged and
    still waits for its deploy or live check (the CLI says "merged")."""

    def out(
        state: str, needs_you: bool = False, line: str = "", merged: bool = False
    ) -> dict:
        rs = {"state": state, "needs_you": needs_you, "line": line}
        if merged:
            rs["merged"] = True
        return rs

    ss = _derive(inst)
    fl = _d(inst.get("flight"))
    step = _one_line(_d(fl.get("step")).get("title"))
    if inst.get("workspace_missing"):
        return out("failed")
    if ss.get("waiting"):
        return out("waiting")
    if ss.get("start_failed"):
        return out("failed")
    if ss.get("held"):
        return out("offline", True)
    if inst.get("sleeping"):
        # Asleep with work to check: what Needs you says leads, "asleep"
        # second (judge 9, finding 3; the web's rowStatus the same).
        if _d(inst.get("ready_to_check")).get("card"):
            return out("review", True, ASLEEP_REVIEW_LINE)
        return out("asleep")
    reason = ss["reason"]
    if ss["state"] == "needs_you":
        if reason == "signin":
            return out("waiting", True, wait_word("signin"))
        if reason == "agent_missing":
            name = str(_d(ss.get("block")).get("name") or "its agent")
            return out("failed", True, "Failed: %s isn't installed" % name)
        if reason == "question":
            return out("asks", True, _ask_line(inst))
        if reason == "flight_you":
            return out("asks", True, step or "Your turn on its route")
        if reason == "flight_paused":
            return out(
                "paused",
                True,
                ("Paused before " + step) if step else "Paused on its route",
            )
        if reason == "flight_halted":
            n = _failed_count(fl.get("reason"))
            return out(
                "failed",
                True,
                n or ((step + " failed") if step else "A stop failed"),
            )
        if reason == "verify_confirm":
            return out("review", True, _REASON_LINE[reason])
        if reason == "verify_blocked":
            return out("asks", True, _REASON_LINE[reason])
        return out("failed", True, _REASON_LINE.get(reason, ""))
    if ss["state"] == "offline":
        return out("offline", True)
    if ss["state"] == "limit":
        return out("waiting")
    if ss["state"] == "starting":
        return out("moving") if ss.get("moving") else out("waiting")
    if ss["state"] == "working":
        return out("working")
    work = _d(inst.get("work"))
    # One fact decides merged: the work's, when the row has work (judge 10,
    # daily 7); the row's pull request only without it.
    if _work_merged(work) if work.get("id") else inst.get("pr_merged"):
        # Merged is not done (wave 1.28, core.work_open): work still waiting
        # for its deploy or its live check says so, a failed live check is
        # failed, and only done work has landed. Merged is read from the
        # work item too (a local merge, a PR merged after the row last
        # looked): merged work is never "Ready to review".
        stage = str(work.get("stage") or "")
        if stage == "failed":
            return out("failed", False, str(work.get("line") or ""))
        if stage and stage != "done":
            return out("waiting", False, str(work.get("line") or ""), merged=True)
        return out("landed")
    if ss.get("ready_to_check"):
        return out("review", True, "Ready to review")
    return out("idle")


def _work_merged(work: dict) -> bool:
    """A row's ``work`` is merged: its ``merged``; a work record without it
    (an older server) by its stage, which only merged work reaches."""
    if "merged" in work:
        return bool(work.get("merged"))
    return str(work.get("stage") or "") in ("deploy", "checking", "failed", "done")


def state_of(inst: dict) -> str:
    """The row's state id (``STATES``): what the sidebar's icon says."""
    return row_status(inst)["state"]


def is_starting(inst: dict) -> bool:
    """The row's agent is still starting (made, not yet read): what it waits
    for, a sign-in say, is not known yet."""
    return _derive(inst).get("state") == "starting"


def state_cell(rs: dict) -> str:
    """The STATE word ``mindflock ls`` and ``new`` print for a
    :func:`row_status`: its state's CLI word, except for a row that needs you
    in a state no Needs you group holds. Only sign-in is such a row: its icon
    says Waits, which alone reads as going on by itself, while its card is
    counted in Stopped. It says "stopped", the word of the count line under
    the table, so one state has one word in both. And merged work not done
    yet (its Waits icon, the work's line under it) says "merged"."""
    st = STATES[rs["state"]]
    if rs.get("needs_you") and not st.get("group"):
        return GROUPS["stopped"]["short"]
    if rs.get("merged") and rs["state"] == "waiting":
        # Merged work still waiting for its deploy or live check: "waits"
        # with an empty NEEDS cell read as stuck (the disk walk, 2027-01-02).
        return CLI_MERGED
    return st["cli"]


#: The STATE word of a merged row whose work is not done yet (a CLI word:
#: the sidebar shows the work's own line under its Waits icon).
CLI_MERGED = "merged"


def since_text(since, now: Optional[float] = None) -> str:
    """How long it has been in its state: "40 s", "12 min", "3 h", "2 d";
    "" when the row does not say."""
    since = _num(since)
    if since <= 0:
        return ""
    secs = max(0, int((time.time() if now is None else now) - since))
    if secs < 60:
        return "%d s" % secs
    if secs < 3600:
        return "%d min" % (secs // 60)
    if secs < 86400:
        return "%d h" % (secs // 3600)
    return "%d d" % (secs // 86400)


def groups_of_bands(counts: dict) -> Dict[str, int]:
    """The server's band counts (``GET /api/decisions`` ``counts``) by the
    table's Needs you groups."""
    counts = _d(counts)
    return {g["id"]: int(_num(counts.get(g["band"]))) for g in GROUPS.values()}


def groups_of_rows(rows: Iterable[dict]) -> Dict[str, int]:
    """The Needs you groups as the rows' own states fill them (for a server
    with no ``/api/decisions``; your list is not in the rows)."""
    out = {g: 0 for g in GROUPS}
    for row in rows:
        rs = row_status(row)
        group = STATES[rs["state"]].get("group")
        if _d(_d(row).get("agent_block")).get("why"):
            # Its Needs you card sits with the things that stopped
            # (core.decisions_start), whatever its icon.
            group = "stopped"
        if rs["needs_you"] and group:
            out[group] += 1
    return out


def count_line(groups: Dict[str, int]) -> str:
    """ "12 need you: 5 waiting · 3 stopped · 3 to check · 1 from your list"
    (a zero group left out); "Nothing needs you" at zero."""
    total = sum(int(groups.get(g, 0)) for g in GROUPS)
    if not total:
        return "Nothing needs you"
    parts = ["%d %s" % (groups[g], GROUPS[g]["short"]) for g in GROUPS if groups.get(g)]
    head = "%d %s" % (total, "needs you" if total == 1 else "need you")
    return head + ": " + " · ".join(parts)
