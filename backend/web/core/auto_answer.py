"""Permissions answered Yes by MindFlock itself, and the list of them.

When an agent asks a permission that is not on the danger list
(core.danger_list ``classify``), MindFlock presses the prompt's own "Yes"
(once, never "Yes, and don't ask again") through the same check-and-type a
person's answer takes (server ``_answer_dialog``, pinned to the prompt's
id: a prompt that changed meanwhile is not typed into). The dialog watch
calls :func:`maybe_answer` on a prompt it saw hold still
(server ``_dialog_watch_loop``).

Never answered by itself, so it stays a Needs you card: anything on the
list, anything that can't be classified, a session whose project kept a
"No" to the same ask, and everything while the list's ``auto_yes`` is off.
The four locks (red zones, fences, the push guard, tree_guard) refuse
before a prompt is drawn, so they keep winning.

Each Yes is one line in the session's log (``auto_answers.json`` in
MindFlock's home, core.made_by_us): ``{at, what, words}``. A person sees in
one place everything answered for them: :func:`answered` (``GET
/api/danger-list/answered``: a count per session, and a session's lines).
Never raises.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Dict, List, Optional

from backend.web.core import danger_list as _dl

STORE = "auto_answers.json"

#: A session's newest lines kept, how long, and how many sessions.
PER_SESSION = 200
KEEP_S = 30 * 86400.0
MAX_SESSIONS = 500

#: Prompt ids already judged: each prompt is judged, and answered, once.
_SEEN: Dict[str, float] = {}
_SEEN_MAX = 2048

_LOCK = threading.Lock()


def _store_path() -> Optional[Path]:
    home = os.environ.get("MINDFLOCK_HOME", "").strip()
    if home:
        return Path(os.path.expanduser(home)) / STORE
    try:
        from backend.config.config import GetConfigDir

        return Path(GetConfigDir()) / STORE
    except Exception:  # noqa: BLE001 — the home guard refused the real home
        return None


def _load() -> Dict[str, dict]:
    path = _store_path()
    if path is None:
        return {}
    try:
        got = json.loads(path.read_text("utf-8"))
    except Exception:  # noqa: BLE001 — none yet
        return {}
    sessions = got.get("sessions") if isinstance(got, dict) else None
    return {
        str(k): v
        for k, v in (sessions or {}).items()
        if isinstance(v, dict) and isinstance(v.get("items"), list)
    }


def _save(sessions: Dict[str, dict]) -> None:
    path = _store_path()
    if path is None:
        return
    try:
        from backend.fsutil import atomic_write_text

        path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write_text(path, json.dumps({"sessions": sessions}, indent=1))
    except Exception:  # noqa: BLE001 — the next answer writes it again
        pass


def words(what: str) -> str:
    """The log line for a Yes MindFlock gave."""
    return "Answered Yes by itself: %s (not on the danger list)" % what


def record(title: str, what: str, now: Optional[float] = None) -> dict:
    """Write down a Yes given for ``title`` → the line."""
    now = time.time() if now is None else now
    line = {"at": now, "what": str(what)[:300], "words": words(str(what)[:300])}
    with _LOCK:
        sessions = _load()
        s = sessions.setdefault(title, {"count": 0, "items": []})
        s["count"] = int(s.get("count") or 0) + 1
        s["items"] = [
            x
            for x in s["items"] + [line]
            if isinstance(x, dict) and now - float(x.get("at") or 0) < KEEP_S
        ][-PER_SESSION:]
        s["last"] = now
        if len(sessions) > MAX_SESSIONS:
            keep = sorted(sessions, key=lambda k: -float(sessions[k].get("last") or 0))
            sessions = {k: sessions[k] for k in keep[:MAX_SESSIONS]}
        _save(sessions)
    return line


def answered(session: str = "") -> dict:
    """``{counts: {title: n}}``, plus ``items`` (newest first) for one
    ``session``: everything MindFlock answered Yes for that session."""
    sessions = _load()
    out: dict = {"counts": {k: int(v.get("count") or 0) for k, v in sessions.items()}}
    if session:
        items = (sessions.get(session) or {}).get("items") or []
        out["session"] = session
        out["items"] = list(reversed(items))
    return out


def rename_session(old: str, new: str) -> bool:
    """A renamed session keeps its lines (core.rename_stores)."""
    with _LOCK:
        sessions = _load()
        if old not in sessions or old == new:
            return False
        got = sessions.pop(old)
        if new in sessions:
            got["items"] = sorted(
                sessions[new]["items"] + got["items"], key=lambda x: x.get("at") or 0
            )[-PER_SESSION:]
            got["count"] = int(got.get("count") or 0) + int(
                sessions[new].get("count") or 0
            )
        sessions[new] = got
        _save(sessions)
    return True


def _seen(dialog_id: str) -> bool:
    if dialog_id in _SEEN:
        return True
    if len(_SEEN) >= _SEEN_MAX:
        _SEEN.clear()
    _SEEN[dialog_id] = time.time()
    return False


def _project_said_no(title: str, what: str) -> bool:
    """Whether ``title``'s project kept a "No" to this very ask (a stricter
    rule of its own: it wins)."""
    try:
        from backend.web.core import events as _events
        from backend.web.core import projects as _projects

        if not _projects.has_projects():
            return False
        rows = _events.sessions_snapshot()
        lid = next(
            (
                str(r.get("lineage_id") or "")
                for r in rows
                if isinstance(r, dict) and r.get("title") == title
            ),
            "",
        )
        if not lid:
            return False
        flat = " ".join(what.split()).lower()
        for pid, members in (_projects.memberships(rows) or {}).items():
            if lid not in (members or {}):
                continue
            for d in _projects.decisions_of(pid):
                if d.get("kind") != "permission":
                    continue
                said = str(d.get("said") or "").strip().lower()
                asked = " ".join(str(d.get("asked") or "").split()).lower()
                if said.startswith("no") and flat and flat in asked:
                    return True
    except Exception:  # noqa: BLE001 — can't tell: no rule of its own
        return False
    return False


def maybe_answer(title: str) -> Optional[dict]:
    """Judge the prompt on ``title``'s screen now and, when it is not on
    the danger list, press its Yes → the verdict (``answered`` true when
    Yes was pressed), or None when there was nothing to judge (no live
    session, no prompt, a prompt judged before, the list's Yes off)."""
    try:
        from backend.session import tmux
        from backend.web import server as _srv
        from backend.web.core import agent_io as _agent_io

        data = _dl.load()
        if not _dl.auto_yes_on(data):
            return None
        inst = _srv.ENGINE.instances.get(title)
        if inst is None:
            return None
        live = _srv._live_session_name(tmux.to_mindflock_tmux_name(title))
        if live is None:
            return None
        program = getattr(inst, "Program", "") or ""
        body, err = _agent_io.current_dialog(live, program)
        if err is not None or not isinstance(body, dict) or not body.get("id"):
            return None
        if _seen("%s\0%s" % (title, body["id"])):
            return None
        model = _srv._dialog_answer(inst, body)
        try:
            folder = inst.GetWorktreePath() or ""
        except Exception:  # noqa: BLE001 — no folder: nothing is inside it
            folder = ""
        verdict = _dl.classify(body, model, folder, data=data)
        if verdict["verdict"] != _dl.YES:
            return dict(verdict, answered=False)
        if _project_said_no(title, verdict.get("what") or ""):
            return dict(
                verdict,
                verdict=_dl.UNSURE,
                why="its project said No to this before",
                answered=False,
            )
        yes = verdict.pop("yes")
        keys = list(yes.get("keys") or [yes.get("key")])
        _out, status = _srv._answer_dialog(
            inst, title, "", keys, body["id"], "agent", None
        )
        if status >= 300:
            return dict(verdict, answered=False, why="the prompt changed")
        record(title, verdict.get("what") or "")
        return dict(verdict, answered=True)
    except Exception:  # noqa: BLE001 — never a Yes by accident: a card
        return None
