"""The first run's "Which project?" step (SPEC §10.1, step 2).

Two things the folder suggestions (:mod:`backend.web.core.repo_picker`) do
not say on their own:

* **activity** — each repo's checked-out branch, when it last changed and
  whether its ``origin`` is on GitHub, so the step can list them most
  recently changed first ("main · changed 2 h ago") and step 3 can turn on
  "GitHub issues and PRs" for a GitHub project. Read from the files under
  ``.git`` (``HEAD``, ``index``, ``logs/HEAD``, ``config``): no subprocess,
  so a list of twelve costs twelve stats, not twelve git runs;
* **clone** — *Clone from a URL…*: ``git clone`` into a folder of the
  person's choosing, never prompting (a URL that needs a password fails with
  git's own words instead of hanging the request).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from typing import Optional

from backend.web.core import proc as _proc

# How long a clone may take before it is given up (a big repo on a slow line).
CLONE_TIMEOUT_S = 600

# The URL forms git clones from the network or this disk. Anything else (a
# bare word, an option) is refused before git sees it.
_URL_RE = re.compile(r"^(?:https?://|ssh://|git://|file://|[\w.-]+@[\w.-]+:)\S+$")


class CloneError(Exception):
    """A clone that could not happen; ``status`` is the HTTP answer."""

    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


# --------------------------------------------------------------------------- #
# activity
# --------------------------------------------------------------------------- #
def git_dir(path: str) -> str:
    """The repo's git directory: ``<path>/.git``, or the one a worktree's
    ``.git`` file points at. ``""`` when there is none."""
    dot = os.path.join(path, ".git")
    if os.path.isdir(dot):
        return dot
    if os.path.isfile(dot):
        try:
            with open(dot, encoding="utf-8", errors="replace") as fh:
                line = fh.readline().strip()
        except OSError:
            return ""
        if line.startswith("gitdir:"):
            target = line[len("gitdir:") :].strip()
            full = os.path.normpath(os.path.join(path, target))
            return full if os.path.isdir(full) else ""
    return ""


def _common_dir(gdir: str) -> str:
    """Where a worktree's shared files (``config``) live: its ``commondir``."""
    try:
        with open(os.path.join(gdir, "commondir"), encoding="utf-8") as fh:
            rel = fh.readline().strip()
        full = os.path.normpath(os.path.join(gdir, rel))
        return full if os.path.isdir(full) else gdir
    except OSError:
        return gdir


def head_branch(gdir: str) -> str:
    """The checked-out branch (``main``), the short commit when detached, or
    ``""``."""
    if not gdir:
        return ""
    try:
        with open(os.path.join(gdir, "HEAD"), encoding="utf-8", errors="replace") as fh:
            head = fh.readline().strip()
    except OSError:
        return ""
    if head.startswith("ref:"):
        ref = head[4:].strip()
        return ref[len("refs/heads/") :] if ref.startswith("refs/heads/") else ref
    return head[:7] if re.fullmatch(r"[0-9a-f]{7,64}", head) else ""


def changed_at(path: str, gdir: str) -> float:
    """When the repo last changed, as epoch seconds: the newest of its index
    (staging, checkout, commit), its HEAD log (commits, switches, pulls) and
    HEAD; the folder's own time when it has none of them. 0 when unreadable."""
    times = []
    for name in ("index", os.path.join("logs", "HEAD"), "HEAD"):
        if not gdir:
            break
        try:
            times.append(os.path.getmtime(os.path.join(gdir, name)))
        except OSError:
            continue
    if not times:
        try:
            times.append(os.path.getmtime(path))
        except OSError:
            return 0.0
    return max(times)


def origin_url(gdir: str) -> str:
    """``remote.origin.url`` from the repo's config file, or ``""``."""
    if not gdir:
        return ""
    try:
        with open(
            os.path.join(_common_dir(gdir), "config"),
            encoding="utf-8",
            errors="replace",
        ) as fh:
            lines = fh.read().splitlines()
    except OSError:
        return ""
    in_origin = False
    for raw in lines:
        line = raw.strip()
        if line.startswith("["):
            in_origin = bool(re.fullmatch(r'\[remote\s+"origin"\]', line))
            continue
        if in_origin:
            m = re.fullmatch(r"url\s*=\s*(.+)", line)
            if m:
                return m.group(1).strip()
    return ""


def is_github(url: str) -> bool:
    """Whether a remote URL is on github.com (https, ssh or scp form)."""
    return bool(re.search(r"(^|[@/.])github\.com[:/]", url or ""))


def with_activity(suggestions: list) -> list:
    """The suggestions (``repo_picker.suggest_repos`` entries), each with
    ``branch``, ``changed_at`` and ``github``, the git repos most recently
    changed first and any plain folder after them. Never raises for one bad
    folder: it just sorts last."""
    out = []
    for item in suggestions or ():
        if not isinstance(item, dict) or not item.get("path"):
            continue
        entry = dict(item)
        path = str(entry["path"])
        gdir = git_dir(path) if entry.get("is_git") else ""
        entry["branch"] = head_branch(gdir)
        entry["changed_at"] = changed_at(path, gdir)
        entry["github"] = is_github(origin_url(gdir))
        out.append(entry)
    out.sort(key=lambda e: (not e.get("is_git"), -float(e.get("changed_at") or 0)))
    return out


# --------------------------------------------------------------------------- #
# clone
# --------------------------------------------------------------------------- #
def repo_name(url: str) -> str:
    """The folder a clone of ``url`` gets: its last path part without
    ``.git`` (``git@github.com:acme/api.git`` → ``api``); ``""`` when the URL
    names none."""
    text = (url or "").strip().rstrip("/")
    if text.endswith(".git"):
        text = text[: -len(".git")]
    last = re.split(r"[/:]", text)[-1] if text else ""
    name = re.sub(r"[^A-Za-z0-9._-]", "-", last).strip(".-")
    return name


def valid_url(url: str) -> bool:
    text = (url or "").strip()
    return bool(text) and not text.startswith("-") and bool(_URL_RE.match(text))


def clone(url: str, dest: str, *, timeout: float = CLONE_TIMEOUT_S) -> dict:
    """``git clone url dest`` → ``{path, name, branch, is_git, github,
    changed_at, source}`` (a suggestion entry, so the step lists it at once).

    ``dest`` may be ``~``-relative; its parent is made when missing. Refuses
    (:class:`CloneError`) a URL git would not take, a folder already there
    with something in it, and a missing git. Never prompts: a URL that needs
    a password fails with git's words. A failed clone leaves no folder
    behind that it made."""
    url = (url or "").strip()
    if not valid_url(url):
        return _raise("That doesn't look like a git URL (https://…, git@…:…, ssh://…).")
    target = (dest or "").strip()
    if not target:
        return _raise("Say where to put it.")
    full = os.path.abspath(os.path.expanduser(target))
    if os.path.exists(full) and (not os.path.isdir(full) or os.listdir(full)):
        raise CloneError("There's already a folder at %s." % full, status=409)
    if not shutil.which("git"):
        return _raise("Git isn't installed, so nothing can be cloned.")
    existed = os.path.isdir(full)
    try:
        os.makedirs(os.path.dirname(full), exist_ok=True)
    except OSError as err:
        return _raise(
            "Couldn't make %s: %s" % (os.path.dirname(full), err.strerror or err)
        )
    env = dict(os.environ)
    env["GIT_TERMINAL_PROMPT"] = "0"
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    r = _proc.run_capped(
        ["git", "clone", "--", url, full],
        capture_output=True,
        text=True,
        timeout=timeout,
        env=env,
        stdin=subprocess.DEVNULL,
    )
    if r.returncode != 0:
        if not existed and os.path.lexists(full):
            # git removes what a failed clone made: what is there is not
            # proven ours (judge 10), so it is moved, never deleted.
            from backend.web.core import removals

            removals.remove(
                full, "what was at a clone's path when it failed", kind="clone_failed"
            )
        return _raise(_git_words(r.stderr or r.stdout))
    gdir = git_dir(full)
    return {
        "path": full,
        "name": os.path.basename(full),
        "is_git": True,
        "source": "clone",
        "branch": head_branch(gdir),
        "changed_at": changed_at(full, gdir),
        "github": is_github(url),
    }


def _git_words(text: Optional[str]) -> str:
    """git's own reason, its last ``fatal:`` line first."""
    lines = [ln.strip() for ln in (text or "").splitlines() if ln.strip()]
    fatal = [ln for ln in lines if ln.lower().startswith(("fatal:", "error:"))]
    pick = (fatal or lines or ["git clone failed"])[-1]
    pick = re.sub(r"^(fatal|error):\s*", "", pick, flags=re.I)
    return "The clone didn't work: " + pick[:300]


def _raise(message: str):
    raise CloneError(message)
