"""Review notes on the Diff tab (``core.review_notes``; docs/web-api.md
"Review notes").

* ``GET /api/review-notes/counts`` → ``{"counts": {title: unsent}}`` — the
  Diff tab's badge on every pane, one read for the whole flock.
* ``GET /api/instances/{title}/review-notes`` → ``{"notes": [Note + status],
  "unsent"}``; ``?unsent=1`` only the unsent ones, ``&text=1`` adds
  ``text`` (the ONE prompt the unsent notes go out as), ``ids`` (the notes
  it carries) and ``left`` (how many did not fit in it). ``status`` is ``current`` / ``outdated`` / ``unknown``:
  whether the quoted code is still on the note's lines, read from the
  worktree (new side) or the diff's base (old side).
* ``POST /api/instances/{title}/review-notes`` ``{file, side, start, end,
  quote, text, image?, base?}`` → ``{"note"}``; 400 with the reason.
* ``PATCH /api/instances/{title}/review-notes/{id}`` ``{text?, image?}`` →
  ``{"note"}`` (a changed note is unsent again); 404 when it is gone.
* ``DELETE /api/instances/{title}/review-notes/{id}`` → ``{"ok"}``.
* ``POST /api/instances/{title}/review-notes/send`` ``{ids?}`` — every
  unsent note (or exactly ``ids``, sent ones included: a re-send) as ONE
  prompt through the agent's prompt queue (``_deliver_to_agent`` with
  ``boot=False``: typed when the agent is idle, queued while it works or
  waits on a dialog, so it arrives between turns; never relaunches a closed
  agent). → ``{"told": "sent"|"queued", "sent": n, "left": m}``, the notes
  stamped sent; 409 ``{"error"}`` when the agent can't take it (nothing is
  stamped).
* ``POST /api/instances/{title}/review-notes/take`` ``{ids}`` → ``{"taken"}``:
  the agent pulled them (MCP ``list_review_notes`` with ``take``); stamped
  sent ``via: "pulled"``.

Routes only translate HTTP into core calls; the store, the anchor check and
the text contract live in ``core.review_notes``.
"""

from __future__ import annotations

import asyncio
import os
import subprocess
from typing import Optional

from fastapi import APIRouter
from fastapi.responses import JSONResponse

from backend.web.core import review_notes as _notes
from backend.web.routes import _server
from backend import gitutil as _gitutil

router = APIRouter()

#: Bigger files are not read for the anchor check (status "unknown").
_MAX_READ = 4 * 1024 * 1024


def _lines(raw: bytes):
    text = raw.decode("utf-8", "replace")
    lines = text.split("\n")
    if lines and lines[-1] == "":
        lines.pop()
    return lines


def _reader(inst, base: str):
    """``reader(side, file)`` for ``core.review_notes.anchor_status`` over
    this session's worktree (new side) and its diff base (old side), or None
    when the session has no worktree to read."""
    srv = _server()
    try:
        if not inst.Started():
            return None
        wtp = inst.GetWorktreePath()
    except Exception:  # noqa: BLE001
        return None
    if not wtp or not os.path.isdir(wtp):
        return None
    root = os.path.realpath(wtp)
    refs = {}

    def base_ref(which: str) -> str:
        if which not in refs:
            refs[which] = (
                "HEAD" if which == "head" else srv._session_fork_point(inst, wtp)
            )
        return refs[which]

    def read(side: str, file: str):
        if side == "new":
            path = os.path.realpath(os.path.join(root, file))
            if not path.startswith(root + os.sep):
                raise ValueError("outside the worktree")
            if not os.path.isfile(path):
                return None
            if os.path.getsize(path) > _MAX_READ:
                raise ValueError("too big to check")
            with open(path, "rb") as fh:
                return _lines(fh.read())
        cp = subprocess.run(
            ["git", "-C", wtp, "--no-pager", "show", base_ref(base) + ":" + file],
            env=_gitutil.safe_env(),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            timeout=30,
        )
        if cp.returncode != 0:
            return None
        if len(cp.stdout) > _MAX_READ:
            raise ValueError("too big to check")
        return _lines(cp.stdout)

    return read


def _with_status(inst, notes):
    """Each note's status, its old side read against the base it was left
    on (All changes = the fork point, Uncommitted = HEAD)."""
    out = []
    for which in _notes.BASES:
        group = [n for n in notes if n["base"] == which]
        if group:
            reader = _reader(inst, which)
            out.extend(_notes.with_status(group, reader))
    order = {n["id"]: i for i, n in enumerate(notes)}
    return sorted(out, key=lambda n: order[n["id"]])


def _bad(err: Exception, status: int = 400) -> JSONResponse:
    return JSONResponse({"error": str(err)}, status_code=status)


@router.get("/api/review-notes/counts")
def review_note_counts() -> JSONResponse:
    live = set(_server().ENGINE.instances)
    return JSONResponse(
        {"counts": {t: n for t, n in _notes.counts().items() if t in live}}
    )


@router.get("/api/instances/{title}/review-notes")
async def review_notes_list(title: str, unsent: int = 0, text: int = 0) -> JSONResponse:
    inst, err = _server()._inst_or_404(title)
    if err is not None:
        return err
    notes = _notes.list_notes(title)
    if unsent:
        notes = [n for n in notes if not n["sent"]]
    notes = await asyncio.to_thread(_with_status, inst, notes)
    out = {"notes": notes, "unsent": sum(1 for n in notes if not n["sent"])}
    if text:
        batch, prompt, left = _notes.plan_batch([n for n in notes if not n["sent"]])
        out.update(text=prompt, ids=[n["id"] for n in batch], left=left)
    return JSONResponse(out)


@router.post("/api/instances/{title}/review-notes")
def review_notes_add(title: str, payload: Optional[dict] = None) -> JSONResponse:
    _inst, err = _server()._inst_or_404(title)
    if err is not None:
        return err
    try:
        note = _notes.add_note(title, payload if isinstance(payload, dict) else None)
    except _notes.NotesError as e:
        return _bad(e)
    return JSONResponse({"note": note})


@router.patch("/api/instances/{title}/review-notes/{note_id}")
def review_notes_update(
    title: str, note_id: str, payload: Optional[dict] = None
) -> JSONResponse:
    try:
        note = _notes.update_note(
            title, note_id, payload if isinstance(payload, dict) else None
        )
    except _notes.NotesError as e:
        return _bad(e)
    if note is None:
        return _bad(ValueError("no such note"), 404)
    return JSONResponse({"note": note})


@router.delete("/api/instances/{title}/review-notes/{note_id}")
def review_notes_delete(title: str, note_id: str) -> JSONResponse:
    if not _notes.delete_note(title, note_id):
        return _bad(ValueError("no such note"), 404)
    return JSONResponse({"ok": True})


def _ids(payload) -> Optional[list]:
    ids = (payload or {}).get("ids") if isinstance(payload, dict) else None
    if ids is None:
        return None
    if not isinstance(ids, list):
        raise _notes.NotesError("ids is a list of note ids")
    return [str(i) for i in ids]


@router.post("/api/instances/{title}/review-notes/send")
async def review_notes_send(title: str, payload: Optional[dict] = None) -> JSONResponse:
    srv = _server()
    inst, err = srv._inst_or_404(title)
    if err is not None:
        return err
    try:
        ids = _ids(payload)
    except _notes.NotesError as e:
        return _bad(e)
    notes = _notes.list_notes(title)
    if ids is None:
        chosen = [n for n in notes if not n["sent"]]
    else:
        want = set(ids)
        chosen = [n for n in notes if n["id"] in want]
    if not chosen:
        return _bad(ValueError("no notes to send"))
    chosen = await asyncio.to_thread(_with_status, inst, chosen)
    batch, text, left = _notes.plan_batch(chosen)
    told, reason = await asyncio.to_thread(
        srv._deliver_to_agent, inst, title, text, boot=False
    )
    if not told:
        return JSONResponse(
            {"error": reason or "the agent couldn't take the notes"}, status_code=409
        )
    _notes.mark_sent(title, [n["id"] for n in batch], via="send")
    return JSONResponse({"told": told, "sent": len(batch), "left": left})


@router.post("/api/instances/{title}/review-notes/take")
def review_notes_take(title: str, payload: Optional[dict] = None) -> JSONResponse:
    _inst, err = _server()._inst_or_404(title)
    if err is not None:
        return err
    try:
        ids = _ids(payload)
    except _notes.NotesError as e:
        return _bad(e)
    if not ids:
        return _bad(ValueError("ids is required"))
    unsent = {n["id"] for n in _notes.list_notes(title) if not n["sent"]}
    taken = _notes.mark_sent(title, [i for i in ids if i in unsent], via="pulled")
    return JSONResponse({"taken": [n["id"] for n in taken]})
