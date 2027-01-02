"""Tickets and epics in projects (w200; docs/web-api.md "Projects").

A project can be made from a ticket or an epic, on any ticket source
(Shortcut, Jira, Linear, GitHub Issues, Asana; epics where the source reads
them). An epic becomes one project whose tickets are its stories. A
project keeps its tickets in its own synced field ``tickets``::

    {slug: {"name", "url", "source", "id", "done"}}

and their slugs in ``links.tickets`` too: a session whose branch carries a
slug (a ticket's session starts on ``feature/<slug>/…``) joins that
project by itself (``core.projects.memberships``). A ticket counts as done
when its source said so when it was read, or when a session of it merged.
The row counts them ("3 of 7 tickets done", ``core.project_rows``).

This module never imports ``core.projects`` at import time (that module
imports this one): the functions that change the store import it inside.
"""

from __future__ import annotations

import re
import time
from typing import Dict, List, Optional

#: Tickets one project keeps (an epic's stories included).
MAX_TICKETS = 200

_SLUG_RX = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.#-]{0,79}$")
_URL_RX = re.compile(r"^https?://[^\s]{1,500}$")


class TicketError(Exception):
    def __init__(self, msg: str, status: int = 400, code: str = "bad_ticket"):
        super().__init__(msg)
        self.status = status
        self.code = code


def _clean(v: object, n: int) -> str:
    return " ".join(str(v or "").split())[:n]


def slug_of(v: object) -> str:
    """A ticket's slug as a project keeps it ("sc-123", "eng-42"), or ""."""
    s = _clean(v, 80).lower()
    return s if _SLUG_RX.match(s) else ""


def norm(raw: object) -> Dict[str, dict]:
    """The ``tickets`` field as the store keeps it (bad entries dropped)."""
    out: Dict[str, dict] = {}
    if not isinstance(raw, dict):
        return out
    for k, t in raw.items():
        slug = slug_of(k)
        if not slug or not isinstance(t, dict) or len(out) >= MAX_TICKETS:
            continue
        url = _clean(t.get("url"), 500)
        out[slug] = {
            "name": _clean(t.get("name"), 200) or slug,
            "url": url if _URL_RX.match(url) else "",
            "source": _clean(t.get("source"), 60),
            "id": _clean(t.get("id"), 60),
            "done": bool(t.get("done")),
        }
    return out


def in_branch(slug: str, branch: str) -> bool:
    """``slug`` is a whole token of ``branch``: "sc-12" is in
    "feature/sc-12/fix" and not in "feature/sc-123/fix"."""
    slug, branch = str(slug or "").lower(), str(branch or "").lower()
    if not slug or not branch:
        return False
    return (
        re.search(r"(?<![a-z0-9])%s(?![a-z0-9])" % re.escape(slug), branch) is not None
    )


def counts(p: dict, facts: List[dict]) -> Optional[dict]:
    """``{"done", "of"}`` for a project with tickets, else None."""
    info = p.get("tickets") or {}
    if not info:
        return None
    done = 0
    for slug, t in info.items():
        if t.get("done") or any(
            f.get("merged_at") and in_branch(slug, f.get("branch") or "") for f in facts
        ):
            done += 1
    return {"done": done, "of": len(info)}


def tied(p: dict, facts: List[dict]) -> List[dict]:
    """Its tickets for the page: ``[{id, name, url, done}]``, open first."""
    out = []
    for slug, t in (p.get("tickets") or {}).items():
        done = bool(t.get("done")) or any(
            f.get("merged_at") and in_branch(slug, f.get("branch") or "") for f in facts
        )
        out.append({"id": slug, "name": t["name"], "url": t["url"], "done": done})
    out.sort(key=lambda x: x["done"])
    return out


def _ticket(source: str, tid: str, slug: str, name: str, url: str, done: bool):
    slug = slug_of(slug) or slug_of(tid)
    if not slug:
        raise TicketError("That ticket has no id MindFlock can use.", 400)
    return (
        slug,
        norm(
            {
                slug: {
                    "name": name,
                    "url": url,
                    "source": source,
                    "id": tid,
                    "done": done,
                }
            }
        )[slug],
    )


def _make(name: str, tickets: Dict[str, dict], extra_links: List[str]) -> str:
    """A kept project named ``name`` holding ``tickets`` → its id. A project
    that already holds the first of them is answered instead (no twice)."""
    from backend.web.core import projects as P

    first = next(iter(tickets), "")
    for pid, p in P.projects().items():
        if first and first in (p.get("tickets") or {}):
            return pid
    pid = P.new_project_id()
    now = time.time()
    links = list(tickets) + [s for s in extra_links if s and s not in tickets]

    def apply(data: dict) -> None:
        if len(data["projects"]) >= P.MAX_PROJECTS:
            raise P.ProjectError(
                "There are already %d projects; delete one first." % P.MAX_PROJECTS,
                409,
                "too_many",
            )
        data["projects"][pid] = P._norm_project(
            pid,
            {
                "name": name,
                "made": {"at": now, "from": "ticket"},
                "links": {"tickets": links[: P.MAX_LINKS]},
                "tickets": tickets,
            },
        )

    P._mutate(apply)
    P._changed([pid])
    return pid


def from_ticket(
    source: str,
    tid: str,
    slug: str = "",
    name: str = "",
    url: str = "",
    done: bool = False,
) -> str:
    """ "New project from a ticket": the ticket as Intake listed it (the page
    sends the row it shows) → the project's id."""
    slug, t = _ticket(source, tid, slug, name, url, done)
    return _make(t["name"], {slug: t}, [])


async def from_epic(source: str, epic_id: str) -> str:
    """ "New project from an epic": its stories become the project's tickets
    (read from the source now) → the project's id."""
    from backend.web.core import epic_start as E

    src, provider = E._source(source)
    if src is None:
        raise TicketError("No ticket source %r reads epics." % source, 404, "no_source")
    eid = str(epic_id or "").strip().lstrip("#")
    if not eid.isdigit():
        raise TicketError("An epic's id is a number.", 400)
    try:
        detail = await provider.epic_detail(eid)
    except Exception as err:  # noqa: BLE001 — the source's own words
        raise TicketError(
            "Couldn't read epic %s: %s" % (eid, err), 502, "source_failed"
        )
    tickets: Dict[str, dict] = {}
    for st in detail.get("stories") or []:
        slug = slug_of(st.get("slug")) or slug_of(st.get("id"))
        if slug and len(tickets) < MAX_TICKETS:
            tickets[slug] = norm(
                {
                    slug: {
                        "name": st.get("name"),
                        "url": st.get("url"),
                        "source": source,
                        "id": st.get("id"),
                        "done": st.get("state_type") == "done",
                    }
                }
            )[slug]
    name = _clean(detail.get("name"), 120) or "Epic %s" % eid
    if not tickets:
        raise TicketError("Epic %s has no tickets in it." % eid, 409, "empty_epic")
    # The epic's lead session works on feature/<epic slug>/…: it joins too.
    return _make(name, tickets, [E.title_for(provider, eid).lower()])


def add(pid: str, ref: dict) -> None:
    """ "Add a ticket…" from a project's menu: ``ref`` is a ticket row
    (``{source, id, slug, name, url}``) or just its id ("SC-123")."""
    from backend.web.core import projects as P

    slug, t = _ticket(
        _clean(ref.get("source"), 60),
        _clean(ref.get("id"), 60),
        _clean(ref.get("slug"), 80),
        _clean(ref.get("name"), 200),
        _clean(ref.get("url"), 500),
        bool(ref.get("done")),
    )

    def apply(data: dict) -> None:
        p = data["projects"].get(pid)
        if p is None or pid in data["gone"]:
            raise P.ProjectError("No such project.", 404, "no_project")
        have = dict(p.get("tickets") or {})
        if len(have) >= MAX_TICKETS and slug not in have:
            raise P.ProjectError(
                "A project keeps at most %d tickets." % MAX_TICKETS, 409, "too_many"
            )
        have[slug] = t
        links = dict(p["links"])
        links["tickets"] = list(
            dict.fromkeys(list(links.get("tickets") or []) + [slug])
        )[: P.MAX_LINKS]
        data["projects"][pid] = P._norm_project(pid, dict(p, tickets=have, links=links))

    P._mutate(apply)
    P._changed([pid])


def remove(pid: str, slug: str) -> None:
    """A ticket out of a project (its sessions stay where they are)."""
    from backend.web.core import projects as P

    slug = slug_of(slug)

    def apply(data: dict) -> None:
        p = data["projects"].get(pid)
        if p is None or pid in data["gone"]:
            raise P.ProjectError("No such project.", 404, "no_project")
        have = {k: v for k, v in (p.get("tickets") or {}).items() if k != slug}
        links = dict(p["links"])
        links["tickets"] = [x for x in links.get("tickets") or [] if x.lower() != slug]
        data["projects"][pid] = P._norm_project(pid, dict(p, tickets=have, links=links))

    P._mutate(apply)
    P._changed([pid])
