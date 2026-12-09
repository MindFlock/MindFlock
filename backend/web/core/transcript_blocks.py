"""A session's conversation as typed blocks, read from the CLI's own transcript.

``/history?pane=agent`` (``session_stats._agent_transcript_text``) flattens
the transcript to "## User / ## Claude" text and drops every tool call, edit
and checklist. This module keeps them: each JSONL record of a Claude Code
transcript (``<config>/projects/<cwd-slug>/<id>.jsonl``) or a Codex rollout
(``sessions/YYYY/MM/DD/rollout-…-<id>.jsonl``) becomes zero or more blocks::

    {"kind": "user",        "offset", "ts", "text", ["queued"], ["truncated"]}
    {"kind": "assistant",   "offset", "ts", "text", ["truncated"]}
    {"kind": "tool_call",   "offset", "ts", "id", "tool", "summary"}
    {"kind": "tool_result", "offset", "ts", "id", "is_error", "summary",
                            "chars", ["hunks", "path"]}
    {"kind": "edit",        "offset", "ts", "id", "tool", "path", "hunks",
                            ["created"]}
    {"kind": "todo",        "offset", "ts", "id", "items": [{"text", "status"}]}
    {"kind": "image",       "offset", "ts", "media_type", "bytes"}

``offset`` is the byte offset of the record's line, so a reader can fetch
only what is new (:func:`read_blocks` with ``after=<next offset>``). The
terminal stays the source of truth: this only reads the file the CLI writes.

The decoders are shared: session search (:mod:`session_search`) indexes the
``user`` / ``assistant`` blocks, and the hand-off builder
(:mod:`session_handoff`) reads every kind. Following the block model of
Orca's ``src/shared/native-chat/native-chat-types.ts`` and its Claude/Codex
line decoders (MIT, Copyright (c) 2026 Lovecast Inc.) as an idea; this is a
Python reimplementation over MindFlock's own transcript locators.
"""

from __future__ import annotations

import datetime as _datetime
import difflib
import json
import os
from typing import Any, Dict, Iterator, List, Optional, Tuple

#: A text block longer than this is cut, with ``"truncated": true``.
MAX_TEXT_CHARS = 20_000
#: Characters of a tool call's input / a tool result kept as its summary.
SUMMARY_CHARS = 300
#: Diff lines kept per edit block (the rest is counted in ``more_lines``).
MAX_HUNK_LINES = 400
#: Default bytes one :func:`read_blocks` call reads past ``after``.
DEFAULT_MAX_BYTES = 2 * 1024 * 1024
#: A single JSONL record longer than this is skipped, not parsed (a huge tool
#: output); its bytes still advance the offset.
MAX_LINE_BYTES = 16 * 1024 * 1024

PROVIDERS = ("claude", "codex")


# --------------------------------------------------------------------------- #
# Where a session's transcript lives
# --------------------------------------------------------------------------- #
def provider_kind(program: str) -> str:
    """``"claude"`` / ``"codex"`` for a session's ``Program`` (or a provider
    name), else ``""`` — the providers this module can decode."""
    try:
        from backend import providers

        name = providers.resolve(program or "").name
    except Exception:  # noqa: BLE001 — an unknown program decodes nothing
        return ""
    return name if name in PROVIDERS else ""


def conversation_path(kind: str, workdir: str, thread_id: str) -> Optional[str]:
    """The transcript file of conversation ``thread_id`` for ``kind``, or None.

    Claude names the file after the id inside the cwd's project dir (any
    config root); Codex names its rollout after it under ``sessions/``. Both
    lookups are the providers' own (``claude._claude_project_dirs``,
    ``codex._rollout_for``)."""
    if not thread_id:
        return None
    try:
        if kind == "claude":
            from backend.providers.claude import _claude_project_dirs

            for proj in _claude_project_dirs(workdir):
                p = os.path.join(proj, thread_id + ".jsonl")
                if os.path.isfile(p):
                    return p
            return None
        if kind == "codex":
            from backend.providers.codex import _rollout_for

            return _rollout_for(thread_id)
    except Exception:  # noqa: BLE001 — no locator, no file
        return None
    return None


def session_transcript(program: str, workdir: str, tmux_name: str) -> Optional[str]:
    """THIS window's current transcript path (its thread marker's
    conversation), or None. Never the directory's newest file: a sibling
    window on the same folder writes there too."""
    kind = provider_kind(program)
    if not kind or not tmux_name:
        return None
    try:
        from backend.providers import thread_markers

        tid = thread_markers.read(tmux_name)
    except Exception:  # noqa: BLE001
        tid = ""
    return conversation_path(kind, workdir, tid) if tid else None


def window_transcripts(program: str, workdir: str, tmux_name: str) -> List[str]:
    """Every transcript this window has had (its thread history), newest
    modified first. Works for a CLOSED session too: the history markers
    outlive the window."""
    kind = provider_kind(program)
    if not kind or not tmux_name:
        return []
    try:
        from backend.providers import thread_markers

        tids = thread_markers.history(tmux_name)
    except Exception:  # noqa: BLE001
        return []
    found = []
    for tid in tids:
        p = conversation_path(kind, workdir, tid)
        if p:
            try:
                found.append((os.stat(p).st_mtime, p))
            except OSError:
                continue
    return [p for _, p in sorted(found, reverse=True)]


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def parse_ts(value: Any) -> Optional[float]:
    """An ISO-8601 timestamp (``…Z`` included) as epoch seconds, or None."""
    if not isinstance(value, str) or not value:
        return None
    try:
        return _datetime.datetime.fromisoformat(
            value.replace("Z", "+00:00")
        ).timestamp()
    except ValueError:
        return None


def _cap(text: str, limit: int = MAX_TEXT_CHARS) -> Tuple[str, bool]:
    if len(text) <= limit:
        return text, False
    return text[:limit], True


def _text_block(kind: str, text: str, offset: int, ts) -> dict:
    body, cut = _cap(text)
    blk = {"kind": kind, "offset": offset, "ts": ts, "text": body}
    if cut:
        blk["truncated"] = True
    return blk


def _one_line(text: Any, limit: int = SUMMARY_CHARS) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _unwrap(text: str) -> str:
    try:
        from backend.providers.claude import unwrap_pasted

        out = unwrap_pasted(text)
        return out if isinstance(out, str) else text
    except Exception:  # noqa: BLE001
        return text


def _diff_hunks(old: str, new: str, path: str = "") -> Tuple[List[dict], int]:
    """``old`` → ``new`` as unified-diff hunks ``[{old_start, old_lines,
    new_start, new_lines, lines}]`` (``lines`` prefixed ``" "``/``-``/``+``).
    Line numbers are relative to the snippets, not the file: an edit tool's
    input holds the changed text only. Returns (hunks, lines dropped)."""
    hunks: List[dict] = []
    kept = 0
    dropped = 0
    a = (old or "").splitlines()
    b = (new or "").splitlines()
    for group in difflib.SequenceMatcher(None, a, b).get_grouped_opcodes(2):
        i1, i2, j1, j2 = group[0][1], group[-1][2], group[0][3], group[-1][4]
        lines: List[str] = []
        for tag, a1, a2, b1, b2 in group:
            if tag == "equal":
                lines.extend(" " + x for x in a[a1:a2])
                continue
            if tag in ("replace", "delete"):
                lines.extend("-" + x for x in a[a1:a2])
            if tag in ("replace", "insert"):
                lines.extend("+" + x for x in b[b1:b2])
        room = MAX_HUNK_LINES - kept
        if room <= 0:
            dropped += len(lines)
            continue
        if len(lines) > room:
            dropped += len(lines) - room
            lines = lines[:room]
        kept += len(lines)
        hunks.append(
            {
                "old_start": i1 + 1,
                "old_lines": i2 - i1,
                "new_start": j1 + 1,
                "new_lines": j2 - j1,
                "lines": lines,
            }
        )
    return hunks, dropped


def _structured_patch(patch: Any) -> List[dict]:
    """Claude's ``toolUseResult.structuredPatch`` (real file line numbers)
    in this module's hunk shape; [] when absent or malformed."""
    out: List[dict] = []
    if not isinstance(patch, list):
        return out
    kept = 0
    for h in patch:
        if not isinstance(h, dict):
            continue
        lines = [str(x) for x in (h.get("lines") or []) if isinstance(x, str)]
        lines = lines[: max(0, MAX_HUNK_LINES - kept)]
        kept += len(lines)
        out.append(
            {
                "old_start": int(h.get("oldStart") or 0),
                "old_lines": int(h.get("oldLines") or 0),
                "new_start": int(h.get("newStart") or 0),
                "new_lines": int(h.get("newLines") or 0),
                "lines": lines,
            }
        )
    return out


def _tool_summary(name: str, args: Any) -> str:
    """One human line for a tool call: the command, the file, the pattern."""
    if not isinstance(args, dict):
        return _one_line(args)
    for key in (
        "command",
        "cmd",
        "file_path",
        "path",
        "notebook_path",
        "pattern",
        "url",
        "query",
        "description",
        "prompt",
    ):
        val = args.get(key)
        if isinstance(val, list):
            val = " ".join(str(x) for x in val)
        if isinstance(val, str) and val.strip():
            return _one_line(val)
    try:
        return _one_line(json.dumps(args, ensure_ascii=False))
    except (TypeError, ValueError):
        return ""


def _result_text(content: Any) -> str:
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = []
        for c in content:
            if isinstance(c, dict) and c.get("type") == "text":
                parts.append(str(c.get("text") or ""))
        return "\n".join(parts)
    return ""


def _is_plumbing(text: str) -> bool:
    """Slash-command echoes, caveat banners and interruption stubs the CLI
    files as user turns: not something a person said."""
    head = text.lstrip()
    return head.startswith("<") or head.startswith("[Request interrupted")


# --------------------------------------------------------------------------- #
# Claude Code records
# --------------------------------------------------------------------------- #
_EDIT_TOOLS = ("Edit", "MultiEdit", "Write", "NotebookEdit")


def _claude_tool_use(blk: dict, offset: int, ts) -> dict:
    name = str(blk.get("name") or "")
    args = blk.get("input") if isinstance(blk.get("input"), dict) else {}
    tid = str(blk.get("id") or "")
    if name == "TodoWrite":
        items = []
        for t in args.get("todos") or []:
            if isinstance(t, dict):
                items.append(
                    {
                        "text": _one_line(t.get("content"), 500),
                        "status": str(t.get("status") or "pending"),
                    }
                )
        return {"kind": "todo", "offset": offset, "ts": ts, "id": tid, "items": items}
    if name in _EDIT_TOOLS:
        path = str(args.get("file_path") or args.get("notebook_path") or "")
        if name == "Write":
            hunks, more = _diff_hunks("", str(args.get("content") or ""))
            out = {"created": True}
        elif name == "MultiEdit":
            hunks, more = [], 0
            for e in args.get("edits") or []:
                if isinstance(e, dict):
                    h, m = _diff_hunks(
                        str(e.get("old_string") or ""), str(e.get("new_string") or "")
                    )
                    hunks.extend(h)
                    more += m
            out = {}
        elif name == "NotebookEdit":
            hunks, more = _diff_hunks("", str(args.get("new_source") or ""))
            out = {}
        else:
            hunks, more = _diff_hunks(
                str(args.get("old_string") or ""), str(args.get("new_string") or "")
            )
            out = {}
        blk_out = {
            "kind": "edit",
            "offset": offset,
            "ts": ts,
            "id": tid,
            "tool": name,
            "path": path,
            "hunks": hunks,
            **out,
        }
        if more:
            blk_out["more_lines"] = more
        return blk_out
    return {
        "kind": "tool_call",
        "offset": offset,
        "ts": ts,
        "id": tid,
        "tool": name,
        "summary": _tool_summary(name, args),
    }


def claude_blocks(obj: Any, offset: int = 0, text_only: bool = False) -> List[dict]:
    """The blocks of one parsed Claude Code transcript record.

    ``text_only`` keeps just the ``user`` / ``assistant`` text (the search
    indexer's view: tool output is never indexed). Mirrors the text
    endpoint's filters: meta records, slash-command plumbing and tool-result
    records are not turns a person or the agent wrote."""
    if not isinstance(obj, dict):
        return []
    ts = parse_ts(obj.get("timestamp"))
    typ = obj.get("type")
    if typ == "queue-operation":
        # A prompt typed while a turn ran; "remove" is the same text coming
        # back off the queue.
        if obj.get("operation") != "enqueue":
            return []
        content = obj.get("content")
        if isinstance(content, str) and content.strip():
            blk = _text_block("user", _unwrap(content), offset, ts)
            blk["queued"] = True
            return [blk]
        return []
    if typ not in ("user", "assistant") or obj.get("isMeta"):
        return []
    msg = obj.get("message") if isinstance(obj.get("message"), dict) else {}
    content = msg.get("content")
    out: List[dict] = []
    tool_result = obj.get("toolUseResult")
    if typ == "user":
        if isinstance(content, str):
            text = _unwrap(content)
            if text.strip() and not _is_plumbing(text) and tool_result is None:
                out.append(_text_block("user", text, offset, ts))
            return out
        if not isinstance(content, list):
            return out
        for blk in content:
            if not isinstance(blk, dict):
                continue
            kind = blk.get("type")
            if kind == "text":
                if tool_result is not None:
                    continue  # tool output the transcript files as "user"
                text = _unwrap(str(blk.get("text") or ""))
                if text.strip() and not _is_plumbing(text):
                    out.append(_text_block("user", text, offset, ts))
            elif text_only:
                continue
            elif kind == "image":
                src = blk.get("source") if isinstance(blk.get("source"), dict) else {}
                data = src.get("data") if isinstance(src.get("data"), str) else ""
                out.append(
                    {
                        "kind": "image",
                        "offset": offset,
                        "ts": ts,
                        "media_type": str(src.get("media_type") or ""),
                        "bytes": len(data) * 3 // 4,
                    }
                )
            elif kind == "tool_result":
                text = _result_text(blk.get("content"))
                res = {
                    "kind": "tool_result",
                    "offset": offset,
                    "ts": ts,
                    "id": str(blk.get("tool_use_id") or ""),
                    "is_error": bool(blk.get("is_error")),
                    "summary": _one_line(text),
                    "chars": len(text),
                }
                if isinstance(tool_result, dict):
                    hunks = _structured_patch(tool_result.get("structuredPatch"))
                    if hunks:
                        res["hunks"] = hunks
                        res["path"] = str(tool_result.get("filePath") or "")
                out.append(res)
        return out
    # assistant
    if isinstance(content, str):
        if content.strip():
            out.append(_text_block("assistant", content, offset, ts))
        return out
    if not isinstance(content, list):
        return out
    for blk in content:
        if not isinstance(blk, dict):
            continue
        kind = blk.get("type")
        if kind == "text":
            text = str(blk.get("text") or "")
            if text.strip():
                out.append(_text_block("assistant", text, offset, ts))
        elif kind == "tool_use" and not text_only:
            out.append(_claude_tool_use(blk, offset, ts))
    return out


# --------------------------------------------------------------------------- #
# Codex rollout records
# --------------------------------------------------------------------------- #
def _codex_user_noise(text: str) -> bool:
    """The context Codex injects as user messages (environment, AGENTS.md,
    instructions) — not something the person typed."""
    head = text.lstrip()
    return head.startswith("<") or head.startswith("# AGENTS.md instructions")


def _apply_patch_edits(patch: str, offset: int, ts, call_id: str) -> List[dict]:
    """Codex ``apply_patch`` text → one ``edit`` block per file. Hunk
    line numbers are unknown in this format (``old_start`` 0)."""
    out: List[dict] = []
    cur: Optional[dict] = None
    hunk: Optional[dict] = None
    kept = 0
    for raw in (patch or "").splitlines():
        for prefix, created in (
            ("*** Update File: ", False),
            ("*** Add File: ", True),
            ("*** Delete File: ", False),
        ):
            if raw.startswith(prefix):
                cur = {
                    "kind": "edit",
                    "offset": offset,
                    "ts": ts,
                    "id": call_id,
                    "tool": "apply_patch",
                    "path": raw[len(prefix) :].strip(),
                    "hunks": [],
                }
                if created:
                    cur["created"] = True
                if prefix.startswith("*** Delete"):
                    cur["deleted"] = True
                out.append(cur)
                hunk = None
                break
        else:
            if cur is None or raw.startswith("*** "):
                continue
            if raw.startswith("@@") or hunk is None:
                hunk = {
                    "old_start": 0,
                    "old_lines": 0,
                    "new_start": 0,
                    "new_lines": 0,
                    "lines": [],
                }
                cur["hunks"].append(hunk)
                if raw.startswith("@@"):
                    continue
            if raw[:1] in ("+", "-", " ") and kept < MAX_HUNK_LINES:
                hunk["lines"].append(raw)
                kept += 1
                if raw[0] in ("-", " "):
                    hunk["old_lines"] += 1
                if raw[0] in ("+", " "):
                    hunk["new_lines"] += 1
    return out


def codex_blocks(obj: Any, offset: int = 0, text_only: bool = False) -> List[dict]:
    """The blocks of one parsed Codex rollout record (``response_item``
    payloads; ``event_msg`` echoes are skipped so nothing doubles)."""
    if not isinstance(obj, dict) or obj.get("type") != "response_item":
        return []
    p = obj.get("payload")
    if not isinstance(p, dict):
        return []
    ts = parse_ts(obj.get("timestamp"))
    typ = p.get("type")
    if typ == "message":
        role = p.get("role")
        if role not in ("user", "assistant"):
            return []
        parts = [
            str(c.get("text") or "")
            for c in p.get("content") or ()
            if isinstance(c, dict)
            and c.get("type") in ("input_text", "output_text", "text")
        ]
        text = "\n".join(x for x in parts if x)
        if not text.strip() or (role == "user" and _codex_user_noise(text)):
            return []
        return [_text_block(role, text, offset, ts)]
    if text_only:
        return []
    call_id = str(p.get("call_id") or p.get("id") or "")
    if typ in ("function_call", "custom_tool_call", "local_shell_call"):
        name = str(p.get("name") or ("shell" if typ == "local_shell_call" else ""))
        raw = p.get("arguments") if typ == "function_call" else p.get("input")
        if typ == "local_shell_call":
            raw = p.get("action")
        args: Any = raw
        if isinstance(raw, str):
            try:
                args = json.loads(raw)
            except ValueError:
                args = raw
        if name == "apply_patch":
            patch = args.get("input") if isinstance(args, dict) else args
            edits = _apply_patch_edits(str(patch or ""), offset, ts, call_id)
            if edits:
                return edits
        if name == "update_plan" and isinstance(args, dict):
            items = [
                {
                    "text": _one_line(s.get("step"), 500),
                    "status": str(s.get("status") or "pending"),
                }
                for s in args.get("plan") or []
                if isinstance(s, dict)
            ]
            return [
                {
                    "kind": "todo",
                    "offset": offset,
                    "ts": ts,
                    "id": call_id,
                    "items": items,
                }
            ]
        return [
            {
                "kind": "tool_call",
                "offset": offset,
                "ts": ts,
                "id": call_id,
                "tool": name,
                "summary": _tool_summary(name, args),
            }
        ]
    if typ in ("function_call_output", "custom_tool_call_output"):
        out = p.get("output")
        text = ""
        if isinstance(out, str):
            text = out
            try:
                doc = json.loads(out)
                if isinstance(doc, dict) and isinstance(doc.get("output"), str):
                    text = doc["output"]
            except ValueError:
                pass
        elif isinstance(out, dict):
            text = str(out.get("content") or out.get("output") or "")
        return [
            {
                "kind": "tool_result",
                "offset": offset,
                "ts": ts,
                "id": call_id,
                "is_error": False,
                "summary": _one_line(text),
                "chars": len(text),
            }
        ]
    return []


DECODERS = {"claude": claude_blocks, "codex": codex_blocks}


# --------------------------------------------------------------------------- #
# Reading a file incrementally
# --------------------------------------------------------------------------- #
def iter_records(
    path: str, start: int = 0, max_bytes: int = DEFAULT_MAX_BYTES, skip=None
) -> Iterator[Tuple[int, Any, int]]:
    """``(line_offset, parsed_record_or_None, next_offset)`` for each COMPLETE
    line from ``start``, reading about ``max_bytes`` (always at least one
    whole line). A trailing line without its newline is still being written:
    it is left for the next read. ``skip(line_bytes)`` → True drops a line
    unparsed (the indexer's cheap pre-filter). Raises OSError."""
    with open(path, "rb") as f:
        f.seek(start)
        pos = start
        budget = max(1, int(max_bytes))
        while True:
            line = f.readline(MAX_LINE_BYTES + 1)
            if not line:
                return
            if not line.endswith(b"\n"):
                if len(line) <= MAX_LINE_BYTES:
                    return  # partial last line: not written yet
                # An oversized record: skip to its end without parsing it.
                nxt = pos + len(line)
                while True:
                    chunk = f.readline(1024 * 1024)
                    nxt += len(chunk)
                    if not chunk or chunk.endswith(b"\n"):
                        break
                if not chunk:
                    return
                yield pos, None, nxt
                budget -= nxt - pos
                pos = nxt
                if budget <= 0:
                    return
                continue
            nxt = pos + len(line)
            obj = None
            if not (skip and skip(line)):
                try:
                    obj = json.loads(line)
                except ValueError:
                    obj = None
            yield pos, obj, nxt
            budget -= len(line)
            pos = nxt
            if budget <= 0:
                return


def _line_start(path: str, offset: int) -> int:
    """``offset`` when it begins a line, else the start of the next line
    (a client that sent an offset into the middle of a record)."""
    if offset <= 0:
        return 0
    with open(path, "rb") as f:
        f.seek(offset - 1)
        if f.read(1) == b"\n":
            return offset
        rest = f.readline()
        return offset + len(rest) - 1 if rest.endswith(b"\n") else offset


def read_blocks(
    path: str,
    kind: str,
    after: int = 0,
    max_bytes: int = DEFAULT_MAX_BYTES,
) -> Dict[str, Any]:
    """Blocks of the transcript at ``path`` from byte ``after`` on.

    Returns ``{"blocks", "offset", "size", "more", "reset"}``: ``offset`` is
    where the next call starts (pass it back as ``after``), ``more`` says
    there is unread data past it, ``reset`` that ``after`` was past the end
    (the file was replaced) so reading restarted at 0. Raises OSError."""
    decode = DECODERS.get(kind)
    if decode is None:
        raise ValueError("no block decoder for %r" % kind)
    size = os.path.getsize(path)
    reset = False
    after = max(0, int(after or 0))
    if after > size:
        after, reset = 0, True
    after = _line_start(path, after)
    blocks: List[dict] = []
    nxt = after
    for off, obj, end in iter_records(path, after, max_bytes):
        nxt = end
        if obj is not None:
            blocks.extend(decode(obj, off))
    return {
        "blocks": blocks,
        "offset": nxt,
        "size": size,
        "more": nxt < size and _has_complete_line(path, nxt, size),
        "reset": reset,
    }


def _has_complete_line(path: str, offset: int, size: int) -> bool:
    """Whether a newline-terminated line starts at ``offset``."""
    if offset >= size:
        return False
    try:
        with open(path, "rb") as f:
            f.seek(offset)
            while True:
                chunk = f.read(64 * 1024)
                if not chunk:
                    return False
                if b"\n" in chunk:
                    return True
    except OSError:
        return False


def all_blocks(path: str, kind: str, max_bytes: int = 64 * 1024 * 1024) -> List[dict]:
    """Every block of a transcript (bounded by ``max_bytes`` read); [] on
    any read error. For the hand-off builder."""
    decode = DECODERS.get(kind)
    if decode is None:
        return []
    out: List[dict] = []
    try:
        for off, obj, _end in iter_records(path, 0, max_bytes):
            if obj is not None:
                out.extend(decode(obj, off))
    except OSError:
        return []
    return out
