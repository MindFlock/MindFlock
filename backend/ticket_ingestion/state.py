"""State persistence for the pipeline (state.json)."""

import json
import logging
import os
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from backend.fsutil import atomic_write_json
from backend.ticket_ingestion.models import (
    ProcessedIssue,
    ProcessedPR,
    ProcessingRecord,
)

_logger = logging.getLogger(__name__)
_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_STATE_FILENAME = "state.json"


def _state_path(state_dir: Path | str) -> Path:
    from backend.config.home_guard import guard_ledger_dir

    # Under pytest, refuse the real pipeline ledger (the app checkout's
    # state.json) — a test must point its _REPO_ROOT at a tmp dir.
    guard_ledger_dir(state_dir)
    return Path(state_dir) / _STATE_FILENAME


def _read_state(state_dir: Path | str) -> dict:
    path = _state_path(state_dir)
    if not path.exists():
        return {}
    try:
        text = path.read_text()
        if not text.strip():
            return {}
        data = json.loads(text)
    except json.JSONDecodeError as e:
        # A corrupt ledger means every past ticket/PR would re-ingest. Move
        # the bytes aside for recovery instead of silently starting over.
        backup = path.with_name(
            "{}.corrupt-{}".format(path.name, time.strftime("%Y%m%d-%H%M%S"))
        )
        try:
            os.replace(path, backup)
            _logger.error(
                "State file %s is corrupt (%s); preserved at %s — "
                "processed-story/PR history is lost until restored",
                path,
                e,
                backup,
            )
        except OSError:
            _logger.error(
                "State file %s is corrupt (%s) and could not be backed up", path, e
            )
        return {}
    except OSError as e:
        _logger.warning("Failed to read state file %s: %s", path, e)
        return {}
    if not isinstance(data, dict):
        return {}
    return data


def _write_state(state_dir: Path | str, data: dict) -> None:
    # Atomic replace: a crash mid-write must not truncate the ledger (the
    # singleton flock in __main__ already serializes writers cross-process).
    # fsync before replace so a power loss can't promote a truncated tmp file.
    atomic_write_json(_state_path(state_dir), data, newline=False, ensure_ascii=True)


def load_last_run_timestamp(state_dir: Path | str, key: str) -> datetime:
    """Last successful scan time for the ticketing source keyed by ``key``."""
    data = _read_state(state_dir)
    per = data.get("last_run_timestamps")
    raw = per.get(key) if isinstance(per, dict) else None
    if not isinstance(raw, str):
        return _EPOCH
    try:
        ts = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        _logger.warning("Invalid timestamp in state file: %r", raw)
        return _EPOCH
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts


def save_last_run_timestamp(state_dir: Path | str, ts: datetime, key: str) -> None:
    data = _read_state(state_dir)
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    per = data.get("last_run_timestamps")
    if not isinstance(per, dict):
        per = {}
    per[key] = ts.isoformat()
    data["last_run_timestamps"] = per
    if not isinstance(data.get("processed_stories"), list):
        data["processed_stories"] = []
    _write_state(state_dir, data)


def load_processed_story_ids(state_dir: Path | str) -> set:
    """Return the set of provider-scoped ticket slugs (e.g. ``"sc-123"``,
    ``"jira-PROJ-1"``) already processed.

    Entries are included regardless of ``status`` — in particular an
    ``in_flight`` entry (recorded the moment a session starts, see
    :func:`update_processed_story`) blocks re-ingestion while the session is
    still running, closing the scan-during-long-session duplicate window."""
    data = _read_state(state_dir)
    stories = data.get("processed_stories")
    if not isinstance(stories, list):
        return set()
    ids: set = set()
    for entry in stories:
        if not isinstance(entry, dict):
            continue
        sid = entry.get("story_id")
        if isinstance(sid, str) and sid:
            ids.add(sid)
    return ids


def load_processed_story_statuses(state_dir: Path | str) -> dict:
    """Slug -> latest ledger status (``completed`` / ``in_flight`` / ``skipped``
    / ``failed``) for every processed story.

    The status-annotated companion to :func:`load_processed_story_ids` — used
    by the web UI's force-start panel to say *why* a ticket won't auto-ingest,
    not just that it won't. The last entry for a slug wins (matching
    :func:`update_processed_story`, which updates the most recent one)."""
    data = _read_state(state_dir)
    stories = data.get("processed_stories")
    if not isinstance(stories, list):
        return {}
    out: dict = {}
    for entry in stories:
        if not isinstance(entry, dict):
            continue
        sid = entry.get("story_id")
        if isinstance(sid, str) and sid:
            out[sid] = str(entry.get("status") or "")
    return out


def load_processed_story_failures(state_dir: Path | str) -> dict:
    """Slug -> the ``failure_reason`` on its latest ``failed`` ledger entry.

    The companion to :func:`load_processed_story_statuses`, which returns only
    the status. The reason is the one string that says what to DO about a
    failure — "branch '…' is already checked out at <path>", say — and it sat
    unread in state.json while the UI offered a generic "delete the ledger entry
    to retry" remedy that clears the *record* of the failure and not its cause.
    Same last-entry-wins rule as the status loader.
    """
    data = _read_state(state_dir)
    stories = data.get("processed_stories")
    if not isinstance(stories, list):
        return {}
    out: dict = {}
    for entry in stories:
        if not isinstance(entry, dict):
            continue
        sid = entry.get("story_id")
        if not (isinstance(sid, str) and sid):
            continue
        if entry.get("status") == "failed":
            out[sid] = str(entry.get("failure_reason") or "")
        else:
            # A later success supersedes an earlier failure's reason.
            out.pop(sid, None)
    return out


def record_processed_story(state_dir: Path | str, record: ProcessingRecord) -> None:
    data = _read_state(state_dir)
    stories = data.get("processed_stories")
    if not isinstance(stories, list):
        stories = []

    entry: dict = {
        "story_id": record.story_id,
        "branch": record.branch,
        "status": record.status,
        "processed_at": record.processed_at.isoformat(),
    }
    if record.failure_reason is not None:
        entry["failure_reason"] = record.failure_reason
    if record.reserved_by:
        entry["reserved_by"] = record.reserved_by
    if record.auto:
        entry["auto"] = True

    stories.append(entry)
    data["processed_stories"] = stories
    _write_state(state_dir, data)


def latest_story_entry(state_dir: Path | str, story_id: int | str) -> Optional[dict]:
    """The most recent ``processed_stories`` entry for ``story_id`` (a copy),
    or None."""
    data = _read_state(state_dir)
    stories = data.get("processed_stories")
    if not isinstance(stories, list):
        return None
    for entry in reversed(stories):
        if isinstance(entry, dict) and entry.get("story_id") == story_id:
            return dict(entry)
    return None


def in_flight_stories(state_dir: Path | str) -> dict:
    """``{story_id: entry}`` for every story whose LATEST ledger entry is
    ``in_flight`` (a started session or a team run's reservation) — what this
    machine currently holds, as other devices see it
    (:mod:`backend.web.core.fleet_claims`)."""
    data = _read_state(state_dir)
    stories = data.get("processed_stories")
    if not isinstance(stories, list):
        return {}
    latest: dict = {}
    for entry in stories:
        if isinstance(entry, dict) and isinstance(entry.get("story_id"), str):
            latest[entry["story_id"]] = entry
    return {sid: dict(e) for sid, e in latest.items() if e.get("status") == "in_flight"}


def claim_reservation(state_dir: Path | str, story_id: int | str) -> bool:
    """Turn a reservation (the latest entry ``in_flight`` with a
    ``reserved_by``) into a started marker IN PLACE — the session exists now —
    instead of stacking a second ``in_flight`` entry on it. Returns whether
    there was one."""
    data = _read_state(state_dir)
    stories = data.get("processed_stories")
    if not isinstance(stories, list):
        return False
    for entry in reversed(stories):
        if isinstance(entry, dict) and entry.get("story_id") == story_id:
            if entry.get("status") != "in_flight" or not entry.get("reserved_by"):
                return False
            entry.pop("reserved_by", None)
            entry["processed_at"] = datetime.now(timezone.utc).isoformat()
            _write_state(state_dir, data)
            return True
    return False


def update_processed_story(
    state_dir: Path | str,
    story_id: int | str,
    *,
    status: str,
    branch: str | None = None,
    failure_reason: str | None = None,
    processed_at: datetime | None = None,
) -> bool:
    """Update the most recent ``processed_stories`` entry for ``story_id``.

    Second half of the in-flight idempotency handshake: the orchestrator
    appends an ``in_flight`` record via :func:`record_processed_story` the
    moment work on a story starts (which immediately blocks re-ingestion by
    :func:`load_processed_story_ids`), then calls this to flip that same entry
    to ``completed`` / ``skipped`` / ``failed`` when the session ends.
    ``branch`` and ``failure_reason`` are only written when provided;
    ``processed_at`` defaults to now.

    Returns ``True`` when an existing entry was updated in place. When no
    entry exists (e.g. a hand-edited ledger) a full record is appended instead
    and ``False`` is returned, so a terminal status is never lost.

    Crash behavior: if the pipeline dies mid-session the entry stays
    ``in_flight`` and keeps blocking re-ingestion until the startup reaper
    (:func:`reap_stale_in_flight`) flips it to ``failed`` — after which the
    manual unblock is the same as ever: delete the entry from state.json's
    ``processed_stories`` list (mirrors the documented ``processed_prs``
    unblock in :func:`load_processed_prs`).
    """
    if processed_at is None:
        processed_at = datetime.now(timezone.utc)
    data = _read_state(state_dir)
    stories = data.get("processed_stories")
    if not isinstance(stories, list):
        stories = []

    for entry in reversed(stories):
        if isinstance(entry, dict) and entry.get("story_id") == story_id:
            entry["status"] = status
            entry["processed_at"] = processed_at.isoformat()
            if branch is not None:
                entry["branch"] = branch
            if failure_reason is not None:
                entry["failure_reason"] = failure_reason
            data["processed_stories"] = stories
            _write_state(state_dir, data)
            return True

    # No prior record (manual edit): append a full one instead.
    entry = {
        "story_id": story_id,
        "branch": branch if branch is not None else str(story_id),
        "status": status,
        "processed_at": processed_at.isoformat(),
    }
    if failure_reason is not None:
        entry["failure_reason"] = failure_reason
    stories.append(entry)
    data["processed_stories"] = stories
    _write_state(state_dir, data)
    return False


def remove_in_flight_story(
    state_dir: Path | str, story_id: int | str, reserved_by: str | None = None
) -> bool:
    """Drop ``story_id``'s LATEST ledger entry while it is an ``in_flight``
    reservation — and only that one entry.

    The undo of a reservation that never launched: a team run records a ticket
    ``in_flight`` the moment it queues it (so ingestion never also spawns it),
    and cancelling the run before the ticket started has to hand it back.
    Every EARLIER entry is history (a completed or failed run of the ticket)
    and is never touched; any other latest status is a real outcome and is
    left alone. With ``reserved_by``, the entry must carry exactly that holder
    — a run never hands back a marker the pipeline (or another run) set.
    Returns whether anything was removed."""
    data = _read_state(state_dir)
    stories = data.get("processed_stories")
    if not isinstance(stories, list):
        return False
    idx = None
    for i, entry in enumerate(stories):
        if isinstance(entry, dict) and entry.get("story_id") == story_id:
            idx = i
    if idx is None or stories[idx].get("status") != "in_flight":
        return False
    if reserved_by is not None and stories[idx].get("reserved_by") != reserved_by:
        return False
    del stories[idx]
    data["processed_stories"] = stories
    _write_state(state_dir, data)
    return True


def reap_stale_in_flight(
    state_dir: Path | str,
    is_alive=None,
    max_age_seconds: float = 24 * 60 * 60,
    now: datetime | None = None,
    reservation_alive=None,
) -> list:
    """Flip crashed-mid-session ``in_flight`` entries to ``failed`` at startup.

    A crash between the in-flight marker and the terminal update used to leave
    the entry ``in_flight`` forever — indistinguishable from a running session
    and never retried without hand-editing state.json. ``is_alive(story_id)``
    is the caller's liveness probe (e.g. ``tmux has-session`` on the derived
    session names) returning True (running, keep), False (dead, reap) or None
    (unknown). When liveness is unknown the entry is only reaped once its
    ``processed_at`` (stamped when the marker was written) is older than
    ``max_age_seconds`` — conservative, so a live-but-unprobeable session is
    never falsely failed. Returns the reaped story ids.
    """
    if now is None:
        now = datetime.now(timezone.utc)
    data = _read_state(state_dir)
    stories = data.get("processed_stories")
    if not isinstance(stories, list):
        return []
    reaped: list = []
    for entry in stories:
        if not isinstance(entry, dict) or entry.get("status") != "in_flight":
            continue
        sid = entry.get("story_id")
        holder = entry.get("reserved_by")
        if holder:
            # A RESERVATION (a team run's queued ticket — no session yet, by
            # design): never "crashed mid-session". Its holder hands it back;
            # only a holder that is gone (``reservation_alive`` says False) or
            # an unknown one past the age cap is reaped.
            try:
                held = reservation_alive(str(holder)) if reservation_alive else None
            except Exception:  # noqa: BLE001
                held = None
            if held is True:
                continue
            if held is None:
                raw = entry.get("processed_at")
                try:
                    at = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
                except ValueError:
                    continue
                if at.tzinfo is None:
                    at = at.replace(tzinfo=timezone.utc)
                if (now - at).total_seconds() <= max_age_seconds:
                    continue
            # Its holder is gone and nothing ever started: hand the ticket
            # back to ingestion (drop the reservation) rather than calling a
            # session that never existed "crashed".
            entry["_release"] = True
            reaped.append(sid)
            _logger.warning(
                "Released the reservation of %s: its holder %s is gone", sid, holder
            )
            continue
        alive = None
        if is_alive is not None and not holder:
            try:
                alive = is_alive(str(sid))
            except Exception as e:  # noqa: BLE001
                _logger.warning("Liveness probe failed for %s: %s", sid, e)
                alive = None
        if alive is True:
            continue
        if alive is None:
            raw = entry.get("processed_at")
            try:
                started = datetime.fromisoformat(str(raw).replace("Z", "+00:00"))
            except ValueError:
                _logger.warning(
                    "in_flight entry %s has unparseable processed_at %r; leaving it",
                    sid,
                    raw,
                )
                continue
            if started.tzinfo is None:
                started = started.replace(tzinfo=timezone.utc)
            if (now - started).total_seconds() <= max_age_seconds:
                continue
        entry["status"] = "failed"
        entry["failure_reason"] = (
            "stale in_flight reaped at startup (no live session found)"
        )
        entry["processed_at"] = now.isoformat()
        reaped.append(sid)
        _logger.warning(
            "Reaped stale in_flight story %s -> failed (crashed mid-session; "
            "delete its state.json entry to re-run it)",
            sid,
        )
    if any(isinstance(e, dict) and e.get("_release") for e in stories):
        stories[:] = [
            e for e in stories if not (isinstance(e, dict) and e.get("_release"))
        ]
        data["processed_stories"] = stories
    if reaped:
        data["processed_stories"] = stories
        _write_state(state_dir, data)
    return reaped


def load_pending_stories(state_dir: Path | str) -> list[dict]:
    """Entries enqueued by a scan but not yet picked up by ``process_story``.

    Written at enqueue time (before the poll checkpoint advances) so a crash
    with a non-empty in-memory queue doesn't lose those tickets forever; the
    orchestrator re-enqueues them on startup."""
    data = _read_state(state_dir)
    pending = data.get("pending_stories")
    if not isinstance(pending, list):
        return []
    return [e for e in pending if isinstance(e, dict) and e.get("story_id")]


def record_pending_story(
    state_dir: Path | str,
    story_id: int | str,
    ticket_id: int | str,
    source_key: str | None,
    enqueued_at: datetime | None = None,
) -> None:
    """Upsert an enqueued-but-not-yet-processed marker for ``story_id``."""
    if enqueued_at is None:
        enqueued_at = datetime.now(timezone.utc)
    data = _read_state(state_dir)
    pending = data.get("pending_stories")
    if not isinstance(pending, list):
        pending = []
    pending = [
        e
        for e in pending
        if not (isinstance(e, dict) and e.get("story_id") == story_id)
    ]
    pending.append(
        {
            "story_id": story_id,
            "ticket_id": str(ticket_id),
            "source_key": source_key,
            "enqueued_at": enqueued_at.isoformat(),
        }
    )
    data["pending_stories"] = pending
    _write_state(state_dir, data)


def remove_pending_story(state_dir: Path | str, story_id: int | str) -> None:
    """Drop the pending marker once ``process_story`` picks the story up."""
    data = _read_state(state_dir)
    pending = data.get("pending_stories")
    if not isinstance(pending, list):
        return
    kept = [
        e
        for e in pending
        if not (isinstance(e, dict) and e.get("story_id") == story_id)
    ]
    if len(kept) == len(pending):
        return
    data["pending_stories"] = kept
    _write_state(state_dir, data)


#: How many routing decisions ``ticket_routes`` keeps (oldest dropped first).
#: A decision only matters while its ticket is queued or being worked, so this
#: is generous for any real queue and keeps state.json from growing forever.
_MAX_TICKET_ROUTES = 500


def load_ticket_routes(state_dir: Path | str) -> dict:
    """``{ticket slug: decision}`` — the repo(s) each multi-repo ticket was
    routed to and why (see :mod:`backend.ticket_ingestion.repo_routing`)."""
    routes = _read_state(state_dir).get("ticket_routes")
    if not isinstance(routes, dict):
        return {}
    return {str(k): v for k, v in routes.items() if isinstance(v, dict)}


def record_ticket_route(state_dir: Path | str, slug: str, decision: dict) -> None:
    """Upsert ``slug``'s routing decision (``{repos, reason, method, at}``)."""
    data = _read_state(state_dir)
    routes = data.get("ticket_routes")
    if not isinstance(routes, dict):
        routes = {}
    routes.pop(str(slug), None)
    routes[str(slug)] = dict(decision)
    if len(routes) > _MAX_TICKET_ROUTES:
        ordered = sorted(
            routes.items(), key=lambda kv: str((kv[1] or {}).get("at") or "")
        )
        routes = dict(ordered[-_MAX_TICKET_ROUTES:])
    data["ticket_routes"] = routes
    _write_state(state_dir, data)


def processed_pr_times(state_dir: Path | str) -> dict:
    """``{(repo, number): epoch}`` — when intake last recorded each PR as
    processed (its first handling; a review round counts what came after)."""
    data = _read_state(state_dir)
    out: dict = {}
    for entry in data.get("processed_prs") or []:
        if not isinstance(entry, dict):
            continue
        try:
            key = (str(entry.get("repo") or ""), int(entry.get("number")))
            at = datetime.fromisoformat(str(entry.get("processed_at"))).timestamp()
        except (TypeError, ValueError):
            continue
        out[key] = max(out.get(key, 0.0), at)
    return out


def load_pr_rounds(state_dir: Path | str) -> dict:
    """PR review rounds already handed to a session (docs/pr-review-rounds.md):
    ``{"<repo>#<number>": {"items": ["c:<comment id>", "r:<review id>", …],
    "at": <epoch>}}``."""
    data = _read_state(state_dir)
    rounds = data.get("pr_rounds")
    return dict(rounds) if isinstance(rounds, dict) else {}


def record_pr_round(
    state_dir: Path | str, repo: str, number: int, items: list[str]
) -> None:
    """Add ``items`` (a round's comment/review keys) to the PR's handled set."""
    import time as _time

    data = _read_state(state_dir)
    rounds = data.get("pr_rounds")
    if not isinstance(rounds, dict):
        rounds = {}
    key = "%s#%d" % (repo, int(number))
    entry = rounds.get(key) if isinstance(rounds.get(key), dict) else {}
    have = [str(x) for x in entry.get("items") or []]
    for item in items:
        if item not in have:
            have.append(item)
    rounds[key] = {"items": have[-500:], "at": _time.time()}
    data["pr_rounds"] = rounds
    _write_state(state_dir, data)


def load_processed_prs(state_dir: Path | str) -> set[tuple[str, int]]:
    """Return the set of ``(repo, number)`` pairs already provisioned.

    Repo-scoped so PR #5 in one repo doesn't mask PR #5 in another (multi-repo
    review).
    """
    data = _read_state(state_dir)
    prs = data.get("processed_prs")
    if not isinstance(prs, list):
        return set()
    out: set[tuple[str, int]] = set()
    for entry in prs:
        if isinstance(entry, dict) and isinstance(entry.get("number"), int):
            repo = entry.get("repo")
            out.add((repo if isinstance(repo, str) else "", entry["number"]))
    return out


def record_processed_pr(state_dir: Path | str, record: ProcessedPR) -> None:
    data = _read_state(state_dir)
    prs = data.get("processed_prs")
    if not isinstance(prs, list):
        prs = []
    entry: dict = {
        "number": record.number,
        "head_sha": record.head_sha,
        "processed_at": record.processed_at.isoformat(),
    }
    if record.repo:
        entry["repo"] = record.repo
    if record.status:
        entry["status"] = record.status
    prs.append(entry)
    data["processed_prs"] = prs
    _write_state(state_dir, data)


def load_processed_issues(state_dir: Path | str) -> set[tuple[str, int]]:
    """Return the set of ``(repo, number)`` issue pairs already handled.

    Repo-scoped like :func:`load_processed_prs`; manual unblock is the same —
    delete the entry from state.json's ``processed_issues`` list.
    """
    data = _read_state(state_dir)
    issues = data.get("processed_issues")
    if not isinstance(issues, list):
        return set()
    out: set[tuple[str, int]] = set()
    for entry in issues:
        if isinstance(entry, dict) and isinstance(entry.get("number"), int):
            repo = entry.get("repo")
            out.add((repo if isinstance(repo, str) else "", entry["number"]))
    return out


def record_processed_issue(state_dir: Path | str, record: ProcessedIssue) -> None:
    data = _read_state(state_dir)
    issues = data.get("processed_issues")
    if not isinstance(issues, list):
        issues = []
    entry: dict = {
        "number": record.number,
        "processed_at": record.processed_at.isoformat(),
    }
    if record.repo:
        entry["repo"] = record.repo
    if record.status:
        entry["status"] = record.status
    issues.append(entry)
    data["processed_issues"] = issues
    _write_state(state_dir, data)


def _issue_attempt_key(repo: str, number: int) -> str:
    return f"{repo}#{number}"


def record_issue_attempt(state_dir: Path | str, repo: str, number: int) -> int:
    """Count a failed provisioning/launch attempt for an issue; returns the
    new total. Mirrors :func:`record_pr_attempt` so an issue that keeps
    failing is capped instead of re-cloned on every poll forever."""
    data = _read_state(state_dir)
    attempts = data.get("issue_attempts")
    if not isinstance(attempts, dict):
        attempts = {}
    key = _issue_attempt_key(repo, number)
    entry = attempts.get(key)
    count = entry.get("count", 0) + 1 if isinstance(entry, dict) else 1
    attempts[key] = {
        "count": count,
        "last_attempt": datetime.now(timezone.utc).isoformat(),
    }
    data["issue_attempts"] = attempts
    _write_state(state_dir, data)
    return count


def clear_issue_attempts(state_dir: Path | str, repo: str, number: int) -> None:
    data = _read_state(state_dir)
    attempts = data.get("issue_attempts")
    if not isinstance(attempts, dict):
        return
    if attempts.pop(_issue_attempt_key(repo, number), None) is None:
        return
    data["issue_attempts"] = attempts
    _write_state(state_dir, data)


def _pr_attempt_key(repo: str, number: int) -> str:
    return f"{repo}#{number}"


def record_pr_attempt(state_dir: Path | str, repo: str, number: int) -> int:
    """Count a failed provisioning/launch attempt for a PR; returns the new
    total. Mirrors the story ``failed`` pattern so a PR that keeps failing is
    capped instead of re-cloned on every poll forever."""
    data = _read_state(state_dir)
    attempts = data.get("pr_attempts")
    if not isinstance(attempts, dict):
        attempts = {}
    key = _pr_attempt_key(repo, number)
    entry = attempts.get(key)
    count = entry.get("count", 0) + 1 if isinstance(entry, dict) else 1
    attempts[key] = {
        "count": count,
        "last_attempt": datetime.now(timezone.utc).isoformat(),
    }
    data["pr_attempts"] = attempts
    _write_state(state_dir, data)
    return count


def clear_pr_attempts(state_dir: Path | str, repo: str, number: int) -> None:
    data = _read_state(state_dir)
    attempts = data.get("pr_attempts")
    if not isinstance(attempts, dict):
        return
    if attempts.pop(_pr_attempt_key(repo, number), None) is None:
        return
    data["pr_attempts"] = attempts
    _write_state(state_dir, data)


# --------------------------------------------------------------------------- #
# PR review / issue handling moving between the user's devices
# --------------------------------------------------------------------------- #
#: Beside state.json: whether PR review / issue handling ran on THIS device
#: when last seen, and if not, on which device. Written by the server (it
#: watches the answer change) and by the pipeline (after a hand-over).
_AUTOMATION_FILENAME = "automation_here.json"

#: The ``status`` a ledger entry gets when it was seeded at a hand-over (the
#: device that ran PR review / issue handling before already handled it).
HANDED_OVER = "handed_over"


def _automation_path(state_dir: Path | str) -> Path:
    from backend.config.home_guard import guard_ledger_dir

    guard_ledger_dir(state_dir)
    return Path(state_dir) / _AUTOMATION_FILENAME


def load_automation_mark(state_dir: Path | str) -> Optional[dict]:
    """``{"here": bool, "runner": str}`` as last recorded, or ``None`` when
    nothing was (a device that never saw the question — before devices could
    be grouped, every one ran its own)."""
    try:
        data = json.loads(_automation_path(state_dir).read_text())
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("here"), bool):
        return None
    return {"here": data["here"], "runner": str(data.get("runner") or "")}


def _write_automation_mark(state_dir: Path | str, here: bool, runner: str) -> None:
    atomic_write_json(
        _automation_path(state_dir),
        {"here": here, "runner": "" if here else runner},
        indent=None,
        newline=False,
        ensure_ascii=True,
    )


def note_automation(state_dir: Path | str, here: bool, runner: str = "") -> None:
    """The server's observation: PR review / issue handling run on this
    device (``here``) or on ``runner`` (a device name). "Elsewhere" is always
    recorded; "here" only when nothing is yet — turning "elsewhere" into
    "here" is the pipeline's, AFTER it has seeded its ledgers
    (:func:`automation_handover`), or it would review every open PR the other
    device already did."""
    mark = load_automation_mark(state_dir)
    if here:
        if mark is None:
            _write_automation_mark(state_dir, True, "")
        return
    if mark != {"here": False, "runner": runner}:
        _write_automation_mark(state_dir, False, runner)


def automation_handover(state_dir: Path | str) -> Optional[str]:
    """Whether PR review / issue handling just moved HERE: the name of the
    device they ran on before (``"another device"`` when unknown), or ``None``
    when they already ran here (or nothing was ever recorded). The pipeline
    seeds its ledgers, then calls :func:`mark_automation_here`."""
    mark = load_automation_mark(state_dir)
    if mark is None or mark["here"]:
        return None
    if _names_this_machine(mark["runner"]):
        # A mark the server wrote while it couldn't yet tell which device of
        # the group it is (before Tailscale was up) — "runs elsewhere, on
        # <this machine's own hostname>". Nothing ran anywhere else, and
        # seeding the ledger from it would mark every open PR handled.
        _logger.warning(
            "Ignoring an automation hand-over from %r: that is this machine",
            mark["runner"],
        )
        return None
    return mark["runner"] or "another device"


def _names_this_machine(runner: str) -> bool:
    """Whether a recorded runner name is this machine's own hostname."""
    name = (runner or "").strip().lower()
    if not name:
        return False
    try:
        import socket

        return name == socket.gethostname().strip().lower()
    except OSError:
        return False


def mark_automation_here(state_dir: Path | str) -> None:
    _write_automation_mark(state_dir, True, "")


#: state.json key: the ledgers (``"prs"`` / ``"issues"``) whose loop has run
#: here — its first-run hand-over check is done (:func:`ledger_started`).
_STARTED_KEY = "ledger_started"

_LEDGER_KEYS = {
    "prs": ("processed_prs", "pr_attempts"),
    "issues": ("processed_issues", "issue_attempts"),
}


def ledger_started(state_dir: Path | str, kind: str) -> bool:
    """Whether the PR review (``kind="prs"``) / issue handling (``"issues"``)
    loop ever ran on this device: its ledger has an entry or an attempt, or
    :func:`mark_ledger_started` recorded it. False for no state file or an
    empty ledger — a loop starting here for the first time."""
    data = _read_state(state_dir)
    started = data.get(_STARTED_KEY)
    if isinstance(started, dict) and started.get(kind) is True:
        return True
    return any(bool(data.get(key)) for key in _LEDGER_KEYS[kind])


def mark_ledger_started(state_dir: Path | str, kind: str) -> None:
    """Record that ``kind``'s loop has run here (one write, only if new)."""
    data = _read_state(state_dir)
    started = data.get(_STARTED_KEY)
    if not isinstance(started, dict):
        started = {}
    if started.get(kind) is True:
        return
    started[kind] = True
    data[_STARTED_KEY] = started
    _write_state(state_dir, data)


def seed_processed_prs(state_dir: Path | str, prs: list[tuple[str, int, str]]) -> int:
    """Record ``(repo, number, head_sha)`` PRs as already handled (status
    :data:`HANDED_OVER`) unless they are in the ledger. Returns how many were
    added. One write."""
    data = _read_state(state_dir)
    entries = data.get("processed_prs")
    if not isinstance(entries, list):
        entries = []
    have = load_processed_prs(state_dir)
    now = datetime.now(timezone.utc).isoformat()
    added = 0
    for repo, number, head_sha in prs:
        if (repo, number) in have:
            continue
        have.add((repo, number))
        entry: dict = {
            "number": number,
            "head_sha": head_sha,
            "processed_at": now,
            "status": HANDED_OVER,
        }
        if repo:
            entry["repo"] = repo
        entries.append(entry)
        added += 1
    if added:
        data["processed_prs"] = entries
        _write_state(state_dir, data)
    return added


def seed_processed_issues(state_dir: Path | str, issues: list[tuple[str, int]]) -> int:
    """The issue twin of :func:`seed_processed_prs` (``(repo, number)``)."""
    data = _read_state(state_dir)
    entries = data.get("processed_issues")
    if not isinstance(entries, list):
        entries = []
    have = load_processed_issues(state_dir)
    now = datetime.now(timezone.utc).isoformat()
    added = 0
    for repo, number in issues:
        if (repo, number) in have:
            continue
        have.add((repo, number))
        entry: dict = {"number": number, "processed_at": now, "status": HANDED_OVER}
        if repo:
            entry["repo"] = repo
        entries.append(entry)
        added += 1
    if added:
        data["processed_issues"] = entries
        _write_state(state_dir, data)
    return added
