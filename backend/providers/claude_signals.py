"""Claude Code's own reports of its state, read from files it writes through
MindFlock's worktree-local settings, instead of from the screen.

Two feeds, both optional and both falling back to what MindFlock did before
(screen banners, the OAuth usage endpoint):

``StopFailure`` hook
    Claude Code fires ``StopFailure`` INSTEAD of ``Stop`` when a turn ends on
    an API error, with an ``error`` field naming why (``rate_limit``,
    ``authentication_failed``, ``billing_error``, … — the docs list eleven
    values; verified against the hooks reference and the 2.1.341 binary,
    2026-12-09). The hook writes ``<marker dir>/<session>.stopfail.json`` and
    an ``idle`` activity marker (no ``Stop`` fires, so before this hook an
    API-error stop left the marker on ``working`` until it aged out).
    :func:`turn_failure` reads it back as ``limit`` / ``auth`` / ``billing`` /
    ``error``, current only until the session's next hook event.

``statusLine`` feed
    Claude Code hands a ``statusLine`` command its own ``rate_limits``
    (``five_hour`` / ``seven_day``: ``used_percentage`` 0-100, ``resets_at``
    epoch seconds; claude.ai subscribers only, after the first API reply).
    A ``statusLine`` in ``.claude/settings.local.json`` REPLACES the user's
    own (settings precedence: local > project > user; ``statusLine`` is a
    plain key, not a merged list), so the command MindFlock installs CHAINS:
    it runs the statusLine it hides (the project's ``.claude/settings.json``
    one, else the user's ``settings.json`` in ``$CLAUDE_CONFIG_DIR`` or
    ``~/.claude``), with the same stdin, and passes its output through. A
    ``statusLine`` the user wrote into the local file is never touched (that
    worktree then has no feed). The drop, ``<marker dir>/<session>.limits
    .json``, is written at most every :data:`STATUSLINE_MIN_WRITE_S` seconds
    (sooner when a window hits 100 %), carries the session's auth profile, and
    is read per account by :func:`statusline_usage` — no HTTP, no token —
    and :func:`account_usage` serves it with the account's kept readings.

Both commands are inert outside a MindFlock session: they drain stdin, then
exit 0 unless ``$MINDFLOCK_SESSION_NAME`` is set or the pane's tmux session is
a ``mindflock_`` one (the statusLine still chains the user's own command).
Nothing here writes the user's global Claude config, reads a credential, or
runs ``claude``.

Switches (the server's environment, read at install): ``MINDFLOCK_CLAUDE_SIGNALS
=0`` installs neither (and removes both on the next re-pin);
``MINDFLOCK_CLAUDE_STATUSLINE=0`` leaves out only the statusLine.
"""

from __future__ import annotations

import json
import os
import time
from typing import Optional

#: Tag on the StopFailure hook command. It CONTAINS ``# mindflock-activity``,
#: so ``mindflock uninstall`` (``activity_markers.is_mindflock_hook_entry``)
#: strips it with the other hooks; ``merge_activity_hooks`` never touches it
#: because StopFailure is not in the provider's event-state table.
SIGNAL_TAG = "# mindflock-activity signal"
#: Tag on the chaining statusLine command (a statusLine is not a hook entry).
STATUSLINE_TAG = "# mindflock-statusline"

FAILURE_SUFFIX = ".stopfail.json"
LIMITS_SUFFIX = ".limits.json"

#: The statusline drop is rewritten at most this often per session (a
#: per-pane throttle), except when a window reaches 100 %.
STATUSLINE_MIN_WRITE_S = 15

ENV_SIGNALS = "MINDFLOCK_CLAUDE_SIGNALS"
ENV_STATUSLINE = "MINDFLOCK_CLAUDE_STATUSLINE"

#: ``StopFailure.error`` -> the state MindFlock reports. Values not listed
#: (``invalid_request``, ``model_not_found``, ``server_error``,
#: ``max_output_tokens``, ``unknown``) are ``error``: the turn ended, nobody
#: needs to sign in or wait for a window.
FAILURE_KINDS = {
    "rate_limit": "limit",
    "authentication_failed": "auth",
    "oauth_org_not_allowed": "auth",
    "cloud_credential_error": "auth",
    "billing_error": "billing",
    "account_on_hold": "billing",
}

#: What a failed turn's own words say about its cause, for a turn whose kind
#: is ``error`` (:func:`failure_cause`), tested in this order:
#:
#: 1. ``transient`` (:data:`TRANSIENT_PATTERNS`): the service was overloaded
#:    or the network failed; the same turn may work a moment later. First,
#:    so a passing fault that quotes a code ("503 upstream: 403") is never
#:    taken for a refusal.
#: 2. ``refused`` (:data:`REFUSED_PATTERNS`): the vendor refused the
#:    conversation itself, which takes words about the organization or the
#:    conversation (the vendor docs: "continuing a conversation from another
#:    organization can cause a 403 error"; docs/notes/spike-resume.md B0). A
#:    bare 403 or ``permission_error`` is not enough ("400 messages.403:
#:    image too large" is neither): it names no cause, so the continue is
#:    typed once more before anything else happens.
#: 3. ``transient`` again for the weak words (:data:`TRANSIENT_SOFT`): a
#:    refusal may well say "try again".
REFUSED_PATTERNS = (
    r"another organi[sz]ation",
    r"organi[sz]ation.{0,60}(?:conversation|does not match|mismatch)",
    r"conversation.{0,60}organi[sz]ation",
    r"(?:\b403\b|permission[_ ]error|\bforbidden\b).{0,80}"
    r"(?:organi[sz]ation|conversation)",
    r"(?:organi[sz]ation|conversation).{0,80}"
    r"(?:\b403\b|permission[_ ]error|\bforbidden\b)",
)
TRANSIENT_ERRORS = ("server_error",)
TRANSIENT_PATTERNS = (
    r"overloaded",
    r"\b5(?:00|02|03|04|29)\b",
    r"timed? ?out",
    r"network",
    r"connection (?:error|reset|refused|closed)",
    r"econnreset|etimedout|enotfound|socket hang up",
)
TRANSIENT_SOFT = (r"try again",)


def failure_cause(error: str, text: str = "") -> str:
    """``refused`` | ``transient`` | "" for a failed turn of kind ``error``
    (its ``StopFailure.error`` and its own words: details and last message).
    "" for every other kind, and when nothing says which (a bare 403
    included)."""
    import re

    err = str(error or "")
    if FAILURE_KINDS.get(err, "error") != "error":
        return ""
    words = ("%s %s" % (err, text or "")).lower()
    if err in TRANSIENT_ERRORS or any(re.search(p, words) for p in TRANSIENT_PATTERNS):
        return "transient"
    if any(re.search(p, words) for p in REFUSED_PATTERNS):
        return "refused"
    if any(re.search(p, words) for p in TRANSIENT_SOFT):
        return "transient"
    return ""


#: A failure older than this is history, whatever the marker says.
FAILURE_MAX_AGE = 6 * 3600.0
#: How old a statusline drop may be and still describe the account.
LIMITS_MAX_AGE = 6 * 3600.0

#: Text kept from the payload's ``error_details`` / ``last_assistant_message``.
_TEXT_MAX = 500


def _off(name: str) -> bool:
    return (os.environ.get(name) or "").strip().lower() in ("0", "false", "no", "off")


def signals_enabled() -> bool:
    return not _off(ENV_SIGNALS)


def statusline_enabled() -> bool:
    return signals_enabled() and not _off(ENV_STATUSLINE)


# --------------------------------------------------------------------------- #
# The fire-time scripts. Stdlib only, Python 3.8 syntax: they run under
# whatever python3 the CLI finds, never MindFlock's venv. The session name and
# the marker directory are resolved at FIRE time from the firing CLI's env,
# exactly as activity_markers.hook_command does (see its docstring for the
# incidents behind both rules).
# --------------------------------------------------------------------------- #
_SESSION_LINES = [
    "e0=os.environ.get('MINDFLOCK_SESSION_NAME') or ''",
    "s=e0",
    "tp=os.environ.get('TMUX_PANE') or ''",
    "if not s and tp:",
    "    try:",
    "        s=subprocess.run(['tmux','display-message','-p','-t',tp,"
    "'#{session_name}'],capture_output=True,text=True,timeout=5).stdout.strip()",
    "    except Exception:",
    "        s=''",
    "mf=bool(s) and (bool(e0) or s.startswith('mindflock_'))",
    "s=re.sub(r'[^A-Za-z0-9_.-]','_',s)",
    "d=os.environ.get('MINDFLOCK_ACTIVITY_MARKER_DIR') or "
    "os.path.join(os.path.expanduser('~'),'.mindflock-assistant','.activity-markers')",
]

_WRITE_LINES = [
    "def w(n,o):",
    "    os.makedirs(d,exist_ok=True)",
    "    f=os.path.join(d,s+n)",
    "    x=f+'.%d.tmp'%os.getpid()",
    "    with open(x,'w') as h:",
    "        h.write(json.dumps(o))",
    "    os.replace(x,f)",
]


def stop_failure_script() -> str:
    """The Python the ``StopFailure`` hook runs: record why the turn failed,
    then mark the session idle (the turn is over; no Stop hook will say so)."""
    return (
        "\n".join(
            [
                "import json,sys,os,time,re,subprocess",
                "try:",
                "    p=json.load(sys.stdin)",
                "except Exception:",
                "    p={}",
                "if not isinstance(p,dict):",
                "    p={}",
            ]
            + _SESSION_LINES
            + [
                "if not mf:",
                "    raise SystemExit(0)",
            ]
            + _WRITE_LINES
            + [
                "t=time.time()",
                "w(%r,{'ts':t,'error':str(p.get('error') or 'unknown')[:64],"
                "'details':str(p.get('error_details') or '')[:%d],"
                "'message':str(p.get('last_assistant_message') or '')[:%d],"
                "'session_id':str(p.get('session_id') or '')[:128],"
                "'profile':os.environ.get('MINDFLOCK_PROFILE_ID') or ''})"
                % (FAILURE_SUFFIX, _TEXT_MAX, _TEXT_MAX),
                "w('.json',{'state':'idle','ts':int(t)})",
            ]
        )
        + "\n"
    )


def statusline_script(project: bool = True) -> str:
    """The Python the statusLine command runs: drop ``rate_limits`` for a
    MindFlock session (throttled), then run the statusLine this one hides and
    pass its output through. Each half has its own ``try`` so a broken drop
    never costs the user their status line.

    ``project`` False (a tree nobody here vouched for, providers/tree_guard):
    the hidden statusLine is looked for in the person's user settings only,
    never in the tree's project settings — Claude Code itself skips those
    there (``--setting-sources=user,local``), and this wrapper would
    otherwise run the tree's command for it."""
    return (
        "\n".join(
            [
                "import json,sys,os,time,re,subprocess,shutil",
                "try:",
                "    raw=sys.stdin.buffer.read()",
                "except Exception:",
                "    raw=b''",
                "try:",
                "    p=json.loads(raw.decode('utf-8','replace'))",
                "except Exception:",
                "    p={}",
                "if not isinstance(p,dict):",
                "    p={}",
                "rl=p.get('rate_limits')",
                "try:",
                "    if isinstance(rl,dict) and rl:",
            ]
            + ["        " + ln for ln in _SESSION_LINES]
            + ["        " + ln for ln in _WRITE_LINES]
            + [
                "        if mf:",
                "            f=os.path.join(d,s+%r)" % LIMITS_SUFFIX,
                "            try:",
                "                with open(f) as h:",
                "                    o=json.load(h)",
                "                a=time.time()-float(o.get('ts') or 0)",
                "            except Exception:",
                "                o={}",
                "                a=1e9",
                "            full=any(isinstance(v,dict) and "
                "float(v.get('used_percentage') or 0)>=100 for v in rl.values())",
                "            if a>=%d or (full and o.get('rate_limits')!=rl):"
                % STATUSLINE_MIN_WRITE_S,
                "                w(%r,{'ts':time.time(),'rate_limits':rl,"
                "'profile':os.environ.get('MINDFLOCK_PROFILE_ID') or '',"
                "'config_dir':os.environ.get('CLAUDE_CONFIG_DIR') or "
                "os.path.join(os.path.expanduser('~'),'.claude'),"
                "'session_id':str(p.get('session_id') or '')[:128]})" % LIMITS_SUFFIX,
                "except Exception:",
                "    pass",
                "def st(q):",
                "    try:",
                "        with open(q,encoding='utf-8') as h:",
                "            o=json.load(h)",
                "        v=o.get('statusLine') if isinstance(o,dict) else None",
                "        c=v.get('command') if isinstance(v,dict) else None",
                "        if isinstance(c,str) and c.strip() and %r not in c:"
                % STATUSLINE_TAG,
                "            return c",
                "    except Exception:",
                "        pass",
                "    return None",
                "try:",
                "    ws=p.get('workspace') if isinstance(p.get('workspace'),dict) else {}",
                "    pd=ws.get('project_dir') or os.environ.get('CLAUDE_PROJECT_DIR') "
                "or p.get('cwd') or os.getcwd()",
                "    cd=os.environ.get('CLAUDE_CONFIG_DIR') or "
                "os.path.join(os.path.expanduser('~'),'.claude')",
                (
                    "    c=st(os.path.join(pd,'.claude','settings.json')) or "
                    "st(os.path.join(cd,'settings.json'))"
                    if project
                    else "    c=st(os.path.join(cd,'settings.json'))"
                ),
                "    if c:",
                "        sh=shutil.which('bash') or ('/bin/sh' if os.path.exists('/bin/sh') else '')",
                "        if sh:",
                "            subprocess.run([sh,'-c',c],input=raw,timeout=10)",
                "        else:",
                "            subprocess.run(c,shell=True,input=raw,timeout=10)",
                "except Exception:",
                "    pass",
            ]
        )
        + "\n"
    )


def stop_failure_command() -> str:
    from .activity_markers import _python_hook

    return _python_hook(stop_failure_script(), SIGNAL_TAG)


def statusline_command(project: bool = True) -> str:
    from .activity_markers import _python_hook

    return _python_hook(statusline_script(project), STATUSLINE_TAG)


# --------------------------------------------------------------------------- #
# Install into the worktree's .claude/settings.local.json
# --------------------------------------------------------------------------- #
def _is_signal_entry(entry) -> bool:
    try:
        return any(
            SIGNAL_TAG in (h.get("command") or "")
            for h in entry.get("hooks", [])
            if isinstance(h, dict)
        )
    except Exception:  # noqa: BLE001
        return False


def _is_ours(statusline) -> bool:
    return isinstance(statusline, dict) and STATUSLINE_TAG in str(
        statusline.get("command") or ""
    )


def _hidden_statusline(workdir: str, project: bool = True) -> Optional[dict]:
    """The statusLine the local one would hide, as Claude resolves it below
    the local file: the project's ``.claude/settings.json``, else the user's
    ``settings.json``. Read for its ``padding`` / ``refreshInterval`` only
    (the command itself is resolved at fire time). Never raises."""
    from . import profile_home

    cands = [os.path.join(workdir, ".claude", "settings.json")] if project else []
    cfg = profile_home.own_home("claude")
    cands.append(os.path.join(cfg, "settings.json"))
    for path in cands:
        try:
            with open(path, encoding="utf-8") as f:
                doc = json.load(f)
        except (OSError, ValueError):
            continue
        sl = doc.get("statusLine") if isinstance(doc, dict) else None
        if isinstance(sl, dict) and sl.get("command") and not _is_ours(sl):
            return sl
    return None


def _desired_statusline(workdir: str, project: bool = True) -> dict:
    out = {"type": "command", "command": statusline_command(project)}
    hidden = _hidden_statusline(workdir, project) or {}
    for key in ("padding", "refreshInterval"):
        if key in hidden:
            out[key] = hidden[key]
    return out


def merge_signals(settings_path, workdir: str, project: bool = True) -> bool:
    """Add (or, switched off, remove) the StopFailure hook and the chaining
    statusLine in ``settings_path``. Same rules as
    ``activity_markers.merge_activity_hooks``: a file that exists but does not
    read or parse as a JSON object is left alone; only our own entries are
    replaced; a user's own local statusLine is never touched; the write is
    atomic and skipped when nothing changed. Returns True when it wrote."""
    from pathlib import Path

    from .activity_markers import _atomic_write_json

    settings_path = Path(settings_path)
    try:
        raw = settings_path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raw = ""
    except (OSError, ValueError):
        return False
    if raw.strip():
        try:
            data = json.loads(raw)
        except ValueError:
            return False
        if not isinstance(data, dict):
            return False
    else:
        data = {}
    before = json.dumps(data, sort_keys=True)

    on = signals_enabled()
    hooks = data.get("hooks")
    if not isinstance(hooks, dict):
        hooks = None
    entries = hooks.get("StopFailure") if hooks is not None else None
    entries = (
        [e for e in entries if not _is_signal_entry(e)]
        if isinstance(entries, list)
        else []
    )
    if on:
        entries.append(
            {"hooks": [{"type": "command", "command": stop_failure_command()}]}
        )
    if entries:
        if hooks is None:
            hooks = {}
            data["hooks"] = hooks
        hooks["StopFailure"] = entries
    elif hooks is not None:
        hooks.pop("StopFailure", None)

    cur = data.get("statusLine")
    if statusline_enabled():
        if cur is None or _is_ours(cur):
            data["statusLine"] = _desired_statusline(workdir, project)
    elif _is_ours(cur):
        data.pop("statusLine", None)

    if json.dumps(data, sort_keys=True) == before:
        return False
    if not raw.strip() and not data.get("hooks") and "statusLine" not in data:
        return False  # nothing to say: don't create a file just for {}
    settings_path.parent.mkdir(parents=True, exist_ok=True)
    return _atomic_write_json(settings_path, data)


def statusline_installed(settings_path) -> bool:
    """Whether ``settings_path`` holds MindFlock's chaining statusLine (for
    ``mindflock uninstall --dry-run``). Never raises."""
    try:
        with open(settings_path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return False
    return isinstance(data, dict) and _is_ours(data.get("statusLine"))


def remove_signals(settings_path) -> bool:
    """Strip our StopFailure entry and our statusLine from ``settings_path``
    (the user's own entries stay). For ``mindflock uninstall``: its hook pass
    already removes the StopFailure entry (the tag contains the activity tag);
    the statusLine is a plain key it does not know. True when it wrote."""
    from pathlib import Path

    from .activity_markers import _atomic_write_json

    p = Path(settings_path)
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    if not isinstance(data, dict):
        return False
    changed = False
    hooks = data.get("hooks")
    if isinstance(hooks, dict) and isinstance(hooks.get("StopFailure"), list):
        kept = [e for e in hooks["StopFailure"] if not _is_signal_entry(e)]
        if len(kept) != len(hooks["StopFailure"]):
            changed = True
            if kept:
                hooks["StopFailure"] = kept
            else:
                hooks.pop("StopFailure")
    if _is_ours(data.get("statusLine")):
        data.pop("statusLine")
        changed = True
    if not changed:
        return False
    return _atomic_write_json(p, data)


def signal_files() -> list:
    """Every signal file in the activity-marker dir (``*.stopfail.json``,
    ``*.limits.json`` and a torn ``*.tmp`` of either), as paths — what
    ``mindflock uninstall`` deletes. Never raises."""
    try:
        d = _marker_dir()
        out = []
        for pat in (
            "*" + FAILURE_SUFFIX,
            "*" + LIMITS_SUFFIX,
            "*" + FAILURE_SUFFIX + ".*.tmp",
            "*" + LIMITS_SUFFIX + ".*.tmp",
        ):
            out.extend(str(p) for p in d.glob(pat) if p.is_file())
        return sorted(set(out))
    except Exception:  # noqa: BLE001
        return []


# --------------------------------------------------------------------------- #
# Readers (server side)
# --------------------------------------------------------------------------- #
def _read_json(path) -> Optional[dict]:
    try:
        with open(path, encoding="utf-8") as f:
            doc = json.load(f)
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _fnum(v) -> Optional[float]:
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _marker_dir():
    from .activity_markers import marker_dir

    return marker_dir()


def turn_failure(
    session_name: str, since: Optional[float] = None, now: Optional[float] = None
) -> Optional[dict]:
    """How the session's last turn failed, while that is still the latest
    thing it did, else None::

        {"kind": "limit" | "auth" | "billing" | "error",
         "error": "<StopFailure.error>", "ts": epoch,
         "message": str, "details": str, "profile": str,
         "cause": "refused" | "transient" | ""}

    ``cause`` (:func:`failure_cause`) says, for kind ``error``, whether the
    turn's own words show the vendor refused the conversation or a passing
    fault (overloaded, the network).

    Current means: the failure is younger than :data:`FAILURE_MAX_AGE`, not
    older than ``since`` (the tmux incarnation's start), and the activity
    marker has not moved on since (any later hook event, a new prompt
    included, writes a newer marker). Never raises."""
    if not signals_enabled() or not session_name:
        return None
    try:
        from .activity_markers import marker_path, safe_session_name

        d = _marker_dir()
        doc = _read_json(d / (safe_session_name(session_name) + FAILURE_SUFFIX))
        if not doc:
            return None
        ts = _fnum(doc.get("ts"))
        if ts is None:
            return None
        now = time.time() if now is None else float(now)
        if now - ts > FAILURE_MAX_AGE or (since is not None and ts < float(since)):
            return None
        marker = _read_json(marker_path(session_name)) or {}
        mts = _fnum(marker.get("ts"))
        if marker.get("state") != "idle" or mts is None or int(mts) > int(ts):
            return None
        err = str(doc.get("error") or "unknown")
        message = str(doc.get("message") or "")
        details = str(doc.get("details") or "")
        return {
            "kind": FAILURE_KINDS.get(err, "error"),
            "error": err,
            "ts": ts,
            "message": message,
            "details": details,
            "profile": str(doc.get("profile") or ""),
            "cause": failure_cause(err, details + " " + message),
        }
    except Exception:  # noqa: BLE001 — a signal never breaks a poll
        return None


def read_limits(session_name: str) -> Optional[dict]:
    """The session's raw statusline drop (``{"ts", "rate_limits", "profile",
    "config_dir", "session_id"}``), or None."""
    if not session_name:
        return None
    try:
        from .activity_markers import safe_session_name

        return _read_json(
            _marker_dir() / (safe_session_name(session_name) + LIMITS_SUFFIX)
        )
    except Exception:  # noqa: BLE001
        return None


def normalize_rate_limits(rl, now: Optional[float] = None) -> Optional[dict]:
    """Claude's statusline ``rate_limits`` -> the normalized reading shape of
    ``claude_usage_api._normalize`` (``session`` / ``weekly`` windows of
    ``{percent_used, end}``, the headline ``window_kind`` / ``percent_used`` /
    ``end``), or None when it holds no window. A window whose ``resets_at``
    has passed has reset: it reads as a fresh window (``{}``), never as the
    spent one it was."""
    if not isinstance(rl, dict):
        return None
    now = time.time() if now is None else float(now)

    def win(obj) -> Optional[dict]:
        if not isinstance(obj, dict):
            return None
        end = _fnum(obj.get("resets_at"))
        if end is not None and end > 1e12:  # milliseconds, defensively
            end /= 1000.0
        if end is not None and end <= now:
            return {}
        w: dict = {}
        pct = _fnum(obj.get("used_percentage"))
        if pct is not None:
            w["percent_used"] = pct
        if end:
            w["end"] = end
        return w

    session = win(rl.get("five_hour"))
    weekly = win(rl.get("seven_day"))
    if session is None and weekly is None:
        return None
    out: dict = {"session": session, "weekly": weekly}
    head = session if session is not None else weekly
    out["window_kind"] = "session" if session is not None else "weekly"
    if head.get("percent_used") is not None:
        out["percent_used"] = head["percent_used"]
    if head.get("end"):
        out["end"] = head["end"]
    return out


def _default_config_dir() -> str:
    """The own login's config dir (``profile_home.own_home``)."""
    from . import profile_home

    return profile_home.own_home("claude")


def _same_dir(a: str, b: str) -> bool:
    try:
        return os.path.realpath(a) == os.path.realpath(b)
    except Exception:  # noqa: BLE001
        return a == b


def statusline_usage(
    profile_id: str = "",
    config_dir: Optional[str] = None,
    max_age: float = LIMITS_MAX_AGE,
    now: Optional[float] = None,
) -> Optional[dict]:
    """The newest statusline reading for one Claude account, or None.

    ``profile_id`` "" is the ambient login (sessions on no auth profile);
    those drops must also name ``config_dir`` (default: the own login's,
    ``profile_home.own_home``) so a session started under some
    other config dir by hand is not taken for the server's account. A named
    profile matches on its id alone. The reading carries ``fetched_at`` (when
    Claude reported it) and ``source: "statusline"``. Never raises."""
    if not signals_enabled():
        return None
    now = time.time() if now is None else float(now)
    want_dir = config_dir or _default_config_dir()
    best = None
    try:
        for path in _marker_dir().glob("*" + LIMITS_SUFFIX):
            doc = _read_json(path)
            if not doc:
                continue
            ts = _fnum(doc.get("ts"))
            if ts is None or now - ts > max_age or ts > now + 60:
                continue
            if str(doc.get("profile") or "") != (profile_id or ""):
                continue
            if not profile_id and not _same_dir(
                str(doc.get("config_dir") or ""), want_dir
            ):
                continue
            if best is None or ts > best[0]:
                best = (ts, doc)
    except Exception:  # noqa: BLE001
        return None
    if best is None:
        return None
    reading = normalize_rate_limits(best[1].get("rate_limits"), now)
    if not reading:
        return None
    reading["fetched_at"] = best[0]
    reading["source"] = "statusline"
    return reading


def account_usage(
    profile_id: str = "",
    config_dir: Optional[str] = None,
    max_age: float = LIMITS_MAX_AGE,
    now: Optional[float] = None,
) -> Optional[dict]:
    """The newest reading for one Claude account, or None: its statusline
    report (:func:`statusline_usage`) or the reading kept for it
    (``claude_usage_api.stored_account_reading``: an own-token read or an
    earlier report, at most ``ACCOUNT_KEEP`` old), whichever is newer.

    No HTTP and no token here: the kept reading is a file read. The ambient
    login (``""``) takes the kept reading only for this process's own config
    dir. Carries ``fetched_at`` and ``source``. Never raises."""
    if not signals_enabled():
        return None
    now = time.time() if now is None else float(now)
    best = statusline_usage(profile_id, config_dir, max_age, now)
    if profile_id or config_dir is None or _same_dir(config_dir, _default_config_dir()):
        try:
            from . import claude_usage_api

            kept = claude_usage_api.stored_account_reading(profile_id, now)
        except Exception:  # noqa: BLE001
            kept = None
        if kept and now - float(kept.get("fetched_at") or 0) <= max_age:
            if best is None or float(kept["fetched_at"]) > float(best["fetched_at"]):
                best = kept
    return best


def failure_reset_at(
    session_name: str, failure: dict, now: Optional[float] = None
) -> Optional[float]:
    """When a ``limit`` failure lifts, best effort: a reset time in the
    error text, else the latest ``resets_at`` among the session's statusline
    windows that read 100 %, else None (the caller's bounded fallback)."""
    from .usage_limits import _parse_reset_at

    now = time.time() if now is None else float(now)
    for text in (failure.get("message"), failure.get("details")):
        if text:
            at = _parse_reset_at(str(text), now)
            if at and at > now:
                return at
    drop = read_limits(session_name) or {}
    rl = drop.get("rate_limits")
    ends = []
    if isinstance(rl, dict):
        for v in rl.values():
            if not isinstance(v, dict):
                continue
            pct = _fnum(v.get("used_percentage"))
            end = _fnum(v.get("resets_at"))
            if pct is not None and pct >= 100 and end and end > now:
                ends.append(end)
    return max(ends) if ends else None


def limit_state(session_name: str, now: Optional[float] = None) -> Optional[dict]:
    """``{"limited": True, "reset_at", "credits": False, "source":
    "stopfailure"}`` when the session's current turn failure is a rate limit,
    else None (the caller then reads the screen as before)."""
    f = turn_failure(session_name, now=now)
    if not f or f["kind"] != "limit":
        return None
    return {
        "limited": True,
        "reset_at": failure_reset_at(session_name, f, now),
        "credits": False,
        "source": "stopfailure",
    }
