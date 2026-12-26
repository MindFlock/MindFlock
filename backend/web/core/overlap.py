"""Two sessions, one file: a card the moment it happens (T-178, SPEC §6.1.1).

When a second live session changes a file another live session of the same
project has changed, Needs you gets ONE card for the project, in To check:

    acme-api · 2 sessions change one file
    csv-export and billing-export both change src/billing/export_csv.py
    [Leave both]                      [csv-export goes first]
    Or: billing-export goes first

* **csv-export goes first** (Yes) merges nothing. It writes the order down
  (``POST /api/overlap/order``); when csv-export's PR is merged,
  billing-export gets one message on its prompt queue: rebase on the base
  branch and redo its change of the file on top (:func:`deliver`).
* **Or: billing-export goes first** (the ``other_first`` op, drawn as one
  line under the two buttons from the card's ``alt``) is the same, the other
  way round.
* **Leave both** takes the card off the list (MindFlock's own question: no
  note). The Diff tab still says who else changed the file (core.file_facts).

The card closes by itself when one of the two lands (its PR is merged, or it
was merged here so its branch has no change left against its fork point) or
reverts the file: the overlap is recomputed from each session's change list
every time the list is built, and a card is only ever built from a live
overlap. Wherever a session of an overlap can be shipped, its review card
says it (:func:`annotate`): ``review.overlap`` and a look-at line that starts
"billing-export changed the same file".

**Cost.** Nothing here runs git on the event loop (the list is built in a
worker thread: ``routes/decisions.py`` and ``decisions.recheck``), and
nothing runs git per poll per session. Each session's changed paths are
memoised on the worktree fingerprint the 4 s session tick already keeps in
``_DIFF_STAT_CACHE`` (the header diff stat's): a rebuild with nothing moved
reads one dict entry per session and intersects sets. Only a session whose
fingerprint moved (a turn that edited, a commit, a revert) is read again,
once, through ``code_map.changed_files`` (two ``git diff`` runs, shared with
the Diff tab's own cache). A session with no fingerprint yet (paused, still
starting, git trouble) is left out until it has one.

**What does not count.** Lock files and generated files every session
touches (the app's own list: ``red_zones.DEFAULT_COMPANIONS``, plus the
repo's configured derived outputs) never raise a card. Two sessions in one
folder (in place) are one working tree: nothing to land second. A session on
another device, or a peer's shared folder, is not here.

Never raises: a session it cannot read is left out, and the list goes on.
File and branch names are text from the repository and the agents: they are
shown as data and cleaned (:func:`clean`) before they go into a message to
an agent.
"""

from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Set, Tuple

__all__ = [
    "KIND",
    "ORDER_PATH",
    "annotate",
    "cards",
    "clean",
    "current",
    "deliver",
    "find",
    "public",
    "order",
    "orders",
    "rebase_text",
    "rename",
]

#: The card's kind (core.decisions ``GLYPHS``, phone_gate).
KIND = "overlap"
#: The route Yes and "Or: … goes first" post to (routes/overlap.py).
ORDER_PATH = "/api/overlap/order"
#: How long a written order waits for its first session to land.
ORDER_KEEP_S = 14 * 86400.0
#: How long a sent order is remembered (so a late event cannot send twice).
SENT_KEEP_S = 2 * 86400.0
#: The most other files a card lists.
MAX_FILES = 12
#: The longest name (file, session, branch) put into a line.
NAME_MAX = 200

_LOCK = threading.Lock()
#: wt -> (fingerprint, repo_id, frozenset(paths), {path: (added, removed)})
_PATHS: Dict[str, tuple] = {}
_PATHS_MAX = 256
#: (title, path) -> when this server first saw the session change the path.
_SEEN: Dict[Tuple[str, str], float] = {}
#: The overlaps of the last build, for the order route.
_LAST: List[List[dict]] = [[]]


# --------------------------------------------------------------------------- #
# Small helpers
# --------------------------------------------------------------------------- #
def _server():
    from backend.web import server

    return server


_CTRL = re.compile(r"[\x00-\x1f\x7f`]+")


def clean(text: Any, limit: int = NAME_MAX) -> str:
    """A file, session or branch name as it may sit in a line to an agent:
    one line (control characters and backticks out), at most ``limit``."""
    s = _CTRL.sub(" ", str(text or ""))
    s = " ".join(s.split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _real(path: str) -> str:
    try:
        return os.path.realpath(path)
    except Exception:  # noqa: BLE001
        return path


def _repo_id(wt: str) -> Optional[str]:
    try:
        from backend.config import red_zones

        ident = red_zones.repo_identity(wt)
    except Exception:  # noqa: BLE001
        return None
    return ident[0] if ident else None


def _fingerprint(wt: str) -> Optional[str]:
    """The fingerprint the session tick last took of ``wt`` (no git)."""
    try:
        hit = _server()._DIFF_STAT_CACHE.get(wt)
    except Exception:  # noqa: BLE001
        return None
    if hit and len(hit) > 2 and hit[2]:
        return str(hit[2])
    return None


_COMPANION_RX: Dict[str, Tuple[float, List[str]]] = {}


def _companions(repo_id: str) -> List[str]:
    """The compiled patterns of files everyone touches in ``repo_id``: the
    app's lock files and snapshots, and the repo's own derived outputs.
    Re-read every 30 s (the repo's list is a setting)."""
    now = time.time()
    hit = _COMPANION_RX.get(repo_id)
    if hit and hit[0] > now:
        return hit[1]
    out: List[str] = []
    try:
        from backend.config import red_zones as rz

        pats = list(rz.DEFAULT_COMPANIONS) + list(rz.companions_config(repo_id))
        for p in pats:
            try:
                out.append(rz.compile_pattern(p))
            except Exception:  # noqa: BLE001 — one bad pattern is skipped
                continue
    except Exception:  # noqa: BLE001
        out = []
    if len(_COMPANION_RX) > 64:
        _COMPANION_RX.clear()
    _COMPANION_RX[repo_id] = (now + 30.0, out)
    return out


def _everyone_touches(rel: str, rx: Iterable[str]) -> bool:
    from backend.config import red_zones as rz

    return any(rz.matches(src, rel) for src in rx)


# --------------------------------------------------------------------------- #
# What each session changed
# --------------------------------------------------------------------------- #
def changed(inst: Any, wt: str) -> Optional[tuple]:
    """``(repo_id, {paths}, {path: (added, removed)})`` — what the session
    changed against its fork point, memoised on the tick's fingerprint of
    its worktree. None: no fingerprint yet, or no repo."""
    fp = _fingerprint(wt)
    if fp is None:
        return None
    with _LOCK:
        hit = _PATHS.get(wt)
    if hit is not None and hit[0] == fp:
        return hit[1], hit[2], hit[3]
    repo_id = _repo_id(wt)
    if not repo_id:
        return None
    from backend.web.core import code_map as _code_map

    rows = _code_map.changed_files(inst, wt)
    counts = {}
    for r in rows:
        if isinstance(r, dict) and r.get("path"):
            counts[str(r["path"])] = (
                int(r.get("added") or 0),
                int(r.get("removed") or 0),
            )
    paths = frozenset(counts)
    with _LOCK:
        _PATHS[wt] = (fp, repo_id, paths, counts)
        while len(_PATHS) > _PATHS_MAX:
            _PATHS.pop(next(iter(_PATHS)))
    return repo_id, paths, counts


def _project(row: dict, wt: str) -> str:
    repo = str(row.get("repo") or "").rstrip("/\\")
    if repo:
        return os.path.basename(repo) or repo
    return os.path.basename(wt.rstrip("/\\")) or "this project"


def _live(row: dict) -> bool:
    """A session whose work can still land: here (not another device's row,
    not a peer's folder), started, not paused, its PR not merged yet."""
    title = str(row.get("title") or "")
    if not title or "::" in title or row.get("device") or row.get("pending"):
        return False
    if row.get("pr_merged") or row.get("workspace_missing"):
        return False
    if row.get("status") == "paused" or row.get("started") is False:
        return False
    return True


# --------------------------------------------------------------------------- #
# The overlaps
# --------------------------------------------------------------------------- #
def find(
    rows: Iterable[dict],
    instances: Optional[dict] = None,
    now: Optional[float] = None,
    read=changed,
) -> List[dict]:
    """Every file two or more live sessions of one project changed.

    ``[{repo, project, path, sessions: [titles, first changer first], counts:
    {title: (added, removed)}, since}]`` — ``since`` is when the second
    session was first seen changing the file; ``sessions`` are ordered by
    when each was first seen changing it (then by name). ``read(inst, wt)``
    is :func:`changed` (tests pass their own)."""
    now = time.time() if now is None else float(now)
    if instances is None:
        try:
            instances = _server().ENGINE.instances
        except Exception:  # noqa: BLE001
            instances = {}
    by_repo: Dict[str, Dict[str, List[str]]] = {}
    counts: Dict[Tuple[str, str], tuple] = {}
    project: Dict[str, str] = {}
    folders: Dict[str, Set[str]] = {}
    seen_now: Set[Tuple[str, str]] = set()
    for row in rows or ():
        try:
            if not isinstance(row, dict) or not _live(row):
                continue
            title = str(row["title"])
            inst = (instances or {}).get(title)
            if inst is None or getattr(inst, "PeerShare", ""):
                continue
            if not inst.Started():
                continue
            wt = inst.GetWorktreePath()
            if not wt or not os.path.isdir(wt):
                continue
            got = read(inst, wt)
            if not got:
                continue
            repo_id, paths, n = got
            real = _real(wt)
            # Two sessions in one folder edit one working tree.
            if real in folders.setdefault(repo_id, set()):
                continue
            folders[repo_id].add(real)
            project.setdefault(repo_id, _project(row, wt))
            rx = _companions(repo_id)
            files = by_repo.setdefault(repo_id, {})
            for p in paths:
                if _everyone_touches(p, rx):
                    continue
                files.setdefault(p, []).append(title)
                counts[(title, p)] = tuple(n.get(p) or (0, 0))
                seen_now.add((title, p))
        except Exception:  # noqa: BLE001 — one odd session never breaks the list
            continue
    with _LOCK:
        for k in seen_now:
            _SEEN.setdefault(k, now)
        for k in [k for k in _SEEN if k not in seen_now]:
            _SEEN.pop(k, None)
        first = dict(_SEEN)
    out: List[dict] = []
    for repo_id, files in by_repo.items():
        for path, titles in files.items():
            if len(titles) < 2:
                continue
            order = sorted(titles, key=lambda t: (first.get((t, path), now), t))
            out.append(
                {
                    "repo": repo_id,
                    "project": project.get(repo_id, ""),
                    "path": path,
                    "sessions": order,
                    "counts": {t: counts.get((t, path), (0, 0)) for t in order},
                    "since": first.get((order[1], path), now),
                }
            )
    out.sort(key=lambda o: (o["since"], o["project"], o["path"]))
    return out


def current(rows: Iterable[dict], now: Optional[float] = None) -> List[dict]:
    """:func:`find` over the live server, remembered for the order route.
    Also sends what is due (:func:`deliver`): a first session that landed."""
    rows = [r for r in rows or () if isinstance(r, dict)]
    try:
        out = find(rows, now=now)
    except Exception:  # noqa: BLE001
        out = []
    with _LOCK:
        _LAST[0] = out
    try:
        deliver(rows)
    except Exception:  # noqa: BLE001
        pass
    return out


def last() -> List[dict]:
    with _LOCK:
        return list(_LAST[0])


def public() -> List[dict]:
    """The overlaps of the last build as ``GET /api/decisions`` serves them:
    ``[{path, sessions}]``, whether or not they still have a card (an order
    or "Leave both" takes the card off; the sidebar mark and the check
    card's line stay while the overlap does)."""
    return [{"path": o["path"], "sessions": list(o["sessions"])} for o in last()]


# --------------------------------------------------------------------------- #
# The card
# --------------------------------------------------------------------------- #
def _key(ov: dict, a: str, b: str) -> str:
    # The two and their project, not the file: "Leave both" is said of the
    # two, and the card keeps its id while they change more files in common.
    pair = sorted([a, b])
    return "overlap:%s:%s|%s" % (ov.get("repo") or "", pair[0], pair[1])


def _n(c: tuple) -> str:
    return "+%d −%d" % (int(c[0] or 0), int(c[1] or 0))


def _goes_first(a: str, b: str) -> Tuple[str, str]:
    return (
        "%s goes first" % a,
        "Nothing is merged now. %s is told to build on %s once that is merged" % (b, a),
    )


def cards(
    ctx: Any,
    overlaps: Iterable[dict],
    *,
    dismissed: Iterable[str] = (),
    ordered: Optional[Iterable[Tuple[str, str]]] = None,
) -> List[dict]:
    """One card per project: its oldest overlap that was neither left
    ("Leave both") nor given an order. ``ctx`` is core.decisions' ``_Ctx``.
    ``ordered``: the session pairs that have an order (default: the store)."""
    from backend.web.core import decisions as D

    gone = set(dismissed or ())
    if ordered is None:
        ordered = [(o["first"], o["second"]) for o in orders()]
    pairs = {frozenset(p) for p in ordered}
    by_project: Dict[str, List[dict]] = {}
    for ov in overlaps or ():
        by_project.setdefault(str(ov.get("repo") or ""), []).append(ov)
    out: List[dict] = []
    for repo, group in by_project.items():
        for ov in group:
            try:
                card = _card(D, ctx, ov, group)
            except Exception:  # noqa: BLE001
                continue
            a, b = ov["sessions"][0], ov["sessions"][1]
            if card["id"] in gone or frozenset((a, b)) in pairs:
                continue
            out.append(card)
            break
    return out


def _card(D, ctx: Any, ov: dict, group: List[dict]) -> dict:
    a, b = ov["sessions"][0], ov["sessions"][1]
    path = ov["path"]
    project = ov.get("project") or "this project"
    others = [
        o["path"]
        for o in group
        if o is not ov and {a, b} <= set(o["sessions"]) and o["path"] != path
    ]
    yes_l, yes_e = _goes_first(a, b)
    alt_l, alt_e = _goes_first(b, a)
    alt_e = "%s is told to build on %s once that is merged" % (a, b)
    acts = {
        "yes": [D._post(ORDER_PATH, {"first": a, "second": b})],
        "other_first": [D._post(ORDER_PATH, {"first": b, "second": a})],
        "no": [D._local("dismiss")],
        "open_first": [D._open(a)],
        "open_second": [D._open(b)],
    }
    counts = ov.get("counts") or {}
    changes = " · ".join("%s %s" % (t, _n(counts.get(t) or (0, 0))) for t in (a, b))
    folds: List[Optional[dict]] = [
        {"id": "changes", "title": "The two changes", "body": changes}
    ]
    if others:
        folds.append(
            {
                "id": "files",
                "title": "Other files they both change",
                "counts": str(len(others)),
                "body": "\n".join(others[:MAX_FILES])
                + (
                    "\n+%d more" % (len(others) - MAX_FILES)
                    if len(others) > MAX_FILES
                    else ""
                ),
            }
        )
    more = ov["sessions"][2:]
    folds.append(
        {
            "id": "details",
            "title": "Details",
            "body": "\n".join(
                ["Project: %s" % project]
                + (["Also changed by: %s" % ", ".join(more)] if more else [])
            ),
        }
    )
    card = D._card(
        ctx,
        KIND,
        _key(ov, a, b),
        "",
        float(ov.get("since") or 0.0),
        "%s and %s both change %s" % (a, b, path),
        "to_check",
        yes=D._yes(yes_l, yes_e),
        no=D._no(
            "Leave both", "Off the list. Each Diff still says who else changed the file"
        ),
        acts=acts,
        look_at={
            "text": "Whichever is merged second has to be redone on top of the first"
        },
        folds=folds,
        extras=[
            {"label": alt_l, "op": "other_first"},
            {"label": "Open %s" % a, "op": "open_first"},
            {"label": "Open %s" % b, "op": "open_second"},
        ],
        subject=project,
        alt={"label": alt_l, "effect": alt_e, "op": "other_first"},
        overlap={
            "path": path,
            "paths": [path] + others,
            "sessions": list(ov["sessions"]),
        },
    )
    card["glyph"] = "merge"
    return card


def annotate(built: List[dict], overlaps: Iterable[dict]) -> List[dict]:
    """The review cards of sessions in an overlap say it (SPEC §6.1.1): the
    review block's ``overlap`` ``{path, sessions}`` (the OTHER sessions) and
    a look-at line that starts "billing-export changed the same file".
    In place; returns ``built``."""
    mine: Dict[str, dict] = {}
    for ov in overlaps or ():
        for t in ov.get("sessions") or ():
            if t not in mine:
                mine[t] = {
                    "path": ov["path"],
                    "sessions": [s for s in ov["sessions"] if s != t],
                }
    for c in built:
        try:
            if c.get("kind") != "review":
                continue
            title = str((c.get("session") or {}).get("title") or "")
            hit = mine.get(title)
            if not hit:
                continue
            review = dict(c.get("review") or {})
            review["overlap"] = hit
            c["review"] = review
            said = "%s changed the same file" % ", ".join(hit["sessions"])
            look = c.get("look_at") or {}
            text = str(look.get("text") or "")
            c["look_at"] = dict(look, text=said + (" · " + text if text else ""))
        except Exception:  # noqa: BLE001
            continue
    return built


# --------------------------------------------------------------------------- #
# The order, and the message when the first lands
# --------------------------------------------------------------------------- #
_ORDERS: List[dict] = []
_ORDERS_LOADED: List[Optional[str]] = [None]


def _store_path() -> Optional[Path]:
    home = os.environ.get("MINDFLOCK_HOME", "").strip()
    if home:
        return Path(os.path.expanduser(home)) / "overlap_orders.json"
    try:
        from backend.config.config import GetConfigDir

        return Path(GetConfigDir()) / "overlap_orders.json"
    except Exception:  # noqa: BLE001 — the home guard refused the real home
        return None


def _load_locked() -> Optional[Path]:
    path = _store_path()
    where = str(path) if path else ""
    if _ORDERS_LOADED[0] == where:
        return path
    _ORDERS_LOADED[0] = where
    _ORDERS.clear()
    if path is None:
        return None
    try:
        data = json.loads(path.read_text("utf-8"))
        for o in data.get("orders") or []:
            if isinstance(o, dict) and o.get("first") and o.get("second"):
                _ORDERS.append(o)
    except Exception:  # noqa: BLE001 — missing or unreadable: none yet
        pass
    return path


def _save_locked(path: Optional[Path]) -> None:
    if path is None:
        return
    try:
        from backend.fsutil import atomic_write_text

        atomic_write_text(path, json.dumps({"orders": _ORDERS}, indent=1))
    except Exception:  # noqa: BLE001 — memory still holds it
        pass


def _prune_locked(now: float) -> None:
    _ORDERS[:] = [
        o
        for o in _ORDERS
        if now - float(o.get("sent_at") or o.get("at") or 0)
        < (SENT_KEEP_S if o.get("sent_at") else ORDER_KEEP_S)
    ]


def orders() -> List[dict]:
    """The orders waiting for their first session to land (not yet sent)."""
    with _LOCK:
        _load_locked()
        return [dict(o) for o in _ORDERS if not o.get("sent_at")]


def order(first: str, second: str, now: Optional[float] = None) -> Optional[dict]:
    """``first`` goes first: written down for the overlap the two have NOW
    (the files are the server's, never the caller's). None when they have
    none. Replaces an earlier order of the same two."""
    now = time.time() if now is None else float(now)
    first, second = str(first or ""), str(second or "")
    if not first or not second or first == second:
        return None
    files = [
        ov["path"]
        for ov in last()
        if first in (ov.get("sessions") or ()) and second in (ov.get("sessions") or ())
    ]
    if not files:
        return None
    base = ""
    try:
        inst = _server().ENGINE.instances.get(first)
        base = str(getattr(inst, "BaseBranch", "") or "")
    except Exception:  # noqa: BLE001
        base = ""
    entry = {
        "first": first,
        "second": second,
        "paths": files,
        "base": base,
        "at": now,
    }
    with _LOCK:
        path = _load_locked()
        _prune_locked(now)
        _ORDERS[:] = [
            o
            for o in _ORDERS
            if o.get("sent_at") or {o.get("first"), o.get("second")} != {first, second}
        ] + [entry]
        _save_locked(path)
    try:
        from backend.web.core import decisions as _decisions

        _decisions.poke()
    except Exception:  # noqa: BLE001
        pass
    return dict(entry)


def rename(old: str, new: str) -> None:
    """A session was renamed: its orders and when it was first seen changing
    each file follow it (core.rename_stores)."""
    if not old or not new or old == new:
        return
    with _LOCK:
        path = _load_locked()
        changed = False
        for o in _ORDERS:
            for k in ("first", "second"):
                if o.get(k) == old:
                    o[k] = new
                    changed = True
        if changed:
            _save_locked(path)
        for t, p in [k for k in _SEEN if k[0] == old]:
            _SEEN[(new, p)] = _SEEN.pop((t, p))


def rebase_text(first: str, paths: List[str], base: str = "") -> str:
    """The one message the second session gets when the first has landed."""
    files = [clean(p) for p in paths if p][:MAX_FILES]
    what = (
        "the same file: %s" % files[0]
        if len(files) == 1
        else "the same files: %s" % ", ".join(files)
    )
    onto = clean(base) or "the base branch"
    return (
        "%s was merged into %s. You and it changed %s. Rebase this branch on %s "
        "now, keep its change, and redo yours on top of it; then run the tests "
        "again." % (clean(first), onto, what, onto)
    )


def _send(title: str, text: str) -> bool:
    try:
        from backend.web.core import prompt_queue as _pq

        _pq.enqueue(title, text)
        return True
    except Exception:  # noqa: BLE001
        return False


def deliver(
    rows: Iterable[dict] = (),
    *,
    merged: Iterable[str] = (),
    base: str = "",
    now: Optional[float] = None,
    send=None,
) -> List[dict]:
    """Send each order whose first session landed: its row says its PR is
    merged (``rows``), or a ``session.pr_state_changed`` to MERGED named it
    (``merged``). Once per order. → the orders sent."""
    now = time.time() if now is None else float(now)
    send = send or _send
    landed = {str(t) for t in merged or ()}
    for r in rows or ():
        if isinstance(r, dict) and r.get("pr_merged") and r.get("title"):
            landed.add(str(r["title"]))
    if not landed:
        return []
    sent: List[dict] = []
    with _LOCK:
        path = _load_locked()
        due = [o for o in _ORDERS if not o.get("sent_at") and o.get("first") in landed]
        for o in due:
            o["sent_at"] = now
        if due:
            _save_locked(path)
    for o in due:
        text = rebase_text(
            o["first"], list(o.get("paths") or []), base or str(o.get("base") or "")
        )
        if send(str(o["second"]), text):
            sent.append(dict(o))
    return sent


def _on_event(env: dict) -> None:
    try:
        if env.get("event") != "session.pr_state_changed":
            return
        if str(env.get("new") or "").upper() != "MERGED":
            return
        data = env.get("data") if isinstance(env.get("data"), dict) else {}
        deliver(
            merged=[str(env.get("session") or "")], base=str(data.get("base") or "")
        )
    except Exception:  # noqa: BLE001 — a subscriber never breaks an emit
        pass


_UNSUB: List[Any] = [None]


def watch() -> None:
    """Send the rebase message the moment a first session's PR merges."""
    if _UNSUB[0] is not None:
        return
    try:
        from backend.web.core import events as _events

        _UNSUB[0] = _events.BUS.subscribe(_on_event)
    except Exception:  # noqa: BLE001
        _UNSUB[0] = None


def unwatch() -> None:
    fn = _UNSUB[0]
    _UNSUB[0] = None
    if fn is not None:
        try:
            fn()
        except Exception:  # noqa: BLE001
            pass
