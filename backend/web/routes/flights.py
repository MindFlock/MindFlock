"""Flights: ``/api/flights*`` (docs/flights.md "Contract: the HTTP API").

A plan is a row of blocks, a flight one run of it bound to one session. The
stores and the pure planner live in ``core.flights``; the loop, the step
executors and the operations these routes call live in ``core.flight_driver``;
the describe-a-step one-shot in ``core.flight_describe``. Static paths come
before ``/api/flights/{flight_id}`` so they are never read as an id.
"""

from __future__ import annotations

import asyncio
import copy
import logging
import re
from typing import List, Optional, Tuple

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse, Response

from backend.web.core import auth as _web_auth
from backend.web.core import flight_describe as _describe
from backend.web.core import flight_driver as _driver
from backend.web.core import flight_intake_default as _intake_default
from backend.web.core import flight_kinds as _kinds
from backend.web.core import flight_share as _share
from backend.web.core import flight_triggers as _triggers
from backend.web.core import flight_when as _when
from backend.web.core import flights as _flights
from backend.web.core import lanes as _lanes
from backend.web.core import schedules as _checks

router = APIRouter()
_log = logging.getLogger(__name__)


#: The body field a refusal is about, by its machine word, so the editor
#: (and an agent) can point at it. A ``FlightError`` that carries its own
#: ``field`` wins.
_ERROR_FIELD = {
    "unknown_plan": "plan_id",
    "unknown_session": "title",
    "in_flight": "title",
    "needs_title": "title",
    "no_repo": "repo_path",
    "unknown_step": "step",
    "in_progress": "step",
    "behind": "step",
    "not_waiting": "step",
    "bad_at": "at",
    "too_many_steps": "steps",
    "needs_steps": "steps",
    "bad_start_on": "start_on",
    "bad_group": "group",
    "unknown_group": "group",
    "bad_layout": "positions",
    "bad_edits_default": "edits_default",
    "bad_subject": "subject",
    "bad_name": "plan_name",
    "bad_parallel": "parallel",
}


def _err(err: _flights.FlightError, fields: Optional[dict] = None) -> JSONResponse:
    """``{error, detail, field}`` (``field`` is ``""`` when the refusal is
    about the route as a whole, not one of the body's fields; ``fields``
    overrides the word → field map for one route)."""
    field = str(
        getattr(err, "field", "")
        or (fields or {}).get(err.error)
        or _ERROR_FIELD.get(err.error, "")
    )
    return JSONResponse(
        {"error": err.error, "detail": err.detail, "field": field},
        status_code=err.status,
    )


@router.get("/api/flights/kinds")
def flights_kinds() -> JSONResponse:
    """The step registry: ``{"kinds": [{kind, label, actor, summary, fields,
    default_title}], "on_fail"}``."""
    return JSONResponse(_flights.kinds_dto())


@router.get("/api/flights/when")
def flights_when(expr: str = "") -> JSONResponse:
    """Validate a step's ``when`` for the editor → ``{ok, canonical, error,
    field, hint}`` (``field`` is ``when`` on an error; an empty expression
    is ok with an empty canonical form)."""
    try:
        canonical = _flights._normalize_when(expr, True, "")
    except _flights.PlanError as err:
        return JSONResponse(
            {
                "ok": False,
                "canonical": "",
                "error": err.message,
                "field": "when",
                "hint": _when._HINT,
            }
        )
    return JSONResponse({"ok": True, "canonical": canonical, "error": "", "field": ""})


@router.get("/api/flights/plans")
def flights_plans() -> JSONResponse:
    """``{"plans": [Plan]}``, built-ins first; a scheduled plan carries
    ``runs`` (``template_schedule.flight_plans_status``), every plan
    ``needs_you``: when it will need you, in one sentence (the picker's
    preview)."""
    from backend.web.core import template_schedule as _schedule

    plans = _schedule.flight_plans_status(_flights.list_plans())
    for plan in plans:
        plan["needs_you"] = _flights.needs_you_sentence(plan)
    return JSONResponse({"plans": plans})


@router.post("/api/flights/plans/starred")
def flights_plans_starred(payload: Optional[dict] = None) -> JSONResponse:
    """The route picker's routes (SPEC §7.3): ``{"ids": [...]}`` in their
    order; every other route leaves the picker → ``{"plans": [Plan]}``, the
    starred ones in order. 400 ``{"error", "field"}`` for more than nine, 404
    for an unknown id."""
    try:
        plans = _flights.star_plans((payload or {}).get("ids"))
    except _flights.PlanError as err:
        return JSONResponse(
            {"error": err.message, "detail": err.message, "field": err.field},
            status_code=400,
        )
    except _flights.FlightError as err:
        return _err(err)
    return JSONResponse({"plans": plans})


@router.post("/api/flights/plans")
def flights_plan_save(request: Request, payload: Optional[dict] = None) -> JSONResponse:
    """Create (no ``id``) or replace (``id``) a plan → ``{"plan"}``; 400
    ``{"error", "field"}`` on a bad step; 403 ``{"error", "reason":
    "precheck_person_only"}`` when an agent's request sets or changes the
    schedule's precheck (one it leaves out is kept)."""
    try:
        payload = _phone_safe_plan(request.scope, payload or {})
    except StepRefused as err:
        return _step_refused(err)
    try:
        payload = _guard_plan_precheck(payload, request.scope)
    except _checks.PrecheckRefused as err:
        return JSONResponse(
            {"error": str(err), "reason": "precheck_person_only"}, status_code=403
        )
    try:
        plan = _flights.save_plan(payload)
    except _flights.PlanError as err:
        # ``error`` stays the sentence (the shelf reads it); ``detail`` is
        # the same sentence in the shape every other flights refusal has.
        return JSONResponse(
            {"error": err.message, "detail": err.message, "field": err.field},
            status_code=400,
        )
    except _flights.FlightError as err:
        return _err(err)
    from backend.web.core import template_schedule as _ts

    _ts.arm_saved(_ts.flight_plan_rows([plan]), _ts.flight_runs_path())
    return JSONResponse({"plan": plan})


class StepRefused(Exception):
    """A save :func:`_phone_safe_steps` refuses: ``status`` (400 / 403), the
    sentence and the field."""

    def __init__(self, status: int, message: str, field: str = "") -> None:
        super().__init__(message)
        self.status, self.message, self.field = status, message, field


def _step_refused(err: "StepRefused") -> JSONResponse:
    code = "secret_destination" if err.status == 403 else "bad_step"
    return JSONResponse(
        {"error": err.message, "detail": err.message, "field": err.field, "code": code},
        status_code=err.status,
    )


#: Per kind, the options that decide where a stop's secret options go: a
#: call's headers travel to its ``url`` with its ``method``. (A someone
#: stop's webhook is its own destination.)
_SECRET_DESTINATION = {"call": ("url", "method")}

#: Why a phone may not move a stop that holds a saved secret.
SECRET_DESTINATION_REFUSAL = (
    "This stop holds a saved secret (a call's headers or a webhook), so only "
    "your computer can change its kind or where it sends."
)


def _same_option(key: str, a, b) -> bool:
    a, b = str(a or "").strip(), str(b or "").strip()
    return a.upper() == b.upper() if key == "method" else a == b


def _phone_safe_steps(scope, steps, stored_steps=()) -> list:
    """``steps`` as a save may write them. A stop's secret options
    (``phone_gate.SECRET_STEP_CONFIG``: a someone stop's webhook, a call
    stop's headers), which a phone's view shows as the mask, keep their
    stored value when the caller is a paired phone or sends the mask
    (``phone_gate.keeps_stored``); matched to ``stored_steps`` by id. And a
    phone may not move such a stop: changing its kind, or an option that
    decides where the secret goes (:data:`_SECRET_DESTINATION`: a call's url
    and method), is :class:`StepRefused` 403; an option it left out is the
    stored one. Saves that create steps (start, add) pass no stored steps,
    so a given step never inherits a secret by copying an id. A step id that
    is not text is a 400 for every caller."""
    from backend.web.core import phone_gate as _phone_gate

    steps = steps if isinstance(steps, list) else []
    for n, st in enumerate(steps):
        sid = st.get("id") if isinstance(st, dict) else None
        if sid is not None and not isinstance(sid, str):
            raise StepRefused(400, "a step's id is text", "steps[%d].id" % n)
    by_id = {
        s["id"]: s
        for s in (stored_steps or ())
        if isinstance(s, dict) and isinstance(s.get("id"), str)
    }
    phone = not _phone_gate.may_receive_lasting_credential(scope)
    out = []
    for n, st in enumerate(steps):
        cfg = st.get("config") if isinstance(st, dict) else None
        if not isinstance(cfg, dict):
            out.append(st)
            continue
        old_step = by_id.get(st.get("id")) or {}
        old_cfg = old_step.get("config") or {}
        new_cfg = dict(cfg)
        holds = any(old_cfg.get(k) for k in _phone_gate.SECRET_STEP_CONFIG)
        if phone and holds:
            kind = st.get("kind") or old_step.get("kind")
            if kind != old_step.get("kind"):
                raise StepRefused(403, SECRET_DESTINATION_REFUSAL, "steps[%d].kind" % n)
            for key in _SECRET_DESTINATION.get(kind, ()):
                if key not in cfg:
                    new_cfg[key] = old_cfg.get(key)
                elif not _same_option(key, cfg.get(key), old_cfg.get(key)):
                    raise StepRefused(
                        403,
                        SECRET_DESTINATION_REFUSAL,
                        "steps[%d].config.%s" % (n, key),
                    )
        for key in _phone_gate.SECRET_STEP_CONFIG:
            old = str(old_cfg.get(key) or "")
            if key not in cfg:
                if phone and old:  # left out by a phone: never erased
                    new_cfg[key] = old
                continue
            val = cfg.get(key)
            if _phone_gate.keeps_stored(scope, val) and (
                old or val == _phone_gate._MASK
            ):
                new_cfg[key] = old
        out.append(dict(st, config=new_cfg) if new_cfg != cfg else st)
    return out


def _phone_safe_plan(scope, payload: dict) -> dict:
    """A plan save as it may be written (:func:`_phone_safe_steps`), and a
    paired phone never chooses a hook trigger's token: it is dropped, so the
    stored one is kept or a fresh one minted (``flights.mint_hook_token``).
    Otherwise a phone could set a token it knows that outlives its sign-out."""
    from backend.web.core import phone_gate as _phone_gate

    stored = None
    pid = str(payload.get("id") or "")
    if pid:
        try:
            stored = _flights.get_plan(pid)
        except Exception:  # noqa: BLE001 — an unknown id is save_plan's 404
            stored = None
    out = dict(payload)
    if "steps" in out:
        out["steps"] = _phone_safe_steps(
            scope, out["steps"], (stored or {}).get("steps") or ()
        )
    trig = out.get("trigger")
    if (
        isinstance(trig, dict)
        and "token" in trig
        and not _phone_gate.may_receive_lasting_credential(scope)
    ):
        out["trigger"] = {k: v for k, v in trig.items() if k != "token"}
    return out


def _import_safe(scope, doc):
    """A route file's steps as an import may save them: new plans, so no
    stored steps (:func:`_phone_safe_steps`): the mask a phone's export
    carries becomes empty, never a literal header or webhook."""
    routes = _share.routes_of(doc)
    safe = [
        (
            dict(r, steps=_phone_safe_steps(scope, r["steps"]))
            if isinstance(r, dict) and isinstance(r.get("steps"), list)
            else r
        )
        for r in routes
    ]
    if isinstance(doc, dict) and "routes" in doc:
        return dict(doc, routes=safe)
    return safe


def _guard_plan_precheck(payload: dict, scope) -> dict:
    """``payload`` with its schedule's precheck as the caller may save it
    (core.schedules.guard_precheck): the person's request as sent; an agent's
    may not set or change one and keeps the stored one."""
    trig = payload.get("trigger") if isinstance(payload.get("trigger"), dict) else None
    sched = (trig or {}).get("schedule")
    pid = str(payload.get("id") or "")
    old = None
    if pid:
        try:
            stored = _flights.get_plan(pid)
        except Exception:  # noqa: BLE001 — an unknown id is save_plan's 404
            stored = None
        old = ((stored or {}).get("trigger") or {}).get("schedule")
    if not isinstance(sched, dict) or not _checks.precheck_at_stake(sched, old):
        return payload
    try:
        new = _checks.guard_precheck(sched, old, _checks.precheck_caller(scope))
    except ValueError:
        return payload  # a malformed precheck: save_plan's own 400
    return dict(payload, trigger=dict(trig, schedule=new))


@router.get("/api/flights/plans/export")
def flights_plans_export(ids: str = "") -> Response:
    """A route file (``core.flight_share``) to hand to someone else: the saved
    routes named in ``ids`` (comma-separated), or every one of your own.
    Served as a download; 404 for an unknown id, 400 with nothing to export."""
    try:
        doc = _share.export_file([i for i in ids.split(",") if i.strip()] or None)
    except _flights.FlightError as err:
        return _err(err)
    return JSONResponse(
        doc,
        headers={
            "Content-Disposition": 'attachment; filename="%s"' % _share.file_name(doc)
        },
    )


@router.post("/api/flights/plans/import")
def flights_plans_import(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Save the routes of a route file as new saved routes → ``{"plans":
    [Plan + "notes"], "errors": [{"name", "error", "field"}]}``. The body is
    ``{"file": <the file's JSON>}`` or ``{"url": "https://…"}`` (the server
    reads the link; only for the person at a browser, 403 ``person_only``
    otherwise). 400 ``{"error", "detail", "field"}`` when it is not a route
    file, or when none of its routes could be saved."""
    payload = payload or {}
    try:
        if payload.get("url"):
            if _checks.precheck_caller(request.scope):
                return JSONResponse(
                    {
                        "error": "person_only",
                        "detail": "only the person at the browser can import "
                        "from a link; fetch the file and send it as `file`",
                        "field": "url",
                    },
                    status_code=403,
                )
            doc = _share.fetch_file(str(payload["url"]))
        else:
            doc = payload.get("file", payload)
        doc = _import_safe(request.scope, doc)
        out = _share.import_file(doc)
    except StepRefused as err:
        return _step_refused(err)
    except _flights.PlanError as err:
        return JSONResponse(
            {"error": err.code, "detail": err.message, "field": err.field},
            status_code=400,
        )
    except _flights.FlightError as err:
        return _err(err)
    if not out["plans"]:
        first = out["errors"][0]
        return JSONResponse(
            {
                "error": "bad_step",
                "detail": "“%s”: %s" % (first["name"], first["error"]),
                "field": first["field"],
                "errors": out["errors"],
            },
            status_code=400,
        )
    return JSONResponse(out)


@router.delete("/api/flights/plans/{plan_id}")
def flights_plan_delete(plan_id: str) -> Response:
    """204; a built-in is reset to its default instead of removed."""
    if not _flights.delete_plan(plan_id):
        return JSONResponse({"error": "unknown_plan"}, status_code=404)
    return Response(status_code=204)


@router.post("/api/flights/plans/{plan_id}/reset")
def flights_plan_reset(plan_id: str) -> JSONResponse:
    """A built-in back to its default → ``{"plan"}`` (404 for anything else)."""
    plan = _flights.reset_plan(plan_id)
    if plan is None:
        return JSONResponse({"error": "not_builtin"}, status_code=404)
    return JSONResponse({"plan": plan})


@router.post("/api/flights/describe")
async def flights_describe(payload: Optional[dict] = None) -> JSONResponse:
    """``{text, want: "step"|"plan"}`` → ``{"steps", "model"}``; 409
    ``no_model``, 422 ``could_not_describe``."""
    body = payload or {}
    status, out = await asyncio.to_thread(
        _describe.safe_describe,
        str(body.get("text") or ""),
        str(body.get("want") or "step"),
    )
    return JSONResponse(out, status_code=status)


@router.post("/api/hooks/flyway/{token}")
async def flights_hook(token: str, request: Request) -> JSONResponse:
    """An outside system fires the flyway whose ``hook`` trigger minted
    ``token`` (public: auth._PUBLIC_FLYWAY_HOOK). The body — JSON with a
    ``title`` / ``text``, or any text — names the flight's subject. 202 with
    the flight; 404 for a token no plan holds, 429 inside the plan's quiet
    minutes, 409 while its previous flight is still in the air."""
    raw = await request.body()
    status, body = await _triggers.hook_fire(token, raw[: _triggers.HOOK_BODY_MAX])
    return JSONResponse(body, status_code=status)


@router.get("/api/flights")
def flights_list(all: int = 0) -> JSONResponse:  # noqa: A002 — the query name
    """``{"flights"}``: unfinished + the last 20 finished (``?all=1``: all)."""
    return JSONResponse({"flights": _driver.list_dto(bool(all))})


#: Subject kinds that take off through an Intake start path.
_INTAKE_SUBJECTS = ("ticket", "pr", "issue")


async def _start_intake(body: dict, subject: dict) -> JSONResponse:
    """A ticket / PR / issue flight: the Intake start body for that kind
    (``ticket_start.launch`` / ``pr_review.launch`` / ``issue_start.launch``)
    with ``plan`` = the plan, which arms the flight on the deterministic title
    before the session exists → 202 ``{"flight", "title"}`` (the start's own
    refusals pass through as they are: 404 / 409 / 502)."""
    from backend.web import server as srv
    from backend.web.core import issue_start, pr_review, ticket_start

    kind = str(subject.get("kind") or "").strip().lower()
    # A lane route from a source flies the plain ladder of its depth.
    plan_id = _flights.intake_plan_of(kind, str(body.get("plan_id") or ""))
    if _flights.get_plan(plan_id) is None:
        return _err(_flights.FlightError("unknown_plan", 404, "no such saved route"))
    if not srv.git_available():
        return srv._no_git_response()
    kind = str(subject.get("kind") or "").strip().lower()
    source = str(subject.get("source") or "").strip()
    ident = str(subject.get("id") or "").strip()
    if not source or not ident:
        return _err(
            _flights.FlightError(
                "bad_subject", 400, "a %s subject needs its source and id" % kind
            )
        )
    try:
        if kind == "ticket":
            out = await ticket_start.launch(source, ident, plan=plan_id)
        else:
            try:
                number = int(ident.lstrip("#"))
            except ValueError:
                return _err(
                    _flights.FlightError(
                        "bad_subject", 400, "%s is not a number" % ident
                    )
                )
            launch = pr_review.launch if kind == "pr" else issue_start.launch
            out = await launch(source, number, plan=plan_id)
    except ticket_start.LaunchError as err:
        return JSONResponse(err.body, status_code=err.status)
    title = str(out.get("title") or "")
    return JSONResponse(
        {"flight": _flights.for_session(title), "title": title}, status_code=202
    )


def _bad_step(err: _flights.PlanError) -> JSONResponse:
    return JSONResponse(
        {
            "error": getattr(err, "code", "") or "bad_step",
            "detail": err.message,
            "field": err.field,
        },
        status_code=400,
    )


async def _ground_editor(body: dict, ref: dict) -> dict:
    """:func:`flight_driver.ground` for a chain that edits ``ref``'s default
    stops: the same grounding, with ``edits_default`` stored on it."""
    plan = None
    plan_id = str(body.get("plan_id") or "")
    if plan_id:
        plan = _flights.get_plan(plan_id)
        if plan is None:
            raise _flights.FlightError("unknown_plan", 404, "no such saved route")
    flight = await asyncio.to_thread(
        _flights.ground,
        plan,
        body.get("steps"),
        str(body.get("name") or ""),
        str(body.get("by") or "user"),
        None,
        ref,
    )
    _driver._emit("flight.changed", flight)
    return flight


async def _start_grounded(body: dict) -> JSONResponse:
    """``{grounded: true, plan_id? | steps?, name?, edits_default?}`` → 202
    ``{"flight"}``: a row of stops with no session (state ``grounded``) that
    nothing drives until ``POST /api/flights/{id}/attach``. With
    ``edits_default`` (``{kind: tickets|prs|issues, target}``; 400
    ``bad_edits_default`` when malformed) it EDITS that source's default
    stops and is never attached (409 ``edits_default``)."""
    if "steps" in body and not isinstance(body["steps"], list):
        return _bad_step(_flights.PlanError("steps is a list", "steps"))
    ref = None
    if body.get("edits_default") is not None:
        ref = _flights.normalize_edits_default(body.get("edits_default"))
        if ref is None:
            return _err(
                _flights.FlightError(
                    "bad_edits_default",
                    400,
                    "edits_default is {kind: tickets|prs|issues, target}",
                )
            )
    try:
        if ref is not None:
            flight = await _ground_editor(body, ref)
        else:
            flight = await _driver.ground(body)
    except _flights.PlanError as err:
        return _bad_step(err)
    except _flights.FlightError as err:
        return _err(err)
    return JSONResponse({"flight": flight}, status_code=202)


# --- The pre-flight check (``POST /api/flights/check``): what a start with
# the same body would fly, from the same strict path, without creating
# anything — so a dry run that says "ok" means the start will be accepted.


def _problem(field: str, detail: str, error: str = "", session: str = "") -> dict:
    out = {"field": str(field or ""), "detail": str(detail or "")}
    if error:
        out["error"] = str(error)
    if session:
        out["session"] = str(session)
    return out


def _plan_problem(err: _flights.PlanError) -> dict:
    return _problem(err.field, err.message, getattr(err, "code", "") or "bad_step")


def _flight_problem(err: _flights.FlightError) -> dict:
    field = str(getattr(err, "field", "") or _ERROR_FIELD.get(err.error, ""))
    return _problem(field, err.detail, err.error)


def _start_plan(body: dict) -> Tuple[dict, str, str, str]:
    """``(plan, title, start_at, start_on)`` for a start ``body``, built the
    way :func:`flight_driver.start` builds it (strict: an ad-hoc ``steps``
    list goes through :func:`flights.adhoc_plan`). Raises what a start
    raises for the same body (:class:`flights.PlanError` /
    :class:`flights.FlightError`)."""
    start_on = _flights.normalize_start_on(body.get("start_on"))
    plan_id = str(body.get("plan_id") or "")
    title = str(body.get("title") or "").strip()
    start_at = str(body.get("start_at") or "").strip()
    adhoc = body.get("steps") is not None
    plan = _flights.get_plan(plan_id) if plan_id or not adhoc else None
    if plan is None and (plan_id or not adhoc):
        raise _flights.FlightError("unknown_plan", 404, "no such saved route")
    if adhoc:
        if plan is None and not title and not str(body.get("repo_path") or "").strip():
            raise _flights.FlightError(
                "needs_title", 400, "an ad-hoc route needs a session (or a folder)"
            )
        plan = _flights.adhoc_plan(
            body.get("steps"), plan, "Route on %s" % title if title else ""
        )
    # "resume" → where the earlier flight of this route stopped, else the
    # normal start (what flight_driver.start resolves it to).
    start_at, _resume = _driver.resume_start_at(
        plan, start_at, session=title, subject=_driver._subject_of(body.get("subject"))
    )
    return plan, title, start_at, start_on


def _repo_for(body: dict, plan: dict, title: str) -> str:
    """The repo a start flies in: the session's, else the body's folder,
    else the saved route's."""
    if title:
        try:
            root = _driver._repo_root(title)
        except Exception:  # noqa: BLE001 — unknown repo: the checks that need it skip
            root = ""
        if root:
            return root
    return str(
        body.get("repo_path") or (plan.get("session") or {}).get("repo_path") or ""
    ).strip()


def _preflight(
    plan: dict, *, repo: str, session: str, attach: bool, start_at: str
) -> List[dict]:
    """The driver's pre-check of a route before take-off
    (``flight_driver.preflight``) as ``[{field, detail, session?, error?}]``;
    no such function (an older driver) or a check that broke = no problems."""
    fn = getattr(_driver, "preflight", None)
    if not callable(fn):
        return []
    try:
        found = fn(
            plan,
            repo=repo,
            session=session or None,
            attach=attach,
            start_at=start_at or None,
        )
    except Exception as err:  # noqa: BLE001 — a broken check never blocks a start
        _log.warning("flights preflight failed: %s", err)
        return []
    out = []
    for p in found or []:
        if isinstance(p, dict) and p.get("detail"):
            out.append(
                _problem(
                    str(p.get("field") or ""),
                    str(p["detail"]),
                    str(p.get("error") or ""),
                    str(p.get("session") or ""),
                )
            )
    return out


def _skip_reason(step: dict, start_at: str, resume: Optional[dict] = None) -> str:
    if resume and start_at == resume.get("stop"):
        return "route %s got past it (it carries on from there)" % resume.get(
            "from_flight"
        )
    if start_at:
        return "before the stop it starts at (%s)" % start_at
    if step.get("kind") == "agent":
        return (
            "on an existing session the work so far counts as this Agent stop: "
            "it has no prompt to send (give it one, or start at %s, to run it)"
            % step.get("id")
        )
    return "before where the route starts"


def _environments(repo: str, steps: List[dict]) -> Optional[List[str]]:
    """The repo's Verify environment names, when a Verify stop needs one."""
    if not repo or not any(s.get("kind") == "verify" for s in steps):
        return None
    try:
        from backend.web.core import test_plans as _tp

        return [str(e.get("name")) for e in _tp.environments(repo) if e.get("name")]
    except Exception:  # noqa: BLE001 — unreadable: say nothing
        return None


def _stop_ref(steps: List[dict], i: int) -> Optional[dict]:
    if not 0 <= i < len(steps):
        return None
    s = steps[i]
    return {"index": i, "id": s["id"], "kind": s["kind"], "title": s["title"]}


def _strict_refusal(raw, i: int, taken=None):
    """``(PlanError, incomplete)`` when ``raw`` (one stop) fails the strict
    check, else None. ``incomplete``: the refusal is about a required option
    left empty — what a block on the ground may wait to fill in."""
    try:
        _flights.normalize_step(
            copy.deepcopy(raw), i, strict=True, taken=set(taken or ())
        )
    except _flights.PlanError as err:
        m = re.match(r"^steps\[\d+\]\.config\.(\w+)$", str(err.field or ""))
        cfg = raw.get("config") if isinstance(raw, dict) else None
        cfg = cfg if isinstance(cfg, dict) else {}
        return err, bool(m) and cfg.get(m.group(1)) in (None, "", [], {})
    return None


def _check_grounded(body: dict, out: dict) -> dict:
    """A grounded start's check: the stops ``flights.ground`` would store
    (``s1..sN``; a block may still be incomplete there — what must be filled
    in before it can fly is a warning)."""
    plan = None
    plan_id = str(body.get("plan_id") or "")
    if plan_id:
        plan = _flights.get_plan(plan_id)
        if plan is None:
            out["problems"].append(
                _problem("plan_id", "no such saved route", "unknown_plan")
            )
            return out
    steps: List[dict] = copy.deepcopy(plan["steps"]) if plan else []
    if body.get("steps") is not None:
        stripped = [dict(s, id="") if isinstance(s, dict) else s for s in body["steps"]]
        try:
            given = _flights.normalize_steps(stripped, strict=True, config_strict=False)
        except _flights.PlanError as err:
            out["problems"].append(_plan_problem(err))
            return out
        # On the ground a block may wait to be filled in, but a bad VALUE
        # would be turned into its default without a word: a problem.
        for i, raw in enumerate(stripped):
            refusal = _strict_refusal(raw, i)
            if refusal is None:
                continue
            err, incomplete = refusal
            if incomplete:
                out["warnings"].append(
                    _problem(
                        err.field, "before it can fly: " + err.message, "incomplete"
                    )
                )
            else:
                out["problems"].append(_plan_problem(err))
        steps += given
    if not steps:
        out["problems"].append(
            _problem("steps", "a route needs at least one stop", "needs_steps")
        )
        return out
    for k, s in enumerate(steps):
        s["id"] = "s%d" % (k + 1)
    out["steps"] = steps
    out["start"] = _stop_ref(steps, 0)
    return out


def check_start(body: dict) -> dict:
    """``POST /api/flights/check`` (blocking): ``{ok, steps, start, skipped,
    in_flight, problems, warnings, start_on, environments?, absorbed?}`` for
    a start with this body. ``steps`` are the strictly normalised stops (the
    ids the server gives them), ``start`` the stop it takes off at,
    ``skipped`` the stops before it with why, ``in_flight`` the session's
    current route, ``problems`` every refusal the start would answer (its
    first one at least) and the driver's pre-check — each ``{field, detail,
    error?, session?}``. ``ok`` = no problems: the real start is accepted."""
    out: dict = {
        "ok": False,
        "steps": [],
        "start": None,
        "skipped": [],
        "in_flight": None,
        "problems": [],
        "warnings": [],
        "start_on": "now",
    }
    problems: List[dict] = out["problems"]
    if "steps" in body and not isinstance(body["steps"], list):
        problems.append(_problem("steps", "steps is a list", "bad_step"))
        return out
    subject = body.get("subject")
    if (
        isinstance(subject, dict)
        and str(subject.get("kind") or "").strip().lower() in _INTAKE_SUBJECTS
    ):
        plan = _flights.get_plan(str(body.get("plan_id") or ""))
        if plan is None:
            problems.append(_problem("plan_id", "no such saved route", "unknown_plan"))
        else:
            out["steps"] = plan["steps"]
            out["start"] = _stop_ref(plan["steps"], 0)
            # A ticket / PR / issue start makes its session: it carries on
            # only when it finds the earlier work (its branch still checked
            # out here — flight_driver.carry_on_intake), so no resume is
            # promised; a warning says where it WOULD carry on.
            out["resume"] = None
            maybe = _driver.resume_for(plan, subject=_driver._subject_of(subject))
            if maybe:
                out["warnings"].append(
                    _problem(
                        "start_at",
                        "if its branch is still checked out on this machine, the "
                        "route carries on there at %s (route %s stopped there); "
                        "otherwise a new session starts at the first stop"
                        % (maybe["title"], maybe["from_flight"]),
                        "carries_on_if_found",
                    )
                )
        out["ok"] = not problems
        return out
    if body.get("grounded"):
        _check_grounded(body, out)
        out["ok"] = not problems
        return out
    try:
        plan, title, start_at, start_on = _start_plan(body)
    except _flights.PlanError as err:
        problems.append(_plan_problem(err))
        return out
    except _flights.FlightError as err:
        problems.append(_flight_problem(err))
        return out
    from backend.web import server as srv

    out["start_on"] = start_on
    ready = start_on != "now"
    live = bool(title) and title in srv.ENGINE.instances
    # Only a start ON a session carries on (flight_driver.resume_start_at):
    # one that creates its session gets a fresh branch, so no resume there.
    out["resume"] = (
        _driver.resume_for(
            plan, session=title, subject=_driver._subject_of(body.get("subject"))
        )
        if live
        else None
    )
    resumed = (
        out["resume"]
        if str(body.get("start_at") or "").strip() == _flights.RESUME
        else None
    )
    if title and not live:
        problems.append(
            _problem("title", "no session %s" % title, "unknown_session", title)
        )
    take = body.get("absorb_fasttrack")
    if live and (take is None or bool(take)):
        try:
            rec = _driver._fasttrack_to_absorb(title)
            if rec is not None:
                lead = _flights.absorb_steps(rec, _driver._stage_of(title))
                plan, start_at = _flights.with_lead(
                    plan, lead, "" if ready else start_at, attach=not ready
                )
                out["absorbed"] = [s["config"]["lane"] for s in lead]
        except (_flights.PlanError, _flights.FlightError):
            pass  # the start_cursor check below names it
        except Exception as err:  # noqa: BLE001 — read-only peek
            _log.info("flights check: fast-track peek failed: %s", err)
    steps = plan["steps"]
    out["steps"] = steps
    cursor = 0
    if not ready:
        try:
            cursor = _flights.start_cursor(plan, start_at, attach=bool(title))
        except _flights.FlightError as err:
            problems.append(_problem("start_at", err.detail, err.error))
        if (
            live
            and not start_at
            and "absorbed" not in out
            and steps
            and steps[0]["kind"] == "agent"
        ):
            try:
                busy = _driver._session_busy(title)
            except Exception:  # noqa: BLE001
                busy = ""
            if busy:
                cursor = 0
                out["warnings"].append(
                    _problem(
                        "start_at",
                        "%s is busy (%s): its work in progress is the first Agent "
                        "stop — nothing is sent, the stop ends with that turn"
                        % (title, busy),
                        "in_progress",
                    )
                )
    out["start"] = _stop_ref(steps, cursor)
    out["skipped"] = [
        dict(_stop_ref(steps, i), reason=_skip_reason(steps[i], start_at, resumed))
        for i in range(min(cursor, len(steps)))
    ]
    if steps and cursor >= len(steps):
        out["warnings"].append(
            _problem(
                "start_at",
                "every stop is before where it starts: the route ends at once",
                "nothing_to_fly",
            )
        )
    if live:
        held = _flights.for_session(title)
        if held is not None and held.get("state") in _flights.HOLDING:
            out["in_flight"] = {
                "id": held["id"],
                "name": held.get("plan_name") or "",
                "state": held["state"],
            }
            problems.append(
                _problem(
                    "title",
                    "%s is already on a route (%s, %s) — cancel it, or edit that "
                    "route instead" % (title, held.get("plan_name"), held["state"]),
                    "in_flight",
                    title,
                )
            )
        elif held is not None and held.get("state") == "halted":
            out["warnings"].append(
                _problem(
                    "title",
                    "replaces %s's halted route %s (%s)"
                    % (title, held["id"], held.get("plan_name")),
                    "replaces",
                    title,
                )
            )
    repo = _repo_for(body, plan, title)
    if not title and not repo:
        problems.append(
            _problem("repo_path", "pick a folder for the new session", "no_repo")
        )
    if not title or live:
        problems.extend(
            _preflight(
                plan, repo=repo, session=title, attach=bool(title), start_at=start_at
            )
        )
    envs = _environments(repo, steps)
    if envs is not None:
        out["environments"] = envs
    out["ok"] = not problems
    return out


@router.post("/api/flights/check")
async def flights_check(payload: Optional[dict] = None) -> JSONResponse:
    """The body of a ``POST /api/flights/start`` → 200 :func:`check_start`
    (``ok`` false with ``problems`` when the start would be refused) — no
    session, no route, nothing written."""
    return JSONResponse(await asyncio.to_thread(check_start, payload or {}))


def _preflight_refusal(body: dict) -> Optional[JSONResponse]:
    """The driver's pre-check before a real start: its first problem as 409
    (it names a session) or 400 ``{error, detail, field, session?,
    problems}``; None to go ahead. A body the start itself refuses is left
    to the start (same answer as before)."""
    if not callable(getattr(_driver, "preflight", None)):
        return None
    try:
        plan, title, start_at, _start_on = _start_plan(body)
    except (_flights.PlanError, _flights.FlightError):
        return None
    from backend.web import server as srv

    if title and title not in srv.ENGINE.instances:
        return None
    found = _preflight(
        plan,
        repo=_repo_for(body, plan, title),
        session=title,
        attach=bool(title),
        start_at=start_at,
    )
    if not found:
        return None
    first = found[0]
    out = {
        "error": first.get("error") or "preflight",
        "detail": first["detail"],
        "field": first["field"],
        "problems": found,
    }
    if first.get("session"):
        out["session"] = first["session"]
    return JSONResponse(out, status_code=409 if first.get("session") else 400)


@router.post("/api/flights/start")
async def flights_start(
    request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Take off → 202 ``{"flight", "absorbed"}``. ``title`` attaches to an
    existing session; without it the session is created from the plan.
    ``steps`` draws the flight here (after the plan's when ``plan_id`` comes
    too); the session's own running fast-track becomes its leading ship
    steps unless ``absorb_fasttrack`` is false. A ticket / PR / issue
    ``subject`` (``{kind, source, id}``) starts through Intake.
    ``start_on`` (round 19; absent = ``"now"``): ``"prompt"`` / ``"run"``
    store the flight ``ready`` instead of starting it (400
    ``bad_start_on``). Before anything is created the driver's pre-check
    (``flight_driver.preflight``) runs: its first problem is a 400 / 409
    ``{error, detail, field, session?, problems}``. ``POST
    /api/flights/check`` answers the same questions without starting."""
    body = payload or {}
    if isinstance(body.get("steps"), list):
        try:
            # No stored steps: a step given here never inherits a secret by id.
            body = dict(body, steps=_phone_safe_steps(request.scope, body["steps"]))
        except StepRefused as err:
            return _step_refused(err)
    subject = body.get("subject")
    intake = (
        isinstance(subject, dict)
        and str(subject.get("kind") or "").strip().lower() in _INTAKE_SUBJECTS
    )
    if _lanes.is_lane_route(body.get("plan_id")) and not intake:
        # Commit / Push / Open a PR / Merge when green: the session's lane.
        status, out = await _lanes.start_route(body)
        return JSONResponse(out, status_code=status)
    if body.get("grounded"):
        return await _start_grounded(body)
    if intake:
        return await _start_intake(body, subject)
    if "steps" in body and not isinstance(body["steps"], list):
        return _bad_step(_flights.PlanError("steps is a list", "steps"))
    refused = await asyncio.to_thread(_preflight_refusal, body)
    if refused is not None:
        return refused
    absorbed: list = []
    try:
        flight = await _driver.start(body, absorbed)
    except _flights.PlanError as err:
        return _bad_step(err)
    except _flights.FlightError as err:
        return _err(err, {"unknown_step": "start_at"})
    return JSONResponse({"flight": flight, "absorbed": absorbed}, status_code=202)


def _lane_target(title: str) -> str:
    """The lane the session's own record carries ("leave" when none)."""
    lane = _lanes.lane_dto(title) or {}
    return str(lane.get("target") or "leave")


def _set_lane_back(title: str, lane: str) -> None:
    """Put the session's lane back to ``lane`` when it differs (never
    raises: a lane that cannot be restored leaves the rest of the undo)."""
    lane = lane or "leave"
    if _lane_target(title) == lane:
        return
    try:
        _lanes.set_lane(title, lane)
    except Exception as err:  # noqa: BLE001 — LaneError, a store error
        _log.warning("switch: lane of %s not put back to %s: %s", title, lane, err)


def _done_stops(f: Optional[dict]) -> int:
    if not f:
        return 0
    states = f.get("step_states") or {}
    return sum(
        1
        for s in _flights.own_steps(f)
        if (states.get(s.get("id")) or {}).get("state") == "done"
    )


async def _switch_back(title: str, back_to: str, lane: str) -> dict:
    """Fly ``back_to`` again on ``title`` at the first stop it had not
    finished (blocking work in threads), with the lane it had. Raises the
    ``again`` refusals."""
    await asyncio.to_thread(_set_lane_back, title, lane)
    if not back_to:
        return {"flight": None}
    return await _driver.again(back_to, {"title": title, "at": _flights.RESUME})


@router.post("/api/flights/switch")
async def flights_switch(payload: Optional[dict] = None) -> JSONResponse:
    """Switch a session's route (SPEC §7.5) → 202 ``{"flight", "from",
    "kept", "route", "undo"}``.

    Body ``{title, plan_id, start_at?}``: the route the session is on stops
    where it is (cancelled; its work and branch stay) and ``plan_id`` starts
    on the same session at its first stop after the leading Agent stop (the
    agent's work so far is that stop), or at ``start_at`` (Start at…).
    ``plan_id`` may be one of the four lane routes (the session's lane is
    armed, no flight) or ``"none"``, Just the agent (nothing starts). A
    saved route starts at once, or waits ``ready`` for Run while Settings ›
    Experimental "Picked routes wait for Run" is on (``flights.PICKED``). A
    switch away from a lane disarms it. When the new route refuses to
    start, the old one is flown again where it was and the refusal is the
    answer.

    ``from`` is the replaced route's id ("" when there was none), ``kept``
    the number of its done stops, ``undo`` the body that undoes this switch:
    ``{title, back_to, lane}`` — ``back_to`` flies that route again at the
    first stop it had not finished (``flight_driver.again``), ``lane`` puts
    the session's lane back. 400 ``needs_title`` / ``needs_plan``; 404
    ``unknown_session`` / ``unknown_plan``; 409 ``same_route`` (already on
    it, no ``start_at``) or ``not_yours`` (``back_to`` flew another
    session); the start's refusals."""
    body = payload or {}
    title = str(body.get("title") or "").strip()
    if not title:
        return JSONResponse(
            {"error": "needs_title", "detail": "which session", "field": "title"},
            status_code=400,
        )
    srv = _driver._server()
    if title not in srv.ENGINE.instances:
        return JSONResponse(
            {
                "error": "unknown_session",
                "detail": "no session %s" % title,
                "field": "title",
            },
            status_code=404,
        )
    old = await asyncio.to_thread(_flights.for_session, title)
    lane_before = await asyncio.to_thread(_lane_target, title)
    back = "back_to" in body
    back_to = str(body.get("back_to") or "").strip()
    plan_id = str(body.get("plan_id") or "").strip()
    start_at = str(body.get("start_at") or "").strip()
    if back and back_to:
        prior = _flights.get(back_to)
        if prior is None:
            return JSONResponse(
                {
                    "error": "unknown_flight",
                    "detail": "no such route",
                    "field": "back_to",
                },
                status_code=404,
            )
        if prior.get("session") != title:
            return JSONResponse(
                {
                    "error": "not_yours",
                    "detail": "that route ran on %s"
                    % (prior.get("session") or "another session"),
                    "field": "back_to",
                },
                status_code=409,
            )
        if old is not None and old["id"] == back_to:
            # Already back (a second Undo): nothing to do.
            return JSONResponse(
                {
                    "flight": _driver.flight_dto(old),
                    "from": back_to,
                    "kept": 0,
                    "route": old.get("plan_id") or "",
                    "undo": None,
                },
                status_code=202,
            )
    elif not back:
        if not plan_id:
            return JSONResponse(
                {"error": "needs_plan", "detail": "which route", "field": "plan_id"},
                status_code=400,
            )
        lane_route = _lanes.is_lane_route(plan_id)
        if plan_id != _lanes.JUST_THE_AGENT and not lane_route:
            plan = _flights.get_plan(plan_id)
            if plan is None:
                return JSONResponse(
                    {
                        "error": "unknown_plan",
                        "detail": "no such saved route",
                        "field": "plan_id",
                    },
                    status_code=404,
                )
            try:
                _flights.start_cursor(plan, start_at, attach=True)
            except _flights.FlightError as err:
                return _err(err, {"unknown_step": "start_at"})
        same = (
            (old is not None and old.get("plan_id") == plan_id)
            or (
                old is None
                and lane_route
                and _lanes.route_of_lane(lane_before) == plan_id
            )
            or (
                old is None
                and plan_id == _lanes.JUST_THE_AGENT
                and lane_before == "leave"
            )
        )
        if same and not start_at:
            return JSONResponse(
                {
                    "error": "same_route",
                    "detail": "%s is on that route already" % title,
                    "field": "plan_id",
                },
                status_code=409,
            )
    # Stop the route it is on, where it is: its work and branch stay.
    if old is not None:
        try:
            await asyncio.to_thread(_driver.operate, old["id"], "cancel")
        except _flights.FlightError as err:
            return _err(err)
    undo = {"title": title, "back_to": old["id"] if old else "", "lane": lane_before}
    kept = _done_stops(old)

    async def _restore() -> None:
        try:
            await _switch_back(title, undo["back_to"], lane_before)
        except (_flights.FlightError, _flights.PlanError) as err:
            _log.warning("switch: %s not put back on its route: %s", title, err)

    async def _answer(flight: Optional[dict], route: str) -> JSONResponse:
        # The tile reads the session's row from the instances snapshot, which
        # the tick rebuilds every 4 s: publish this one row now, so the tile
        # shows the new route as the toast says it (judge 3, D8: the tile
        # still said "Put on a route" for 10 s).
        await asyncio.to_thread(srv._republish_session, title)
        return JSONResponse(
            {
                "flight": flight,
                "from": undo["back_to"],
                "kept": kept,
                "route": route,
                "undo": undo,
            },
            status_code=202,
        )

    if back:
        try:
            out = await _switch_back(title, back_to, str(body.get("lane") or "leave"))
        except _flights.PlanError as err:
            await _restore()
            return _bad_step(err)
        except _flights.FlightError as err:
            await _restore()
            return _err(err, {"unknown_step": "at"})
        flight = out.get("flight")
        return await _answer(flight, (flight or {}).get("plan_id") or "")
    if plan_id == _lanes.JUST_THE_AGENT:
        await asyncio.to_thread(_set_lane_back, title, "leave")
        return await _answer(None, plan_id)
    if _lanes.is_lane_route(plan_id):
        status, out = await _lanes.start_route(
            {"title": title, "plan_id": plan_id, "by": "user"}
        )
        if status >= 300:
            await _restore()
            return JSONResponse(out, status_code=status)
        return await _answer(None, plan_id)
    # A switch replaces the route: a lane the session carried is not folded
    # in as leading stops, it is disarmed (undo puts it back).
    await asyncio.to_thread(_set_lane_back, title, "leave")
    try:
        flight = await _driver.start(
            {
                "title": title,
                "plan_id": plan_id,
                "start_at": start_at,
                "absorb_fasttrack": False,
                "by": "user",
                # A person picked it: at once, or ready for Run while
                # "Picked routes wait for Run" is on (flights.PICKED).
                "start_on": _flights.PICKED,
            }
        )
    except _flights.PlanError as err:
        await _restore()
        return _bad_step(err)
    except _flights.FlightError as err:
        await _restore()
        return _err(err, {"unknown_step": "start_at"})
    return await _answer(flight, plan_id)


@router.post("/api/pr-review")
async def pr_review_run(payload: Optional[dict] = None) -> JSONResponse:
    """Run the PR review route on an open PR (docs/flights.md "Run the PR
    review on an open PR"): ``{"session"?: title, "pr_url"?: url, "plan"?:
    id or name, "by"?}`` → 200 ``{"mode": "started" | "inserted" |
    "created", "session", "flight", "stops": [{id, kind, title}]}``
    (:func:`core.pr_review.run_pr_review`). 400 ``no_plan`` (none given,
    ``flights.pr_review_plan`` unset) / ``needs_target`` / ``bad_pr_url``;
    404 ``unknown_session`` / ``unknown_plan``; 409 ``paused`` / ``held`` /
    ``too_many_steps``. Creating a session for the PR passes Intake's own
    refusals through (404 no such open PR, 409 already starting, 502)."""
    from backend.web.core import pr_review, ticket_start

    body = payload if isinstance(payload, dict) else {}

    def _s(key: str) -> str:
        v = body.get(key)
        return v.strip() if isinstance(v, str) else ""

    by = _s("by") or "user"
    if not (by == "user" or by.startswith("agent:")):
        by = "user"
    try:
        out = await pr_review.run_pr_review(
            session_title=_s("session") or None,
            pr_url=_s("pr_url") or None,
            plan=_s("plan") or None,
            by=by,
        )
    except _flights.PlanError as err:
        return _bad_step(err)
    except _flights.FlightError as err:
        return _err(err)
    except ticket_start.LaunchError as err:
        return JSONResponse(err.body, status_code=err.status)
    return JSONResponse(out)


@router.get("/api/flights/default-place")
def flights_default_place() -> JSONResponse:
    """The default folder (``{folder}``, ``~`` folded): where a chain runs
    when no session is picked — for the place picker."""
    import os

    from backend.config.settings import load_settings

    try:
        folder = str(load_settings().general.default_folder or "").strip()
    except Exception:  # noqa: BLE001
        folder = ""
    shown = folder or _driver.DEFAULT_PLACE
    home = os.path.expanduser("~")
    if shown.startswith(home):
        shown = "~" + shown[len(home) :]
    return JSONResponse({"folder": shown})


# --- An intake source's default stops (docs/flights.md "A source's default
# stops, edited in the Sky (2026-11-02)"); the logic is core.flight_intake_default.


@router.get("/api/flights/intake-default")
def flights_intake_default(kind: str = "", target: str = "") -> JSONResponse:
    """``?kind=tickets|prs|issues&target=<source id | owner/repo>`` →
    ``{kind, target, label, plan_id, name, own, steps}``: what a new item
    from that source flies now. 400 ``bad_kind``, 404 ``unknown_source``."""
    try:
        return JSONResponse(_intake_default.resolve(kind, target))
    except _flights.FlightError as err:
        return _err(err)


@router.put("/api/flights/intake-default")
def flights_intake_default_put(
    request: Request,
    payload: Optional[dict] = None,
    allowed: bool = Depends(_web_auth.configure_allowed),
) -> JSONResponse:
    """Set a source's default stops: ``{kind, target, steps, name?}`` (saved
    as its own saved stop), ``{kind, target, plan_id}`` (``""`` = our
    built-in) or ``{from_flight}`` → the GET shape plus ``previous_plan_id``.
    400 ``bad_step`` with the field; 404 ``unknown_source`` /
    ``unknown_plan`` / ``unknown_flight`` / ``no_source``. Owner only, like
    the Intake dialog's saves (a source decides what its tickets run)."""
    if not allowed:
        return _web_auth.configure_refused()
    body = dict(payload or {})
    if isinstance(body.get("steps"), list):
        # Saved over the plan the source flies now: its secret options are
        # kept as any plan save keeps them (:func:`_phone_safe_steps`).
        stored = _intake_default.current_steps(body.get("kind"), body.get("target"))
        try:
            body["steps"] = _phone_safe_steps(request.scope, body["steps"], stored)
        except StepRefused as err:
            return _step_refused(err)
    try:
        return JSONResponse(_intake_default.put(body))
    except _flights.PlanError as err:
        return _bad_step(err)
    except _flights.FlightError as err:
        return _err(err)


@router.get("/api/flights/intake-default/for-flight/{flight_id}")
def flights_intake_default_for_flight(flight_id: str) -> JSONResponse:
    """The GET shape for the source ``flight_id`` came from (its subject, or
    the source an editor chain edits); 404 ``unknown_flight`` /
    ``no_source``."""
    try:
        return JSONResponse(_intake_default.for_flight(flight_id))
    except _flights.FlightError as err:
        return _err(err)


@router.get("/api/flights/{flight_id}")
def flights_get(flight_id: str) -> JSONResponse:
    f = _flights.get(flight_id)
    if f is None:
        return JSONResponse({"error": "unknown_flight"}, status_code=404)
    return JSONResponse({"flight": _driver.flight_dto(f)})


@router.delete("/api/flights/{flight_id}")
def flights_delete(flight_id: str) -> Response:
    """204 (a flight still in the air must be cancelled first: 409; a grounded
    one goes at once)."""
    try:
        _driver.remove(flight_id)
    except _flights.FlightError as err:
        return _err(err)
    return Response(status_code=204)


def _op(
    flight_id: str, op: str, step: str = "", note: str = "", by: str = ""
) -> JSONResponse:
    try:
        flight = _driver.operate(flight_id, op, step, note, by=by)
    except _flights.FlightError as err:
        return _err(err)
    return JSONResponse({"flight": flight})


def _change(
    flight_id: str, op: str, step: str = "", raw=None, at=None, group=None
) -> JSONResponse:
    try:
        flight = _driver.change_steps(flight_id, op, step, raw, at, group)
    except _flights.PlanError as err:
        return _bad_step(err)
    except _flights.FlightError as err:
        return _err(err)
    return JSONResponse({"flight": flight})


@router.post("/api/flights/{flight_id}/steps")
def flights_step_add(
    flight_id: str, request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """``{"step": Step, "at"?: int}`` → ``{"flight"}``: appended, or inserted
    at ``at`` (after the current step: 409 ``in_progress``); 409 ``finished``
    unless the flight is running, waiting on you, paused or grounded.
    ``{"plan_id", "at"?}`` adds that saved stop's steps as one new group (404
    ``unknown_plan``); ``{"steps": [Step], "at"?, "group"?: {name}}`` adds
    several, one new group when ``group`` is given. ``{"step", "parallel_with":
    sid, "at"?}`` (round 20) puts the step in ``sid``'s parallel group (one
    is made when ``sid`` has none): after its last member, or at ``at``
    within it; 400 ``not_parallel_safe`` names a kind that can't."""
    body = dict(payload or {})
    try:  # new steps: no stored ones to inherit from
        if isinstance(body.get("steps"), list):
            body["steps"] = _phone_safe_steps(request.scope, body["steps"])
        if isinstance(body.get("step"), dict):
            body["step"] = _phone_safe_steps(request.scope, [body["step"]])[0]
    except StepRefused as err:
        return _step_refused(err)
    if body.get("plan_id"):
        return _change(
            flight_id, "add_plan", raw=str(body["plan_id"]), at=body.get("at")
        )
    if "steps" in body:
        if body.get("group") is not None and not isinstance(body["group"], dict):
            return _err(_flights.FlightError("bad_group", 400, "group is {name}"))
        return _change(
            flight_id,
            "add_steps",
            raw=body["steps"],
            at=body.get("at"),
            group=body.get("group"),
        )
    if not isinstance(body.get("step"), dict):
        return _bad_step(_flights.PlanError("step is an object", "step"))
    if body.get("parallel_with"):
        return _change(
            flight_id,
            "add_parallel",
            str(body["parallel_with"]),
            raw=body["step"],
            at=body.get("at"),
        )
    return _change(flight_id, "add", raw=body["step"], at=body.get("at"))


@router.patch("/api/flights/{flight_id}/steps/{step_id}")
def flights_step_edit(
    flight_id: str, step_id: str, request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """``{title?, config?, on_fail?, halt?, when?, group?}`` on a step still ahead →
    ``{"flight"}``; ``{halt}`` alone may also mark / clear the current step;
    ``group: {name}`` renames the step's group, ``null`` takes the step out.
    ``{pos: {x, y} | null}`` is layout only: allowed on ANY step.
    ``{parallel: null}`` takes the step out of its parallel group (it flies
    right after it); ``{parallel_with: sid}`` moves it into ``sid``'s group
    (making one) — round 20, steps still ahead only.

    Every option is checked as strictly as a plan's when it is saved, a
    grounded route's too (400 ``bad_step`` with ``field`` = ``step.config.…``):
    on the ground only an option still to be filled in (an empty prompt or
    command) may wait until take-off."""
    payload = dict(payload or {})
    if isinstance(payload.get("config"), dict):
        f = _flights.get(flight_id) or {}
        stored = [s for s in f.get("steps") or () if s.get("id") == step_id]
        try:
            payload["config"] = _phone_safe_steps(
                request.scope, [{"id": step_id, "config": payload["config"]}], stored
            )[0]["config"]
        except StepRefused as err:
            return _step_refused(err)
    refused = _grounded_patch_refusal(flight_id, step_id, payload)
    if refused is not None:
        return refused
    return _change(flight_id, "edit", step_id, raw=payload or {})


def _grounded_patch_refusal(
    flight_id: str, step_id: str, patch
) -> Optional[JSONResponse]:
    """A grounded route checks a stop's config leniently (a block may be
    incomplete until take-off), which silently turned a bad option into its
    default. Refuse a bad VALUE now, with its field; only a required option
    left empty may wait for take-off."""
    if not isinstance(patch, dict) or not (
        set(patch) & {"title", "config", "on_fail", "when", "halt"}
    ):
        return None
    f = _flights.get(flight_id)
    if f is None or f.get("state") != _flights.GROUNDED:
        return None
    ids = [s["id"] for s in f["steps"]]
    if step_id not in ids:
        return None
    i = ids.index(step_id)
    raw = copy.deepcopy(f["steps"][i])
    for key in ("title", "config", "on_fail", "halt", "when"):
        if key in patch:
            raw[key] = patch[key]
    if "when" in patch and not str(patch["when"] or "").strip():
        raw.pop("when", None)
    refusal = _strict_refusal(raw, i, set(ids) - {step_id})
    if refusal is None or refusal[1]:
        return None  # fine, or still to be filled in: take-off checks it
    err = refusal[0]
    return _bad_step(
        _flights.PlanError(
            err.message,
            re.sub(r"^steps\[\d+\]", "step", str(err.field or "")),
            getattr(err, "code", "") or "bad_step",
        )
    )


@router.delete("/api/flights/{flight_id}/steps/{step_id}")
def flights_step_remove(flight_id: str, step_id: str, group: int = 0) -> JSONResponse:
    """A step out of the flight → ``{"flight"}``: one ahead just goes, a flown
    one shifts the cursor down, the CURRENT one pauses the flight right before
    the step that followed (``reason: "stop removed"``) and stops its side
    effects. ``?group=1`` removes every step of the step's group."""
    return _change(flight_id, "remove_group" if group else "remove", step_id)


@router.post("/api/flights/{flight_id}/group")
def flights_group(flight_id: str, payload: Optional[dict] = None) -> JSONResponse:
    """``{"steps": [sid], "name"}`` → ``{"flight", "group"}``: steps side by
    side, each able to change, become one stop (409 ``in_progress``, 400
    ``bad_group``)."""
    body = payload or {}
    try:
        flight, group = _driver.group_steps(
            flight_id, body.get("steps"), body.get("name")
        )
    except _flights.FlightError as err:
        return _err(err)
    return JSONResponse({"flight": flight, "group": group})


@router.post("/api/flights/{flight_id}/ungroup")
def flights_ungroup(flight_id: str, payload: Optional[dict] = None) -> JSONResponse:
    """``{"group": gid}`` → ``{"flight"}``: every step of the group loses it
    (404 ``unknown_group``)."""
    return _change(flight_id, "ungroup", str((payload or {}).get("group") or ""))


@router.post("/api/flights/{flight_id}/attach")
async def flights_attach(
    flight_id: str, payload: Optional[dict] = None
) -> JSONResponse:
    """``{"title"}`` → ``{"flight"}``: a grounded flight bound to that live
    session takes off (404 ``unknown_session``; 409 ``in_flight`` /
    ``not_grounded``). ``{"title": "", "repo_path", "program"?, "model"?,
    "in_place"?, "prompt"?}`` creates the session first. ``start_on``
    (round 19; absent = ``"now"``): ``"prompt"`` / ``"run"`` bind it
    ``ready`` — nothing starts, a created session gets no prompt."""
    try:
        flight = await _driver.attach(flight_id, payload or {})
    except _flights.PlanError as err:
        # An incomplete block (a Split with no prompts): named by field, so
        # the board can open that stop's dialog.
        return _bad_step(err)
    except _flights.FlightError as err:
        return _err(err)
    return JSONResponse({"flight": flight})


@router.post("/api/flights/{flight_id}/layout")
def flights_layout(flight_id: str, payload: Optional[dict] = None) -> JSONResponse:
    """``{"positions": {<sid>: {x, y} | null}}`` → ``{"flight"}``: free
    positions on the Sky (docs/flights.md "Round 18: Free positions") —
    layout only, so any step of any flight; ``null`` clears one, unknown ids
    are ignored (400 ``bad_layout`` when ``positions`` is not an object)."""
    try:
        flight = _driver.layout(flight_id, (payload or {}).get("positions"))
    except _flights.FlightError as err:
        return _err(err)
    return JSONResponse({"flight": flight})


@router.post("/api/flights/{flight_id}/steps/{step_id}/split_off")
def flights_step_split_off(
    flight_id: str, step_id: str, payload: Optional[dict] = None
) -> JSONResponse:
    """``{"pos"?: {x, y}}`` → ``{"flight", "chain"}``: the step and every one
    after it leave into a new grounded flight (``chain``), the first one at
    ``pos`` (docs/flights.md "Round 18: Split off"). 409 ``not_pending`` when
    any of them has started, 409 ``whole_chain`` for the first step."""
    try:
        flight, chain = _driver.split_off(
            flight_id, step_id, (payload or {}).get("pos")
        )
    except _flights.FlightError as err:
        return _err(err)
    return JSONResponse({"flight": flight, "chain": chain})


@router.post("/api/flights/{flight_id}/steps/{step_id}/move")
def flights_step_move(
    flight_id: str, step_id: str, payload: Optional[dict] = None
) -> JSONResponse:
    """``{"at": int}`` → ``{"flight"}``: a step still ahead moved to index
    ``at`` of the final list (past the end = last); the step and ``at`` both
    after the current step (409 ``in_progress``)."""
    return _change(flight_id, "move", step_id, at=(payload or {}).get("at"))


@router.post("/api/flights/{flight_id}/steps/{step_id}/done")
def flights_step_done(
    flight_id: str, step_id: str, payload: Optional[dict] = None
) -> JSONResponse:
    """Done on a step waiting on you → ``{"flight"}``. A Wait for me stop is
    ticked off (``note`` goes to its history); a Verify stop waiting for your
    confirm is "Confirm verified"; a Verify stop parked because you had to do
    something runs again ("I did it"). Done never passes a Verify stop's open
    steps: one still waiting on its steps is 409 (answer them, or Skip it);
    a Verify stop whose failure was handed to you takes Done. 409
    ``not_waiting`` on a stop that does not need you now."""
    return _op(flight_id, "done", step_id, str((payload or {}).get("note") or ""))


@router.post("/api/flights/{flight_id}/steps/{step_id}/skip")
def flights_step_skip(
    flight_id: str, step_id: str, payload: Optional[dict] = None
) -> JSONResponse:
    """``{"by"?: "agent:<title>"}`` → ``{"flight"}``. The note names who
    skipped ("skipped by you" for the person) and, for a review stop, the
    rounds it had run. 409 ``already_done`` on a stop that finished, 409
    ``behind`` on one the route has passed."""
    return _op(flight_id, "skip", step_id, by=str((payload or {}).get("by") or ""))


@router.post("/api/flights/{flight_id}/steps/{step_id}/retry")
def flights_step_retry(flight_id: str, step_id: str) -> JSONResponse:
    return _op(flight_id, "retry", step_id)


@router.post("/api/flights/{flight_id}/steps/{step_id}/op/{name}")
def flights_step_op(
    flight_id: str, step_id: str, name: str, payload: Optional[dict] = None
) -> JSONResponse:
    """A plug-in kind's own operation on one of its stops (docs/flights.md
    "Round 15": ``Kind.ops``); the body is the operation's own."""
    try:
        return JSONResponse(_driver.step_op(flight_id, step_id, name, payload))
    except _flights.PlanError as err:
        return _bad_step(err)
    except _flights.FlightError as err:
        return _err(err)


@router.post("/api/instances/{title}/route/{verb}")
async def instance_route_action(
    title: str, verb: str, request: Request, payload: Optional[dict] = None
) -> JSONResponse:
    """Move a session's OWN route on, by its title (core.session_route):
    ``verb`` one of retry / skip / done / resume / skip_paused; body
    ``{step?, note?}`` — ``step`` the stop the card showed, a guard (409
    ``moved_on`` when the route has moved past it), never an address. A
    ``<device>::<title>`` rides the device proxy to the device the route
    runs on (one hop, your own devices; a peer's shared session is 409 at
    its rows middleware). → ``{"ok", "flight"}`` (the row's fresh
    ``flight``); 404 ``no_route``; 409 ``not_now`` / the route's refusals."""
    from backend.web.core import guests as _guests
    from backend.web.core import session_route as _session_route

    if _guests.scope_guest(request) is not None:
        return JSONResponse(
            {"error": "not for a guest link", "code": "guest"}, status_code=403
        )
    body = payload or {}
    status, out = await asyncio.to_thread(
        _session_route.act,
        title,
        verb,
        str(body.get("step") or ""),
        str(body.get("note") or ""),
    )
    return JSONResponse(out, status_code=status)


@router.post("/api/flights/{flight_id}/jump")
def flights_jump(flight_id: str, payload: Optional[dict] = None) -> JSONResponse:
    step = str((payload or {}).get("step") or "")
    if not step:
        return JSONResponse({"error": "step required"}, status_code=400)
    return _op(flight_id, "jump", step)


@router.post("/api/flights/{flight_id}/again")
async def flights_again(flight_id: str, payload: Optional[dict] = None) -> JSONResponse:
    """Fly an ended route again → 202 ``{"flight", "from", "session",
    "how"}`` (``flight_driver.again``): body ``{at?, title?}`` — ``at`` a
    stop id of the route (absent / ``"resume"`` = the first stop it had not
    finished), ``title`` the session to fly it on (default its own; gone →
    the one holding its branch, or its closed session reopened). 404
    ``not_found`` / ``unknown_session``; 409 ``in_flight`` (still going, or
    that session is on a route), ``not_flown``, ``session_gone``; 400
    ``unknown_step``; the pre-check's refusals as a start's."""
    body = payload or {}
    try:
        out = await _driver.again(flight_id, body)
    except _flights.PlanError as err:
        if isinstance(err, _driver.PreflightError):
            return JSONResponse(
                {
                    "error": err.code or "preflight",
                    "detail": err.message,
                    "field": err.field,
                    "problems": err.problems,
                    **({"session": err.session} if err.session else {}),
                },
                status_code=409 if err.session else 400,
            )
        return _bad_step(err)
    except _flights.FlightError as err:
        return _err(err, {"unknown_step": "at"})
    return JSONResponse(out, status_code=202)


@router.post("/api/flights/{flight_id}/pause")
def flights_pause(flight_id: str) -> JSONResponse:
    return _op(flight_id, "pause")


@router.post("/api/flights/{flight_id}/resume")
def flights_resume(flight_id: str) -> JSONResponse:
    return _op(flight_id, "resume")


@router.post("/api/flights/{flight_id}/cancel")
def flights_cancel(flight_id: str) -> JSONResponse:
    return _op(flight_id, "cancel")


@router.post("/api/flights/{flight_id}/run")
def flights_run(flight_id: str) -> JSONResponse:
    """▶ Run (docs/flights.md "Round 19"): a ``ready`` flight takes off at
    its first stop → ``{"flight"}`` (409 ``not_ready`` otherwise; 400
    ``bad_step`` naming a stop not ready to fly)."""
    try:
        flight = _driver.run(flight_id)
    except _flights.PlanError as err:
        return _bad_step(err)
    except _flights.FlightError as err:
        return _err(err)
    return JSONResponse({"flight": flight})


@router.patch("/api/flights/{flight_id}")
def flights_rename(flight_id: str, payload: dict) -> JSONResponse:
    """The flight's own name (docs/flights.md "Round 13"): ``{plan_name}``;
    and how a ready flight starts (round 19): ``{start_on: "prompt" | "run"
    | "now"}`` — ready only (409 ``not_ready``), ``"now"`` runs it."""
    body = payload or {}
    if "start_on" not in body:
        return _op(flight_id, "rename", "", str(body.get("plan_name") or ""))
    try:
        if "plan_name" in body:
            # One write: a refusal of either half changes nothing.
            name = str(body.get("plan_name") or "")

            def both(f: dict) -> None:
                _flights.op_rename(f, name)
                _flights.op_start_on(f, body.get("start_on"))

            flight = _driver._changed(flight_id, both)
        else:
            flight = _driver.set_start_on(flight_id, body.get("start_on"))
    except _flights.PlanError as err:
        return _bad_step(err)
    except _flights.FlightError as err:
        return _err(err)
    return JSONResponse({"flight": flight})


# A plug-in kind's own routes (an inbound hook, a listing), next to these.
for _plug_router in _kinds.routers():
    router.include_router(_plug_router)
