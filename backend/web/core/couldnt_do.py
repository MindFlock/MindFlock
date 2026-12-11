"""The "Couldn't do" list: tasks an agent did not finish, kept so they can be
tried again later — with a clearer request, a better way to check the work,
or a newer model (docs/web-ui.md "Couldn't do", docs/web-api.md).

Each item says what was asked, what went wrong, and why, as ONE of three
reasons: the request was unclear (``unclear``), there was no way to check the
work (``no_check``), or the model can't do it yet (``model_limit``); ``""``
until someone sorts it. Most turn out to be the first two, which is the point
of keeping the list: those are fixable today.

Stored in ``<config dir>/couldnt_do.json`` (``$MINDFLOCK_COULDNT_DO_FILE``
overrides it; tests point it at a tmp file), ``{"items": [Item]}``, every
write atomic (temp file + ``os.replace``) under the module lock, like the
review notes' store. An Item::

    {"id", "created", "updated", "task", "what_went_wrong",
     "reason": "unclear"|"no_check"|"model_limit"|"",
     "session", "repo", "program", "model",
     "models_offered": [str],          # the agent's model list when the item
                                       # was made or last tried
     "tries": [{"ts", "session", "model", "outcome"}],
     "state": "open"|"done"|"dropped",
     "source": "person"|"report"}

Items outlive their session: closing or deleting a session never removes
one (``core.session_removal`` leaves this store alone); a rename moves the
titles it names (``core.rename_stores``).

``source: "report"`` items come from a worker's ``report_result`` with status
``failed`` (:func:`note_report`, called by the server's message route): one
per session — a second failed report from the same session adds nothing, and
a report from a session that IS a try of an item lands on that try's outcome
instead.

:func:`newer_models` is pure: the models offered now for the item's agent
that were not offered when it was made or last tried.
"""

from __future__ import annotations

import os
import secrets
import threading
import time
from typing import Any, Dict, Iterable, List, Optional, Sequence

from backend.config.config import GetConfigDir
from backend.config.home_guard import guard
from backend.fsutil import atomic_write_json, read_json

__all__ = [
    "CouldntDoError",
    "REASONS",
    "STATES",
    "store_path",
    "add",
    "update",
    "list_items",
    "get",
    "drop",
    "mark_done",
    "record_try",
    "note_report",
    "newer_models",
    "reason_counts",
    "rename_session",
]

_FileName = "couldnt_do.json"
_LOCK = threading.Lock()

#: The whole list, oldest closed items trimmed first past this.
MAX_ITEMS = 500
#: What was asked / what went wrong.
MAX_TASK = 4000
MAX_WRONG = 4000
#: A session title, a program, a model, a repo path.
MAX_NAME = 200
MAX_PATH = 1000
#: Tries kept per item (the newest).
MAX_TRIES = 50
#: Models remembered per item.
MAX_MODELS = 60
#: A try's outcome word.
MAX_OUTCOME = 24

REASONS = ("unclear", "no_check", "model_limit", "")
STATES = ("open", "done", "dropped")
SOURCES = ("person", "report")
#: Outcomes a try can carry: started (just now), or what its session reported.
OUTCOMES = ("started", "done", "failed", "blocked")


class CouldntDoError(ValueError):
    """An item that can't be stored as given (the message says why)."""


class NotFound(KeyError):
    """No item with that id."""


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
def store_path() -> str:
    env = os.environ.get("MINDFLOCK_COULDNT_DO_FILE")
    if env:
        return guard(env, "couldn't-do list")
    return os.path.join(GetConfigDir(), _FileName)


def _load() -> List[dict]:
    data = read_json(store_path(), {}, expect=dict)
    items = data.get("items") if isinstance(data, dict) else None
    return [i for i in (items or []) if isinstance(i, dict) and i.get("id")]


def _save(items: List[dict]) -> None:
    path = store_path()
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    atomic_write_json(path, {"items": items}, prefix=".cd.")


def _new_id() -> str:
    return "cd_" + secrets.token_hex(6)


def _str(v: Any, limit: int) -> str:
    if not isinstance(v, str):
        return ""
    v = v.strip()
    return v if len(v) <= limit else v[: limit - 1].rstrip() + "…"


def _models(v: Any) -> List[str]:
    out: List[str] = []
    for m in v or ():
        if isinstance(m, str) and m.strip() and m.strip() not in out:
            out.append(m.strip()[:MAX_NAME])
        if len(out) >= MAX_MODELS:
            break
    return out


def _reason(v: Any) -> str:
    v = v if isinstance(v, str) else ""
    if v not in REASONS:
        raise CouldntDoError(
            "reason is one of unclear, no_check, model_limit or empty (not sorted)"
        )
    return v


def _trim(items: List[dict]) -> List[dict]:
    """Past :data:`MAX_ITEMS`, drop the oldest closed (done / dropped) items
    first, then the oldest open ones."""
    over = len(items) - MAX_ITEMS
    if over <= 0:
        return items
    closed = sorted(
        (i for i in items if i.get("state") != "open"),
        key=lambda i: i.get("updated") or 0,
    )
    gone = {id(i) for i in closed[:over]}
    items = [i for i in items if id(i) not in gone]
    over = len(items) - MAX_ITEMS
    if over > 0:
        items = sorted(items, key=lambda i: i.get("created") or 0)[over:]
    return items


def _find(items: List[dict], item_id: str) -> dict:
    for it in items:
        if it.get("id") == item_id:
            return it
    raise NotFound(item_id)


def _copy(it: dict) -> dict:
    out = dict(it)
    out["tries"] = [dict(t) for t in it.get("tries") or []]
    out["models_offered"] = list(it.get("models_offered") or [])
    return out


# --------------------------------------------------------------------------- #
# Reads
# --------------------------------------------------------------------------- #
def list_items(include_closed: bool = False) -> List[dict]:
    """Every item, newest first; only open ones unless ``include_closed``."""
    with _LOCK:
        items = _load()
    if not include_closed:
        items = [i for i in items if i.get("state", "open") == "open"]
    return [_copy(i) for i in sorted(items, key=lambda i: -(i.get("created") or 0))]


def get(item_id: str) -> Optional[dict]:
    with _LOCK:
        try:
            return _copy(_find(_load(), item_id))
        except NotFound:
            return None


def reason_counts(items: Iterable[dict]) -> Dict[str, int]:
    """``{unclear, no_check, model_limit, unsorted}`` over open items."""
    out = {"unclear": 0, "no_check": 0, "model_limit": 0, "unsorted": 0}
    for it in items:
        if it.get("state", "open") != "open":
            continue
        r = it.get("reason") or ""
        out[r if r in out else "unsorted"] += 1
    return out


def newer_models(item: dict, models_now: Sequence[str]) -> List[str]:
    """The models offered now (``models_now``, best first) that were not
    offered when ``item`` was made or last tried. An item that never knew
    its agent's list has no baseline, so nothing reads as newer."""
    seen = set(_models(item.get("models_offered")))
    if not seen:
        return []
    return [m for m in _models(models_now) if m not in seen]


# --------------------------------------------------------------------------- #
# Writes
# --------------------------------------------------------------------------- #
def add(
    task: str,
    what_went_wrong: str = "",
    reason: str = "",
    session: str = "",
    repo: str = "",
    program: str = "",
    model: str = "",
    models_offered: Sequence[str] = (),
    source: str = "person",
    now: Optional[float] = None,
) -> dict:
    """A new open item → its copy. ``task`` is required."""
    task_s = _str(task, MAX_TASK)
    if not task_s:
        raise CouldntDoError("say what was asked (task)")
    ts = time.time() if now is None else now
    item = {
        "id": _new_id(),
        "created": ts,
        "updated": ts,
        "task": task_s,
        "what_went_wrong": _str(what_went_wrong, MAX_WRONG),
        "reason": _reason(reason),
        "session": _str(session, MAX_NAME),
        "repo": _str(repo, MAX_PATH),
        "program": _str(program, MAX_NAME),
        "model": _str(model, MAX_NAME),
        "models_offered": _models(models_offered),
        "tries": [],
        "state": "open",
        "source": source if source in SOURCES else "person",
    }
    with _LOCK:
        items = _load()
        items.append(item)
        _save(_trim(items))
    return _copy(item)


#: Fields :func:`update` takes, and how each is cleaned.
_EDITABLE = {
    "task": lambda v: _str(v, MAX_TASK),
    "what_went_wrong": lambda v: _str(v, MAX_WRONG),
    "reason": _reason,
    "program": lambda v: _str(v, MAX_NAME),
    "model": lambda v: _str(v, MAX_NAME),
    "repo": lambda v: _str(v, MAX_PATH),
}


def update(item_id: str, now: Optional[float] = None, **fields: Any) -> dict:
    """Change ``task`` / ``what_went_wrong`` / ``reason`` / ``program`` /
    ``model`` / ``repo`` / ``state`` → the item. Unknown fields are refused."""
    bad = [k for k in fields if k not in _EDITABLE and k != "state"]
    if bad:
        raise CouldntDoError("can't change %s" % ", ".join(sorted(bad)))
    clean: Dict[str, Any] = {}
    for k, v in fields.items():
        if k == "state":
            if v not in STATES:
                raise CouldntDoError("state is open, done or dropped")
            clean[k] = v
        else:
            clean[k] = _EDITABLE[k](v)
    if "task" in clean and not clean["task"]:
        raise CouldntDoError("an item needs its task")
    with _LOCK:
        items = _load()
        it = _find(items, item_id)
        it.update(clean)
        it["updated"] = time.time() if now is None else now
        _save(items)
        return _copy(it)


def drop(item_id: str) -> dict:
    """Off the list (kept as ``dropped``; ``update(state="open")`` brings it
    back)."""
    return update(item_id, state="dropped")


def mark_done(item_id: str) -> dict:
    return update(item_id, state="done")


def record_try(
    item_id: str,
    session: str,
    model: str = "",
    models_offered: Optional[Sequence[str]] = None,
    outcome: str = "started",
    now: Optional[float] = None,
) -> dict:
    """A new try of the item in ``session`` on ``model``. ``models_offered``
    (the agent's list now) becomes the item's baseline, so a model is
    "newer" only until it has been tried with. The item is open again."""
    session_s = _str(session, MAX_NAME)
    if not session_s:
        raise CouldntDoError("a try needs the session it runs in")
    ts = time.time() if now is None else now
    with _LOCK:
        items = _load()
        it = _find(items, item_id)
        tries = list(it.get("tries") or [])
        tries.append(
            {
                "ts": ts,
                "session": session_s,
                "model": _str(model, MAX_NAME),
                "outcome": outcome if outcome in OUTCOMES else "started",
            }
        )
        it["tries"] = tries[-MAX_TRIES:]
        if models_offered is not None:
            seen = _models(models_offered)
            if seen:
                it["models_offered"] = seen
        it["state"] = "open"
        it["updated"] = ts
        _save(items)
        return _copy(it)


def note_report(
    session: str,
    status: str,
    text: str,
    task: str = "",
    repo: str = "",
    program: str = "",
    model: str = "",
    models_offered: Sequence[str] = (),
    now: Optional[float] = None,
) -> Optional[dict]:
    """A worker's ``report_result`` from ``session`` (``status`` done /
    failed / blocked, ``text`` its summary).

    * From a session that is a TRY of an item: that try's outcome becomes the
      status (the person then marks the item done, or sorts it again) → the
      item.
    * Else a ``failed`` one adds an item (reason not sorted) carrying the
      session's task and the report's text — once per session: a session
      that already has an item adds nothing → None.
    * Anything else → None."""
    session_s = _str(session, MAX_NAME)
    if not session_s:
        return None
    status = status if status in OUTCOMES else ""
    ts = time.time() if now is None else now
    with _LOCK:
        items = _load()
        for it in items:
            tries = it.get("tries") or []
            for t in reversed(tries):
                if t.get("session") == session_s:
                    if status and t.get("outcome") != status:
                        t["outcome"] = status
                        it["updated"] = ts
                        _save(items)
                    return _copy(it)
        if status != "failed":
            return None
        if any(it.get("session") == session_s for it in items):
            return None
    return add(
        task=task or ("(the task of %s)" % session_s),
        what_went_wrong=text,
        reason="",
        session=session_s,
        repo=repo,
        program=program,
        model=model,
        models_offered=models_offered,
        source="report",
        now=ts,
    )


def rename_session(old: str, new: str) -> None:
    """A renamed session: its items and tries name it by its new title."""
    with _LOCK:
        items = _load()
        changed = False
        for it in items:
            if it.get("session") == old:
                it["session"] = new
                changed = True
            for t in it.get("tries") or []:
                if t.get("session") == old:
                    t["session"] = new
                    changed = True
        if changed:
            _save(items)


# --------------------------------------------------------------------------- #
# What a session can tell us (the routes and the report hook)
# --------------------------------------------------------------------------- #
def models_for(program: str) -> List[str]:
    """The models New offers for ``program`` now, best first (what
    ``GET /api/providers`` sends as ``models``); ``[]`` when it has no
    picker or isn't a known agent."""
    if not program:
        return []
    try:
        from backend import providers
        from backend.providers import auth_profiles as _ap

        p = providers.resolve(program)
        if p.name == "generic" or _ap.default_account_names_model(p.name):
            return []
        return [str(m) for m in p.model_choices()]
    except Exception:  # noqa: BLE001 — a broken provider has no list
        return []


def program_name(program: str) -> str:
    """The provider NAME behind a session's program (an alias, a path or a
    command line), so items compare and New's Agent field takes it."""
    if not program:
        return ""
    try:
        from backend import providers

        p = providers.resolve(program)
        return p.name if p.name != "generic" else program
    except Exception:  # noqa: BLE001
        return program


def session_facts(inst) -> dict:
    """``{task, repo, program, model}`` of a local session object."""
    out = {"task": "", "repo": "", "program": "", "model": ""}
    if inst is None:
        return out
    out["task"] = str(getattr(inst, "Task", "") or "")
    root = ""
    try:
        root = inst.GetGitWorktree().GetRepoPath() or ""
    except Exception:  # noqa: BLE001 — raises before Start finished
        root = ""
    if not root:
        root = str(getattr(inst, "Path", "") or "")
    out["repo"] = root
    out["program"] = program_name(str(getattr(inst, "Program", "") or ""))
    out["model"] = str(getattr(inst, "ProfileModel", "") or "")
    return out
