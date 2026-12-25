"""A changed file's facts, for the Diff tab (SPEC §5.4, OD-82).

The two things the Map knew that mattered, put where people already look:
for each file a session changed,

* ``also_changed_by`` — the other live sessions on the same repo whose own
  change (uncommitted, or committed and not merged: their diff against their
  fork point) touches the same path. Whichever is merged second has to be
  redone on top of the first.
* ``imported_by`` — how many files of this worktree import it (a change here
  can break them), off the per-repo import index the Map already keeps
  (``code_map.list_files`` + ``code_map.build_graph``).

``GET /api/instances/{title}/diff/facts`` (routes/file_facts.py) answers
:func:`facts`. Nothing here runs at session start or on a timer: the Diff
tab asks when it opens and again when any session of the repo moves its diff
stats (a turn that ended with an edit, a commit, a revert). Every piece is
cached on the worktree fingerprint inside ``code_map`` (the change lists and
the import graph), so a repeat ask on an unchanged repo costs a fingerprint
per session — and no answer is built from data older than the ask.

Never raises: a session it cannot read is left out, and a failed import
index leaves every ``imported_by`` at 0 with ``imports_partial`` set.
"""

from __future__ import annotations

import os
import time
from typing import Any, Dict, Iterable, List, Optional, Set

from backend.web.core import code_map as _code_map

#: The most names one file lists under "also changed by" (the rest are a count).
MAX_NAMES = 8


def _server():
    """``backend.web.server``, imported lazily (it imports the core)."""
    from backend.web import server

    return server


def _repo_id(wt: str) -> Optional[str]:
    try:
        from backend.config import red_zones  # lazy: config imports code_map

        ident = red_zones.repo_identity(wt)
    except Exception:  # noqa: BLE001
        return None
    return ident[0] if ident else None


def _real(path: str) -> str:
    try:
        return os.path.realpath(path)
    except Exception:  # noqa: BLE001
        return path


def _changed_paths(inst: Any, wt: str) -> Set[str]:
    return {
        str(r.get("path"))
        for r in _code_map.changed_files(inst, wt)
        if isinstance(r, dict) and r.get("path")
    }


def others_changed(
    inst: Any, wt: str, instances: Optional[dict] = None
) -> Dict[str, Set[str]]:
    """``{title: {rel paths}}`` — what each OTHER started session on the same
    repo has changed against its own fork point. Sessions sharing this very
    folder (two in-place sessions) are left out: they edit one working tree,
    there is nothing to land second. ``{}`` without a repo id."""
    my_title = getattr(inst, "Title", "")
    repo_id = _repo_id(wt)
    if not repo_id:
        return {}
    if instances is None:
        try:
            instances = _server().ENGINE.instances
        except Exception:  # noqa: BLE001
            return {}
    mine = _real(wt)
    out: Dict[str, Set[str]] = {}
    for title, other in list((instances or {}).items()):
        if other is inst or title == my_title:
            continue
        try:
            if not other.Started():
                continue
            owt = other.GetWorktreePath()
        except Exception:  # noqa: BLE001
            continue
        if not owt or not os.path.isdir(owt) or _real(owt) == mine:
            continue
        if _repo_id(owt) != repo_id:
            continue
        paths = _changed_paths(other, owt)
        if paths:
            out[str(title)] = paths
    return out


def import_counts(wt: str, paths: Iterable[str], fp: Optional[str] = None) -> tuple:
    """``({rel: n}, partial)`` — for each of ``paths``, how many OTHER files
    of the worktree import it. ``partial`` = the import index is not complete
    yet (a big repo's first read ran out of budget; the next ask resumes from
    the per-file memo), so a count may be low. Paths the index does not hold
    (a deleted file) count 0."""
    want = {p for p in paths if p}
    if not want:
        return {}, False
    try:
        rows, _trunc = _code_map.list_files(wt, (), fp=fp)
        graph = _code_map.build_graph(wt, rows, fp=fp)
    except Exception:  # noqa: BLE001
        return {p: 0 for p in want}, True
    rels: List[str] = []
    for r in rows:
        rels.append(str(r[0]) if isinstance(r, (list, tuple)) and r else str(r))
    index = {rel: i for i, rel in enumerate(rels) if rel in want}
    importers: Dict[int, Set[int]] = {i: set() for i in index.values()}
    for e in graph.get("edges") or []:
        try:
            src, dst = int(e[0]), int(e[1])
        except Exception:  # noqa: BLE001
            continue
        if dst in importers and src != dst:
            importers[dst].add(src)
    counts = {p: len(importers[index[p]]) if p in index else 0 for p in want}
    return counts, bool(graph.get("partial"))


def facts(inst: Any, wt: str, instances: Optional[dict] = None) -> dict:
    """The Diff tab's facts for one session:

    ``{"files": [{"path", "status", "added", "removed", "also_changed_by":
    [titles], "also_more": n, "imported_by": n}], "imports_partial": bool,
    "at": epoch_s}`` — one row per changed file (the Diff tab's own list:
    the change against the fork point, untracked files included), sorted by
    path. ``also_changed_by`` lists at most :data:`MAX_NAMES` titles in name
    order; ``also_more`` counts the rest."""
    at = time.time()
    try:
        rows = _code_map.changed_files(inst, wt)
    except Exception:  # noqa: BLE001
        rows = []
    if not rows:
        return {"files": [], "imports_partial": False, "at": at}
    try:
        others = others_changed(inst, wt, instances)
    except Exception:  # noqa: BLE001
        others = {}
    fp = _code_map.fingerprint(inst, wt)
    counts, partial = import_counts(wt, [str(r.get("path") or "") for r in rows], fp)
    files = []
    for r in rows:
        path = str(r.get("path") or "")
        if not path:
            continue
        also = sorted(t for t, paths in others.items() if path in paths)
        files.append(
            {
                "path": path,
                "status": r.get("status") or "M",
                "added": r.get("added") or 0,
                "removed": r.get("removed") or 0,
                "also_changed_by": also[:MAX_NAMES],
                "also_more": max(0, len(also) - MAX_NAMES),
                "imported_by": int(counts.get(path, 0)),
            }
        )
    return {"files": files, "imports_partial": partial, "at": at}


def for_guest(out: dict, reach: Iterable[str]) -> dict:
    """``out`` as a guest link may read it: names of sessions outside the
    link's reach are dropped (a guest never learns another session's name),
    and ``also_more`` no longer counts them either."""
    allowed = set(reach or ())
    files = []
    for f in out.get("files") or []:
        f = dict(f)
        f["also_changed_by"] = [
            t for t in f.get("also_changed_by") or [] if t in allowed
        ]
        f["also_more"] = 0
        files.append(f)
    return dict(out, files=files)
