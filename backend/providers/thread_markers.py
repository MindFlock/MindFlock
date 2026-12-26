"""Per-session resume-thread markers.

Several sessions can share one working directory (in-place sessions and window
copies on the same repo). The CLIs' bulk resume flags (``claude --continue``,
``codex resume --last``) pick the NEWEST conversation for that directory, so
after a restart every sibling resumed the same thread. These markers record
which conversation/session id belongs to which MindFlock window (keyed by its
tmux session name), so each window can resume ITS OWN thread by id.

Writers: the Claude Code activity hooks (which receive ``session_id`` on
stdin) and the pollers' ``provider.record_thread()``. Readers: the providers'
resume launch-command builders. Mirrors the exit-/activity-marker layout.

**Two kinds of file, on purpose.**

``<session>.thread`` is the CURRENT thread — the one every reader wants, and
the only one that existed before auth profiles. ``<session>@<profile>.thread``
is a per-ACCOUNT memory of the last thread that window had while running as
that identity.

A conversation belongs to the account that created it: transcripts live under
that account's config dir, and the other identity cannot resume them. Without
the memory files a swap was doubly lossy — the new identity failed to resume a
thread it had never seen (fine, it starts fresh) and then *overwrote* the one
id that could have taken you back, so swapping back also started fresh. The
memory is written alongside every record and replayed by :func:`switch_profile`
on a swap, so the CURRENT marker always names a thread the identity about to
run can actually open. Readers stay pointed at ``<session>.thread`` and never
learn about accounts.

``<session>.threads`` is the window's thread HISTORY: every distinct id ever
recorded as its current thread, one per line (capped at
:data:`HISTORY_MAX`). The current marker is overwritten when the window starts
a new conversation (``/clear``, a fresh relaunch), so on its own it cannot say
which of the conversation files in a shared cwd were this window's; the usage
reader attributes per-session cost from this history (:func:`history`). Its
suffix keeps it out of every ``*.thread`` glob, so :func:`claimed` is unchanged.

``<session>.thread-prev`` is the id the current marker held before it last
changed (a new conversation replaced it, or a fresh launch cleared it): one
step back, kept so a marker that ends up naming a conversation that never
came to exist can be put back (:func:`previous`, and the Claude provider's
``repair_resume_thread``). Its suffix keeps it out of every ``*.thread`` glob
too.

**A marker only ever names a real conversation.** A CLI mints a session id
the moment it starts, before it has a conversation: one that dies on an error
screen, or is closed at its first dialog, still reports that id as it exits.
Recorded, it replaced the window's real conversation with one that has no
transcript, and the next start resumed nothing (2026-12-22: three such ids in
a row on one window). The Claude hooks therefore record an id only from an
event that belongs to a turn, or when its transcript file exists
(:func:`backend.providers.activity_markers.hook_command`).

``<session>.thread-fresh`` says the window's next launch starts a NEW
conversation even when it is a resume (a switch to another account that
continues from a summary: ``switch_profile(fresh=True)``). Without it a
resume with no current marker falls back to the CLI's bulk flag, and
``codex resume --last`` opens the folder's newest conversation: with the
pool's history shared, the other account's own one. It goes the moment the
window records a thread of its own (:func:`record`) or is cleared
(:func:`clear`); :func:`starts_fresh` reads it. Its suffix keeps it out of
every ``*.thread`` glob.

``@`` cannot occur in a sanitized session name (the sanitizer keeps only
``[A-Za-z0-9_.-]``), so it is unambiguous as the separator.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Optional, Set


def marker_dir() -> Path:
    """Directory holding the per-session ``<session>.thread`` marker files.

    Defaults to ``~/.mindflock-assistant/.thread-markers``;
    ``MINDFLOCK_THREAD_MARKER_DIR`` overrides it (tests point it at a tmp dir).
    """
    from backend.config.home_guard import guard

    return Path(
        guard(
            os.environ.get(
                "MINDFLOCK_THREAD_MARKER_DIR",
                os.path.join(
                    os.path.expanduser("~"), ".mindflock-assistant", ".thread-markers"
                ),
            ),
            "thread-marker dir",
        )
    )


def _safe(name: str) -> str:
    return re.sub(r"[^A-Za-z0-9_.-]", "_", name or "")


def _path(session_name: str) -> Path:
    """The CURRENT-thread marker — what every reader resolves."""
    return marker_dir() / (_safe(session_name) + ".thread")


def _prev_path(session_name: str) -> Path:
    """The id the current marker held before it last changed."""
    return marker_dir() / (_safe(session_name) + ".thread-prev")


def _fresh_path(session_name: str) -> Path:
    """The mark that the window's next launch starts a new conversation."""
    return marker_dir() / (_safe(session_name) + ".thread-fresh")


def starts_fresh(session_name: str) -> bool:
    """Whether ``session_name``'s next launch must start a NEW conversation
    even when it is a resume (no bulk ``--last`` / ``--continue``): set by
    :func:`switch_profile` with ``fresh``, gone once a thread is recorded.
    Never raises."""
    try:
        return bool(session_name) and _fresh_path(session_name).is_file()
    except Exception:  # noqa: BLE001
        return False


def _drop_fresh(session_name: str) -> None:
    try:
        _fresh_path(session_name).unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        pass


def _keep_previous(session_name: str, new_tid: str = "") -> None:
    """File the current id as the previous one, before ``new_tid`` replaces
    it (``""``: before it is cleared). Nothing is written when there is no
    current id or it is ``new_tid`` already."""
    cur = read(session_name)
    if cur and cur != new_tid:
        _prev_path(session_name).write_text(cur, encoding="utf-8")


def previous(session_name: str) -> str:
    """The thread id ``session_name``'s marker held before it last changed,
    or ``""``. Never raises."""
    try:
        tid = _prev_path(session_name).read_text(encoding="utf-8").strip()
        if _valid(tid):
            return tid
    except Exception:  # noqa: BLE001
        pass
    return ""


def ordered_history(session_name: str) -> list:
    """This window's recorded thread ids, newest first: the previous id, then
    the history file from its end. The current id is left out. Never raises."""
    out: list = []
    if not session_name:
        return out
    cur = read(session_name)
    prev = previous(session_name)
    if prev and prev != cur:
        out.append(prev)
    try:
        ids = _history_path(session_name).read_text(encoding="utf-8").split()
    except Exception:  # noqa: BLE001
        ids = []
    for tid in reversed(ids):
        if _valid(tid) and tid != cur and tid not in out:
            out.append(tid)
    return out


def restore(session_name: str, thread_id: str) -> bool:
    """Make ``thread_id`` — one of this window's own earlier ids — its
    current thread again (the id it replaces becomes the previous one).
    False for an id the window never had. Never raises."""
    try:
        tid = (thread_id or "").strip()
        if not session_name or not _valid(tid):
            return False
        if tid not in ordered_history(session_name):
            return False
        _keep_previous(session_name, tid)
        _path(session_name).write_text(tid, encoding="utf-8")
        return True
    except Exception:  # noqa: BLE001
        return False


#: Most thread ids one window's history keeps (oldest dropped first).
HISTORY_MAX = 500


def _history_path(session_name: str) -> Path:
    """Every thread this window has had, one id per line."""
    return marker_dir() / (_safe(session_name) + ".threads")


def _append_history(session_name: str, tid: str) -> None:
    """Add ``tid`` to the window's thread history unless already there."""
    if not _valid(tid):
        return
    p = _history_path(session_name)
    try:
        ids = p.read_text(encoding="utf-8").split()
    except OSError:
        ids = []
    if tid in ids:
        return
    ids.append(tid)
    p.write_text("\n".join(ids[-HISTORY_MAX:]) + "\n", encoding="utf-8")


def history(session_name: str) -> Set[str]:
    """Every thread id this window has recorded — its history plus the current
    marker (a window whose hooks predate the history file still names its
    current thread). Empty set when none. Never raises."""
    out: Set[str] = set()
    if not session_name:
        return out
    try:
        for tid in _history_path(session_name).read_text(encoding="utf-8").split():
            if _valid(tid):
                out.add(tid)
    except Exception:  # noqa: BLE001
        pass
    cur = read(session_name)
    if cur:
        out.add(cur)
    return out


#: Memory-file name for the CLI's own ambient login. Safe as a key because a
#: profile can never BE named "default" — that string is the reserved sentinel
#: meaning "no profile" (``auth_profiles.AMBIENT_ID``).
_AMBIENT_KEY = "default"


def _account_path(session_name: str, profile_id: str) -> Path:
    """This window's remembered thread while running as ``profile_id``.

    The ambient login gets a memory too (under :data:`_AMBIENT_KEY`): its
    thread used to live only in the current marker, which a swap away
    overwrites — so without one, swapping to an account and back lost the
    conversation you started on your own login. Nothing writes an ambient
    memory until the first swap, so a user who never configures a profile
    still has exactly one file per window.
    """
    key = _safe(profile_id) or _AMBIENT_KEY
    return marker_dir() / ("%s@%s.thread" % (_safe(session_name), key))


def record(session_name: str, thread_id: str, profile_id: str = "") -> None:
    """Persist ``thread_id`` as ``session_name``'s current thread.

    With ``profile_id``, also remembers it as that account's thread for this
    window, so a later swap back can restore it. Best-effort, never raises.
    """
    if not session_name or not thread_id:
        return
    try:
        d = marker_dir()
        d.mkdir(parents=True, exist_ok=True)
        tid = thread_id.strip()
        _keep_previous(session_name, tid)
        _path(session_name).write_text(tid, encoding="utf-8")
        # Only a PROFILED record files a memory here. An ambient one would
        # otherwise create a second file for every window on every machine
        # where accounts are never used; :func:`switch_profile` files the
        # ambient memory at the only moment it can matter — the first swap.
        if profile_id:
            _account_path(session_name, profile_id).write_text(tid, encoding="utf-8")
        _append_history(session_name, tid)
        _drop_fresh(session_name)  # the new conversation is its own now
    except Exception:  # noqa: BLE001 — markers are enrichment only
        pass


def remembered(session_name: str, profile_id: str) -> str:
    """The thread this window last had while running as ``profile_id``, or
    ``""``. Never raises."""
    try:
        tid = (
            _account_path(session_name, profile_id).read_text(encoding="utf-8").strip()
        )
        if _valid(tid):
            return tid
    except Exception:  # noqa: BLE001
        pass
    return ""


def switch_profile(
    session_name: str,
    old_profile_id: str,
    new_profile_id: str,
    keep_thread: bool = False,
    fresh: bool = False,
) -> str:
    """Point the CURRENT marker at the thread the incoming identity resumes.

    Called on an account swap, before the agent is relaunched. The outgoing
    identity's thread is filed under its own name first (the current marker may
    have moved on since it was last recorded). Then, by what the swap is for:

    * by default (the account chip's swap) the incoming identity's memory
      becomes current — or the marker is cleared when it has none, so the
      relaunch starts a fresh conversation instead of asking the new account
      to resume a thread that is not its own;
    * ``keep_thread`` (a switch at a usage limit, SPEC §13.2): the current
      thread STAYS current and is filed under the incoming identity too —
      the conversation continues on the other account, whose history can
      read it (the pool shares history, or the one transcript was carried
      over: ``profile_home.carry_transcript``);
    * ``fresh``: the marker is cleared and the window is marked to start
      fresh (:func:`starts_fresh`), so the relaunch starts a new
      conversation, never the folder's newest one (the switch continues
      from a summary instead).

    Returns the thread id the relaunch resumes, or ``""`` when it starts
    fresh. Never raises.
    """
    if not session_name:
        return ""
    if old_profile_id == new_profile_id and not fresh:
        return read(session_name)
    try:
        current = read(session_name)
        if current:
            old_acc = _account_path(session_name, old_profile_id)
            old_acc.parent.mkdir(parents=True, exist_ok=True)
            old_acc.write_text(current, encoding="utf-8")
        if fresh:
            _keep_previous(session_name, "")
            _path(session_name).unlink(missing_ok=True)
            # A resume relaunch with no marker would otherwise reach for the
            # CLI's bulk flag (the folder's newest conversation).
            marker_dir().mkdir(parents=True, exist_ok=True)
            _fresh_path(session_name).write_text("1", encoding="utf-8")
            return ""
        if keep_thread:
            if current:
                _account_path(session_name, new_profile_id).write_text(
                    current, encoding="utf-8"
                )
            return current
        restored = remembered(session_name, new_profile_id)
        _keep_previous(session_name, restored)
        if restored:
            _path(session_name).write_text(restored, encoding="utf-8")
            _append_history(session_name, restored)
        else:
            _path(session_name).unlink(missing_ok=True)
        return restored
    except Exception:  # noqa: BLE001
        return ""


def _valid(tid: str) -> bool:
    # A thread id is a short single-line token (uuid-ish); anything else is a
    # garbled marker and must not be spliced into a shell command.
    return bool(tid) and re.fullmatch(r"[A-Za-z0-9._:-]{4,128}", tid) is not None


def record_shell(session_name: str, tid: str) -> str:
    """Shell that records ``tid`` as ``session_name``'s current thread (and
    appends it to the history) WHEN IT RUNS, or ``""`` for an unusable name
    or id.

    For a CLI MindFlock hands its session id at launch (``[launch]
    session_id_flag``): the id is written by the launch command itself,
    right before the CLI starts. Written at build time instead, it would be
    wrong twice: a relaunch clears the marker AFTER building the command, and
    a resume chain's ``|| fresh`` fallback mints an id that only exists if
    that fallback actually runs. Silent and never failing (``2>/dev/null``,
    a ``;`` after it), double quotes only, so it can sit inside a
    single-quoted ``sh -c '…'``."""
    import shlex

    if not session_name or not _valid(tid):
        return ""
    from .launch_script import shell_path

    def q(p) -> str:
        return shlex.quote(shell_path(str(p)))

    # The id it replaces is filed as the previous one first (``cp`` fails
    # quietly when there is none): this launch has no conversation yet, and
    # the one before it must stay findable.
    return (
        "{ mkdir -p %s && { cp %s %s || :; } && "
        'printf "%%s" %s > %s && printf "%%s\\n" %s >> %s; }'
        " 2>/dev/null"
        % (
            q(marker_dir()),
            q(_path(session_name)),
            q(_prev_path(session_name)),
            shlex.quote(tid),
            q(_path(session_name)),
            shlex.quote(tid),
            q(_history_path(session_name)),
        )
    )


def read(session_name: str) -> str:
    """The CURRENT thread id for ``session_name``, or ``""``. Never raises."""
    try:
        tid = _path(session_name).read_text(encoding="utf-8").strip()
        if _valid(tid):
            return tid
    except Exception:  # noqa: BLE001
        pass
    return ""


def clear(session_name: str, forget_accounts: bool = False) -> None:
    """Drop the current marker (fresh launches must not resume a stale thread).

    The id it held stays as the previous one (:func:`previous`). The
    per-account memories and the thread history are kept by default: a
    fresh start under one identity says nothing about the thread another
    identity still owns, and the window's earlier conversations are still its
    own (their cost stays attributed to it). ``forget_accounts=True`` drops
    both too, for a window that is going away.
    """
    try:
        if not forget_accounts:
            _keep_previous(session_name)
        _path(session_name).unlink(missing_ok=True)
        _drop_fresh(session_name)
        if forget_accounts:
            for f in marker_dir().glob(_safe(session_name) + "@*.thread"):
                f.unlink(missing_ok=True)
            _history_path(session_name).unlink(missing_ok=True)
            _prev_path(session_name).unlink(missing_ok=True)
    except Exception:  # noqa: BLE001
        pass


def claimed(exclude_session: Optional[str] = None) -> Set[str]:
    """Every thread id currently claimed by OTHER sessions' markers.

    Used by pollers' discovery so a window never binds to a sibling's
    conversation. Never raises.
    """
    out: Set[str] = set()
    try:
        # Skip every marker belonging to the excluded window — its current one
        # AND its per-account memories. Those are threads it owns, not a
        # sibling's, and counting them would stop a window from re-binding to
        # its own conversation after a swap back.
        skip_prefix = _safe(exclude_session) if exclude_session else None
        for f in marker_dir().glob("*.thread"):
            if skip_prefix and (
                f.name == skip_prefix + ".thread"
                or f.name.startswith(skip_prefix + "@")
            ):
                continue
            try:
                tid = f.read_text(encoding="utf-8").strip()
            except Exception:  # noqa: BLE001
                continue
            if _valid(tid):
                out.add(tid)
    except Exception:  # noqa: BLE001
        pass
    return out


def account_key(profile_id: str) -> str:
    """The key :func:`remembered_by_account` files ``profile_id``'s threads
    under (the ambient login: ``"default"``)."""
    return _safe(profile_id) or _AMBIENT_KEY


def remembered_by_account() -> dict:
    """``{account key: {thread id, ...}}`` from every window's per-account
    memory (``<session>@<key>.thread``): the threads each identity is known
    to have run. A thread can appear under more than one key (a window that
    carried one conversation from account to account). Never raises."""
    out: dict = {}
    try:
        for f in marker_dir().glob("*@*.thread"):
            key = f.name[: -len(".thread")].rsplit("@", 1)[-1]
            try:
                tid = f.read_text(encoding="utf-8").strip()
            except Exception:  # noqa: BLE001
                continue
            if key and _valid(tid):
                out.setdefault(key, set()).add(tid)
    except Exception:  # noqa: BLE001
        pass
    return out
