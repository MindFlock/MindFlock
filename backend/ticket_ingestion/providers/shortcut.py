"""Shortcut provider — the original ingestion source, now behind the interface.

Wraps Shortcut's REST API (``/stories/search`` + per-story hydration) and its
attachment auth (``Shortcut-Token`` header for Shortcut-hosted files). The
parsing helpers here are the exact rules the pipeline always used, so existing
behaviour and tests are preserved byte-for-byte.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import datetime
from typing import Any, Optional

import aiohttp
from yarl import URL

from backend.ticket_ingestion.models import Attachment, Ticket
from backend.ticket_ingestion.providers.base import (
    HTTP_TIMEOUT,
    ProviderError,
    TicketNotFound,
    TicketProvider,
    extract_link_attachments,
    has_ingest_label,
    ingest_label_list,
    ingests_any_assignee,
    parse_acceptance_criteria,
    parse_iso8601,
    workflow_state_list,
)

_logger = logging.getLogger(__name__)

# Alias the shared request budget so the many _HTTP_TIMEOUT call sites here
# keep working; the value is defined once in providers/base.py.
_HTTP_TIMEOUT = HTTP_TIMEOUT
_SHORTCUT_API_BASE = "https://api.app.shortcut.com/api/v3"

# An epic's legacy ``state`` → its state type, for an ``epic_state_id`` the
# epic workflow didn't name (list_epics).
_LEGACY_EPIC_STATE_TYPE = {
    "to do": "unstarted",
    "in progress": "started",
    "done": "done",
}

# Per-story hydration retry (429/5xx/network are usually transient; a silent
# slim fallback loses the description the prompt is built from).
_HYDRATE_ATTEMPTS = 3
_HYDRATE_INITIAL_BACKOFF = 1.0
_HYDRATE_MAX_RETRY_AFTER = 30.0

# Shortcut-hosted file URLs need the Shortcut-Token header to download.
_SHORTCUT_HOSTS = (
    "api.app.shortcut.com",
    "files.shortcut.com",
    "app.shortcut.com",
)


def _is_shortcut_hosted(url: str) -> bool:
    """Whether ``url`` really is on Shortcut's own hosts (over https, its
    host compared whole): only then does it get the API token. Anyone who can
    write a story's text chooses the link, so the names appearing elsewhere
    in it (``https://evil.example/a.png?x=app.shortcut.com``) mean nothing."""
    try:
        parts = URL(url)  # as the download reads it
        if parts.scheme != "https" or parts.port != 443 or parts.user or parts.password:
            return False
        host = (parts.host or "").rstrip(".").lower()
    except ValueError:
        return False
    # media.app.shortcut.com serves the files a story carries.
    return host in _SHORTCUT_HOSTS or host.endswith(".app.shortcut.com")


def _extract_comments(data: dict[str, Any]) -> list[str]:
    raw = data.get("comments") or []
    if not isinstance(raw, list):
        return []
    out: list[str] = []
    for c in raw:
        if not isinstance(c, dict):
            continue
        text = (c.get("text") or "").strip()
        if not text:
            continue
        author = c.get("author_id") or "unknown"
        created = c.get("created_at") or ""
        out.append(f"[{created} by {author}] {text}")
    return out


def _extract_attachments(data: dict[str, Any], token: str) -> list[Attachment]:
    """Attached files on the story plus file/image links in its text."""
    attachments: list[Attachment] = []
    seen_urls: set[str] = set()

    def hosted_headers(_url: str) -> dict[str, str]:
        return {"Shortcut-Token": token} if token else {}

    for raw_file in data.get("files") or []:
        if not isinstance(raw_file, dict):
            continue
        url = raw_file.get("url") or ""
        if not url or url in seen_urls:
            continue
        seen_urls.add(url)
        hosted = _is_shortcut_hosted(url)
        attachments.append(
            Attachment(
                name=raw_file.get("name") or f"file-{raw_file.get('id', 'unknown')}",
                url=url,
                content_type=raw_file.get("content_type"),
                auth_headers=hosted_headers(url) if hosted else {},
            )
        )

    text_blobs = [data.get("description") or ""]
    for c in data.get("comments") or []:
        if isinstance(c, dict):
            text_blobs.append(c.get("text") or "")

    attachments.extend(
        extract_link_attachments(
            text_blobs,
            seen_urls=seen_urls,
            is_hosted=_is_shortcut_hosted,
            hosted_headers=hosted_headers,
        )
    )
    return attachments


def _label_names(data: dict[str, Any]) -> list[str]:
    """Label names off a story (full or slim — both carry ``labels``)."""
    return [
        str(lab.get("name") or "")
        for lab in data.get("labels") or []
        if isinstance(lab, dict) and lab.get("name")
    ]


def story_from_api_response(data: dict[str, Any], token: str = "") -> Ticket:
    """Build a :class:`Ticket` from a Shortcut story JSON object."""
    description = data.get("description") or ""
    story_id = int(data["id"])
    return Ticket(
        id=story_id,
        name=data.get("name", "") or "",
        description=description,
        acceptance_criteria=parse_acceptance_criteria(description),
        owner_ids=list(data.get("owner_ids", []) or []),
        app_url=data.get("app_url", "") or "",
        created_at=parse_iso8601(data.get("created_at") or "1970-01-01T00:00:00Z"),
        comments=_extract_comments(data),
        attachments=_extract_attachments(data, token),
        provider="shortcut",
        slug=f"sc-{story_id}",
        source_label="Shortcut",
        labels=_label_names(data),
        state_id=str(data.get("workflow_state_id") or ""),
    )


class ShortcutProvider(TicketProvider):
    name = "shortcut"
    label = "Shortcut"
    slug_prefix = "sc"

    def _headers(self) -> dict[str, str]:
        return {"Shortcut-Token": self.cfg.api_token}

    def _finalize(self, t: Ticket) -> Ticket:
        """Stamp the per-source slug prefix + label (supports multiple Shortcut
        sources with distinct ids)."""
        t.slug = self.make_slug(t.id)
        t.source_label = self.label
        return t

    async def _search_stories(self, body: dict) -> list:
        """One POST /stories/search call, returning the raw story list —
        archived stories excluded.

        ``/stories/search`` returns archived stories, which Shortcut's own
        boards hide. Listing them puts rows in the panel that cannot be found
        in Shortcut (six of the ten in one "Unscheduled" bucket, on the
        author's workspace) and, worse, leaves the backfill scanner free to
        start work on a story that was archived precisely to stop it.
        ``archived`` is absent from hand-built payloads in tests; missing reads
        as live, which is the safe direction — it only ever lists more.
        """
        url = f"{_SHORTCUT_API_BASE}/stories/search"
        async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
            async with session.post(url, json=body, headers=self._headers()) as resp:
                if resp.status not in (200, 201):
                    text = await resp.text()
                    raise aiohttp.ClientError(
                        f"Shortcut API returned {resp.status}: {text[:200]}"
                    )
                data = await resp.json()
        if not isinstance(data, list):
            return []
        return [s for s in data if not (isinstance(s, dict) and s.get("archived"))]

    async def _archived_epic_ids(self) -> set:
        """The ids of archived epics.

        Archiving an epic takes its stories off Shortcut's boards without
        touching each story's own ``archived`` flag, so the story-level filter
        above is not the whole rule — a live story under a long-finished epic
        is just as invisible in Shortcut as an archived one.

        One extra call per search, and best-effort: a failure costs the filter,
        never the tickets. Deliberately NOT cached on the adapter —
        :class:`BackfillScanner` and :class:`PipelineOrchestrator` each hold one
        for the life of the process, so a set cached here would never notice an
        epic being un-archived and would hide those stories forever.
        """
        url = f"{_SHORTCUT_API_BASE}/epics?includes_description=false"
        try:
            async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
                async with session.get(url, headers=self._headers()) as resp:
                    if resp.status != 200:
                        return set()
                    data = await resp.json()
        except Exception as err:  # noqa: BLE001 — network / token
            _logger.warning("Could not resolve archived Shortcut epics: %s", err)
            return set()
        return {
            e["id"]
            for e in (data if isinstance(data, list) else [])
            if isinstance(e, dict) and e.get("archived") and e.get("id") is not None
        }

    async def _drop_archived_epic_stories(self, rows: list) -> list:
        """``rows`` minus the stories belonging to an archived epic.

        Skips the ``/epics`` call entirely when no row carries an ``epic_id``,
        so the common case (and every test with hand-built stories) costs
        nothing."""
        if not any(isinstance(r, dict) and r.get("epic_id") for r in rows):
            return rows
        archived = await self._archived_epic_ids()
        if not archived:
            return rows
        return [
            r
            for r in rows
            if not (isinstance(r, dict) and r.get("epic_id") in archived)
        ]

    def _ingest_state_ids(self) -> list[int]:
        """The configured ingest filter as Shortcut state ids. One or several
        comma-separated ids in ``workflow_state`` (the Settings picker writes
        the joined form); the typed integer field is the legacy fallback."""
        states = workflow_state_list(self.cfg)
        if not states and self.cfg.workflow_state_id is not None:
            states = [str(self.cfg.workflow_state_id)]
        out: list[int] = []
        for s in states:
            try:
                out.append(int(s))
            except ValueError:
                _logger.warning("Ignoring non-numeric Shortcut workflow_state %r", s)
        return out

    async def _canonical_labels(self) -> list[str]:
        """The configured ingest labels, spelled the way the workspace spells
        them.

        ``label_name`` on ``/stories/search`` matches a label's exact name, and
        the setting is typed by hand — "Brainflight" against a "brainflight"
        label would quietly match nothing, forever. One ``/labels`` call
        resolves each name case-insensitively; best-effort, so a failure (or a
        label that doesn't exist yet) searches the name as typed.
        """
        wanted = ingest_label_list(self.cfg)
        if not wanted:
            return []
        url = f"{_SHORTCUT_API_BASE}/labels?slim=true"
        try:
            async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
                async with session.get(url, headers=self._headers()) as resp:
                    data = await resp.json() if resp.status == 200 else []
        except Exception as err:  # noqa: BLE001 — network / token
            _logger.warning("Could not resolve Shortcut labels: %s", err)
            data = []
        by_fold = {
            str(lab["name"]).casefold(): str(lab["name"])
            for lab in (data if isinstance(data, list) else [])
            if isinstance(lab, dict) and lab.get("name")
        }
        return [by_fold.get(w.casefold(), w) for w in wanted]

    async def _search_filtered(self, base_body: dict) -> list:
        """``base_body`` searched across the source's ingest filters, raw rows
        concatenated and de-duped.

        The search endpoint takes ONE ``workflow_state_id`` and ONE
        ``label_name``, so several configured states and labels mean one search
        per (state, label) pair. Rows are then re-checked against the label
        filter client-side — a net under the server-side one, so a search that
        ever ignored ``label_name`` would fail narrow rather than ingest every
        story on the board. No filters at all = the single ``base_body``
        search, byte-identical to the historic request.
        """
        state_ids: list = self._ingest_state_ids() or [None]
        labels = await self._canonical_labels()
        data: list = []
        seen_ids: set = set()
        for sid in state_ids:
            for name in labels or [None]:
                body = dict(base_body)
                if sid is not None:
                    body["workflow_state_id"] = sid
                if name is not None:
                    body["label_name"] = name
                for item in await self._search_stories(body):
                    key = item.get("id") if isinstance(item, dict) else None
                    if key in seen_ids:
                        continue
                    seen_ids.add(key)
                    data.append(item)
        if labels:
            data = [
                r
                for r in data
                if isinstance(r, dict) and has_ingest_label(_label_names(r), labels)
            ]
        return data

    async def search_assigned(self, since: datetime) -> list[Ticket]:
        base_body: dict = {"updated_at_start": since.isoformat()}
        # "anyone" drops the owner filter so the state / label filters alone
        # decide what gets picked up — a QA queue's stories are assigned to
        # whoever wrote the code. `ingests_any_assignee` guarantees one exists.
        if not ingests_any_assignee(self.cfg):
            base_body["owner_id"] = self.cfg.member_id
        data = await self._search_filtered(base_body)
        data = await self._drop_archived_epic_stories(data)
        # /stories/search returns StorySlim (no description). Hydrate each by id.
        slim = [story_from_api_response(item, self.cfg.api_token) for item in data]
        full: list[Ticket] = []
        async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
            for s in slim:
                full_data = await self._hydrate_story(session, s.id)
                if full_data is None:
                    # Last resort after retries: slim data (empty description).
                    full.append(self._finalize(s))
                    continue
                full.append(
                    self._finalize(
                        story_from_api_response(full_data, self.cfg.api_token)
                    )
                )
        return full

    async def search_assigned_all(self) -> list[Ticket]:
        """Every story currently assigned to the member, across ALL workflow
        states (the source's ``workflow_state`` ingest filter is deliberately
        not applied — unless the source ingests any assignee, where that filter
        is the only bound there is) and with no age cutoff. Slim data only — the panel needs
        id/name/url/state, and hydrating hundreds of stories one-by-one would
        hammer the API; the force-start path re-fetches the full story anyway.
        ``Ticket.state`` carries the workflow-state name (bucket)."""
        # Single source of the endpoint/accepted-status/error format (the guard
        # is redundant: _search_stories already returns [] for a non-list body).
        if ingests_any_assignee(self.cfg):
            # Nothing scopes an any-assignee search but the state / label
            # filters, so the panel keeps them — dropping them here (as the
            # assigned-to-me listing does, to show every bucket) would ask for
            # the whole organization. `ingests_any_assignee` guarantees one.
            data = await self._search_filtered({})
        else:
            data = await self._search_stories({"owner_id": self.cfg.member_id})
        data = await self._drop_archived_epic_stories(data)
        # Workflow-state id -> display name (bucket). Best-effort: an error
        # here degrades to unlabeled buckets, never an empty panel.
        try:
            state_names = {s["id"]: s["name"] for s in await self.list_states()}
        except Exception as err:  # noqa: BLE001
            _logger.warning("Could not resolve Shortcut workflow states: %s", err)
            state_names = {}
        member_names = await self._member_names()
        out: list[Ticket] = []
        for item in data:
            if not isinstance(item, dict):
                continue
            t = self._finalize(story_from_api_response(item, self.cfg.api_token))
            sid = item.get("workflow_state_id")
            t.state = state_names.get(str(sid), "") if sid is not None else ""
            t.owner_names = [member_names[o] for o in t.owner_ids if o in member_names]
            out.append(t)
        return out

    async def _member_names(self) -> dict[str, str]:
        """Member UUID -> display name, for the panel's assignee column.

        Slim stories carry owner UUIDs only, so a listing scoped to "anyone"
        would otherwise show a queue of other people's work with nobody's name
        on it. One extra call per listing, and best-effort: a failure costs the
        names, never the tickets."""
        url = f"{_SHORTCUT_API_BASE}/members"
        try:
            async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
                async with session.get(url, headers=self._headers()) as resp:
                    if resp.status != 200:
                        return {}
                    data = await resp.json()
        except Exception as err:  # noqa: BLE001
            _logger.warning("Could not resolve Shortcut member names: %s", err)
            return {}
        names: dict[str, str] = {}
        for m in data if isinstance(data, list) else []:
            profile = (m.get("profile") or {}) if isinstance(m, dict) else {}
            name = profile.get("name") or profile.get("mention_name") or ""
            if m.get("id") and name:
                names[str(m["id"])] = str(name)
        return names

    async def _hydrate_story(
        self, session: aiohttp.ClientSession, story_id: int | str
    ) -> dict | None:
        """Fetch the full story, retrying transient failures (429/5xx/network)
        with short exponential backoff — honoring Retry-After when present —
        before letting the caller fall back to slim data with a warning."""
        detail_url = f"{_SHORTCUT_API_BASE}/stories/{story_id}"
        backoff = _HYDRATE_INITIAL_BACKOFF
        for attempt in range(1, _HYDRATE_ATTEMPTS + 1):
            status: int | str
            try:
                async with session.get(detail_url, headers=self._headers()) as resp:
                    status = resp.status
                    if resp.status == 200:
                        return await resp.json()
                    retryable = resp.status == 429 or resp.status >= 500
                    delay = backoff
                    retry_after = resp.headers.get("Retry-After")
                    if retry_after:
                        try:
                            delay = min(float(retry_after), _HYDRATE_MAX_RETRY_AFTER)
                        except ValueError:
                            pass
            except (aiohttp.ClientError, asyncio.TimeoutError) as e:
                status = f"error: {e}"
                retryable = True
                delay = backoff
            if not retryable or attempt == _HYDRATE_ATTEMPTS:
                break
            _logger.warning(
                "Fetching full story %s failed (%s); retrying in %.1fs "
                "(attempt %d/%d)",
                story_id,
                status,
                delay,
                attempt,
                _HYDRATE_ATTEMPTS,
            )
            await asyncio.sleep(delay)
            backoff *= 2
        _logger.warning(
            "Failed to fetch full story %s (%s) after %d attempt(s); using slim",
            story_id,
            status,
            attempt,
        )
        return None

    async def fetch(self, ticket_id: str) -> Ticket:
        url = f"{_SHORTCUT_API_BASE}/stories/{ticket_id}"
        async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
            async with session.get(url, headers=self._headers()) as resp:
                if resp.status != 200:
                    text = await resp.text()
                    err = TicketNotFound if resp.status == 404 else ProviderError
                    raise err(
                        f"Shortcut API returned {resp.status} for story {ticket_id}: {text[:200]}"
                    )
                data = await resp.json()
        return self._finalize(story_from_api_response(data, self.cfg.api_token))

    async def set_state(self, ticket_id: str, state_id: str) -> None:
        """Move a story to workflow state ``state_id`` (``PUT /stories/{id}``).

        Shortcut has no transition graph — any state in any workflow the story's
        team can reach is a legal target — so this is a single field write.
        """
        try:
            sid = int(str(state_id).strip())
        except ValueError:
            raise ProviderError(
                f"Shortcut workflow state {state_id!r} is not a state id"
            ) from None
        url = f"{_SHORTCUT_API_BASE}/stories/{ticket_id}"
        async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
            async with session.put(
                url, json={"workflow_state_id": sid}, headers=self._headers()
            ) as resp:
                if resp.status not in (200, 201):
                    text = await resp.text()
                    raise ProviderError(
                        f"Shortcut refused to move story {ticket_id} to state "
                        f"{sid} (HTTP {resp.status}): {text[:200]}"
                    )

    async def test_connection(self) -> tuple[dict | None, str]:
        url = f"{_SHORTCUT_API_BASE}/member"
        try:
            async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
                async with session.get(url, headers=self._headers()) as resp:
                    if resp.status == 401:
                        return None, "Shortcut rejected the token (HTTP 401)"
                    if resp.status != 200:
                        return None, f"Shortcut API returned HTTP {resp.status}"
                    member = await resp.json()
        except aiohttp.ClientError as e:
            return None, f"network error reaching Shortcut: {e}"
        return {
            "member_id": str(member.get("id", "")),
            "name": member.get("mention_name"),
            # The person's real name, for the "taking this on" comment —
            # ``name`` stays the @mention handle the connection line shows.
            "display_name": (member.get("profile") or {}).get("name"),
        }, ""

    async def list_states(self) -> list[dict]:
        """Every workflow state across all Shortcut workflows. When more than one
        workflow exists the state name is prefixed with the workflow name so
        duplicates (e.g. two "In Progress") stay distinguishable."""
        url = f"{_SHORTCUT_API_BASE}/workflows"
        async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
            async with session.get(url, headers=self._headers()) as resp:
                if resp.status != 200:
                    text = await resp.text()
                    raise ProviderError(
                        f"Shortcut /workflows returned HTTP {resp.status}: {text[:200]}"
                    )
                workflows = await resp.json()
        if not isinstance(workflows, list):
            return []
        multi = len(workflows) > 1
        out: list[dict] = []
        for wf in workflows:
            wf_name = wf.get("name") or ""
            for st in wf.get("states", []) or []:
                sid = st.get("id")
                if sid is None:
                    continue
                name = st.get("name") or str(sid)
                out.append(
                    {
                        "id": str(sid),
                        "name": f"{wf_name} · {name}" if multi else name,
                        # The qualifier and the bare state name, separately, so
                        # the panel can nest "Deferred" under "Product
                        # Development" instead of writing the workflow name onto
                        # all seven of its state headings. `name` stays the
                        # unique bucket key either way.
                        "group": wf_name if multi else "",
                        "label": name,
                        # unstarted | started | done — lets the assigned-tickets
                        # panel park done-type buckets behind the Add menu by
                        # default. Extra key; id/name consumers are unaffected.
                        "type": str(st.get("type") or ""),
                    }
                )
        return out

    # ----------------------------------------------------------------- #
    # Epics (docs/epics.md): a whole epic ingested as ONE lead session that
    # works the person's own stories in it — in parallel where they don't
    # depend on each other, stacked where they do.
    # ----------------------------------------------------------------- #
    can_epics = True

    async def _get_json(self, path: str, params: Optional[dict] = None):
        url = f"{_SHORTCUT_API_BASE}{path}"
        async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
            async with session.get(url, params=params, headers=self._headers()) as resp:
                if resp.status != 200:
                    text = await resp.text()
                    raise ProviderError(
                        f"Shortcut {path} returned HTTP {resp.status}: {text[:200]}"
                    )
                return await resp.json()

    async def list_epic_states(self) -> list[dict]:
        """The epic workflow's states (``GET /epic-workflow``) →
        ``[{id, name, type}]`` — epics have their own workflow, apart from
        stories' ("to do", "On Deck", "in progress", "done")."""
        data = await self._get_json("/epic-workflow")
        states = (data or {}).get("epic_states") if isinstance(data, dict) else None
        out = []
        for st in states or []:
            if not isinstance(st, dict) or st.get("id") is None:
                continue
            out.append(
                {
                    "id": str(st["id"]),
                    "name": str(st.get("name") or st["id"]),
                    "type": str(st.get("type") or ""),
                }
            )
        return out

    async def list_epics(
        self, state_ids: Optional[list], mine: bool = True
    ) -> list[dict]:
        """The epics in any of ``state_ids`` (epic workflow state ids) — or,
        with ``state_ids=None``, in every state that isn't a done-type one —
        not archived, and with ``mine`` owned by this source's member →
        ``[{id, name, url, state_id, state_type, owner_ids, stories_total,
        labels}]``. ``state_type`` is the epic state's type from
        ``/epic-workflow`` (unstarted / started / done; "" if unknown)."""
        want = None
        if state_ids is not None:
            want = {str(x).strip() for x in state_ids if str(x).strip()}
            if not want:
                return []
        try:
            types = {s["id"]: s["type"] for s in await self.list_epic_states()}
        except Exception:  # noqa: BLE001
            if want is None:
                raise  # can't tell which states are done: don't guess
            types = {}  # a named-states read only loses state_type
        data = await self._get_json("/epics", {"includes_description": "false"})
        out = []
        me = str(self.cfg.member_id or "")
        for e in data if isinstance(data, list) else []:
            if not isinstance(e, dict) or e.get("archived"):
                continue
            state_id = str(e.get("epic_state_id") or "")
            state_type = types.get(state_id) or _LEGACY_EPIC_STATE_TYPE.get(
                str(e.get("state") or ""), ""
            )
            if want is not None:
                if state_id not in want:
                    continue
            elif state_type == "done":
                continue
            owners = [str(o) for o in e.get("owner_ids") or []]
            if mine and (not me or me not in owners):
                continue
            out.append(
                {
                    "id": str(e.get("id")),
                    "name": str(e.get("name") or ""),
                    "url": str(e.get("app_url") or ""),
                    "state_id": state_id,
                    "state_type": state_type,
                    "owner_ids": owners,
                    "stories_total": int(
                        ((e.get("stats") or {}).get("num_stories_total")) or 0
                    ),
                    # The source's Auto-start labels apply to epics too
                    # (epic_start.list_epics), as they do to stories.
                    "labels": _label_names(e),
                }
            )
        return out

    async def epic_detail(self, epic_id: str) -> dict:
        """One epic and its stories (``GET /epics/{id}`` + ``/stories``) →
        ``{id, name, url, description, state_id, stories: [{id, slug, name,
        url, state_id, state, state_type, owner_ids, mine, blocks: [ids],
        blocked_by: [ids], relates: [ids]}]}`` — state names and types from
        the story workflows; ``blocks``/``blocked_by`` from the stories'
        "blocks" links (the serial order an epic's lead follows)."""
        epic = await self._get_json(f"/epics/{int(epic_id)}")
        stories = await self._get_json(f"/epics/{int(epic_id)}/stories")
        try:
            states = {s["id"]: s for s in await self.list_states()}
        except Exception:  # noqa: BLE001 — names are a nicety
            states = {}
        me = str(self.cfg.member_id or "")
        rows = []
        for st in stories if isinstance(stories, list) else []:
            if not isinstance(st, dict) or st.get("archived"):
                continue
            sid = str(st.get("id"))
            state = states.get(str(st.get("workflow_state_id") or ""), {})
            blocks, blocked_by, relates = [], [], []
            for link in st.get("story_links") or []:
                verb = str(link.get("verb") or "")
                subj, obj = str(link.get("subject_id")), str(link.get("object_id"))
                other = obj if subj == sid else subj
                if verb == "blocks":
                    (blocks if subj == sid else blocked_by).append(other)
                elif verb == "duplicates":
                    continue
                else:
                    relates.append(other)
            owners = [str(o) for o in st.get("owner_ids") or []]
            rows.append(
                {
                    "id": sid,
                    "slug": self.make_slug(sid),
                    "name": str(st.get("name") or ""),
                    "url": str(st.get("app_url") or ""),
                    "state_id": str(st.get("workflow_state_id") or ""),
                    "state": str(state.get("label") or state.get("name") or ""),
                    "state_type": str(state.get("type") or ""),
                    "owner_ids": owners,
                    "mine": bool(me) and me in owners,
                    "blocks": blocks,
                    "blocked_by": blocked_by,
                    "relates": relates,
                }
            )
        return {
            "id": str(epic.get("id") or epic_id),
            "name": str(epic.get("name") or ""),
            "url": str(epic.get("app_url") or ""),
            "description": str(epic.get("description") or ""),
            "state_id": str(epic.get("epic_state_id") or ""),
            "stories": rows,
        }

    async def set_epic_state(self, epic_id: str, state_id: str) -> None:
        """Move an epic to an epic-workflow state (``PUT /epics/{id}``)."""
        url = f"{_SHORTCUT_API_BASE}/epics/{int(epic_id)}"
        async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
            async with session.put(
                url, json={"epic_state_id": int(state_id)}, headers=self._headers()
            ) as resp:
                if resp.status != 200:
                    text = await resp.text()
                    raise ProviderError(
                        f"Shortcut /epics returned HTTP {resp.status}: {text[:200]}"
                    )

    # ----------------------------------------------------------------- #
    # Writes (Intake → Tickets → Merge into…). See TicketProvider for the
    # contract and for why the order in ticket_merge.py is the order it is.
    # ----------------------------------------------------------------- #
    can_merge = True

    async def _story_json(
        self, session: aiohttp.ClientSession, story_id: str
    ) -> dict[str, Any]:
        """One story's RAW API object.

        The merge path needs fields :func:`story_from_api_response` deliberately
        drops — ``file_ids`` and ``linked_file_ids`` above all, which are what
        makes Shortcut's attachment carry-over free — so it reads the JSON
        rather than the normalized :class:`Ticket`.
        """
        url = f"{_SHORTCUT_API_BASE}/stories/{story_id}"
        async with session.get(url, headers=self._headers()) as resp:
            if resp.status != 200:
                text = await resp.text()
                raise ProviderError(
                    f"Shortcut API returned {resp.status} for story "
                    f"{story_id}: {text[:200]}"
                )
            return await resp.json()

    async def _update_story(
        self, session: aiohttp.ClientSession, story_id: str, body: dict
    ) -> None:
        url = f"{_SHORTCUT_API_BASE}/stories/{story_id}"
        async with session.put(url, json=body, headers=self._headers()) as resp:
            if resp.status not in (200, 201, 204):
                text = await resp.text()
                raise ProviderError(
                    f"Shortcut could not update story {story_id} "
                    f"(HTTP {resp.status}): {text[:200]}"
                )

    # --- claim mirror (tracker_claims) -------------------------------- #

    can_claim = True

    async def assign_to(self, ticket_id: str, member: str) -> None:
        """Add ``member`` to the story's owners (``owner_ids`` is the whole
        list, so read it first and keep everyone already there)."""
        member = (member or "").strip()
        if not member:
            raise ProviderError("no Shortcut member to assign")
        async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
            data = await self._story_json(session, ticket_id)
            owners = [str(o) for o in data.get("owner_ids") or []]
            if member in owners:
                return
            await self._update_story(
                session, ticket_id, {"owner_ids": owners + [member]}
            )

    async def _set_labels(self, ticket_id: str, change) -> None:
        async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
            data = await self._story_json(session, ticket_id)
            names = _label_names(data)
            wanted = change(names)
            if wanted is None:
                return
            # `labels` replaces the story's set; a name Shortcut doesn't know
            # yet is created on the way.
            await self._update_story(
                session, ticket_id, {"labels": [{"name": n} for n in wanted]}
            )

    async def add_label(self, ticket_id: str, label: str) -> None:
        low = label.casefold()
        await self._set_labels(
            ticket_id,
            lambda names: (
                None if any(n.casefold() == low for n in names) else names + [label]
            ),
        )

    async def remove_label(self, ticket_id: str, label: str) -> None:
        low = label.casefold()
        await self._set_labels(
            ticket_id,
            lambda names: (
                [n for n in names if n.casefold() != low]
                if any(n.casefold() == low for n in names)
                else None
            ),
        )

    async def append_description(self, ticket_id: str, addition: str) -> None:
        async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
            data = await self._story_json(session, ticket_id)
            current = data.get("description") or ""
            await self._update_story(
                session, ticket_id, {"description": current + addition}
            )

    async def add_comment(self, ticket_id: str, body: str) -> None:
        url = f"{_SHORTCUT_API_BASE}/stories/{ticket_id}/comments"
        async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
            async with session.post(
                url, json={"text": body}, headers=self._headers()
            ) as resp:
                if resp.status not in (200, 201):
                    text = await resp.text()
                    raise ProviderError(
                        f"Shortcut could not comment on story {ticket_id} "
                        f"(HTTP {resp.status}): {text[:200]}"
                    )

    async def carry_attachments(
        self, from_id: str, to_id: str
    ) -> tuple[list[str], list[str]]:
        """Re-point the source story's files at the target — no download, no
        re-upload.

        A Shortcut file is a workspace-level entity with an id; a story merely
        *references* it through ``file_ids`` (uploads) and ``linked_file_ids``
        (Google Drive/Dropbox/URL links). So carrying attachments is one PUT
        adding the source's ids to the target's, and the bytes never move. That
        also means deleting the source story afterwards does not delete the
        files — they are already owned by the workspace and now referenced by
        the survivor.

        Union, not replace: a target that already shares a file with the source
        must not end up listing it twice, and its own files must survive.
        """
        async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
            src = await self._story_json(session, from_id)
            dst = await self._story_json(session, to_id)
            body: dict = {}
            names: list[str] = []
            for key, listing in (
                ("file_ids", "files"),
                ("linked_file_ids", "linked_files"),
            ):
                src_ids = [f.get("id") for f in (src.get(listing) or []) if f.get("id")]
                if not src_ids:
                    continue
                dst_ids = [f.get("id") for f in (dst.get(listing) or []) if f.get("id")]
                merged = list(dst_ids)
                for fid in src_ids:
                    if fid not in merged:
                        merged.append(fid)
                body[key] = merged
                for f in src.get(listing) or []:
                    if f.get("id"):
                        names.append(f.get("name") or f"file-{f['id']}")
            if not body:
                return [], []
            await self._update_story(session, to_id, body)
        return names, []

    async def delete_ticket(self, ticket_id: str) -> None:
        url = f"{_SHORTCUT_API_BASE}/stories/{ticket_id}"
        async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
            async with session.delete(url, headers=self._headers()) as resp:
                if resp.status not in (200, 204):
                    text = await resp.text()
                    raise ProviderError(
                        f"Shortcut refused to delete story {ticket_id} "
                        f"(HTTP {resp.status}): {text[:200]}"
                    )

    # --- filing a new ticket (New → Ticket) -------------------------- #

    can_create = True

    async def create_ticket(self, name: str, description: str) -> Ticket:
        """File a new story (``POST /stories``) and return it, hydrated.

        Most of the fields sent are the source's own configuration rather
        than anything the caller chose:

        * ``workflow_state_id`` — the FIRST state this source ingests from,
          when it has one. Filing into the state the board already watches is
          the only placement that cannot be wrong: any other choice puts the
          story somewhere the team's own process does not look, and Shortcut's
          own default (the workflow's first state) is a guess about a board
          MindFlock has never seen. Omitted when the source ingests from
          everywhere, which is Shortcut's default-state behaviour and correct.
        * ``owner_ids`` — the configured member, when set. A story that lands on
          nobody is one ``search_assigned`` will never return, so an unassigned
          create would file a ticket into a queue that cannot see it.
        * ``labels`` — the FIRST ingest label, when the source gates on labels,
          for the same reason: an unlabelled story is invisible to a source
          that only takes labelled ones. Shortcut attaches an existing label by
          name and creates it when there is none.

        The response is a full story object, so the returned Ticket is built by
        the same parser every other Shortcut read goes through — no second,
        thinner idea of what a story is.
        """
        body: dict[str, Any] = {
            "name": name,
            "description": description,
        }
        state_ids = self._ingest_state_ids()
        if state_ids:
            body["workflow_state_id"] = state_ids[0]
        member = (self.cfg.member_id or "").strip()
        if member:
            body["owner_ids"] = [member]
        labels = await self._canonical_labels()
        if labels:
            body["labels"] = [{"name": labels[0]}]
        url = f"{_SHORTCUT_API_BASE}/stories"
        async with aiohttp.ClientSession(timeout=_HTTP_TIMEOUT) as session:
            async with session.post(url, json=body, headers=self._headers()) as resp:
                if resp.status not in (200, 201):
                    text = await resp.text()
                    raise ProviderError(
                        f"Shortcut could not create the story "
                        f"(HTTP {resp.status}): {text[:200]}"
                    )
                data = await resp.json()
        return self._finalize(story_from_api_response(data, self.cfg.api_token))
