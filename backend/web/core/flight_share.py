"""Saved routes as a file: export the ones you made, import somebody else's.

A route file is plain JSON::

    {"mindflock_routes": 1, "exported_by": "<version>", "routes": [Route, ...]}

where a ``Route`` is a saved plan (docs/flights.md) with everything that
belongs to one machine left out:

* ``id`` / ``builtin`` / ``updated``: the store assigns them on import.
* ``trigger.token``: a webhook URL is a secret; an imported route mints its own.
* ``trigger.repo`` and a local ``session.repo_path``: a path on the exporting
  machine (a clone URL stays: it means the same thing everywhere).
* ``trigger.schedule.precheck``: a shell command that would run unattended.

The file is self-contained, so a team can keep its routes wherever it keeps
anything else it shares: a repository, a gist, a web page. :func:`fetch_file`
reads one from an ``https`` link.

Importing never starts anything by itself: a schedule arrives paused, and a
route that fired on a repository's default branch (``main_push`` /
``main_red``) arrives as a manual one, because the repository it watched is
not in the file. Each change is named in the route's ``notes``.

Steps are kept as written, and are checked by the same strict
:func:`flights.normalize_plan` a save runs, so a file that names a stop this
build does not have is refused for that route with the sentence a save gives.
"""

from __future__ import annotations

import copy
import ipaddress
import json
import re
import socket
import urllib.error
import urllib.parse
import urllib.request
from typing import List, Optional, Tuple

from backend.web.core import flights as _flights

#: The file's format number (the ``mindflock_routes`` key).
FORMAT = 1
#: Routes one file may carry.
MAX_ROUTES = 100
#: The name a browser saves an export under: ``<slug>.mindflock-route.json``.
FILE_SUFFIX = ".mindflock-route.json"

_URL_RE = re.compile(r"^(?:[a-z][a-z0-9+.-]*://|[\w.-]+@[\w.-]+:)", re.I)


def _is_url(path: str) -> bool:
    return bool(_URL_RE.match(path or ""))


def portable(plan: dict) -> dict:
    """``plan`` as it goes into a file (see the module docstring)."""
    trig = plan.get("trigger") or {}
    sched = trig.get("schedule")
    if isinstance(sched, dict):
        sched = {k: v for k, v in sched.items() if k not in ("precheck", "paused")}
    sess = plan.get("session") or {}
    repo = str(sess.get("repo_path") or "")
    return {
        "name": str(plan.get("name") or ""),
        "description": str(plan.get("description") or ""),
        "trigger": {
            "kind": str(trig.get("kind") or "manual"),
            "schedule": sched or None,
            "quiet_minutes": trig.get("quiet_minutes", _flights.TRIGGER_QUIET_MINUTES),
        },
        "session": {
            "repo_path": repo if _is_url(repo) else "",
            "program": str(sess.get("program") or ""),
            "model": str(sess.get("model") or ""),
            "in_place": bool(sess.get("in_place")),
        },
        "steps": copy.deepcopy(plan.get("steps") or []),
    }


def export_file(plan_ids: Optional[List[str]] = None) -> dict:
    """The route file for ``plan_ids`` (in that order), or for every route the
    person made when none is named. An unknown id raises ``FlightError`` 404;
    nothing to export raises ``FlightError`` 400."""
    from backend import __version__

    if plan_ids:
        plans = []
        for pid in plan_ids:
            plan = _flights.get_plan(pid)
            if plan is None:
                raise _flights.FlightError(
                    "unknown_plan", 404, "no such saved route: %s" % pid
                )
            plans.append(plan)
    else:
        plans = [p for p in _flights.list_plans() if not p.get("builtin")]
        if not plans:
            raise _flights.FlightError(
                "nothing_to_export", 400, "there are no saved routes of your own yet"
            )
    return {
        "mindflock_routes": FORMAT,
        "exported_by": __version__,
        "routes": [portable(p) for p in plans],
    }


def file_name(doc: dict) -> str:
    """What to call the file: the route's name when it holds one, else
    ``mindflock-routes``."""
    routes = doc.get("routes") or []
    stem = "mindflock-routes"
    if len(routes) == 1:
        slug = re.sub(r"[^a-z0-9]+", "-", str(routes[0].get("name") or "").lower())
        stem = slug.strip("-")[:60] or "route"
    return stem + FILE_SUFFIX


def routes_of(doc) -> List[dict]:
    """The routes a file holds. Accepts the file as exported, a bare list of
    routes, or one route by itself (somebody pasting a single plan). Raises
    :class:`flights.PlanError` when it is none of those."""
    if isinstance(doc, dict) and "routes" in doc:
        version = doc.get("mindflock_routes", FORMAT)
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise _flights.PlanError("this is not a MindFlock route file", "")
        if version > FORMAT:
            raise _flights.PlanError(
                "this route file was made by a newer MindFlock; update to import it",
                "",
            )
        routes = doc.get("routes")
    elif isinstance(doc, dict) and "steps" in doc:
        routes = [doc]
    else:
        routes = doc
    if not isinstance(routes, list) or not routes:
        raise _flights.PlanError("this is not a MindFlock route file", "")
    if len(routes) > MAX_ROUTES:
        raise _flights.PlanError(
            "a route file holds at most %d routes" % MAX_ROUTES, ""
        )
    return routes


def _incoming(raw: dict) -> Tuple[dict, List[str]]:
    """One route from a file as a plan to save, plus what was changed on the
    way in (sentences for the person)."""
    notes: List[str] = []
    trig = raw.get("trigger") if isinstance(raw.get("trigger"), dict) else {}
    kind = str(trig.get("kind") or "manual").strip().lower()
    sched = trig.get("schedule") if isinstance(trig.get("schedule"), dict) else None
    paused = False
    if kind in _flights.MAIN_TRIGGERS:
        kind = "manual"
        notes.append(
            "It watched a repository's default branch; pick the repository "
            "under What starts it to turn that back on."
        )
    if sched:
        if sched.get("precheck"):
            notes.append("Its schedule's precheck command was left out.")
        sched = {k: v for k, v in sched.items() if k != "precheck"}
        if kind == "schedule":
            paused = True
            notes.append("Its schedule is paused until you turn it on.")
    sess = raw.get("session") if isinstance(raw.get("session"), dict) else {}
    repo = str(sess.get("repo_path") or "")
    if repo and not _is_url(repo):
        repo = ""
        notes.append("Its folder was a path on another machine and was left out.")
    plan = {
        "name": raw.get("name"),
        "description": raw.get("description"),
        "trigger": {
            "kind": kind,
            "schedule": sched,
            "paused": paused,
            "quiet_minutes": trig.get("quiet_minutes"),
        },
        "session": dict(sess, repo_path=repo),
        "steps": raw.get("steps"),
    }
    return plan, notes


def _free_name(name: str, taken: set) -> str:
    """``name``, or ``name (imported)`` / ``(imported 2)`` when it is taken."""
    if name.casefold() not in taken:
        return name
    n = 1
    while True:
        tail = " (imported)" if n == 1 else " (imported %d)" % n
        cand = name[: 120 - len(tail)] + tail
        if cand.casefold() not in taken:
            return cand
        n += 1


def import_file(doc) -> dict:
    """Save every route in ``doc`` as a new saved route. Returns ``{"plans":
    [Plan + "notes"], "errors": [{"name", "error", "field"}]}``: a route that
    does not pass the save check is skipped and named, the rest are kept.
    Raises :class:`flights.PlanError` when ``doc`` is not a route file."""
    routes = routes_of(doc)
    taken = {str(p.get("name") or "").casefold() for p in _flights.list_plans()}
    plans: List[dict] = []
    errors: List[dict] = []
    for i, raw in enumerate(routes):
        label = "route %d" % (i + 1)
        if not isinstance(raw, dict):
            errors.append({"name": label, "error": "not a route", "field": ""})
            continue
        label = str(raw.get("name") or label)[:120]
        plan, notes = _incoming(raw)
        try:
            # Checked first so the name it is saved under is the cleaned one.
            checked = _flights.normalize_plan(plan, strict=True)
            if not checked["steps"]:
                raise _flights.PlanError("a route needs at least one stop", "steps")
            name = _free_name(checked["name"], taken)
            if name != checked["name"]:
                notes.append("You already have “%s”." % checked["name"])
            saved = _flights.save_plan(dict(plan, name=name))
        except _flights.PlanError as err:
            errors.append({"name": label, "error": err.message, "field": err.field})
            continue
        taken.add(name.casefold())
        plans.append(dict(saved, notes=notes))
    return {"plans": plans, "errors": errors}


# --------------------------------------------------------------------------- #
# A route file behind a link
# --------------------------------------------------------------------------- #
#: The most a route file behind a link may weigh.
MAX_BYTES = 2 * 1024 * 1024
FETCH_TIMEOUT_S = 15.0
_MAX_REDIRECTS = 5


def raw_link(url: str) -> str:
    """``url`` as the address of the file itself: a GitHub page for a file
    (``github.com/<o>/<r>/blob/<ref>/<path>``) is its raw address, since the
    page a person copies from the browser is HTML."""
    m = re.match(r"^https://github\.com/([^/]+)/([^/]+)/blob/(.+)$", url)
    if m:
        return "https://raw.githubusercontent.com/%s/%s/%s" % m.groups()
    return url


def check_link(url: str) -> str:
    """``url`` if it is an ``https`` address on the public internet, else
    :class:`flights.PlanError`. Every address the host resolves to must be
    public: a link must not make this machine read from itself or its LAN."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        raise _flights.PlanError("a route link starts with https://", "url")
    if parts.username or parts.password:
        raise _flights.PlanError("a route link can't carry a password", "url")
    try:
        infos = socket.getaddrinfo(parts.hostname, parts.port or 443)
    except OSError:
        raise _flights.PlanError("can't find %s" % parts.hostname, "url")
    for info in infos:
        if not ipaddress.ip_address(info[4][0].split("%")[0]).is_global:
            raise _flights.PlanError(
                "a route link must be on the public internet", "url"
            )
    return url


class _CheckedRedirects(urllib.request.HTTPRedirectHandler):
    max_redirections = _MAX_REDIRECTS

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_link(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch_file(url: str):
    """The route file at ``url``, decoded. Raises :class:`flights.PlanError`
    (``field`` ``"url"``) for a link that is refused, unreachable, too big or
    not JSON. Blocking; call it from a thread."""
    url = check_link(raw_link(str(url or "").strip()))
    opener = urllib.request.build_opener(_CheckedRedirects)
    req = urllib.request.Request(
        url,
        headers={"Accept": "application/json, text/plain", "User-Agent": "mindflock"},
    )
    try:
        with opener.open(req, timeout=FETCH_TIMEOUT_S) as resp:
            body = resp.read(MAX_BYTES + 1)
    except _flights.PlanError:
        raise
    except urllib.error.HTTPError as err:
        raise _flights.PlanError("the link answered %d" % err.code, "url")
    except (OSError, ValueError) as err:
        raise _flights.PlanError("can't read the link (%s)" % err, "url")
    if len(body) > MAX_BYTES:
        raise _flights.PlanError("that file is too big to be a route file", "url")
    try:
        return json.loads(body.decode("utf-8"))
    except ValueError:
        raise _flights.PlanError(
            "the link is not a MindFlock route file (it is not JSON)", "url"
        )
