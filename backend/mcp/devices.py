"""The device tools: ``list_devices``, ``send_session`` and ``send_files``.

A mixin of :class:`backend.mcp.tools.Toolbox` (kept apart only for size).
All are thin calls of the server: ``GET /api/devices``, ``POST
/api/instances/{title}/send-to-device`` (push the branch — or carry it as a
git bundle when the device has no checkout — start a session on that device
ON the branch, hand it a brief: :mod:`backend.web.core.send_session`) and
``POST /api/instances/{title}/send-files`` (files into that device's inbox:
:mod:`backend.web.core.send_files`). Nothing here reads a file; the server
picks, filters, checksums and streams.

Who may send which session: the ship rule (:meth:`Policy.require_ship`) —
the caller's OWN session or one it manages (its descendants under scope
``children``), never a remote or pending row, never a team-run member, and
never past a ship lane the user set below ``push`` (a send pushes; a file
send follows the same rule — it carries the session's work away). It is the
stricter of the two candidates: "message/route any session" would let any
session push and carry off another's work, while every session may still
send ITSELF — the case the owner asks for ("send tripwire to my Mac").
"""

from __future__ import annotations

import time
import urllib.parse
from typing import Any, Dict, List, Optional, Tuple

from backend import client
from backend.mcp.protocol import ToolContext, ToolError

__all__ = ["DeviceTools", "D_LIST_DEVICES", "D_SEND_SESSION", "D_SEND_FILES"]

#: The server pushes (≤ 90 s), asks the device for its checkout and creates
#: the session there (≤ 60 s): the HTTP call gets room for all of it.
SEND_TIMEOUT_S = 200.0
#: A file send / bundle streams up to transfers.max_mb over the tailnet.
FILES_TIMEOUT_S = 1800.0
#: How long a send waits by default for one of your computers that is not
#: answering (asleep, rebooting, a network blip) — and at most (wait_s).
QUIET_WAIT_S = 60
QUIET_WAIT_MAX_S = 900
#: How often a waiting send asks again.
QUIET_RETRY_S = 10.0
#: The server's refusals that mean "that computer is not answering now".
_QUIET_CODES = ("no_device", "device_offline")


def _clock_words(ts: float, now: float) -> str:
    """When something was last heard: "11:46", or "Dec 27 11:46" past a
    day; "" when never."""
    if not ts:
        return ""
    fmt = "%H:%M" if now - ts < 86400 else "%b %d %H:%M"
    return time.strftime(fmt, time.localtime(ts))


D_LIST_DEVICES = (
    "The user's other computers for send_session / send_files / "
    "spawn_session(device=): {name, device, os, online, can_send, linked,"
    " sessions, quiet_since?} and this_device. Either name works, case "
    "and punctuation ignored. A quiet linked one stays listed, offline."
)
D_SEND_SESSION = (
    "Send a session to another of the user's computers (\"send tripwire to"
    ' my Mac"): pushes its branch (never force), starts a session there '
    "on that branch with a brief (what it was for, commits, last reply, "
    "your note). No checkout there: the branch goes as a git bundle into "
    "a new repo (paths= only those folders). via auto | git | bundle. "
    "Only git and the brief travel. title: you (default) or one you "
    "manage. Refused with uncommitted changes; a linked computer that is "
    "not answering is waited for (wait_s, default 60). Returns {title: "
    "<device>::<title>, via, branch, repo_path, caveats}."
)
D_SEND_FILES = (
    "Send files or folders from your worktree to another of your "
    "computers: a new folder there (<mindflock home>/inbox/<this "
    "device>/<id>/), SHA-256 checked, never run. Left out and listed: "
    "git-ignored, symlinks, .git, agent config and secrets (.env, keys; "
    "include_secrets only with the user's opt-in). to_session: tell a "
    "session there; note alone: start one in that folder. wait_s as "
    "send_session. A branch's work: send_session."
)


def _obj(props: dict, required: Tuple[str, ...] = ()) -> dict:
    out: Dict[str, Any] = {
        "type": "object",
        "properties": props,
        "additionalProperties": False,
    }
    if required:
        out["required"] = list(required)
    return out


S_LIST_DEVICES = _obj({})
S_SEND_SESSION = _obj(
    {
        "device": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200,
            "description": "the device to send it to (list_devices)",
        },
        "title": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200,
            "description": "session title (default: yourself)",
        },
        "note": {
            "type": "string",
            "maxLength": 1500,
            "description": "what the session should do there",
        },
        "via": {
            "type": "string",
            "enum": ["auto", "git", "bundle"],
            "description": "auto (default): git when the device has the repo, "
            "else a bundle",
        },
        "paths": {
            "type": "array",
            "items": {"type": "string", "minLength": 1, "maxLength": 500},
            "maxItems": 50,
            "description": "send only these repo paths, as a bundle",
        },
        "wait_s": {
            "type": "integer",
            "minimum": 0,
            "maximum": QUIET_WAIT_MAX_S,
            "default": QUIET_WAIT_S,
            "description": "how long to wait for a computer that is not answering",
        },
    },
    ("device",),
)
S_SEND_FILES = _obj(
    {
        "device": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200,
            "description": "the device to send them to (list_devices)",
        },
        "paths": {
            "type": "array",
            "items": {"type": "string", "minLength": 1, "maxLength": 1000},
            "minItems": 1,
            "maxItems": 100,
            "description": "files or folders in your worktree",
        },
        "note": {
            "type": "string",
            "maxLength": 1500,
            "description": "what they are for / what to do with them there",
        },
        "to_session": {
            "type": "string",
            "maxLength": 200,
            "description": "a session on that device to tell (its own title there)",
        },
        "include_secrets": {
            "type": "boolean",
            "description": "also send .env/keys/credentials (needs the user's "
            "Settings opt-in)",
        },
        "title": {
            "type": "string",
            "minLength": 1,
            "maxLength": 200,
            "description": "session to send from (default: yourself)",
        },
        "wait_s": {
            "type": "integer",
            "minimum": 0,
            "maximum": QUIET_WAIT_MAX_S,
            "default": QUIET_WAIT_S,
            "description": "how long to wait for a computer that is not answering",
        },
    },
    ("device", "paths"),
)


_QUOTES = str.maketrans(
    {c: "'" for c in "\u2018\u2019\u201a\u201b\u2032\u02bc\uff07`\u00b4"}
)


def name_key(name: str) -> str:
    """How a device name compares (the server's ``remote.name_key``; this
    package stays stdlib-only): case, punctuation, spaces vs hyphens and
    curly quotes ignored."""
    import unicodedata

    text = unicodedata.normalize("NFKC", str(name or "")).translate(_QUOTES)
    return "".join(ch for ch in text.casefold() if ch.isalnum())


def is_device_row(row: Optional[dict], title: str) -> bool:
    """A ``<device>::<title>`` row of one of the user's OWN devices (not a
    session another person shares over a peer link)."""
    return "::" in str(title or "") and not (
        isinstance(row, dict) and row.get("remote_peer") is True
    )


class DeviceTools:
    """The device handlers; mixed into ``Toolbox``."""

    # -- sessions THIS session started on another device ------------------- #
    def remote_control(self, flock, target: str, action: str, text: str = "") -> dict:
        """Act on ``<device>::<title>`` that the caller started there:
        ``status`` / ``message`` / ``close`` — through this server's
        ``/api/instances/{me}/remote-control``; the device checks that this
        session started it and refuses anything else."""
        me = flock.self_title
        if not me:
            raise ToolError(
                "acting on %r needs a MindFlock session identity: only the "
                "session that started it there may" % target
            )
        self.policy.require_write(flock, "acting on a session on another device")
        try:
            resp = self.api.post(
                self.api.inst_path(me, "/remote-control"),
                {"target": target, "action": action, "text": text},
                timeout=60.0,
            )
        except client.ApiError as err:
            code = err.payload.get("code") if isinstance(err.payload, dict) else ""
            if code == "not_origin":
                raise ToolError(
                    "%s: %s. Sessions on another device are read-only here "
                    "unless YOU started them (send_session, send_files, "
                    "spawn_session device=) or placement put them there "
                    "(message and status only)." % (target, err.message)
                ) from None
            raise ToolError("%s(%s): %s" % (action, target, err.message)) from None
        return resp if isinstance(resp, dict) else {}

    def _place_spawn(self, args: dict, flock):
        """``spawn_session(device="auto")`` → ``(args, placement)``: ask the
        server's placement (docs/placement.md) where the task fits. Here →
        ``device`` is dropped and it is an ordinary child of yours. Another
        device → ``device`` names it and ``repo_path`` becomes that device's
        own checkout of the same repo, then :meth:`_spawn_on_device` applies
        all of its rules (no fence, no red zones, your program, the ship
        lane). Any doubt keeps it here."""
        args = dict(args)
        args.pop("device", None)
        body = {
            "prompt": args.get("prompt") or "",
            "repo_path": args.get("repo_path") or "",
            "general": bool(args.get("general")),
            "program": args.get("program") or "",
            "spawned": True,
            "resolve": True,
        }
        # What the spawn asks for that only THIS device can honour (a fence,
        # an account, a model, launch flags, its own folder): placement keeps
        # it here and says why, rather than start it elsewhere without them.
        for theirs, ours in (
            ("only", "only"),
            ("keep_out", "keep_out"),
            ("account", "profile_id"),
            ("model", "profile_model"),
            ("launch_args", "launch_args"),
            ("in_place", "in_place"),
        ):
            if args.get(theirs) not in (None, "", False, [], {}):
                body[ours] = args.get(theirs)
        if not body["repo_path"] and not body["general"]:
            me = flock.self_title
            row = flock.local.get(me) if me else None
            body["repo_path"] = str((row or {}).get("path") or "")
        try:
            d = self.api.post("/api/placement/decide", body, timeout=20.0)
        except client.ApiError:
            return args, {
                "device": "",
                "reason": "Auto → here: placement did not answer",
            }
        d = d if isinstance(d, dict) else {}
        placed = {
            "device": "" if d.get("here") else str(d.get("device") or ""),
            "reason": str(d.get("reason") or ""),
        }
        if not d.get("active") or d.get("here") or d.get("blocked"):
            placed["device"] = ""
            return args, placed
        target = str(d.get("target_repo_path") or "")
        if not target and not body["general"]:
            placed["device"] = ""
            placed["reason"] = "Auto → here: %s has no checkout of this repo" % (
                d.get("label") or d.get("device")
            )
            return args, placed
        args["device"] = placed["device"]
        if target:
            args["repo_path"] = target
        return args, placed

    def _spawn_on_device(self, args: dict, flock) -> dict:
        """``spawn_session(device=…)``: start a session on another of the
        user's devices, as THIS session's — it reports back here and closes
        itself there once done. Not a local child: address it as
        ``<device>::<title>``."""
        me = flock.self_title
        if not me:
            raise ToolError(
                "spawn_session(device=) needs a MindFlock session identity: the "
                "session there reports back to the one that started it"
            )
        # The ship rule (a lane the user set below push stops it) — and
        # nothing that would let a bounded session start an UNbounded agent
        # elsewhere: the receiving device cannot enforce this one's fence or
        # red zones, so a session that has either may not do it at all.
        self.policy.require_ship(flock, me, "spawn_session(device=)", depth="push")
        my_row = flock.local.get(me) or {}
        order = my_row.get("order") if isinstance(my_row.get("order"), dict) else {}
        fence = order.get("fence") if isinstance(order, dict) else None
        if isinstance(fence, dict) and (fence.get("only") or fence.get("keep_out")):
            raise ToolError(
                "spawn_session(device=) is refused for a session with a fence: "
                "another device cannot enforce your fence, so the session there "
                "would not have it. Ask the user to start it there, or to lift "
                "your fence first"
            )
        rz = my_row.get("redzone") if isinstance(my_row.get("redzone"), dict) else {}
        if rz.get("zones"):
            raise ToolError(
                "spawn_session(device=) is refused while red zones apply to you: "
                "another device cannot enforce them. Ask the user to start it "
                "there"
            )
        mine = str(my_row.get("program") or "")
        program = str(args.get("program") or "").strip() or mine
        if mine and program != mine:
            raise ToolError(
                "spawn_session(device=) starts your own program (%s) only — not "
                "%r" % (mine, program)
            )
        device = str(args.get("device") or "").strip()
        repo = str(args.get("repo_path") or "").strip()
        if not repo:
            raise ToolError(
                "spawn_session(device=) needs repo_path: a folder ON %s (its "
                "repository there — that device's paths, not yours)" % device
            )
        try:
            listing = self.api.get("/api/devices", timeout=15.0)
        except client.ApiError as err:
            raise self._api_error(err, "spawn_session") from None
        want = name_key(device)
        hits = [
            d
            for d in (listing or {}).get("devices") or []
            if isinstance(d, dict)
            and want in {name_key(d.get("device") or ""), name_key(d.get("host") or "")}
        ]
        linked = [
            d
            for d in hits
            if (d.get("member") and d.get("same_fleet")) or d.get("has_token")
        ]
        if hits and not linked:
            # Never a machine that merely shares the tailnet (a gate-off
            # MindFlock is drivable without any credential).
            raise ToolError(
                "%s is on the tailnet but is not one of the user's devices — "
                "they add it in Settings → Your devices first"
                % (hits[0].get("host") or hits[0].get("device"))
            )
        hits = linked
        if len(hits) != 1:
            names = ", ".join(
                "%s (%s)" % (d.get("host"), d.get("device")) for d in hits
            )
            raise ToolError(
                "no single device named %r%s — list_devices names them"
                % (device, ": did you mean " + names if names else "")
            )
        dev = hits[0]
        if not dev.get("connected"):
            raise ToolError(
                "%s is not answering or does not take sessions from here right "
                "now (list_devices: can_send)" % (dev.get("host") or dev.get("device"))
            )
        key = str(dev.get("device") or "")
        title = str(args.get("title") or "").strip() or "%s-remote" % me[:38]
        body: Dict[str, Any] = {
            "title": title,
            "repo_path": repo,
            "prompt": args["prompt"],
            "spawned": True,
            "origin": {"session": me, "by": "agent"},
        }
        if args.get("in_place"):
            body["in_place"] = True
        if program:
            body["program"] = program
        try:
            resp = self.api.post(
                "/api/devices/%s/fwd/api/instances" % urllib.parse.quote(key, safe=""),
                body,
                timeout=SEND_TIMEOUT_S,
            )
        except client.ApiError as err:
            raise ToolError(
                "spawn_session on %s: %s" % (dev.get("host") or key, err.message)
            ) from None
        resp = resp if isinstance(resp, dict) else {}
        out = {
            "title": "%s::%s" % (key, resp.get("title") or title),
            "device": key,
            "device_name": dev.get("host") or key,
            "status": resp.get("status") or "",
            "remote": True,
            "hint": "not your child: wait_for_session / read_output / "
            "send_message / kill_session on this <device>::<title>; it "
            "reports back here and closes itself there once done",
        }
        if resp.get("queued"):
            out["queued"] = True
        return out

    def _require_sendable(self, flock, title: str, action: str) -> None:
        """The ship rule — but a session that is not live because it was
        just closed (an auto-closed worker) says so, with the command that
        reopens it, instead of "no session named"."""
        if flock.row(title) is None:
            try:
                closed = self.api.get("/api/recently-closed", timeout=10.0)
            except client.ApiError:
                closed = []
            hits = [
                e
                for e in (closed if isinstance(closed, list) else [])
                if isinstance(e, dict) and e.get("title") == title
            ]
            if hits:
                raise ToolError(
                    "%s was closed (it is in Recently closed) — ask the user to "
                    "reopen it (`mindflock reopen %s`, or Recently closed in "
                    "the sidebar), then %s again" % (title, title, action)
                )
        self.policy.require_ship(flock, title, action, depth="push")

    # -- one of your computers that is not answering ---------------------- #
    def _members(self) -> List[dict]:
        """The linked computers (``GET /api/fleet`` members, this one left
        out), each with ``reachable``, ``last_seen`` and ``reason``; [] when
        the server cannot say. Discovery forgets a computer that stopped
        answering ~90 s ago; this roster does not."""
        try:
            resp = self.api.get("/api/fleet", timeout=10.0)
        except (client.ApiError, ToolError):
            return []
        rows = resp.get("members") if isinstance(resp, dict) else None
        return [
            m
            for m in rows or []
            if isinstance(m, dict) and m.get("key") and not m.get("self")
        ]

    def _quiet_member(self, name: str) -> Optional[dict]:
        """The linked computer called ``name`` when it is not answering."""
        want = name_key(name)
        for m in self._members():
            if want in (name_key(m.get("key")), name_key(m.get("host"))):
                return None if m.get("reachable") else m
        return None

    def _quiet_words(self, m: dict, waited: int) -> str:
        host = str(m.get("host") or m.get("key"))
        since = _clock_words(float(m.get("last_seen") or 0.0), self.clock())
        why = str(m.get("reason") or "").strip()
        return (
            "%s is one of your computers but is not answering%s%s; waited %ds. "
            "Nothing was sent. Call again once it is awake (wait_s up to %d "
            "waits longer), or pick another computer (list_devices)"
            % (
                host,
                " since %s" % since if since else "",
                " (%s)" % why if why else "",
                waited,
                QUIET_WAIT_MAX_S,
            )
        )

    def _post_to_device(
        self, args: dict, ctx: ToolContext, path: str, body: dict, timeout: float
    ) -> Any:
        """POST a send, waiting up to ``wait_s`` for a linked computer that
        is not answering: asked again every :data:`QUIET_RETRY_S` (the
        refusal comes before anything is pushed or sent, so asking again is
        safe). An unknown name is refused at once."""
        wait_s = int(args.get("wait_s", QUIET_WAIT_S))
        start = self.monotonic()
        quiet: Optional[dict] = None
        while True:
            try:
                return self.api.post(path, body, timeout=timeout)
            except client.ApiError as err:
                code = (
                    err.payload.get("code") if isinstance(err.payload, dict) else None
                )
                if code not in _QUIET_CODES:
                    raise
                quiet = self._quiet_member(body["device"]) or (
                    quiet if code == "device_offline" else None
                )
                if quiet is None and code == "no_device":
                    raise
                waited = int(self.monotonic() - start)
                if waited >= wait_s:
                    if quiet is None:
                        raise
                    raise ToolError(self._quiet_words(quiet, waited)) from None
                if waited == 0 and wait_s:
                    ctx.start_progress(wait_s)
                ctx.sleep(min(QUIET_RETRY_S, max(0.0, wait_s - waited)))

    def list_devices(self, args: dict, ctx: ToolContext) -> dict:
        try:
            resp = self.api.get("/api/devices", timeout=15.0)
        except client.ApiError as err:
            raise self._api_error(err, "list_devices") from None
        resp = resp if isinstance(resp, dict) else {}
        out = []
        for d in resp.get("devices") or []:
            if not isinstance(d, dict):
                continue
            linked = bool(d.get("member") and d.get("same_fleet")) or bool(
                d.get("has_token")
            )
            out.append(
                {
                    "name": d.get("host") or d.get("device"),
                    "device": d.get("device"),
                    "os": d.get("os") or "",
                    "online": bool(d.get("reachable")),
                    "can_send": bool(linked and d.get("connected")),
                    "linked": linked,
                    "sessions": int(d.get("sessions") or 0),
                    **({"error": d["error"]} if d.get("error") else {}),
                }
            )
        # A linked computer discovery has forgotten (quiet for over ~90 s) is
        # still yours: listed as not answering, with when it was last heard.
        listed = {name_key(d.get("device")) for d in out}
        now = self.clock()
        for m in self._members():
            since = _clock_words(float(m.get("last_seen") or 0.0), now)
            if name_key(m.get("key")) in listed:
                if since:
                    for d in out:
                        if (
                            name_key(d.get("device")) == name_key(m["key"])
                            and not d["online"]
                        ):
                            d["quiet_since"] = since
                continue
            if m.get("reachable"):
                continue
            out.append(
                {
                    "name": m.get("host") or m["key"],
                    "device": m["key"],
                    "os": "",
                    "online": False,
                    "can_send": False,
                    "linked": True,
                    "sessions": 0,
                    **({"quiet_since": since} if since else {}),
                    **({"why": m["reason"]} if m.get("reason") else {}),
                }
            )
        me = resp.get("self") if isinstance(resp.get("self"), dict) else {}
        # Linked devices first: the ones a send can reach.
        out.sort(key=lambda d: (not d["linked"], str(d.get("name") or "").lower()))
        return {
            "this_device": me.get("device") or "",
            "this_device_name": me.get("host") or me.get("device") or "",
            "devices": out,
        }

    def send_session(self, args: dict, ctx: ToolContext) -> dict:
        flock = self.flock()
        title = str(args.get("title") or "").strip() or (flock.self_title or "")
        if not title:
            raise ToolError(
                "send_session needs title: you are not inside a MindFlock session"
            )
        if "::" in title:
            raise ToolError(
                "%r already runs on another device; send it from there" % title
            )
        self._require_sendable(flock, title, "send_session")
        body = {
            "device": str(args["device"]).strip(),
            "note": args.get("note") or "",
            # Who sent it (the device shows "from <you> on <this device>",
            # and its reports come back to you).
            "from_session": flock.self_title or title,
            "started_by": "agent",
        }
        if args.get("via"):
            body["via"] = str(args["via"])
        if args.get("paths"):
            body["paths"] = [str(x) for x in args["paths"]]
        try:
            resp = self._post_to_device(
                args,
                ctx,
                self.api.inst_path(title, "/send-to-device"),
                body,
                SEND_TIMEOUT_S,
            )
        except client.ApiError as err:
            if (
                err.status == 404
                and "instance not found" not in err.message
                and (not isinstance(err.payload, dict) or not err.payload.get("code"))
            ):
                raise ToolError(
                    "this MindFlock server cannot send sessions to other devices "
                    "yet; update it"
                ) from None
            raise ToolError("send_session(%s): %s" % (title, err.message)) from None
        resp = resp if isinstance(resp, dict) else {}
        keep = (
            "title",
            "device",
            "via",
            "how",
            "branch",
            "pushed",
            "already_pushed",
            "commits",
            "repo_path",
            "bundle",
            "queued",
            "caveats",
        )
        out = {k: resp.get(k) for k in keep if k in resp}
        out["ok"] = True
        out["sent"] = title
        return out

    def send_files(self, args: dict, ctx: ToolContext) -> dict:
        flock = self.flock()
        title = str(args.get("title") or "").strip() or (flock.self_title or "")
        if not title:
            raise ToolError(
                "send_files needs title: you are not inside a MindFlock session"
            )
        if "::" in title:
            raise ToolError(
                "%r runs on another device; send its files from there" % title
            )
        self._require_sendable(flock, title, "send_files")
        body: Dict[str, Any] = {
            "device": str(args["device"]).strip(),
            "paths": [str(x) for x in args.get("paths") or []],
            "note": args.get("note") or "",
            "to_session": str(args.get("to_session") or "").strip(),
            "include_secrets": args.get("include_secrets") is True,
            "from_session": flock.self_title or title,
            "started_by": "agent",
        }
        try:
            resp = self._post_to_device(
                args,
                ctx,
                self.api.inst_path(title, "/send-files"),
                body,
                FILES_TIMEOUT_S,
            )
        except client.ApiError as err:
            if (
                err.status in (404, 405)
                and "instance not found" not in err.message
                and (not isinstance(err.payload, dict) or not err.payload.get("code"))
            ):
                raise ToolError(
                    "this MindFlock server cannot send files to other devices "
                    "yet; update it"
                ) from None
            raise ToolError("send_files(%s): %s" % (title, err.message)) from None
        resp = resp if isinstance(resp, dict) else {}
        keep = (
            "device",
            "path",
            "transfer_id",
            "files",
            "total_size",
            "total_sha256",
            "exec_stripped",
            "uncommitted",
            "skipped",
            "messaged",
            "title",
            "caveats",
        )
        out = {k: resp.get(k) for k in keep if k in resp}
        out["ok"] = True
        return out
