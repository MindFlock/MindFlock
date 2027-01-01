"""Judge 19: an independent reader's failing tests, one per fault found at
ba79e831d ("Leftovers, simple: judge 18's rulings A2-1..A2-3").

Every test has its own scratch git config (``GIT_CONFIG_GLOBAL`` in
``tmp_path``: never the owner's ``~/.gitconfig``), its own MindFlock home
and its own Trash folder (tests/conftest.py). tmux only on a socket in
a fresh folder under ``tests/short_tmp`` (``tmp_path`` is too long for a
socket on macOS) with ``$TMUX``/``$TMUX_PANE`` unset; its server is killed by
that socket only.

PART 1, the leftovers surface. Nothing found that loses work or ends
something not its own. Junk and wrong words (they do not block):

1. Junk + a wrong word. The tmux SERVER is started by the first
   ``new-session -d -s mindflock_<t> -c <folder> …``; its argument line keeps
   naming that folder for as long as the server lives (any session alive).
   disk_ledger.Procs reads a path in a process's arguments as "holds it", so
   the first session's folder, once closed, can never be put away:
   POST /api/kept-work/<id>/put-away answers "A program is still running in
   it: process N (tmux) names it." (seen live on a scratch MindFlock; the
   tmux process runs in another folder). Nothing runs in the folder; the
   refusal lasts until every session ends.
2. A wrong word in docs/. docs/web-api.md still says Disk cleanup's
   Remove of a folder that can't be checked "is deleted **permanently**
   (MindFlock has no trash or holding folder)", Collect removes a clone
   "with a guarded `rmtree`", and /api/instances/{title}/cleanup is "Kill +
   permanently delete the workspace dir"; docs/web-ui.md says the toast
   reads "Deleted *name* permanently". The code moves each folder into the
   holding folder (worktree_gc._hold, the screen says "move … to Put away").
3. A wrong word, and a scratch server one step from the owner's Trash.
   os_trash's docstring (and the brief) say "Tests and scratch MindFlocks
   use" MINDFLOCK_TRASH_DIR; scripts/preview.py's sandbox names none. On a
   Mac its Move to Trash is then refused ("there is no Trash on the same
   disk as this folder (<scratch>/home/.Trash)", a false sentence), and
   were <scratch>/home/.Trash there, os_trash.move would ask the real
   NSFileManager, whose Trash is not the one where() looked at.

PART 2, MindFlock's git handling beyond the leftovers surface:

4. Loses the person's work (a race). "Rebase and push"
   (shared_branch.rebase_remote) fetches, makes its keep_rewrite against
   the tip it fetched, then runs ``git pull --rebase``, which fetches AGAIN.
   A push that lands in between brings commits the keep never looked at: a
   newly tracked ``.env`` overwrites the person's ignored one, kept nowhere
   (rebasing onto the fetched tip, not pulling, closes it).
5. Loses work (a race). After a conflict's abort, holding.put_back_kept
   writes back EVERY file that differs from the keep, with no keep of what
   it writes over. A file the agent (or the person's editor) saved while
   the pull ran is reverted to its old bytes, its new bytes kept nowhere,
   and the answer says "nothing changed (MindFlock put back notes.txt, which
   the abort had taken)".

Controls: test_control_4 (no push in between keeps the .env).
"""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import time

import pytest

from tests import short_tmp

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


# --------------------------------------------------------------------------- #
# scratch world (the shape of judge 18's)
# --------------------------------------------------------------------------- #
def _git(cwd, *args, check=True):
    cp = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True)
    if check and cp.returncode != 0:
        raise AssertionError("git %s failed: %s" % (" ".join(args), cp.stderr))
    return cp.stdout.strip()


def _write(path, text):
    os.makedirs(os.path.dirname(str(path)), exist_ok=True)
    with open(str(path), "w") as f:
        f.write(text)


def _read(path):
    try:
        with open(str(path)) as f:
            return f.read()
    except OSError:
        return None


@pytest.fixture
def world(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    gcfg = tmp_path / "gitconfig"
    gcfg.write_text(
        "[user]\n\tname = t\n\temail = t@example.com\n"
        "[init]\n\tdefaultBranch = main\n"
        "[maintenance]\n\tautoDetach = false\n[gc]\n\tautoDetach = false\n"
    )
    monkeypatch.setenv("MINDFLOCK_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gcfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for k in ("TMUX", "TMUX_PANE"):
        monkeypatch.delenv(k, raising=False)
    origin = tmp_path / "origin"
    origin.mkdir()
    _git(origin, "init", "-q", "-b", "main")
    _git(origin, "config", "receive.denyCurrentBranch", "ignore")
    _write(origin / "a.txt", "a\n")
    _write(origin / ".gitignore", ".env\n")
    _git(origin, "add", ".")
    _git(origin, "commit", "-q", "-m", "init")
    work = tmp_path / "work"
    subprocess.run(["git", "clone", "-q", str(origin), str(work)], check=True)
    return {"tmp": tmp_path, "origin": origin, "work": work}


def _kept_anywhere(repo, text):
    """Whether a blob with exactly ``text`` is reachable from any ref of
    ``repo`` (a keep under refs/mindflock would be)."""
    blob = subprocess.run(
        ["git", "-C", str(repo), "hash-object", "--stdin"],
        input=text,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    objs = _git(repo, "rev-list", "--all", "--objects")
    return any(line.split(" ")[0] == blob for line in objs.splitlines())


def _during_pull(monkeypatch, side_effect):
    """Run ``side_effect`` once, right before rebase_remote's ``git pull``
    starts (what happens while the pull's own fetch is on the network)."""
    from backend.web.core import shared_branch

    real = shared_branch._git
    done = []

    def wrapped(wt, *args, **kw):
        if ("pull" in args or "rebase" in args) and not done:
            done.append(1)
            side_effect()
        return real(wt, *args, **kw)

    monkeypatch.setattr(shared_branch, "_git", wrapped)


MINE = "TOKEN=the-persons-own-secret\n"


# --------------------------------------------------------------------------- #
# PART 1
# --------------------------------------------------------------------------- #
@pytest.mark.skipif(shutil.which("tmux") is None, reason="needs tmux")
def test_1_the_tmux_server_never_holds_the_first_sessions_folder(tmp_path, monkeypatch):
    """The tmux server started by the first session's ``new-session -c
    <folder>`` (the argument line MindFlock gives it, as seen live) outlives
    that session while any other lives. Its arguments name the folder; its
    working folder is elsewhere; nothing runs in the folder. The process
    reading that every Put away / Remove consults must not call the folder
    in use because of it."""
    from backend.web.core import worktree_gc_driver as wgd

    for k in ("TMUX", "TMUX_PANE"):
        monkeypatch.delenv(k, raising=False)
    first = tmp_path / "worktrees" / "first_18f0000000000001"
    second = tmp_path / "worktrees" / "second_18f0000000000002"
    elsewhere = tmp_path / "cwd"
    for d in (first, second, elsewhere):
        d.mkdir(parents=True)
    # The socket goes under the short temp root: pytest's tmp_path on macOS
    # (/private/var/folders/…/pytest-of-…/…) is past the ~104-byte socket
    # path limit, and tmux answers "File name too long".
    sockdir = short_tmp.mkdtemp("mfj19")
    sock = os.path.join(sockdir, "sock")
    env = {k: v for k, v in os.environ.items() if k not in ("TMUX", "TMUX_PANE")}

    def tmux(*args):
        return subprocess.run(
            ["tmux", "-S", sock, *args],
            cwd=str(elsewhere),
            env=env,
            capture_output=True,
            text=True,
            timeout=20,
        )

    try:
        assert (
            tmux(
                "new-session",
                "-d",
                "-s",
                "mindflock_first",
                "-c",
                str(first),
                "sleep 600",
            ).returncode
            == 0
        )
        assert (
            tmux(
                "new-session",
                "-d",
                "-s",
                "mindflock_second",
                "-c",
                str(second),
                "sleep 600",
            ).returncode
            == 0
        )
        tmux("kill-session", "-t", "mindflock_first")  # the first one closed
        time.sleep(0.5)
        assert tmux("has-session", "-t", "mindflock_second").returncode == 0
        why = wgd.procs_now().using(str(first))
        if why.startswith("MindFlock can't see"):
            pytest.skip("this machine's process reading is blind: %s" % why)
        assert "(tmux)" not in why, (
            "the first session is closed and nothing runs in its folder, yet "
            "the process reading says %r: the tmux server's own argument line "
            "(new-session -c <folder>) 'holds' it for as long as any session "
            "lives, so Put away answers 'A program is still running in it'" % why
        )
    finally:
        tmux("kill-server")
        shutil.rmtree(sockdir, ignore_errors=True)


def test_2_docs_never_say_a_cleanup_deletes_in_place():
    """The code moves every folder Disk cleanup or a Delete takes into the
    holding folder (worktree_gc._hold; the screen: "move … to Put away");
    the API and UI docs must not tell the person it is deleted for good."""
    said = []
    for rel, phrases in (
        (
            "docs/web-api.md",
            (
                "It is deleted **permanently** (MindFlock has no trash or holding folder)",
                "a clone with a guarded `rmtree`",
                "Kill + permanently delete the workspace dir",
                "{ok, permanent: true, verdict",
            ),
        ),
        (
            "docs/web-ui.md",
            (
                'The toast says "Deleted *name* permanently',
                "Last check: delete *name* permanently?",
            ),
        ),
    ):
        with open(os.path.join(ROOT, rel), encoding="utf-8") as f:
            text = f.read()
        said += ["%s: %r" % (rel, p) for p in phrases if p in text]
    assert not said, (
        "the docs still say a removal deletes in place, while the code moves "
        "the folder into the holding folder: %s" % "; ".join(said)
    )


def test_3_a_scratch_preview_mindflock_names_its_own_trash(tmp_path):
    """os_trash: "Tests and scratch MindFlocks use" MINDFLOCK_TRASH_DIR. The
    preview's server env (scripts/preview.py) must name a Trash inside its
    scratch folder, so a Move to Trash there is offered, truthful, and can
    never reach the owner's own Trash."""
    sys.path.insert(0, os.path.join(ROOT, "scripts"))
    try:
        from mfpreview import sandbox as sbm
    finally:
        sys.path.pop(0)
    sb = sbm.Sandbox("sessions", scratch_parent=str(tmp_path), run_dir=tmp_path / "run")
    sb.scratch = tmp_path / "mfpv-test"
    sb.port = 1
    env = sb.build_env()
    trash = env.get("MINDFLOCK_TRASH_DIR", "")
    assert trash and os.path.abspath(trash).startswith(str(sb.scratch) + os.sep), (
        "the preview's scratch MindFlock names no Trash of its own "
        "(MINDFLOCK_TRASH_DIR=%r): on a Mac its Move to Trash looks for "
        "<scratch>/home/.Trash and, finding none, says there is no Trash on "
        "the folder's disk; were one there, it would ask the real "
        "NSFileManager" % trash
    )


# --------------------------------------------------------------------------- #
# PART 2
# --------------------------------------------------------------------------- #
def _session_commit(work):
    _write(work / "b.txt", "b\n")
    _git(work, "add", "b.txt")
    _git(work, "commit", "-q", "-m", "the session's work")


def _push_env_template(origin):
    _write(origin / ".env", "TOKEN=\n")
    _git(origin, "add", "-f", ".env")
    _git(origin, "commit", "-q", "-m", "add a .env template")


def test_4_rebase_and_push_keeps_against_the_commits_it_rebases_onto(
    world, monkeypatch
):
    """Rebase and push fetches, keeps what the FETCHED tip would write over,
    then runs ``git pull --rebase``, which fetches again. A teammate's push
    landing in between (the remote now tracks ``.env``) is rebased onto
    without a keep of the person's ignored ``.env``."""
    from backend.web.core import shared_branch

    w = world
    work = w["work"]
    _write(work / ".env", MINE)
    _session_commit(work)
    _during_pull(monkeypatch, lambda: _push_env_template(w["origin"]))

    status, body = shared_branch.rebase_remote(str(work), "origin", "main")

    assert status == 200, body
    assert _read(work / ".env") == MINE or _kept_anywhere(work, MINE), (
        "Rebase and push answered %r; a push that landed between its fetch "
        "and its pull's own fetch overwrote the person's ignored .env (now "
        "%r), and its bytes are in no commit, ref or folder"
        % (body, _read(work / ".env"))
    )


def test_control_4_without_a_push_in_between_the_env_stays(world, monkeypatch):
    from backend.web.core import shared_branch

    w = world
    work = w["work"]
    _write(work / ".env", MINE)
    _session_commit(work)
    _write(w["origin"] / "c.txt", "c\n")
    _git(w["origin"], "add", "c.txt")
    _git(w["origin"], "commit", "-q", "-m", "an unrelated commit")

    status, body = shared_branch.rebase_remote(str(work), "origin", "main")

    assert status == 200, body
    assert _read(work / ".env") == MINE


def test_5_the_put_back_after_an_abort_never_reverts_a_newer_save_unkept(
    world, monkeypatch
):
    """A conflict's abort is followed by holding.put_back_kept, which writes
    back every file that differs from the keep. ``notes.txt`` (untracked,
    so it is in the keep) was saved again by the agent while the pull ran:
    the put-back writes its OLD bytes over the new ones, keeps nothing of
    them, and the answer says nothing changed."""
    from backend.web.core import shared_branch

    w = world
    work = w["work"]
    o = w["origin"]
    _write(work / "notes.txt", "the agent's notes, first draft\n")
    _write(work / "a.txt", "mine\n")
    _git(work, "commit", "-q", "-am", "the session's change to a.txt")
    _write(o / "a.txt", "upstream\n")
    _git(o, "commit", "-q", "-am", "upstream changes a.txt")
    newer = "the agent's notes, saved again while the pull ran\n"
    _during_pull(monkeypatch, lambda: _write(work / "notes.txt", newer))

    status, body = shared_branch.rebase_remote(str(work), "origin", "main")

    assert status == 409, body
    assert _read(work / "notes.txt") == newer or _kept_anywhere(work, newer), (
        "after the conflict's abort MindFlock answered %r; notes.txt, saved "
        "while the pull ran, now reads %r again and the newer bytes are in no "
        "commit, ref or folder" % (body.get("error"), _read(work / "notes.txt"))
    )
