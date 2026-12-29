"""Settings › Experimental (SPEC §9.7, OD-79): which experiments are on.

The switches live in settings.json as ``ui.experimental = {"items": {id:
on}}`` (backend/config/settings.py ``UiSettings.experimental``), per
computer. Each is off until the person turns it on, unless this computer had
already used it before 1.0: then it stays on.

How "already used" is decided: the first time the server starts with no
``ui.experimental`` at all (an update from 0.x, or a new install), it looks
for what each experiment leaves behind on this computer (:func:`used`) and
writes the result down once (:func:`seed_once`). A new install has left
nothing behind, so everything starts off; after that the switches only move
when the person moves them. Until the seed is written, :func:`is_on` answers
from the same evidence, so a gate asked before the seed agrees with it.

The browser draws the screen (frontend/src/components/settings/screens/
Experimental.tsx) and reads the same switches (frontend/src/lib/
experiments.ts). Two experiments are decided in the browser because only the
browser has their record: the Code tree (``mf_codemap_seen``, its own
``mf_code_tree`` switch) and views in their own window (a window popped out
at start-up). The rest are gated where they live; the server gates three:
the shell hooks folder (core/events.run_shell_hooks), your own extensions
(web/addons.discover_extensions) and picked routes waiting for Run
(core/flights.picked_start_on).
"""

from __future__ import annotations

import json
import os
from typing import Callable, Dict, Iterable, List, Optional

#: Every experiment's id, in the screen's order. The browser keeps the same
#: ids (frontend/src/lib/experiments.ts EXPERIMENT_IDS); a test pins them.
EXPERIMENT_IDS = (
    "own-ext",
    "shell-hooks",
    "placement",
    "wait-run",
    "loops",
    "engine",
    "own-window",
    "logs-pane",
    "joint",
    "guest-chat",
    "people-canvas",
    "start-branch",
    "trust",
)


def _nonempty_json(path: str) -> bool:
    """Whether ``path`` holds a JSON object or list with anything in it."""
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return False
    return bool(data) if isinstance(data, (dict, list)) else False


# ---- what each experiment leaves behind ---------------------------------------


def _used_own_ext() -> bool:
    """A folder under ~/.mindflock/extensions with an extension.py."""
    from backend.web.addons import extensions_dir

    root = extensions_dir()
    try:
        return any((d / "extension.py").is_file() for d in root.iterdir() if d.is_dir())
    except OSError:
        return False


def _used_shell_hooks() -> bool:
    """An executable in any event folder of ~/.mindflock/hooks."""
    from backend.web.core import events

    try:
        root = events._hooks_root()
        subs = [d.name for d in root.iterdir() if d.is_dir()]
    except OSError:
        return False
    return any(events.hook_executables(name) for name in subs)


def _used_placement() -> bool:
    """Placement set up by hand (tags, a name, per-repo rules) or a placement
    decision on record (sessions placed among several computers)."""
    from backend.web.core import placement_store

    try:
        doc = placement_store.load()
    except Exception:  # noqa: BLE001 — a bad file is "not used"
        doc = {}
    if doc.get("tags") or doc.get("label") or doc.get("repos"):
        return True
    from backend.web.core import placement_log

    try:
        return os.path.getsize(placement_log.path()) > 0
    except OSError:
        return False


def _used_loops() -> bool:
    """A queued prompt set to keep re-running."""
    from backend.web.core import prompt_queue

    try:
        data = prompt_queue._load()
    except Exception:  # noqa: BLE001
        return False
    return any(isinstance(q, dict) and q.get("loop") is True for q in data.values())


def _used_engine() -> bool:
    """Any engine tuning written in settings.json by hand."""
    from backend.config import settings as settings_store

    g = settings_store.load_settings().general
    return bool(
        g.heavy_slots is not None
        or g.agent_warmup_mb is not None
        or g.agent_memory
        or g.self_watch_budgets_mb
    )


def _used_joint() -> bool:
    """A joint task or a Mirror on any people link."""
    try:
        from backend.peer import paths

        root = paths.peer_root()
    except Exception:  # noqa: BLE001
        return False
    for sub in ("joint", "mirror"):
        try:
            if any(n.endswith(".json") for n in os.listdir(os.path.join(root, sub))):
                return True
        except OSError:
            continue
    return False


def _used_guest_chat() -> bool:
    """A guest link was made (a guest is who session chat is for)."""
    from backend.web.core import guests

    return _nonempty_json(guests._path())


def _used_people_canvas() -> bool:
    """A link to another person (the Canvas drew their block for it)."""
    try:
        from backend.peer import paths

        return _nonempty_json(paths.links_file())
    except Exception:  # noqa: BLE001
        return False


def _used_trust() -> bool:
    """Trusted accounts, remote control on, or a pasted device token."""
    from backend.config import settings as settings_store

    g = settings_store.load_settings().general
    if g.tailnet_trusted_logins:
        return True
    if (g.remote_control or "").strip().lower() == "on":
        return True
    from backend.web.core import remote

    return _nonempty_json(remote._tokens_path())


#: How the server tells each experiment was used. "wait-run" has none: in
#: 0.x every picked route waited for Run, so nobody chose it. "logs-pane" and
#: "own-window" leave nothing on the server (the browser seeds "own-window").
_EVIDENCE: Dict[str, Callable[[], bool]] = {
    "own-ext": _used_own_ext,
    "shell-hooks": _used_shell_hooks,
    "placement": _used_placement,
    "loops": _used_loops,
    "engine": _used_engine,
    "joint": _used_joint,
    "guest-chat": _used_guest_chat,
    "people-canvas": _used_people_canvas,
    "start-branch": lambda: False,
    "trust": _used_trust,
}


def used(ids: Optional[Iterable[str]] = None) -> List[str]:
    """The experiments this computer shows signs of having used, in
    EXPERIMENT_IDS order. Never raises: a check that fails reads as unused."""
    want = set(ids) if ids is not None else set(EXPERIMENT_IDS)
    out: List[str] = []
    for eid in EXPERIMENT_IDS:
        check = _EVIDENCE.get(eid)
        if eid not in want or check is None:
            continue
        try:
            if check():
                out.append(eid)
        except Exception:  # noqa: BLE001 — evidence must never break a caller
            continue
    return out


# ---- the switches ---------------------------------------------------------------


def stored() -> Optional[Dict[str, bool]]:
    """The saved switches, or None when ``ui.experimental`` was never written."""
    from backend.config import settings as settings_store

    exp = settings_store.load_settings().ui.experimental
    if exp is None:
        return None
    return dict(exp.get("items") or {})


def is_on(eid: str) -> bool:
    """Whether experiment ``eid`` is on: its saved switch, else (before the
    seed is written) whether this computer already used it."""
    try:
        items = stored()
    except Exception:  # noqa: BLE001 — settings must never break a gate
        items = None
    if items is not None:
        return items.get(eid) is True
    return eid in used([eid])


def seed_once() -> Optional[Dict[str, bool]]:
    """Write ``ui.experimental`` from :func:`used` when it was never written
    (the first start of 1.0). Returns what it wrote, or None when there was
    nothing to do (already written, or settings.json can't be read)."""
    from backend.config import settings as settings_store

    try:
        if settings_store.load_settings_strict().ui.experimental is not None:
            return None
    except settings_store.SettingsUnreadable:
        return None
    kept = used()
    items = {eid: True for eid in kept}
    settings_store.update_settings(ui={"experimental": {"items": items, "kept": kept}})
    return items
