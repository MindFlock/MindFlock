"""What Home's agent is doing while it answers, in the person's words.

Read from the agent CLI's own transcript (``core.transcript_blocks``: the
file Claude Code or Codex writes), never invented and never from the
terminal: each tool call the agent makes becomes one step ("Reading
api-auth's last reply", "Searching sessions for “redis”"), and its own
short words between them ("Let me check the tests") one more.

Cost: no model call. While a reply is open the live pump (routes/home.py,
once a second, only while a page listens) reads what the transcript grew
since the last look, from the byte it stopped at (the first look reads at
most :data:`TAIL_BYTES` from the end). Nothing is read while no reply is
open.

The answer's own text cannot grow here: it is the argument of the agent's
``home_reply`` call, and a CLI writes a tool call to its transcript only
once the whole call is written. It lands whole, when sent.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from typing import Callable, Dict, List, Optional, Tuple

#: Bytes the first look at a transcript reads from its end.
TAIL_BYTES = 512 * 1024
#: Bytes one later look reads at most.
LOOK_BYTES = 2 * 1024 * 1024
#: Steps one reply keeps (the newest last).
STEPS_MAX = 40
#: Characters of one step's words.
WORDS_MAX = 90

#: Tools that say nothing a person needs (bookkeeping).
QUIET = {"whoami", "TodoWrite", "todo_write", "update_plan", "ExitPlanMode"}


def _short(text: str, n: int = 40) -> str:
    t = " ".join(str(text or "").split())
    return t if len(t) <= n else t[: n - 1].rstrip() + "…"


def _args(summary: str) -> dict:
    """The tool call's arguments when its summary is their JSON (cut at 300
    characters by the decoder: a cut one still gives its first keys)."""
    s = str(summary or "").strip()
    if not s.startswith("{"):
        return {}
    try:
        got = json.loads(s)
        return got if isinstance(got, dict) else {}
    except ValueError:
        out = {}
        for k, v in re.findall(r'"(\w+)":\s*"((?:[^"\\]|\\.)*)"', s):
            out.setdefault(k, v)
        return out


def _name(args: dict, summary: str) -> str:
    for k in ("title", "session", "name", "to"):
        v = args.get(k)
        if isinstance(v, str) and v.strip():
            return _short(v, 40)
    v = args.get("titles")
    if isinstance(v, list) and v:
        return str(len(v)) + (" session" if len(v) == 1 else " sessions")
    if not args and summary and not summary.startswith("{"):
        return _short(summary, 40)
    return ""


def _base(path: str) -> str:
    return os.path.basename(str(path or "").rstrip("/")) or str(path or "")


def words_for(tool: str, summary: str) -> Optional[str]:
    """One step's words for one tool call, or None for bookkeeping. Pure."""
    raw = str(tool or "")
    name = raw.split("__")[-1] if raw.startswith("mcp__") else raw
    args = _args(summary)
    who = _name(args, summary)
    if name in QUIET:
        return None
    mf = {
        "list_sessions": "Looking at your sessions",
        "list_devices": "Looking at your computers",
        "hub": "Looking at the overview of everything open",
        "list_runs": "Looking at team runs",
        "flight_status": "Looking at routes",
        "describe_flight": "Looking at routes",
        "list_tickets": "Looking at tickets",
        "list_todos": "Looking at your to-dos",
        "list_followups": "Looking at follow-ups",
        "check_inbox": "Reading its messages",
        "list_review_notes": "Reading review notes",
        "home_reply": "Sending the answer",
    }
    if name in mf:
        return mf[name]
    if name == "get_session":
        return "Looking at " + who if who else "Looking at a session"
    if name == "read_output":
        return (
            "Reading what %s last said" % who
            if who
            else "Reading a session's last reply"
        )
    if name == "get_diff":
        return "Reading %s's changes" % who if who else "Reading a session's changes"
    if name in ("get_run", "wait_for_run"):
        return "Looking at a team run"
    if name == "search_sessions":
        q = args.get("query") or (summary if not summary.startswith("{") else "")
        return (
            "Searching sessions for “%s”" % _short(q, 40) if q else "Searching sessions"
        )
    if name == "send_message":
        return "Messaging " + who if who else "Sending a message"
    if name == "answer_prompt":
        return (
            "Answering %s's question" % who if who else "Answering a session's question"
        )
    if name in ("spawn_session", "spawn_ticket_session"):
        return "Starting a session"
    if name in ("Read", "read_file", "view"):
        return "Reading " + _short(
            _base(args.get("file_path") or args.get("path") or summary), 50
        )
    if name in ("Grep", "grep", "search"):
        return "Searching for “%s”" % _short(args.get("pattern") or summary, 40)
    if name in ("Glob", "glob", "list_dir", "LS"):
        return "Looking for files " + _short(
            args.get("pattern") or args.get("path") or summary, 40
        )
    if name in ("Bash", "shell", "exec_command", "local_shell", "run_command"):
        return "Running " + _short(
            args.get("command") or args.get("cmd") or summary, 50
        )
    if name == "WebFetch":
        m = re.match(r"https?://([^/\s]+)", str(args.get("url") or summary))
        return "Reading " + (m.group(1) if m else "a web page")
    if name == "WebSearch":
        return "Searching the web for “%s”" % _short(args.get("query") or summary, 40)
    if name in ("Task", "Agent"):
        return "Asking a helper agent"
    if name in ("Edit", "Write", "MultiEdit", "apply_patch", "NotebookEdit"):
        return "Editing " + _short(
            _base(args.get("file_path") or args.get("path") or summary), 50
        )
    return "Using " + name.replace("_", " ")


def said_words(text: str) -> Optional[str]:
    """The agent's own words between steps, as one quoted line. Pure."""
    t = " ".join(str(text or "").split())
    if not t:
        return None
    first = re.split(r"(?<=[.!?:])\s", t, maxsplit=1)[0]
    return "“%s”" % _short(first, WORDS_MAX - 2)


class Reader:
    """One cursor over Home's agent's transcript, shared by every open reply:
    each new block goes to the question being worked on. A question is seen
    when its framed words ("[Home entry <id> …") are in the transcript, typed
    at an idle prompt or queued while another turn ran; its part ends with
    the ``home_reply`` call that names it. Steps between belong to the
    oldest question seen and not yet answered.

    ``locate()`` → ``(path, kind)`` or ``(None, "")``; ``read(path, kind,
    after, max_bytes)`` → ``transcript_blocks.read_blocks``'s answer."""

    def __init__(
        self, locate: Callable[[], Tuple[Optional[str], str]], read: Callable
    ) -> None:
        self.locate = locate
        self.read = read
        self.lock = threading.Lock()
        self.path: Optional[str] = None
        self.offset: Optional[int] = None
        self.at: Dict[str, dict] = {}
        self.order: List[str] = []

    def _st(self, entry_id: str) -> dict:
        st = self.at.get(entry_id)
        if st is None:
            st = self.at[entry_id] = {
                "seen": False,
                "answered": False,
                "last": None,
                "last_at": 0.0,
                "steps": [],
            }
        return st

    def forget(self, keep: List[str]) -> None:
        with self.lock:
            for k in list(self.at):
                if k not in keep:
                    del self.at[k]
            self.order = [k for k in self.order if k in self.at]
            if not self.at:
                self.path, self.offset = None, None

    def _current(self, open_ids: List[str]) -> Optional[str]:
        for k in self.order:
            st = self.at.get(k)
            if st and st["seen"] and not st["answered"] and k in open_ids:
                return k
        return None

    def look(self, open_ids: List[str]) -> Dict[str, dict]:
        """What is new for each open entry → ``{id: {"steps": [{at, words}],
        "found", "arrived", "answered", "last", "last_at", "readable"}}``. ``found``:
        the agent is on it (it is the oldest question seen and unanswered, or
        has been answered); ``last``: the kind of the newest block of its part
        (``user``, ``tool_call``, ``tool_result``, ``assistant``)."""
        path, kind = self.locate()
        with self.lock:
            for k in open_ids:
                self._st(k)
            new: Dict[str, List[dict]] = {k: [] for k in open_ids}
            readable = bool(path)
            if path:
                try:
                    size = os.path.getsize(path)
                    if self.path != path or self.offset is None or self.offset > size:
                        self.path, self.offset = path, max(0, size - TAIL_BYTES)
                    got = self.read(path, kind, self.offset, LOOK_BYTES)
                    self.offset = got.get("offset", self.offset)
                except (OSError, ValueError):
                    got, readable = {"blocks": []}, False
                for b in got.get("blocks") or []:
                    self._take(b, open_ids, new)
            cur = self._current(open_ids)
            out = {}
            for k in open_ids:
                st = self.at[k]
                out[k] = {
                    "steps": new.get(k) or [],
                    "found": st["answered"] or (st["seen"] and k == cur),
                    # In its transcript at all: taken now or queued behind.
                    "arrived": bool(st["seen"] or st["answered"]),
                    "answered": st["answered"],
                    "last": st["last"],
                    "last_at": st["last_at"],
                    "readable": readable,
                }
            return out

    def _take(self, b: dict, open_ids: List[str], new: Dict[str, List[dict]]) -> None:
        k = b.get("kind")
        at = float(b.get("ts") or time.time())
        if k == "user":
            m = re.search(r"\[Home entry ([A-Za-z0-9_-]+)", str(b.get("text") or ""))
            if m and m.group(1) in self.at:
                st = self.at[m.group(1)]
                if not st["seen"]:
                    st["seen"] = True
                    st["last"], st["last_at"] = "user", at
                    self.order.append(m.group(1))
            return
        if k not in ("tool_call", "tool_result", "assistant"):
            return
        target = self._current(open_ids)
        if k == "tool_call" and str(b.get("tool") or "").endswith("home_reply"):
            m = re.search(r'"entry":\s*"([A-Za-z0-9_-]+)"', str(b.get("summary") or ""))
            if m and m.group(1) in self.at:
                target = m.group(1)
        if target is None:
            return
        st = self.at[target]
        st["last"], st["last_at"] = k, at
        steps = new.setdefault(target, [])
        if k == "tool_call":
            w = words_for(b.get("tool") or "", b.get("summary") or "")
            if str(b.get("tool") or "").endswith("home_reply"):
                st["answered"] = True
            if w:
                steps.append({"at": at, "words": _short(w, WORDS_MAX)})
        elif k == "tool_result":
            if b.get("is_error") and steps:
                steps[-1]["fail"] = True
        else:
            w = said_words(b.get("text") or "")
            if w:
                steps.append({"at": at, "words": w, "said": True})


def merged(old: List[dict], new: List[dict]) -> List[dict]:
    """A reply's steps with the new ones after: the same words twice in a
    row are one step; the newest :data:`STEPS_MAX` stay. Pure."""
    out = [dict(s) for s in old or []]
    for s in new or []:
        if out and out[-1].get("words") == s.get("words"):
            if s.get("fail"):
                out[-1]["fail"] = True
            continue
        out.append(dict(s))
    return out[-STEPS_MAX:]
