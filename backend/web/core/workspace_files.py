"""A session's workspace files: read, list, search, and one small hand edit.

The file view on the Diff tab (and the phone's, read-only) reads through
here; ``routes/workspace_files.py`` only translates HTTP. Not an editor:
there is no create, rename or delete, and an edit replaces a run of lines
in a file that already exists.

**Nothing is read or written outside the session's worktree.** Every path
is worktree-relative; :func:`resolve` refuses an absolute path, a ``..``
step, anything under ``.git``, and a path whose real location (symlinks
followed) is outside the worktree. A write also refuses a symlink at the
leaf whatever it points at, opens nothing by following a link, and lands
through a temporary file in the same folder plus ``os.replace``.

**An edit never loses the agent's work.** The view sends the ``sha`` of the
text it showed; when the file on disk no longer has that sha (the agent
wrote it since) the edit is refused with :class:`Stale` and nothing is
written.

Every agent CLI is served the same way: this reads the worktree, never a
CLI's own state.
"""

from __future__ import annotations

import hashlib
import os
import re
import subprocess
import tempfile
from typing import Any, Dict, List, Optional, Tuple

#: The most a file may hold to be shown (bigger: ``too_big``, no text).
MAX_READ = 8 * 1024 * 1024
#: The most a file may hold to be edited.
MAX_EDIT = 2 * 1024 * 1024
#: The most lines one hand edit may replace or bring.
MAX_EDIT_LINES = 200
#: How many files the list returns at most.
MAX_FILES = 20000
#: How many hits a workspace search returns at most.
MAX_HITS = 400
#: How long one hit's line text may be.
HIT_TEXT = 240
#: The shortest search accepted.
MIN_QUERY = 2

_SNIFF = 8192


class BadPath(ValueError):
    """A path that is not a file of this worktree (the message says why)."""


class Stale(ValueError):
    """The file changed on disk since the view read it."""


class TooBig(ValueError):
    """A file or an edit past the caps."""


def _parts(rel: Any) -> List[str]:
    if not isinstance(rel, str) or not rel.strip():
        raise BadPath("path is required")
    if "\x00" in rel:
        raise BadPath("path is not a file name")
    raw = rel.replace("\\", "/")
    if raw.startswith("/") or re.match(r"^[A-Za-z]:", raw):
        raise BadPath("absolute paths are not allowed")
    parts = [p for p in raw.split("/") if p not in ("", ".")]
    if not parts:
        raise BadPath("path is required")
    if any(p == ".." for p in parts):
        raise BadPath("path escapes the worktree")
    if parts[0] == ".git":
        raise BadPath("the .git folder is not shown")
    return parts


def _inside(path: str, root: str) -> bool:
    return path == root or path.startswith(root.rstrip(os.sep) + os.sep)


def resolve(wt: str, rel: Any) -> Tuple[str, str]:
    """``(clean_rel, absolute_path)`` for an existing regular file of the
    worktree ``wt``, or :class:`BadPath`. The real path (links followed)
    must stay inside the worktree's real path."""
    if not wt or not os.path.isdir(wt):
        raise BadPath("the session has no workspace")
    parts = _parts(rel)
    clean = "/".join(parts)
    root = os.path.realpath(wt)
    full = os.path.join(root, *parts)
    real = os.path.realpath(full)
    if not _inside(real, root) or real == root:
        raise BadPath("path resolves outside the worktree")
    if os.path.relpath(real, root).split(os.sep)[0] == ".git":
        raise BadPath("the .git folder is not shown")
    if not os.path.isfile(real):
        raise BadPath("no such file")
    return clean, full


def text_sha(data: bytes) -> str:
    return hashlib.sha1(data).hexdigest()


def _is_binary(head: bytes) -> bool:
    return b"\x00" in head


_LANG = {
    "py": "python",
    "pyi": "python",
    "js": "js",
    "jsx": "js",
    "mjs": "js",
    "cjs": "js",
    "ts": "js",
    "tsx": "js",
    "json": "json",
    "css": "css",
    "scss": "css",
    "less": "css",
    "html": "html",
    "htm": "html",
    "xml": "html",
    "svg": "html",
    "vue": "html",
    "md": "markdown",
    "markdown": "markdown",
    "sh": "shell",
    "bash": "shell",
    "zsh": "shell",
    "go": "c",
    "rs": "c",
    "c": "c",
    "h": "c",
    "cc": "c",
    "cpp": "c",
    "hpp": "c",
    "java": "c",
    "kt": "c",
    "swift": "c",
    "cs": "c",
    "scala": "c",
    "dart": "c",
    "rb": "ruby",
    "toml": "conf",
    "ini": "conf",
    "cfg": "conf",
    "yml": "yaml",
    "yaml": "yaml",
    "sql": "sql",
    "lua": "lua",
    "php": "c",
}


def lang_of(rel: str) -> str:
    """The colour family the view tokenizes ``rel`` with ("" = plain)."""
    base = rel.rsplit("/", 1)[-1]
    if base in ("Dockerfile", "Makefile"):
        return "shell"
    ext = base.rsplit(".", 1)[-1].lower() if "." in base else ""
    return _LANG.get(ext, "")


def read(wt: str, rel: Any) -> Dict[str, Any]:
    """The file view's document for ``rel``: ``{path, text, lines, sha,
    size, lang, eol, binary, too_big}``. A binary or too-big file comes
    without ``text`` (the view says so and offers the editor)."""
    clean, full = resolve(wt, rel)
    size = os.path.getsize(full)
    doc: Dict[str, Any] = {
        "path": clean,
        "size": size,
        "lang": lang_of(clean),
        "text": None,
        "lines": 0,
        "sha": "",
        "eol": "\n",
        "binary": False,
        "too_big": False,
    }
    if size > MAX_READ:
        doc["too_big"] = True
        return doc
    with open(full, "rb") as fh:
        data = fh.read(MAX_READ + 1)
    if _is_binary(data[:_SNIFF]):
        doc["binary"] = True
        return doc
    text = data.decode("utf-8", "replace")
    doc["text"] = text
    doc["sha"] = text_sha(data)
    doc["eol"] = "\r\n" if "\r\n" in text[:_SNIFF] else "\n"
    n = text.count("\n")
    doc["lines"] = n + (0 if text.endswith("\n") or not text else 1)
    return doc


def _git(
    wt: str, args: List[str], timeout: float = 15.0
) -> subprocess.CompletedProcess:
    from backend import gitutil as _gitutil

    # The pinned git settings, as every git MindFlock runs (gitutil.SAFE_CONFIG).
    return subprocess.run(
        _gitutil.pin_argv(
            ["git", "-C", wt, "-c", "core.quotepath=off", "--no-pager", *args]
        ),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        timeout=timeout,
        env=_gitutil.safe_env(),
    )


def list_files(wt: str) -> Dict[str, Any]:
    """``{files: [rel…], more: bool}``: the worktree's tracked and untracked
    files (not ignored ones), sorted, at most :data:`MAX_FILES`."""
    if not wt or not os.path.isdir(wt):
        raise BadPath("the session has no workspace")
    cp = _git(wt, ["ls-files", "-z", "--cached", "--others", "--exclude-standard"])
    if cp.returncode != 0:
        raise BadPath(
            cp.stderr.decode("utf-8", "replace").strip() or "not a git workspace"
        )
    seen = set()
    files: List[str] = []
    for f in cp.stdout.decode("utf-8", "replace").split("\0"):
        if f and f not in seen:
            seen.add(f)
            files.append(f)
    files.sort()
    return {"files": files[:MAX_FILES], "more": len(files) > MAX_FILES}


def search(
    wt: str, q: Any, *, regex: bool = False, case: bool = False
) -> Dict[str, Any]:
    """Find ``q`` across the workspace's text files (tracked and untracked,
    not ignored): ``{hits: [{path, line, col, text}], files: [rel…],
    more, error}``. ``files`` are the paths whose NAME holds ``q``. Plain
    text unless ``regex``; any case unless ``case``."""
    if not wt or not os.path.isdir(wt):
        raise BadPath("the session has no workspace")
    q = q if isinstance(q, str) else ""
    if len(q.strip()) < MIN_QUERY:
        return {"hits": [], "files": [], "more": False, "error": ""}
    if regex:
        try:
            pat = re.compile(q, 0 if case else re.IGNORECASE)
        except re.error as err:
            return {
                "hits": [],
                "files": [],
                "more": False,
                "error": "not a pattern: %s" % err,
            }
    else:
        pat = re.compile(re.escape(q), 0 if case else re.IGNORECASE)

    def run(kind: str) -> subprocess.CompletedProcess:
        args = [
            "grep",
            "-n",
            "-I",
            "--no-color",
            "--untracked",
            "-z",
            "--full-name",
            kind,
        ]
        if not case:
            args.append("-i")
        return _git(wt, args + ["-e", q, "--"], timeout=20.0)

    try:
        # A pattern is read the way the view's own find reads it (\d, \w…)
        # where git was built with Perl patterns; else as an extended one.
        cp = run("-P" if regex else "-F")
        if regex and cp.returncode not in (0, 1):
            cp = run("-E")
    except subprocess.TimeoutExpired:
        return {
            "hits": [],
            "files": [],
            "more": False,
            "error": "the search took too long",
        }
    hits: List[dict] = []
    more = False
    # git grep -n -z: "<path>\0<line>\0<text>\n"
    for raw in cp.stdout.decode("utf-8", "replace").split("\n"):
        if not raw:
            continue
        bits = raw.split("\0", 2)
        if len(bits) != 3:
            continue
        path, line, text = bits
        try:
            ln = int(line)
        except ValueError:
            continue
        if path.split("/", 1)[0] == ".git":
            continue
        if len(hits) >= MAX_HITS:
            more = True
            break
        m = pat.search(text)
        col = m.start() + 1 if m else 1
        start = max(0, col - 1 - HIT_TEXT // 3) if len(text) > HIT_TEXT else 0
        hits.append(
            {
                "path": path,
                "line": ln,
                "col": col,
                "text": text[start : start + HIT_TEXT],
            }
        )
    error = ""
    if cp.returncode not in (0, 1):
        error = cp.stderr.decode("utf-8", "replace").strip()[:300]
    names: List[str] = []
    try:
        for f in list_files(wt)["files"]:
            if pat.search(f.rsplit("/", 1)[-1]):
                names.append(f)
                if len(names) >= 50:
                    break
    except BadPath:
        pass
    return {"hits": hits, "files": names, "more": more, "error": error}


def _split_keep(text: str) -> List[str]:
    """``text`` as lines WITH their endings (``keepends``)."""
    return text.splitlines(keepends=True)


def edit_lines(
    wt: str, rel: Any, start: Any, end: Any, new_text: Any, base_sha: Any
) -> Dict[str, Any]:
    """Replace lines ``start``..``end`` (1-based, inclusive) of ``rel`` with
    ``new_text`` → ``{path, sha, start, end, lines}``: the new sha, and the
    lines the edit now spans (``end`` < ``start`` when it removed them all).

    Refused (nothing written): a path :func:`resolve` refuses, a symlink at
    the leaf, a binary or too-big file, a range outside the file, an edit
    past :data:`MAX_EDIT_LINES`, and a ``base_sha`` that is not the file's
    sha right now (:class:`Stale`)."""
    clean, full = resolve(wt, rel)
    if os.path.islink(full):
        raise BadPath("a linked file is not edited here: open it in your editor")
    if not isinstance(new_text, str):
        raise ValueError("text is required")
    try:
        a = int(start)
        b = int(end)
    except (TypeError, ValueError):
        raise ValueError("start and end must be line numbers") from None
    if a < 1 or b < a - 1:
        raise ValueError("start and end must be line numbers")
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
    fd = os.open(full, flags)
    try:
        st = os.fstat(fd)
        if st.st_size > MAX_EDIT:
            raise TooBig("this file is too big to edit here: open it in your editor")
        with os.fdopen(fd, "rb", closefd=False) as fh:
            data = fh.read(MAX_EDIT + 1)
    finally:
        os.close(fd)
    if _is_binary(data[:_SNIFF]):
        raise BadPath("a binary file is not edited here")
    if not isinstance(base_sha, str) or base_sha != text_sha(data):
        raise Stale("the file changed since you opened it: reload it and edit again")
    text = data.decode("utf-8")
    lines = _split_keep(text)
    if a > len(lines) + 1 or b > len(lines):
        raise ValueError("those lines are not in the file")
    eol = "\r\n" if "\r\n" in text[:_SNIFF] else "\n"
    body = new_text.replace("\r\n", "\n").replace("\r", "\n")
    new_lines = body.split("\n") if body != "" else []
    if len(new_lines) > MAX_EDIT_LINES or (b - a + 1) > MAX_EDIT_LINES:
        raise TooBig("that is more than a small edit: open the file in your editor")
    # The last replaced line keeps whether it ended the file without a newline.
    last_had_eol = b < 1 or (b <= len(lines) and lines[b - 1].endswith(("\n", "\r")))
    out = [ln + eol for ln in new_lines]
    if out and not last_had_eol and b == len(lines):
        out[-1] = out[-1][: -len(eol)]
    result = "".join(lines[: a - 1] + out + lines[b:])
    raw = result.encode("utf-8")
    if len(raw) > MAX_EDIT:
        raise TooBig("this file is too big to edit here: open it in your editor")
    folder = os.path.dirname(full)
    fd2, tmp = tempfile.mkstemp(prefix=".mf-edit-", dir=folder)
    try:
        with os.fdopen(fd2, "wb") as fh:
            fh.write(raw)
        os.chmod(tmp, st.st_mode & 0o7777)
        # Last look before the swap: a write that landed while this one was
        # being made is not overwritten.
        with open(full, "rb") as fh:
            if text_sha(fh.read(MAX_EDIT + 1)) != base_sha:
                raise Stale(
                    "the file changed since you opened it: reload it and edit again"
                )
        os.replace(tmp, full)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
    return {
        "path": clean,
        "sha": text_sha(raw),
        "start": a,
        "end": a + len(new_lines) - 1,
        "lines": len(_split_keep(result)),
    }
