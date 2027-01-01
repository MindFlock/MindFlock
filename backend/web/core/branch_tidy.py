"""Merged branches of agents' sessions that are gone: pinned, then removed.

Measured on 2026-12-29: the project's own clones held 222 + 21 local
branches, almost all of workers closed long before whose work had merged.
Folders went (``finished_tidy``), branches stayed for ever.

**Which branch goes** (:func:`tidy_repo`): a LOCAL branch, only when ALL hold
— any doubt keeps it:

* MindFlock cut it: its own creation record (``worktrees_created.jsonl``,
  ``existing_branch`` false) names it in this repository. A branch the
  person brought, or one no record names, never goes;
* an agent started its session: a Recently closed entry (``spawned``) or a
  lead's finished-worker list names it. A session the person started keeps
  its branch;
* its session is gone: no session of any server works on it, no Recently
  closed entry whose folder is still there names it (a tidied one may go:
  its Reopen rebuilds the branch from ``refs/mindflock/tidied/<id>``), no
  worktree has it checked out;
* every commit on it is reachable from the base branch or a remote
  (``git rev-list <branch> --not <bases> --remotes`` is empty); no base
  found keeps it;
* no stash was made on it.

**How**: first ``refs/mindflock/merged/<yyyymmdd>/<branch>`` pins its commit
(hidden: not in the branch list, never pushed), then ``git update-ref -d
refs/heads/<branch> <sha>`` — only if it still points where it was checked
(a second server, or a person who moved it meanwhile, wins). A pin goes
after :data:`PIN_DAYS` (a date in the future — a clock that jumped — keeps
it), and only when a LOCAL branch or tag holds its commit or a remote
answers right then that it does: a stale ``origin/<branch>`` (deleted on
the server, not yet pruned here) is no copy, and offline keeps the pin.
Plain git, never ``--force``.

It runs only with ``cleanup.mode = auto`` (the default removes nothing
without a press); a repository that isn't there (a drive
not mounted) is skipped. Never raises.
"""

from __future__ import annotations

import os
import re
import subprocess
import time
from typing import Dict, Iterable, List, Optional, Set, Tuple
from backend import gitutil as _gitutil

PIN_PREFIX = "refs/mindflock/merged/"
#: A removed branch's pin is kept this many days.
PIN_DAYS = 30
#: Branches removed per repository per pass at most.
MAX_PER_PASS = 50
GIT_TIMEOUT = 30

#: Why a branch a session uses stays: an open session's, a closed one's.
K_LIVE = "a session still works on it"
K_CLOSED_THERE = "its closed session's folder is still there, and a Reopen uses it"
K_CLOSED_REOPEN = "its closed session can still be reopened, and that needs it"


def _git(repo: str, *args: str, timeout: float = GIT_TIMEOUT) -> Optional[str]:
    try:
        r = subprocess.run(
            _gitutil.pin_argv(["git", "-C", repo, *args]),
            capture_output=True,
            text=True,
            timeout=timeout,
            check=False,
            env=_gitutil.safe_env(
                {**os.environ, "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"}
            ),
        )
    except (OSError, subprocess.SubprocessError):
        return None
    return r.stdout if r.returncode == 0 else None


def _drop_ref(repo: str, ref: str, sha: str, why: str) -> bool:
    """Delete ``ref`` only while it still names ``sha``: a branch through
    the one door that moves branches (``holding.move_branch``: its tip kept
    first unless a local branch or tag holds it), any other ref through
    core.removals."""
    from backend.web.core import holding

    if ref.startswith("refs/heads/"):
        return holding.move_branch(
            repo,
            ref[len("refs/heads/") :],
            "",
            why,
            how="delete",
            expect=sha,
            label="tidy",
            timeout=GIT_TIMEOUT,
        )[0]
    # Every other ref MindFlock owns goes through the one door too (judge
    # 15, X1): kept first unless a branch, tag or pin holds its commit.
    return holding.move_ref(repo, ref, "", why, expect=sha, label="tidy")[0]


def _new_pin(repo: str, ref: str, sha: str) -> str:
    """Pin ``sha`` at ``ref`` (or ``ref-2`` …) create-only → the ref, "" when
    none could be written: an earlier pin of the same name and day is never
    overwritten (judge 15, X1)."""
    for n in range(1, 50):
        name = ref if n == 1 else "%s-%d" % (ref, n)
        have = (_git(repo, "rev-parse", "-q", "--verify", name) or "").strip()
        if have == sha:
            return name
        if not have and _git(repo, "update-ref", name, sha, "") is not None:
            return name
    return ""


def _norm(p: str) -> str:
    try:
        return os.path.realpath(os.path.abspath(os.path.expanduser(p)))
    except (OSError, ValueError):
        return p


def _checked_out(repo: str) -> Optional[Set[str]]:
    out = _git(repo, "worktree", "list", "--porcelain")
    if out is None:
        return None
    return {
        line[len("branch refs/heads/") :]
        for line in out.splitlines()
        if line.startswith("branch refs/heads/")
    }


def _stashed(repo: str) -> Optional[Set[str]]:
    out = _git(repo, "stash", "list", "--format=%gs")
    if out is None:
        return None
    names = set()
    for line in out.splitlines():
        # "WIP on <branch>: ..." / "On <branch>: ..."
        head = line.split(":", 1)[0]
        for lead in ("WIP on ", "On "):
            if head.startswith(lead):
                names.add(head[len(lead) :].strip())
    return names


def _sha(repo: str, ref: str) -> str:
    out = _git(repo, "rev-parse", "--verify", "-q", ref + "^{commit}")
    return (out or "").strip()


def _unmerged(repo: str, sha: str, bases: List[str]) -> Optional[int]:
    out = _git(repo, "rev-list", "--count", sha, "--not", *bases, "--remotes")
    try:
        return int((out or "").strip()) if out is not None else None
    except ValueError:
        return None


def _bases(repo: str, hint: str = "") -> List[str]:
    try:
        from backend.web.core import worktree_gc as gc

        return gc.base_refs(repo, hint)
    except Exception:  # noqa: BLE001
        return []


def _stamp(now: float) -> str:
    return time.strftime("%Y%m%d", time.gmtime(now))


#: How long one remote may take to answer which branches it holds.
REMOTE_TIMEOUT = 20


def _remote_tips(repo: str) -> List[str]:
    """The commits every remote of ``repo`` says, right now, its branches and
    tags point at (``git ls-remote``, never a prompt). A remote that doesn't
    answer adds nothing: offline, nothing reads as held there."""
    names = (_git(repo, "remote") or "").split()
    env = {
        **os.environ,
        "GIT_TERMINAL_PROMPT": "0",
        "GIT_ASKPASS": "",
        "SSH_ASKPASS": "",
        "LC_ALL": "C",
    }
    env.setdefault("GIT_SSH_COMMAND", "ssh -o BatchMode=yes")
    tips: List[str] = []
    for name in names:
        try:
            r = subprocess.run(
                ["git", "-C", repo, "ls-remote", "--heads", "--tags", name],
                capture_output=True,
                text=True,
                timeout=REMOTE_TIMEOUT,
                check=False,
                env=_gitutil.safe_env(env),
                stdin=subprocess.DEVNULL,
            )
        except (OSError, subprocess.SubprocessError):
            continue
        if r.returncode != 0:
            continue
        for line in r.stdout.splitlines():
            tip = line.split("\t", 1)[0].strip()
            if re.fullmatch(r"[0-9a-f]{40}|[0-9a-f]{64}", tip) and tip not in tips:
                tips.append(tip)
    return tips


def _held_elsewhere(repo: str, sha: str, tips: Optional[List[str]] = None) -> bool:
    """Whether ``sha`` has a copy beside its pin right now: a LOCAL branch or
    a tag holds it, or a remote just answered (``tips``: its branch and tag
    commits now, :func:`_remote_tips`) with a commit that contains it. A
    remote-tracking ref (``origin/<branch>``) is no copy: the branch may be
    gone on the server, and the person's next ``fetch --prune`` drops it."""
    out = _git(
        repo,
        "for-each-ref",
        "--contains",
        sha,
        "--format=%(refname)",
        "refs/heads",
        "refs/tags",
    )
    if out and out.strip():
        return True
    for tip in tips or ():
        if tip == sha:
            return True
        # Only a tip this repository has can be asked; one it lacks is no proof.
        if _git(repo, "cat-file", "-e", tip + "^{commit}") is None:
            continue
        if _git(repo, "merge-base", "--is-ancestor", sha, tip) is not None:
            return True
    return False


def expire_pins(
    repo: str,
    now: Optional[float] = None,
    dry_run: bool = False,
    kept: Optional[List[Tuple[str, str]]] = None,
) -> List[str]:
    """Drop the pins older than :data:`PIN_DAYS` whose commit a local branch
    or a tag holds at this moment, or that a remote answers now that it
    holds (:func:`_held_elsewhere`) → the refs dropped. A pin that is the
    only copy stays — offline too — appended to ``kept`` with why."""
    now = time.time() if now is None else now
    out = _git(repo, "for-each-ref", "--format=%(refname) %(objectname)", PIN_PREFIX)
    gone: List[str] = []
    tips: Optional[List[str]] = None  # asked once, only when a pin is due
    for line in (out or "").splitlines():
        ref, _, sha = line.partition(" ")
        day = ref[len(PIN_PREFIX) :].split("/", 1)[0]
        try:
            at = time.mktime(time.strptime(day, "%Y%m%d"))
        except ValueError:
            continue
        if at > now + 86400:  # in the future: a clock that jumped
            continue
        if now - at < PIN_DAYS * 86400:
            continue
        if not _held_elsewhere(repo, sha):
            if tips is None:
                tips = _remote_tips(repo)
            if not _held_elsewhere(repo, sha, tips):
                if kept is not None:
                    kept.append(
                        (
                            ref,
                            "its commits are on no branch or tag here, and no "
                            "remote answered that it has them",
                        )
                    )
                continue
        if dry_run or _drop_ref(
            repo, ref, sha, "an expired pin whose commits are kept elsewhere"
        ):
            gone.append(ref)
    return gone


def tidy_repo(
    repo: str,
    candidates: Dict[str, dict],
    *,
    live: Iterable[str] = (),
    now: Optional[float] = None,
    dry_run: bool = False,
) -> Dict[str, list]:
    """Remove the branches of ``candidates`` (``{branch: {"base", "why"}}``:
    MindFlock cut them for an agent's session) that the rules allow →
    ``{"removed": [(branch, sha)], "kept": [(branch, why)], "unpinned":
    [ref]}``. ``live``: branch names a session still uses (a dict: with
    why it stays, an open session's or a closed one's)."""
    out: Dict[str, list] = {"removed": [], "kept": [], "unpinned": [], "pins_kept": []}
    try:
        if not repo or not os.path.isdir(repo) or os.path.islink(repo):
            return out
        now = time.time() if now is None else now
        out["unpinned"] = expire_pins(repo, now, dry_run, out["pins_kept"])
        if not candidates:
            return out
        checked = _checked_out(repo)
        stashed = _stashed(repo)
        if checked is None or stashed is None:
            out["kept"] = [(b, "git couldn't be asked") for b in candidates]
            return out
        live = dict(live) if isinstance(live, dict) else {b: K_LIVE for b in live}
        for branch, info in sorted(candidates.items()):
            if len(out["removed"]) >= MAX_PER_PASS:
                break
            why = _keep_reason(repo, branch, info, live, checked, stashed)
            if isinstance(why, str):
                if why:
                    out["kept"].append((branch, why))
                continue
            sha = why[1]
            # An all-zero or odd value would make git's guarded delete and
            # the pin unchecked ("must not exist" / "no old value").
            if not re.fullmatch(
                r"[0-9a-f]{40}|[0-9a-f]{64}", sha or ""
            ) or not sha.strip("0"):
                out["kept"].append((branch, "its commit couldn't be read"))
                continue
            if dry_run:
                out["removed"].append((branch, sha))
                continue
            pin = _new_pin(repo, "%s%s/%s" % (PIN_PREFIX, _stamp(now), branch), sha)
            if not pin:
                out["kept"].append((branch, "its pin couldn't be written"))
                continue
            why = "a merged branch, its commit pinned first"
            if not _drop_ref(repo, "refs/heads/" + branch, sha, why):
                out["kept"].append((branch, "it moved meanwhile"))
                continue
            out["removed"].append((branch, sha))
    except Exception:  # noqa: BLE001
        pass
    return out


def _keep_reason(repo, branch, info, live, checked, stashed):
    """ "" (not a branch here), a reason to keep, or ``("go", sha)``."""
    sha = _sha(repo, "refs/heads/" + branch)
    if not sha:
        return ""
    if branch in live:
        why = live.get(branch) if isinstance(live, dict) else ""
        return why or K_LIVE
    if branch in checked:
        return "a folder has it checked out"
    if branch in stashed:
        return "a stash was made on it"
    bases = _bases(repo, str(info.get("base") or ""))
    if "refs/heads/" + branch in bases:
        return "it is a base branch"
    if not bases:
        return "no base branch to compare it with"
    n = _unmerged(repo, sha, bases)
    if n is None:
        return "git couldn't say whether it is merged"
    if n:
        return "%d commit(s) are on no base branch or remote" % n
    return ("go", sha)


# --------------------------------------------------------------------------- #
# Who made which branch, and who still uses it
# --------------------------------------------------------------------------- #
def gather(srv=None) -> Tuple[Dict[str, Dict[str, dict]], Dict[str, str]]:
    """``({repo: {branch: info}}, {live branch: why it stays})`` from
    MindFlock's own records: the creation records (MindFlock cut it),
    Recently closed and the leads' finished-worker lists (an agent's
    session), the sessions of every server and the closed entries whose
    folder is still there or that a Reopen still needs (live)."""
    from backend.session.git import created
    from backend.web.core import worktree_gc_driver as wgd

    cut: Dict[Tuple[str, str], dict] = {}
    for rec in created.load_records().values():
        if rec.get("existing_branch") or not rec.get("branch") or not rec.get("repo"):
            continue
        cut[(_norm(str(rec["repo"])), str(rec["branch"]))] = {
            "base": str(rec.get("base") or ""),
            "title": str(rec.get("title") or ""),
        }
    agents: Set[str] = set()
    live: Dict[str, str] = {}
    for e in wgd._closed_entries(srv):
        data = e.get("data") if isinstance(e.get("data"), dict) else {}
        wt = data.get("worktree") if isinstance(data.get("worktree"), dict) else {}
        branch = str(wt.get("branch_name") or "")
        if not branch:
            continue
        if data.get("spawned") and not data.get("in_place"):
            agents.add(branch)
        folder = str(e.get("folder") or wt.get("worktree_path") or "")
        mark = e.get("tidied") if isinstance(e.get("tidied"), dict) else {}
        # Tidied: its folder is gone and its Reopen rebuilds the branch from
        # the pinned refs/mindflock/tidied/<id> (core.finished_tidy).
        tidied = bool(mark.get("ref")) and mark.get("state") == "gone"
        if not e.get("wiped") and not tidied and folder and os.path.isdir(folder):
            live.setdefault(branch, K_CLOSED_THERE)
        elif not e.get("wiped") and not tidied:
            # A closed session whose folder went some other way: its Reopen
            # would need the branch.
            live.setdefault(branch, K_CLOSED_REOPEN)
    try:
        from backend.web.core import finished_children as fc

        for rows in fc._load().values():
            for r in rows or ():
                if isinstance(r, dict) and r.get("branch"):
                    agents.add(str(r["branch"]))
    except Exception:  # noqa: BLE001
        pass
    for d in wgd._disk_instances():
        wt = d.get("worktree") if isinstance(d.get("worktree"), dict) else {}
        b = str(wt.get("branch_name") or d.get("branch") or "")
        if b:
            live[b] = K_LIVE
    engine = getattr(srv, "ENGINE", None) if srv is not None else None
    for inst in list(getattr(engine, "instances", {}).values()):
        try:
            b = inst.GetGitWorktree().GetBranchName() or ""
        except Exception:  # noqa: BLE001
            b = getattr(inst, "Branch", "") or ""
        if b:
            live[b] = K_LIVE
    by_repo: Dict[str, Dict[str, dict]] = {}
    for (repo, branch), info in cut.items():
        if branch in agents:
            by_repo.setdefault(repo, {})[branch] = info
    return by_repo, live


def pass_once(srv=None, now: Optional[float] = None) -> Dict[str, list]:
    """One pass over every repository MindFlock cut agents' branches in →
    ``{"removed": [(repo, branch, sha)], "kept": [...]}``. Never raises."""
    out: Dict[str, list] = {"removed": [], "kept": []}
    try:
        from backend.web.core import made_by_us

        if made_by_us._not_by_itself():
            return out
        by_repo, live = gather(srv)
        for repo, cands in by_repo.items():
            got = tidy_repo(repo, cands, live=live, now=now)
            out["removed"] += [(repo, b, s) for b, s in got["removed"]]
            out["kept"] += [(repo, b, w) for b, w in got["kept"]]
            pins = [(repo, r, w) for r, w in got["pins_kept"]]
            out["kept"] += pins
            PINS_KEPT[repo] = [{"repo": repo, "ref": r, "why": w} for _, r, w in pins]
    except Exception:  # noqa: BLE001
        pass
    return out


#: Per repository: the expired pins kept because they are the only copy of
#: an agent's commits (Tidy up lists them; the next pass refreshes it).
PINS_KEPT: Dict[str, List[dict]] = {}


def pins_kept() -> List[dict]:
    return [row for rows in PINS_KEPT.values() for row in rows]
