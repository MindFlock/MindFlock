"""Report a problem (SPEC §5.7, T-143): what the Help menu's dialog attaches,
cleaned here on the server before the person sees it.

The dialog asks "What happened?" and offers three attachments: the last 200
lines of the server log, the versions, and a screenshot of the window. This
module builds the first two and the report itself; nothing here sends
anything anywhere. The report leaves this machine only when the person
presses Create on the GitHub page the app opens (the pre-filled
``issues/new`` link of :func:`compose`), or it is written to a file on this
machine (:func:`save`) and the dialog says where.

What a report never carries, whoever wrote the text (the log, the versions
or the person): a token, an API key, a password, an e-mail address, the home
folder or another user's folder, or a session's own words (its name, its
branch, its task). :func:`clean` replaces each with a placeholder and counts
them; the tests plant one of every common credential shape in a log and look
for any of them in the result.
"""

from __future__ import annotations

import json
import os
import platform
import re
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

from backend.web.core import feedback as _feedback

__all__ = [
    "LOG_LINES",
    "clean",
    "compose",
    "log_tail",
    "save",
    "session_words",
    "versions",
]

#: How many lines of the log a report attaches.
LOG_LINES = 200
#: A log line longer than this is cut: a long line is where pasted text and
#: a terminal's output would hide.
MAX_LINE = 300
#: The most "What happened?" text a report takes.
MAX_WHAT = 4000

EMAIL = "<email>"
SESSION = "<session>"
REMOVED = _feedback.REMOVED

# --------------------------------------------------------------------------- #
# Cleaning
# --------------------------------------------------------------------------- #
#: Credential shapes the feedback scrubber does not know, each replaced
#: whole. Order matters only for readability: every rule runs.
_MORE_SECRETS = (
    re.compile(r"\bnpm_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bhf_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\b(?:sk|rk|pk)_(?:live|test)_[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bxox[a-z]-[A-Za-z0-9\-]{10,}\b"),
    re.compile(r"\bxapp-[A-Za-z0-9\-]{10,}\b"),
    re.compile(r"\bya29\.[A-Za-z0-9_\-]{20,}"),
    re.compile(r"\bshp(?:at|ca|pa|ss)_[A-Fa-f0-9]{32}\b"),
    re.compile(r"\blin_(?:api|oauth)_[A-Za-z0-9]{30,}\b"),
    re.compile(r"\bgl(?:sa|c)_[A-Za-z0-9_\-]{30,}\b"),
    re.compile(r"\bdop_v1_[a-f0-9]{64}\b"),
    re.compile(r"\bSG\.[A-Za-z0-9_\-]{16,}\.[A-Za-z0-9_\-]{16,}"),
    re.compile(r"\bASIA[0-9A-Z]{16}\b"),
    re.compile(r"\bsk-ant-[A-Za-z0-9_\-]{10,}"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}"),
    # MindFlock's own: a pairing code, a phone-push address (its topic is
    # the only secret it has) and its access token, and a bare hex key or
    # route-hook token. A 40-character commit hash stays.
    re.compile(r"\bMF-[A-Z0-9]{3,5}(?:-[A-Z0-9]{3,5})+\b"),
    re.compile(r"\btk_[A-Za-z0-9]{20,}\b"),
    re.compile(r"(?i)(?<=ntfy\.sh/)[a-z0-9_\-]{6,}"),
    re.compile(r"(?i)(?<![0-9a-f])(?:[0-9a-f]{64}|[0-9a-f]{32})(?![0-9a-f])"),
)
#: ``Cookie: …`` / ``Set-Cookie: …`` / ``X-Api-Key: …``: the header stays,
#: everything after it goes. The name's length is bounded: the text is
#: anyone's, and an open-ended one takes minutes on a long run of dashes.
_HEADER_RE = re.compile(
    r"(?i)(?<![a-z\-])((?:set-)?cookie['\"]?:\s*|"
    r"x-[a-z\-]{0,40}?(?:key|token|auth)[a-z\-]{0,40}['\"]?:\s*)[^\r\n]+"
)
#: A secret in a query string: ``?token=…``, ``&access_token=…``, ``&sig=…``.
_QUERY_RE = re.compile(
    r"(?i)([?&](?:token|access_token|refresh_token|id_token|key|api_key|apikey|"
    r"code|auth|sig|signature|secret|password|pair|t)=)[^&\s#\"']+"
)
#: Any name that says key, secret, credential or auth, then a long value
#: (``AccountKey=…``, ``client_secret: …``, ``AUTH=…``). What stands before
#: that word stays as it is, so it isn't matched (nor walked again and again).
_KEYISH_RE = re.compile(
    r"(?i)((?:key|secret|credential|auth|pass|pwd)[A-Z0-9_.\-]{0,60})"
    r"(['\"]?\s*[=:]\s*)(['\"]?)(?!\[removed\])[A-Za-z0-9+/=_\-.~]{12,}\3"
)
#: A long run that mixes upper case, lower case and digits: what an unknown
#: API key looks like. Commit hashes (lower-case hex) and UUIDs (dashes) are
#: left alone, so a log still says which commit and which request.
_OPAQUE_RE = re.compile(
    r"(?<![A-Za-z0-9_\-])[A-Za-z0-9_\-+/]{32,}={0,2}(?![A-Za-z0-9_\-])"
)
_EMAIL_RE = re.compile(
    r"(?i)[a-z0-9._%+\-]{1,64}@[a-z0-9\-]{1,63}(?:\.[a-z0-9\-]{1,63}){0,8}\.[a-z]{2,}\b"
)


def _opaque(token: str) -> bool:
    return (
        any(c.isupper() for c in token)
        and any(c.islower() for c in token)
        and any(c.isdigit() for c in token)
    )


def clean(
    text: str, *, sessions: Iterable[str] = (), paths: bool = True
) -> Tuple[str, int]:
    """``text`` with every credential, e-mail address, home path and session
    word replaced, and ``how many things were replaced``.

    ``sessions`` are words of the person's sessions (names, branches, tasks:
    :func:`session_words`); each becomes ``<session>``."""
    out, n = _feedback.scrub(str(text or ""), paths=paths)

    def _whole(_m: "re.Match[str]") -> str:
        nonlocal n
        n += 1
        return REMOVED

    def _keep_head(m: "re.Match[str]") -> str:
        nonlocal n
        n += 1
        return m.group(1) + REMOVED

    def _keyish(m: "re.Match[str]") -> str:
        nonlocal n
        n += 1
        return "%s%s%s" % (m.group(1), m.group(2), REMOVED)

    def _maybe(m: "re.Match[str]") -> str:
        nonlocal n
        if not _opaque(m.group(0)):
            return m.group(0)
        n += 1
        return REMOVED

    def _email(_m: "re.Match[str]") -> str:
        nonlocal n
        n += 1
        return EMAIL

    for rx in _MORE_SECRETS:
        out = rx.sub(_whole, out)
    out = _HEADER_RE.sub(_keep_head, out)
    out = _QUERY_RE.sub(_keep_head, out)
    out = _KEYISH_RE.sub(_keyish, out)
    out = _EMAIL_RE.sub(_email, out)
    out = _OPAQUE_RE.sub(_maybe, out)
    # Longest first, so "api-auth-2" goes before "api-auth".
    for word in sorted({w for w in sessions if w}, key=len, reverse=True):
        rx = re.compile(r"(?<![A-Za-z0-9_\-])%s(?![A-Za-z0-9_\-])" % re.escape(word))
        out, k = rx.subn(SESSION, out)
        n += k
    return out, n


#: Words shorter than this are not taken out (a session called "a" or "dev"
#: would eat ordinary words of the log).
_MIN_SESSION_WORD = 4
#: Branch prefixes that say nothing about the session on their own.
_PLAIN_BRANCHES = {"main", "master", "develop", "trunk", "HEAD"}


def session_words() -> List[str]:
    """The words of the person's sessions a report must not carry: each
    session's name, branch (and the part after its last ``/``) and the first
    line of its task. Read straight from ``state.json``; never raises."""
    try:
        from backend.config.config import GetConfigDir

        with open(os.path.join(GetConfigDir(), "state.json"), "rb") as fh:
            doc = json.loads(fh.read() or b"{}")
    except (OSError, ValueError):
        return []
    rows: Any = doc.get("instances") if isinstance(doc, dict) else None
    if isinstance(rows, (str, bytes)):
        try:
            rows = json.loads(rows)
        except ValueError:
            rows = None
    words: List[str] = []
    for r in rows if isinstance(rows, list) else []:
        if not isinstance(r, dict):
            continue
        for key in ("title", "branch", "base_branch", "prompt", "task"):
            v = r.get(key)
            if not isinstance(v, str):
                continue
            v = v.strip().splitlines()[0].strip() if v.strip() else ""
            if not v or v in _PLAIN_BRANCHES:
                continue
            words.append(v)
            if key.endswith("branch") and "/" in v:
                words.append(v.rsplit("/", 1)[1])
    return [w for w in words if len(w) >= _MIN_SESSION_WORD]


# --------------------------------------------------------------------------- #
# The log tail
# --------------------------------------------------------------------------- #
def _log_path() -> Path:
    from backend import log

    return Path(str(log.logFileName))


def log_tail(lines: int = LOG_LINES, *, path: Optional[Path] = None) -> Dict[str, Any]:
    """The server log's last ``lines`` lines, cleaned: ``{text, lines,
    removed}``. A missing or unreadable log is an empty text, not an error."""
    from backend.web.core.system_logs import _read_log_tail

    p = path or _log_path()
    try:
        raw, _size = _read_log_tail(p, max_bytes=256 * 1024) if p.exists() else ("", 0)
    except OSError:
        raw = ""
    rows = raw.splitlines()[-max(0, int(lines)) :] if lines else []
    rows = [r if len(r) <= MAX_LINE else r[:MAX_LINE] + " …" for r in rows]
    text, n = clean("\n".join(rows), sessions=session_words())
    return {"text": text, "lines": len(rows), "removed": n}


# --------------------------------------------------------------------------- #
# Versions
# --------------------------------------------------------------------------- #
_VER_LOCK = threading.Lock()
_VER_CACHE: Dict[str, Any] = {"at": 0.0, "rows": []}
#: How long the agents' versions are kept: each is a subprocess.
VERSIONS_TTL = 600.0
#: At most this many agents are named.
MAX_AGENTS = 4


def _mindflock_version() -> str:
    try:
        from backend import __version__ as version
    except Exception:  # noqa: BLE001
        version = ""
    v = str(version or "")
    if not v or v.startswith("0+"):
        return "MindFlock (a development build)"
    return "MindFlock %s" % v


def _os_line() -> str:
    try:
        return _feedback._os_name()
    except Exception:  # noqa: BLE001
        return platform.system() or "unknown OS"


def _agents_in_use() -> List[str]:
    """The default agent, then every other agent a session runs."""
    names: List[str] = []
    try:
        from backend.doctor import _default_provider_name

        names.append(_default_provider_name())
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.config.config import GetConfigDir

        with open(os.path.join(GetConfigDir(), "state.json"), "rb") as fh:
            doc = json.loads(fh.read() or b"{}")
        rows: Any = doc.get("instances") if isinstance(doc, dict) else None
        if isinstance(rows, (str, bytes)):
            rows = json.loads(rows)
        for r in rows if isinstance(rows, list) else []:
            if isinstance(r, dict) and isinstance(r.get("program"), str):
                names.append(r["program"].split()[0] if r["program"].strip() else "")
    except (OSError, ValueError):
        pass
    out: List[str] = []
    for n in names:
        n = os.path.basename(str(n or "")).strip().lower()
        if n and n not in out:
            out.append(n)
    return out[:MAX_AGENTS]


def _agent_line(name: str) -> str:
    """``"Claude Code 2.1.3"``: the agent's name and its version number, or
    its name alone when the CLI did not say."""
    try:
        from backend import providers
        from backend.doctor import _agent_version, _resolve_agent_binary

        p = providers.get(name)
        if p is None:
            return ""
        cfg = getattr(p, "cfg", None)
        label = str(getattr(cfg, "label", "") or getattr(p, "label", "") or name)
        raw = _agent_version(name, _resolve_agent_binary(name))
    except Exception:  # noqa: BLE001 — a provider quirk never fails a report
        return ""
    m = re.search(r"\d+(?:\.\d+)+(?:[-+.][0-9A-Za-z.]+)?", raw or "")
    return "%s %s" % (label, m.group(0)) if m else label


def versions(*, fresh: bool = False) -> List[str]:
    """``["MindFlock 1.0.0", "macOS 15.1", "Claude Code 2.1.3", …]``: what a
    report says about this machine. Cleaned like the log."""
    with _VER_LOCK:
        if (
            not fresh
            and _VER_CACHE["rows"]
            and time.time() - _VER_CACHE["at"] < VERSIONS_TTL
        ):
            return list(_VER_CACHE["rows"])
    rows = [_mindflock_version(), _os_line()]
    rows += [line for line in (_agent_line(n) for n in _agents_in_use()) if line]
    rows = [clean(r)[0] for r in rows]
    with _VER_LOCK:
        _VER_CACHE.update(at=time.time(), rows=rows)
    return list(rows)


# --------------------------------------------------------------------------- #
# The report
# --------------------------------------------------------------------------- #
class ReportError(ValueError):
    """Bad input: the message is a sentence for the person."""


def _whole_link(title: str, body: str) -> str:
    """The issues/new link for ``body`` uncut, to measure it."""
    import urllib.parse

    q = {"title": title, "body": body, "labels": ",".join(_feedback._LABELS["bug"])}
    return "https://github.com/%s/issues/new?%s" % (
        _feedback.REPO,
        urllib.parse.urlencode(q, quote_via=urllib.parse.quote),
    )


def _title(what: str) -> str:
    first = what.strip().splitlines()[0].strip() if what.strip() else ""
    return first[:80] + ("…" if len(first) > 80 else "")


def _body(what: str, vers: List[str], log: str, shot: str, dropped: int) -> str:
    parts = ["### What happened", "", what.strip()]
    if vers:
        parts += ["", "### Versions", "", " · ".join(vers)]
    if shot:
        parts += ["", "### Screenshot", "", "Attached below: %s" % shot]
    if log:
        head = "### The last lines of the log (tokens and keys removed)"
        if dropped:
            head += " — the oldest %d left out to fit a link" % dropped
        parts += ["", head, "", "```text", log, "```"]
    return "\n".join(parts) + "\n"


def compose(
    what: Any,
    *,
    attach_log: bool = True,
    attach_versions: bool = True,
    screenshot_name: str = "",
    log: Optional[Dict[str, Any]] = None,
    vers: Optional[List[str]] = None,
) -> Dict[str, Any]:
    """The exact report: ``{title, body, url, full, removed}``. ``url`` is the
    pre-filled GitHub page (its log cut from the oldest end until the link
    fits); ``full`` is the whole body, for a file. Raises
    :class:`ReportError` when "What happened?" is empty."""
    sessions = session_words()
    w, n = clean(str(what or "")[:MAX_WHAT], sessions=sessions)
    if not w.strip():
        raise ReportError("Say what happened first.")
    title = _title(w)
    tail = (log if log is not None else log_tail()) if attach_log else None
    lines = (tail or {}).get("text", "").splitlines() if tail else []
    n += int((tail or {}).get("removed") or 0)
    vrows = (vers if vers is not None else versions()) if attach_versions else []
    shot = os.path.basename(screenshot_name or "")
    full = _body(w, vrows, "\n".join(lines), shot, 0)
    # Cut the oldest lines (the newest say most) until the WHOLE link fits:
    # issue_url would otherwise cut the newest lines off the end.
    keep = len(lines)

    def body_of(k: int) -> str:
        return _body(w, vrows, "\n".join(lines[len(lines) - k :]), shot, len(lines) - k)

    while keep > 0 and len(_whole_link(title, body_of(keep))) > _feedback.MAX_URL:
        keep = max(0, keep - max(5, keep // 8))
    body = body_of(keep)
    url = _feedback.issue_url(title, body, _feedback._LABELS["bug"])
    return {
        "title": title,
        "body": body,
        "url": url,
        "full": full,
        "removed": n,
        "repo": _feedback.REPO,
        "log_lines": len(lines),
        "log_lines_in_link": keep,
    }


def _reports_dir() -> Path:
    """Downloads when there is one, else ``<mindflock home>/reports``."""
    home = Path(os.path.expanduser("~"))
    down = home / "Downloads"
    if down.is_dir() and os.access(down, os.W_OK):
        return down
    from backend.config.config import GetConfigDir

    d = Path(GetConfigDir()) / "reports"
    d.mkdir(parents=True, exist_ok=True)
    return d


def shown_path(p: Path) -> str:
    """``p`` as the person reads it: the home folder as ``~``."""
    home = os.path.expanduser("~")
    s = str(p)
    return "~" + s[len(home) :] if home and s.startswith(home) else s


def save(
    title: str,
    body: str,
    *,
    screenshot: bytes = b"",
    where: Optional[Path] = None,
    now: Optional[float] = None,
) -> Dict[str, str]:
    """Write the report (and the screenshot beside it) to a file on this
    machine: ``{path, screenshot}``, each as the person reads it (``~``).
    The text is cleaned again first, whoever composed it."""
    d = where or _reports_dir()
    stamp = time.strftime("%Y-%m-%d-%H%M%S", time.localtime(now or time.time()))
    text, _n = clean("# %s\n\n%s" % (title, body), sessions=session_words())
    report = d / ("mindflock-report-%s.md" % stamp)
    report.write_text(text, encoding="utf-8")
    out = {"path": shown_path(report), "screenshot": ""}
    if screenshot:
        out["screenshot"] = save_screenshot(
            screenshot, "mindflock-screenshot-%s.png" % stamp, where=d
        )["path"]
    return out


def screenshot_name(now: Optional[float] = None) -> str:
    """The file name a screenshot is saved under."""
    stamp = time.strftime("%Y-%m-%d-%H%M%S", time.localtime(now or time.time()))
    return "mindflock-screenshot-%s.png" % stamp


_SHOT_NAME_RE = re.compile(r"^mindflock-screenshot-[0-9\-]{10,24}\.png$")


def save_screenshot(
    png: bytes, name: str, *, where: Optional[Path] = None
) -> Dict[str, str]:
    """Write the window's screenshot as ``name`` (one of
    :func:`screenshot_name`'s) for the person to attach to the issue by hand:
    a link cannot carry a picture. ``{path}`` as the person reads it."""
    if not _SHOT_NAME_RE.match(name or ""):
        raise ReportError("That is not a screenshot name MindFlock gave.")
    if not png.startswith(b"\x89PNG\r\n\x1a\n"):
        raise ReportError("The screenshot is not a PNG picture.")
    d = where or _reports_dir()
    p = d / name
    p.write_bytes(png)
    return {"path": shown_path(p)}
