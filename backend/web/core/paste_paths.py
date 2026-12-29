"""A path the person pastes or sends, made to work on the computer the
session runs on (docs/web-ui.md "Shared files" → "A path for a session on
another computer").

The one place that decides, for every door: the terminal's paste (through
``POST …/send`` with ``submit: false``), the top box, a pane's message line,
Queue, Thread, New window (also aimed at another computer), an answer typed
into a question, the phone. A send to a session on ANOTHER computer rides
the device proxy (:class:`backend.web.core.remote.RemoteProxyMiddleware`),
which hands its body here first (:func:`rewrite_request`); a send to a
session on THIS computer is handled by its own route (server.py, ``/send``,
``/queue``, ``/queue/edit``, ``/answer``, ``POST /api/instances``) through
:func:`prepare` too. A picture pasted for a session elsewhere
(``/api/paste-image?session=<device>::<title>``) goes through
:func:`send_upload`.

**Session on another computer.** A path that is a regular file HERE is put
in Shared files (:mod:`backend.web.core.hub`; a path that already is a
shared file keeps its code — nothing is copied again), carried to that
computer over the device link's file transfer (the inbox,
:func:`backend.web.core.send_files.transfer` → ``/api/transfers`` there —
0.24.2 has it too), and the text the agent receives names the file's path
THERE in place of the one typed here. A path that is not here but is a
shared file of a third computer (``…/.mindflock/hub/<code>/<name>``) is
fetched here by its code first, then carried. Any other path not here is
left as typed (it may well be a path on that computer).

**Session on this computer.** The text stays exactly as typed, except a
shared file's path that is not here: resolved through the person's other
computers by its code and name (fetched into Shared files here, the path
replaced with the copy's). Any other path that is not here is left as typed,
with a quiet hint ("That file isn't on laptop").

**Never by itself:** a file whose name or folder looks like a secret (the
device transfer's own filter: ``.env``, keys, credentials, agent logins,
``.ssh`` …, or a shared file stored as secret-looking) — "not sent: it looks
like a secret", the text left alone; a folder ("not sent: it is a folder");
anything but a regular file; a file over Shared files' own per-item limit
(its size said). A link is followed, but what it leads to is judged too.

**Only the person.** Only a request the person's own page made
(:func:`from_person`: the app's ``X-MindFlock-Person`` header, not cross-site,
never a guest link, never a request another MindFlock relayed) — the MCP
tools, the CLI and agents' messages never set it, so text an agent sends
never makes MindFlock read a file. Carrying a file to another computer also
needs a caller this computer lends its device credential for
(:func:`remote.may_lend_credential`).

**All or nothing.** While files are copied the request waits (the page says
"Sending the file to mac-mini…"); if a copy fails, nothing is sent and the
answer says why (:class:`Failed`) — the person's text stays in their box.

Cheap for ordinary text: :func:`looks_like_paths` (a regex; a path needs a
second segment, so ``/compact`` is no path) gates everything, and text over
:data:`TEXT_MAX` is never looked at.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import re
import stat
import time
import urllib.parse
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from backend.web.core.send_session import Refusal

#: The header the app's own pages put on every request (frontend
#: api/client.ts, the phone's mobile.js).
PERSON_HEADER = "X-MindFlock-Person"
#: Text longer than this is never looked at (a pasted log stays instant).
TEXT_MAX = 16 * 1024
#: At most this many paths of one text are acted on.
PATHS_MAX = 10
#: A file carried to a computer is not carried there again for this long
#: (the same picture pasted twice): its path there is reused.
SENT_TTL_S = 30 * 60

# --------------------------------------------------------------------------- #
# finding paths in text
# --------------------------------------------------------------------------- #
#: Where a path may start: after the start of a line, a space, or an opening
#: quote/bracket — never glued to a word (``and/or``) or a URL
#: (``https://x/y``).
_BEFORE = r"(?:^|(?<=[\s\"'(<\[=`]))"
#: The start of a path: ``~/``, an absolute POSIX path with a SECOND segment
#: (``/a/b`` — so ``/compact`` or ``1 / 2`` is not one), a Windows drive
#: (``C:\``), a UNC path (``\\wsl$\…``), a ``file://`` link.
_START = r"(?:~[/\\]|/[^\s/]+/|[A-Za-z]:[\\/]|\\\\[^\s\\]|file://)"
LOOKS_RE = re.compile(_BEFORE + _START, re.M)

#: A token: path characters, an escaped space (``a\ b``) included.
_TOKEN_RE = re.compile(_BEFORE + r"(" + _START + r"(?:\\ |[^\s\"'`<>|])*)", re.M)
_QUOTED_RE = re.compile(_BEFORE + r"([\"'])(" + _START + r"[^\"'\n]*?)\1", re.M)
_TRAILING = ".,;:!?)]}>"
_DRIVE_RE = re.compile(r"^([A-Za-z]):[\\/](.*)$", re.S)
_UNC_WSL_RE = re.compile(r"^\\\\wsl(?:\$|\.localhost)\\([^\\]+)\\?(.*)$", re.I | re.S)
#: A shared file's path on any computer: ``…/.mindflock/hub/<code>/<name>``.
#: Where WSL mounts the Windows drives (``/mnt/c``).
WSL_ROOT = "/mnt"
_HUB_PATH_RE = re.compile(
    r"[/\\]\.mindflock[/\\]hub[/\\]([a-z2-9]{4,8})[/\\]([^/\\]+)$"
)


def looks_like_paths(text) -> bool:
    """Whether ``text`` may hold a path worth looking at (cheap: a regex)."""
    return (
        isinstance(text, str)
        and 0 < len(text) <= TEXT_MAX
        and LOOKS_RE.search(text) is not None
    )


@dataclass
class Span:
    """One path in a text: ``text[start:end]`` as typed (quotes included),
    ``inner`` the path itself, ``style`` how it was written (``quoted``,
    ``escaped``, ``whole`` — the whole line, spaces and all — or ``plain``)."""

    start: int
    end: int
    inner: str
    style: str
    quote: str = ""


def _in_wsl() -> bool:
    if os.environ.get("WSL_DISTRO_NAME"):
        return True
    try:
        with open("/proc/version", encoding="utf-8", errors="replace") as f:
            return "microsoft" in f.read().lower()
    except OSError:
        return False


def to_local(inner: str) -> str:
    """The path ``inner`` (as typed) names on THIS computer: ``~`` expanded,
    a ``file://`` link decoded, shell-escaped characters unescaped, a
    Windows path mapped when MindFlock runs in WSL (``C:\\x`` →
    ``/mnt/c/x``, ``\\\\wsl$\\<distro>\\x`` → ``/x``). ``""`` when it can
    name nothing here (a Windows path on a Mac)."""
    s = (inner or "").strip()
    if not s:
        return ""
    if s.lower().startswith("file://"):
        u = urllib.parse.urlsplit(s)
        if u.netloc not in ("", "localhost"):
            return ""
        s = urllib.parse.unquote(u.path)
        if re.match(r"^/[A-Za-z]:/", s):
            s = s[1:]
    win = _DRIVE_RE.match(s)
    unc = s.startswith("\\\\")
    if win or unc:
        if os.name == "nt":
            return s
        if not _in_wsl():
            return ""
        if win:
            rest = win.group(2).replace("\\", "/")
            return "%s/%s/%s" % (WSL_ROOT.rstrip("/"), win.group(1).lower(), rest)
        m = _UNC_WSL_RE.match(s)
        if not m:
            return ""
        return "/" + m.group(2).replace("\\", "/")
    if "\\" in s and os.name != "nt":
        s = re.sub(r"\\(.)", r"\1", s)
    if s.startswith("~/") or s.startswith("~\\"):
        s = os.path.expanduser("~") + "/" + s[2:]
    return s


def _exists(local: str) -> bool:
    try:
        return bool(local) and os.path.lexists(local)
    except (OSError, ValueError):
        return False


def _hub_code(raw: str) -> Optional[Tuple[str, str]]:
    """``(code, name)`` when ``raw`` is a shared file's path (on any
    computer), else None."""
    m = _HUB_PATH_RE.search((raw or "").rstrip())
    return (m.group(1), m.group(2)) if m else None


def _trim(raw: str) -> str:
    """``raw`` without trailing punctuation ("see /a/b.png.") — unless the
    path with it is a real file here."""
    if _exists(to_local(raw)):
        return raw
    cut = raw
    while cut and cut[-1] in _TRAILING:
        cut = cut[:-1]
        if _exists(to_local(cut)):
            return cut
    return cut


#: A path inside a sentence may run over this many spaces ("look at
#: /home/me/My Pictures/cat 2.png please").
SPACED_WORDS = 6


def _spaced(line: str, at: int, raw: str) -> str:
    """The longest real file here that starts at ``line[at:]`` with ``raw``
    and runs on over at most :data:`SPACED_WORDS` spaces, else ``""``."""
    rest = line[at:]
    best = ""
    cut = len(raw)
    for _ in range(SPACED_WORDS):
        sp = rest.find(" ", cut)
        if sp < 0:
            break
        nxt = rest.find(" ", sp + 1)
        cand = _trim(rest[: len(rest) if nxt < 0 else nxt])
        if _exists(to_local(cand)):
            best = cand
        if nxt < 0:
            break
        cut = nxt
    return best


def find(text: str) -> List[Span]:
    """The paths in ``text``, in order. A line that is one path as a whole
    (spaces and all, quoted or not) is one span; otherwise quoted paths,
    then path-looking words (escaped spaces kept)."""
    if not looks_like_paths(text):
        return []
    spans: List[Span] = []
    pos = 0
    for line in text.splitlines(keepends=True):
        body = line.rstrip("\r\n")
        lead = len(body) - len(body.lstrip())
        whole = body.strip()
        base = pos
        pos += len(line)
        if not whole:
            continue
        q = (
            whole[0]
            if whole[0] in "\"'" and len(whole) > 1 and whole[-1] == whole[0]
            else ""
        )
        inner = whole[1:-1] if q else whole
        if (
            " " in inner
            and LOOKS_RE.match(inner)
            and (_exists(to_local(inner)) or _hub_code(inner))
        ):
            s = base + lead
            style = "quoted" if q else ("escaped" if "\\ " in inner else "whole")
            spans.append(Span(s, s + len(whole), inner, style, q))
            continue
        taken: List[Tuple[int, int]] = []
        for m in _QUOTED_RE.finditer(body):
            spans.append(
                Span(base + m.start(), base + m.end(), m.group(2), "quoted", m.group(1))
            )
            taken.append((m.start(), m.end()))
        for m in _TOKEN_RE.finditer(body):
            a = m.start(1)
            if any(x <= a < y for x, y in taken):
                continue
            if spans and spans[-1].end > base + a:
                continue  # inside a path just extended across spaces
            raw = _trim(m.group(1))
            if not raw or not LOOKS_RE.match(raw):
                continue
            style = "escaped" if "\\ " in raw and not _DRIVE_RE.match(raw) else "plain"
            longer = "" if _exists(to_local(raw)) else _spaced(body, a, raw)
            if longer:
                raw, style = longer, "bare"
            spans.append(Span(base + a, base + a + len(raw), raw, style))
    spans.sort(key=lambda s: s.start)
    return spans


def _shape(path: str, span: Span) -> str:
    """``path`` written the way the person wrote the one it replaces."""
    if span.style == "quoted":
        return span.quote + path + span.quote
    if span.style == "escaped":
        return path.replace(" ", "\\ ")
    if span.style == "plain" and re.search(r"\s", path):
        return '"' + path + '"'
    return path


# --------------------------------------------------------------------------- #
# who may
# --------------------------------------------------------------------------- #
def from_person(request) -> bool:
    """Whether ``request`` is the person's own page (see the module doc).
    Never raises (no)."""
    try:
        h = request.headers
        if (h.get(PERSON_HEADER) or "").strip() != "1":
            return False
        site = (h.get("sec-fetch-site") or "").strip().lower()
        if site not in ("", "same-origin", "none"):
            return False
        from backend.web.core import guests as _guests
        from backend.web.core import remote as _remote

        if _guests.scope_guest(request) is not None or _remote.from_remote(request):
            return False
        return True
    except Exception:  # noqa: BLE001 — fail closed
        return False


# --------------------------------------------------------------------------- #
# what a path is
# --------------------------------------------------------------------------- #
class Failed(Exception):
    """A copy failed: nothing is sent; ``message`` says why."""

    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


@dataclass
class _Look:
    kind: str  # file | folder | other | missing
    local: str = ""
    real: str = ""
    size: int = 0
    name: str = ""
    hub_id: str = ""  # a live shared file of this computer it already is
    secret: bool = False


def _secret_path(real: str, typed: str) -> bool:
    """The device transfer's filter (``send_files.classify``) on the file's
    name and on every folder of both the typed and the real path — except
    the shared-files folder itself (its items are judged by their record)."""
    from backend.web.core import hub as _hub
    from backend.web.core import send_files as _send_files

    root = os.path.realpath(_hub.root())
    for p in {real, typed}:
        if not p:
            continue
        rp = os.path.realpath(p) if p == real else p
        if rp.startswith(root + os.sep):
            rel = os.path.relpath(rp, root)
            parts = rel.split(os.sep)
            check = parts[-1]
        else:
            check = p.replace("\\", "/")
        if _send_files.classify(check) in ("secret", "never"):
            return True
    return False


def _look(local: str) -> _Look:
    """What ``local`` is on this computer (blocking: run in a thread)."""
    from backend.web.core import hub as _hub

    if not _exists(local):
        return _Look("missing", local)
    try:
        real = os.path.realpath(local)
        st = os.stat(real)
    except (OSError, ValueError):
        return _Look("missing", local)
    name = os.path.basename(real.rstrip("/\\")) or real
    if stat.S_ISDIR(st.st_mode):
        return _Look("folder", local, real, 0, name)
    if not stat.S_ISREG(st.st_mode):
        return _Look("other", local, real, 0, name)
    look = _Look("file", local, real, st.st_size, name)
    root = os.path.realpath(_hub.root())
    if real.startswith(root + os.sep):
        parts = os.path.relpath(real, root).split(os.sep)
        if len(parts) == 2:
            try:
                rec = _hub.get(parts[0])
            except Refusal:
                rec = None
            if rec and not rec.get("removed") and rec.get("name") == parts[1]:
                look.hub_id = rec["id"]
                look.secret = bool(rec.get("secret"))
                return look
    look.secret = _secret_path(real, local)
    return look


#: Files a path inside other words may still carry by itself: what a
#: person shows an agent (pictures, PDFs, documents, archives, audio,
#: video) rather than code a session has its own copy of.
SHOWN_EXT = frozenset(
    "png jpg jpeg gif webp bmp tif tiff heic heif svg ico pdf "
    "doc docx odt rtf xls xlsx ods csv ppt pptx odp key pages numbers epub "
    "zip tar gz tgz bz2 xz 7z rar zst "
    "mp3 wav m4a aac flac ogg opus mp4 mov m4v webm mkv avi".split()
)
#: Folders a mentioned path never carries from: they hold the system, and
#: the other computer has its own (``/etc/hosts``, ``/usr/bin/python3``).
_SYSTEM_DIRS = (
    "/usr",
    "/etc",
    "/bin",
    "/sbin",
    "/lib",
    "/opt",
    "/proc",
    "/sys",
    "/dev",
    "/run",
    "/System",
    "/Library",
    "/Applications",
    "/private/etc",
)


def _system(real: str) -> bool:
    """Whether ``real`` lies in a system folder (Windows ones too, when
    MindFlock runs in WSL: ``/mnt/c/Windows``, ``/mnt/c/Program Files*``)."""
    p = real.replace("\\", "/")
    if p.startswith("/var/") or p == "/var":
        return not p.startswith("/var/folders/")
    if p.startswith("/private/var/") and not p.startswith("/private/var/folders/"):
        return True
    if re.match(r"^/lib[^/]*(/|$)", p):  # /lib, /lib64, /libexec …
        return True
    if any(p == d or p.startswith(d + "/") for d in _SYSTEM_DIRS):
        return True
    m = re.match(
        r"^(?:/mnt/[a-z]|[A-Za-z]:)/(windows|program files[^/]*)(/|$)", p, re.I
    )
    return bool(m)


def _checkout(real: str) -> str:
    """The git checkout ``real`` lies in (the folder holding ``.git``, a
    folder or a worktree's file), ``""`` for none. Parents only, stopping at
    the first that can't be read (blocking: run in a thread)."""
    d = os.path.dirname(real)
    for _ in range(64):
        if _exists(os.path.join(d, ".git")):
            return d
        up = os.path.dirname(d)
        if up == d:
            return ""
        d = up
    return ""


def _origin(checkout: str) -> str:
    """The checkout's ``origin`` URL from its git config, ``""`` when
    unknown (a worktree's ``.git`` file points at its main config)."""
    try:
        git = os.path.join(checkout, ".git")
        if os.path.isfile(git):
            with open(git, encoding="utf-8", errors="replace") as f:
                line = f.read(4096).strip()
            gitdir = line.partition("gitdir:")[2].strip()
            gitdir = os.path.normpath(os.path.join(checkout, gitdir))
            common = os.path.join(gitdir, "commondir")
            if os.path.isfile(common):
                with open(common, encoding="utf-8", errors="replace") as f:
                    gitdir = os.path.normpath(
                        os.path.join(gitdir, f.read(4096).strip())
                    )
            git = gitdir
        with open(os.path.join(git, "config"), encoding="utf-8", errors="replace") as f:
            text = f.read(256 * 1024)
    except OSError:
        return ""
    m = re.search(r'\[remote "origin"\][^\[]*?^\s*url\s*=\s*(\S+)', text, re.M | re.S)
    return m.group(1) if m else ""


def _repo_word(v: str) -> str:
    """A repository's short name from a URL or a folder: ``shop`` for
    ``git@host:me/shop.git``, ``/w/shop`` or a worktree ``shop_1a2b3c``."""
    v = str(v or "").rstrip("/\\")
    v = re.split(r"[/\\:]", v)[-1] if v else ""
    v = re.sub(r"\.git$", "", v)
    return re.sub(r"_[0-9a-f]{6,}$", "", v).lower()


def _same_repo(dev: Optional[dict], session: str, checkout: str) -> bool:
    """Whether the session ``session`` on ``dev`` works in the repository
    ``checkout`` is a clone of: the same origin, or the same project name
    (its row as that computer listed it)."""
    if not dev or not session or not checkout:
        return False
    row = next(
        (
            r
            for r in dev.get("instances") or []
            if isinstance(r, dict) and r.get("title") == session
        ),
        None,
    )
    if row is None:
        return False
    origin = _origin(checkout)
    want = {w for w in (_repo_word(checkout), _repo_word(origin)) if w}
    for k, v in row.items():
        if (
            not isinstance(v, str)
            or not v
            or not any(x in k for x in ("repo", "path", "url", "folder"))
        ):
            continue
        if origin and _repo_word(v) and origin.rstrip("/").removesuffix(".git") in v:
            return True
        if _repo_word(v) in want:
            return True
    return False


def _only_paths(text: str, spans: List["Span"]) -> bool:
    """Whether ``text`` is nothing but its paths: with them taken out, only
    spaces, quotes and line breaks are left."""
    rest, last = [], 0
    for sp in spans:
        rest.append(text[last : sp.start])
        last = sp.end
    rest.append(text[last:])
    return not re.sub(r"[\s\"'`]+", "", "".join(rest))


def _mentioned_may_go(look: "_Look") -> bool:
    """A path inside other words carries its file only when it is a shared
    file already, something shown (:data:`SHOWN_EXT`), or a file outside
    every git checkout and every system folder: a traceback's or a
    question's project file stays as typed (the agent there has its own)."""
    if look.hub_id:
        return True
    ext = os.path.splitext(look.name)[1].lstrip(".").lower()
    if ext in SHOWN_EXT:
        return True
    return not _system(look.real) and not _checkout(look.real)


def _sha_of(real: str) -> str:
    h = hashlib.sha256()
    fd = os.open(
        real, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0)
    )
    with os.fdopen(fd, "rb") as f:
        while True:
            b = f.read(1024 * 1024)
            if not b:
                break
            h.update(b)
    return h.hexdigest()


def _into_hub(look: _Look, note: str) -> Tuple[dict, bool]:
    """The shared file ``look`` is or becomes → ``(public record, added)``:
    one it already is (its code kept), one with the same name and bytes,
    else a new item added from the file (blocking: run in a thread)."""
    from backend.web.core import hub as _hub

    if look.hub_id:
        return _hub.get(look.hub_id), False
    sha = _sha_of(look.real)
    for rec in _hub.list_items().get("items") or []:
        if rec.get("sha256") == sha and rec.get("name") == _hub.clean_name(look.name):
            return rec, False
    fd = os.open(
        look.real,
        os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_BINARY", 0),
    )
    st = os.fstat(fd)
    if not stat.S_ISREG(st.st_mode):
        os.close(fd)
        raise Refusal(400, "not_a_file", "%s is not a regular file" % look.name)

    def chunks():
        with os.fdopen(fd, "rb") as f:
            while True:
                b = f.read(1024 * 1024)
                if not b:
                    return
                yield b

    rec = _hub.add_stream(chunks(), look.name, declared=st.st_size, by="you", note=note)
    return rec, True


# --------------------------------------------------------------------------- #
# carrying a shared file to another computer
# --------------------------------------------------------------------------- #
#: (device key, sha256, name) -> (time, path there)
_SENT: Dict[Tuple[str, str, str], Tuple[float, str]] = {}


def _join_there(folder: str, name: str) -> str:
    sep = "\\" if ("\\" in folder and "/" not in folder) else "/"
    return folder.rstrip("/\\") + sep + name


async def carry(dev: dict, rec: dict) -> str:
    """Carry shared file ``rec`` to ``dev`` (its inbox, over the device
    link) → its path there. The same bytes carried there lately are not
    sent again. A :class:`Failed` when it can't be."""
    from backend.web.core import hub as _hub
    from backend.web.core import send_files as _send_files

    key = str(dev.get("key") or "")
    # Same bytes under another name are another file there (its own name).
    cache = (key, str(rec.get("sha256") or ""), str(rec.get("name") or ""))
    hit = _SENT.get(cache)
    if hit and time.time() - hit[0] < SENT_TTL_S:
        return hit[1]
    name = rec["name"]
    files = [
        {"path": name, "size": int(rec["size"]), "sha256": rec["sha256"], "exec": False}
    ]
    manifest = {
        "v": 1,
        "kind": "files",
        "from_device": _hub.self_device(),
        "from_session": "",
        "note": "Pasted in MindFlock (shared file file:%s)" % rec["id"],
        "to_session": "",
        "files": files,
        "total_size": int(rec["size"]),
        "total_sha256": _send_files.total_sha256(files),
    }
    try:
        landed = await _send_files.transfer(dev, manifest, [_hub.path_of(rec)])
    except Refusal as r:
        raise Failed(502 if r.status >= 500 else 409, r.message) from None
    folder = str((landed or {}).get("path") or "")
    got = [
        f.get("path") for f in (landed or {}).get("files") or [] if isinstance(f, dict)
    ]
    if not folder:
        raise Failed(
            502, "%s took the file but did not say where it is" % _dev_name(dev)
        )
    there = _join_there(folder, got[0] if got and isinstance(got[0], str) else name)
    _SENT[cache] = (time.time(), there)
    return there


def _dev_name(dev: Optional[dict]) -> str:
    if not dev:
        return "this computer"
    return str(dev.get("host") or dev.get("key") or "the other computer")


def _here_name() -> str:
    try:
        from backend.web.core import remote as _remote

        me = _remote.self_identity()
        return str(me.get("host") or me.get("key") or "") or "this computer"
    except Exception:  # noqa: BLE001
        return "this computer"


# --------------------------------------------------------------------------- #
# the decision
# --------------------------------------------------------------------------- #
@dataclass
class Outcome:
    text: str
    notes: List[str] = field(default_factory=list)
    sent: List[dict] = field(default_factory=list)

    @property
    def note(self) -> str:
        return " · ".join(self.notes)


def _shown(name: str) -> str:
    from backend.web.core import hub as _hub

    return _hub.shown_name(name)


def _human(n: int) -> str:
    from backend.web.core import send_files as _send_files

    return _send_files.human(n)


async def _holder(scope: dict, code: str, name: str) -> Optional[Tuple[str, str]]:
    """``(key, name)`` of the one other computer of the person that offers
    shared file ``code`` under ``name``; None when none (or more than one)
    does."""
    from backend.web.core import hub as _hub
    from backend.web.core import hub_remote as _hub_remote

    want = _hub.clean_name(name)
    for fresh in (False, True):  # the cached listing first; a miss asks again
        try:
            listing = await _hub_remote.list_all(scope, fresh=fresh)
        except Exception:  # noqa: BLE001 — nobody to ask
            return None
        hits = [
            (e["device"], str(e.get("name") or e["device"]))
            for e in listing.get("devices") or []
            if e.get("state") == "ok"
            and any(
                it.get("id") == code and it.get("name") == want
                for it in e.get("items") or []
            )
        ]
        if len(hits) == 1:
            return hits[0]
        if hits:
            return None
    return None


async def _fetch_here(scope: dict, device: str, code: str) -> dict:
    """Shared file ``code`` of ``device`` brought here → its record; a
    secret-looking one is a Refusal ``secret``; anything else failing is
    :class:`Failed`."""
    from backend.web.core import hub_remote as _hub_remote

    try:
        return await _hub_remote.fetch(scope, device, code)
    except Refusal as r:
        if r.code == "secret":
            raise
        raise Failed(502 if r.status >= 500 else 409, r.message) from None


async def prepare(
    scope: dict, text: str, *, dev: Optional[dict] = None, session: str = ""
) -> Outcome:
    """``text`` with its paths made to work where the session runs: on
    ``dev`` (another computer's live state) or, with None, here. Raises
    :class:`Failed` when a copy fails (send nothing): what this call put in
    Shared files is taken out again — all or nothing."""
    added: List[str] = []
    try:
        return await _prepare(scope, text, dev, added, session)
    except Failed:
        await asyncio.to_thread(_take_back, added)
        raise


def _take_back(ids: List[str]) -> None:
    from backend.web.core import hub as _hub

    for iid in ids:
        try:
            _hub.remove(iid)
        except Exception:  # noqa: BLE001 — gone already
            pass


def wants(text, remote: bool = False) -> bool:
    """Whether ``text`` is worth a look: it looks like it holds a path, or —
    for a session on another computer — a shared-file code (``file:k7m2``:
    this computer's item, which that computer can't read)."""
    if not isinstance(text, str) or not text:
        return False
    if looks_like_paths(text):
        return True
    if not remote:
        return False
    from backend.web.core import hub as _hub

    return _hub.has_code(text)


async def _codes_out(scope: dict, text: str) -> str:
    """``text`` with its shared-file codes expanded HERE (the item's line:
    kind, name, its path on this computer): the path is then carried like
    any other. An item on a third computer is fetched here first."""
    from backend.web.core import hub as _hub
    from backend.web.core import hub_remote as _hub_remote

    try:
        await _hub_remote.prepare_codes(scope, text)
    except Exception:  # noqa: BLE001 — what can't be fetched stays as typed
        pass
    return (await asyncio.to_thread(_hub.expand, text))[0]


async def for_device(scope: dict, dev: dict, text: str, session: str = "") -> Outcome:
    """Words for a session on ``dev`` from a door that is not the device
    proxy (the top box, a moved session's queue): :func:`prepare` when the
    person's own page sent them and this computer lends its credential for
    the caller; else ``text`` as it is. Raises :class:`Failed`."""
    if not wants(text, True) or not from_person(_scope_request(scope)):
        return Outcome(text)
    from backend.web.core import remote as _remote

    if not await _remote.may_lend_credential(scope) or not _remote.is_linked(dev):
        return Outcome(text)
    return await prepare(scope, text, dev=dev, session=session)


async def _prepare(
    scope: dict, text: str, dev: Optional[dict], added: List[str], session: str = ""
) -> Outcome:
    if dev is not None:
        from backend.web.core import hub as _hub

        if _hub.has_code(text):
            text = await _codes_out(scope, text)
    out = Outcome(text)
    spans = await asyncio.to_thread(find, text) if looks_like_paths(text) else []
    if not spans:
        return out
    from backend.web.core import hub as _hub

    where = _dev_name(dev) if dev else _here_name()
    lim = await asyncio.to_thread(_hub.limits)
    pieces: List[str] = []
    last = 0
    missing: List[str] = []
    sent_names: List[str] = []
    fetched: List[Tuple[str, str]] = []
    alone = _only_paths(text, spans)
    copies: List[Tuple[str, str]] = []
    if len(spans) > PATHS_MAX:
        out.notes.append("only the first %d paths were looked at" % PATHS_MAX)
        spans = spans[:PATHS_MAX]
    for sp in spans:
        local = to_local(sp.inner)
        look = await asyncio.to_thread(_look, local) if local else _Look("missing")
        typed_name = re.split(r"[/\\]", sp.inner.rstrip("/\\"))[-1] or sp.inner
        repl: Optional[str] = None
        if look.kind == "missing":
            hub = _hub_code(sp.inner)
            if hub is not None:
                found = await _holder(scope, hub[0], hub[1])
                holder = found[0] if found else ""
                if holder and (dev is None or holder != str(dev.get("key") or "")):
                    try:
                        rec = await _fetch_here(scope, holder, hub[0])
                        if not rec.get("already"):
                            added.append(rec["id"])
                    except Refusal:
                        out.notes.append(
                            "%s: not sent: it looks like a secret" % _shown(hub[1])
                        )
                        rec = None
                    if rec is not None:
                        if dev is None:
                            repl = rec["path"]
                            fetched.append((rec["name"], found[1]))
                        else:
                            repl = await carry(dev, rec)
                            sent_names.append(rec["name"])
                elif dev is None and not holder:
                    missing.append(hub[1])
            elif dev is None:
                missing.append(typed_name)
        elif dev is None:
            pass  # a path here, for a session here: exactly as typed
        elif (
            look.kind == "file"
            and not alone
            and not await asyncio.to_thread(_mentioned_may_go, look)
        ):
            pass  # only mentioned (a traceback, a question): as typed, quietly
        elif look.kind == "folder":
            out.notes.append("%s is a folder: not sent" % _shown(look.name))
        elif look.kind == "other":
            out.notes.append("%s is not a regular file: not sent" % _shown(look.name))
        elif look.secret:
            out.notes.append("%s: not sent: it looks like a secret" % _shown(look.name))
        elif look.size > lim["item_bytes"] and not look.hub_id:
            out.notes.append(
                "%s is %s: not sent (Shared files takes at most %s a file)"
                % (_shown(look.name), _human(look.size), _human(lim["item_bytes"]))
            )
        else:
            try:
                rec, new = await asyncio.to_thread(
                    _into_hub, look, "Pasted for a session on %s" % where
                )
                if new:
                    added.append(rec["id"])
            except Refusal as r:
                raise Failed(409, "%s: %s" % (_shown(look.name), r.message)) from None
            except OSError as err:
                raise Failed(
                    409,
                    "%s could not be read: %s"
                    % (_shown(look.name), err.strerror or err),
                ) from None
            if rec.get("secret"):
                out.notes.append(
                    "%s: not sent: it looks like a secret" % _shown(look.name)
                )
            else:
                repl = await carry(dev, rec)
                sent_names.append(rec["name"])
                out.sent.append({"name": rec["name"], "id": rec["id"], "path": repl})
                if not look.hub_id:
                    co = await asyncio.to_thread(_checkout, look.real)
                    if co and await asyncio.to_thread(_same_repo, dev, session, co):
                        copies.append(
                            (rec["name"], _repo_word(co) or os.path.basename(co))
                        )
        pieces.append(text[last : sp.start])
        pieces.append(_shape(repl, sp) if repl is not None else text[sp.start : sp.end])
        last = sp.end
    pieces.append(text[last:])
    out.text = "".join(pieces)
    if sent_names:
        if len(sent_names) == 1:
            out.notes.insert(
                0,
                "%s is in Shared files; the agent on %s gets it"
                % (_shown(sent_names[0]), where),
            )
        else:
            out.notes.insert(
                0,
                "%d files are in Shared files; the agent on %s gets them"
                % (len(sent_names), where),
            )
    for name, repo in copies:
        out.notes.append(
            "%s is a copy; the agent has its own in %s" % (_shown(name), repo)
        )
    for name, holder in fetched:
        out.notes.append("%s came from %s's Shared files" % (_shown(name), holder))
    if missing:
        out.notes.append(
            ("That file isn't on %s" % where)
            if len(missing) == 1
            else ("%d of those files aren't on %s" % (len(missing), where))
        )
    return out


async def send_upload(
    scope: dict, dev: dict, data: bytes, name: str, typed: str = ""
) -> Outcome:
    """A picture or file pasted or dropped for a session on ``dev``: put in
    Shared files here, carried there → an :class:`Outcome` whose ``text`` is
    its path there."""
    from backend.web.core import hub as _hub

    if _hub.secret_name(name) or (typed and _hub.secret_name(typed)):
        raise Failed(
            403, "%s: not sent: it looks like a secret" % _shown(typed or name)
        )
    try:
        rec = await asyncio.to_thread(
            _hub.add_stream,
            [data],
            name,
            declared=len(data),
            by="you",
            note="Pasted for a session on %s" % _dev_name(dev),
        )
    except Refusal as r:
        raise Failed(r.status if 400 <= r.status < 500 else 409, r.message) from None
    try:
        there = await carry(dev, rec)
    except Failed:
        await asyncio.to_thread(_take_back, [rec["id"]])
        raise
    return Outcome(
        there,
        [
            "%s is in Shared files; the agent on %s gets it"
            % (_shown(rec["name"]), _dev_name(dev))
        ],
        [{"name": rec["name"], "id": rec["id"], "path": there}],
    )


# --------------------------------------------------------------------------- #
# the device proxy's door
# --------------------------------------------------------------------------- #
#: Per-session routes (the tail after ``/api/instances/<title>``) whose text
#: fields are the person's words to the agent.
_SESSION_ROUTES = {
    "/send": ("text",),
    "/queue": ("text", "texts"),
    "/queue/edit": ("text",),
    "/answer": ("text",),
}


def proxied_fields(scope: dict, target_path: str, fwd: bool) -> Tuple[str, ...]:
    """The JSON fields of a proxied request to look at, ``()`` for none:
    POSTs of :data:`_SESSION_ROUTES` on a namespaced session, and a create
    forwarded to another computer (``prompt``)."""
    if scope.get("type") != "http" or scope.get("method") != "POST":
        return ()
    if fwd:
        return ("prompt",) if target_path == "/api/instances" else ()
    prefix = "/api/instances/"
    if not target_path.startswith(prefix):
        return ()
    _seg, slash, tail = target_path[len(prefix) :].partition("/")
    return _SESSION_ROUTES.get("/" + tail, ()) if slash else ()


def _session_of(scope: dict) -> str:
    """The session's own name on the other computer from a proxied
    ``/api/instances/<device>::<title>/…`` path, ``""`` for none."""
    from urllib.parse import unquote

    path = str(scope.get("path") or "")
    prefix = "/api/instances/"
    if not path.startswith(prefix):
        return ""
    seg = unquote(path[len(prefix) :].partition("/")[0])
    return seg.partition("::")[2]


def _scope_request(scope: dict):
    from starlette.requests import Request

    return Request(scope)


async def rewrite_request(
    scope: dict, dev: dict, fields: Tuple[str, ...], body: bytes
) -> Tuple[bytes, Outcome]:
    """The proxied request's ``body`` with the paths in ``fields`` made to
    work on ``dev``, and what to tell the person. Untouched (an empty
    Outcome) unless the person's own page sent it and this computer lends
    its credential for the caller. :class:`Failed` → send nothing."""
    none = Outcome("")
    if not fields or not body or len(body) > 1024 * 1024:
        return body, none
    try:
        doc = json.loads(body.decode("utf-8"))
    except (ValueError, UnicodeDecodeError):
        return body, none
    if not isinstance(doc, dict):
        return body, none
    if doc.get("enter") is True or doc.get("voice") is True or "erase" in doc:
        return body, none
    if doc.get("spawned") is True:
        return body, none
    texts = []
    for f in fields:
        v = doc.get(f)
        if isinstance(v, str):
            texts.append(v)
        elif isinstance(v, list):
            texts.extend(x for x in v if isinstance(x, str))
    if not any(wants(t, True) for t in texts):
        return body, none
    if not from_person(_scope_request(scope)):
        return body, none
    from backend.web.core import remote as _remote

    if not await _remote.may_lend_credential(scope) or not _remote.is_linked(dev):
        return body, none
    total = Outcome("")
    session = _session_of(scope)
    for f in fields:
        v = doc.get(f)
        if isinstance(v, str) and wants(v, True):
            got = await prepare(scope, v, dev=dev, session=session)
            doc[f] = got.text
            total.notes.extend(got.notes)
            total.sent.extend(got.sent)
        elif isinstance(v, list):
            new = []
            for x in v:
                if isinstance(x, str) and wants(x, True):
                    got = await prepare(scope, x, dev=dev, session=session)
                    new.append(got.text)
                    total.notes.extend(got.notes)
                    total.sent.extend(got.sent)
                else:
                    new.append(x)
            doc[f] = new
    if not total.notes and not total.sent:
        return body, total
    return json.dumps(doc).encode("utf-8"), total


def flag(body: dict, outcome: Optional[Outcome]) -> dict:
    """An answer's word on what was done with its paths (``paste_note``,
    ``paste_sent``)."""
    if outcome is not None and (outcome.notes or outcome.sent):
        if outcome.notes:
            body["paste_note"] = outcome.note
        if outcome.sent:
            body["paste_sent"] = outcome.sent
    return body


def failed_body(err: Failed) -> dict:
    return {"error": "Nothing was sent: " + err.message, "paste_failed": True}


async def proxy_door(scope: dict, receive, send, dev: dict, fields: Tuple[str, ...]):
    """The device proxy's call before it forwards a request whose
    ``fields`` may carry the person's words: the body read and rewritten
    (:func:`rewrite_request`) → ``(receive, send)`` to forward with — the
    new body, and an answer that says what was done — or None when a copy
    failed (answered here: nothing sent, the answer says why)."""
    body = b""
    while True:
        msg = await receive()
        if msg["type"] == "http.disconnect":
            return None
        body += msg.get("body", b"")
        if not msg.get("more_body"):
            break
    try:
        body, outcome = await rewrite_request(scope, dev, fields, body)
    except Failed as err:
        from starlette.responses import JSONResponse

        await JSONResponse(failed_body(err), status_code=err.status)(
            scope, receive, send
        )
        return None
    sent = {"done": False}

    async def replay():
        if sent["done"]:
            return await receive()
        sent["done"] = True
        return {"type": "http.request", "body": body, "more_body": False}

    if outcome.notes or outcome.sent:
        send = note_on_answer(send, outcome)
    return replay, send


def note_on_answer(send, outcome: Outcome):
    """Wrap a proxied answer's ``send`` so its JSON body carries
    :func:`flag`'s fields (what was carried, what was not and why). A body
    that is not a JSON object passes unchanged."""
    state = {"start": None, "buf": b""}

    async def wrapped(msg) -> None:
        if msg.get("type") == "http.response.start":
            state["start"] = msg
            return
        if msg.get("type") != "http.response.body":
            await send(msg)
            return
        state["buf"] += msg.get("body", b"")
        if msg.get("more_body"):
            return
        data = state["buf"]
        try:
            doc = json.loads(data.decode("utf-8")) if data else None
        except (ValueError, UnicodeDecodeError):
            doc = None
        if isinstance(doc, dict):
            data = json.dumps(flag(doc, outcome)).encode("utf-8")
        start = state["start"] or {"type": "http.response.start", "status": 200}
        headers = [
            (k, v)
            for k, v in start.get("headers") or []
            if k.lower() != b"content-length"
        ]
        await send(dict(start, headers=headers))
        await send({"type": "http.response.body", "body": data, "more_body": False})

    return wrapped
