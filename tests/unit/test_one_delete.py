"""One delete (judge 10, the owner's rule R1): in the whole backend, a tree
or a person's file is deleted in place only by the removal door
(``removals.remove``, ``_tree``): Empty's held id, or a path the same call
made and proves untouched (``removals.Made``). Everything else that would go
is MOVED to the holding folder.

This test walks the AST of every module under ``backend/`` for every call
that deletes — ``shutil.rmtree``, ``os.remove``/``unlink``/``rmdir``/
``removedirs``, a ``.unlink()``/``.rmdir()`` method (``pathlib``), and a git
command line with ``worktree remove``, ``branch -D``/``-d``/``--delete`` or
``clean -f…`` — and fails on any function the lists below don't name, and on
a name that no longer deletes. A new door fails here, in unit, not in front
of a judge: put it through ``removals.remove`` (it moves), or name it below
with what it deletes and why that is never someone's work.

* :data:`OWN_FILES` — modules whose every delete is of MindFlock's OWN state:
  its records, locks, sockets, markers, temp files, caches and stores in its
  own folders. None of them holds a session's folder (:data:`NEVER_OWN`).
* :data:`ALLOWED` — single functions elsewhere, each with its reason.

Judge 11 widened it to what overwrites in place too: ``reset --hard``,
``checkout -f`` / ``checkout -- <path>``, ``restore``, ``update-ref -d``,
``merge``/``rebase``/``cherry-pick``/``revert``/``am --abort``, ``stash
drop``/``clear``, ``worktree prune``, ``gc --prune``, ``reflog expire``:
each use keeps first (``holding.keep_worktree``) or is named with why.

``tempfile.TemporaryDirectory`` is not listed: a private folder (mode 0700,
a random name) the same ``with`` made, the door's proof (b) by construction.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

_CALLS = {
    ("shutil", "rmtree"),
    ("os", "remove"),
    ("os", "unlink"),
    ("os", "rmdir"),
    ("os", "removedirs"),
}

#: Modules whose every delete is MindFlock's own state (reason each).
OWN_FILES = {
    "backend/config/red_zones.py": "its red-zone guard files",
    "backend/fsutil.py": "the temp file of its own atomic write, and its stale temps",
    "backend/mcp/bridge.py": "the shared-MCP bridge's run file",
    "backend/peer/agent_api.py": "the peer agent API's own socket and its temp",
    "backend/peer/egress.py": "the egress proxy's own socket",
    "backend/peer/identity.py": "the temp file of a key it writes",
    "backend/peer/inbox.py": "a peer link's inbox record (its own store)",
    "backend/peer/joint.py": "a peer link's joint record and contract temp files",
    "backend/peer/mirror.py": "a peer link's mirror record and its pull bundles",
    "backend/peer/service.py": "relay records' temp files; .unlink(link_id) forgets a link",
    "backend/peer/store.py": "the peer links' and shared sessions' own records",
    "backend/peer/tunnel.py": "a tunnel's registration file",
    "backend/providers/_tool_hook_src.py": "the tool hook's own backstop marker",
    "backend/providers/agent_limits.py": "the heavy-job gate file",
    "backend/providers/carried.py": "a session's carried-conversation marker",
    "backend/providers/mcp_attach.py": "a launch's MCP run file",
    "backend/providers/mcp_share.py": "a shared MCP server's bridge.json",
    "backend/providers/thread_markers.py": "a session's thread markers",
    "backend/providers/tree_guard.py": "a session's tree-guard file",
    "backend/service.py": "the service unit files `mindflock service uninstall` installed",
    "backend/session_key.py": "the temp file of the session key it writes",
    "backend/slot.py": "the heavy-job slot's records and waiter files",
    "backend/web/addons/settings.py": "a custom provider's TOML in its own config (Settings › Delete)",
    "backend/web/addons/ticket_ingestion.py": "the pipeline's exit record",
    "backend/web/core/agent_sessions.py": "a launch's started marker and its paste temp file",
    "backend/web/core/agent_state.py": "its commit-status markers and pre-commit lock files",
    "backend/web/core/code_map.py": "the code map's memo, snapshots and feed temp",
    "backend/web/core/epic_start.py": "an epic start's claim file",
    "backend/web/core/flock_mode.py": "the flock-mode flag file",
    "backend/web/core/github_records.py": "a record of its own GitHub store",
    "backend/web/core/home.py": "Home's own store files (Settings › Home › Clear)",
    "backend/web/core/hub.py": "the hub's own store: expired items, unknown folders, incoming temps",
    "backend/web/core/inbox.py": "received transfers in its own store (kept when they hold the only copy)",
    "backend/web/core/live_stage.py": "a live stage's command file",
    "backend/web/core/mobile_pair.py": "the temp file of a pairing key",
    "backend/web/core/placement_moves.py": "the temp file of its own record",
    "backend/web/core/recently_closed.py": "its record's temp and backup files",
    "backend/web/core/red_zone_monitor.py": "a session's red-zone feed files",
    "backend/web/core/rename.py": "a renamed session's exit marker, MCP run file and entry files",
    "backend/web/core/scrollback_store.py": "its own scrollback snapshots",
    "backend/web/core/self_update.py": "downloaded voice packages",
    "backend/web/core/setup_install.py": "the setup install's status file",
    "backend/web/core/speech.py": "a speech clip it recorded",
    "backend/web/core/speech_kokoro.py": "a partial model download",
    "backend/web/core/speech_system.py": "its own speech temp files",
    "backend/web/core/spoken.py": "a session's last-reply file",
    "backend/web/core/ssh_device.py": "a device's ssh stderr log",
    "backend/web/core/state_backup.py": "old copies of its own state",
    "backend/web/core/sync_stores.py": "a custom provider's TOML in its own config (synced delete)",
    "backend/web/core/team_runs.py": "team-run records and leases",
    "backend/web/core/terminal.py": "exit markers and screen files it writes",
    "backend/web/core/uploads.py": "its own copies of pastes past the keep count",
    "backend/web/core/voice.py": "the voice flag files",
    "backend/web/server.py": "its own commit-status marker",
    "backend/wsl_drvfs.py": "its own temp folder",
}

#: Single functions elsewhere: what each deletes, and why that is allowed.
_C = "a branch deleted only once another ref holds its tip, else the held folder pins it (holding.keep_tip)"
ALLOWED = {
    # The door itself.
    "backend/web/core/removals.py::remove": "the door: in place only Empty's held id or a proven path (Made); else holding.put",
    "backend/web/core/removals.py::_tree": "the door's tree delete, reached only from remove()",
    "backend/web/core/workspace_files.py::edit_lines": "its own temp file (mkstemp, a unique .mf-edit- name made in this call) when the edit fails before its swap: never the person's file",
    "backend/web/core/removals.py::_tree.clear": "the door's tree delete, reached only from remove()",
    "backend/web/core/removals.py::drop_state": "one of MindFlock's own state files, by where it lies (never a folder)",
    "backend/web/core/removals.py::forget": "git's note of a worktree whose folder is gone (its admin folder only)",
    "backend/web/core/removals.py::_forget_stand_in": "git's note (its admin folder in .git/worktrees, found by its gitdir file) of a worktree whose folder is now something else with no .git: never that folder",
    # The engine.
    "backend/session/git/worktree_ops.py::_hold": "rmdir: a folder with nothing in it (rmdir refuses any other)",
    "backend/session/git/diff.py::scratch_index_env": "its own private temp index folder (mkdtemp)",
    "backend/session/provisioned.py::_carry_started": "its own started marker",
    "backend/session/scratch.py::_take_away": "the .mindflock_* scratch files MindFlock itself writes into a checkout",
    "backend/session/scratch.py::write": "the temp file of its own scratch write",
    "backend/session/secret_env.py::clear": "a session's 0600 secret-env file",
    "backend/session/winmux/host.py::Host.unpublish": "the Windows session host's info file",
    "backend/web/core/session_search.py::drop_index": "the session search index",
    "backend/web/core/worktree_setup.py::clear_check": "its own setup-check marker in a checkout",
    # The ticket pipeline.
    "backend/ticket_ingestion/cache_refresher.py::CacheRefresher._sync_to_branch": "git clean in the refresher's own clone, which nobody works in",
    "backend/ticket_ingestion/cache_refresher.py::CacheRefresher._heal_cache_artifact": "an unreadable cache file (the seed is copied back)",
    "backend/ticket_ingestion/cache_refresher.py::_remove_sqlite_sidecars": "a cache's sqlite sidecars",
    "backend/ticket_ingestion/pr_provisioner.py::PRProvisioner.provision": "a stale git lock file in its own clone",
    "backend/ticket_ingestion/claude_runner.py::_prune_old_prompts": "its own old prompt files",
    "backend/ticket_ingestion/claude_runner.py::AgentCliRunner._download_attachments": "a download of its own that failed",
    "backend/ticket_ingestion/pr_runner.py::PRClaudeRunner.launch": "a PR run's done marker",
    "backend/ticket_ingestion/pr_runner.py::_wait_for_done_markers": "a PR run's done markers",
    # The person's own uninstall (ruled: it deletes, and says so).
    "backend/uninstall.py::_purge_dir": "mindflock uninstall --purge: MindFlock's homes, holding folder included",
    "backend/uninstall.py::clean_workdir": "mindflock uninstall: the .mindflock_* files MindFlock wrote",
    "backend/uninstall.py::execute": "mindflock uninstall: its run files and orphans",
    "backend/uninstall.py::remove_session_worktree": "mindflock uninstall: a session's worktree under ~/.mindflock/worktrees",
    # Own temp folders and files made by the same call.
    "backend/web/core/come_home.py::_import": "its own mkdtemp bundle folder",
    "backend/web/core/engine_swap.py::_rmtree": "MindFlock's own engine installs (old and failed)",
    "backend/web/core/flight_kinds/screenshot.py::_run._fresh": "its own screenshots of that step",
    "backend/web/core/git_merge.py::commit_paths": "its own temp index and its lock",
    "backend/web/core/git_merge.py::merge_into": "its own merging marker",
    "backend/web/core/git_merge.py::recover_interrupted": "its own merging marker",
    "backend/web/core/made_by_us.py::_remove": "its own temp items: its uid, past their age, their process gone",
    "backend/web/core/placement_handoff.py::move": "its own mkdtemp handoff folder",
    "backend/web/core/placement_handoff.py::_ship_branch": "its own mkdtemp bundle folder",
    "backend/web/core/send_session.py::_send_bundle": "its own mkdtemp send folder",
    "backend/web/core/session_bundle.py::export": "its own mkdtemp scratch repository",
    "backend/web/core/session_bundle.py::_export.tree_for": "its own temp index",
    "backend/web/core/session_bundle.py::_strip_modes": "links and fifos in the folder its unpack made a moment ago",
    "backend/web/core/session_bundle.py::unpack": "the new folder its unpack made, when the unpack fails",
    "backend/web/core/session_handoff.py::_snapshot": "its own temp copy",
    "backend/web/core/session_handoff.py::_place_all": "its own .mf-incoming- temp files",
    "backend/web/core/session_handoff.py::_unlink_quiet": "its own handoff temp files",
    "backend/web/core/session_handoff.py::_drop_plan": "its own plan file",
    "backend/web/core/session_handoff.py::_undo_plan": "a file this placement wrote, only while its sha is what it wrote; empty folders it made",
    "backend/web/core/session_handoff.py::send_conversation": "its own mkdtemp conversation folder",
    "backend/web/core/test_plans_driver.py::_clear_verify_results": "its own verify result file",
    "backend/worktree_prepare.py::_can_reflink": "its own reflink probe file",
    "backend/worktree_prepare.py::clone_tree": "its own .mindflock-tmp copy, before it is renamed into place",
    "backend/worktree_prepare.py::_drop_tool_caches": "tool caches in the node_modules it has just copied",
    # Overwrites in place (judge 11): each keeps first, or is named here.
    "backend/web/core/flight_kinds/checkpoint.py::rewind": "reset --hard only after holding.keep_worktree kept the worktree as it was (untracked files too) and the commits since",
    "backend/session/git/carry.py::apply_snapshot": "restore onto a new-branch worktree made a moment ago (its carry snapshot laid over it once)",
    "backend/mcp/gitlocal.py::merge_branch": "merge --abort of the merge this call started on a folder it checked clean first",
    "backend/web/core/shared_branch.py::rebase_remote": "rebase --abort of the rebase --no-autostash this call started (git refuses it over uncommitted changes)",
    "backend/web/core/finished_tidy.py::_write_back_missing": "checkout -- of files a cut removal deleted, only when every change is such a deletion (no edit, no new file)",
    # Writes a tree over a checkout (judge 12): each writes no file, or
    # works in a checkout this very call made.
    "backend/session/provisioned.py::ProvisionedCloneWorktree.Setup": "checkout of its own branch on a resume: its tip pinned and the tree kept first (holding.keep_worktree, ignored files in the way too) unless already on it; the fallback -B runs only when the old tip is in HEAD's history (judge 13), else it refuses and nothing moves",
    "backend/session/provisioned.py::ProvisionedCloneWorktree._clone_and_branch": "checkout -B with no start point in the clone this call just made: the branch is made at HEAD, no file is written",
    "backend/session/provisioned.py::_clone_base_repo": "checkout of the base branch in the base clone this very call just made",
    "backend/ticket_ingestion/pr_provisioner.py::_free_leftover_worktree": "checkout --detach with no commit: HEAD is detached where it is, no file is written",
    "backend/web/core/dev_update.py::detach_back": "checkout --detach at prev, which HEAD is at (checked first): no file moves",
    "backend/web/core/git_merge.py::switch_new_branch": "switch -c from HEAD: a new branch where HEAD is, uncommitted changes come along, no file is written",
    "backend/web/core/test_plans_driver.py::_prepare_verify_checkout": "checkout --detach <sha> in a verify run's own checkout, MindFlock's, where a checker looks at a commit; nobody's work",
    "backend/web/core/holding.py::move_branch": "the one door that moves or deletes a local branch (judge 14): the old tip kept first under refs/mindflock/kept/ unless a local branch, a tag or a MindFlock ref holds it; a checkout's tree was kept by its caller (keep_worktree)",
    "backend/web/core/holding.py::_settle_pins": "update-ref -d of a held folder's own pin whose commit a local branch or tag holds too (holding.held_by, pins=False)",
    "backend/web/core/holding.py::drop_kept_pin": "the person's Drop of a kept commit, asked first, naming what goes",
    "backend/web/core/holding.py::drop_kept_group": "the person's Drop of every pin one held record left (judge 15, X4), asked first, naming the count and the newest commit",
    # Peer links.
    "backend/peer/share.py::_rmtree": "a share's own folders: its root when making it failed, temp snapshots, the hooks and refs it hardens (a deleted share is moved: remove_share)",
    "backend/peer/share.py::_rmtree.onexc": "the same, retried",
    "backend/peer/share.py::mirror_bundle": "its own bundle temp",
    "backend/peer/sandbox.py::install_links": "its own links in the sandbox's run/bin",
    "backend/peer/sandbox.py::safe_write": "the temp file of its own write",
    "backend/peer/sandbox.py::_safe_unlink": "a credential copy MindFlock wrote into a sandbox home",
    # Provider accounts (folders MindFlock made for an agent CLI's account).
    "backend/providers/activity_markers.py::remove_activity_hooks": "a hooks file left holding nothing but MindFlock's own hooks",
    "backend/providers/profile_home.py::_atomic_write": "the temp file of its own write",
    "backend/providers/profile_home.py::_copy_across": "the source of a move it has just copied",
    "backend/providers/profile_home.py::_copy_whole": "the temp file of its own copy",
    "backend/providers/profile_home.py::_rename_new": "the source of a move it has just copied",
    "backend/providers/profile_home.py::_merge_file": "an account's history file, after its lines were appended to the shared one (a copy kept first)",
    "backend/providers/profile_home.py::_merge_dir": "files identical to the shared copy; empty staging folders",
    "backend/providers/profile_home.py::_remove_link": "MindFlock's own link (or an empty folder) in an account",
    "backend/providers/profile_home.py::_remove_tree": "a new account the person discards, refused when it has conversations of its own",
    "backend/providers/profile_home.py::_save_history_record": "the temp file of its own record",
    "backend/providers/profile_home.py::_take_empty_dir": "rmdir: an empty folder",
    "backend/providers/profile_home.py::_unshare": "its prompt copy once given back; an empty folder",
}

#: Modules that hold a session's folder: never OWN_FILES (each delete there
#: is named alone, or goes through the door).
NEVER_OWN = (
    "backend/session/",
    "backend/ticket_ingestion/",
    "backend/uninstall.py",
    "backend/worktree_prepare.py",
    "backend/peer/share.py",
    "backend/peer/sandbox.py",
    "backend/providers/profile_home.py",
    "backend/web/core/removals.py",
    "backend/web/core/holding.py",
    "backend/web/core/finished_tidy",
    "backend/web/core/disk_ledger.py",
    "backend/web/core/worktree_",
    "backend/web/core/work_pin.py",
    "backend/web/core/session_",
    "backend/web/core/test_plans",
    "backend/web/core/kept_work.py",
    "backend/web/core/project_pick.py",
    "backend/web/core/workspaces.py",
)


def _strs(call: ast.Call):
    out = []
    for a in call.args:
        v = a.value if isinstance(a, ast.Starred) else a
        if isinstance(v, (ast.List, ast.Tuple)):
            out += [
                e.value
                for e in v.elts
                if isinstance(e, ast.Constant) and isinstance(e.value, str)
            ]
        elif isinstance(v, ast.Constant) and isinstance(v.value, str):
            out.append(v.value)
    return out


def _gitish(call: ast.Call, words) -> bool:
    """The call runs git: "git" is one of its words, or the function it
    calls runs commands (``_git``, ``_run``, ``subprocess.run`` …). Not a
    dict's ``.get("checkout")`` or a voice command's ``"switch"``."""
    f = call.func
    name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
    return "git" in words or bool(
        re.search(r"git|run|exec|popen|call|capture", name, re.I)
    )


def _git_kind(words, gitish: bool = True):
    """The git verb in ``words`` that deletes or overwrites in place: a
    worktree, a branch, files (clean, a forced checkout, restore, reset
    --hard), a ref (update-ref -d), what a stopped merge or rebase holds
    (--abort), the stash, git's own notes (worktree prune), unreachable
    objects (gc --prune, reflog expire), what moves a branch (judge 13:
    ``branch -f``/``-M``/``-C``, a ``reset`` of no paths, ``update-ref``
    of ``refs/heads``), and since judge 12 whatever writes
    a tree over the checkout — ``checkout`` of a ref or ``-B`` (git
    overwrites an ignored file in its way without a word), ``switch``,
    ``stash apply``/``pop``. Only ``checkout --orphan`` and a ``checkout -b``
    with nothing after its name are left out: they write no files."""
    for i, w in enumerate(words):
        n = words[i + 1] if i + 1 < len(words) else ""
        rest = words[i + 1 :]
        if not gitish and w in ("checkout", "switch", "stash"):
            continue
        if w == "checkout" and not (
            "--orphan" in rest
            or (rest[:1] == ["-b"] and len(rest) <= 2)
            or rest[:2] == ["-q", "-b"]
            and len(rest) <= 3
        ):
            if not ({"-f", "--force", "--"} & set(rest)):
                return "git checkout <ref>/-B"
        if w == "switch":
            return "git switch"
        if (
            w == "reset"
            and gitish
            and "--" not in rest
            and not any(x.startswith("--pathspec-from-file") for x in rest)
        ):
            # Judge 13: any reset that names no paths moves its branch (soft,
            # mixed, keep, merge, a commit given in a variable) or rewrites
            # the index; one with ``--`` resets paths only.
            return (
                "git reset (moves a branch)"
                if "--hard" not in rest
                else "git reset --hard"
            )
        if w == "stash" and n in ("apply", "pop"):
            return "git stash " + n
        if not n:
            continue
        if w == "worktree" and n in ("remove", "prune"):
            return "git worktree " + n
        if w == "branch" and n in ("-D", "-d", "--delete"):
            return "git branch -D"
        if w == "clean" and n.startswith("-") and "f" in n.lstrip("-"):
            return "git clean"
        if w == "reset" and "--hard" in rest:
            return "git reset --hard"
        if w == "branch" and ({"-f", "--force", "-M", "-C"} & set(rest)):
            return "git branch -f/-M"
        if w == "update-ref" and any(x.startswith("refs/heads") for x in rest):
            return "git update-ref refs/heads"
        if w == "checkout" and ("-f" in rest or "--force" in rest or "--" in rest):
            return "git checkout -f/--"
        if w == "restore":
            return "git restore"
        if w == "update-ref" and n == "-d":
            return "git update-ref -d"
        if w in ("merge", "rebase", "cherry-pick", "revert", "am") and n == "--abort":
            return "git %s --abort" % w
        if w == "stash" and n in ("drop", "clear"):
            return "git stash " + n
        if w == "gc" and any(x.startswith("--prune") for x in rest):
            return "git gc --prune"
        if w == "reflog" and n in ("expire", "delete"):
            return "git reflog " + n
    return ""


def _deleters(top: Path = ROOT):
    """``{"<file>::<function>": {kinds}}`` of every delete in backend/."""
    found = {}
    for p in sorted((top / "backend").rglob("*.py")):
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        rel = p.relative_to(top).as_posix()

        def visit(node, stack):
            for ch in ast.iter_child_nodes(node):
                if isinstance(
                    ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                ):
                    visit(ch, stack + [ch.name])
                    continue
                if isinstance(ch, ast.Call):
                    f, kind = ch.func, ""
                    if isinstance(f, ast.Attribute):
                        if (
                            isinstance(f.value, ast.Name)
                            and (f.value.id, f.attr) in _CALLS
                        ):
                            kind = "%s.%s" % (f.value.id, f.attr)
                        elif f.attr in ("unlink", "rmdir") and not (
                            isinstance(f.value, ast.Name) and f.value.id == "os"
                        ):
                            kind = ".%s()" % f.attr
                    words = _strs(ch)
                    kind = kind or _git_kind(words, _gitish(ch, words))
                    if kind:
                        key = "%s::%s" % (rel, ".".join(stack) or "<module>")
                        found.setdefault(key, set()).add(kind)
                visit(ch, stack)

        visit(tree, [])
    return found


def test_every_delete_in_the_backend_is_the_door_or_named():
    found = _deleters()
    unnamed = sorted(
        "%s %s" % (k, sorted(v))
        for k, v in found.items()
        if k not in ALLOWED and k.split("::")[0] not in OWN_FILES
    )
    assert not unnamed, (
        "a delete outside the door: move it (removals.remove) or name it in "
        "test_one_delete.py with why it is never someone's work: %s" % unnamed
    )


def test_no_name_on_the_lists_is_stale():
    found = _deleters()
    stale = sorted(k for k in ALLOWED if k not in found)
    assert not stale, "named but no longer deletes: %s" % stale
    files = {k.split("::")[0] for k in found}
    gone = sorted(f for f in OWN_FILES if f not in files)
    assert not gone, "listed as own state but deletes nothing now: %s" % gone


def test_no_module_that_holds_a_sessions_folder_is_listed_whole():
    bad = sorted(f for f in OWN_FILES if f.startswith(NEVER_OWN))
    assert not bad, bad
    for key, why in list(ALLOWED.items()) + list(OWN_FILES.items()):
        assert why and len(why) > 10, key


def test_the_scan_finds_each_kind_of_delete(tmp_path):
    """The scan itself: each kind is found in a module it reads."""
    (tmp_path / "backend").mkdir()
    mod = tmp_path / "backend" / "_scan_probe_test_only.py"
    mod.write_text(
        "import os, shutil, subprocess\n"
        "from pathlib import Path\n"
        "def a(p):\n    shutil.rmtree(p)\n"
        "def b(p):\n    os.unlink(p)\n"
        "def c(p):\n    Path(p).unlink()\n"
        "def d(r, b):\n    subprocess.run(['git', '-C', r, 'branch', '-D', b])\n"
        "def e(r, p):\n    git(r, ['worktree', 'remove', '--force', p])\n"
        "def f(r):\n    run('git', 'clean', '-fdx')\n"
    )
    found = _deleters(tmp_path)
    base = "backend/_scan_probe_test_only.py::"
    assert {k[len(base) :] for k in found if k.startswith(base)} == set("abcdef")


# --------------------------------------------- one door moves a branch (judge 14)

#: The one function that moves or deletes a local branch: it keeps the old
#: tip first unless a local branch or tag holds it (holding.move_branch).
BRANCH_DOOR = "backend/web/core/holding.py::move_branch"

#: Branches the same call made a moment ago: nothing of anyone's to keep.
BRANCH_CREATED = {
    "backend/session/provisioned.py::ProvisionedCloneWorktree._clone_and_branch": "checkout -B with no start point in the clone this very call just made",
}

#: ``update-ref -d`` of refs that are no branch (the ref is in a variable,
#: so the scan names the function): each says what it deletes.
REF_DELETES = {
    "backend/web/core/holding.py::_settle_pins": "a held folder's own pin (refs/mindflock/held/…)",
    "backend/web/core/holding.py::drop_kept_pin": "a pin MindFlock keeps (refs/mindflock/…), on the person's Drop",
    "backend/web/core/holding.py::drop_kept_group": "the pins one held record left (refs/mindflock/kept/<id>…, held/<id>), on the person's Drop",
}


def _branch_kind(words, gitish: bool = True) -> str:
    """What in ``words`` moves or deletes a branch: ``checkout``/``switch``
    ``-B``/``-C``, ``branch`` with ``-f``/``-M``/``-C``/``-m``/``-D``/``-d``
    anywhere after it, a ``reset`` of no paths, ``update-ref`` of
    ``refs/heads`` or with ``-d``."""
    for i, w in enumerate(words):
        rest = words[i + 1 :]
        flags = set(rest)
        if (
            w in ("checkout", "switch")
            and gitish
            and ({"-B", "-C", "--force-create"} & flags)
        ):
            return "checkout -B"
        if w == "branch" and (
            {"-f", "--force", "-M", "-C", "-m", "--move", "-D", "-d", "--delete"}
            & flags
        ):
            return "branch -f/-M/-D"
        if (
            w == "reset"
            and gitish
            and "--" not in rest
            and not any(x.startswith("--pathspec-from-file") for x in rest)
        ):
            return "reset"
        if w == "update-ref" and (
            any(x.startswith("refs/heads") for x in rest) or "-d" in flags
        ):
            return "update-ref"
    return ""


def _branch_movers(top: Path = ROOT):
    found = {}
    for p in sorted((top / "backend").rglob("*.py")):
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        rel = p.relative_to(top).as_posix()

        def visit(node, stack):
            for ch in ast.iter_child_nodes(node):
                if isinstance(
                    ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                ):
                    visit(ch, stack + [ch.name])
                    continue
                if isinstance(ch, ast.Call):
                    words = _strs(ch)
                    kind = _branch_kind(words, _gitish(ch, words))
                    if kind:
                        key = "%s::%s" % (rel, ".".join(stack) or "<module>")
                        found.setdefault(key, set()).add(kind)
                visit(ch, stack)

        visit(tree, [])
    return found


def test_every_branch_move_goes_through_the_one_door():
    """Judge 14, W3: whatever moves or deletes a local branch calls
    holding.move_branch (its tip kept first); only a branch the same call
    made, and ``update-ref -d`` of refs that are no branch, are named."""
    bad = []
    for key, kinds in sorted(_branch_movers().items()):
        if key == BRANCH_DOOR or key in BRANCH_CREATED:
            continue
        if kinds == {"update-ref"} and key in REF_DELETES:
            continue
        bad.append("%s %s" % (key, sorted(kinds)))
    assert not bad, (
        "a branch moved or deleted outside holding.move_branch: call it "
        "(it keeps the old tip first): %s" % bad
    )


def test_the_branch_scan_sees_every_spelling():
    k = _branch_kind
    assert k(["checkout", "-f", "-B", "b", "x"]) == "checkout -B"
    assert k(["branch", "--quiet", "-D", "b"]) == "branch -f/-M/-D"
    assert k(["branch", "-f", "b", "x"]) == "branch -f/-M/-D"
    assert k(["reset", "--keep", "x"]) == "reset"
    assert k(["update-ref", "-d", "x"]) == "update-ref"
    assert k(["update-ref", "refs/heads/b", "x"]) == "update-ref"
    assert not k(["checkout", "-b", "new"]) and not k(["switch", "-c", "new"])
    assert not k(["reset", "-q", "--", "a.py"])
    assert not k(["update-ref", "refs/mindflock/kept/x", "y", ""])


# ------------------------- one door for every ref MindFlock owns (judge 15, X1)

#: The one function that deletes or moves a ref MindFlock owns that is no
#: branch: its old value is pinned under kept/ first unless a branch, tag
#: or pin holds it (holding.move_ref; a branch: holding.move_branch).
REF_DOOR = "backend/web/core/holding.py::move_ref"

#: Each other ``update-ref -d``, with its proof that what it deletes is
#: held or pinned: ``("held_by", why)`` — the function asks the shared
#: holding.held_by first; ``("drop", why)`` — the person's own Drop of a
#: pin, which the route takes only with ``seen`` (the dialog that named
#: what it costs).
REF_DELETE_PROOF = {
    "backend/web/core/holding.py::_settle_pins": (
        "held_by",
        "a held folder's pin whose commit a local branch or tag holds",
    ),
    "backend/web/core/holding.py::drop_kept_pin": (
        "drop",
        "a pin, on the person's Drop",
    ),
    "backend/web/core/holding.py::drop_kept_group": (
        "drop",
        "a held record's pins, on the person's Drop",
    ),
    "backend/web/core/holding.py::move_branch": ("door", "the branch door"),
    "backend/web/core/holding.py::move_ref": ("door", "the ref door"),
}

#: ``update-ref`` that moves a ref which is no branch (not create-only) and
#: is not the door, each with why nothing can be lost by it.
REF_MOVES_NAMED = {
    "backend/web/core/holding.py::move_branch": "the branch door",
    "backend/web/core/holding.py::_settle": "HEAD --no-deref of a held worktree (and of each worktree nested in it) onto its own commit, which the held pin holds; the pin is made first (Put's steps after its rename, also run to finish a Put stopped half way)",
    "backend/web/core/git_merge.py::commit_paths": "HEAD of the checkout to a commit made on top of it (old value checked)",
    "backend/web/core/come_home.py::_come_home": 'create-only refs/heads/<new name> (its old value "" is in a list)',
    "backend/peer/share.py::create_share": "refs/mindflock/base, set once in the share's fresh repository",
    "backend/peer/share.py::_mirror_chain": "refs/mindflock/mirror: a rewritten copy of HEAD's chain, rebuilt from it every time",
}

#: Forced fetches whose destination is not literally refs/remotes/, each
#: with where it writes.
FORCED_FETCH_NAMED = {
    "backend/session/provisioned.py::_advance_base_to_forge": "refs/remotes/origin/<base branch> (forge_ref)",
}


def _forced_dest(node) -> str:
    """A ``+src:dst`` refspec written in ``node`` (a str, an f-string or a
    ``"...".format``) whose ``dst`` is not literally under refs/remotes/
    → that refspec, else ""."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        text = node.value
    elif isinstance(node, ast.JoinedStr):
        text = "".join(
            v.value if isinstance(v, ast.Constant) else "{}" for v in node.values
        )
    else:
        return ""
    if not text.startswith("+") or ":" not in text:
        return ""
    src, _, dst = text[1:].partition(":")
    if not src.startswith("refs/") or dst.startswith("refs/remotes/"):
        return ""
    return text


def _ref_writers(top: Path = ROOT):
    """``{function: {kinds}}``: ``update-ref -d`` (``delete``), an
    ``update-ref`` of a ref that is no branch and not create-only
    (``move``), a forced refspec into anything but refs/remotes/
    (``forced``)."""
    found = {}
    for p in sorted((top / "backend").rglob("*.py")):
        try:
            tree = ast.parse(p.read_text(encoding="utf-8"))
        except (SyntaxError, UnicodeDecodeError):
            continue
        rel = p.relative_to(top).as_posix()

        def visit(node, stack):
            for ch in ast.iter_child_nodes(node):
                if isinstance(
                    ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                ):
                    visit(ch, stack + [ch.name])
                    continue
                key = "%s::%s" % (rel, ".".join(stack) or "<module>")
                if isinstance(ch, ast.Call):
                    words = _strs(ch)
                    if "update-ref" in words and _gitish(ch, words):
                        rest = words[words.index("update-ref") + 1 :]
                        if "-d" in rest or "--delete" in rest:
                            found.setdefault(key, set()).add("delete")
                        elif "--stdin" in rest:
                            found.setdefault(key, set()).add("move")
                        elif not any(x.startswith("refs/heads") for x in rest):
                            last = ch.args[-1] if ch.args else None
                            if isinstance(last, (ast.List, ast.Tuple)) and last.elts:
                                last = last.elts[-1]
                            create_only = (
                                isinstance(last, ast.Constant) and last.value == ""
                            )
                            if not create_only:
                                found.setdefault(key, set()).add("move")
                if _forced_dest(ch):
                    found.setdefault(key, set()).add("forced")
                visit(ch, stack)

        visit(tree, [])
    return found


def _function_source(key: str) -> str:
    rel, _, name = key.partition("::")
    tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and (
            node.name == name.split(".")[-1]
        ):
            return ast.get_source_segment(
                (ROOT / rel).read_text(encoding="utf-8"), node
            )
    return ""


def test_every_delete_or_move_of_a_mindflock_ref_goes_through_the_door():
    """Judge 15, X1: deleting or force-moving any ref MindFlock owns
    (refs/mindflock/flights, pr, home, merged …) goes through
    holding.move_ref, which keeps the old value unless a branch, tag or pin
    holds it. Each other site is named with its proof."""
    bad = []
    for key, kinds in sorted(_ref_writers().items()):
        for kind in sorted(kinds):
            if kind == "delete" and key in REF_DELETE_PROOF:
                continue
            if kind == "move" and key in REF_MOVES_NAMED:
                continue
            if kind == "forced" and key in FORCED_FETCH_NAMED:
                continue
            bad.append("%s %s" % (key, kind))
    assert not bad, (
        "a ref MindFlock owns is deleted, moved or force-fetched outside "
        "holding.move_ref: call it (it keeps the old value first): %s" % bad
    )


def test_each_named_ref_delete_proves_held_or_pinned():
    """The update-ref -d sites left: each asks holding.held_by first, is the
    person's Drop (its route wants ``seen``), or is a door."""
    for key, (proof, _why) in REF_DELETE_PROOF.items():
        src = _function_source(key)
        assert src, key
        if proof == "held_by":
            assert "held_by(" in src, key
        elif proof == "drop":
            route = "".join(
                p.read_text(encoding="utf-8")
                for p in (ROOT / "backend/web").rglob("*.py")
                if "drop-pin" in p.read_text(encoding="utf-8")
            )
            name = key.rsplit("::", 1)[1]
            assert "_holding.%s, " % name in route, key
            assert "seen must be the commits the dialog named" in route, key
        else:
            assert key in (REF_DOOR, BRANCH_DOOR), key
    # The sites judge 15 named now call the door.
    for key in (
        "backend/web/core/flight_kinds/checkpoint.py::forget",
        "backend/web/core/flight_kinds/checkpoint.py::_take",
        "backend/web/core/branch_tidy.py::_drop_ref",
        "backend/ticket_ingestion/pr_provisioner.py::prepare_pr_worktree",
    ):
        src = _function_source(key)
        assert src and "move_ref(" in src, key


def test_no_name_on_the_ref_lists_is_stale():
    found = _ref_writers()
    for table in (REF_MOVES_NAMED, FORCED_FETCH_NAMED):
        assert not [k for k in table if k not in found], table
    assert not [
        k
        for k in REF_DELETE_PROOF
        if k != REF_DOOR and "delete" not in found.get(k, ())
    ]


def test_the_ref_scan_sees_every_spelling(tmp_path):
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "m.py").write_text(
        "def a(r):\n    _git(r, 'update-ref', '-d', ref)\n"
        "def b(r):\n    _git(r, 'update-ref', ref, new, old)\n"
        "def c(r):\n    _git(r, 'update-ref', ref, new, '')\n"
        "def d(r, n):\n    _run(['git', 'fetch', 'origin', f'+refs/pull/{n}/head:{ref}'])\n"
        "def e(r, n):\n    _run(['git', 'fetch', 'origin', '+refs/heads/%s:refs/remotes/origin/%s' % (n, n)])\n"
        "def f(r):\n    _git(r, 'update-ref', '--stdin', input=x)\n",
        encoding="utf-8",
    )
    found = _ref_writers(tmp_path)
    base = "backend/m.py::"
    assert found == {
        base + "a": {"delete"},
        base + "b": {"move"},
        base + "d": {"forced"},
        base + "f": {"move"},
    }, found
