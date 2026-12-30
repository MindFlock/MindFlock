"""Sign in another of your computers' accounts from here (SPEC §13.2, OD-28).

From studio-laptop, *Add an account on mac-mini* runs the agent's own sign-in
ON mac-mini, in a terminal shown here. Only the terminal's text crosses the
link: the login lands in mac-mini's account folder, and nothing — no login
file, token or key — is copied to or kept on this computer.

Two halves, one per computer:

* **The far side** (the computer that holds the account, :func:`host_start`
  and friends, ``/api/remote-login/host…``). It takes a request only from
  one of the person's own computers (:func:`member_caller`): the fleet key as
  the ``Authorization: Bearer`` header — never a cookie, a ``?token=``, this
  computer's own access token, a paired phone's or a guest's sign-in — from a
  live member of the roster that is not this computer, over a link that says
  it is that member (its tailnet address, the devices tunnel, or this machine
  itself). It then runs only the known sign-in command of a known agent
  (:data:`AGENTS`, the provider's own ``login_command``), for an account it
  creates itself from a name it checks (:func:`clean_label`): the account id
  and folder are made here, nothing the caller sent becomes part of a command
  line, a path or an environment variable. The window ends with the command
  (no shell after it, ``then_shell=False``).

* **The near side** (the computer you sit at, :func:`start` and friends,
  ``/api/remote-login…``): only for the person at this computer
  (``auth.privileged``, never relayed, never a phone). It sends the fleet key
  only to a member under the MagicDNS name the roster recorded, on this key
  epoch (``remote.fleet_key_for``), and believes the answer only with a proof
  that the far side holds the same key (:func:`proof`, an HMAC over a fresh
  nonce, both computers' names and the sign-in's id) — the key proves each
  side to the other. It then bridges the browser's terminal to the far
  side's, bytes and resize frames only.

**It ends by itself** (:func:`_watch`, :func:`end`): when the account is
signed in (typing stops at once; the window closes a moment later), when
either side closes it, when the link drops (the far terminal's socket goes
away), when nobody opened the terminal within :data:`ATTACH_GRACE`, and after
:data:`TTL` whatever happens. One sign-in at a time per account, at most
:data:`MAX_OPEN` on a computer. An account it made that did not end signed in
is removed again (``profile_home.discard_new_account``), so a sign-in that
fails leaves nothing behind.

**Nothing is written down.** Neither half logs, emits or reports the
terminal's text or anything typed into it (a pasted code); the far side's id
travels in a header (:data:`HEADER`), never in a URL. Records live in memory
only: a restart ends every sign-in, which is the safe direction.

A computer whose hello does not say ``remote_login`` (an older MindFlock) is
not offered this; the web UI says "Open <name>'s settings" there instead.
"""

from __future__ import annotations

import asyncio
import hashlib
import hmac
import json
import re
import secrets
import threading
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

#: The protocol this build speaks — advertised in the remote hello.
PROTO = 1
#: A sign-in ends after this long, whatever happens.
TTL = 15 * 60.0
#: … and this soon when nobody opened its terminal.
ATTACH_GRACE = 60.0
#: Seconds between looks at the account (signed in yet? window still there?).
POLL = 1.0
#: After the sign-in lands, the window stays this long so its last words
#: reach the screen (typing is already off).
SIGNED_IN_GRACE = 2.0
#: A login file without the CLI naming its account yet: wait this many looks
#: for the name (to tell "the same account as Personal") before taking it.
_NAMELESS_LOOKS = 3
#: Ended sign-ins answer their state this long, then are forgotten.
ENDED_KEEP = 120.0
#: At most this many sign-ins run on one computer at once.
MAX_OPEN = 3
#: The agents an account can be added for from another computer. Claude
#: Code's sign-in prints a link and takes the code back typed into its
#: terminal, which works from any browser. Codex's ``codex login`` waits for
#: the browser to call back on ITS computer's localhost, which a browser on
#: another computer can't reach, so Codex accounts are added there.
AGENTS = ("claude",)
#: The far side's id for one sign-in, carried in this header (never a URL).
HEADER = "X-MindFlock-Sign-In"
#: The far side's routes (the near side calls these).
HOST_START = "/api/remote-login/host"
HOST_STATE = "/api/remote-login/host/state"
HOST_CLOSE = "/api/remote-login/host/close"
HOST_TERMINAL = "/api/remote-login/host/terminal"

LABEL_MAX = 60
_ID_RE = re.compile(r"^[a-f0-9]{32}$")
_NONCE_RE = re.compile(r"^[a-f0-9]{32,64}$")
_DEVICE_RE = re.compile(r"^[a-z0-9][a-z0-9-]{0,62}$")
#: Anything below a space, DEL and the C1 controls, and the bidi overrides.
_BAD_CHARS = re.compile(r"[\x00-\x1f\x7f-\x9f\u202a-\u202e\u2066-\u2069]")
_PROOF_TAG = "mindflock-remote-sign-in/1"

#: What the far side answers when it refuses who asks: the same words
#: whatever the reason, so a caller learns nothing about which check failed.
NOT_YOURS = "only one of your own computers can open a sign-in here"

_LOCK = threading.RLock()


# --------------------------------------------------------------------------- #
# The proof both sides compute
# --------------------------------------------------------------------------- #
def proof(key: str, nonce: str, far: str, near: str, login_id: str) -> str:
    """HMAC-SHA256 under the fleet key over a fresh nonce, the far and the
    near computer's names and the sign-in's id: what the far side answers so
    the near side knows it talked to a holder of the same key."""
    msg = "\n".join((_PROOF_TAG, nonce, far, near, login_id))
    return hmac.new(
        str(key).encode("utf-8"), msg.encode("utf-8"), hashlib.sha256
    ).hexdigest()


def _self_key() -> str:
    from backend.web.core import remote

    return str(remote.self_identity().get("key") or "")


# --------------------------------------------------------------------------- #
# Who may ask (the far side)
# --------------------------------------------------------------------------- #
def _header(scope, name: str) -> str:
    want = name.lower().encode("latin-1")
    for k, v in scope.get("headers") or []:
        if k == want:
            return v.decode("latin-1").strip()
    return ""


def _bearer(scope) -> str:
    raw = _header(scope, "authorization")
    return raw[7:].strip() if raw.lower().startswith("bearer ") else ""


def _link_is(scope, claimed: str) -> bool:
    """Whether the link the request came over says it is ``claimed``: the
    devices tunnel (its handshake already proved the fleet key), a tailnet
    address that discovery knows as that computer (a tailnet source address
    is bound to its node's key), or this machine itself (no proxy hop). A LAN
    address, an unvouched proxy hop, or a tailnet address of anything else
    (a phone, someone else's node) is refused."""
    from backend.web.core import auth, remote, tailnet_trust

    if auth.tunneled(scope):
        return True
    ip = tailnet_trust.peer_ip(scope)
    if ip:
        return bool(claimed) and remote.device_for_ip(ip) == claimed
    peer = scope.get("mf_peer") or scope.get("client")
    if not peer:
        return False
    return tailnet_trust.is_loopback(peer[0]) and not tailnet_trust.has_forward_headers(
        scope
    )


def member_caller(scope) -> str:
    """The roster key of the member computer asking, or ``""``.

    All of: the fleet key as the bearer header (constant-time; a cookie, a
    ``?token=``, this computer's own token or a phone's or guest's sign-in
    never count — the auth gate may have let those in, this does not); the
    ``X-MindFlock-Remote`` marker naming a live member that is not this
    computer; and the link agreeing (:func:`_link_is`). Never raises."""
    try:
        from backend.web.core import fleet

        if not fleet.key_valid(_bearer(scope)):
            return ""
        claimed = _header(scope, "x-mindflock-remote").lower()
        if not _DEVICE_RE.match(claimed) or claimed == _self_key():
            return ""
        if not fleet.is_member(claimed):
            return ""
        return claimed if _link_is(scope, claimed) else ""
    except Exception:  # noqa: BLE001 — refuse rather than 500
        return ""


# --------------------------------------------------------------------------- #
# The account name, checked here
# --------------------------------------------------------------------------- #
def clean_label(raw) -> Tuple[str, str]:
    """``(label, "")`` for a name an account may have, else ``("", why)``.
    Plain text only: no control or direction-changing characters, at most
    :data:`LABEL_MAX` characters, at least one letter or digit."""
    if not isinstance(raw, str):
        return "", "Give the account a name."
    label = " ".join(raw.split())
    if not label:
        return "", "Give the account a name."
    if _BAD_CHARS.search(raw):
        return "", "Use plain letters, digits and spaces in the name."
    if len(label) > LABEL_MAX:
        return "", "Keep the name under %d characters." % LABEL_MAX
    if not account_id_for(label, []):
        return "", "Use at least one letter or digit in the name."
    return label, ""


def account_id_for(label: str, taken: List[str]) -> str:
    """The id a new account is saved under, made from its name and unique
    among ``taken`` ("work", "work-2", …) — the rule Add an account uses.
    ``""`` when the name makes none. Only ``[a-z0-9_-]``: safe as a folder
    name and in the sign-in window's name."""
    base = re.sub(r"[^a-z0-9_-]+", "-", label.strip().lower())
    base = re.sub(r"^[-_]+|-+$", "", base)[:60]
    if not base:
        return ""
    if base == "default":
        base = "default-2"
    used = set(taken)
    if base not in used:
        return base
    for n in range(2, 100):
        if base + "-" + str(n) not in used:
            return base + "-" + str(n)
    return ""


def _plan_account(agent: str, label: str) -> Tuple[str, str]:
    """The id a new ``agent`` account named ``label`` would get here:
    ``(id, "")``, or ``("", why)`` when the name is taken or makes none."""
    from backend.config import settings as settings_store

    rows = settings_store.load_settings_strict().auth_profiles.to_dict()
    rows = list(rows.get("profiles") or [])
    for r in rows:
        if str(r.get("kind") or "account") != "account":
            continue
        if str(r.get("provider") or "claude") != agent:
            continue
        name = str(r.get("label") or r.get("id") or "").strip().lower()
        if name == label.lower():
            return "", "There's already an account named %s there." % (
                r.get("label") or r.get("id")
            )
    pid = account_id_for(label, [str(r.get("id") or "") for r in rows])
    if not pid:
        return "", "Use at least one letter or digit in the name."
    return pid, ""


def _create_account(agent: str, label: str) -> Tuple[str, str]:
    """Add an ``account`` for ``agent`` named ``label`` to this computer's
    accounts. ``(id, "")`` or ``("", why)``. The id, the kind and the agent
    are set here; the folder is the default one under the MindFlock home."""
    from backend.config import settings as settings_store

    with _LOCK:
        pid, why = _plan_account(agent, label)
        if why:
            return "", why
        current = settings_store.load_settings_strict()
        rows = list(current.auth_profiles.to_dict().get("profiles") or [])
        rows.append({"id": pid, "label": label, "kind": "account", "provider": agent})
        settings_store.set_auth_profiles(rows)
    return pid, ""


def _sign_in_state(account: str) -> Tuple[bool, bool, List[str]]:
    """``(has_a_login, named, same_as)`` for ``account``: a login file (or,
    where the CLI keeps it elsewhere, the account it names), whether the CLI
    named the account yet, and the labels of other logins that are the same
    account. Read from the account's folder: no network, never a token."""
    from backend.providers import auth_profiles as ap
    from backend.providers import profile_home as ph

    p = ap.get_profile(account)
    if p is None:
        return False, False, []
    who = ph.identity(p)
    has = ph.has_login(p) is True or bool(who)
    if not has:
        return False, False, []
    return True, bool(who), (ph.same_account_as(p) if who else [])


# --------------------------------------------------------------------------- #
# The far side's sign-ins
# --------------------------------------------------------------------------- #
@dataclass
class Login:
    id: str
    agent: str
    account: str
    label: str
    by: str
    session: str
    started: float
    deadline: float
    state: str = "open"  # open → signed_in | ended
    reason: str = ""
    same: List[str] = field(default_factory=list)
    kept: str = ""  # why a made account could not be removed again
    attached: bool = False
    input_closed: bool = False
    nameless: int = 0
    ended_at: float = 0.0
    ws: object = None
    task: object = None


_LOGINS: Dict[str, Login] = {}


def _prune(now: float) -> None:
    for lid, rec in list(_LOGINS.items()):
        if rec.state != "open" and now - rec.ended_at > ENDED_KEEP:
            _LOGINS.pop(lid, None)


def _open_count() -> int:
    return sum(1 for r in _LOGINS.values() if r.state == "open")


def get(login_id: str, caller: str) -> Optional[Login]:
    """The sign-in ``login_id`` when ``caller`` started it, else None."""
    if not _ID_RE.match(login_id or ""):
        return None
    with _LOCK:
        rec = _LOGINS.get(login_id)
    if rec is None or not hmac.compare_digest(rec.by, caller or ""):
        return None
    return rec


def public(rec: Login) -> dict:
    """What the far side says about one sign-in: its state and why it ended
    — never what was on its screen."""
    return {
        "state": rec.state,
        "reason": rec.reason,
        "same": list(rec.same),
        "kept": rec.kept,
        "label": rec.label,
        "account": rec.account,
        "agent": rec.agent,
        "left": max(0, int(rec.deadline - time.time())) if rec.state == "open" else 0,
    }


async def host_start(caller: str, body: dict) -> Tuple[dict, int]:
    """Open a sign-in for one of the person's own computers (``caller``,
    already proven by :func:`member_caller`): make the account named in
    ``body["label"]`` for ``body["agent"]`` and run that agent's sign-in in
    its folder. ``({"id", "account", "label", "agent", "proof", "ttl"}, 200)``
    or ``({"error"}, status)``."""
    from backend import providers
    from backend.providers import profile_home
    from backend.web.core import fleet, provider_login

    body = body if isinstance(body, dict) else {}
    agent = str(body.get("agent") or "").strip().lower()
    nonce = str(body.get("nonce") or "")
    if agent not in AGENTS:
        return {
            "error": "only Claude Code accounts can be added from another computer"
        }, 400
    if not _NONCE_RE.match(nonce):
        return {"error": "bad request"}, 400
    p = providers.get(agent)
    if p is None or p.name != agent or profile_home.spec_for(agent) is None:
        return {"error": "that agent isn't set up on this computer"}, 409
    if not provider_login._login_command_for(agent):
        return {"error": "that agent has no sign-in on this computer"}, 409
    label, why = clean_label(body.get("label"))
    if why:
        return {"error": why}, 400
    now = time.time()
    with _LOCK:
        _prune(now)
        if _open_count() >= MAX_OPEN:
            return {"error": "Other sign-ins are open there. Close one first."}, 429
    try:
        account, why = await asyncio.to_thread(_plan_account, agent, label)
        if not why and await asyncio.to_thread(
            provider_login.login_session_live, agent, account
        ):
            # One at a time per account (a window of that name is open).
            return {"error": "A sign-in for %s is already open there." % label}, 409
        if not why:
            account, why = await asyncio.to_thread(_create_account, agent, label)
    except Exception as err:  # noqa: BLE001 — an unreadable store, a disk error
        return {"error": "couldn't add the account there: %s" % err}, 500
    if why:
        return {"error": why}, 409
    session, err = await asyncio.to_thread(
        provider_login.ensure_login_session, agent, account, False
    )
    if err is not None:
        await asyncio.to_thread(provider_login.kill_session, session)
        await asyncio.to_thread(_discard, account)
        return {"error": "couldn't start the sign-in there: %s" % err}, 500
    rec = Login(
        id=secrets.token_hex(16),
        agent=agent,
        account=account,
        label=label,
        by=caller,
        session=session,
        started=now,
        deadline=now + TTL,
    )
    with _LOCK:
        _LOGINS[rec.id] = rec
    rec.task = asyncio.create_task(_watch(rec))
    key = fleet.fleet_key()
    return {
        "id": rec.id,
        "account": account,
        "label": label,
        "agent": agent,
        "ttl": int(TTL),
        "proof": proof(key, nonce, _self_key(), caller, rec.id),
    }, 200


def _discard(account: str) -> str:
    """Remove an account this module made; ``""`` or why it stays."""
    from backend.providers import profile_home

    try:
        res = profile_home.discard_new_account(account)
    except Exception as err:  # noqa: BLE001
        return str(err)
    return "" if res.get("discarded") else str(res.get("reason") or "")


async def end(rec: Login, reason: str) -> None:
    """End ``rec`` once: typing off, the window closed, the account removed
    again unless it ended signed in, the terminal's socket closed."""
    from backend.web.core import provider_login

    with _LOCK:
        if rec.state != "open":
            return
        rec.state = "ending"
        rec.input_closed = True
    has, _named, same = await asyncio.to_thread(_sign_in_state, rec.account)
    if has and reason not in ("signed_in", "same_account"):
        # Signed in just as it was closed: it is signed in.
        reason = "same_account" if same else "signed_in"
    await asyncio.to_thread(provider_login.kill_session, rec.session)
    kept = ""
    if reason != "signed_in":
        kept = await asyncio.to_thread(_discard, rec.account)
    with _LOCK:
        rec.state = "signed_in" if reason == "signed_in" else "ended"
        rec.reason = reason
        rec.same = list(same) if reason == "same_account" else []
        rec.kept = kept
        rec.ended_at = time.time()
    ws = rec.ws
    if ws is not None:
        try:
            await ws.close(code=1000)
        except Exception:  # noqa: BLE001 — already gone
            pass


async def _watch(rec: Login) -> None:
    """Look at ``rec`` every :data:`POLL` seconds until it ends (see the
    module docstring for every way it does)."""
    from backend.web.core import provider_login

    try:
        while rec.state == "open":
            await asyncio.sleep(POLL)
            if rec.state != "open":
                return
            now = time.time()
            if now >= rec.deadline:
                await end(rec, "time")
                return
            if not rec.attached and now - rec.started > ATTACH_GRACE:
                await end(rec, "never_opened")
                return
            has, named, same = await asyncio.to_thread(_sign_in_state, rec.account)
            if has:
                rec.input_closed = True  # nothing more is typed into it
                rec.nameless = 0 if named else rec.nameless + 1
                if named or rec.nameless >= _NAMELESS_LOOKS:
                    await asyncio.sleep(SIGNED_IN_GRACE)
                    await end(rec, "same_account" if same else "signed_in")
                    return
                continue
            live = await asyncio.to_thread(
                provider_login.login_session_live, rec.agent, rec.account
            )
            if not live:
                await end(rec, "finished")
                return
    except asyncio.CancelledError:
        raise
    except Exception:  # noqa: BLE001 — never leave a sign-in open on a fault
        await end(rec, "finished")


async def host_close(rec: Login) -> dict:
    await end(rec, "closed")
    return public(rec)


def _is_resize(text) -> bool:
    try:
        j = json.loads(text)
    except (TypeError, ValueError):
        return False
    return isinstance(j, dict) and j.get("type") == "resize"


class _GatedSocket:
    """The terminal's socket as the terminal pump sees it: once the sign-in
    is over (``rec.input_closed``) nothing typed reaches the window any
    more — only resize frames pass. Everything else is the socket's own."""

    def __init__(self, ws, rec: Login) -> None:
        self._ws = ws
        self._rec = rec

    async def receive(self):
        while True:
            msg = await self._ws.receive()
            if msg.get("type") != "websocket.receive" or not self._rec.input_closed:
                return msg
            if msg.get("text") is not None and _is_resize(msg["text"]):
                return msg

    def __getattr__(self, name):
        return getattr(self._ws, name)


async def host_terminal(ws, rec: Login) -> None:
    """Attach the (accepted) socket ``ws`` to ``rec``'s window. Once: a
    second attach is refused. When the socket goes away — closed, or the
    link dropped — the sign-in ends."""
    from backend.web.core import pty_run

    with _LOCK:
        if rec.state != "open" or rec.attached:
            busy = True
        else:
            busy = False
            rec.attached = True
            rec.ws = ws
    if busy:
        await ws.close(code=4409)
        return
    try:
        await pty_run.serve(_GatedSocket(ws, rec), rec.session)
    except Exception:  # noqa: BLE001 — the socket went away
        pass
    finally:
        rec.ws = None
        await end(rec, "link")


async def shutdown() -> None:
    """End every open sign-in (the server is stopping)."""
    with _LOCK:
        recs = [r for r in _LOGINS.values() if r.state == "open"]
    for rec in recs:
        try:
            await end(rec, "closed")
        except Exception:  # noqa: BLE001
            pass


# --------------------------------------------------------------------------- #
# The near side: the computer you sit at
# --------------------------------------------------------------------------- #
@dataclass
class Far:
    ref: str
    device: str
    label: str
    account: str
    agent: str
    far_id: str
    started: float
    deadline: float
    state: str = "open"
    reason: str = ""
    same: List[str] = field(default_factory=list)
    kept: str = ""
    bridged: bool = False


_FAR: Dict[str, Far] = {}
_FAR_MAX = 8


def _prune_far(now: float) -> None:
    for ref, f in list(_FAR.items()):
        if now > f.deadline + ENDED_KEEP:
            _FAR.pop(ref, None)


def _target(device: str) -> Tuple[Optional[dict], str]:
    """``(device snapshot, fleet key)`` when ``device`` is one of the
    person's own computers right now: reachable, on this computer's roster
    under its recorded MagicDNS name, saying it is in this group, on this key
    epoch. ``(None, "")`` otherwise."""
    from backend.web.core import remote

    if not _DEVICE_RE.match(device or ""):
        return None, ""
    dev = next((d for d in remote.fleet_devices() if d.get("key") == device), None)
    key = remote.fleet_key_for(device) if dev else ""
    if not dev or not key:
        return None, ""
    return dev, key


def _name(dev: Optional[dict], device: str) -> str:
    return str((dev or {}).get("host") or device)


def _agent_word(agent: str) -> str:
    return {"claude": "Claude Code", "codex": "Codex"}.get(agent, agent)


def outcome_text(f: Far, name: str) -> str:
    """The sentence the window shows when the sign-in is over."""
    if f.state == "signed_in" or f.reason == "signed_in":
        return "Signed in. %s's accounts list shows %s." % (name, f.label)
    if f.reason == "same_account":
        same = ", ".join(
            "your own login" if s == "your own login" else s for s in f.same
        )
        return (
            "That's the same account as %s on %s, so it adds no room. "
            "Sign in with a different one." % (same or "another one", name)
        )
    why = {
        "closed": "Closed before the sign-in finished.",
        "link": "The link to %s dropped, so the sign-in ended." % name,
        "time": "The sign-in ended after 15 minutes.",
        "never_opened": "The sign-in ended because its terminal never opened.",
        "finished": "The sign-in ended without signing in.",
        "gone": "%s no longer knows this sign-in." % name,
    }.get(f.reason, "The sign-in ended.")
    if f.kept:
        return "%s %s stays on %s: %s." % (why, f.label, name, f.kept.rstrip("."))
    return "%s Nothing was added on %s." % (why, name)


def near_public(f: Far) -> dict:
    from backend.web.core import remote

    dev = next((d for d in remote.fleet_devices() if d.get("key") == f.device), None)
    name = _name(dev, f.device)
    out = {
        "ref": f.ref,
        "device": f.device,
        "name": name,
        "label": f.label,
        "agent": f.agent,
        "state": f.state,
        "reason": f.reason,
        "left": max(0, int(f.deadline - time.time())) if f.state == "open" else 0,
    }
    if f.state != "open":
        out["text"] = outcome_text(f, name)
    return out


def _take(f: Far, body) -> None:
    """Fold the far side's state answer into ``f``."""
    if not isinstance(body, dict):
        return
    state = str(body.get("state") or "")
    if state in ("signed_in", "ended"):
        f.state = state
        f.reason = str(body.get("reason") or "")[:32]
        f.same = [str(s)[:LABEL_MAX] for s in (body.get("same") or [])][:8]
        f.kept = str(body.get("kept") or "")[:200]


async def start(device: str, agent: str, label: str) -> Tuple[dict, int]:
    """Ask ``device`` to open a sign-in for a new ``agent`` account named
    ``label``. ``({"ref", …}, 200)`` or ``({"error", …}, status)``; an
    older computer answers ``{"older": true}`` (409)."""
    from backend.web.core import remote

    dev, key = _target(device)
    if dev is None:
        return {
            "error": "That isn't one of your computers, or it can't be reached now."
        }, 404
    name = _name(dev, device)
    if int(dev.get("remote_login") or 0) < PROTO:
        return {
            "error": "Open %s's settings to add an account there." % name,
            "older": True,
        }, 409
    if agent not in AGENTS:
        return {
            "error": "only Claude Code accounts can be added from another computer"
        }, 400
    label, why = clean_label(label)
    if why:
        return {"error": why}, 400
    nonce = secrets.token_hex(16)
    status, body = await remote.post_json(
        dev,
        HOST_START,
        {"agent": agent, "label": label, "nonce": nonce},
        timeout=30.0,
        bearer=key,
    )
    body = body if isinstance(body, dict) else {}
    if status == 0:
        return {"error": "Couldn't reach %s." % name}, 502
    if status != 200:
        err = str(body.get("error") or "")[:300] or "%s said no (%d)." % (name, status)
        return {"error": err}, status if 400 <= status < 500 else 502
    far_id = str(body.get("id") or "")
    got = str(body.get("proof") or "")
    want = proof(key, nonce, device, _self_key(), far_id)
    if not _ID_RE.match(far_id) or not hmac.compare_digest(got, want):
        # Whatever answered does not hold the key: say nothing more to it.
        return {"error": "%s couldn't prove it is one of your computers." % name}, 502
    now = time.time()
    f = Far(
        ref=secrets.token_hex(16),
        device=device,
        label=str(body.get("label") or label)[:LABEL_MAX],
        account=str(body.get("account") or "")[:64],
        agent=agent,
        far_id=far_id,
        started=now,
        deadline=now + TTL,
    )
    with _LOCK:
        _prune_far(now)
        if len(_FAR) >= _FAR_MAX:
            oldest = min(_FAR.values(), key=lambda x: x.started)
            _FAR.pop(oldest.ref, None)
        _FAR[f.ref] = f
    return near_public(f), 200


def near_get(ref: str) -> Optional[Far]:
    if not _ID_RE.match(ref or ""):
        return None
    with _LOCK:
        return _FAR.get(ref)


def _far_headers(device: str, key: str, far_id: str) -> dict:
    from backend.web.core import remote

    headers = remote._headers_for(device, bearer=key)
    headers[HEADER] = far_id
    return headers


async def near_state(f: Far) -> dict:
    """``f``'s state, asked of the far side while it is open."""
    from backend.web.core import remote

    if f.state == "open":
        dev, key = _target(f.device)
        if dev is not None and remote.aiohttp is not None:
            try:
                session = await remote._http_session()
                async with session.get(
                    dev["base_url"] + HOST_STATE,
                    headers=_far_headers(f.device, key, f.far_id),
                    timeout=remote.aiohttp.ClientTimeout(total=5),
                ) as resp:
                    body = await remote._read_json(resp)
                    if resp.status == 404:
                        f.state, f.reason = "ended", "gone"
                    elif resp.status == 200:
                        _take(f, body)
            except Exception:  # noqa: BLE001 — unreachable now: ask again later
                pass
        if f.state == "open" and time.time() > f.deadline + 30:
            f.state, f.reason = "ended", "time"
    return near_public(f)


async def near_close(f: Far) -> dict:
    """Close ``f`` on the far side (it ends there and removes the account it
    made unless it is signed in)."""
    from backend.web.core import remote

    if f.state == "open":
        dev, key = _target(f.device)
        if dev is not None and remote.aiohttp is not None:
            try:
                session = await remote._http_session()
                async with session.post(
                    dev["base_url"] + HOST_CLOSE,
                    headers=_far_headers(f.device, key, f.far_id),
                    timeout=remote.aiohttp.ClientTimeout(total=10),
                ) as resp:
                    body = await remote._read_json(resp)
                    if resp.status == 200:
                        _take(f, body)
                    elif resp.status == 404:
                        f.state, f.reason = "ended", "gone"
            except Exception:  # noqa: BLE001
                pass
        if f.state == "open":
            f.state, f.reason = "ended", "closed"
    return near_public(f)


async def near_terminal(ws, f: Far) -> None:
    """Bridge the browser's (accepted) socket ``ws`` to ``f``'s terminal on
    the far side: bytes both ways, and resize frames — nothing else, nothing
    kept. Ends with the far side, the browser, or the time limit; when the
    browser goes first the far side is told to close."""
    from backend.web.core import remote

    dev, key = _target(f.device)
    if f.state != "open" or f.bridged or dev is None or remote.aiohttp is None:
        await ws.close(code=4409 if f.bridged else 4404)
        return
    f.bridged = True
    url = dev["base_url"] + HOST_TERMINAL
    url = ("wss" if url.startswith("https") else "ws") + url[url.index("://") :]
    browser_left = False
    try:
        session = await remote._http_session()
        async with session.ws_connect(
            url, headers=_far_headers(f.device, key, f.far_id), heartbeat=20
        ) as peer:

            async def browser_to_far() -> None:
                nonlocal browser_left
                while True:
                    m = await ws.receive()
                    if m.get("type") == "websocket.disconnect":
                        browser_left = True
                        return
                    if m.get("type") != "websocket.receive":
                        continue
                    if m.get("bytes") is not None:
                        await peer.send_bytes(m["bytes"])
                    elif m.get("text") is not None:
                        await peer.send_str(m["text"])

            async def far_to_browser() -> None:
                async for pm in peer:
                    if pm.type == remote.aiohttp.WSMsgType.BINARY:
                        await ws.send_bytes(pm.data)
                    elif pm.type == remote.aiohttp.WSMsgType.TEXT:
                        await ws.send_text(pm.data)
                    else:
                        return

            left = max(1.0, f.deadline + 5 - time.time())
            tasks = {
                asyncio.create_task(browser_to_far()),
                asyncio.create_task(far_to_browser()),
            }
            _done, pending = await asyncio.wait(
                tasks, timeout=left, return_when=asyncio.FIRST_COMPLETED
            )
            for t in pending:
                t.cancel()
            if browser_left:
                await near_close(f)
            await peer.close()
    except Exception:  # noqa: BLE001 — the far side couldn't be reached
        pass
    await near_state(f)
    try:
        await ws.close(code=1000)
    except Exception:  # noqa: BLE001
        pass
