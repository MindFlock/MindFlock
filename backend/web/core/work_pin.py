"""Is everything in this folder kept elsewhere? — and, when it isn't, keep it
elsewhere exactly before the folder may go.

Why: on a computer that ran v1 for a day, 15 folders of sessions closed and
merged 15 days before stayed only because a built file read as modified;
others for a few untracked or staged files. A folder must not be the only
place work is kept, and keeping it for ever is not keeping it safe.

**The pin** (:func:`snapshot`): two commits under one hidden ref, on top of
the folder's HEAD —

* the INDEX as its own commit (what is staged, exactly: a file staged and
  then edited again keeps both versions);
* the WORKING TREE on top of it: tracked changes, deletions and every file
  git doesn't track and doesn't ignore.

Both are verified by reading them back before anything is removed: every
index entry (mode, object, path) is in the index commit, every changed or
new file's bytes (hashed with no filters) and mode, every deletion, and no
file on disk that the pin lacks. Anything that can't be kept exactly makes
the folder stay, with the reason (:func:`refusal`):

* a merge, rebase, cherry-pick, revert or bisect under way;
* a conflict nobody resolved; a file marked "add later" (``git add -N``);
* a submodule (its own changes and commits live in its own repository);
* a file git would change when it keeps it (a clean filter, line endings).

Edits git was told not to look at and commits only a detached HEAD's reflog
names are refused before this (``finished_tidy.unseen_work``).

**The way back** (:func:`lay_back`): after ``git worktree add`` at HEAD, the
index is read from the index commit and the changed files are written from
the working-tree commit byte for byte (never through a filter), deletions
done, modes set; then the same verification runs on the rebuilt folder.
"""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
from typing import Dict, List, Optional, Sequence, Tuple

from backend.web.core import removals
from backend.web.core import worktree_gc as gc

K_BUSY = "a merge, rebase, bisect, cherry-pick or revert is under way in it"
K_UNMERGED = "it has a conflict nobody resolved"
K_INTENT = "it has files marked to add later (git add -N)"
K_SUBMODULE = "it has a submodule, whose own changes MindFlock can't keep"
K_FILTERED = "git would change some of its files' bytes when keeping them"
K_PIN = "git couldn't keep its uncommitted work exactly"
K_UNSURE = "git couldn't say what it holds"

#: At most this many files are checked one by one against what git would
#: check out (a filter or a line-ending rule covers them); more can't be
#: proved in time, so the folder is taken as not proved.
FAITHFUL_MAX = 300

#: Files in a worktree's git dir that mean an operation is half done.
_BUSY = (
    "MERGE_HEAD",
    "CHERRY_PICK_HEAD",
    "REVERT_HEAD",
    "BISECT_LOG",
    "rebase-merge",
    "rebase-apply",
    "sequencer",
)
_WHO = {
    "GIT_AUTHOR_NAME": "MindFlock",
    "GIT_AUTHOR_EMAIL": "mindflock@localhost",
    "GIT_COMMITTER_NAME": "MindFlock",
    "GIT_COMMITTER_EMAIL": "mindflock@localhost",
}


def _git(path: str, *args: str, env=None, text=True, input=None):
    return gc._git(path, *args, env=env, text=text, input=input)


def _out(path: str, *args: str, env=None) -> Optional[str]:
    cp = _git(path, *args, env=env)
    return (cp.stdout or "").strip() if cp.returncode == 0 else None


def _z(path: str, *args: str, env=None) -> Optional[List[str]]:
    cp = _git(path, *args, env=env)
    if cp.returncode != 0:
        return None
    return [x for x in (cp.stdout or "").split("\0") if x]


def git_dir(path: str) -> str:
    return _out(path, "rev-parse", "--absolute-git-dir") or ""


def refusal(path: str) -> str:
    """Why ``path``'s uncommitted work can't be pinned exactly ("" when it
    can be tried). Read-only."""
    gd = git_dir(path)
    if not gd:
        return K_UNSURE
    for name in _BUSY:
        if os.path.lexists(os.path.join(gd, name)):
            return K_BUSY
    if os.path.lexists(os.path.join(path, ".gitmodules")):
        return K_SUBMODULE
    staged = _z(path, "ls-files", "-s", "-z")
    if staged is None:
        return K_UNSURE
    for e in staged:
        meta = e.split("\t", 1)[0].split()
        if meta and meta[0] == "160000":
            return K_SUBMODULE
        if len(meta) >= 3 and meta[2] != "0":
            return K_UNMERGED
    st = _z(path, "status", "--porcelain=v2", "-z", "--untracked-files=no")
    if st is None:
        return K_UNSURE
    for e in st:
        if e.startswith("u "):
            return K_UNMERGED
        if e.startswith("1 ") and e[2:4] == ".A":
            return K_INTENT
    return ""


def _drivers(path: str) -> Optional[set]:
    """The names of the filters this repository configures (a ``clean``,
    ``smudge`` or ``process`` command) → None when git can't say."""
    cp = _git(
        path, "config", "-z", "--get-regexp", r"^filter\..*\.(clean|smudge|process)$"
    )
    if cp.returncode not in (0, 1):
        return None
    out = set()
    for rec in (cp.stdout or "").split("\0"):
        key = rec.split("\n", 1)[0]
        if key.startswith("filter.") and key.count(".") >= 2:
            out.add(key[len("filter.") : key.rindex(".")])
    return out


def unfaithful(
    path: str, rev: str = "HEAD", *, stop_at_filter: bool = False
) -> Optional[dict]:
    """What git's "clean" can't prove of ``path`` → ``{"filtered": tracked
    files a configured clean/smudge filter covers, "differ": tracked files
    whose bytes on disk are not what git would check out from ``rev``}``,
    or None when git can't say (or more than :data:`FAITHFUL_MAX` would
    have to be read). ``git status`` hashes a file THROUGH its filter and
    its line-ending rules, so bytes a filter drops (a notebook's outputs)
    read as clean while they exist only on this disk. Only files a filter,
    a ``text``/``eol``/``ident``/``working-tree-encoding`` rule or
    ``core.autocrlf`` covers can differ that way; each is compared byte for
    byte with ``git cat-file --filters``. ``stop_at_filter``: return as
    soon as a filter is found (a caller for whom that alone is enough).
    Read-only."""
    files = _z(path, "ls-files", "-z")
    drivers = _drivers(path)
    if files is None or drivers is None:
        return None
    out: dict = {"filtered": [], "differ": []}
    if not files:
        return out
    acrlf = (_out(path, "config", "--get", "core.autocrlf") or "").lower()
    names = ("filter", "text", "eol", "ident", "working-tree-encoding", "crlf")
    chk = _git(
        path,
        "check-attr",
        "-z",
        "--stdin",
        *names,
        text=False,
        input=("\0".join(files) + "\0").encode("utf-8", "surrogateescape"),
    )
    if chk.returncode != 0:
        return None
    parts = [x.decode("utf-8", "surrogateescape") for x in chk.stdout.split(b"\0")]
    attrs: Dict[str, Dict[str, str]] = {}
    for rel, name, value in zip(parts[0::3], parts[1::3], parts[2::3]):
        attrs.setdefault(rel, {})[name] = value
    cands = []
    for rel in files:
        a = attrs.get(rel, {})
        if a.get("filter", "unspecified") in drivers:
            out["filtered"].append(rel)
            cands.append(rel)
            continue
        ruled = any(
            a.get(n, "unspecified") not in ("unspecified", "unset") for n in names[1:]
        )
        if ruled or (acrlf in ("true", "input") and a.get("text") != "unset"):
            cands.append(rel)
    if stop_at_filter and out["filtered"]:
        return out
    if not cands:
        return out
    if len(cands) > FAITHFUL_MAX:
        return None
    base = _ls_tree(path, rev + "^{tree}")
    idx = _index_entries(path)
    if base is None or idx is None:
        return None
    for rel in cands:
        full = os.path.join(path, rel)
        if rel not in base or os.path.islink(full) or not os.path.isfile(full):
            continue  # new, gone or a link: a change git itself reports
        if (idx.get(rel) or ("", ""))[1] != base[rel][1]:
            continue  # staged: a change git itself reports
        cp = _git(path, "cat-file", "--filters", "%s:%s" % (rev, rel), text=False)
        if cp.returncode != 0:
            return None
        try:
            with open(full, "rb") as fh:
                disk = fh.read()
        except OSError:
            return None
        if disk != cp.stdout:
            out["differ"].append(rel)
    return out


def _index_file(path: str) -> str:
    return os.path.join(git_dir(path), "index")


def _trees(path: str, scratch: str) -> Tuple[str, str]:
    """``(index tree, working-tree tree)`` of ``path``, from copies of its
    index (the real one is never written) → ("", "") on failure."""
    real = _index_file(path)
    i1, i2 = os.path.join(scratch, "index"), os.path.join(scratch, "work")
    for dst in (i1, i2):
        if os.path.exists(real):
            shutil.copy2(real, dst)
    index_tree = _out(path, "write-tree", env={"GIT_INDEX_FILE": i1})
    if not index_tree:
        return "", ""
    add = _git(path, "add", "-A", "--", ".", env={"GIT_INDEX_FILE": i2})
    if add.returncode != 0:
        return "", ""
    work_tree = _out(path, "write-tree", env={"GIT_INDEX_FILE": i2})
    return index_tree, work_tree or ""


def _ls_tree(path: str, tree: str) -> Optional[Dict[str, Tuple[str, str]]]:
    rows = _z(path, "ls-tree", "-r", "-z", "--full-tree", tree)
    if rows is None:
        return None
    out = {}
    for r in rows:
        meta, _, name = r.partition("\t")
        parts = meta.split()
        if len(parts) == 3:
            out[name] = (parts[0], parts[2])
    return out


def _index_entries(path: str) -> Optional[Dict[str, Tuple[str, str]]]:
    rows = _z(path, "ls-files", "-s", "-z")
    if rows is None:
        return None
    out = {}
    for r in rows:
        meta, _, name = r.partition("\t")
        parts = meta.split()
        if len(parts) == 3:
            out[name] = (parts[0], parts[1])
    return out


def _filemode(path: str) -> bool:
    return (_out(path, "config", "--bool", "core.filemode") or "true") == "true"


def _disk(path: str, rel: str, filemode: bool) -> Optional[Tuple[str, str]]:
    """``(mode, object id)`` of the file at ``rel`` as git would store it
    with NO filter → None when it isn't a plain file or link (or unreadable)."""
    full = os.path.join(path, rel)
    try:
        st = os.lstat(full)
    except OSError:
        return None
    if stat.S_ISLNK(st.st_mode):
        mode, data = "120000", os.fsencode(os.readlink(full))
    elif stat.S_ISREG(st.st_mode):
        mode = "100755" if (filemode and st.st_mode & 0o111) else "100644"
        try:
            with open(full, "rb") as fh:
                data = fh.read()
        except OSError:
            return None
    else:
        return None
    cp = _git(path, "hash-object", "--no-filters", "--stdin", text=False, input=data)
    if cp.returncode != 0:
        return None
    return mode, cp.stdout.decode().strip()


def _safe_parents(path: str, rel: str) -> bool:
    """No folder on the way to ``rel`` is a link (never write through one)."""
    cur = path
    for part in rel.split("/")[:-1]:
        cur = os.path.join(cur, part)
        if os.path.islink(cur) or (os.path.lexists(cur) and not os.path.isdir(cur)):
            return False
    return ".." not in rel.split("/") and not os.path.isabs(rel)


def verify(path: str, head: str, index_tree: str, work_tree: str) -> str:
    """ "" when ``path`` holds exactly ``head`` + the index ``index_tree`` +
    the working tree ``work_tree``; else the reason it doesn't."""
    idx = _index_entries(path)
    pinned_idx = _ls_tree(path, index_tree)
    if idx is None or pinned_idx is None:
        return K_UNSURE
    if idx != pinned_idx:
        return K_PIN
    base = _ls_tree(path, head + "^{tree}")
    work = _ls_tree(path, work_tree)
    if base is None or work is None:
        return K_UNSURE
    uf = unfaithful(path, head)
    if uf is None:
        return K_UNSURE
    for rel in uf["differ"]:
        if work.get(rel) == base.get(rel):
            return K_FILTERED  # bytes git calls clean, and the pin lacks
    filemode = _filemode(path)
    for rel in set(base) | set(work):
        want, was = work.get(rel), base.get(rel)
        if want == was:
            continue  # as HEAD has it: git's own checkout put it there
        if want is None:
            if os.path.lexists(os.path.join(path, rel)):
                return K_PIN
            continue
        have = _disk(path, rel, filemode)
        if have is None:
            return K_PIN
        if (
            not filemode
            and want[0] in ("100644", "100755")
            and have[0] in ("100644", "100755")
        ):
            have = (want[0], have[1])
        if have != want:
            return K_FILTERED if have[0] == want[0] else K_PIN
    # Nothing on disk (not ignored) that the pin lacks.
    listed = _z(path, "ls-files", "-z", "-c", "-o", "--exclude-standard")
    if listed is None:
        return K_UNSURE
    for rel in listed:
        if rel not in work and os.path.lexists(os.path.join(path, rel)):
            return K_PIN
    return ""


def _raw(
    path: str, head: str, work_tree: str, index_copy: str, raw: Sequence[str] = ()
) -> str:
    """``work_tree`` with every changed file's RAW bytes (no clean filter,
    no line-ending change) → the tree to keep ("" on failure): what a filter
    would have changed is kept as it is on disk. ``raw``: files git calls
    unchanged whose bytes on disk are not what it would check out
    (:func:`unfaithful`): kept raw too."""
    base = _ls_tree(path, head + "^{tree}")
    work = _ls_tree(path, work_tree)
    if base is None or work is None:
        return ""
    filemode = _filemode(path)
    fix = []
    also = set(raw)
    for rel, want in work.items():
        if want[0] == "160000" or (want == base.get(rel) and rel not in also):
            continue
        full = os.path.join(path, rel)
        have = _disk(path, rel, filemode)
        if have is None:
            return ""
        if not filemode and have[0] in ("100644", "100755"):
            have = (want[0], have[1])
        if have == want:
            continue
        if have[0] != "120000":
            w = _out(path, "hash-object", "-w", "--no-filters", "--", full)
        else:
            cp = _git(
                path,
                "hash-object",
                "-w",
                "--no-filters",
                "--stdin",
                text=False,
                input=os.fsencode(os.readlink(full)),
            )
            w = cp.stdout.decode().strip() if cp.returncode == 0 else ""
        if not w or w != have[1]:
            return ""
        fix.append("%s,%s,%s" % (have[0], have[1], rel))
    if not fix:
        return work_tree
    for info in fix:
        cp = _git(
            path,
            "update-index",
            "--add",
            "--cacheinfo",
            info,
            env={"GIT_INDEX_FILE": index_copy},
        )
        if cp.returncode != 0:
            return ""
    return _out(path, "write-tree", env={"GIT_INDEX_FILE": index_copy}) or ""


def snapshot(
    path: str, head: str, title: str = "", note: str = ""
) -> Tuple[Optional[dict], str]:
    """Pin ``path``'s uncommitted work (module docstring) → ``(pin, "")``
    with ``pin = {"index", "work", "index_tree", "work_tree"}`` (commit and
    tree ids; ``work`` is the commit to keep under a ref), or ``(None,
    why)``. A clean folder → ``({"clean": True, ...}, "")``. Files git
    calls clean whose bytes on disk are not what it would check out (a
    filter dropped some: :func:`unfaithful`) are pinned as they are on
    disk."""
    why = refusal(path)
    if why:
        return None, why
    uf = unfaithful(path, head)
    if uf is None:
        return None, K_UNSURE
    from backend.web.core import made_by_us

    scratch, proof = removals.mkdtemp(prefix=made_by_us.temp_name("mf-pin-"))
    try:
        index_tree, work_tree = _trees(path, scratch)
        if work_tree:
            work_tree = _raw(
                path, head, work_tree, os.path.join(scratch, "work"), uf["differ"]
            )
    except OSError:
        index_tree = work_tree = ""
    finally:
        removals.remove(scratch, "its own scratch index", proof=proof)
    head_tree = _out(path, "rev-parse", head + "^{tree}")
    if not index_tree or not work_tree or not head_tree:
        return None, K_PIN
    pin = {"index_tree": index_tree, "work_tree": work_tree, "head": head}
    if index_tree == head_tree and work_tree == head_tree:
        pin["clean"] = True
        return pin, ""
    name = title or "a session"
    ci = _out(
        path,
        "commit-tree",
        index_tree,
        "-p",
        head,
        "-m",
        "MindFlock: what was staged in %s when its folder went" % name,
        env=_WHO,
    )
    if not ci:
        return None, K_PIN
    cw = _out(
        path,
        "commit-tree",
        work_tree,
        "-p",
        ci,
        "-m",
        note or "MindFlock: %s's uncommitted work when its folder went" % name,
        env=_WHO,
    )
    if not cw:
        return None, K_PIN
    why = verify(path, head, index_tree, work_tree)
    if why:
        return None, why
    pin.update(index=ci, work=cw)
    return pin, ""


def read_back(repo: str, pin: dict) -> bool:
    """The pin's commits and trees are all in ``repo`` (checked before the
    folder goes, and before a way back)."""
    for key in ("index", "work"):
        sha = str(pin.get(key) or "")
        if not sha or _out(repo, "cat-file", "-t", sha) != "commit":
            return False
    work = _out(repo, "rev-parse", str(pin["work"]) + "^{tree}")
    index = _out(repo, "rev-parse", str(pin["work"]) + "^1^{tree}")
    head = _out(repo, "rev-parse", str(pin["work"]) + "^1^1")
    return (
        work == pin.get("work_tree")
        and index == pin.get("index_tree")
        and head == pin.get("head")
    )


def lay_back(path: str, pin: dict) -> str:
    """Put a pin back over ``path`` (a fresh checkout of ``pin["head"]``):
    the index from the index commit, the changed files byte for byte from
    the working-tree commit → "" or what went wrong."""
    head, work_tree = str(pin.get("head") or ""), str(pin.get("work_tree") or "")
    index_tree = str(pin.get("index_tree") or "")
    if _out(path, "rev-parse", "HEAD") != head:
        return "its folder isn't at the commit it was kept on"
    base = _ls_tree(path, head + "^{tree}")
    work = _ls_tree(path, work_tree)
    if base is None or work is None:
        return K_UNSURE
    gone = sorted(r for r in base if r not in work)
    for rel in sorted(gone, key=len, reverse=True):
        full = os.path.join(path, rel)
        if not _safe_parents(path, rel):
            return "a folder on the way to %s is a link" % rel
        if os.path.isdir(full) and not os.path.islink(full):
            return "%s is a folder now" % rel
        err = removals.remove(full, "not in the kept work: laid back as kept")
        if err:
            return err
    for rel in sorted(work):
        if work[rel] == base.get(rel):
            continue
        mode, obj = work[rel]
        if not _safe_parents(path, rel):
            return "a folder on the way to %s is a link" % rel
        cp = _git(path, "cat-file", "blob", obj, text=False)
        if cp.returncode != 0:
            return "git couldn't read %s" % rel
        full = os.path.join(path, rel)
        try:
            os.makedirs(os.path.dirname(full), exist_ok=True)
            if os.path.isdir(full) and not os.path.islink(full):
                return "%s is a folder now" % rel
            err = removals.remove(full, "replaced by the kept work's own copy")
            if err:
                return err
            if mode == "120000":
                os.symlink(os.fsdecode(cp.stdout), full)
            else:
                with open(full, "wb") as fh:
                    fh.write(cp.stdout)
                os.chmod(full, 0o755 if mode == "100755" else 0o644)
        except OSError as exc:
            return str(exc)
    rt = _git(path, "read-tree", index_tree)
    if rt.returncode != 0:
        return "git couldn't put its staged files back"
    _git(path, "update-index", "-q", "--refresh")
    return verify(path, head, index_tree, work_tree)
