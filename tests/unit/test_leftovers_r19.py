"""Judge 18's rulings A2-1..A2-3.

* A2-1: ONE rule for every place MindFlock itself runs a git that writes the
  working tree from other commits: ``holding.keep_rewrite`` first (as
  Rewind keeps: ignored files in the way, nested clones, dirty submodules),
  named in the answer; no keep, no run. After an aborted rebase or merge
  the tree is compared with the keep and put back (``holding.put_back_kept``)
  before anything says "nothing changed". ``holding.REWRITES`` lists every
  such call with its keep; the scan here fails on one missing.
* A2-2: git MindFlock runs through a shell string is pinned too
  (``gitutil.pin_env`` for a shell job, ``gitutil.shell_git_fn`` in a
  detached script); a person's own shell line is not.
  ``gitutil.SHELL_GIT`` and ``flight_driver.RUN_SHELL`` say whose each is.
* A2-3: ``rebase.updateRefs`` and the push settings pinned; every push names
  its remote and refspec.
"""

from __future__ import annotations

import ast
import os
import pathlib
import re
import subprocess

import pytest

from backend import gitutil

ROOT = pathlib.Path(__file__).resolve().parents[2]

REWRITE_VERBS = ("pull", "rebase", "merge", "cherry-pick", "am", "revert")
MOVES_THAT_WRITE = ("checkout", "reset-hard", "reset-keep")


# --------------------------------------------------------------------------- #
# The scans
# --------------------------------------------------------------------------- #
def _strs(call: ast.Call) -> list:
    """The string words of a call's positional arguments: lists, ``a + b``,
    ``*args`` and ``pin_argv(...)`` looked through."""
    out: list = []

    def coll(a):
        if isinstance(a, ast.Starred):
            coll(a.value)
        elif isinstance(a, (ast.List, ast.Tuple)):
            for e in a.elts:
                coll(e)
        elif isinstance(a, ast.BinOp):
            coll(a.left)
            coll(a.right)
        elif (
            isinstance(a, ast.Call) and ast.unparse(a.func).split(".")[-1] == "pin_argv"
        ):
            for x in a.args:
                coll(x)
        elif isinstance(a, ast.Constant) and isinstance(a.value, str):
            out.append(a.value)

    for a in call.args:
        coll(a)
    return out


def _gitish(call: ast.Call, words) -> bool:
    f = call.func
    name = f.attr if isinstance(f, ast.Attribute) else getattr(f, "id", "")
    if words[:1] == ["gh"]:
        return False
    return "git" in words or bool(
        re.search(r"git|run|exec|popen|call|capture", name, re.I)
    )


def _rewrite_kind(words) -> str:
    """The git verb in ``words`` that writes the working tree from commits."""
    for i, w in enumerate(words):
        rest = words[i + 1 :]
        n = rest[0] if rest else ""
        if w in REWRITE_VERBS:
            return "git %s%s" % (
                w,
                (
                    " " + n
                    if n.startswith("--")
                    and n in ("--abort", "--continue", "--skip", "--quit")
                    else ""
                ),
            )
        if w in ("checkout", "switch") and not (
            "--orphan" in rest
            or (rest[:1] in (["-b"], ["-c"]) and len(rest) <= 2)
            or (rest[:2] == ["-q", "-b"] and len(rest) <= 3)
        ):
            return "git " + w
        if (
            w == "reset"
            and "--" not in rest
            and "--soft" not in rest
            and not any(x.startswith("--pathspec-from-file") for x in rest)
        ):
            return "git reset"
        if w == "stash" and n in ("apply", "pop"):
            return "git stash " + n
        if w == "restore" and "--staged" not in rest:
            return "git restore"
        if w == "read-tree" and ("-u" in rest or "--reset" in rest):
            return "git read-tree -u"
        if w == "apply" and not (
            {"--cached", "--check", "--stat", "--numstat"} & set(rest)
        ):
            return "git apply"
    return ""


_SHELL_REWRITE = re.compile(
    r"\bgit\s+(?:-[cC]\s+\S+\s+)*(pull|rebase|merge|checkout|switch|reset|"
    r"stash\s+(?:apply|pop)|cherry-pick|am|revert|restore|apply)\b"
)
_SHELL_GIT = re.compile(
    r"\bgit\s+(?:-[cC]\s+\S+\s+|--?[a-z-]+(?:=\S+)?\s+)*(fetch|pull|push|rebase|"
    r"merge|checkout|switch|reset|stash|cherry-pick|am|revert|restore|clone|gc|"
    r"prune|worktree|submodule|commit|apply|update-ref|read-tree)\b"
)


def _walk(top: pathlib.Path = ROOT):
    """``(rel, "<Class.func>", node, docstrings)`` for every node of every
    module in backend/, with the function (and class) it sits in."""
    for p in sorted((top / "backend").rglob("*.py")):
        rel = p.relative_to(top).as_posix()
        tree = ast.parse(p.read_text(encoding="utf-8"))
        docs = set()
        for n in ast.walk(tree):
            if (
                isinstance(
                    n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                )
                and n.body
                and isinstance(n.body[0], ast.Expr)
                and isinstance(n.body[0].value, ast.Constant)
            ):
                docs.add(id(n.body[0].value))

        def visit(node, stack):
            for ch in ast.iter_child_nodes(node):
                if isinstance(
                    ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                ):
                    yield from visit(ch, stack + [ch.name])
                    continue
                yield rel, ".".join(stack) or "<module>", ch, docs
                yield from visit(ch, stack)

        yield from visit(tree, [])


def rewriters(top: pathlib.Path = ROOT) -> dict:
    """``{"<file>::<function>": {kinds}}``: every call that runs a git which
    writes the working tree from commits, every ``move_branch`` that checks
    out or resets (or whose ``how`` is computed), every argv list starting
    with such a verb, and every run shell string (``gitutil.SHELL_GIT``)
    holding one."""
    found: dict = {}
    for rel, fn, n, docs in _walk(top):
        key = "%s::%s" % (rel, fn)
        kind = ""
        if isinstance(n, ast.Call):
            callee = ast.unparse(n.func)
            # ``move_branch(...)`` or ``to_thread(holding.move_branch, ...)``.
            if callee.split(".")[-1] == "move_branch" or any(
                ast.unparse(a).split(".")[-1] == "move_branch" for a in n.args
            ):
                how = [k.value for k in n.keywords if k.arg == "how"]
                if how and not isinstance(how[0], ast.Constant):
                    kind = "move_branch how=%s" % ast.unparse(how[0])
                elif how and how[0].value in MOVES_THAT_WRITE:
                    kind = "move_branch how=%s" % how[0].value
            else:
                words = _strs(n)
                if words and _gitish(n, words):
                    kind = _rewrite_kind(words)
        elif (
            isinstance(n, ast.Assign)
            and isinstance(n.value, ast.List)
            and n.value.elts
            and isinstance(n.value.elts[0], ast.Constant)
            and n.value.elts[0].value in REWRITE_VERBS
        ):
            kind = "git %s (argv list)" % n.value.elts[0].value
        elif (
            isinstance(n, ast.Constant)
            and isinstance(n.value, str)
            and id(n) not in docs
            and key in gitutil.SHELL_GIT
        ):
            m = _SHELL_REWRITE.search(n.value)
            if m:
                kind = "shell git " + m.group(1).split()[0]
        if kind:
            found.setdefault(key, set()).add(kind)
    return found


def shell_git(top: pathlib.Path = ROOT) -> dict:
    """``{"<file>::<function>": [first string]}``: every string outside a
    docstring that holds a git command."""
    found: dict = {}
    for rel, fn, n, docs in _walk(top):
        if (
            isinstance(n, ast.Constant)
            and isinstance(n.value, str)
            and id(n) not in docs
            and _SHELL_GIT.search(n.value)
        ):
            found.setdefault("%s::%s" % (rel, fn), []).append(n.value)
    return found


#: Strings that only NAME a git command, in words shown to a person or an
#: agent (messages, prompts, labels): MindFlock never runs them. A string
#: with a git command in neither this list nor gitutil.SHELL_GIT fails.
SHELL_WORDS = {
    "backend/cli_leftovers.py::forget_body",
    "backend/doctor.py::_check_git_windows",
    "backend/doctor.py::check_git",
    "backend/gitutil.py::<module>",
    "backend/mcp/gitlocal.py::merge_branch",
    "backend/mcp/runs.py::RunTools.report_integrated",
    "backend/mcp/ship.py::ShipTools._ship_session",
    "backend/mcp/tools.py::Toolbox._delete_guard",
    "backend/mcp/tools.py::Toolbox.spawn_session",
    "backend/providers/_tool_hook_src.py::_mf_breach_reason",
    "backend/session/git/worktree.py::resolve_worktree_paths",
    "backend/session/git/worktree_ops.py::_registered_elsewhere",
    "backend/session/instance.py::Instance.GetGitWorktree",
    "backend/session/instance.py::Instance.Kill",
    "backend/session/instance.py::Instance.MoveWorkspace",
    "backend/session/instance.py::Instance.Resume",
    "backend/session/instance.py::Instance._create_first_time_worktree",
    "backend/session/instance.py::Instance._start",
    "backend/session/instance.py::_move_folder",
    "backend/session/preflight.py::repo_issues",
    "backend/ticket_ingestion/cache_refresher.py::CacheRefresher._ensure_workspace",
    "backend/ticket_ingestion/cache_refresher.py::CacheRefresher._sync_to_branch",
    "backend/ticket_ingestion/pr_provisioner.py::PRProvisioner._checkout_pr_head",
    "backend/ticket_ingestion/pr_provisioner.py::PRProvisioner._clone",
    "backend/ticket_ingestion/pr_provisioner.py::PRProvisioner.provision",
    "backend/ticket_ingestion/pr_provisioner.py::prepare_pr_worktree",
    "backend/ticket_ingestion/pr_runner.py::_build_prompt",
    "backend/ticket_ingestion/pr_runner.py::_reply_all_prompt",
    "backend/ticket_ingestion/pr_runner.py::build_consolidated_pr_prompt",
    "backend/ticket_ingestion/provisioner.py::EnvironmentProvisioner._git_checkout",
    "backend/uninstall.py::remove_session_worktree",
    "backend/web/core/autopilot.py::failure_note",
    "backend/web/core/commit_message.py::build_prompt",
    "backend/web/core/dev_update.py::attach_plan",
    "backend/web/core/dev_update.py::move_back",
    "backend/web/core/dev_update.py::why_not_sentence",
    "backend/web/core/epic_start.py::build_lead_prompt",
    "backend/web/core/finished_tidy.py::<module>",
    "backend/web/core/finished_tidy.py::_bring_back_locked",
    "backend/web/core/fleet_update.py::<module>",
    "backend/web/core/fleet_update.py::_update_member",
    "backend/web/core/flight_kinds/checkpoint.py::rewind",
    "backend/web/core/flight_kinds/sync.py::_judge",
    "backend/web/core/flight_kinds/sync.py::_start",
    "backend/web/core/git_merge.py::commit_paths",
    "backend/web/core/git_merge.py::merge_into",
    "backend/web/core/git_merge.py::merge_into._put_back",
    "backend/web/core/holding.py::<module>",
    "backend/web/core/holding.py::_kept_rows",
    "backend/web/core/holding.py::keep_worktree",
    "backend/web/core/made_by_us.py::<module>",
    "backend/web/core/placement_handoff.py::apply_patch",
    "backend/web/core/pr_review.py::_self_review_prompt",
    "backend/web/core/project_pick.py::_git_words",
    "backend/web/core/send_session.py::find_repo",
    "backend/web/core/send_session.py::push",
    "backend/web/core/session_bundle.py::_export.commit_tree",
    "backend/web/core/shared_branch.py::fetch",
    "backend/web/core/shared_branch.py::rebase_remote",
    "backend/web/core/team_runs.py::<module>",
    "backend/web/core/team_runs.py::_merge_blocker",
    "backend/web/core/test_plans.py::<module>",
    "backend/web/core/test_plans.py::build_run_prompt",
    "backend/web/core/test_plans_driver.py::_prepare_verify_checkout",
    "backend/web/core/voice_assistant.py::build_system_prompt",
    "backend/web/core/worker_order_driver.py::_carry",
    "backend/web/core/worktree_gc.py::_fetch_bases",
    "backend/web/core/worktree_gc.py::_nested_refusal",
    "backend/web/core/worktree_gc.py::remove_one",
    "backend/web/core/worktree_gc.py::save_work",
    "backend/web/core/worktree_gc.py::unchecked_why",
}


def test_every_rewrite_has_its_keep_in_the_table():
    found = rewriters()
    from backend.web.core import holding

    missing = sorted(
        "%s %s" % (k, sorted(v)) for k, v in found.items() if k not in holding.REWRITES
    )
    assert not missing, (
        "a git that writes the working tree from commits, not in "
        "holding.REWRITES with its keep (keep_rewrite first, or why none is "
        "needed): %s" % missing
    )
    stale = sorted(k for k in holding.REWRITES if k not in found)
    assert not stale, "listed in holding.REWRITES but runs no such git now: %s" % stale
    for key, why in holding.REWRITES.items():
        assert why and len(why) > 20, key


def _source(key: str) -> str:
    rel, fn = key.split("::")
    tree = ast.parse((ROOT / rel).read_text(encoding="utf-8"))
    want = fn.split(".")

    def find(node, path):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if ch.name == path[0]:
                    return ch if len(path) == 1 else find(ch, path[1:])
        return None

    node = find(tree, want)
    assert node is not None, key
    for n in ast.walk(node):  # its words about itself are not what it does
        body = getattr(n, "body", None)
        if (
            isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
            and body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
        ):
            n.body = body[1:] or [ast.Pass()]
    return ast.unparse(node)


def test_each_site_the_table_says_keeps_keeps():
    """A site said to keep calls the keep (the one that says
    "keep_rewrite" calls it; "put_back_kept" too)."""
    from backend.web.core import holding

    for key, why in holding.REWRITES.items():
        src = _source(key)
        if why.startswith("keep_rewrite"):
            assert "keep_rewrite(" in src, key
        if "put_back_kept" in why:
            assert "put_back_kept(" in src, key
        if why.startswith("keep_worktree"):
            assert "keep_worktree" in src, key
    # Started only after the keep: the Sync step's job and the update script.
    assert "keep_rewrite(" in _source("backend/web/core/flight_kinds/sync.py::_start")
    assert "keep_rewrite(" in _source(
        "backend/web/core/self_update.py::start_dev_update"
    )


def test_the_rewrite_scan_finds_each_kind(tmp_path):
    (tmp_path / "backend").mkdir()
    (tmp_path / "backend" / "m.py").write_text(
        "import subprocess, asyncio\n"
        "def a(d):\n    subprocess.run(['git', '-C', d, 'pull', '--rebase'])\n"
        "def b(d):\n    _git(d, 'merge', '--ff-only', 'x')\n"
        "def c(d):\n    holding.move_branch(d, 'b', 'x', 'w', how='reset-hard')\n"
        "async def e(d):\n    await asyncio.to_thread(holding.move_branch, d, 'b', 'x', 'w', how='checkout')\n"
        "def f(d):\n    args = ['rebase', 'x']\n    _git(d, *args)\n"
        "def g(d):\n    run(['git', 'stash', 'apply'])\n"
        "def ok(d):\n    _git(d, 'merge-base', 'a', 'b')\n    _git(d, 'stash', 'list')\n"
        "    holding.move_branch(d, 'b', 'x', 'w', how='ref')\n"
        "    _git(d, 'checkout', '-b', 'new')\n",
        encoding="utf-8",
    )
    got = rewriters(tmp_path)
    assert {k.split("::")[1] for k in got} == set("abcefg")


def test_every_shell_git_string_is_pinned_the_persons_or_words():
    found = shell_git()
    unknown = sorted(
        k for k in found if k not in gitutil.SHELL_GIT and k not in SHELL_WORDS
    )
    assert not unknown, (
        "a string with a git command in neither gitutil.SHELL_GIT (run: pinned "
        "or the person's own) nor SHELL_WORDS (words only): %s"
        % [(k, found[k][0][:60]) for k in unknown]
    )
    stale = sorted(
        k for k in list(gitutil.SHELL_GIT) + list(SHELL_WORDS) if k not in found
    )
    assert not stale, "listed but holds no git command now: %s" % stale
    assert not set(gitutil.SHELL_GIT) & SHELL_WORDS
    for key, why in gitutil.SHELL_GIT.items():
        assert why.startswith(("pinned:", "the person's own:")), key


def test_each_pinned_shell_fetch_says_no_prune_and_each_push_names_its_refspec():
    for key, why in gitutil.SHELL_GIT.items():
        if not why.startswith("pinned:"):
            continue
        for text in shell_git().get(key, []):
            for m in re.finditer(r"\bgit\s+(?:-c\s+\S+\s+)*(fetch|pull)\b[^\n]*", text):
                assert "--no-prune" in m.group(0), (key, m.group(0))
            for m in re.finditer(r"\bgit\s+push\b[^\n]*", text):
                line = m.group(0)
                assert (
                    "--no-follow-tags" in line and "--recurse-submodules=no" in line
                ), line
                words = [w for w in line.split()[2:] if not w.startswith("-")]
                assert len(words) >= 2, line  # a remote and a refspec


def test_every_push_mindflock_runs_names_its_remote_and_refspec():
    """push.default, remote.pushDefault, push.autoSetupRemote and
    remote.<name>.push only matter to a push that names no refspec."""
    seen = 0
    for rel, fn, n, _docs in _walk():
        if not isinstance(n, ast.Call):
            continue
        words = _strs(n)
        if (
            "push" not in words
            or not _gitish(n, words)
            or "git" not in words
            and not re.search(r"git", ast.unparse(n.func), re.I)
        ):
            continue
        rest = words[words.index("push") + 1 :]
        named = [w for w in rest if not w.startswith("-")]
        dynamic = any(isinstance(a, ast.Starred) for a in n.args) or any(
            isinstance(e, ast.Starred)
            for a in n.args
            if isinstance(a, (ast.List, ast.Tuple))
            for e in a.elts
        )
        # A remote given as a literal and at least one refspec (a literal or
        # a variable after it: the branch, HEAD:refs/heads/<b>, --delete <b>).
        args = [a for a in n.args]
        n_after = 0
        flat = []
        for a in args:
            flat += a.elts if isinstance(a, (ast.List, ast.Tuple)) else [a]
        i = next(
            (
                j
                for j, e in enumerate(flat)
                if isinstance(e, ast.Constant) and e.value == "push"
            ),
            None,
        )
        if i is None:
            continue
        after = [
            e
            for e in flat[i + 1 :]
            if not (isinstance(e, ast.Constant) and str(e.value).startswith("-"))
        ]
        n_after = len(after)
        seen += 1
        assert (
            n_after >= 2 or dynamic
        ), "%s::%s pushes without naming remote and refspec: %s" % (rel, fn, words)
        assert named or n_after >= 2, (rel, fn)
    assert seen >= 4


def test_every_run_shell_caller_says_whose_its_command_is():
    from backend.web.core import flight_driver

    callers = set()
    for rel, fn, n, _docs in _walk():
        if (
            isinstance(n, ast.Call)
            and ast.unparse(n.func).split(".")[-1] == "run_shell"
        ):
            callers.add("%s::%s" % (rel, fn))
    assert callers == set(flight_driver.RUN_SHELL), callers ^ set(
        flight_driver.RUN_SHELL
    )
    for key, why in flight_driver.RUN_SHELL.items():
        src = _source(key)
        if why.startswith("pinned"):
            assert "pin_env()" in src, key
        else:
            assert "pin_env" not in src, key  # the person's own: their config


# --------------------------------------------------------------------------- #
# A2-3: the pins
# --------------------------------------------------------------------------- #
def test_the_rebase_and_push_settings_are_pinned():
    pins = {k: v for k, v, _w in gitutil.SAFE_CONFIG}
    assert pins["rebase.updateRefs"] == "false"
    assert pins["rebase.forkPoint"] == "false"
    assert pins["push.followTags"] == "false"
    assert pins["push.recurseSubmodules"] == "no"
    looked = " ".join(k for k, _w in gitutil.NOT_PINNED)
    for key in (
        "rebase.autoSquash",
        "fetch.fsckObjects",
        "branch.autoSetupRebase",
        "push.default",
        "remote.pushDefault",
        "push.autoSetupRemote",
    ):
        assert key in looked, key
    doc = (ROOT / "docs" / "configuration.md").read_text(encoding="utf-8")
    for key, _w in gitutil.NOT_PINNED:
        assert key.split(",")[0].split(" (")[0] in doc, key


# --------------------------------------------------------------------------- #
# Real git
# --------------------------------------------------------------------------- #
def _git(cwd, *args, check=True, env=None, input=None):
    cp = subprocess.run(
        ["git", "-C", str(cwd), *args],
        capture_output=True,
        text=True,
        env=env,
        input=input,
    )
    if check and cp.returncode != 0:
        raise AssertionError("git %s: %s" % (" ".join(args), cp.stderr))
    return cp.stdout.strip()


MINE = "TOKEN=the-persons-own\n"


@pytest.fixture
def world(tmp_path, monkeypatch):
    home = tmp_path / "home"
    home.mkdir()
    gcfg = tmp_path / "gitconfig"
    gcfg.write_text(
        "[user]\n\tname = t\n\temail = t@example.com\n[init]\n\tdefaultBranch = main\n"
    )
    monkeypatch.setenv("MINDFLOCK_HOME", str(home))
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(gcfg))
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    for k in ("GIT_CONFIG_COUNT", "GIT_CONFIG_PARAMETERS", "TMUX", "TMUX_PANE"):
        monkeypatch.delenv(k, raising=False)
    origin = tmp_path / "origin"
    origin.mkdir()
    _git(origin, "init", "-q", "-b", "main")
    _git(origin, "config", "receive.denyCurrentBranch", "ignore")
    (origin / "a.txt").write_text("a\n")
    (origin / ".gitignore").write_text(".env\n")
    _git(origin, "add", ".")
    _git(origin, "commit", "-q", "-m", "init")
    work = tmp_path / "work"
    subprocess.run(["git", "clone", "-q", str(origin), str(work)], check=True)
    return {"tmp": tmp_path, "gcfg": gcfg, "origin": origin, "work": work}


def _branch_tracks_env(repo, branch, conflict=False, base="main"):
    """On ``repo``, ``branch`` (made from ``base``) force-adds a .env; back
    on main after."""
    _git(repo, "checkout", "-q", "-B", branch, base)
    (repo / ".env").write_text("TOKEN=\n")
    _git(repo, "add", "-f", ".env")
    if conflict:
        (repo / "a.txt").write_text("theirs\n")
        _git(repo, "add", "a.txt")
    _git(repo, "commit", "-q", "-m", "a .env template")
    _git(repo, "checkout", "-q", "main")


def _origin_main_is(w, branch):
    o = w["origin"]
    _git(o, "update-ref", "refs/heads/main", _git(o, "rev-parse", branch))


def _kept(repo, text) -> bool:
    blob = _git(repo, "hash-object", "--stdin", input=text)
    objs = _git(repo, "rev-list", "--all", "--objects")
    return any(line.split(" ")[0] == blob for line in objs.splitlines())


def test_keep_rewrite_names_the_ignored_file_and_put_back_restores_it(world):
    from backend.web.core import holding

    work = world["work"]
    (work / ".env").write_text(MINE)
    _branch_tracks_env(world["origin"], "tpl")
    _git(work, "fetch", "-q", "origin")
    tip = _git(work, "rev-parse", "origin/tpl")
    kept = holding.keep_rewrite(str(work), "merge", "w", [tip])
    assert kept["why"] == "" and kept["ref"].startswith("refs/mindflock/kept/merge-")
    assert kept["ignored"] == [".env"]
    assert ".env" in kept["words"][0] and "Commits kept" in kept["words"][0]
    os.unlink(work / ".env")
    (work / "a.txt").write_text("changed\n")
    put, still = holding.put_back_kept(str(work), kept["ref"])
    assert sorted(put) == [".env", "a.txt"] and still == []
    assert (work / ".env").read_text() == MINE
    assert (work / "a.txt").read_text() == "a\n"
    assert _git(work, "status", "--porcelain") == ""  # the index untouched


def test_put_back_says_what_it_could_not_put_back(world):
    from backend.web.core import holding

    work = world["work"]
    (work / ".env").write_text(MINE)
    _branch_tracks_env(world["origin"], "tpl")
    _git(work, "fetch", "-q", "origin")
    kept = holding.keep_rewrite(
        str(work), "merge", "w", [_git(work, "rev-parse", "origin/tpl")]
    )
    os.unlink(work / ".env")
    (work / ".env").mkdir()
    (work / ".env" / "x").write_text("in the way\n")
    put, still = holding.put_back_kept(str(work), kept["ref"])
    assert ".env" in still and put == []


def test_nothing_to_keep_makes_no_keep(world):
    from backend.web.core import holding

    work = world["work"]
    out = holding.keep_rewrite(
        str(work), "merge", "w", [_git(work, "rev-parse", "HEAD")]
    )
    assert out == {"ref": "", "why": "", "words": [], "ignored": []}
    assert holding.put_back_kept(str(work), "") == ([], [])


def test_a_keep_that_cannot_be_made_refuses_the_rebase(world, monkeypatch):
    from backend.web.core import holding, shared_branch

    work = world["work"]
    (work / ".env").write_text(MINE)
    (work / "b.txt").write_text("b\n")
    _git(work, "add", "b.txt")
    _git(work, "commit", "-q", "-m", "mine")
    _branch_tracks_env(world["origin"], "main2")
    _origin_main_is(world, "main2")
    head = _git(work, "rev-parse", "HEAD")
    monkeypatch.setattr(holding, "keep_worktree", lambda *a, **k: ("", "disk full"))
    status, body = shared_branch.rebase_remote(str(work), "origin", "main")
    assert status == 409 and "nothing was changed" in body["error"]
    assert "disk full" in body["error"]
    assert _git(work, "rev-parse", "HEAD") == head
    assert (work / ".env").read_text() == MINE


def test_rebase_and_push_names_its_keep_and_what_it_put_back(world):
    from backend.web.core import shared_branch

    work = world["work"]
    (work / ".env").write_text(MINE)
    (work / "a.txt").write_text("mine\n")
    _git(work, "commit", "-q", "-am", "mine")
    _branch_tracks_env(world["origin"], "main2", conflict=True)
    _origin_main_is(world, "main2")
    status, body = shared_branch.rebase_remote(str(work), "origin", "main")
    assert status == 409
    assert "nothing changed" in body["error"]
    assert body["put_back"] == [".env"]
    assert "put back .env" in body["error"]
    assert body["kept"].startswith("refs/mindflock/kept/rebase-remote-")
    assert any(".env" in w for w in body["kept_words"])
    assert (work / ".env").read_text() == MINE


def test_rebase_and_push_never_says_nothing_changed_when_it_did(world, monkeypatch):
    from backend.web.core import holding, shared_branch

    work = world["work"]
    (work / ".env").write_text(MINE)
    (work / "a.txt").write_text("mine\n")
    _git(work, "commit", "-q", "-am", "mine")
    _branch_tracks_env(world["origin"], "main2", conflict=True)
    _origin_main_is(world, "main2")
    monkeypatch.setattr(holding, "put_back_kept", lambda *a, **k: ([], [".env"]))
    status, body = shared_branch.rebase_remote(str(work), "origin", "main")
    assert status == 409
    assert "nothing changed" not in body["error"]
    assert ".env is not as before" in body["error"]
    assert body["kept"] in body["error"] and body["changed"] == [".env"]


def test_the_lead_merge_keeps_and_puts_back(world):
    from backend.web.core import git_merge

    work = world["work"]
    (work / ".env").write_text(MINE)
    (work / "a.txt").write_text("mine\n")
    _git(work, "commit", "-q", "-am", "the lead's")
    _branch_tracks_env(work, "piece", conflict=True, base="HEAD~1")
    (work / ".env").write_text(MINE)  # the helper's checkout wrote over it
    res = git_merge.merge_into(str(work), "piece")
    assert res["result"] == "conflict", res
    assert res["kept"].startswith("refs/mindflock/kept/merge-")
    assert res.get("put_back") == [".env"] and "changed" not in res
    assert (work / ".env").read_text() == MINE
    _branch_tracks_env(work, "clean", base="main")
    (work / ".env").write_text(MINE)
    res = git_merge.merge_into(str(work), "clean")
    assert res["result"] == "clean", res
    assert _kept(work, MINE) and any(".env" in w for w in res["kept_words"])


def test_a_lead_merge_that_cannot_keep_refuses(world, monkeypatch):
    from backend.web.core import git_merge, holding

    work = world["work"]
    (work / ".env").write_text(MINE)
    _branch_tracks_env(work, "piece", base="HEAD")
    (work / ".env").write_text(MINE)
    head = _git(work, "rev-parse", "HEAD")
    monkeypatch.setattr(holding, "keep_worktree", lambda *a, **k: ("", "no room"))
    res = git_merge.merge_into(str(work), "piece")
    assert res["result"] == "refused" and "nothing was changed" in res["error"]
    assert _git(work, "rev-parse", "HEAD") == head
    assert (work / ".env").read_text() == MINE


def test_the_mcp_merge_keeps_and_puts_back(world):
    from backend.mcp import gitlocal

    work = world["work"]
    (work / ".env").write_text(MINE)
    (work / "a.txt").write_text("mine\n")
    _git(work, "commit", "-q", "-am", "mine")
    _branch_tracks_env(work, "worker", conflict=True, base="HEAD~1")
    (work / ".env").write_text(MINE)
    why = gitlocal.merge_branch(str(work), "worker")
    assert why and why.startswith("merge conflict in a.txt")
    assert "not as before" not in why
    assert (work / ".env").read_text() == MINE
    assert _kept(work, MINE)


def test_the_mcp_merge_refuses_without_a_keep(world, monkeypatch):
    from backend.mcp import gitlocal
    from backend.web.core import holding

    work = world["work"]
    (work / ".env").write_text(MINE)
    _branch_tracks_env(work, "worker", base="HEAD")
    (work / ".env").write_text(MINE)
    monkeypatch.setattr(holding, "keep_worktree", lambda *a, **k: ("", "no room"))
    why = gitlocal.merge_branch(str(work), "worker")
    assert "couldn't be kept" in why and "nothing changed" in why
    assert (work / ".env").read_text() == MINE


def test_the_sync_step_names_its_keep_and_refuses_without_one(world, monkeypatch):
    from backend.providers import tree_guard
    from backend.web.core import flight_driver, holding
    from backend.web.core.flight_kinds import StepFailed, sync

    work = world["work"]
    _git(work, "checkout", "-q", "-b", "feature")
    (work / ".env").write_text(MINE)
    _branch_tracks_env(world["origin"], "main2")
    _origin_main_is(world, "main2")
    ran = []
    monkeypatch.setattr(flight_driver, "worktree_of", lambda f: str(work))
    monkeypatch.setattr(flight_driver, "run_shell", lambda *a, **k: ran.append((a, k)))
    monkeypatch.setattr(tree_guard, "untrusted", lambda **_k: False)
    flight = {"id": "f", "session": "s"}
    step = {"id": "st", "config": {"with": "main", "how": "rebase", "fetch": True}}
    detail = sync._start(flight, step)
    assert detail["kept"].startswith("refs/mindflock/kept/sync-")
    assert any(".env" in w for w in detail["kept_words"])
    env = ran[0][1]["env_extra"]
    assert env["GIT_CONFIG_COUNT"] == str(len(gitutil.SAFE_CONFIG))
    assert "fetch" not in ran[0][0][2]  # fetched before the keep, not in the job
    monkeypatch.setattr(holding, "keep_worktree", lambda *a, **k: ("", "no room"))
    ran.clear()
    with pytest.raises(StepFailed) as err:
        sync._start(flight, step)
    assert "nothing was changed" in str(err.value) and not ran


def test_the_dev_update_keeps_before_it_writes_the_script(world, monkeypatch):
    from backend.web.core import dev_update, self_update

    work = world["work"]
    (work / ".env").write_text(MINE)
    _branch_tracks_env(world["origin"], "main2")
    _origin_main_is(world, "main2")
    _git(work, "fetch", "-q", "origin")
    target = _git(work, "rev-parse", "origin/main")
    st = {
        "checkout": str(work),
        "can_update": True,
        "behind": 1,
        "target": target,
        "head": _git(work, "rev-parse", "HEAD"),
        "branch": "main",
        "remote": "origin",
    }
    monkeypatch.setattr(dev_update, "status", lambda *a, **k: st)
    monkeypatch.setattr(self_update, "running", lambda: False)
    monkeypatch.setattr(self_update, "_state_dir", lambda: world["tmp"] / "state")
    spawned = []
    monkeypatch.setattr(
        self_update, "_spawn", lambda p, f: spawned.append(f) or {"ok": True}
    )
    monkeypatch.setattr(self_update, "_health_url", lambda: "http://127.0.0.1:1/")
    monkeypatch.setattr(self_update, "_relaunch_command", lambda: ["true"])
    out = self_update.start_dev_update()
    assert out == {"ok": True}
    assert spawned[0]["kept"].startswith("refs/mindflock/kept/update-")
    assert _kept(work, MINE)
    import backend.web.core.holding as holding

    monkeypatch.setattr(holding, "keep_worktree", lambda *a, **k: ("", "no room"))
    spawned.clear()
    out = self_update.start_dev_update()
    assert out["ok"] is False and "nothing was changed" in out["error"]
    assert not spawned


def test_mindflock_update_keeps_before_its_fast_forward(world, monkeypatch):
    from backend.web.core import dev_update

    work = world["work"]
    (work / ".env").write_text(MINE)
    _branch_tracks_env(world["origin"], "main2")
    _origin_main_is(world, "main2")
    _git(work, "fetch", "-q", "origin")
    st = {
        "checkout": str(work),
        "can_update": True,
        "target": _git(work, "rev-parse", "origin/main"),
        "head": _git(work, "rev-parse", "HEAD"),
        "remote": "origin",
    }
    monkeypatch.setattr(dev_update, "refresh_command", lambda c: None)
    ok, why = dev_update.apply_here(st)
    assert ok, why
    assert (work / ".env").read_text() == "TOKEN=\n" and _kept(work, MINE)


def test_the_update_script_pins_its_git_but_exports_nothing(world):
    """The script's git sees the pins; what it starts afterwards (the
    restarted server) doesn't inherit them."""
    from backend.web.core import dev_update

    with open(world["gcfg"], "a") as f:
        f.write("[rebase]\n\tupdateRefs = true\n[submodule]\n\trecurse = true\n")
    lines = dev_update.install_lines(
        {"checkout": str(world["work"]), "branch": "main", "remote": "origin"}, None
    )
    assert lines[0] == gitutil.shell_git_fn()
    assert any("git fetch --no-prune --quiet" in ln for ln in lines)
    script = "\n".join(
        [
            gitutil.shell_git_fn(),
            "cd %s" % world["work"],
            "git config --get rebase.updateRefs",
            "git config --get submodule.recurse",
            'env | grep -cE "^GIT_CONFIG_(COUNT|KEY|VALUE|PARAMETERS)" || true',
        ]
    )
    out = subprocess.run(
        ["/bin/sh", "-c", script], capture_output=True, text=True
    ).stdout.split()
    assert out == ["false", "false", "0"]
    assert dev_update.rollback_lines(None)[0] == gitutil.shell_git_fn()


def test_pin_env_is_only_what_safe_env_adds():
    base = {
        "PATH": "/bin",
        "GIT_CONFIG_COUNT": "1",
        "GIT_CONFIG_KEY_0": "a.b",
        "GIT_CONFIG_VALUE_0": "c",
    }
    got = gitutil.pin_env(base)
    assert "PATH" not in got and "GIT_CONFIG_KEY_0" not in got
    assert got["GIT_CONFIG_COUNT"] == str(1 + len(gitutil.SAFE_CONFIG))
    assert got["GIT_CONFIG_KEY_1"] == "submodule.recurse"
    assert {**base, **got} == gitutil.safe_env(base)


def test_a_persons_own_shell_step_keeps_their_git_config():
    """A Command step's line is the person's: run_shell adds no pins."""
    src = _source("backend/web/core/flight_driver.py::run_shell")
    assert "safe_env" not in src and "pin_env()" not in src
