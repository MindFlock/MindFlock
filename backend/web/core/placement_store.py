"""Placement's own settings, per device (``<config dir>/placement.json``;
docs/placement.md "Settings").

Kept out of ``settings.json`` on purpose: these are THIS device's facts and
wishes (is the person sitting here, what is it called, which repos must never
leave it), and settings sync copies ``settings.json`` between devices. What
another device needs to know (labels, tags, "stays here" pins, repo hints)
travels inside the capability report instead, said by the device it is true
of.

Shape (every key optional; :func:`load` fills defaults)::

    {"auto": "on" | "off",            # Auto placement for new sessions
     "auto_move": "off" | "ask" | "on",  # moving running sessions off an
                                        # overloaded machine (phase 2)
     "seat": "auto" | "yes" | "no",   # "the device the person sits at"
     "label": "laptop",               # person-set name shown in pickers
     "tags": ["vpn:corp", "fast-disk"],
     "targets": {                     # per OTHER device, keyed by device key:
        "mac-mini": {                 # where THIS device's sessions may go
            "takes": false,           # "Can take sessions" (automatic moves
                                      # go only to a device switched on)
            "always_on": false }},    # "Always on" (preferred as a target)
     "asked": {                       # the one-time question per device
        "mac-mini": {"at": 0.0,       # when it was first asked
                     "answer": "" | "yes" | "no",
                     "answered_at": 0.0,
                     "label": "mac-mini"}},  # the name it was asked with
     "repos": {                       # per repo, keyed by repo key
        "github.com/acme/api": {
            "pin": "" | "here" | "<device key>",   # always run there
            "stays": false,           # data must not leave THIS device
            "gpu": false, "heavy": false,
            "creds": ["aws:prod"],    # credential NAMES the work needs
            "prefer": "<device key>" }}}

A repo key is ``host/owner/repo`` (lower-case) for a forge remote — never
the remote URL itself, which can carry a token — else ``path:<abs path>``.
"""

from __future__ import annotations

import json
import os
import re
import threading
from typing import Any, Dict, List, Optional

AUTO_MODES = ("on", "off")
MOVE_MODES = ("off", "ask", "on")
SEAT_MODES = ("auto", "yes", "no")
_TAG_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 ._:/+-]{0,39}$")
_KEY_RE = re.compile(r"^[a-z0-9][a-z0-9._-]{0,62}$")
#: A credential name a hint may ask for: ``aws:<profile>``, ``gh``, ``docker``,
#: ``gcloud``, ``azure``, ``kube:<context>``, ``vpn:<name>``, ``tag:<tag>``.
_CRED_RE = re.compile(r"^[a-z][a-z0-9-]{0,15}(:[A-Za-z0-9._/@+-]{1,64})?$")

#: Most devices kept in ``targets`` / ``asked``.
MAX_DEVICES = 50
ANSWERS = ("", "yes", "no")

_LOCK = threading.Lock()
#: Read-modify-write of the document (Settings, the one-time question).
_NOTE_LOCK = threading.Lock()
_CACHE: Dict[str, Any] = {"path": "", "mtime": -1.0, "doc": None}


def path() -> str:
    env = os.environ.get("MINDFLOCK_PLACEMENT_FILE", "").strip()
    if env:
        return env
    from backend.config import config

    return os.path.join(config.GetConfigDir(), "placement.json")


def _str_list(v: Any, pat: "re.Pattern", most: int = 20) -> List[str]:
    out: List[str] = []
    for x in v if isinstance(v, list) else []:
        s = str(x or "").strip()
        if s and pat.match(s) and s not in out:
            out.append(s)
        if len(out) >= most:
            break
    return out


def clean_repo_rule(v: Any) -> Dict[str, Any]:
    v = v if isinstance(v, dict) else {}
    pin = str(v.get("pin") or "").strip().lower()
    if pin and pin != "here" and not _KEY_RE.match(pin):
        pin = ""
    prefer = str(v.get("prefer") or "").strip().lower()
    if prefer and not _KEY_RE.match(prefer):
        prefer = ""
    return {
        "pin": pin,
        "stays": bool(v.get("stays")),
        "gpu": bool(v.get("gpu")),
        "heavy": bool(v.get("heavy")),
        "creds": _str_list(v.get("creds"), _CRED_RE, 10),
        "prefer": prefer,
    }


def _label(v: Any) -> str:
    return re.sub(r"[\x00-\x1f\x7f]", "", str(v or ""))[:40].strip()


def _time(v: Any) -> float:
    try:
        f = float(v) if not isinstance(v, bool) else 0.0
    except (TypeError, ValueError):
        return 0.0
    return f if f == f and 0.0 <= f < 1e11 else 0.0


def clean_target(v: Any) -> Dict[str, bool]:
    v = v if isinstance(v, dict) else {}
    return {"takes": v.get("takes") is True, "always_on": v.get("always_on") is True}


def clean_asked(v: Any) -> Dict[str, Any]:
    v = v if isinstance(v, dict) else {}
    answer = str(v.get("answer") or "").lower()
    answer = answer if answer in ANSWERS else ""
    return {
        "at": _time(v.get("at")),
        "answer": answer,
        "answered_at": _time(v.get("answered_at")) if answer else 0.0,
        "label": _label(v.get("label")),
    }


def _devices(v: Any, fn) -> Dict[str, Any]:
    out: Dict[str, Any] = {}
    for k, x in (v.items() if isinstance(v, dict) else []):
        key = str(k or "").strip().lower()
        if _KEY_RE.match(key) and len(out) < MAX_DEVICES:
            out[key] = fn(x)
    return out


def _repo_key_ok(k: str) -> bool:
    return bool(k) and len(k) <= 300 and "\n" not in k and "@" not in k.split("/", 1)[0]


def clean(doc: Any) -> Dict[str, Any]:
    """Any document → the full, valid shape (bad values become defaults)."""
    doc = doc if isinstance(doc, dict) else {}
    auto = str(doc.get("auto") or "on").lower()
    move = str(doc.get("auto_move") or "ask").lower()
    seat = str(doc.get("seat") or "auto").lower()
    label = _label(doc.get("label"))
    repos: Dict[str, Any] = {}
    raw_repos = doc.get("repos") if isinstance(doc.get("repos"), dict) else {}
    for k, rule in list(raw_repos.items())[:500]:
        key = str(k or "").strip()
        if not _repo_key_ok(key):
            continue
        r = clean_repo_rule(rule)
        if any(r[f] for f in r):
            repos[key] = r
    return {
        "auto": auto if auto in AUTO_MODES else "on",
        "auto_move": move if move in MOVE_MODES else "ask",
        "seat": seat if seat in SEAT_MODES else "auto",
        "label": label,
        "tags": _str_list(doc.get("tags"), _TAG_RE, 20),
        "repos": repos,
        "targets": _devices(doc.get("targets"), clean_target),
        "asked": _devices(doc.get("asked"), clean_asked),
    }


def load() -> Dict[str, Any]:
    """The current document (cached by mtime). Never raises."""
    p = path()
    try:
        mtime = os.path.getmtime(p)
    except OSError:
        mtime = -2.0
    with _LOCK:
        if (
            _CACHE["path"] == p
            and _CACHE["mtime"] == mtime
            and _CACHE["doc"] is not None
        ):
            return json.loads(json.dumps(_CACHE["doc"]))
        doc: Any = {}
        if mtime >= 0:
            try:
                with open(p, encoding="utf-8") as f:
                    doc = json.load(f)
            except (OSError, ValueError):
                doc = {}
        full = clean(doc)
        _CACHE.update(path=p, mtime=mtime, doc=full)
        return json.loads(json.dumps(full))


def save(doc: Dict[str, Any]) -> Dict[str, Any]:
    """Write ``doc`` (cleaned) and return what was stored."""
    from backend.fsutil import atomic_write_json

    full = clean(doc)
    p = path()
    os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
    atomic_write_json(p, full)
    with _LOCK:
        _CACHE.update(path="", mtime=-1.0, doc=None)
    return full


def update(patch: Dict[str, Any]) -> Dict[str, Any]:
    """Merge ``patch`` over the stored document. ``repos`` and ``targets``
    merge per key; a key set to ``null`` is removed (a repo whose rule is
    all-default too). ``asked`` is not set here (:func:`note_asked`,
    :func:`answer`)."""
    with _NOTE_LOCK:  # never drops a question written at the same time
        return _update(patch)


def _update(patch: Dict[str, Any]) -> Dict[str, Any]:
    cur = load()
    patch = patch if isinstance(patch, dict) else {}
    for k in ("auto", "auto_move", "seat", "label", "tags"):
        if k in patch:
            cur[k] = patch[k]
    if isinstance(patch.get("repos"), dict):
        repos = dict(cur.get("repos") or {})
        for key, rule in patch["repos"].items():
            if rule is None:
                repos.pop(str(key), None)
            else:
                repos[str(key)] = rule
        cur["repos"] = repos
    if isinstance(patch.get("targets"), dict):
        targets = dict(cur.get("targets") or {})
        for key, t in patch["targets"].items():
            key = str(key).strip().lower()
            if t is None:
                targets.pop(key, None)
            else:
                targets[key] = dict(targets.get(key) or {}, **clean_target_patch(t))
        cur["targets"] = targets
    return save(cur)


def clean_target_patch(t: Any) -> Dict[str, bool]:
    """The switches ``t`` names (a switch left out stays as it is)."""
    t = t if isinstance(t, dict) else {}
    return {k: t[k] is True for k in ("takes", "always_on") if k in t}


# --------------------------------------------------------------------------- #
# Target devices: "Can take sessions", "Always on", the one-time question
# --------------------------------------------------------------------------- #
def target(device: str) -> Dict[str, bool]:
    """``{"takes", "always_on"}`` for another device (both off when unset)."""
    key = str(device or "").strip().lower()
    return clean_target((load().get("targets") or {}).get(key))


def note_asked(device: str, label: str, now: float) -> bool:
    """Record that the question about ``device`` was asked now. False (and
    nothing written) when it was asked before, or the device's switches were
    already set some other way (Settings): the question is asked once."""
    key = str(device or "").strip().lower()
    if not _KEY_RE.match(key):
        return False
    with _NOTE_LOCK:
        cur = load()
        if key in cur["asked"] or key in cur["targets"]:
            return False
        if len(cur["asked"]) >= MAX_DEVICES:
            return False
        cur["asked"][key] = {"at": now, "answer": "", "label": label}
        save(cur)
        return True


def answer(device: str, yes: bool, now: float) -> Dict[str, Any]:
    """The person's answer to the question about ``device``: stored with
    the question, and it sets "Can take sessions" (Always on stays as it
    is). Returns ``{"asked", "target"}``. Raises KeyError for a device it
    was never asked about."""
    key = str(device or "").strip().lower()
    with _NOTE_LOCK:
        cur = load()
        if key not in cur["asked"]:
            raise KeyError(key)
        a = dict(cur["asked"][key], answer="yes" if yes else "no", answered_at=now)
        cur["asked"][key] = a
        cur["targets"][key] = dict(
            clean_target(cur["targets"].get(key)), takes=bool(yes)
        )
        saved = save(cur)
    return {"asked": saved["asked"][key], "target": saved["targets"][key]}


# --------------------------------------------------------------------------- #
# Starts the gate gave placement that could not go: not offered again for an
# hour (core.placement ``where``), across a restart
# --------------------------------------------------------------------------- #
#: How long a declined start is not offered to another device again.
GATE_DECLINED_S = 3600.0
_GATE_LOCK = threading.Lock()


def gate_path() -> str:
    """``$MINDFLOCK_PLACEMENT_GATE_FILE``, else ``placement_gate.json`` next
    to placement.json (:func:`path`): ``{title: when}``."""
    env = os.environ.get("MINDFLOCK_PLACEMENT_GATE_FILE", "").strip()
    if env:
        return os.path.expanduser(env)
    return os.path.join(os.path.dirname(path()) or ".", "placement_gate.json")


def gate_declined(now: float) -> Dict[str, float]:
    """``{title: when}`` of the starts still not to offer (older ones are
    dropped). A missing or unreadable file reads as empty. Never raises."""
    try:
        with open(gate_path(), encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        doc = {}
    out: Dict[str, float] = {}
    for title, at in (doc.items() if isinstance(doc, dict) else []):
        at = _time(at)
        if title and isinstance(title, str) and now - at < GATE_DECLINED_S:
            out[title] = at
    return out


def save_gate_declined(marks: Dict[str, float], now: float) -> None:
    """Write ``marks`` (dropping the expired). Never raises."""
    from backend.fsutil import atomic_write_json

    keep = {
        str(t): float(at)
        for t, at in (marks or {}).items()
        if t and now - float(at) < GATE_DECLINED_S
    }
    try:
        with _GATE_LOCK:
            p = gate_path()
            os.makedirs(os.path.dirname(p) or ".", exist_ok=True)
            atomic_write_json(p, keep)
    except Exception:  # noqa: BLE001 — the mark is a nicety, never a failure
        pass


def rename_gate_declined(old: str, new: str) -> None:
    """A renamed queued start keeps its mark (core.rename)."""
    import time as _time_mod

    now = _time_mod.time()
    marks = gate_declined(now)
    if old in marks:
        marks[new] = max(marks.pop(old), marks.get(new, 0.0))
        save_gate_declined(marks, now)


def repo_rule(key: str) -> Optional[Dict[str, Any]]:
    """The rule for one repo key, or None."""
    if not key:
        return None
    return (load().get("repos") or {}).get(key)


def repo_key_for_url(url: str) -> str:
    """``host/owner/repo`` for a forge remote URL, ``""`` otherwise. The URL's
    user/token part never survives (``parse_remote`` drops it)."""
    try:
        from backend.session.git import remote_url

        ref = remote_url.parse_remote(str(url or ""))
    except Exception:  # noqa: BLE001
        ref = None
    if ref is None:
        return ""
    host = str(getattr(ref, "host", "") or "").lower()
    owner = str(getattr(ref, "owner", "") or "").lower()
    repo = str(getattr(ref, "repo", "") or "").lower()
    if repo.endswith(".git"):
        repo = repo[:-4]
    if not (host and owner and repo):
        return ""
    return "%s/%s/%s" % (host, owner, repo)


def repo_key_for_path(path_: str) -> str:
    """The repo key of a local folder: its origin's forge key when it has one
    (any remote, ``origin`` first), else ``path:<realpath>``. ``""`` for a
    blank path. Blocking (git config read)."""
    p = str(path_ or "").strip()
    if not p:
        return ""
    try:
        full = os.path.realpath(os.path.expanduser(p))
    except (OSError, ValueError):
        return ""
    try:
        from backend.web.core.repo_picker import _remote_urls

        remotes = _remote_urls(full)
    except Exception:  # noqa: BLE001
        remotes = []
    remotes.sort(key=lambda r: r[0] != "origin")
    for _name, url in remotes:
        key = repo_key_for_url(url)
        if key:
            return key
    return "path:" + full
