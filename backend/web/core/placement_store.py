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

_LOCK = threading.Lock()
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


def _repo_key_ok(k: str) -> bool:
    return bool(k) and len(k) <= 300 and "\n" not in k and "@" not in k.split("/", 1)[0]


def clean(doc: Any) -> Dict[str, Any]:
    """Any document → the full, valid shape (bad values become defaults)."""
    doc = doc if isinstance(doc, dict) else {}
    auto = str(doc.get("auto") or "on").lower()
    move = str(doc.get("auto_move") or "ask").lower()
    seat = str(doc.get("seat") or "auto").lower()
    label = re.sub(r"[\x00-\x1f\x7f]", "", str(doc.get("label") or ""))[:40].strip()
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
    """Merge ``patch`` over the stored document. ``repos`` merges per key; a
    repo whose rule is ``null`` (or all-default) is removed."""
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
    return save(cur)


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
