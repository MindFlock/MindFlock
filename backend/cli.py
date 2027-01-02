"""The ``mindflock`` console entry point.

Installed via ``[project.scripts]``::

    mindflock                     # serve (localhost only, port 8765)
    mindflock serve tailscale     # serve on the tailnet (phone access)
    mindflock serve --port 9000   # custom port
    mindflock serve --setup       # …run the guided setup first, then serve
    mindflock init                # the three steps: tools, agent sign-in, project folder
    mindflock init --yes          # …taking every default, for scripts
    mindflock doctor              # dependency preflight (exit 1 on failures)
    mindflock doctor --all        # …listing the optional checks too
    mindflock wsl-drive [install|repair|remove]  # WSL: remount a Windows drive that stopped answering
    mindflock doctor --fix        # …and offer to run each fix command

    mindflock new [REPO_PATH] -p "…"   # create a session on a running server
    mindflock ls                  # list sessions (table or --json)
    mindflock accounts            # list auth profiles (Claude accounts, OpenRouter keys)
    mindflock accounts add work   # …add one; `login work` authenticates it
    mindflock accounts use work   # …make it the default for new sessions
    mindflock attach TITLE        # tmux attach to a session's terminal
    mindflock close TITLE... [--yes]   # close sessions (agent stops; worktree + branch kept)
    mindflock delete TITLE... [--yes]  # …and put the worktree away in Left over, drop the branch (asks y/N)
    mindflock rm [--wipe] TITLE...     # alias: rm = close, rm --wipe = delete
    mindflock pause TITLE...      # stop the agent; the session stays in the sidebar
    mindflock resume TITLE...     # get an agent going again: paused, closed or held closed
    mindflock open TITLE          # open the session workspace in the IDE
    mindflock events [--follow]   # print the /api/events stream
    mindflock msg TITLE "text…"   # message a session's agent (typed in when idle)
    mindflock msg A B -- "text…"  # …several sessions: "2 of 2 sessions got it"
    mindflock logs NAME [-n N] [--follow] [--since 10m]  # its terminal as text
    mindflock diff NAME [--stat] [FILE...]   # its changes against its base branch
    mindflock wait NAME... [--for asks|review|idle|landed|any] [--timeout 30m]
    mindflock answer NAME yes|no [--note TEXT] [--pick N] [--yes]  # its card's button
    mindflock inbox TITLE [--all] # read a session's messages (doesn't mark them read)

    mindflock flights             # routes running (saved route, subject, session, stop)
    mindflock flights --all       # …and every finished one
    mindflock flight plans        # the saved routes (scheduled ones say when next)
    mindflock flight start ROUTE [--repo PATH] [--title SESSION]  # run one (id or name)
    mindflock flight export [ROUTE…] [-o FILE]  # saved routes into a file to hand to someone
    mindflock flight import FILE|URL  # add the routes of a route file (or a link to one)
    mindflock flight done ROUTE   # tick off the stop it waits on you at (skip / cancel too)
    mindflock flight retry ROUTE  # run a halted stop again (resume = carry on, pause, jump ROUTE STOP)
    mindflock flight again ROUTE [--at STOP]  # run an ended route again, from where it stopped

    mindflock peer status         # peer links: pair-code with another MindFlock user
    mindflock peer invite         # …make a one-time invite link + code (you listen)
    mindflock peer join CODE      # …pair using their link or code (you dial)
    mindflock peer revoke ID      # …cancel an unused invite
    mindflock peer share LINK REPO [--branch B] [--program P]   # share ONE folder
    mindflock peer export LINK TARGET_REPO peer/BRANCH          # bring work home

    mindflock devices             # your computers (settings follow you between them)
    mindflock devices add         # …one-time code for a new computer
    mindflock devices join DEV [CODE]  # …join DEV's group (no code = ask, wait for approval)
    mindflock devices cancel      # …stop asking to join
    mindflock devices approve DEV # …let a computer that asked join (deny DEV refuses)
    mindflock devices remove DEV  # …take one out (the rest get a new key); leave = this one
    mindflock devices bootstrap   # …one line that installs + joins a brand-new computer
    mindflock devices update      # …update every one of them, one at a time (this one last)

    mindflock settings list [--changed] [--section S]  # every setting by id, with its value
    mindflock settings get ID     # …one setting's value (set ID VALUE, reset ID)

    mindflock update              # update this MindFlock (a release, or a checkout's branch) and restart
    mindflock update --check      # …only say what would happen and why
    mindflock update --auto on    # …install new versions by themselves (ask / off)
    mindflock restart             # restart the running server (onto what is installed)

    mindflock slot -- CMD ...     # run a heavy command once a machine-wide slot is free

    mindflock mcp                 # MCP stdio server (lets agents reach other sessions)
    mindflock mcp --print-config  # …the snippets to register it in Claude/Codex

    mindflock uninstall          # undo MindFlock's writes to your repos
    mindflock uninstall --purge   # …and delete ~/.mindflock[-assistant] too

``serve`` delegates to :func:`backend.web.run.main` (the same code path as
``./backend/web/run.sh``); ``doctor`` runs the same checks as
``GET /api/doctor`` and prints them with per-platform fixes; ``init``
(:mod:`backend.init_wizard`) walks a brand-new user through those checks, offers
the doctor's own fix commands, and remembers the repo they pick — none of the
three needs a running server. The session
commands (J1) are thin clients over a *running* server's HTTP API — discovery
order is ``--host``/``--port`` → ``MINDFLOCK_HOST``/``MINDFLOCK_PORT`` →
probe 127.0.0.1:8765 → the ports local MindFlock server processes listen on
(see :mod:`backend.client`). They never spawn an
engine of their own, so the terminal and the web UI stay one system.

``mcp`` runs the MindFlock MCP stdio server (:mod:`backend.mcp`) in this
process — the same server MindFlock attaches to Claude/Codex sessions — and
speaks only MCP on stdout; ``--print-config`` prints how to register it with
your own client instead. ``msg``/``inbox`` are the human side of the same
mailbox: a message sent from the terminal carries ``from: ""`` (outside the
flock).
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import time
import urllib.parse
from typing import TYPE_CHECKING, Callable, Dict, List, Optional, TextIO, Tuple

from backend import __version__, client
from backend import words as _words

if TYPE_CHECKING:
    from backend.doctor import Check

__all__ = ["main", "print_checks"]

# Terminal glyph per doctor status (see backend.doctor for the semantics).
_GLYPHS = {"ok": "✓", "info": "-", "warn": "!", "fail": "✗"}

#: How long `mindflock new` waits for the session to leave "loading".
_NEW_WAIT_S = 15.0
_NEW_POLL_S = 1.0


def _start_anyway_arg(p: argparse.ArgumentParser) -> None:
    """``--start-anyway``: a person's start past the server's memory confirm
    (the app's Start anyway; the request's ``start_anyway: true``)."""
    p.add_argument(
        "--start-anyway",
        action="store_true",
        dest="start_anyway",
        help="start the agent even while memory is low (the server otherwise "
        "refuses with a memory warning)",
    )


def _start_body(args: argparse.Namespace) -> Optional[dict]:
    """The request body that carries ``--start-anyway`` (None without it, so
    the call is sent exactly as before)."""
    return {"start_anyway": True} if getattr(args, "start_anyway", False) else None


def _api_error_text(err: "client.ClientError") -> str:
    """An API error in this CLI's words: the memory confirm's 409 names
    ``--start-anyway`` instead of the request field."""
    payload = getattr(err, "payload", None)
    if isinstance(payload, dict) and payload.get("memory_confirm") is True:
        msg = str(payload.get("message") or "").strip() or "Memory is low."
        return "%s Run it again with --start-anyway to start it regardless." % msg
    return str(getattr(err, "message", "") or err)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="mindflock",
        usage="mindflock [-h] [--version] COMMAND ...",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="New here? Run mindflock init",
    )
    parser.add_argument(
        "--version", action="version", version=f"%(prog)s {__version__}"
    )
    # help=SUPPRESS: argparse's own flat, brace-listed table is replaced by the
    # grouped one _command_groups() writes into the description below.
    # prog: a command's own usage line starts "mindflock new", not the top
    # usage line above with the command's name after it.
    sub = parser.add_subparsers(
        dest="command", metavar="COMMAND", help=argparse.SUPPRESS, prog="mindflock"
    )

    serve = sub.add_parser(
        "serve",
        help="start MindFlock (the default command), then open the address it prints in your browser",
        epilog="Run it as a login service: mindflock serve service install | status | uninstall",
    )
    serve.add_argument(
        "mode",
        nargs="?",
        default=None,
        choices=("local", "tailscale"),
        help="local = bind 127.0.0.1 (default); tailscale = also bind this node's Tailscale IPs (phone/tailnet access, auth gate on; MINDFLOCK_BIND_ALL=1 for every interface)",
    )
    serve.add_argument("--port", type=int, default=None, help="port (default 8765)")
    serve.add_argument(
        "--setup",
        action="store_true",
        help="run the guided first-run setup (see `mindflock init`) before binding the port",
    )
    serve.add_argument(
        "--github-client-id",
        default=None,
        metavar="ID",
        help="GitHub OAuth App client id (device flow enabled) for Connect GitHub; same as MINDFLOCK_GITHUB_CLIENT_ID",
    )

    init_p = sub.add_parser(
        "init",
        help="start here: all a new person needs. It picks your agent and how much it asks, a project and a first task, then starts it",
    )
    init_p.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="take every default without prompting (for scripts)",
    )
    # What install.sh ends on: the three steps + the next action, read-only.
    init_p.add_argument("--steps", action="store_true", help=argparse.SUPPRESS)

    wsl_p = sub.add_parser(
        "wsl-drive",
        help="WSL: check the Windows drive mount, and install the repair that "
        "remounts it when it stops answering",
        description=(
            "Under WSL a Windows drive (/mnt/c) can stop answering after a "
            "long uptime: every path returns an I/O error and Claude Code "
            "refuses to start. `install` adds a small root-owned script and "
            "one sudoers rule for it (asks for your password once); MindFlock "
            "then remounts the drive by itself. Does nothing off WSL."
        ),
    )
    wsl_p.add_argument(
        "action",
        nargs="?",
        default="status",
        choices=("status", "install", "repair", "remove"),
        help="status (default): is it installed, do the drives answer · "
        "install · repair: remount now if a drive is broken · remove",
    )

    doctor_p = sub.add_parser(
        "doctor",
        help="check what this computer has (git, tmux, your agent and its sign-in) and print fixes",
    )
    doctor_p.add_argument(
        "--fix",
        action="store_true",
        help="install everything missing in one go (one confirmation), then offer the sign-ins",
    )
    doctor_p.add_argument(
        "--all",
        action="store_true",
        dest="show_all",
        help="also list the optional checks (Tailscale, peer links, caches…); with --fix, offer their fixes too",
    )

    # Shared --host/--port for every command that talks to a running server.
    server_opts = argparse.ArgumentParser(add_help=False)
    server_opts.add_argument(
        "--host",
        default=None,
        help="server host (default: $MINDFLOCK_HOST or 127.0.0.1)",
    )
    server_opts.add_argument(
        "--port",
        type=int,
        default=None,
        help="server port (default: $MINDFLOCK_PORT, else 8765, else the port a "
        "running MindFlock server listens on)",
    )

    # The same two options for a NESTED subcommand (``accounts`` is the only
    # two-level group). argparse applies a subparser's defaults over whatever
    # the outer parser already stored, so re-using ``server_opts`` on both
    # levels makes ``mindflock accounts --port 9999 ls`` silently reset the
    # port to None on the way into ``ls``. SUPPRESS writes the attribute only
    # when the flag is actually typed, so either position works and the
    # innermost one wins.
    server_opts_nested = argparse.ArgumentParser(add_help=False)
    server_opts_nested.add_argument(
        "--host", default=argparse.SUPPRESS, help=argparse.SUPPRESS
    )
    server_opts_nested.add_argument(
        "--port", type=int, default=argparse.SUPPRESS, help=argparse.SUPPRESS
    )

    new = sub.add_parser(
        "new",
        parents=[server_opts],
        usage="mindflock new [options] [REPO_PATH]",
        help="start a session on the running MindFlock (project folder defaults to here)",
    )
    new.add_argument(
        "repo_path",
        nargs="?",
        default=None,
        metavar="REPO_PATH",
        help="repo folder for the session (default: current directory)",
    )
    new.add_argument(
        "-p", "--prompt", default="", help="seed prompt typed into the agent"
    )
    new.add_argument(
        "-t", "--title", default=None, help="session name (default: repo basename)"
    )
    new.add_argument(
        "--provision",
        action="store_true",
        help="run repo setup / warm test caches (provisioned mode)",
    )
    new.add_argument(
        "--in-place",
        action="store_true",
        dest="in_place",
        help="work directly in REPO_PATH, on the branch it has out, with no "
        'new worktree or branch (the app\'s "This folder directly"; a folder Put '
        "back returned)",
    )
    new.add_argument(
        "--init",
        action="store_true",
        dest="init_repo",
        help="REPO_PATH is not a git project yet: make it one first (git init "
        "and a first commit of its files), so the agent works on its own branch",
    )
    new.add_argument(
        "--strategy",
        choices=("worktree", "clone"),
        default="worktree",
        help="workspace strategy for --provision (default: worktree)",
    )
    new.add_argument(
        "--program", default="", help="agent program (default: server's default)"
    )
    new.add_argument(
        "--account",
        default="",
        metavar="ID",
        help="auth profile the session runs under (see `mindflock accounts`; "
        "'default' = the CLI's own login; unset = the app-wide default)",
    )
    _start_anyway_arg(new)
    from backend import cli_plain

    cli_plain.add_new_from(new)

    ls = sub.add_parser(
        "ls",
        parents=[server_opts],
        help="list sessions: name, state, since when, what it needs from you",
        description="List the sessions in the sidebar's order: NAME · STATE · "
        "SINCE · NEEDS (the card's short line while it waits on you), then "
        "the one count of what needs you and its groups. STATE is one of: "
        + ", ".join("%s (%s)" % (s["cli"], s["means"]) for s in _words.STATES.values())
        + ", stopped (its agent isn't signed in here: it can't start until you "
        "sign in, with mindflock attach NAME), merged (its work is merged and "
        "waits for its deploy or live check).",
    )
    ls.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="the rows as JSON for scripting, each with its `state`",
    )

    status = sub.add_parser(
        "status",
        parents=[server_opts],
        help="print the one count of what needs you and its groups (for a shell prompt)",
        description="Print the line `mindflock ls` ends with, alone: "
        '"12 need you: 5 waiting · 3 stopped · 3 to check · 1 from your list". '
        "The number is the server's (GET /api/decisions `count`), the same as "
        "every badge, the bell and the phone.",
    )
    status.add_argument(
        "--json",
        action="store_true",
        dest="as_json",
        help="{count, counts, groups} as JSON",
    )

    attach = sub.add_parser(
        "attach",
        parents=[server_opts],
        help="attach the terminal to a session's tmux (unambiguous title prefix ok)",
    )
    attach.add_argument("title", metavar="TITLE")
    _start_anyway_arg(attach)

    def _close_args(p: argparse.ArgumentParser) -> None:
        p.add_argument("title", metavar="TITLE", nargs="+")
        p.add_argument(
            "--yes",
            "-y",
            action="store_true",
            help="skip the confirmation prompt (for scripts)",
        )

    close = sub.add_parser(
        "close",
        parents=[server_opts],
        help="close sessions: stop the agent, keep the worktree and branch "
        "(they land in Recently closed)",
        description="Close one or more sessions on the running server: the "
        "agent is stopped and the session moves to Recently closed in the web "
        "UI. Its worktree and branch stay on disk and it can be reopened. "
        "TITLE may be any unambiguous prefix.",
    )
    _close_args(close)
    close.set_defaults(wipe=False)

    delete = sub.add_parser(
        "delete",
        parents=[server_opts],
        help="delete sessions: stop the agent and move the worktree to Left "
        "over (the branch goes too, unless it has commits that are nowhere else; "
        "its commits stay in the repository)",
        description="Delete one or more sessions on the running server: it "
        "ends the session and puts its folder in Left over, whole, uncommitted "
        "work and all; Reopen (`mindflock reopen TITLE`, or Recently closed) "
        "brings it all back, agent included. Put back there (or `mindflock "
        "leftovers put-back`) returns only the folder; Move to Trash there "
        "sends it to your Trash, the only step that leaves MindFlock. The branch "
        "goes too, unless it has commits that are not merged or pushed: then "
        "it stays, unless --delete-branch. Either way its commits stay in the "
        "repository, and Put back brings the branch back. Asks y/N on a "
        "terminal, and "
        "refuses without --yes when stdin is not one. TITLE may be any "
        "unambiguous prefix.",
    )
    _close_args(delete)
    delete.add_argument(
        "--delete-branch",
        action="store_true",
        help="also delete a branch whose commits are nowhere else",
    )
    delete.set_defaults(wipe=True)

    rm = sub.add_parser(
        "rm",
        parents=[server_opts],
        help="alias: `rm` = close (keep the worktree and branch, Recently "
        "closed); `rm --wipe` = delete",
        description="Alias of `close`; with --wipe, of `delete`. By default "
        "the agent is stopped and the session moves to Recently closed in the "
        "web UI: its worktree and branch stay on disk and it can be reopened. "
        "With --wipe it is `delete`: the session ends and its folder moves to "
        "Left over (Reopen brings it all back) and its branch goes "
        "unless it has commits that are nowhere else. TITLE may be any "
        "unambiguous prefix.",
    )
    _close_args(rm)
    rm.add_argument(
        "--wipe",
        action="store_true",
        help="delete instead: the session ends and its folder moves to Left "
        "over (Reopen brings it all back); asks y/N on a terminal, and refuses "
        "without --yes when stdin is not one",
    )

    pause = sub.add_parser(
        "pause",
        parents=[server_opts],
        help="pause sessions: stop the agent, keep the session in the sidebar "
        "(resume restarts it in place)",
        description="Pause one or more sessions on the running server: the "
        "agent stops, the worktree and branch stay exactly as they are, and "
        "the session stays in the sidebar (not Recently closed). `resume` "
        "restarts its agent in place. TITLE may be any unambiguous prefix.",
    )
    pause.add_argument("title", metavar="TITLE", nargs="+")

    resume = sub.add_parser(
        "resume",
        parents=[server_opts],
        help="get sessions' agents going again: resume a paused one, start "
        "one whose agent closed or is held closed",
        description="Get one or more sessions' agents going again on the "
        "running server, whatever stopped them: a paused session is resumed "
        "in its worktree, a sleeping one is woken, and one whose agent closed "
        "(or is held closed after a crash) is started (the Start button; it releases "
        "the hold). The conversation is resumed. A session that is already "
        "running is left alone. TITLE may be any unambiguous prefix.",
    )
    resume.add_argument("title", metavar="TITLE", nargs="+")
    _start_anyway_arg(resume)

    sleep_ = sub.add_parser(
        "sleep",
        parents=[server_opts],
        help="put sessions' agents to sleep now: stop the CLI and its MCP "
        "servers to free memory (opening or messaging one wakes it)",
        description="Put one or more sessions' agents to sleep on the running "
        "server: the agent CLI and its MCP servers stop, giving their memory "
        "back; the session, worktree and conversation stay. Refused while an "
        "agent is mid-turn, on a dialog, running a background job, has "
        "something queued or waiting for it, or has a terminal attached. "
        "Your next message, or `wake`, brings it back, resuming "
        "its conversation. Idle agents also fall asleep on their own after "
        "general.sleep_idle_minutes. TITLE may be any unambiguous prefix.",
    )
    sleep_.add_argument("title", metavar="TITLE", nargs="+")

    wake = sub.add_parser(
        "wake",
        parents=[server_opts],
        help="wake sleeping sessions: relaunch the agent, resuming its " "conversation",
    )
    wake.add_argument("title", metavar="TITLE", nargs="+")
    _start_anyway_arg(wake)

    rename_ = sub.add_parser(
        "rename",
        parents=[server_opts],
        help="rename a session: the new name is its title everywhere",
        description="Rename a session on the running server. The new name IS "
        "the session's title: the sidebar, tmux, its MCP identity, messages and "
        "every command use it from then on (a running agent keeps working). "
        "The worktree folder and branch keep their names. OLD may be any "
        "unambiguous prefix.",
    )
    rename_.add_argument("old", metavar="OLD")
    rename_.add_argument("new", metavar="NEW")

    send_ = sub.add_parser(
        "send",
        parents=[server_opts],
        help="send a session to another of your computers (push, start it there)",
        description="Carry a session's work to another of your computers: push "
        "its branch (never a force), start a session on COMPUTER on that same "
        "branch in its checkout of the repo, and give it a brief as its first "
        "prompt (what the session was for, its commits, its last reply, your "
        "--note). Only git and the brief travel — no logins, no chat history. "
        "Uncommitted changes are refused: commit first. TITLE may be any "
        "unambiguous prefix; COMPUTER is a name `mindflock devices` lists (its "
        "host name or its key; case and punctuation don't matter).",
    )
    send_.add_argument("title", metavar="TITLE")
    send_.add_argument("device", metavar="COMPUTER")
    send_.add_argument("--note", default="", help="what the session should do there")
    send_.add_argument(
        "--via",
        choices=("auto", "git", "bundle"),
        default="auto",
        help="auto (default): push when COMPUTER has a checkout of the repo, "
        "else carry the branch as a git bundle; git / bundle force one",
    )
    send_.add_argument(
        "--path",
        action="append",
        default=[],
        dest="paths",
        metavar="PATH",
        help="send only this repo path, as a bundle (repeatable; one folder "
        "becomes the new repository's root)",
    )

    allow_ = sub.add_parser(
        "allow-pr",
        # Hidden (help=SUPPRESS): 0.24.1's command, kept working for whoever
        # still types it, left out of the help a new person reads.
        help=argparse.SUPPRESS,
        description="0.24.1 opened someone else's pull request only after this "
        "command. 1.0 opens it by itself and holds its code until you say yes "
        "on its card in Needs you, so this allows nothing: it only says so.",
    )
    allow_.add_argument("pr", metavar="OWNER/REPO#NUMBER", nargs="?", default="")
    allow_.add_argument("--author", action="store_true", help=argparse.SUPPRESS)

    sendf_ = sub.add_parser(
        "send-files",
        parents=[server_opts],
        help="send files or folders to another of your computers' inbox",
        description="Send files or folders from a session's worktree to "
        "another of your computers over the link between your computers. They land in a new "
        "folder in that computer's inbox (<mindflock home>/inbox/<this computer>/"
        "<id>/), SHA-256 checked, never run, executable bits removed. "
        "Git-ignored files, symlinks, .git, agent config/logins and secrets "
        "(.env, keys, credentials) are left out and listed. With --note and "
        "no --to-session a session starts there in that folder with the note "
        "as its task. `mindflock devices` lists COMPUTER names.",
    )
    sendf_.add_argument("device", metavar="COMPUTER")
    sendf_.add_argument("paths", metavar="PATH", nargs="+")
    sendf_.add_argument(
        "--from",
        dest="title",
        default="",
        metavar="TITLE",
        help="the session to send from (default: the one whose folder holds "
        "the current directory)",
    )
    sendf_.add_argument("--note", default="", help="what they are for there")
    sendf_.add_argument(
        "--to-session", default="", help="a session on COMPUTER to tell what arrived"
    )
    sendf_.add_argument(
        "--include-secrets",
        action="store_true",
        help="also send .env/keys/credentials (needs transfers.allow_secrets)",
    )
    sendf_.add_argument(
        "--include-ignored",
        action="store_true",
        help="send ONE named file even though git ignores it (a built "
        "installer in a build-output folder); still inside the worktree, "
        "still no secrets, same size limits",
    )

    from backend import cli_hub as _cli_hub

    _cli_hub.add_parser(sub, server_opts)

    reopen_ = sub.add_parser(
        "reopen",
        parents=[server_opts],
        help="reopen a closed session (Recently closed) where it left off",
        description="Reopen the most recently closed session called TITLE "
        "from Recently closed: its folder and branch (back from Left over "
        "when it was put away or the session deleted), its agent resumed "
        "(`POST /api/recently-closed/{id}/reopen`). With no TITLE, lists "
        "what can be reopened.",
    )
    reopen_.add_argument("title", metavar="TITLE", nargs="?", default="")

    from backend import cli_recent

    cli_recent.add_parser(sub, server_opts)

    search_ = sub.add_parser(
        "search",
        parents=[server_opts],
        help="search past sessions' conversations (opt-in index)",
        description="Search the conversations of live and closed sessions "
        '(`GET /api/session-search`): words, a "quoted phrase", and '
        "repo:/title:/branch:/agent: filters. With --handoff KEY, print the "
        "prompt that continues result KEY in a new session instead. The index "
        "is off until a person turns it on in the app.",
    )
    search_.add_argument("query", nargs="*", metavar="QUERY")
    search_.add_argument("--limit", type=int, default=10, help="results (max 100)")
    search_.add_argument(
        "--newest", action="store_true", help="newest first instead of best match"
    )
    search_.add_argument(
        "--handoff", type=int, metavar="KEY", help="print result KEY's hand-off prompt"
    )
    search_.add_argument(
        "--full", action="store_true", help="with --handoff: the full form"
    )
    search_.add_argument(
        "--json", action="store_true", dest="as_json", help="raw JSON for scripting"
    )

    open_ = sub.add_parser(
        "open",
        parents=[server_opts],
        help="open a session's workspace in the configured IDE",
    )
    open_.add_argument("title", metavar="TITLE")

    events = sub.add_parser(
        "events",
        parents=[server_opts],
        help="print the session-event stream (backlog; --follow keeps streaming)",
    )
    events.add_argument(
        "--follow", "-f", action="store_true", help="keep streaming new events"
    )

    accounts = sub.add_parser(
        "accounts",
        parents=[server_opts],
        help="manage auth profiles (multiple Claude accounts, OpenRouter keys) and hot-swap between them",
        description=(
            "Auth profiles let sessions run under different identities — a "
            "personal Claude subscription next to a work one, or an OpenRouter "
            "key with its own model — without logging the CLI out and back in. "
            "Changes go through the running server when there is one (so the "
            "app picks them up immediately) and fall back to "
            "~/.mindflock/settings.json otherwise."
        ),
    )
    acc_sub = accounts.add_subparsers(dest="accounts_command")
    acc_sub.add_parser(
        "ls",
        parents=[server_opts_nested],
        help="list configured accounts (the default)",
    )
    acc_add = acc_sub.add_parser(
        "add", parents=[server_opts_nested], help="add an account/key profile"
    )
    acc_add.add_argument("id", metavar="ID", help="short slug (e.g. work, personal)")
    acc_add.add_argument(
        "--kind",
        choices=("account", "api_key", "openrouter"),
        default="account",
        help="account = a separate CLI login (own config dir); api_key = a vendor "
        "API key; openrouter = an OpenRouter key (default: account)",
    )
    acc_add.add_argument(
        "--agent",
        dest="provider",
        default="",
        metavar="CLI",
        help="which agent CLI this profile authenticates (default: claude; "
        "openrouter profiles apply to any CLI with an OpenRouter route)",
    )
    acc_add.add_argument("--label", default="", help="display name (e.g. 'Work')")
    acc_add.add_argument(
        "--key",
        default="",
        metavar="API_KEY",
        help="API key (api_key/openrouter kinds)",
    )
    acc_add.add_argument(
        "--model", default="", help="model pin (e.g. anthropic/claude-sonnet-4.5)"
    )
    acc_add.add_argument(
        "--base-url", default="", dest="base_url", help="alternate endpoint URL"
    )
    acc_add.add_argument(
        "--config-dir",
        default="",
        dest="config_dir",
        help="account kind: explicit config dir (default: ~/.mindflock/accounts/ID)",
    )
    acc_login = acc_sub.add_parser(
        "login",
        parents=[server_opts_nested],
        help="run the CLI's own login for an account profile (interactive)",
    )
    acc_login.add_argument("id", metavar="ID")
    acc_use = acc_sub.add_parser(
        "use",
        parents=[server_opts_nested],
        help="make an account the app-wide default ('default' = the CLI's own login)",
    )
    acc_use.add_argument("id", metavar="ID")
    acc_rm = acc_sub.add_parser(
        "rm", parents=[server_opts_nested], help="remove an account profile"
    )
    acc_rm.add_argument("id", metavar="ID")

    msg = sub.add_parser(
        "msg",
        parents=[server_opts],
        help="send a message to a session's agent (typed into it when it is idle)",
    )
    msg.add_argument(
        "title",
        nargs="?",
        metavar="TITLE",
        help="session (unambiguous prefix ok); several: msg NAME... -- TEXT",
    )
    msg.add_argument(
        "text",
        nargs="*",
        metavar="TEXT",
        help="message text (several words are joined; a lone '-' reads stdin). "
        'More sessions: put their exact titles first (msg a b "text") and '
        "each gets the text; quote text that starts with a session's name",
    )
    msg.add_argument(
        "--delivery",
        choices=("auto", "inbox", "now"),
        default="auto",
        help="auto = type it in once the agent is idle (default); inbox = store "
        "only; now = type it immediately (never into an open dialog)",
    )
    cli_plain.add_select(msg)

    inbox = sub.add_parser(
        "inbox",
        parents=[server_opts],
        help="list a session's messages without marking them read",
    )
    inbox.add_argument("title", metavar="TITLE", help="session (unambiguous prefix ok)")
    inbox.add_argument(
        "--all",
        action="store_true",
        dest="include_consumed",
        help="include messages already read or typed in (default: unread only)",
    )
    inbox.add_argument(
        "--json", action="store_true", dest="as_json", help="raw JSON for scripting"
    )

    run_p = sub.add_parser(
        "run",
        parents=[server_opts],
        help="start a fresh session from a template now, its prompt already sent",
    )
    run_p.add_argument("template", metavar="TEMPLATE", help="template name (any case)")

    tpls = sub.add_parser(
        "templates",
        parents=[server_opts],
        help="list templates with their schedules and last runs",
    )
    tpls.add_argument(
        "--json", action="store_true", dest="as_json", help="raw JSON for scripting"
    )

    flights = sub.add_parser(
        "flights",
        parents=[server_opts],
        help="list routes: saved route, subject, session, state and the stop each is at",
    )
    flights.add_argument(
        "--all", action="store_true", help="include every finished route"
    )
    flights.add_argument(
        "--json", action="store_true", dest="as_json", help="raw JSON for scripting"
    )

    flight = sub.add_parser(
        "flight",
        parents=[server_opts],
        help="run a saved route, or steer one: done / skip / retry / resume / pause / jump / cancel / again",
        description=(
            "A route is the row of stops one session's work goes through; a "
            "saved route is one kept to reuse, and a Wait for me stop waits "
            "on you — see docs/flights.md. Needs a running server."
        ),
    )
    fl_sub = flight.add_subparsers(dest="flight_command")
    # `plans` is the old word (kept: scripts call it); `flyways` the new one.
    fl_plans = fl_sub.add_parser(
        "plans",
        aliases=["flyways"],
        parents=[server_opts_nested],
        help="list the saved routes",
    )
    fl_plans.add_argument(
        "--json", action="store_true", dest="as_json", help="raw JSON for scripting"
    )
    fl_export = fl_sub.add_parser(
        "export",
        parents=[server_opts_nested],
        help="write saved routes to a file somebody else can import",
    )
    fl_export.add_argument(
        "plans",
        nargs="*",
        metavar="ROUTE",
        help="saved route id or name (default: every route of your own)",
    )
    fl_export.add_argument(
        "-o",
        "--output",
        default=None,
        metavar="FILE",
        help="where to write it (default: a .mindflock-route.json here; - for stdout)",
    )
    fl_import = fl_sub.add_parser(
        "import",
        parents=[server_opts_nested],
        help="add the routes of a route file (or an https link to one)",
    )
    fl_import.add_argument(
        "source", metavar="FILE|URL", help="a route file, an https link, or - for stdin"
    )
    fl_start = fl_sub.add_parser(
        "start",
        parents=[server_opts_nested],
        help="run it: a new session runs the saved route, or attach it to --title",
    )
    fl_start.add_argument(
        "plan", metavar="ROUTE", help="saved route id or name (any case)"
    )
    fl_start.add_argument(
        "--repo",
        default=None,
        metavar="PATH",
        help="folder for the new session (default: the saved route's, else here)",
    )
    fl_start.add_argument(
        "--title",
        default=None,
        metavar="SESSION",
        help="run it on an existing session instead (unambiguous prefix ok)",
    )
    fl_start.add_argument(
        "--at",
        default=None,
        metavar="STOP",
        help="start at this stop (its id, number or title), or 'resume': where "
        "the last run of this route on that session stopped",
    )
    fl_again = fl_sub.add_parser(
        "again",
        parents=[server_opts_nested],
        help="Run it again: an ended (stopped, failed or finished) route, from "
        "the stop it had reached",
    )
    fl_again.add_argument(
        "flight", metavar="ROUTE", help="route id (prefix ok) or its session"
    )
    fl_again.add_argument(
        "--at",
        default=None,
        metavar="STOP",
        help="start at this stop instead (its id, number or title)",
    )
    fl_again.add_argument(
        "--title",
        default=None,
        metavar="SESSION",
        help="run it on this session instead of its own",
    )
    for verb, text in (
        ("done", "tick off the Wait for me stop the route waits on you at"),
        ("skip", "skip the route's current stop"),
        ("retry", "Run it again: the route's failed stop"),
        ("resume", "Carry on: a paused route where it was, a failed one again"),
        ("pause", "Pause the route where it is"),
        ("jump", "Jump here: move the route to one of its stops"),
        ("cancel", "Stop: end the route (its session stays)"),
    ):
        p_verb = fl_sub.add_parser(verb, parents=[server_opts_nested], help=text)
        p_verb.add_argument(
            "flight", metavar="ROUTE", help="route id (prefix ok) or its session"
        )
        if verb == "done":
            p_verb.add_argument("--note", default="", help="a note for the history")
        if verb == "jump":
            p_verb.add_argument(
                "step",
                metavar="STOP",
                help="the stop to jump to: its id (s3), its number (3) or its title",
            )

    peer = sub.add_parser(
        "peer",
        parents=[server_opts],
        help="peer links: pair-code with another MindFlock user in one sandboxed folder",
        description=(
            "Pair this MindFlock with another person's using a one-time code, "
            "then bind ONE shared folder per link: an agent runs in it inside a "
            "bubblewrap sandbox and talks to the peer's agent. See "
            "docs/peer-link.md. Needs a running server."
        ),
    )
    peer_sub = peer.add_subparsers(dest="peer_command")
    peer_sub.add_parser(
        "status", parents=[server_opts_nested], help="sandbox, listener, links"
    )
    p_inv = peer_sub.add_parser(
        "invite",
        parents=[server_opts_nested],
        help="create a one-time invite code (valid 10 minutes, single use)",
    )
    p_inv.add_argument("--ttl", type=int, default=None, help="seconds (60-600)")
    p_inv.add_argument(
        "--advertise",
        default=None,
        help="host/IP the peer dials (default: Tailscale IP, else LAN IP)",
    )
    p_inv.add_argument(
        "--reach",
        choices=("auto", "tunnel", "direct"),
        default="auto",
        help="auto: the relay when cloudflared is installed (falling back to "
        "direct if the tunnel won't start); tunnel: the relay or nothing; "
        "direct: your tailnet/LAN address",
    )
    p_rev = peer_sub.add_parser(
        "revoke", parents=[server_opts_nested], help="cancel an unused invite"
    )
    p_rev.add_argument("invite", metavar="INVITE", help="invite id (from status)")
    p_join = peer_sub.add_parser(
        "join",
        parents=[server_opts_nested],
        help="pair using a peer's invite link or code",
    )
    p_join.add_argument(
        "code",
        metavar="CODE",
        help="the invite link (…/join#mfp…), a mindflock://join link, or the code",
    )
    peer_sub.add_parser(
        "links", parents=[server_opts_nested], help="list links with their SAS"
    )
    p_unlink = peer_sub.add_parser(
        "unlink", parents=[server_opts_nested], help="remove a link"
    )
    p_unlink.add_argument("link", metavar="LINK", help="link id (unique prefix ok)")
    p_unlink.add_argument(
        "--delete-files", action="store_true", help="also delete the shared folder"
    )
    p_share = peer_sub.add_parser(
        "share",
        parents=[server_opts_nested],
        help="clone a repo into the link's shared folder and start its sandboxed session",
    )
    p_share.add_argument("link", metavar="LINK")
    p_share.add_argument("repo", metavar="REPO")
    p_share.add_argument("--branch", default=None)
    p_share.add_argument("--program", default=None, help="claude or codex")
    p_unshare = peer_sub.add_parser(
        "unshare", parents=[server_opts_nested], help="stop the shared session"
    )
    p_unshare.add_argument("link", metavar="LINK")
    p_unshare.add_argument(
        "--delete-files", action="store_true", help="also delete the shared folder"
    )
    p_export = peer_sub.add_parser(
        "export",
        parents=[server_opts_nested],
        help="checkpoint the shared folder and fetch it into your repo as a branch",
    )
    p_export.add_argument("link", metavar="LINK")
    p_export.add_argument("target_repo", metavar="TARGET_REPO")
    p_export.add_argument("branch", metavar="BRANCH", help="must start with peer/")
    p_addr = peer_sub.add_parser(
        "address",
        parents=[server_opts_nested],
        help="point a joined link at the inviter's new address (e.g. a new relay URL)",
    )
    p_addr.add_argument("link", metavar="LINK")
    p_addr.add_argument(
        "address", metavar="ADDRESS", help="host:port or wss://host/path"
    )

    join_any = sub.add_parser(
        "join",
        parents=[server_opts],
        help="paste any code: one of your computers' (XXXX-XXXX) or someone's peer invite (mfp…)",
        description=(
            "One place for every code MindFlock hands out. An 8-character code "
            "(or the whole `mindflock devices join COMPUTER CODE` command) joins "
            "your computers — the same as `devices join`; a long mfd1: code (from "
            "Add a computer → It isn't on my network) joins your computers through "
            "the other computer's private tunnel, no Tailscale needed — it asks "
            "first and shows a safety number to compare; an mfp1:/mfp2: invite "
            "pairs with another person — the same as `peer join`. With no CODE "
            "it asks for the code (not echoed), or reads it from stdin: a code "
            "typed as an argument stays in your shell history and shows in "
            "`ps` while it runs. Needs a running server."
        ),
    )
    join_any.add_argument(
        "text",
        nargs="*",
        metavar="CODE",
        help="the code (omit it to be asked, or pipe it in: safer than an argument)",
    )
    join_any.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="don't ask first (codes from your computers; an mfd1: code then joins without "
        "showing its safety number, leaving another group this computer is in "
        "— only for a code you made yourself)",
    )
    join_any.add_argument(
        "--no-anywhere",
        action="store_true",
        help="mfd1: codes: don't turn on Reach my computers from anywhere here",
    )

    devices = sub.add_parser(
        "devices",
        parents=[server_opts],
        help="your computers: join the others so settings follow you",
        description=(
            "Group the computers YOU own (found over Tailscale) so settings "
            "sync between them. A new computer joins with a code made on one "
            "already in the group (`devices add` there, `devices join COMPUTER "
            "CODE` here), or by asking (`devices join COMPUTER`) and being "
            "approved there. Needs a running server."
        ),
    )
    dev_sub = devices.add_subparsers(dest="devices_command")
    d_list = dev_sub.add_parser(
        "list",
        parents=[server_opts_nested],
        help="your computers, pending join requests, other computers you could join",
    )
    d_list.add_argument(
        "--json", action="store_true", dest="as_json", help="raw JSON for scripting"
    )
    d_add = dev_sub.add_parser(
        "add",
        parents=[server_opts_nested],
        help="make a one-time code for a new computer (or add COMPUTER you paired with a token)",
    )
    d_add.add_argument(
        "device",
        nargs="?",
        default=None,
        metavar="COMPUTER",
        help="add a computer this one already holds an access token for — no code needed",
    )
    d_add.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="don't ask first (COMPUTER takes this computer's shared settings)",
    )
    d_join = dev_sub.add_parser(
        "join",
        parents=[server_opts_nested],
        help="join COMPUTER's group: with its CODE, or ask and wait for approval there",
    )
    d_join.add_argument("device", metavar="COMPUTER", help="computer name (or host)")
    # nargs="*" so a code typed with a space ("ABCD EFGH") still arrives whole;
    # the server normalizes spaces/dashes and look-alike letters away.
    d_join.add_argument("code", nargs="*", metavar="CODE", help="XXXX-XXXX")
    d_join.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="don't ask first (this computer takes COMPUTER's shared settings)",
    )
    dev_sub.add_parser(
        "cancel",
        parents=[server_opts_nested],
        help="stop asking to join (the request is withdrawn on the other computer too)",
    )
    for name, verb in (("approve", "let"), ("deny", "refuse")):
        d_ans = dev_sub.add_parser(
            name,
            parents=[server_opts_nested],
            help="%s a computer asking to join (by computer name or request id)" % verb,
        )
        d_ans.add_argument("request", metavar="COMPUTER|ID")
        if name == "approve":
            d_ans.add_argument(
                "--yes",
                "-y",
                action="store_true",
                help="skip the check-the-code confirmation",
            )
    d_rm = dev_sub.add_parser(
        "remove",
        parents=[server_opts_nested],
        help=(
            "take COMPUTER out of your computers (the others get a new key, and "
            "every computer's access token is replaced)"
        ),
    )
    d_rm.add_argument(
        "device",
        metavar="COMPUTER",
        help="computer name or host (this computer's own name = leave)",
    )
    d_rm.add_argument("--yes", "-y", action="store_true", help="don't ask first")
    d_rm.add_argument(
        "--keep-tokens",
        action="store_true",
        help=(
            "only re-key the group; keep every computer's own access token "
            "(the removed computer keeps any it was given)"
        ),
    )
    d_boot = dev_sub.add_parser(
        "bootstrap",
        parents=[server_opts_nested],
        help=(
            "print one line that installs MindFlock on a brand-new computer and "
            "joins it to your computers (pinned to this version); --join runs that here"
        ),
    )
    d_boot.add_argument(
        "--join",
        metavar="'COMPUTER CODE'",
        default=None,
        help=(
            "on the NEW computer (install.sh --join runs this): start the server, "
            "sign in to Tailscale if needed, and join COMPUTER with CODE — or ask "
            "COMPUTER to approve when the code expired meanwhile"
        ),
    )
    d_leave = dev_sub.add_parser(
        "leave",
        parents=[server_opts_nested],
        help="take THIS computer out of your computers (settings sync stops)",
    )
    d_leave.add_argument("--yes", "-y", action="store_true", help="don't ask first")
    d_upd = dev_sub.add_parser(
        "update",
        parents=[server_opts_nested],
        help=(
            "update MindFlock on every one of your computers, one at a time "
            "(this one last); stops at the first that fails"
        ),
    )
    d_upd.add_argument(
        "--tag",
        default=None,
        metavar="vX.Y.Z",
        help="a published release at or above what each computer runs (default: the newest)",
    )
    d_upd.add_argument("--yes", "-y", action="store_true", help="don't ask first")
    d_ssh = dev_sub.add_parser(
        "add-ssh",
        parents=[server_opts_nested],
        help=(
            "add a computer you can ssh into: check it, install/start MindFlock "
            "there (asks first), forward a port to it and pair"
        ),
    )
    d_ssh.add_argument(
        "target",
        metavar="USER@HOST",
        help="what you'd type after `ssh` (an ~/.ssh/config alias works)",
    )
    d_ssh.add_argument(
        "--dry-run",
        action="store_true",
        help="print every command each step would run there, run nothing",
    )
    d_ssh.add_argument(
        "--ssh-port",
        type=int,
        default=None,
        metavar="N",
        help="ssh port (default: your ssh config)",
    )
    d_ssh.add_argument(
        "--remote-port",
        type=int,
        default=None,
        metavar="N",
        help="MindFlock's port there (default 8765)",
    )
    d_ssh.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="don't ask before installing or starting MindFlock there",
    )

    cli_plain.add_parsers(sub, server_opts)

    from backend import cli_clean

    cli_clean.add_parser(sub, server_opts)

    from backend import cli_leftovers

    cli_leftovers.add_parser(sub, server_opts, server_opts_nested)

    from backend import cli_settings

    cli_settings.add_parser(sub, server_opts, server_opts_nested)

    upd = sub.add_parser(
        "update",
        parents=[server_opts],
        help="update MindFlock to the newest version and restart it",
        description=(
            "Install the newest MindFlock release (or --ref) over this one the "
            "way it was installed — install.json says whether that is uv tool "
            "or pipx — then restart the server that runs from this install "
            "onto it; sessions keep running. With no such server it just "
            "installs. A development checkout moves its own default branch "
            "forward (fast-forward only, nothing uncommitted) and refreshes "
            "the install without removing packages. --auto on|ask|off sets "
            "whether new versions install by themselves."
        ),
    )
    upd.add_argument(
        "--ref",
        default=None,
        metavar="REF",
        help="a release tag or commit to install (default: the newest release)",
    )
    upd.add_argument(
        "--check",
        action="store_true",
        help=(
            "only print what would happen and why; exit 0 when current, "
            "1 when an update would run"
        ),
    )
    upd.add_argument(
        "--auto",
        default=None,
        choices=("on", "ask", "off"),
        help=(
            "how this computer takes new versions: on = install by itself and "
            "restart when you pause, ask = say once per version, off = no checks"
        ),
    )
    upd.add_argument(
        "--all-devices",
        action="store_true",
        dest="all_devices",
        help="update every one of your computers (same as `mindflock devices update`)",
    )
    upd.add_argument("--yes", "-y", action="store_true", help="don't ask first")
    sub.add_parser(
        "restart",
        parents=[server_opts],
        help="restart the running MindFlock (onto whatever is installed now)",
    )

    mcp = sub.add_parser(
        "mcp",
        parents=[server_opts],
        help="run the MindFlock MCP stdio server (or --print-config to register it)",
        description=(
            "Serve the Model Context Protocol on stdin/stdout so an agent CLI can "
            "list, message, spawn and steer MindFlock sessions. MindFlock attaches "
            "it to the Claude/Codex sessions it starts; run --print-config to "
            "register it with your own client."
        ),
    )
    mcp.add_argument(
        "--scope",
        choices=("readonly", "children", "all"),
        default=None,
        help="what the server may steer: readonly, children (default: sessions "
        "it or its session spawned) or all",
    )
    mcp.add_argument(
        "--print-config",
        action="store_true",
        dest="print_config",
        help="print the Claude Code / Codex registration snippets and exit",
    )

    # `agent` and `guide` are dispatched in main() before this parser runs;
    # they are registered here only so the command table lists them.
    sub.add_parser(
        "agent",
        add_help=False,
        help="run one agent tool (spawn_session, send_message, report_result, "
        "...) from a shell: mindflock agent --list",
    )
    sub.add_parser(
        "guide",
        add_help=False,
        help="print the agent playbook (worker, orchestrator) for agents that "
        "use `mindflock agent`",
    )

    slot_p = sub.add_parser(
        "slot",
        help="run a heavy command (tests, builds) once a machine-wide slot is free",
        description=(
            "mindflock slot [--pool NAME] [--max N] [--timeout SECS] "
            "[--on-timeout run|skip|fail] [--dedupe-key KEY] "
            "[--no-wait-memory] -- CMD [ARGS...]: run CMD once it holds one of N "
            "machine-wide slots (and memory reads ok), so heavy jobs from many "
            "sessions take turns; a run-out wait does not run CMD. No server "
            "needed; `mindflock slot --help` lists the options. MINDFLOCK_SLOT=0 "
            "bypasses it."
        ),
    )
    # Dispatched before this parser runs (see main): listed here for --help.
    slot_p.add_argument("args", nargs=argparse.REMAINDER, help=argparse.SUPPRESS)

    sub.add_parser(
        "token",
        help="print this computer's access token (what another computer or the sign-in page asks for)",
        description=(
            "Print the access token this machine's MindFlock server checks: "
            "MINDFLOCK_AUTH_TOKEN when set, else the one persisted in "
            "~/.mindflock/settings.json. Paste it into the sign-in page or "
            'into another computer\'s "Connect" dialog. Exits 1 when no token '
            "has been created yet (the server makes one the first time the "
            "access-token gate is on)."
        ),
    )

    git_cred = sub.add_parser(
        "git-credential",
        help=argparse.SUPPRESS,  # a git credential helper, not a human command
        description=(
            "git credential helper: answers `get` for https://github.com with "
            "the GitHub token MindFlock has. While a sign-in is connected, every "
            "git call MindFlock makes against GitHub and git inside its sessions "
            "use it through git's per-process config; Setup → Connect GitHub can "
            "also register it in the global git config (only when you click for "
            "it and git has no helper of its own)."
        ),
    )
    git_cred.add_argument("operation", nargs="?", default="get")

    uninstall = sub.add_parser(
        "uninstall",
        parents=[server_opts],
        help="delete MindFlock's worktrees, hooks and scratch files from your repos",
        description=(
            "Undo what MindFlock wrote outside its own venv: session worktrees "
            "are DELETED, not put away in the holding folder (through git, so "
            "your repos stay consistent; work no branch holds goes with them), "
            "the activity hooks merged into your repos' .claude/.codex settings, "
            "the .mindflock_* scratch files and their .git/info/exclude lines. "
            "Add --purge to also delete ~/.mindflock and ~/.mindflock-assistant, "
            "and with them the holding folder (~/.mindflock/held) and every "
            "folder put away in it. "
            "Finish by running the `uv tool uninstall mindflock` line this "
            "prints — it can't be run from inside the venv it deletes."
        ),
    )
    uninstall.add_argument(
        "--purge",
        action="store_true",
        help="also delete ~/.mindflock and ~/.mindflock-assistant (settings, state, "
        "usage history, and the holding folder ~/.mindflock/held with every "
        "folder put away in it)",
    )
    uninstall.add_argument(
        "--keep-worktrees",
        action="store_true",
        help="leave session worktrees and branches in place (only clean hooks/scratch files)",
    )
    uninstall.add_argument(
        "--dry-run",
        "-n",
        action="store_true",
        dest="dry_run",
        help="print what would be removed and exit without changing anything",
    )
    uninstall.add_argument(
        "--yes",
        "-y",
        action="store_true",
        help="skip the confirmation prompt (for scripts)",
    )

    parser.description = (
        "MindFlock — a private flock of AI coding agents, started by your\n"
        "ticket queue, merged by you.\n\n"
        "New here? Run mindflock init: it walks you to your first agent.\n\n"
        + _command_groups(sub)
    )
    return parser


#: How ``mindflock --help`` groups the commands. A command missing here lands
#: under Advanced, so a new one is never left out of the help.
_HELP_GROUPS = (
    ("Get started", ("init", "serve", "doctor")),
    (
        "Sessions",
        (
            "new",
            "ls",
            "status",
            "logs",
            "diff",
            "wait",
            "answer",
            "attach",
            "msg",
            "inbox",
            "run",
            "templates",
            "flights",
            "flight",
            "pause",
            "resume",
            "sleep",
            "wake",
            "rename",
            "send",
            "send-files",
            "close",
            "recent",
            "reopen",
            "put-away",
            "search",
            "delete",
            "rm",
            "open",
        ),
    ),
    (
        "This computer",
        (
            "update",
            "restart",
            "settings",
            "clean",
            "devices",
            "join",
            "token",
            "wsl-drive",
            "uninstall",
        ),
    ),
    ("Advanced", ("accounts", "peer", "events", "mcp", "agent", "guide", "slot")),
)


def _command_groups(sub: "argparse._SubParsersAction") -> str:
    """The command table, grouped, from each subparser's own ``help`` (a
    command whose help is SUPPRESS — git-credential — is left out)."""
    helps = {
        a.dest: a.help
        for a in sub._choices_actions  # noqa: SLF001 — argparse keeps help here
        if a.help and a.help != argparse.SUPPRESS
    }
    listed = {name for _title, names in _HELP_GROUPS for name in names}
    extra = tuple(n for n in helps if n not in listed)
    width = max(len(n) for n in helps) + 2
    import textwrap

    out: List[str] = []
    for title, names in _HELP_GROUPS:
        names = names + extra if title == "Advanced" else names
        rows = [n for n in names if n in helps]
        if not rows:
            continue
        out.append(title + ":")
        for n in rows:
            text = textwrap.wrap(helps[n], 78 - width - 2, break_on_hyphens=False) or [
                ""
            ]
            out.append("  " + n.ljust(width) + text[0])
            out.extend("  " + " " * width + t for t in text[1:])
        out.append("")
    return "\n".join(out).rstrip()


def _cmd_serve(mode: Optional[str], port: Optional[int], setup: bool = False) -> int:
    from backend.web.run import main as serve_main

    argv: List[str] = []
    if mode:
        argv.append(mode)
    if port is not None:
        argv.append(str(port))
    if setup:
        # run.py owns the ordering (setup runs after its double-launch guard,
        # before the bind), so pass the intent along as one of its tokens.
        argv.append("--setup")
    serve_main(argv)  # prints the friendly web-deps hint itself if they're missing
    return 0


#: What the doctor's glyphs mean — printed once, next to its title.
_LEGEND = "✓ good   ! needs attention   ✗ missing   - not set up"


def _row_label(c: Check) -> str:
    """A row's name in the terminal: the agent rows say "agent" and
    "sign-in", not "agent CLI" / "agent auth" (the wire label is unchanged)."""
    if c.id == "agent-cli" and c.provider:
        return f"agent ({c.provider})"
    if c.id == "agent-auth" and c.provider:
        return f"agent sign-in ({c.provider})"
    return c.label


def _row_fix(c: Check) -> str:
    if c.id == "agent-auth" and c.status == "warn" and (c.cmd or c.fix):
        from backend import init_wizard

        return init_wizard.sign_in_hint(c)
    return (c.fix or "").replace("`", "")


def print_checks(
    checks: list[Check],
    stream: Optional[TextIO] = None,
    *,
    show_all: bool = False,
    grouped: bool = True,
) -> None:
    """Render doctor results the one way MindFlock renders them: a heading per
    group (Needed to run an agent / Needed to ship / Optional), a glyph
    column, label-aligned details, and the fix line under anything that needs
    attention.

    Optional rows fold into one "N optional checks — mindflock doctor --all"
    line (a failing one is still shown: an opted-in local model that is down
    is a real problem) unless ``show_all``. ``grouped=False`` prints a bare
    list (the re-probe after an install). An empty list prints nothing.
    """
    from backend import doctor

    out = stream if stream is not None else sys.stdout
    if not checks:
        return
    sections = []
    for group in doctor.GROUPS if grouped else ():
        rows = [c for c in checks if getattr(c, "group", "") == group]
        shown, folded = rows, []
        if group == doctor.GROUP_OPTIONAL and not show_all:
            shown = [c for c in rows if c.status == "fail"]
            folded = [c for c in rows if c.status != "fail"]
        if rows:
            sections.append((group, shown, folded))
    visible = [c for _g, shown, _f in sections for c in shown] if grouped else checks
    width = max((len(_row_label(c)) for c in visible), default=0)

    def _row(c: Check) -> None:
        glyph = _GLYPHS.get(c.status, "?")
        detail = (c.detail or "").replace("`", "")
        print(f"  {glyph} {_row_label(c).ljust(width)}  {detail}".rstrip(), file=out)
        fix = _row_fix(c)
        if fix and c.status in ("warn", "fail"):
            print(f"    {' ' * width}  fix: {fix}", file=out)

    if not grouped:
        for c in checks:
            _row(c)
        return
    for group, shown, folded in sections:
        print("", file=out)
        if shown:
            print(doctor.GROUP_TITLES[group], file=out)
            for c in shown:
                _row(c)
        if folded:
            warn = sum(1 for c in folded if c.status == "warn")
            note = f" ({warn} need{'s' if warn == 1 else ''} attention)" if warn else ""
            more = " more" if shown else ""
            print(
                f"Optional: {len(folded)}{more} check{'' if len(folded) == 1 else 's'}"
                f"{note} — mindflock doctor --all",
                file=out,
            )


def _cmd_init(assume_yes: bool = False, steps: bool = False) -> int:
    from backend import init_wizard

    if steps:
        return init_wizard.print_steps("install")
    return init_wizard.run(assume_yes=assume_yes)


def _cmd_git_credential(operation: str) -> int:
    """``mindflock git-credential get``: git's credential-helper protocol —
    the GitHub token for https://github.com, nothing for anything else (git
    then asks its next helper). ``store``/``erase`` are no-ops: the token is
    managed in Setup, not by git."""
    if operation != "get":
        sys.stdin.read()
        return 0
    from backend.web.core import github_auth

    sys.stdout.write(github_auth.credential_answer(sys.stdin.read()))
    return 0


def _cmd_token(out: Optional[TextIO] = None) -> int:
    """``mindflock token``: print the local access token, or exit 1 without one."""
    tok = client._read_token()
    if not tok:
        print(
            "no access token yet — the server creates one the first time the "
            "access-token gate is on (Tailscale mode, or Settings → Security)",
            file=sys.stderr,
        )
        return 1
    print(tok, file=out or sys.stdout)
    return 0


def _self_memory_here() -> Optional[dict]:
    """The doctor's own look when no server answers: report-only, and a
    failure is said ("The memory watch stopped: …"), never swallowed."""
    try:
        from backend.web.core import self_watch
    except Exception:  # noqa: BLE001
        return None
    return self_watch.measure(server_pid=-1)


def _print_self_memory(
    out: Optional[TextIO] = None,
    fetch: Optional[Callable[[], Optional[dict]]] = None,
) -> None:
    """``mindflock doctor``'s "MindFlock itself" table: what each process
    MindFlock started holds (core.self_watch), from the running server, or
    measured here when none answers (then report-only: the CLI never
    restarts anything). Skipped under pytest (the real server and bridge are
    the developer's). Never raises."""
    out = out or sys.stdout
    if fetch is None:
        from backend.web.core import restart as _restart

        if _restart._under_pytest():
            return

        def fetch() -> Optional[dict]:
            try:
                return client.get(client.discover(), "/api/self/memory", timeout=10)
            except Exception:  # noqa: BLE001 — no server: measure here
                pass
            return _self_memory_here()

    try:
        state = fetch()
        if not isinstance(state, dict):
            return
        from backend.web.core import self_watch

        print("", file=out)
        print("MindFlock itself (memory of what MindFlock started)", file=out)
        for line in self_watch.table_lines(state):
            print(line, file=out)
    except Exception:  # noqa: BLE001 — a table never fails the doctor
        return


def _cmd_doctor(fix: bool = False, show_all: bool = False) -> int:
    """``mindflock doctor``: grouped checks, then ONE next-action line (the
    same one ``mindflock init`` ends on — the agent's sign-in counts as
    required there, as in the browser's checklist). Exit 1 when a check
    fails, as before."""
    from backend import doctor, init_wizard

    checks = doctor.run_checks()
    print("MindFlock doctor     " + _LEGEND)
    print_checks(checks, show_all=show_all)
    _print_self_memory()
    if fix:
        groups = doctor.GROUPS if show_all else (doctor.GROUP_RUN, doctor.GROUP_SHIP)
        checks = _fix_checks(checks, groups=groups)
    st = init_wizard.readiness(checks, init_wizard._known_folder())
    print()
    print(init_wizard.next_action(st, "doctor"))
    return 1 if any(c.status == "fail" for c in checks) else 0


def _install_all(checks: list[Check], groups: Tuple[str, ...]) -> list[Check]:
    """The one-shot half of `doctor --fix`: show everything missing that this
    machine needs (in ``groups``, never an optional extra), ask ONCE, then run
    it as a single script (one package-manager run, so one sudo prompt) and
    re-probe every check. Returns the checks list, re-probed when the script
    ran."""
    from backend import doctor

    plan = doctor.install_plan(
        [c for c in checks if c.group in groups and c.group != doctor.GROUP_OPTIONAL]
    )
    steps = plan["steps"]
    if not steps:
        return checks
    print()
    print("Missing — I can install all of it in one go:")
    by_id = {c.id: c for c in checks}
    for st in steps:
        label = st["label"]
        if st["id"] == "agent-cli" and getattr(by_id.get("agent-cli"), "provider", ""):
            from backend import init_wizard

            label = "your agent: " + init_wizard.agent_name(by_id["agent-cli"].provider)
        print(f"  • {label}")
        print(f"      {st['cmd']}")
    try:
        answer = input(f"\nInstall all {len(steps)}? [Y/n] ").strip().lower()
    except EOFError:
        return checks
    if answer not in ("", "y", "yes"):
        print("  skipped")
        return checks
    print()
    # shell=True: the script is built from commands we authored (see
    # doctor.install_plan); stdio is inherited so sudo can ask for a password.
    proc = subprocess.run(plan["script"], shell=True)
    if proc.returncode != 0:
        print(f"  install script exited {proc.returncode}")
    # The installers just created directories (~/.local/bin, Homebrew's) this
    # process's PATH has never seen — re-read it, or the re-probe below reports
    # a freshly installed tool as missing.
    from backend import pathenv

    pathenv.refresh()
    try:
        fresh = doctor.run_checks()
    except Exception:  # noqa: BLE001 — a broken re-probe keeps the old list
        return checks
    done = {st["id"] for st in steps}
    changed = [c for c in fresh if c.id in done or c.pkg in plan["packages"]]
    if changed:
        print()
        print_checks(changed, grouped=False)
    return fresh


#: How many times an abandoned sign-in may be retried before the loop moves on.
_SIGN_IN_TRIES = 3


def _sign_in(
    c: Check, recheck: Optional[Callable[[], Optional[Check]]]
) -> Optional[Check]:
    """Run the agent's sign-in, re-probe, and when it still isn't signed in
    say so plainly — "<agent> closed before you signed in" — with
    [R]etry / [s]kip, instead of a PATH diagnosis that has nothing to do with
    it. Returns the last re-probe (``None`` when there is no probe)."""
    from backend import init_wizard

    agent = init_wizard.agent_name(c.provider)
    fresh: Optional[Check] = None
    for _ in range(_SIGN_IN_TRIES):
        if "login" not in c.cmd:
            # A bare program (`claude`) signs in from inside its own UI, which
            # then just sits there: say how to get back. It runs in THIS
            # directory, which is why it may first ask to trust it.
            quit_ = (
                "/exit in Claude Code" if c.cmd == "claude" else "its own quit command"
            )
            print(
                f"  {c.cmd} opens — sign in when it asks (a browser window may "
                f"open), then quit it ({quit_}) to come back here."
            )
        # shell=True: a login command we authored or the provider declared.
        subprocess.run(c.cmd, shell=True)
        if recheck is None:
            return None
        try:
            fresh = recheck()
        except Exception:  # noqa: BLE001 — a broken re-probe ends the retry loop
            return None
        if fresh is None or fresh.status not in ("warn", "fail"):
            print(f"  ✓ signed in to {agent}")
            return fresh
        try:
            answer = (
                input(f"\n  {agent} closed before you signed in. [R]etry / [s]kip: ")
                .strip()
                .lower()
            )
        except EOFError:
            answer = "s"
        if answer not in ("", "r", "retry"):
            break
    print(
        f"  skipped — sign in later: {init_wizard.sign_in_hint(fresh or c)}, "
        "or click Sign in on the browser page"
    )
    return fresh


def _ask_git_identity() -> Optional[Check]:
    """`doctor --fix` for the git identity row. It has no command to run —
    the name and email are the person's to give — so it used to be passed
    over in silence, leaving the first commit to fail with "Please tell me
    who you are". Ask for both (Enter skips), write them to the global git
    config the way the browser's checklist does, and re-probe the row.
    Returns the fresh row, or ``None`` when skipped or refused."""
    from backend import doctor
    from backend.web.core import github_auth

    print("\n  git identity: commits on this computer need your name and email.")
    try:
        name = input("    Your name (Enter skips): ").strip()
        email = input("    Your email: ").strip() if name else ""
    except EOFError:
        name = email = ""
    if not name or not email:
        print(
            '  skipped — later: git config --global user.name "Your Name" '
            "&& git config --global user.email you@example.com"
        )
        return None
    out = github_auth.set_git_identity(name, email)
    if not out.get("ok"):
        print(f"  not saved — {out.get('error') or 'git config failed'}")
        return None
    fresh = doctor.check_git_identity()
    if fresh is not None:
        print(f"  {_GLYPHS.get(fresh.status, '?')} {_row_label(fresh)}  {fresh.detail}")
    return fresh


def _fix_checks(
    checks: list[Check], groups: Tuple[str, ...] = ("run", "ship")
) -> list[Check]:
    """Interactive `doctor --fix`, limited to ``groups``.

    First everything installable at once (:func:`_install_all`), then — one at
    a time, because each is interactive in its own way — the remaining fix
    commands (the agent's sign-in, `gh auth login`): ask, run with inherited
    stdio, re-probe just that check. Only a ``run`` row (needed to run an
    agent) says Enter = yes; anything else asks [y/N], and optional extras
    (Tailscale, the MTU, bubblewrap…) are offered only when ``groups`` names
    them (`doctor --fix --all`) — never in `mindflock init`. Returns the checks
    list with re-probed results swapped in."""
    from backend import doctor

    def _cmd(c: Check) -> str:
        if c.cmd:
            return c.cmd
        if c.group == doctor.GROUP_OPTIONAL and c.install and c.pkg:
            return doctor._pkg_install_line([c.pkg])
        return ""

    def _rest(cs: list[Check]) -> list[Check]:
        return [
            c
            for c in cs
            if c.group in groups
            and c.status in ("warn", "fail")
            and _cmd(c)
            and not (c.install and c.group != doctor.GROUP_OPTIONAL)
        ]

    planned = [
        c for c in checks if c.group in groups and c.group != doctor.GROUP_OPTIONAL
    ]
    identity = next(
        (
            c
            for c in checks
            if c.id == "git-identity" and c.group in groups and c.status == "warn"
        ),
        None,
    )
    if (
        not doctor.install_plan(planned)["steps"]
        and not _rest(checks)
        and identity is None
    ):
        return checks
    if not sys.stdin.isatty():
        print()
        print(
            "--fix needs an interactive terminal to confirm; "
            "run mindflock doctor --fix yourself, or paste the fix lines above."
        )
        return checks
    checks = _install_all(list(checks), groups)
    if identity is not None and identity in checks:
        fresh = _ask_git_identity()
        if fresh is not None:
            checks[checks.index(identity)] = fresh
    fixable = _rest(checks)
    if not fixable:
        return checks
    for c in fixable:
        cmd = _cmd(c)
        required = c.group == doctor.GROUP_RUN
        choices = "[Y/n]" if required else "[y/N]"
        if c.id == "agent-auth":
            from backend import init_wizard

            question = (
                f"Sign in to {init_wizard.agent_name(c.provider)}: run {cmd} now?"
            )
        else:
            question = f"{_row_label(c)}: run {cmd}?"
        try:
            answer = input(f"\n  {question} {choices} ").strip().lower()
        except EOFError:
            break
        if answer not in (("", "y", "yes") if required else ("y", "yes")):
            print("  skipped")
            continue
        recheck = doctor.CHECKS_BY_ID.get(c.id)
        if recheck is None and c.id.startswith("agent-auth-"):
            # A per-provider row has no probe of its own in CHECKS_BY_ID (its
            # family's returns every such row): re-probe just this CLI.
            name = c.id[len("agent-auth-") :]
            recheck = functools.partial(doctor._agent_auth_check, c.id, name, c.label)
        # "agent-auth" is the default's row; "agent-auth-<name>" the other
        # CLIs a ticket source, PR review or the Assistant would launch.
        if c.id.startswith("agent-auth"):
            fresh = _sign_in(c, recheck)
            if fresh is not None and not isinstance(fresh, list):
                checks[checks.index(c)] = fresh
            continue
        # shell=True: fix commands are trusted strings we authored (pipes like
        # the uv installer need a shell); stdio is inherited for interactivity.
        proc = subprocess.run(cmd, shell=True)
        if proc.returncode != 0:
            print(f"  command exited {proc.returncode}")
        if recheck is None:
            continue
        try:
            fresh = recheck()
        except Exception:  # noqa: BLE001 — a broken re-probe shouldn't kill the loop
            continue
        if fresh is None or isinstance(fresh, list):
            continue
        checks[checks.index(c)] = fresh
        glyph = _GLYPHS.get(fresh.status, "?")
        print(f"  {glyph} {_row_label(fresh)}  {fresh.detail}")
        if fresh.status in ("warn", "fail"):
            print(
                "  still not healthy — you may need to open a new shell (PATH) "
                "or follow the docs link" + (f": {fresh.docs}" if fresh.docs else ".")
            )
    return checks


# --------------------------------------------------------------------------- #
# J1 session commands (thin clients over a running server's API)
# --------------------------------------------------------------------------- #
def _auto_title(repo_path: str, existing: List[str]) -> str:
    """Default session title: sanitized repo basename, ``-2``/``-3``… suffixed
    until it doesn't collide with an existing session."""
    base = os.path.basename(os.path.normpath(repo_path)) or "session"
    # Keep it tmux/branch-friendly: letters, digits, . _ - (spaces would be
    # stripped by the tmux sanitizer anyway; '/' would trigger branch parsing).
    base = re.sub(r"[^A-Za-z0-9._-]+", "-", base).strip("-.") or "session"
    if base not in existing:
        return base
    n = 2
    while f"{base}-{n}" in existing:
        n += 1
    return f"{base}-{n}"


def _resolve_title(instances: List[dict], needle: str) -> dict:
    """Find a session by exact title, else by unambiguous prefix.

    Raises ``client.ClientError`` with a user-facing message otherwise."""
    by_title = {str(i.get("title", "")): i for i in instances}
    if needle in by_title:
        return by_title[needle]
    matches = [t for t in by_title if t.startswith(needle)]
    if len(matches) == 1:
        return by_title[matches[0]]
    if not matches:
        raise client.ClientError("no session named %r (run `mindflock ls`)" % needle)
    raise client.ClientError(
        "ambiguous title %r — matches: %s" % (needle, ", ".join(sorted(matches)))
    )


_LOOPBACK_HOSTS = ("127.0.0.1", "localhost", "::1", "[::1]")


def _new_folder_refusal(base: str, repo: str, args: argparse.Namespace) -> str:
    """Why ``mindflock new`` must not start in ``repo`` as asked ("" = it
    may), in words that end on the next command. Only for a server on this
    computer: a remote one's folders are not ours to look at.

    A folder that is not a git project asks first, like the app's New: the
    agent would change its files directly, so ``--in-place`` says yes to that
    and ``--init`` makes it a project. The home folder (or one above it) is
    never made a project, and a missing folder that reads like a task says
    where a task goes (``-p``)."""
    from urllib.parse import urlsplit

    from backend import fsutil

    if (urlsplit(base).hostname or "") not in _LOOPBACK_HOSTS:
        return ""
    shown = repo.replace(os.path.expanduser("~"), "~", 1)
    if not os.path.isdir(repo):
        said = str(args.repo_path or "")
        if said and (" " in said.strip() or not os.path.exists(os.path.dirname(repo))):
            return (
                "no folder called %r here. To give the agent a task, put it after -p: "
                'mindflock new -p "%s"' % (said, said)
            )
        return ""  # the server names the missing folder itself
    reach = fsutil.home_reach(repo)
    in_place = bool(getattr(args, "in_place", False))
    if reach and getattr(args, "init_repo", False):
        return (
            "%s %s, so it can't become one git project. cd into the project's own "
            "folder, or name it: mindflock new ~/code/my-app --init"
            % (
                shown,
                (
                    "is your whole home folder"
                    if reach == "home"
                    else "holds your whole home folder"
                ),
            )
        )
    if in_place or getattr(args, "init_repo", False):
        return ""
    from backend import init_wizard

    if init_wizard._is_git_worktree(repo):
        return ""
    if reach:
        return (
            "%s %s, not a project: an agent there could change any file you have. "
            "cd into the project's own folder (or name it: mindflock new ~/code/my-app); "
            "--in-place starts it here anyway"
            % (
                shown,
                (
                    "is your whole home folder"
                    if reach == "home"
                    else "holds your whole home folder"
                ),
            )
        )
    return (
        "%s is not a git project, so the agent would change its files directly. "
        "Make it one first: mindflock new --init (git init and a first commit), "
        "or go on in it directly: mindflock new --in-place" % shown
    )


def _new_folder_body(args: argparse.Namespace) -> dict:
    """What ``new`` tells the server about the folder: ``in_place`` (the
    person said yes to working in it directly) and ``init_repo``."""
    body = {}
    if getattr(args, "in_place", False):
        body["in_place"] = True
    if getattr(args, "init_repo", False):
        body["init_repo"] = True
    return body


def _cmd_new(args: argparse.Namespace) -> int:
    base = client.discover(args.host, args.port)
    repo = os.path.abspath(os.path.expanduser(args.repo_path or os.getcwd()))
    why = _new_folder_refusal(base, repo, args)
    if why:
        print("error: %s" % why, file=sys.stderr)
        return 1
    instances = client.get(base, "/api/instances") or []
    title = (args.title or "").strip() or _auto_title(
        repo, [str(i.get("title", "")) for i in instances]
    )
    payload = {
        "title": title,
        "repo_path": repo,
        "program": args.program or "",
        "prompt": args.prompt or "",
    }
    if getattr(args, "account", ""):
        payload["profile_id"] = args.account
    if args.provision:
        payload["provisioned"] = True
        payload["workspace_strategy"] = args.strategy
    payload.update(_new_folder_body(args))
    payload.update(_start_body(args) or {})
    created = client.post(base, "/api/instances", payload)
    title = str((created or {}).get("title") or title)  # server may re-derive it
    print("created session %s" % title)
    # The account/agent combination has no verified route, so the session is
    # about to run on the CLI's own login. Loud here, because --account looks
    # like it worked otherwise.
    note = str((created or {}).get("note") or "")
    if note:
        print("  warning: %s" % note, file=sys.stderr)
    print("  attach:  mindflock attach %s" % title)

    # The server returns 202 and does the heavy lifting (worktree + tmux +
    # provisioning) in the background; poll briefly so failures are visible.
    # Past "loading" its agent is still starting for a moment; only then
    # does the row say what it waits for (a sign-in shows up there). A row
    # that reads "closed" this early is read again until the deadline: right
    # after the start the agent's pane can read as ended before the agent is
    # up (a disk walk saw 2 of 8 fresh sessions say closed, then idle).
    deadline = time.monotonic() + _NEW_WAIT_S
    status = "loading"
    row: dict = {}
    while time.monotonic() < deadline:
        time.sleep(_NEW_POLL_S)
        try:
            listing = client.get(base, "/api/instances") or []
        except client.ClientError:
            continue
        match = [i for i in listing if i.get("title") == title]
        if not match:
            print(
                "session %s failed to start — check the server logs" % title,
                file=sys.stderr,
            )
            return 1
        row = match[0] if isinstance(match[0], dict) else {}
        status = str(row.get("status", ""))
        if status != "loading" and not _words.is_starting(row):
            if _words.state_of(row) != "offline":
                break
    if status == "loading":
        print("still provisioning (status: loading) — watch it with `mindflock ls`")
    else:
        print("\n".join(_new_state_lines(title, row)))
    return 0


def _new_state_lines(title: str, row: dict) -> List[str]:
    """What ``mindflock new`` says once the session is up: the STATE and
    NEEDS words ``mindflock ls`` prints for it, and when it needs you, the
    one thing to do next. Never "ready" for a session that can't go on."""
    if _words.is_starting(row):
        return ["starting — see when it's ready: mindflock ls"]
    rs = _words.row_status(row)
    word = _words.state_cell(rs)
    if not rs["needs_you"]:
        return ["started — %s" % word]
    if rs["line"] == _words.wait_word("signin"):
        step = "sign in: mindflock attach %s" % title
    elif rs["state"] in ("asks", "review", "paused"):
        step = "answer it: mindflock answer %s" % title
    else:
        step = "see why: mindflock logs %s" % title
    head = "%s — %s" % (word, rs["line"]) if rs["line"] else word
    return [head, "  next:    %s" % step]


def _render_table(rows: List[List[str]], headers: List[str]) -> str:
    widths = [len(h) for h in headers]
    for row in rows:
        for i, cell in enumerate(row):
            widths[i] = max(widths[i], len(cell))
    lines = ["  ".join(h.ljust(widths[i]) for i, h in enumerate(headers)).rstrip()]
    for row in rows:
        lines.append("  ".join(c.ljust(widths[i]) for i, c in enumerate(row)).rstrip())
    return "\n".join(lines)


def _needs_you_line(base: str, instances: List[dict]) -> str:
    """The one count and its groups, as the sidebar and Needs you say it
    ("12 need you: 5 waiting · 3 stopped · 3 to check · 1 from your list"):
    the server's cards (GET /api/decisions), or, from a server without
    them, what the rows' own states say."""
    try:
        got = client.get(base, "/api/decisions")
    except client.ClientError:
        got = None
    if isinstance(got, dict) and isinstance(got.get("counts"), dict):
        return _words.count_line(_words.groups_of_bands(got["counts"]))
    return _words.count_line(_words.groups_of_rows(instances))


def _cmd_status(args: argparse.Namespace) -> int:
    """`mindflock status`: the one count line alone (SPEC §17.3)."""
    base = client.discover(args.host, args.port)
    try:
        got = client.get(base, "/api/decisions")
    except client.ClientError:
        got = None
    if args.as_json:
        if isinstance(got, dict) and isinstance(got.get("counts"), dict):
            out = {k: got.get(k) for k in ("count", "counts", "groups")}
        else:
            groups = _words.groups_of_rows(client.get(base, "/api/instances") or [])
            out = {"count": sum(groups.values()), "groups": groups}
        print(json.dumps(out, indent=2))
        return 0
    if isinstance(got, dict) and isinstance(got.get("counts"), dict):
        print(_words.count_line(_words.groups_of_bands(got["counts"])))
        return 0
    instances = [
        i for i in client.get(base, "/api/instances") or [] if isinstance(i, dict)
    ]
    print(_needs_you_line(base, instances))
    return 0


def _cmd_ls(args: argparse.Namespace) -> int:
    base = client.discover(args.host, args.port)
    instances = [
        i for i in client.get(base, "/api/instances") or [] if isinstance(i, dict)
    ]
    if args.as_json:
        # `state` is the table's CLI word (backend/words.py), never "running".
        rows = [dict(i, state=_words.state_cli(_words.state_of(i))) for i in instances]
        print(json.dumps(rows, indent=2))
        return 0
    if not instances:
        print("no sessions — create one with `mindflock new`")
        return 0
    # The server's order: the sidebar's until a person drags a row (that
    # order lives in their browser).
    now = time.time()
    rows = []
    for i in instances:
        rs = _words.row_status(i)
        rows.append(
            [
                str(i.get("title", "")),
                _words.state_cell(rs),
                _words.since_text(i.get("activity_since"), now),
                rs["line"] if rs["needs_you"] else "",
            ]
        )
    print(_render_table(rows, ["NAME", "STATE", "SINCE", "NEEDS"]))
    # Sessions another of your devices started here: where they came from
    # ("from tripwire-send on EthanLaptop2026"), and when one closes itself.
    for i in instances:
        origin = i.get("origin") if isinstance(i.get("origin"), dict) else None
        if not origin or not origin.get("label"):
            continue
        ac = i.get("auto_close") if isinstance(i.get("auto_close"), dict) else {}
        closes = ""
        if (ac or {}).get("closes_at"):
            mins = max(0, int((float(ac["closes_at"]) - time.time()) // 60))
            closes = " · closes in %d min" % mins
        print("  %s: %s%s" % (i.get("title"), origin["label"], closes))
    print()
    print(_needs_you_line(base, instances))
    return 0


def _stdout_is_tty() -> bool:
    """True when stdout is a real terminal (tmux attach needs one)."""
    try:
        return bool(sys.stdout.isatty())
    except Exception:  # noqa: BLE001 — exotic stdout replacements
        return False


def _cmd_attach(args: argparse.Namespace) -> int:
    # tmux attach-session inside a pipe/script just errors cryptically —
    # catch it up front with a pointer to the scriptable alternative.
    if not _stdout_is_tty():
        print(
            "attach needs a real terminal (running in a script? use `mindflock ls --json`)",
            file=sys.stderr,
        )
        return 1
    base = client.discover(args.host, args.port)
    inst = _resolve_title(client.get(base, "/api/instances") or [], args.title)
    tmux_name = str(inst.get("tmux_name") or "")
    if not tmux_name:  # very old server without the field — derive it
        from backend.session.tmux.tmux import to_mindflock_tmux_name

        tmux_name = to_mindflock_tmux_name(str(inst.get("title", "")))
    from backend.session import mux

    if not mux.available():
        print(
            (
                "the MindFlock session host is not installed (pywinpty)"
                if mux.IS_WINDOWS
                else "%s not found on PATH" % mux.backend()
            )
            + " — run `mindflock doctor` for install hints",
            file=sys.stderr,
        )
        return 1
    if inst.get("sleeping"):
        # Asleep (its agent stopped to free memory): wake it first, so there
        # is a tmux session to land in — the conversation resumes.
        path = "/api/instances/%s/wake" % _quote_title(str(inst.get("title", "")))
        body = _start_body(args)
        if body is None:
            client.post(base, path)
        else:
            client.post(base, path, body)
    # Replace this process with tmux so the user lands in the live session
    # (on Windows and with herdr: a session-host client in this console).
    if mux.uses_host():
        mux.exec_attach(tmux_name)
    else:
        os.execvp("tmux", ["tmux", "attach-session", "-t", "=" + tmux_name])
    return 0  # pragma: no cover — execvp does not return


def _stdin_is_tty() -> bool:
    """True when stdin is a real terminal (a ``y/N`` question needs one)."""
    try:
        return bool(sys.stdin.isatty())
    except Exception:  # noqa: BLE001 — exotic stdin replacements
        return False


def _branch_risks(base: str, titles: List[str]) -> Optional[List[dict]]:
    """``GET /api/delete-check``'s rows for ``titles`` (the branches whose
    commits are not merged or pushed), the check the app's Delete question
    makes; None when it can't be read (an older server, a failure)."""
    try:
        got = client.get(
            base,
            "/api/delete-check?titles="
            + urllib.parse.quote(",".join(titles), safe=","),
        )
    except Exception:  # noqa: BLE001 — the question then says "unless"
        return None
    rows = got.get("sessions") if isinstance(got, dict) else None
    if not isinstance(rows, list):
        return None
    return [r for r in rows if isinstance(r, dict) and r.get("title") in titles]


def _delete_question(
    titles: List[str],
    instances: list,
    risks: Optional[List[dict]],
    delete_branch: bool,
) -> str:
    """Delete's ``[y/N]`` question: the words of the app's (deleteConfirmText
    / deleteManyConfirmText), so the terminal and the app say the same
    about the folder, the branch and its commits."""
    many = len(titles) > 1
    names = ", ".join(repr(t) for t in titles)
    head = "Delete session%s %s? " % ("s" if many else "", names)
    in_place = {
        str(i.get("title"))
        for i in instances
        if isinstance(i, dict) and i.get("in_place") and i.get("title") in titles
    }
    if len(in_place) == len(titles):
        return head + (
            "%s from MindFlock; %s stay as %s are (`close` keeps %s to "
            "reopen). [y/N] "
            % (
                "This removes them" if many else "This removes it",
                "their folders and branches" if many else "its folder and branch",
                "they",
                "them" if many else "it",
            )
        )
    kept = (
        ""
        if not in_place
        else (
            " (the one working in place keeps its own)"
            if len(in_place) == 1
            else " (the %d working in place keep theirs)" % len(in_place)
        )
    )
    # Its branch by name, as the app's question says it.
    one = next(
        (
            str(i.get("branch") or "")
            for i in instances
            if isinstance(i, dict) and i.get("title") == titles[0]
        ),
        "",
    )
    its = "Its branch “%s”" % one if one and not many else "Its branch"
    moves = (
        "This stops the agent%s and ends the session%s; %s to Left "
        "over%s, uncommitted work and all (Reopen brings %s all back). "
        % (
            "s" if many else "",
            "s" if many else "",
            "their folders move" if many else "its folder moves",
            kept,
            "them" if many else "it",
        )
    )
    if delete_branch:
        branch = (
            "%s too, even with commits that are nowhere else; %s commits stay in "
            "the repository and Put back brings %s back."
            % (
                "Their branches go" if many else its + " goes",
                "their" if many else "its",
                "each branch" if many else "the branch",
            )
        )
    elif risks is None:
        branch = (
            "%s too, unless %s commits that are not merged or pushed; %s commits "
            "stay in the repository either way."
            % (
                "Their branches go" if many else its + " goes",
                "they have" if many else "it has",
                "their" if many else "its",
            )
        )
    elif risks:
        held = "; ".join(
            "%s has %s"
            % (
                "“%s”" % (r.get("branch") or r.get("title")),
                (
                    "%d commit%s that %s not merged or pushed"
                    % (
                        r["commits"],
                        "" if r["commits"] == 1 else "s",
                        "is" if r["commits"] == 1 else "are",
                    )
                    if isinstance(r.get("commits"), int) and r["commits"] > 0
                    else "commits that may not be merged or pushed"
                ),
            )
            for r in risks
        )
        stays = "it stays" if len(risks) == 1 else "they stay"
        if not many:
            branch = (
                "Its branch %s, so it stays unless you pass --delete-branch; its "
                "commits stay in the repository either way." % held
            )
        else:
            branch = (
                "The branch %s, so %s unless you pass --delete-branch; the other "
                "branches go. Their commits stay in the repository either way."
                % (held, stays)
            )
    else:
        branch = (
            "%s too; %s commits stay in the repository, and Put back brings %s "
            "back."
            % (
                "Their branches go" if many else its + " goes",
                "their" if many else "its",
                "each branch" if many else "the branch",
            )
        )
    return head + moves + branch + " [y/N] "


def _rm_sessions_in_use(payload: Optional[dict]) -> List[str]:
    """The titles in a cleanup 409's ``sessions`` list (strings or ``{"title"}``
    rows), in order, without duplicates."""
    out: List[str] = []
    for row in (payload or {}).get("sessions") or []:
        title = str(row.get("title", "") if isinstance(row, dict) else row or "")
        if title and title not in out:
            out.append(title)
    return out


#: How long `mindflock delete` waits for the folder to show in Left over: the
#: server answers once the session is out of its list, and the folder moves
#: on its teardown a moment later (core.session_teardown).
LEFT_OVER_WAIT = 10.0


def _in_left_over(base: str, title: str, since: float) -> bool:
    """Whether Left over lists ``title``'s folder, put there at ``since`` or
    later, within :data:`LEFT_OVER_WAIT` seconds."""
    end = time.time() + LEFT_OVER_WAIT
    while True:
        try:
            held = (client.get(base, "/api/leftovers") or {}).get("held") or {}
        except (client.ClientError, AttributeError):
            return False
        for it in held.get("items") or []:
            if (
                isinstance(it, dict)
                and it.get("title") == title
                and float(it.get("at") or 0) >= since - 1
            ):
                return True
        if time.time() >= end:
            return False
        time.sleep(0.25)


def _cmd_rm(args: argparse.Namespace) -> int:
    """Close or delete one or more sessions on the running server
    (``close`` / ``delete``, and their alias ``rm`` / ``rm --wipe``).

    Close: ``POST /api/instances/{title}/close`` — the agent stops, the
    worktree and branch stay on disk and the session lands in Recently closed
    (reopenable from the web UI). Delete: ``POST /api/instances/{title}/cleanup``
    — the session ends and its folder moves to Left over (the
    branch goes unless its commits are nowhere else), so it asks ``[y/N]`` on a
    terminal and refuses without ``--yes`` when stdin isn't one. Every
    ``TITLE`` may be an unambiguous prefix, like ``attach``; all titles are
    resolved before anything is ended so a typo ends nothing."""
    base = client.discover(args.host, args.port)
    instances = client.get(base, "/api/instances") or []
    titles = _resolve_titles(instances, args.title)
    listed = ", ".join(repr(t) for t in titles)
    plural = "s" if len(titles) > 1 else ""
    if args.wipe:
        if not args.yes:
            if not _stdin_is_tty():
                how, keep = (
                    ("rm --wipe", "drop --wipe")
                    if args.command == "rm"
                    else ("delete", "use `close`")
                )
                print(
                    "%s ends %s and moves the folder to Left over (Reopen "
                    "brings it all back), and "
                    "needs a terminal to confirm; pass --yes to delete without "
                    "asking (or %s to close the session%s instead)"
                    % (how, listed, keep, plural),
                    file=sys.stderr,
                )
                return 1
            dropping = bool(getattr(args, "delete_branch", False))
            try:
                answer = input(
                    _delete_question(
                        titles,
                        instances,
                        None if dropping else _branch_risks(base, titles),
                        dropping,
                    )
                )
            except (EOFError, KeyboardInterrupt):
                print("aborted", file=sys.stderr)
                return 1
            if answer.strip().lower() not in ("y", "yes"):
                print("aborted")
                return 0
        rc = 0
        for title in titles:
            since = time.time()
            try:
                client.post(
                    base,
                    "/api/instances/%s/cleanup" % _quote_title(title),
                    (
                        {"delete_branch": True}
                        if getattr(args, "delete_branch", False)
                        else None
                    ),
                )
            except client.ApiError as err:
                if err.status != 409:
                    raise
                others = _rm_sessions_in_use(err.payload)
                print(
                    "error: not deleting %r — its folder is still used by: %s"
                    % (title, ", ".join(others) or err.message or "another session"),
                    file=sys.stderr,
                )
                rc = 1
                continue
            # A session working in place keeps its folder (the user's own
            # checkout): only a worktree MindFlock made moves to Left over.
            kept = any(
                isinstance(i, dict) and i.get("title") == title and i.get("in_place")
                for i in instances
            )
            if kept:
                where = ""
            elif _in_left_over(base, title, since):
                where = ": its folder is in Left over (`mindflock leftovers`)"
            else:
                where = ": its folder is moving to Left over (`mindflock leftovers`)"
            print("deleted session %s%s" % (title, where))
        return rc
    if not args.yes:
        try:
            answer = input(
                "Close session%s %s? The agent stops; the worktree and branch are "
                "kept (Recently closed). [y/N] " % (plural, listed)
            )
        except (EOFError, KeyboardInterrupt):
            print("aborted", file=sys.stderr)
            return 1
        if answer.strip().lower() not in ("y", "yes"):
            print("aborted")
            return 0
    for title in titles:
        client.post(base, "/api/instances/%s/close" % _quote_title(title))
        print(
            "closed session %s (worktree and branch kept; see Recently closed)" % title
        )
    return 0


def _resolve_titles(instances: list, needles: List[str]) -> List[str]:
    """Every needle resolved (unambiguous prefixes ok), in order, without
    duplicates — all before anything is acted on, so a typo touches nothing."""
    titles: List[str] = []
    for needle in needles:
        title = str(_resolve_title(instances, needle).get("title", ""))
        if title not in titles:
            titles.append(title)
    return titles


def _cmd_pause_resume(args: argparse.Namespace) -> int:
    """``pause`` / ``resume``: ``POST /api/instances/{title}/pause|resume``.

    Pause stops the agent and keeps the session in the sidebar (unlike
    close, which moves it to Recently closed); resume restarts the agent in
    the same worktree — and starts a session that is not paused but whose
    agent is down or held offline (:func:`_resume_route`). Exit 1 when any
    title was refused."""
    base = client.discover(args.host, args.port)
    instances = client.get(base, "/api/instances") or []
    titles = _resolve_titles(instances, args.title)
    rows = {str(i.get("title", "")): i for i in instances if isinstance(i, dict)}
    verb = args.command
    body = _start_body(args)
    rc = 0
    for title in titles:
        route, done = verb, "%sd session %s" % (verb, title)
        if verb == "resume":
            route, done = _resume_route(rows.get(title) or {}, title)
            if route is None:
                print(done)
                continue
        path = "/api/instances/%s/%s" % (_quote_title(title), route)
        try:
            if body is None:
                client.post(base, path)
            else:
                client.post(base, path, body)
        except client.ApiError as err:
            print(
                "error: could not %s %r: %s" % (verb, title, _api_error_text(err)),
                file=sys.stderr,
            )
            rc = 1
            continue
        print(done)
    return rc


def _resume_route(row: dict, title: str) -> tuple:
    """Which route ``resume`` posts for a session in the state its row
    shows, and what to print once it worked → ``(route, line)``; ``(None,
    line)`` when there is nothing to start.

    ``resume`` means "get this session's agent going again", whatever
    stopped it: a paused session is resumed (``/resume``), a sleeping one
    woken (``/wake``), and one that is held offline or whose agent is down is
    started (``/revive``, the Start button: it releases the hold). A row with
    no status (an older server) is resumed as before."""
    status = str(row.get("status") or "")
    if not status or status == "paused":
        return "resume", "resumed session %s" % title
    if row.get("held_offline"):
        return "revive", "started session %s (it was held offline)" % title
    if row.get("sleeping"):
        return "wake", "woke %s" % title
    if str(row.get("activity") or "") == "offline":
        return "revive", "started session %s" % title
    return None, "%s is already running" % title


def _cmd_sleep_wake(args: argparse.Namespace) -> int:
    """``sleep`` / ``wake``: ``POST /api/instances/{title}/sleep|wake``.

    Sleep stops the agent CLI (and its MCP servers) to free memory, keeping
    the session; wake relaunches it, resuming the conversation. Exit 1 when
    any title was refused."""
    base = client.discover(args.host, args.port)
    instances = client.get(base, "/api/instances") or []
    titles = _resolve_titles(instances, args.title)
    rows = {str(i.get("title", "")): i for i in instances if isinstance(i, dict)}
    verb = args.command
    body = _start_body(args)
    rc = 0
    for title in titles:
        path = "/api/instances/%s/%s" % (_quote_title(title), verb)
        try:
            res = (
                client.post(base, path)
                if body is None
                else client.post(base, path, body)
            ) or {}
        except client.ApiError as err:
            print(
                "error: could not %s %r: %s" % (verb, title, _api_error_text(err)),
                file=sys.stderr,
            )
            rc = 1
            continue
        if verb == "sleep":
            freed = int(((res.get("sleeping") or {}).get("freed_mb")) or 0)
            print(
                "%s is asleep%s" % (title, (" (freed ~%d MB)" % freed) if freed else "")
            )
        elif res.get("woke"):
            print("woke %s" % title)
        else:
            row = rows.get(title) or {}
            down = row.get("held_offline") or row.get("activity") == "offline"
            print(
                "%s was not asleep%s"
                % (
                    title,
                    (
                        (
                            " (its agent is %s: `mindflock resume %s` starts it)"
                            % (
                                (
                                    "held offline"
                                    if row.get("held_offline")
                                    else "offline"
                                ),
                                title,
                            )
                        )
                        if down
                        else ""
                    ),
                )
            )
    return rc


def _cmd_rename(args: argparse.Namespace) -> int:
    """``rename OLD NEW``: ``POST /api/instances/{title}/rename``."""
    base = client.discover(args.host, args.port)
    title = str(
        _resolve_title(client.get(base, "/api/instances") or [], args.old)["title"]
    )
    try:
        res = (
            client.post(
                base, "/api/instances/%s/rename" % _quote_title(title), {"to": args.new}
            )
            or {}
        )
    except client.ApiError as err:
        print("error: could not rename %r: %s" % (title, err.message), file=sys.stderr)
        return 1
    if res.get("unchanged"):
        print("%s is already called that" % title)
    else:
        print("renamed %s -> %s" % (title, res.get("title", args.new)))
    return 0


def _closed_or_raise(base: str, instances: list, needle: str) -> dict:
    """:func:`_resolve_title`, but a session that was just closed (an
    auto-closed worker) says so — "closed 3 min ago — reopen it (mindflock
    reopen X)" — instead of "no session named"."""
    try:
        return _resolve_title(instances, needle)
    except client.ClientError:
        try:
            closed = client.get(base, "/api/recently-closed") or []
        except client.ApiError:
            closed = []
        hits = [
            e
            for e in closed
            if isinstance(e, dict) and str(e.get("title") or "") == needle
        ]
        if not hits:
            raise
        newest = max(hits, key=lambda e: str(e.get("closed_at") or ""))
        ago = ""
        try:
            import datetime as _dt

            at = _dt.datetime.fromisoformat(str(newest.get("closed_at")))
            mins = max(0, int((time.time() - at.timestamp()) // 60))
            ago = " just now" if mins == 0 else " %d min ago" % mins
        except (TypeError, ValueError):
            pass
        raise client.ClientError(
            "%s was closed%s — reopen it: mindflock reopen %s (then send again)"
            % (needle, ago, shlex.quote(needle))
        ) from None


def _cmd_reopen(args: argparse.Namespace) -> int:
    """``reopen TITLE``: the newest Recently closed entry of that title; with
    no title, the list of what can be reopened."""
    base = client.discover(args.host, args.port)
    if not args.title:
        from backend import cli_recent

        return cli_recent.print_reopenable(base)
    closed = client.get(base, "/api/recently-closed") or []
    hits = [
        e
        for e in closed
        if isinstance(e, dict) and str(e.get("title") or "") == args.title
    ]
    if not hits:
        print(
            "error: nothing called %r in Recently closed" % args.title,
            file=sys.stderr,
        )
        return 1
    newest = max(hits, key=lambda e: str(e.get("closed_at") or ""))
    try:
        res = (
            client.post(
                base,
                "/api/recently-closed/%s/reopen"
                % urllib.parse.quote(str(newest.get("id") or ""), safe=""),
                {},
                timeout=120.0,
            )
            or {}
        )
    except client.ApiError as err:
        print(
            "error: could not reopen %s: %s" % (args.title, err.message),
            file=sys.stderr,
        )
        return 1
    print("reopened %s" % (res.get("title") or args.title))
    return 0


def _cmd_search(args: argparse.Namespace) -> int:
    """``search QUERY…``: ``GET /api/session-search``; ``--handoff KEY``:
    ``GET /api/session-handoff?key=KEY``."""
    base = client.discover(args.host, args.port)
    if args.handoff:
        q = urllib.parse.urlencode(
            {"key": args.handoff, "form": "full" if args.full else "focused"}
        )
        try:
            res = client.get(base, "/api/session-handoff?" + q, timeout=60.0) or {}
        except client.ApiError as err:
            print("error: %s" % err.message, file=sys.stderr)
            return 1
        if args.as_json:
            print(json.dumps(res, indent=2))
        else:
            print(res.get("prompt") or "")
        return 0
    query = " ".join(args.query).strip()
    if not query:
        print("error: give a QUERY (or --handoff KEY)", file=sys.stderr)
        return 2
    q = urllib.parse.urlencode(
        {
            "q": query,
            "limit": max(1, min(args.limit, 100)),
            "sort": "newest" if args.newest else "relevance",
        }
    )
    res = client.get(base, "/api/session-search?" + q, timeout=60.0) or {}
    if args.as_json:
        print(json.dumps(res, indent=2))
        return 0
    st = res.get("status") or {}
    if not st.get("available", True):
        print(
            "error: %s" % (st.get("error") or "session search is unavailable"),
            file=sys.stderr,
        )
        return 1
    if not st.get("enabled"):
        print(
            "Session search is off. Turn it on in the app: Settings > General > "
            "Search past sessions (it copies conversation text into a local "
            "index).",
            file=sys.stderr,
        )
        return 1
    results = res.get("results") or []
    if not results:
        note = " (still indexing)" if st.get("indexing") else ""
        print("no matches for %r%s" % (query, note))
        return 0
    for r in results:
        when = str(r.get("updated_at") or "")[:10]
        head = "[%s] %s" % (r.get("key"), r.get("title") or "?")
        meta = " · ".join(
            x
            for x in (
                r.get("repo"),
                r.get("branch"),
                r.get("provider"),
                when,
                r.get("state"),
            )
            if x
        )
        print("%s  %s" % (head, meta))
        snippet = " ".join(str(r.get("snippet") or "").split())
        if snippet:
            print("    %s" % snippet)
        how = r.get("open") or {}
        if how.get("kind") == "select":
            print("    open: mindflock attach %s" % how.get("title"))
        elif how.get("kind") == "reopen":
            print("    open: mindflock reopen %s" % how.get("title"))
        elif how.get("command"):
            print(
                "    resume: cd %s && %s" % (how.get("folder") or ".", how["command"])
            )
    print("hand-off prompt: mindflock search --handoff KEY [--full]")
    return 0


def _cmd_allow_pr(args: argparse.Namespace) -> int:
    """``allow-pr``: 0.24.1's command, kept for whoever types it. It allows
    and saves nothing."""
    print(
        "Nothing to allow here any more. MindFlock opens someone else's pull "
        "request by itself and holds its code until you say yes on its card in "
        "Needs you."
    )
    return 0


def _cmd_send(args: argparse.Namespace) -> int:
    """``send TITLE COMPUTER``: ``POST /api/instances/{title}/send-to-device``."""
    base = client.discover(args.host, args.port)
    title = str(
        _closed_or_raise(base, client.get(base, "/api/instances") or [], args.title)[
            "title"
        ]
    )
    try:
        res = (
            client.post(
                base,
                "/api/instances/%s/send-to-device" % _quote_title(title),
                {
                    "device": args.device,
                    "note": args.note or "",
                    "via": getattr(args, "via", "auto") or "auto",
                    "paths": list(getattr(args, "paths", None) or []),
                    # A person typed it: the device says "you, from …" and
                    # never closes that session by itself.
                    "started_by": "person",
                },
                timeout=1800.0,
            )
            or {}
        )
    except client.ApiError as err:
        print("error: could not send %s: %s" % (title, err.message), file=sys.stderr)
        return 1
    print(
        "sent %s -> %s (branch %s, via %s)"
        % (title, res.get("title", "?"), res.get("branch", "?"), res.get("via", "git"))
    )
    if res.get("how"):
        print("  %s" % res["how"])
    for note in res.get("caveats") or []:
        print("  note: %s" % note, file=sys.stderr)
    return 0


def _title_for_cwd(instances: List[dict]) -> str:
    """The session whose folder holds the current directory (deepest)."""
    here = os.path.realpath(os.getcwd())
    best, depth = "", -1
    for inst in instances:
        if not isinstance(inst, dict) or "::" in str(inst.get("title") or ""):
            continue
        folder = str(inst.get("folder") or "")
        if not folder:
            continue
        f = os.path.realpath(folder)
        if (here == f or here.startswith(f + os.sep)) and len(f) > depth:
            best, depth = str(inst.get("title") or ""), len(f)
    return best


def _stdin_is_tty() -> bool:
    try:
        return sys.stdin.isatty()
    except (AttributeError, ValueError):
        return False


def _confirm_ignored(paths: List[str]) -> bool:
    """``--include-ignored`` is the person's own decision: asked at a
    terminal ("send dist/Setup.exe although git ignores it? [y/N]"), never
    taken from a shell an agent runs (no terminal there)."""
    if not _stdin_is_tty():
        print(
            "error: --include-ignored asks you to confirm at a terminal; run it "
            "yourself in one",
            file=sys.stderr,
        )
        return False
    try:
        answer = input("send %s although git ignores it? [y/N] " % ", ".join(paths))
    except EOFError:
        return False
    return answer.strip().lower() in ("y", "yes")


def _paths_for_session(paths: List[str], folder: str) -> Tuple[List[str], str]:
    """``send-files --from TITLE``: where each relative PATH points →
    ``(paths, sentence)``. Absolute paths stay as they are. A relative one is
    read against the CURRENT directory when that is inside the session's
    folder (what the shell would mean), else against the session's folder —
    not against wherever the command happened to run (which put every path
    outside the worktree). The sentence says which, "" when all are
    absolute."""
    rel = [p for p in paths if not os.path.isabs(p)]
    if not rel:
        return list(paths), ""
    here = os.path.realpath(os.getcwd())
    root = os.path.realpath(folder) if folder else ""
    if not root or here == root or here.startswith(root + os.sep):
        return [p if os.path.isabs(p) else os.path.abspath(p) for p in paths], (
            "relative paths are read from the current directory (inside that "
            "session's folder)"
            if root
            else ""
        )
    return [p if os.path.isabs(p) else os.path.join(root, p) for p in paths], (
        "relative paths are read from the session's folder %s" % root
    )


def _cmd_send_files(args: argparse.Namespace) -> int:
    """``send-files COMPUTER PATH…``: ``POST /api/instances/{title}/send-files``."""
    base = client.discover(args.host, args.port)
    instances = client.get(base, "/api/instances") or []
    if args.title:
        inst = _closed_or_raise(base, instances, args.title)
        title = str(inst["title"])
        paths, how = _paths_for_session(args.paths, str(inst.get("folder") or ""))
        if how:
            print(how)
    else:
        title = _title_for_cwd(instances)
        if not title:
            print(
                "error: run this inside a session's folder, or name it with --from TITLE",
                file=sys.stderr,
            )
            return 1
        paths = [p if os.path.isabs(p) else os.path.abspath(p) for p in args.paths]
    if getattr(args, "include_ignored", False) and not _confirm_ignored(args.paths):
        print("not sent", file=sys.stderr)
        return 1
    try:
        res = (
            client.post(
                base,
                "/api/instances/%s/send-files" % _quote_title(title),
                {
                    "device": args.device,
                    "paths": paths,
                    "note": args.note or "",
                    "to_session": args.to_session or "",
                    "include_secrets": bool(args.include_secrets),
                    "include_ignored": bool(getattr(args, "include_ignored", False)),
                    "started_by": "person",
                },
                timeout=1800.0,
            )
            or {}
        )
    except client.ApiError as err:
        print(
            "error: could not send from %s: %s" % (title, err.message), file=sys.stderr
        )
        return 1
    files = res.get("files") or []
    print(
        "sent %d file%s from %s -> %s:%s"
        % (
            len(files),
            "" if len(files) == 1 else "s",
            title,
            res.get("device", "?"),
            res.get("path", "?"),
        )
    )
    for f in files[:50]:
        print("  %s  %s" % (str(f.get("sha256", ""))[:16], f.get("path")))
    if len(files) > 50:
        print("  … and %d more" % (len(files) - 50))
    print("  total sha256 %s" % res.get("total_sha256", "?"))
    for s in res.get("skipped") or []:
        print("  left out: %s (%s)" % (s.get("path"), s.get("why")), file=sys.stderr)
    if res.get("uncommitted"):
        print("  uncommitted: %s" % ", ".join(res["uncommitted"][:20]), file=sys.stderr)
    if res.get("exec_stripped"):
        print(
            "  executable bit removed there: %s" % ", ".join(res["exec_stripped"][:20]),
            file=sys.stderr,
        )
    for p in res.get("ignored") or []:
        print("  sent although git ignores it: %s" % p, file=sys.stderr)
    if res.get("messaged"):
        print("  told %s" % res["messaged"])
    if res.get("title"):
        print("  started %s" % res["title"])
    for note in res.get("caveats") or []:
        print("  note: %s" % note, file=sys.stderr)
    return 0


def _cmd_open(args: argparse.Namespace) -> int:
    base = client.discover(args.host, args.port)
    inst = _resolve_title(client.get(base, "/api/instances") or [], args.title)
    title = str(inst.get("title", ""))
    result = client.post(base, "/api/instances/%s/ide" % title) or {}
    if result.get("opened_new"):
        print("opened %s in the IDE" % title)
    else:
        print("focused the IDE window for %s" % title)
    return 0


def _cmd_events(args: argparse.Namespace) -> int:
    base = client.discover(args.host, args.port)
    try:
        from websockets.exceptions import ConnectionClosed
        from websockets.sync.client import connect
    except ModuleNotFoundError:
        print(
            "`mindflock events` needs the websockets package.\n"
            "Reinstall with the web extra:  "
            'uv tool install --force "mindflock[web] @ '
            'git+https://github.com/MindFlock/MindFlock"\n'
            "  (or, in a source checkout:  uv sync --group web)",
            file=sys.stderr,
        )
        return 1

    url = client.ws_url(base, "/api/events")
    try:
        with connect(url) as ws:
            while True:
                try:
                    # Backlog arrives immediately; without --follow we stop at
                    # the first quiet second instead of streaming forever.
                    raw = ws.recv(timeout=None if args.follow else 1.0)
                except TimeoutError:
                    break
                print(_format_event(json.loads(raw)), flush=True)
    except ConnectionClosed:
        # A peer-initiated close is the normal way a --follow stream ends
        # (e.g. the server restarts); exit cleanly like KeyboardInterrupt.
        return 0
    except KeyboardInterrupt:
        return 0
    except OSError as err:
        print("event stream failed: %s" % err, file=sys.stderr)
        return 1
    return 0


def _format_event(env: dict) -> str:
    """One line per envelope: `HH:MM:SS event session old -> new`."""
    ts = env.get("ts")
    clock = (
        time.strftime("%H:%M:%S", time.localtime(ts))
        if isinstance(ts, (int, float))
        else "--:--:--"
    )
    parts = [clock, str(env.get("event", "?"))]
    if env.get("session"):
        parts.append(str(env["session"]))
    old, new = env.get("old"), env.get("new")
    if old is not None or new is not None:
        parts.append(
            "%s -> %s"
            % (old if old is not None else "·", new if new is not None else "·")
        )
    data = env.get("data")
    if data:
        parts.append(json.dumps(data, separators=(",", ":"), default=str))
    return "  ".join(parts)


def _quote_title(title: str) -> str:
    """A title as one URL path segment (titles may contain spaces)."""
    return urllib.parse.quote(title, safe=":@")


def _msg_recipients(instances: list, title: str, words: List[str]) -> tuple:
    """``(titles, text_words)`` for ``msg TITLE WORD...``.

    ``msg job1 job2 "rebase on main"`` used to type "job2 rebase on main"
    into job1 and nothing into job2 (close / pause / delete take several
    titles, so it is the natural guess). A leading WORD that is exactly a
    session's title is one more recipient — as long as text is left after
    it. A prefix is never enough here, and quoted text that merely starts
    with a session's name is one word and stays text."""
    titles = [str(_resolve_title(instances, title).get("title", ""))]
    known = {str(i.get("title", "")) for i in instances if isinstance(i, dict)}
    rest = list(words)
    while len(rest) > 1 and rest[0] in known:
        name = rest.pop(0)
        if name not in titles:
            titles.append(name)
    return titles, rest


def _cmd_msg(args: argparse.Namespace) -> int:
    """POST /api/instances/{title}/messages from outside the flock (``from: ""``),
    once per session named. Says who got it; exit 1 when any was refused."""
    base = client.discover(args.host, args.port)
    instances = client.get(base, "/api/instances") or []
    if args.text == ["-"]:
        titles, words = _msg_recipients(instances, args.title, [])
        text = sys.stdin.read()
    else:
        titles, words = _msg_recipients(instances, args.title, args.text)
        if words == ["-"] and len(titles) > 1:
            text = sys.stdin.read()
        else:
            text = " ".join(words)
    text = text.strip()
    if not text:
        print("error: empty message", file=sys.stderr)
        return 1
    rc = 0
    got: List[str] = []
    for title in titles:
        try:
            result = client.post(
                base,
                "/api/instances/%s/messages" % _quote_title(title),
                {"text": text, "from": "", "delivery": args.delivery},
            )
        except client.ClientError as err:
            if len(titles) == 1:
                raise
            # One refusal does not stop the rest: say who did not get it.
            print("error: not sent to %s: %s" % (title, err), file=sys.stderr)
            rc = 1
            continue
        result = result if isinstance(result, dict) else {}
        message = result.get("message")
        message = message if isinstance(message, dict) else {}
        outcome = str(result.get("delivery") or message.get("state") or "sent")
        print("sent %s to %s (%s)" % (message.get("id") or "message", title, outcome))
        got.append(title)
        if result.get("detail"):
            print("  note: %s" % result["detail"], file=sys.stderr)
    if len(titles) > 1:
        print(
            "%d of %d sessions got it: %s"
            % (len(got), len(titles), ", ".join(got) or "none")
        )
    return rc


def _cmd_run(args: argparse.Namespace) -> int:
    """POST /api/templates/{name}/run — the template's Run now, from a shell
    (or the system's own cron, or a Slack bot)."""
    base = client.discover(args.host, args.port)
    name = str(args.template or "").strip()
    made = client.post(base, "/api/templates/%s/run" % _quote_title(name), {})
    made = made if isinstance(made, dict) else {}
    print("started %s from template %s" % (made.get("title") or "a session", name))
    return 0


def _fmt_when(epoch) -> str:
    try:
        return time.strftime("%a %b %d %H:%M", time.localtime(float(epoch)))
    except (TypeError, ValueError):
        return ""


def _health_cols(info: dict) -> List[str]:
    """``[OUTCOME, MISSED]`` of a schedule's health (core.unattended
    ``health``): the last run's outcome with its reason, and the due times of
    the last day that passed with no run. Empty from an older server."""
    h = info.get("health") if isinstance(info.get("health"), dict) else {}
    state = str(h.get("state") or "")
    words = {
        "succeeded": "succeeded",
        "failed": "FAILED",
        "did_not_start": "DIDN'T START",
        "running": "running",
        "skipped": "skipped",
        "stopped": "stopped",
        "unknown": "not known",
    }.get(state, "")
    outcome = ""
    if words:
        reason = h.get("reason") if isinstance(h.get("reason"), dict) else {}
        why = str(reason.get("text") or "")
        if state == "unknown":
            why = str(h.get("text") or "")
        elif not why and state in ("failed", "did_not_start", "skipped"):
            why = str(h.get("text") or "").split(": ", 1)[-1]
        when = _fmt_when(h.get("at"))
        outcome = words + (" " + when if when else "") + (": " + why if why else "")
    missed = int(h.get("missed") or 0)
    miss = ""
    if missed:
        miss = (
            "%d (last %s)" % (missed, _fmt_when(h.get("missed_at")))
            if h.get("missed_at")
            else str(missed)
        )
    return [outcome, miss]


def _cmd_templates(args: argparse.Namespace) -> int:
    base = client.discover(args.host, args.port)
    data = client.get(base, "/api/templates") or {}
    data = data if isinstance(data, dict) else {}
    if args.as_json:
        print(json.dumps(data, indent=2))
        return 0
    items = [t for t in data.get("templates") or [] if isinstance(t, dict)]
    if not items:
        print("no templates — save one from the New dialog (Save as template…)")
        return 0
    runs = data.get("runs") if isinstance(data.get("runs"), dict) else {}
    rows = []
    for t in items:
        name = str(t.get("name", ""))
        info = runs.get(name.strip().lower()) or {}
        last = _fmt_when(info.get("last_at"))
        if last and info.get("last_session"):
            last += " → " + str(info["last_session"])
        if info.get("last_skip"):
            last = "skipped: " + str(info["last_skip"])
        elif info.get("last_error"):
            last = "failed: " + str(info["last_error"])
        nxt = _fmt_when(info.get("next_at"))
        if info.get("paused"):
            nxt = "paused"
        elif info.get("once_done"):
            # A spent one-off: its label already says how it went.
            nxt = "done"
        elif info.get("skipping_at"):
            nxt += " (skipping %s)" % _fmt_when(info.get("skipping_at"))
        rows.append(
            [
                name,
                str(info.get("schedule_label") or ""),
                nxt,
                str(t.get("autopilot") or ""),
                last,
            ]
            + _health_cols(info)
        )
    print(
        _render_table(
            rows,
            [
                "TEMPLATE",
                "SCHEDULE",
                "NEXT",
                "AUTOPILOT",
                "LAST RUN",
                "OUTCOME",
                "MISSED",
            ],
        )
    )
    if data.get("runs_here") is False and data.get("runs_on"):
        print("schedules fire on %s (the automation computer)" % data["runs_on"])
    return 0


def _flight_step(f: dict) -> dict:
    steps = f.get("steps") or []
    cur = int(f.get("cursor") or 0)
    return steps[cur] if 0 <= cur < len(steps) else {}


def _flight_needs(f: dict) -> Optional[Tuple[str, List[str]]]:
    """``(why, actions)`` for a route that waits on the person — a stop
    waiting on you, a halted or paused route — else None. ``why`` is the
    stop's own note (else the route's reason); ``actions`` are the
    ``mindflock flight`` commands that work from there."""
    state = str(f.get("state") or "")
    step = _flight_step(f)
    ss = ((f.get("step_states") or {}).get(step.get("id")) or {}) if step else {}
    detail = ss.get("detail") if isinstance(ss.get("detail"), dict) else {}
    why = str(ss.get("note") or f.get("reason") or "").strip()
    if state == "halted":
        return why or "a stop failed", ["retry", "skip", "resume", "cancel"]
    if state == "paused" and str(f.get("reason") or "") == "halt point":
        # The app's words (round 5): it waits on you before that stop.
        return "paused before %s — your halt point" % (
            step.get("title") or "its next stop"
        ), ["resume", "skip", "cancel"]
    if state == "paused":
        return why or "paused by you", ["resume", "cancel"]
    if ss.get("state") != "waiting_you" and state != "waiting_you":
        return None
    if step.get("kind") == "verify" and not detail.get("failed_reason"):
        ask = str(detail.get("ask") or "")
        if ask == "confirm":
            return (
                why or "Verify needs you: confirm what the agent checked",
                ["done (Confirm verified)", "skip", "cancel"],
            )
        if ask in ("blocked", "memory"):
            # Verify couldn't finish (or couldn't start for memory): Retry
            # verifies again, and Done there means the same.
            return why or "Verify couldn't finish", [
                "retry (verify again)",
                "skip",
                "cancel",
            ]
        return (
            why or "Verify needs you: confirm its steps in the app",
            ["confirm its steps in the app", "skip", "cancel"],
        )
    return why or "asks you", ["done", "skip", "cancel"]


def _flight_action(action: str, fid: str) -> str:
    """``"done (Confirm verified)"`` → ``mindflock flight done f_1 (Confirm
    verified)``; an action done in the app stays words."""
    if " in the app" in action:
        return action
    verb, _, words = action.partition(" ")
    return "mindflock flight %s %s%s" % (verb, fid, " " + words if words else "")


def _cmd_flights(args: argparse.Namespace) -> int:
    """GET /api/flights — what is in the air (``--all``: landed too)."""
    base = client.discover(args.host, args.port)
    data = client.get(base, "/api/flights%s" % ("?all=1" if args.all else "")) or {}
    data = data if isinstance(data, dict) else {}
    if args.as_json:
        print(json.dumps(data, indent=2))
        return 0
    items = [f for f in data.get("flights") or [] if isinstance(f, dict)]
    if not items:
        print("no routes — start one with `mindflock flight start ROUTE`")
        return 0
    rows = []
    for f in items:
        subj = f.get("subject") or {}
        subject = str(subj.get("title") or subj.get("id") or "")
        if subj.get("kind") in ("ticket", "pr", "issue") and subj.get("id"):
            subject = "%s %s%s" % (
                subj["kind"],
                "#" if subj["kind"] != "ticket" else "",
                subj["id"],
            ) + (" " + str(subj.get("title")) if subj.get("title") else "")
        step = _flight_step(f)
        where = ""
        if step:
            state = ((f.get("step_states") or {}).get(step.get("id")) or {}).get(
                "state"
            ) or ""
            where = "%d/%d %s" % (
                int(f.get("cursor") or 0) + 1,
                len(f.get("steps") or []),
                step.get("title") or step.get("kind") or "",
            )
            if state == "waiting_you":
                where += " (needs you)"
        if f.get("owed_note"):
            where += (" · " if where else "") + str(f["owed_note"])
        state = str(f.get("state") or "")
        if f.get("reason") and state not in ("running", "waiting_you"):
            state += ": " + str(f["reason"])
        rows.append(
            [
                str(f.get("id") or ""),
                str(f.get("plan_name") or f.get("plan_id") or ""),
                subject[:50],
                str(f.get("session") or ""),
                state,
                where,
            ]
        )
    print(
        _render_table(
            rows, ["ID", "SAVED ROUTE", "SUBJECT", "SESSION", "STATE", "STOP"]
        )
    )
    for f in items:
        needs = _flight_needs(f)
        if needs is None:
            continue
        why, actions = needs
        fid = str(f.get("id") or "")
        step = _flight_step(f)
        print(
            "\n%s %s%s: %s"
            % (
                fid,
                (
                    "is %s" % f.get("state")
                    if f.get("state") in ("halted", "paused")
                    else "needs you"
                ),
                " at %s" % (step.get("title") or step.get("id")) if step else "",
                why,
            )
        )
        print("  do: " + " · ".join(_flight_action(a, fid) for a in actions))
    return 0


def _resolve_plan(plans: List[dict], needle: str) -> dict:
    """A flyway by id, then by name (any case), then by a unique id or name
    prefix. Raises ``client.ClientError`` naming the choices otherwise."""
    want = needle.strip()
    low = want.lower()
    for match in (
        lambda p: p.get("id") == want,
        lambda p: str(p.get("name") or "").lower() == low,
    ):
        hits = [p for p in plans if match(p)]
        if len(hits) == 1:
            return hits[0]
    hits = [
        p
        for p in plans
        if str(p.get("id") or "").lower().startswith(low)
        or str(p.get("name") or "").lower().startswith(low)
    ]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise client.ClientError(
            "no saved route %r (run `mindflock flight plans`)" % needle
        )
    raise client.ClientError(
        "%r matches %d saved routes — say which: %s"
        % (needle, len(hits), ", ".join(str(p.get("id")) for p in hits))
    )


def _resolve_flight(flights: List[dict], needle: str) -> dict:
    """A flight by id, by its session's title, or by a unique id prefix."""
    want = needle.strip()
    for match in (
        lambda f: f.get("id") == want,
        lambda f: f.get("session") == want
        and f.get("state") not in ("done", "cancelled"),
    ):
        hits = [f for f in flights if match(f)]
        if hits:
            return hits[0]
    hits = [f for f in flights if str(f.get("id") or "").startswith(want)]
    if len(hits) == 1:
        return hits[0]
    if not hits:
        raise client.ClientError("no route %r (run `mindflock flights`)" % needle)
    raise client.ClientError(
        "%r matches %d routes — say which: %s"
        % (needle, len(hits), ", ".join(str(f.get("id")) for f in hits))
    )


def _flight_api(call):
    """Run one flights call; its ``{error, detail}`` refusal becomes the
    detail sentence (the word alone — "in_flight" — says little)."""
    try:
        return call()
    except client.AuthRejected:
        raise
    except client.ApiError as err:
        detail = (err.payload or {}).get("detail") or ""
        raise client.ClientError(detail or err.message) from None


def _flight_export(base: str, args: argparse.Namespace) -> int:
    """``mindflock flight export [ROUTE…] [-o FILE]``: GET
    /api/flights/plans/export into a file."""
    from urllib.parse import quote

    from backend.web.core import flight_share

    ids: List[str] = []
    if args.plans:
        plans = (client.get(base, "/api/flights/plans") or {}).get("plans") or []
        plans = [p for p in plans if isinstance(p, dict)]
        ids = [str(_resolve_plan(plans, n)["id"]) for n in args.plans]
    doc = _flight_api(
        lambda: client.get(
            base, "/api/flights/plans/export?ids=" + quote(",".join(ids), safe=",")
        )
    )
    text = json.dumps(doc, indent=2) + "\n"
    if args.output == "-":
        sys.stdout.write(text)
        return 0
    path = args.output or flight_share.file_name(doc)
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(text)
    names = [str(r.get("name") or "") for r in doc.get("routes") or []]
    print("wrote %s: %s" % (path, ", ".join(names)))
    print("someone else adds it with `mindflock flight import %s`" % path)
    return 0


def _flight_import(base: str, args: argparse.Namespace) -> int:
    """``mindflock flight import FILE|URL``: read the route file here (a link
    is fetched by this command, not by the server) and POST it to
    /api/flights/plans/import."""
    from backend.web.core import flight_share, flights as _flights

    src = args.source
    try:
        if src == "-":
            doc = json.load(sys.stdin)
        elif src.lower().startswith(("http://", "https://")):
            doc = flight_share.fetch_file(src)
        else:
            with open(src, encoding="utf-8") as fh:
                doc = json.load(fh)
    except _flights.PlanError as err:
        raise client.ClientError(err.message) from None
    except OSError as err:
        raise client.ClientError("can't read %s (%s)" % (src, err.strerror)) from None
    except ValueError:
        raise client.ClientError("%s is not a MindFlock route file" % src) from None
    out = _flight_api(
        lambda: client.post(base, "/api/flights/plans/import", {"file": doc})
    )
    for plan in out.get("plans") or []:
        print("added %s  %s" % (plan.get("id"), plan.get("name")))
        for note in plan.get("notes") or []:
            print("  " + note)
    for bad in out.get("errors") or []:
        print("skipped %s: %s" % (bad.get("name"), bad.get("error")))
    return 0


def _cmd_flight(args: argparse.Namespace) -> int:
    """``mindflock flight …`` — thin client over ``/api/flights``."""
    base = client.discover(args.host, args.port)
    cmd = args.flight_command or "plans"
    if cmd in ("plans", "flyways"):
        data = client.get(base, "/api/flights/plans") or {}
        data = data if isinstance(data, dict) else {}
        if getattr(args, "as_json", False):
            print(json.dumps(data, indent=2))
            return 0
        rows = []
        for p in data.get("plans") or []:
            trig = p.get("trigger") or {}
            kind = str(trig.get("kind") or "manual")
            runs = p.get("runs") or {}
            when = ""
            if kind == "schedule":
                when = str(runs.get("schedule_label") or "Not scheduled yet")
                if not trig.get("schedule"):
                    pass  # no time: never "(paused)" or "next …"
                elif trig.get("paused") or runs.get("paused"):
                    when += " (paused)"
                elif runs.get("next_at"):
                    when += " — next " + _fmt_when(runs["next_at"])
            rows.append(
                [
                    str(p.get("id") or ""),
                    str(p.get("name") or "") + (" *" if p.get("builtin") else ""),
                    kind,
                    str(len(p.get("steps") or [])),
                    when,
                ]
                + _health_cols(runs if isinstance(runs, dict) else {})
            )
        print(
            _render_table(
                rows,
                [
                    "ID",
                    "NAME",
                    "TRIGGER",
                    "STOPS",
                    "SCHEDULE",
                    "LAST OUTCOME",
                    "MISSED",
                ],
            )
        )
        print("* built-in (editable; reset it from the saved routes shelf)")
        return 0
    if cmd == "export":
        return _flight_export(base, args)
    if cmd == "import":
        return _flight_import(base, args)
    if cmd == "start":
        plans = (client.get(base, "/api/flights/plans") or {}).get("plans") or []
        plan = _resolve_plan([p for p in plans if isinstance(p, dict)], args.plan)
        body: dict = {"plan_id": plan["id"]}
        if args.title:
            inst = _resolve_title(client.get(base, "/api/instances") or [], args.title)
            body["title"] = str(inst.get("title", ""))
        repo = args.repo
        if (
            not repo
            and not args.title
            and not (plan.get("session") or {}).get("repo_path")
        ):
            repo = os.getcwd()
        if repo:
            body["repo_path"] = os.path.abspath(os.path.expanduser(repo))
        at = str(getattr(args, "at", None) or "").strip()
        if at:
            body["start_at"] = (
                at if at == "resume" else str(_flight_stop(plan, at).get("id"))
            )
        made = _flight_api(lambda: client.post(base, "/api/flights/start", body))
        f = (made or {}).get("flight") or {}
        step = _flight_step(f)
        print(
            "%s started %s — %s, at %s"
            % (
                f.get("id") or "a route",
                f.get("plan_name") or plan.get("name"),
                f.get("session") or "a new session",
                step.get("title") or "the end",
            )
        )
        return 0
    flights = (client.get(base, "/api/flights?all=1") or {}).get("flights") or []
    if cmd == "again":
        return _flight_again(base, args, [x for x in flights if isinstance(x, dict)])
    f = _resolve_flight([x for x in flights if isinstance(x, dict)], args.flight)
    fid = str(f.get("id") or "")
    if cmd == "cancel":
        _flight_api(
            lambda: client.post(base, "/api/flights/%s/cancel" % _quote_title(fid), {})
        )
        print(
            "stopped the route %s (%s stays open)"
            % (fid, f.get("session") or "its session")
        )
        return 0
    if cmd in ("pause", "resume"):
        after = _flight_api(
            lambda: client.post(
                base, "/api/flights/%s/%s" % (_quote_title(fid), cmd), {}
            )
        )
        g = (after or {}).get("flight") or {}
        nxt = _flight_step(g)
        print(
            "%s %s — %s, at %s"
            % (
                "paused" if cmd == "pause" else "carrying on with",
                fid,
                g.get("state") or "?",
                nxt.get("title") or "the end",
            )
        )
        return 0
    if cmd == "jump":
        target = _flight_stop(f, args.step)
        after = _flight_api(
            lambda: client.post(
                base,
                "/api/flights/%s/jump" % _quote_title(fid),
                {"step": str(target.get("id"))},
            )
        )
        nxt = _flight_step((after or {}).get("flight") or {})
        print(
            "jumped %s to %s — now at %s"
            % (
                fid,
                target.get("title") or target.get("id"),
                nxt.get("title") or "the end",
            )
        )
        return 0
    step = _flight_step(f)
    if not step:
        raise client.ClientError(
            "%s has no stop left (it is %s)" % (fid, f.get("state"))
        )
    payload = {"note": args.note} if cmd == "done" and args.note else {}
    after = _flight_api(
        lambda: client.post(
            base,
            "/api/flights/%s/steps/%s/%s"
            % (_quote_title(fid), _quote_title(str(step.get("id"))), cmd),
            payload,
        )
    )
    nxt = _flight_step((after or {}).get("flight") or {})
    print(
        "%s %s on %s — now at %s"
        % (
            {"done": "done:", "retry": "running again:"}.get(cmd, "skipped"),
            step.get("title") or step.get("kind"),
            fid,
            nxt.get("title") or "the end",
        )
    )
    return 0


def _flight_again(base: str, args: argparse.Namespace, flights: List[dict]) -> int:
    """``mindflock flight again ROUTE [--at STOP] [--title SESSION]`` — POST
    /api/flights/{id}/again. ROUTE may name its session: the newest route
    that ran on it (it has ended, so it is not "unfinished")."""
    want = str(args.flight or "").strip()
    on_session = sorted(
        (f for f in flights if f.get("session") == want),
        key=lambda f: -float(f.get("started") or 0),
    )
    f = on_session[0] if on_session else _resolve_flight(flights, want)
    fid = str(f.get("id") or "")
    body: dict = {}
    if args.at:
        body["at"] = str(_flight_stop(f, args.at).get("id"))
    if args.title:
        inst = _resolve_title(client.get(base, "/api/instances") or [], args.title)
        body["title"] = str(inst.get("title", ""))
    out = _flight_api(
        lambda: client.post(base, "/api/flights/%s/again" % _quote_title(fid), body)
    )
    g = (out or {}).get("flight") or {}
    nxt = _flight_step(g)
    how = {
        "branch": " (the session that holds its branch)",
        "reopened": " (reopened)",
        "restored": " (reopened: the route came back as it was)",
    }.get(str((out or {}).get("how") or ""), "")
    print(
        "%s flies %s again — %s%s, at %s"
        % (
            g.get("id") or "a route",
            fid,
            (out or {}).get("session") or g.get("session") or "?",
            how,
            nxt.get("title") or "the end",
        )
    )
    return 0


def _flight_stop(f: dict, needle: str) -> dict:
    """One of a route's stops by id (``s3``), number (``3``) or title (any
    case, a unique prefix ok). Raises ``client.ClientError`` naming them."""
    steps = [s for s in f.get("steps") or [] if isinstance(s, dict)]
    want = str(needle or "").strip()
    for s in steps:
        if s.get("id") == want:
            return s
    if want.isdigit() and 1 <= int(want) <= len(steps):
        return steps[int(want) - 1]
    low = want.lower()
    hits = [s for s in steps if str(s.get("title") or "").lower() == low] or [
        s for s in steps if str(s.get("title") or "").lower().startswith(low)
    ]
    if len(hits) == 1:
        return hits[0]
    raise client.ClientError(
        "%s has no stop %r — its stops: %s"
        % (
            f.get("id"),
            needle,
            ", ".join("%s %s" % (s.get("id"), s.get("title")) for s in steps),
        )
    )


def _cmd_inbox(args: argparse.Namespace) -> int:
    """GET /api/instances/{title}/messages — reads WITHOUT marking anything read,
    so a peek from the terminal never steals a message from the agent."""
    base = client.discover(args.host, args.port)
    inst = _resolve_title(client.get(base, "/api/instances") or [], args.title)
    title = str(inst.get("title", ""))
    query = (
        "unread=0&include_consumed=1"
        if args.include_consumed
        else "unread=1&include_consumed=0"
    )
    result = client.get(
        base,
        "/api/instances/%s/messages?%s&mark_read=0&limit=200"
        % (_quote_title(title), query),
    )
    result = result if isinstance(result, dict) else {}
    if args.as_json:
        print(json.dumps(result, indent=2))
        return 0
    messages = [m for m in result.get("messages") or [] if isinstance(m, dict)]
    if not messages:
        print(
            "no %smessages for %s" % ("" if args.include_consumed else "unread ", title)
        )
        return 0
    for m in messages:
        print(_format_message(m))
    return 0


def _format_message(m: dict) -> str:
    """One line per message: `HH:MM:SS id [state] from sender: text`."""
    ts = m.get("ts")
    clock = (
        time.strftime("%H:%M:%S", time.localtime(ts))
        if isinstance(ts, (int, float))
        else "--:--:--"
    )
    sender = str(m.get("from") or "") or "(outside the flock)"
    kind = "result " if m.get("kind") == "result" else ""
    text = " ".join(str(m.get("text") or "").split())
    if len(text) > 200:
        text = text[:199] + "…"
    return "%s  %s  [%s] %sfrom %s: %s" % (
        clock,
        m.get("id", "?"),
        m.get("state", "?"),
        kind,
        sender,
        text,
    )


def _mcp_launch() -> Tuple[str, List[str], Dict[str, str]]:
    """(python, args, env) that start the MCP server from THIS install.

    ``-P`` keeps the client's cwd off ``sys.path`` (it may hold a different
    ``backend/`` — a MindFlock checkout, say); ``PYTHONPATH`` is added only when
    this package is not importable from the interpreter's own site-packages
    (a source checkout run through ``uv run``)."""
    import sysconfig

    import backend

    pkg_root = os.path.dirname(os.path.dirname(os.path.abspath(backend.__file__)))
    paths = sysconfig.get_paths()
    site_dirs = {
        os.path.realpath(p) for p in (paths.get("purelib"), paths.get("platlib")) if p
    }
    env: Dict[str, str] = {}
    if os.path.realpath(pkg_root) not in site_dirs:
        env["PYTHONPATH"] = pkg_root
    return sys.executable, ["-P", "-m", "backend.mcp"], env


def _mcp_config_text(
    scope: Optional[str], host: Optional[str], port: Optional[int]
) -> str:
    """The registration snippets ``mindflock mcp --print-config`` prints: a
    ``claude mcp add`` line, the same entry as JSON, and a Codex TOML table
    (timeouts sized for the 1500 s waits)."""
    import shlex

    python, args, env = _mcp_launch()
    if scope:
        env["MINDFLOCK_MCP_SCOPE"] = scope
    if host:
        env["MINDFLOCK_HOST"] = host
    if port is not None:
        env["MINDFLOCK_PORT"] = str(port)
    entry: Dict[str, object] = {"type": "stdio", "command": python, "args": args}
    if env:
        entry["env"] = env
    snippet = json.dumps({"mcpServers": {"mindflock": entry}}, indent=2)
    # The server name goes FIRST: `--env` is variadic in `claude mcp add` and
    # would swallow a name placed after it ("Invalid environment variable
    # format: mindflock" — verified against Claude Code 2.1.289).
    add = ["claude", "mcp", "add", "mindflock", "--scope", "user"]
    for key, value in env.items():
        add += ["--env", "%s=%s" % (key, value)]
    add += ["--", python, *args]
    # Every TOML string via json.dumps: a JSON string literal is a valid TOML
    # basic string (same escapes), so odd paths can't break the table.
    toml = [
        "[mcp_servers.mindflock]",
        "command = %s" % json.dumps(python),
        "args = [%s]" % ", ".join(json.dumps(a) for a in args),
        'env_vars = ["TMUX", "TMUX_PANE", "TMUX_TMPDIR", "MINDFLOCK_AUTH_TOKEN"]',
        "startup_timeout_sec = 30",
        "tool_timeout_sec = 1620",
    ]
    if env:
        toml += ["", "[mcp_servers.mindflock.env]"]
        toml += ["%s = %s" % (k, json.dumps(v)) for k, v in env.items()]
    lines = [
        "# MindFlock MCP server: register it with your own agent CLI.",
        "# (Sessions MindFlock starts with Claude or Codex get it automatically.)",
        "",
        "# Claude Code (user scope):",
        " ".join(shlex.quote(a) for a in add),
        "",
        "# ...or the same entry as JSON (.mcp.json / --mcp-config):",
        snippet,
        "",
        "# Codex (~/.codex/config.toml):",
        *toml,
    ]
    return "\n".join(lines) + "\n"


def _cmd_mcp(args: argparse.Namespace) -> int:
    """``mindflock mcp``: serve MCP on stdio, or print the registration config."""
    if args.print_config:
        sys.stdout.write(_mcp_config_text(args.scope, args.host, args.port))
        return 0
    from backend import mcp as mcp_server

    argv: List[str] = []
    if args.scope:
        argv += ["--scope", args.scope]
    if args.host:
        argv += ["--host", args.host]
    if args.port is not None:
        argv += ["--port", str(args.port)]
    return mcp_server.main(argv, prog="mindflock mcp")


def _cmd_uninstall(args: argparse.Namespace) -> int:
    """Remove MindFlock's footprint outside its venv (see :mod:`backend.uninstall`).

    Runs offline against ``state.json`` — no server needed, and in fact refused
    while one is up, since tearing down worktrees under live sessions would
    leave the engine writing into deleted directories.
    """
    from backend import uninstall as uninstall_mod

    # A dry run changes nothing, so it stays allowed while a server is up —
    # that's exactly when someone wants to preview what uninstalling would do.
    if uninstall_mod.server_is_running(args.host, args.port):
        if not args.dry_run:
            print(
                "a MindFlock server is running — stop it first (close the desktop app,\n"
                "or Ctrl-C `mindflock serve`) so sessions aren't torn down underneath it.\n"
                "To preview without changing anything: mindflock uninstall --dry-run",
                file=sys.stderr,
            )
            return 1
        print(
            "note: a server is running — this preview is a snapshot, not a plan to apply as-is."
        )

    plan = uninstall_mod.build_plan()
    for warning in plan.warnings:
        print("warning: %s" % warning, file=sys.stderr)

    removable = [s for s in plan.sessions if s.removable_worktree]
    print("MindFlock uninstall")
    print()
    print("  sessions recorded:    %d" % len(plan.sessions))
    if not args.keep_worktrees:
        print("  worktrees to delete:  %d" % len(removable))
        print("  orphaned worktrees:   %d" % len(plan.orphan_worktrees))
        print("                        (deleted, not put away: nothing is kept)")
    print("  repos to clean:       %d" % len(plan.workdirs))
    if plan.run_files:
        print("  MCP run files:        %d" % len(plan.run_files))
    if args.purge:
        for path in plan.purge_dirs:
            print("  purge:                %s" % path)
        held = uninstall_mod.held_dir()
        if held:
            inside = any(
                held == d or held.startswith(d.rstrip(os.sep) + os.sep)
                for d in plan.purge_dirs
            )
            print(
                "  holding folder:       %s (%d put away: %s)"
                % (
                    held,
                    uninstall_mod.held_count(),
                    "deleted with it" if inside else "kept, it is outside the homes",
                )
            )
    else:
        print(
            "  keeping:              %s" % (", ".join(uninstall_mod.home_dirs()) or "—")
        )
    print()

    if not args.dry_run and not args.yes:
        what = "Delete the items above (deleted, not put away)"
        if args.purge:
            what += (
                " AND delete your settings, state, usage history and"
                " everything in the holding folder"
            )
        try:
            answer = input("%s? [y/N] " % what)
        except (EOFError, KeyboardInterrupt):
            print("aborted", file=sys.stderr)
            return 1
        if answer.strip().lower() not in ("y", "yes"):
            print("aborted")
            return 0

    # Leave "Your devices" first, so the others don't keep a ghost of this
    # computer (or keep it running their PR review).
    left = uninstall_mod.leave_devices(dry_run=args.dry_run)
    if left["state"] == "would":
        print("  would leave your computers (%s)" % (", ".join(left["others"]) or "—"))
    elif left["state"] == "left":
        print(
            "  left your computers%s"
            % (" — told " + ", ".join(left["others"]) if left["others"] else "")
        )
    elif left["state"] in ("partial", "failed"):
        fix = "remove this computer from one of them: mindflock devices remove %s" % (
            left["self"] or "<this computer>"
        )
        msg = "couldn't tell %s that this computer left (%s) — %s" % (
            ", ".join(left["missed"]) or "your other computers",
            "offline" if left["state"] == "partial" else left["error"] or "unreachable",
            fix,
        )
        if args.purge:
            # Purging deletes the group's key here: after this, only another
            # device can take this one off its list.
            print("warning: %s" % msg, file=sys.stderr)
        else:
            print("  note: %s" % msg)

    report = uninstall_mod.execute(
        plan,
        purge=args.purge,
        dry_run=args.dry_run,
        keep_worktrees=args.keep_worktrees,
    )
    for line in report.actions:
        print("  %s" % line)
    if not report.actions:
        print("  nothing to do")
    for line in report.errors:
        print("  ! %s" % line, file=sys.stderr)

    print()
    if args.dry_run:
        print("Dry run — nothing was changed. Re-run without --dry-run to apply.")
        return 0
    print("Done. Final step (can't run from inside the venv it deletes):")
    print("  uv tool uninstall mindflock")
    if not args.purge:
        print()
        print(
            "Your settings and history are still in %s."
            % (" and ".join(uninstall_mod.home_dirs()) or "no MindFlock home directory")
        )
        print(
            "Folders put away in the holding folder are still in %s."
            % (uninstall_mod.held_dir() or "no holding folder")
        )
        print("Re-run with --purge to delete those too.")
    return 1 if report.errors else 0


# --------------------------------------------------------------------------- #
# accounts — auth profiles (multiple Claude accounts / OpenRouter keys)
# --------------------------------------------------------------------------- #
_ACCOUNT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{0,63}$")


def _accounts_server(args) -> Optional[str]:
    """Base URL of a running server, or None (work on the local store then).

    Going through the server when one is up matters: it caches the parsed
    settings for the life of its process, so a store edited behind its back
    would not be seen until restart.
    """
    try:
        return client.discover(getattr(args, "host", None), getattr(args, "port", None))
    except client.ServerNotFound:
        return None


def _accounts_local_profiles() -> list[dict]:
    from backend.config import settings as settings_store

    settings_store.invalidate()  # another process may have written the store
    return [p.to_dict() for p in settings_store.load_settings().auth_profiles.profiles]


def _accounts_view(base: Optional[str]) -> dict:
    if base is not None:
        return client.get(base, "/api/settings/auth-profiles") or {}
    from backend.config import settings as settings_store

    settings_store.invalidate()
    s = settings_store.load_settings().auth_profiles
    return {
        "profiles": [p.to_dict() for p in s.profiles],
        "default_profile": s.default_profile,
    }


def _cmd_accounts_ls(args) -> int:
    view = _accounts_view(_accounts_server(args))
    profiles = view.get("profiles") or []
    default = view.get("default_profile") or ""
    if not profiles:
        print("No accounts configured.")
        print()
        print("  mindflock accounts add work --label 'Work'   # a second Claude login")
        print("  mindflock accounts login work                # authenticate it")
        print(
            "  mindflock accounts add or --kind openrouter --key sk-or-… --model MODEL"
        )
        return 0
    width = max(len(p.get("id", "")) for p in profiles)
    kind_w = max(len(p.get("kind", "")) for p in profiles)
    for p in profiles:
        marker = "*" if p.get("id") == default else " "
        agent = p.get("provider") or (
            "any" if p.get("kind") == "openrouter" else "claude"
        )
        cols = [p.get("kind", "").ljust(kind_w), agent.ljust(6)]
        if p.get("model"):
            cols.append(p["model"])
        if p.get("label"):
            cols.append(p["label"])
        print("%s %s  %s" % (marker, p.get("id", "").ljust(width), "  ".join(cols)))
    print()
    print(
        "'*' = default for new sessions. Switch with `mindflock accounts use ID` "
        "('default' = the CLI's own login); per-session via the app or "
        "`mindflock new --account ID`."
    )
    return 0


def _cmd_accounts_add(args) -> int:
    pid = args.id.strip().lower()
    if not _ACCOUNT_ID_RE.match(pid):
        print(
            "error: id must be lowercase letters/digits/-/_ (max 64)",
            file=sys.stderr,
        )
        return 1
    if pid == "default":
        # Reserved: the AMBIENT_ID sentinel meaning "the CLI's own login" —
        # a profile so named would resolve to no overlay at all.
        print(
            "error: 'default' is reserved (it means the CLI's own login) — "
            "pick another id",
            file=sys.stderr,
        )
        return 1
    if args.kind in ("api_key", "openrouter") and not args.key:
        print("error: --kind %s needs --key" % args.kind, file=sys.stderr)
        return 1
    profile = {
        "id": pid,
        "kind": args.kind,
        "label": args.label,
        "provider": args.provider.strip().lower(),
        "api_key": args.key,
        "model": args.model,
        "base_url": args.base_url,
        "config_dir": args.config_dir,
    }
    profile = {k: v for k, v in profile.items() if v}
    profile["kind"] = args.kind  # kind always rides along, even the default
    base = _accounts_server(args)
    if base is not None:
        view = client.get(base, "/api/settings/auth-profiles") or {}
        existing = view.get("profiles") or []
        if any(p.get("id") == pid for p in existing):
            print("error: account '%s' already exists" % pid, file=sys.stderr)
            return 1
        client.put(
            base, "/api/settings/auth-profiles", {"profiles": existing + [profile]}
        )
    else:
        from backend.config import settings as settings_store

        existing = _accounts_local_profiles()
        if any(p.get("id") == pid for p in existing):
            print("error: account '%s' already exists" % pid, file=sys.stderr)
            return 1
        settings_store.set_auth_profiles(existing + [profile])
    print("Added account '%s' (%s)." % (pid, args.kind))
    if args.kind == "account":
        print("Next: `mindflock accounts login %s` to authenticate it." % pid)
    print("Make it the default with `mindflock accounts use %s`." % pid)
    return 0


def _cmd_accounts_login(args) -> int:
    """Run the CLI's own login flow under the profile's isolation env, in THIS
    terminal — OAuth login is interactive, so it cannot go through the API."""
    from backend.providers import auth_profiles

    pid = args.id.strip().lower()
    profile = auth_profiles.get_profile(pid)
    if profile is None:
        print("error: no account '%s' — `mindflock accounts ls`" % pid, file=sys.stderr)
        return 1
    env = auth_profiles.login_env(profile)
    if not env:
        print(
            "error: '%s' is a %s profile — only 'account' profiles have a "
            "login flow (keys are injected at launch)" % (pid, profile.kind),
            file=sys.stderr,
        )
        return 1
    os.makedirs(auth_profiles.account_dir(profile), mode=0o700, exist_ok=True)
    from backend import providers
    from backend.providers import profile_home

    try:
        cmd = providers.resolve(profile.resolved_provider()).login_command()
    except Exception:  # noqa: BLE001
        cmd = ""
    cmd = cmd or profile.resolved_provider()
    # The same steps as the app's sign-in: the account's surroundings (skills,
    # settings, …) are in place first, never its login; a CLI whose login
    # wipes the current one first (codex) signs in in a staging folder and
    # is swapped in only when the new login appeared.
    res = profile_home.ensure(profile)
    if not res.get("ok", True) and res.get("reason"):
        print("note: %s" % res["reason"], file=sys.stderr)
    staged = profile_home.staged_login_command(profile, cmd)
    print(
        "Signing '%s' in with `%s` (%s)…"
        % (pid, cmd, ", ".join("%s=%s" % (k, v) for k, v in sorted(env.items())))
    )
    # shell=True: login commands are provider-authored strings (`claude /login`);
    # stdio is inherited so the OAuth flow is fully interactive.
    proc = subprocess.run(staged or cmd, shell=True, env={**os.environ, **env})
    if proc.returncode != 0:
        return proc.returncode
    who = profile_home.identity(profile)
    same = profile_home.same_account_as(profile)
    print()
    if same:
        print(
            "That's the same account as %s, so it adds no room. Sign in with a "
            "different one: `mindflock accounts login %s` (or remove it: "
            "`mindflock accounts rm %s`)." % (" and ".join(same), pid, pid)
        )
        return 1
    if who and who.get("email"):
        print(
            "Signed in as %s"
            % " · ".join(x for x in (who["email"], who.get("plan") or "") if x)
        )
    print("Done. Run sessions on it with `mindflock accounts use %s`," % pid)
    print("or pick it per-session in the app's New dialog / session header.")
    return 0


def _cmd_accounts_use(args) -> int:
    pid = args.id.strip().lower()
    target = "" if pid == "default" else pid
    base = _accounts_server(args)
    if base is not None:
        client.post(
            base, "/api/settings", {"auth_profiles": {"default_profile": target}}
        )
    else:
        from backend.config import settings as settings_store

        if target and not any(
            p.get("id") == target for p in _accounts_local_profiles()
        ):
            print("error: no account '%s'" % pid, file=sys.stderr)
            return 1
        settings_store.update_settings(auth_profiles={"default_profile": target})
    if target:
        print("New sessions now run as '%s'." % target)
    else:
        print("New sessions now use each CLI's own login (no profile).")
    print("Already-running sessions keep their identity until swapped or relaunched.")
    return 0


def _cmd_accounts_rm(args) -> int:
    pid = args.id.strip().lower()
    base = _accounts_server(args)
    if base is not None:
        view = client.get(base, "/api/settings/auth-profiles") or {}
        existing = view.get("profiles") or []
        kept = [p for p in existing if p.get("id") != pid]
        if len(kept) == len(existing):
            print("error: no account '%s'" % pid, file=sys.stderr)
            return 1
        client.put(base, "/api/settings/auth-profiles", {"profiles": kept})
    else:
        from backend.config import settings as settings_store

        existing = _accounts_local_profiles()
        kept = [p for p in existing if p.get("id") != pid]
        if len(kept) == len(existing):
            print("error: no account '%s'" % pid, file=sys.stderr)
            return 1
        settings_store.set_auth_profiles(kept)
    print(
        "Removed '%s'. Its config dir (if any) is kept — delete it yourself "
        "once you're sure." % pid
    )
    return 0


def _cmd_accounts(args) -> int:
    handler = {
        None: _cmd_accounts_ls,
        "ls": _cmd_accounts_ls,
        "add": _cmd_accounts_add,
        "login": _cmd_accounts_login,
        "use": _cmd_accounts_use,
        "rm": _cmd_accounts_rm,
    }.get(getattr(args, "accounts_command", None))
    if handler is None:  # unreachable via argparse, defensive
        return _cmd_accounts_ls(args)
    from backend.config import settings as settings_store

    try:
        return handler(args)
    except client.ClientError as err:
        print("error: %s" % err, file=sys.stderr)
        return 1
    except settings_store.SettingsUnreadable:
        # Saving would replace the broken file with defaults: say what to do.
        print("error: %s" % settings_store.UNREADABLE_HINT, file=sys.stderr)
        return 1


def _peer_link_id(base: str, needle: str) -> str:
    """A link id from an exact id or a unique prefix."""
    status = client.get(base, "/api/peer") or {}
    ids = [str(l.get("link_id") or "") for l in status.get("links") or []]
    if needle in ids:
        return needle
    hits = [i for i in ids if needle and i.startswith(needle)]
    if len(hits) == 1:
        return hits[0]
    raise client.ClientError(
        "no link matches %r" % needle if not hits else "%r is ambiguous" % needle
    )


def _format_link(link: dict) -> str:
    state = "connected" if link.get("connected") else "offline"
    perms = ",".join(k for k, v in (link.get("perms") or {}).items() if v) or "none"
    line = "%s  %-20s  %-8s  %-9s  SAS %s  peer may: %s" % (
        str(link.get("link_id") or "")[:12],
        link.get("peer_name") or "peer",
        link.get("role") or "",
        state,
        link.get("sas") or "?",
        perms,
    )
    if link.get("session_title"):
        line += "\n    shared session: %s" % link["session_title"]
    return line


def _cmd_peer(args: argparse.Namespace) -> int:
    """``mindflock peer …`` — thin client over ``/api/peer``."""
    base = client.discover(args.host, args.port)
    cmd = args.peer_command or "status"
    if cmd == "status":
        st = client.get(base, "/api/peer") or {}
        sb = st.get("sandbox") or {}
        ls = st.get("listen") or {}
        print(
            "peer links: %s"
            % ("on" if st.get("enabled") else "off (Settings → Peer links)")
        )
        print("name:       %s" % (st.get("display_name") or ""))
        if st.get("fingerprint"):
            print("identity:   %s" % st["fingerprint"])
        print(
            "sandbox:    %s"
            % ("ok" if sb.get("available") else "unavailable — %s" % sb.get("reason"))
        )
        print(
            "listener:   %s:%s (%s)"
            % (
                ls.get("host"),
                ls.get("port"),
                "listening" if ls.get("listening") else "stopped",
            )
        )
        rl = st.get("relay") or {}
        if rl.get("mode") and rl.get("mode") != "off":
            state = "up" if rl.get("running") else "down"
            if rl.get("error"):
                state += " — %s" % rl["error"]
            print("relay:      %s (%s)" % (rl.get("mode"), state))
            if rl.get("address"):
                print("relay addr: %s" % rl["address"])
        for inv in st.get("invites") or []:
            print(
                "invite:     %s (expires in %ss)"
                % (inv.get("invite_id"), inv.get("expires_in"))
            )
        for link in st.get("links") or []:
            print(_format_link(link))
        return 0
    if cmd == "links":
        links = (client.get(base, "/api/peer") or {}).get("links") or []
        if not links:
            print("no peer links")
        for link in links:
            print(_format_link(link))
        return 0
    if cmd == "invite":
        body: dict = {}
        if args.ttl is not None:
            body["ttl_s"] = args.ttl
        if args.advertise:
            body["advertise_host"] = args.advertise
        if args.reach != "auto":
            body["reach"] = args.reach
        inv = client.post(base, "/api/peer/invites", body, timeout=90.0) or {}
        if inv.get("url"):
            print(inv["url"])
        print(inv.get("code") or "")
        if (inv.get("fallback") or {}).get("text"):
            print(inv["fallback"]["text"], file=sys.stderr)
        if inv.get("relay"):
            print(
                "Send the link (or the code) to your peer (valid %ss, single use). "
                "They connect through the relay at %s — nothing to set up on "
                "their side." % (inv.get("expires_in"), inv.get("host")),
                file=sys.stderr,
            )
        else:
            print(
                "Send the link (or the code) to your peer (valid %ss, single use). "
                "They must reach %s:%s — Tailscale recommended."
                % (inv.get("expires_in"), inv.get("host"), inv.get("port")),
                file=sys.stderr,
            )
        return 0
    if cmd == "join":
        # A relay code may wait up to ~75 s for a new tunnel's name to resolve.
        link = (
            client.post(base, "/api/peer/join", {"code": args.code}, timeout=120.0)
            or {}
        )
        print(
            "%s %s"
            % (
                "reconnected to" if link.get("reconnected") else "paired with",
                link.get("peer_name") or "peer",
            )
        )
        print(
            "safety number %s — compare it with your peer (voice/chat); if it "
            "differs, unlink now." % (link.get("sas") or "?")
        )
        return 0
    if cmd == "revoke":
        iid = str(args.invite or "").strip().lower()
        client.delete(base, "/api/peer/invites/%s" % urllib.parse.quote(iid, safe=""))
        print("invite %s cancelled" % iid[:16])
        return 0
    link_id = _peer_link_id(base, args.link)
    path = "/api/peer/links/%s" % urllib.parse.quote(link_id, safe="")
    if cmd == "unlink":
        client.delete(base, path + ("?delete_files=1" if args.delete_files else ""))
        print("unlinked %s" % link_id[:12])
        return 0
    if cmd == "share":
        body = {"repo_path": os.path.abspath(os.path.expanduser(args.repo))}
        if args.branch:
            body["branch"] = args.branch
        if args.program:
            body["program"] = args.program
        res = client.post(base, path + "/share", body, timeout=300.0) or {}
        sess = res.get("session") or {}
        print("sharing; sandboxed session: %s" % (sess.get("title") or "?"))
        return 0
    if cmd == "unshare":
        res = (
            client.delete(
                base, path + "/share" + ("?delete_files=1" if args.delete_files else "")
            )
            or {}
        )
        if res.get("deleted"):
            print("unshared; folder deleted")
        else:
            print("unshared; folder kept at %s" % (res.get("folder") or "?"))
        return 0
    if cmd == "export":
        res = (
            client.post(
                base,
                path + "/export",
                {
                    "target_repo": os.path.abspath(
                        os.path.expanduser(args.target_repo)
                    ),
                    "branch_name": args.branch,
                },
                timeout=300.0,
            )
            or {}
        )
        print("exported to %s in %s" % (args.branch, args.target_repo))
        if res.get("sha"):
            print("  %s" % res["sha"])
        return 0
    if cmd == "address":
        res = client.post(base, path + "/address", {"address": args.address}) or {}
        print("link %s now dials %s" % (link_id[:12], res.get("peer_addr") or "?"))
        return 0
    print("error: unknown peer command %r" % cmd, file=sys.stderr)
    return 2


#: ``devices join COMPUTER`` (no code) polls the request this often. The server
#: drops a request after 10 minutes, so the client gives up a little later —
#: by then the server has already said "expired".
_JOIN_POLL_S = 2.0
_JOIN_WAIT_S = 660.0

#: Join states that end the wait (``waiting``/``joining`` keep it going).
#: ``idle`` means the request vanished — cancelled from the web UI, or the
#: server restarted (requests live in memory only).
_JOIN_DONE = ("joined", "denied", "expired", "error", "idle")


def _time_left(ts: object) -> str:
    """``9m`` / ``40s`` until an epoch timestamp (``0s`` once past)."""
    try:
        left = max(0, int(float(ts) - time.time()))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return "?"
    return "%dm" % (left // 60) if left >= 60 else "%ds" % left


def _confirm(question: str) -> bool:
    """A ``[y/N]`` prompt; EOF/Ctrl-C (a script, a closed stdin) is a no."""
    try:
        answer = input(question + " [y/N] ")
    except (EOFError, KeyboardInterrupt):
        print("", file=sys.stderr)
        return False
    return answer.strip().lower() in ("y", "yes")


def _fleet_status(base: str) -> dict:
    return client.get(base, "/api/fleet") or {}


def _match_device(rows: List[dict], needle: str, key_field: str) -> Optional[dict]:
    """The row whose device key is ``needle``, else the ONE whose host is
    (case-insensitive) — people type what the UI shows, which is the host."""
    for row in rows:
        if str(row.get(key_field) or "") == needle:
            return row
    low = needle.lower()
    hits = [r for r in rows if str(r.get("host") or "").lower() == low]
    if len(hits) > 1:
        raise client.ClientError(
            "%r names %d computers — use the computer name: %s"
            % (needle, len(hits), ", ".join(str(r.get(key_field)) for r in hits))
        )
    return hits[0] if hits else None


def _pending_request(status: dict, needle: str) -> dict:
    """A pending join request from its id, computer name, host, or a unique id
    prefix — so ``devices approve laptop`` works without copying an id."""
    reqs = [r for r in status.get("requests") or [] if isinstance(r, dict)]
    for r in reqs:
        if str(r.get("id") or "") == needle:
            return r
    hit = _match_device(reqs, needle, "device")
    if hit is not None:
        return hit
    pref = [r for r in reqs if needle and str(r.get("id") or "").startswith(needle)]
    if len(pref) == 1:
        return pref[0]
    if not reqs:
        raise client.ClientError("no computer is asking to join right now")
    raise client.ClientError(
        "no pending request matches %r (waiting: %s)"
        % (
            needle,
            ", ".join(str(r.get("device") or r.get("id")) for r in reqs),
        )
    )


def _print_devices(st: dict) -> None:
    """The human ``devices list`` view of the GET /api/fleet payload."""
    me = st.get("self") or {}
    me_key = str(me.get("key") or "")
    if st.get("in_fleet"):
        members = [m for m in st.get("members") or [] if isinstance(m, dict)]
        print("Your computers (%d):" % len(members))
        for m in members:
            if m.get("self"):
                glyph, state = "✓", "this computer"
            elif not m.get("reachable"):
                glyph, state = "-", m.get("reason") or "offline"
            elif m.get("same_fleet") is False:
                # Reachable but its hello names another (or no) group: it left
                # or never got the roster. Sync skips it until it re-joins.
                glyph, state = "!", "reachable, but not in this group any more"
            else:
                glyph, state = "✓", "reachable"
            if m.get("version") and not m.get("self"):
                state += " · v%s" % m["version"]
            if m.get("error"):
                state += " — %s" % m["error"]
            if m.get("automation"):
                state += " · runs PR review & issues"
            host = str(m.get("host") or m.get("key") or "")
            key = str(m.get("key") or "")
            if key and host.lower() != key.lower() and not m.get("self"):
                # The name to type, and the key its sessions are shown under
                # (<key>::<title>) — either one works in send / send-files.
                state += " · key %s" % key
            print("  %s %-20s %s" % (glyph, host, state))
        _print_automation_hint(members)
        if st.get("stale_key"):
            print(
                "! this computer's key is out of date (it was removed or re-keyed while "
                "away) — re-join: mindflock devices join COMPUTER"
            )
    else:
        print("This computer isn't joined with your other computers yet.")
    if st.get("self_reachable") is False:
        print(
            "! your other computers can't reach this one (it only listens on "
            "127.0.0.1) — Settings → Your computers → Make reachable, or `mindflock "
            "serve tailscale` with the access gate on"
        )
    for a in st.get("admitted") or []:
        if a.get("state") == "unreachable_joiner":
            print(
                "! joined, but %s isn't reachable from here: %s"
                % (a.get("host") or a.get("device"), a.get("reason") or "")
            )
    if st.get("gate_warning"):
        print(
            "! the access-token gate is off while serving beyond localhost — "
            "turn it on (Settings → Security) before joining computers"
        )
    for r in st.get("requests") or []:
        print(
            "Asking to join%s: %s · code %s — check %s shows the same code, then: "
            "mindflock devices approve %s"
            % (
                " %s" % (r.get("via_host") or r["via"]) if r.get("via") else "",
                r.get("host") or r.get("device"),
                r.get("code") or "?",
                r.get("host") or r.get("device"),
                r.get("device") or r.get("id"),
            )
        )
    for inv in st.get("invites") or []:
        print(
            "Code %s (expires in %s) — on the new computer: %s"
            % (
                inv.get("code"),
                _time_left(inv.get("expires_at")),
                inv.get("command")
                or "mindflock devices join %s %s" % (me_key, inv.get("code")),
            )
        )
    join = st.get("join") or {}
    if join.get("state") == "waiting":
        print(
            "Waiting for approval on %s — code %s (stop asking: mindflock devices "
            "cancel)"
            % (join.get("host") or join.get("device"), join.get("code") or "?")
        )
    elif join.get("state") == "joining":
        print("Joining %s…" % (join.get("host") or join.get("device")))
    others = [
        c
        for c in st.get("candidates") or []
        if isinstance(c, dict) and c.get("reachable") and not c.get("member")
    ]
    if others:
        print("Other computers on your tailnet:")
        for c in others:
            name = c.get("host") or c.get("device")
            if not int(c.get("fleet_proto") or 0):
                hint = "update MindFlock on %s first" % name
            elif c.get("has_token"):
                hint = "mindflock devices add %s" % c.get("device")
            else:
                hint = "mindflock devices join %s" % c.get("device")
            print("  %-20s %s" % (name, hint))
    peers = [p for p in st.get("tailnet_peers") or [] if isinstance(p, dict)]
    if peers:
        print("Not answering as a MindFlock you can join:")
        for p in peers:
            print(
                "  %-20s %s"
                % (p.get("host") or p.get("device"), p.get("reason") or "unreachable")
            )
        if any(p.get("outcome") == "timeout" for p in peers) and st.get("policy_grant"):
            print(
                "  (a Tailscale policy that blocks the port needs these lines — "
                "admin console → Access controls:)"
            )
            for line in str(st["policy_grant"]).splitlines():
                print("    " + line)
    if not st.get("in_fleet") and not others:
        print(
            "Make a code here with `mindflock devices add`, or run MindFlock on your "
            "other computer (same tailnet) and `mindflock devices join` it."
        )


def _print_automation_hint(members: List[dict]) -> None:
    """Warn when no member — or more than one — runs PR review and issue
    handling: both halves act on GitHub, so two devices doing it review every
    PR twice, and none means nobody does. The group's one runner is the synced
    ``github.automation_device`` (moved with Run here, never switched off),
    so this only fires while a member on an older MindFlock decides for
    itself. Older servers send no ``automation`` field at all, and a member
    too old to say comes as null: leave those out (say nothing when fewer
    than two are known)."""
    members = [m for m in members if isinstance(m.get("automation"), bool)]
    if len(members) < 2:
        return
    on = [str(m.get("host") or m.get("key")) for m in members if m.get("automation")]
    if not on:
        print(
            "! none of your computers runs PR review & issue handling — choose "
            "Run here (Settings → Your computers) on the one that should"
        )
    elif len(on) > 1:
        print(
            "! %s all run PR review & issue handling — each PR gets reviewed more "
            "than once; choose Run here (Settings → Your computers) on the one that "
            "should keep it" % ", ".join(on)
        )


def _sync_error(res: object) -> None:
    """Print the admission's ``sync_error`` (settings sync failed to start
    here) — the membership stands either way, so the exit code doesn't
    change."""
    err = res.get("sync_error") if isinstance(res, dict) else ""
    if err:
        print("! settings sync: %s" % err, file=sys.stderr)


def _withdraw_join(base: str) -> dict:
    """``DELETE /api/fleet/request``: stop asking to join — the server also
    withdraws the request on the device that was asked. It refuses (answers
    ``joining``) once that device has approved and the join is under way."""
    return client.delete(base, "/api/fleet/request", timeout=30.0) or {}


def _report_join(st: dict) -> int:
    """Print how a join ended (a ``join_status()`` dict); exit code."""
    state = st.get("state")
    host = st.get("host") or st.get("device") or "the other computer"
    if state == "joined":
        print("joined — this computer is now one of your computers, with %s" % host)
        err = st.get("sync_error") or st.get("error")
        if err:
            # The join stands; only turning settings sync on failed.
            print("! settings sync: %s" % err, file=sys.stderr)
        # A join with a code: what came along and the one thing left (T-145).
        from backend.cli_join import youre_in_lines

        more = youre_in_lines(st)
        if more:
            print(more)
        return 0
    if state == "denied":
        print("%s said no" % host, file=sys.stderr)
    elif state == "expired":
        print(
            "the request expired before %s approved it — run the command again" % host,
            file=sys.stderr,
        )
    elif state == "idle":
        print("the join request was cancelled", file=sys.stderr)
    else:
        print("error: %s" % (st.get("error") or "join failed"), file=sys.stderr)
    return 1


def _wait_for_join(base: str, host: str) -> int:
    """Poll our join request until it ends. Ctrl-C (and giving up) withdraws
    it — on the asked device too, so a late approval can't add a member
    that never collects its key."""
    deadline = time.monotonic() + _JOIN_WAIT_S
    try:
        while time.monotonic() < deadline:
            time.sleep(_JOIN_POLL_S)
            try:
                res = client.get(base, "/api/fleet/request") or {}
            except client.ServerNotFound:
                # A blip (or a restart) of our own server: keep waiting;
                # a restart loses the request and reads back as "idle".
                continue
            if res.get("state") in _JOIN_DONE:
                return _report_join(res)
    except KeyboardInterrupt:
        res = _withdraw_join(base)
        if res.get("state") == "joining":
            print(
                "\n%s already approved — the join is finishing; check it with "
                "`mindflock devices`" % host,
                file=sys.stderr,
            )
        else:
            print("\ncancelled — stopped asking %s" % host, file=sys.stderr)
        return 130
    if _withdraw_join(base).get("state") == "joining":
        print(
            "%s approved just now — the join is finishing; check it with "
            "`mindflock devices`" % host,
            file=sys.stderr,
        )
        return 1
    print("gave up waiting for %s to approve" % host, file=sys.stderr)
    return 1


def _add_paired_note(host: str) -> str:
    """What ``devices add COMPUTER`` does to settings — the other way round from
    joining: COMPUTER adopts this computer's group and starts its settings from
    here (Devices.tsx says the same beside "Add to my computers")."""
    return (
        "%s takes this computer's shared settings where this one has them; its "
        "own stay where this one has none." % host
    )


def _tailnet_advice(host: str) -> str:
    """The one cut-off removal can't make: every member holds the same key,
    so a lost or stolen device is only cut off everywhere — even from devices
    that are offline now — by taking it off the tailnet."""
    return (
        "If %s was lost or stolen, also remove it from your tailnet in the "
        "Tailscale admin console — that cuts it off everywhere at once, even "
        "from computers that are offline now." % host
    )


def _leave_devices(base: str, args: argparse.Namespace, path: str) -> int:
    """``devices leave`` (and ``devices remove <this computer>``, which the
    server treats as a leave): no re-key and no token rotation — say so."""
    if not args.yes and not _confirm(
        "Take this computer out of your computers? Settings stop syncing here. "
        "(Leaving doesn't change your computers' shared key or any access token — "
        "remove this computer from another of your computers for that.)"
    ):
        print("aborted")
        return 1
    client.post(base, path, timeout=60.0)
    print("left your computers — settings sync is off on this computer")
    return 0


#: How long ``devices bootstrap --join`` waits for a server it started, and
#: for Tailscale to be signed in (a person is opening a link meanwhile).
_BOOT_SERVER_WAIT_S = 60.0
_BOOT_TAILSCALE_WAIT_S = 600.0


def _start_server_detached(port: Optional[int] = None) -> str:
    """Start ``mindflock serve`` in the background (its own session) on
    ``port`` (default its own 8765); return the log path.

    Only stderr goes to ~/.mindflock/logs/serve.log: stdout is where the
    startup banner prints the access token and its sign-in QR, which must
    never land in a log file (the server logs a redacted banner itself)."""
    from backend import compat
    from backend.config.config import GetConfigDir

    exe = shutil.which("mindflock")
    argv = [exe, "serve"] if exe else [sys.executable, "-m", "backend.cli", "serve"]
    if port:
        argv += ["--port", str(int(port))]
    log_dir = os.path.join(GetConfigDir(), "logs")
    os.makedirs(log_dir, exist_ok=True)
    path = os.path.join(log_dir, "serve.log")
    with open(path, "ab") as fh:
        subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=fh,
            cwd=os.path.expanduser("~"),
            **compat.detached_kwargs(),
        )
    return path


def _bootstrap_port(args: argparse.Namespace) -> Optional[int]:
    """The port the CLI looks for a server on (``--port``, then
    ``MINDFLOCK_PORT``) — the one a server it starts must listen on, or it
    would wait for a server on a port nobody opens. None = the default."""
    if getattr(args, "port", None):
        return int(args.port)
    raw = (os.environ.get("MINDFLOCK_PORT") or "").strip()
    return int(raw) if raw.isdigit() else None


def _ensure_server(args: argparse.Namespace) -> str:
    try:
        return client.discover(args.host, args.port)
    except client.AuthRejected:
        raise
    except client.ServerNotFound:
        pass
    log_path = _start_server_detached(_bootstrap_port(args))
    print("Starting MindFlock in the background (log: %s)…" % log_path)
    deadline = time.monotonic() + _BOOT_SERVER_WAIT_S
    while time.monotonic() < deadline:
        time.sleep(1.0)
        try:
            return client.discover(args.host, args.port)
        except client.ServerNotFound:
            continue
    raise client.ClientError(
        "the server didn't come up — see %s, or run `mindflock serve`" % log_path
    )


def _bootstrap_tailscale(base: str) -> bool:
    """Make sure Tailscale is signed in here (the join goes over it): print
    the sign-in link and wait for it. False when it can't be."""
    h = client.get(base, "/api/tailscale/health?refresh=1") or {}
    if h.get("backend_state") == "Running":
        return True
    issue = (h.get("issues") or [{}])[0]
    if not h.get("installed"):
        print("Tailscale isn't installed here: %s" % (issue.get("message") or ""))
        if issue.get("fix"):
            print("  install it:  %s" % issue["fix"])
        print("then run the same line again.")
        return False
    print(
        "Signing this computer in to Tailscale (use the same account as your other computer)…"
    )
    try:
        r = client.post(base, "/api/tailscale/login", timeout=30.0) or {}
    except client.ApiError as err:
        print("! %s" % err, file=sys.stderr)
        if (err.payload or {}).get("fix"):
            print("  fix: %s" % err.payload["fix"], file=sys.stderr)
        return False
    if r.get("auth_url"):
        print("  open this link and sign in:  %s" % r["auth_url"])
    deadline = time.monotonic() + _BOOT_TAILSCALE_WAIT_S
    while time.monotonic() < deadline:
        time.sleep(3.0)
        h = client.get(base, "/api/tailscale/health?refresh=1") or {}
        if h.get("backend_state") == "Running":
            print("✓ Tailscale signed in")
            return True
    print("Tailscale still isn't signed in — finish it, then run the same line again.")
    return False


#: What Settings → Your devices → Make reachable saves (useMakeReachable.ts): the
#: tailnet bind AND the access gate, together — never one without the other.
_REACHABLE = {"serve_mode": "tailscale", "auth_mode": "on"}


def _bootstrap_reachable(base: str, args: argparse.Namespace) -> str:
    """A fresh install listens on 127.0.0.1 only, so the device it joins
    couldn't reach it back. Do what Make reachable does — before the join, so
    the admitting device's re-probe finds it — wait out the restart that
    save triggers, and return the server's base URL."""
    try:
        st = _fleet_status(base)
    except client.ClientError:
        return base
    if st.get("self_reachable") is not False:
        return base
    print(
        "Making this computer reachable from your other computers "
        "(Tailscale mode + access gate on)…"
    )
    try:
        r = client.post(
            base, "/api/settings", {"general": dict(_REACHABLE)}, timeout=30.0
        )
    except client.ClientError as err:
        print(
            "! couldn't (%s) — afterwards: Settings → Your computers → Make reachable"
            % err,
            file=sys.stderr,
        )
        return base
    if isinstance(r, dict) and r.get("restarting"):
        time.sleep(2.0)
        client.reset_auth_token()  # the gate's token, made at boot
        deadline = time.monotonic() + _BOOT_SERVER_WAIT_S
        while time.monotonic() < deadline:
            try:
                base = client.discover(args.host, args.port)
                break
            except client.ServerNotFound:
                time.sleep(1.0)
                client.reset_auth_token()
    print(
        "✓ reachable on your tailnet, with the access gate on — this computer's "
        "access token (for its sign-in page or your phone): mindflock token"
    )
    return base


def _bootstrap_join(base: str, pair: str, args: argparse.Namespace) -> int:
    """``devices bootstrap --join 'COMPUTER CODE'`` on a brand-new computer."""
    tokens = (pair or "").split()
    if len(tokens) < 2:
        raise client.ClientError(
            "--join wants 'COMPUTER CODE' (what Add a computer shows)"
        )
    device, code = tokens[0].lower(), "".join(tokens[1:])
    if not _bootstrap_tailscale(base):
        return 1
    base = _bootstrap_reachable(base, args)
    try:
        client.post(base, "/api/devices/refresh", timeout=30.0)
    except client.ClientError:
        pass  # discovery also runs on its own
    print("Joining %s…" % device)
    try:
        res = (
            client.post(
                base, "/api/fleet/join", {"device": device, "code": code}, timeout=60.0
            )
            or {}
        )
        return _report_join(res)
    except client.ApiError as err:
        if "wrong or expired" not in str(err):
            print("error: %s" % err, file=sys.stderr)
            return 1
    # Setting up took longer than the code lives: ask instead, and the person
    # approves on the other computer after comparing the 6-digit code.
    print(
        "The code expired while this computer was being set up — asking %s instead."
        % device
    )
    res = (
        client.post(base, "/api/fleet/request", {"device": device}, timeout=30.0) or {}
    )
    if res.get("state") in _JOIN_DONE:
        return _report_join(res)
    host = res.get("host") or device
    print(
        "Approve on %s (Settings → Your computers); check it shows code %s  (Ctrl-C to stop asking)"
        % (host, res.get("code") or "?")
    )
    return _wait_for_join(base, host)


def _print_bootstrap(b: dict) -> None:
    """``devices bootstrap``: the line for a brand-new computer."""
    # The line alone on stdout (scriptable); the rest on stderr.
    print(b.get("line") or "")
    pin = (
        "pinned to MindFlock %s, the version this computer runs" % b.get("ref")
        if b.get("pinned")
        else "this is a development build, so it installs main"
    )
    desk = b.get("desktop") or {}
    print(
        "Run that on the new computer (macOS, Linux or WSL): it installs MindFlock "
        "(%s), signs in to Tailscale if needed, makes itself reachable, and joins your computers.\n"
        "Desktop app instead: install it from %s, then Settings → Your computers → "
        "Paste a code:  %s\n"
        "Single-use code, expires in %s — if it runs out, the new computer asks "
        "this one to approve instead."
        % (
            pin,
            desk.get("download") or "the releases page",
            desk.get("paste") or "",
            _time_left(b.get("expires_at")),
        ),
        file=sys.stderr,
    )


def _join_anywhere(args: argparse.Namespace, code: str) -> int:
    """``mindflock join mfd1:…`` — the new computer joins through the other
    one's private tunnel (and turns "Reach my computers from anywhere" on here,
    unless ``--no-anywhere``); waits for the join to finish. The server
    answers 409 ``needs_confirm`` first: what the other computer will be able
    to do, the safety number to compare and — when this one is in another
    group — that it leaves it. Asked here unless ``--yes``."""
    base = client.discover(args.host, args.port)
    reachable = not getattr(args, "no_anywhere", False)
    body = {"code": code, "reachable": reachable}
    if getattr(args, "yes", False):
        body.update(confirm=True, leave_group=True)
    try:
        st = client.post(base, "/api/devices/anywhere/join", body) or {}
    except client.ApiError as err:
        info = err.payload or {}
        if err.status != 409 or not info.get("needs_confirm"):
            raise
        print(info.get("text") or "", file=sys.stderr)
        print(info.get("safety_text") or "", file=sys.stderr)
        if info.get("leave_text"):
            print(info["leave_text"], file=sys.stderr)
        if reachable:
            print(
                "It also turns on Reach my computers from anywhere here "
                "(--no-anywhere to leave it off).",
                file=sys.stderr,
            )
        question = (
            "Leave that group and join"
            if info.get("other_group")
            else "It's my own computer — join"
        )
        if not _confirm(question):
            print(
                "not joined (to join without being asked — only with a code you "
                "made yourself — add --yes)",
                file=sys.stderr,
            )
            return 1
        body.update(confirm=True, leave_group=bool(info.get("other_group")))
        st = client.post(base, "/api/devices/anywhere/join", body) or {}
    deadline = time.time() + 240.0
    while st.get("state") in ("joining", "finishing") and time.time() < deadline:
        time.sleep(2.0)
        st = _fleet_status(base).get("join") or {}
    state = st.get("state")
    host = st.get("host") or st.get("device") or "your other computer"
    if state == "joined":
        print("joined %s's computers" % host)
        if st.get("note"):
            print(st["note"])
        if st.get("error"):
            print(st["error"], file=sys.stderr)
        return 0
    raise client.ClientError(st.get("error") or "the join didn't finish (%s)" % state)


def _read_code() -> str:
    """The code when none was given as an argument: asked for (not echoed)
    on a terminal, else read from stdin — so it never lands in the shell
    history or in ``ps``."""
    if sys.stdin is not None and sys.stdin.isatty():
        import getpass

        try:
            return getpass.getpass("Paste the code (it isn't shown): ").strip()
        except (EOFError, KeyboardInterrupt):
            print("", file=sys.stderr)
            return ""
    try:
        return (sys.stdin.read(8192) if sys.stdin is not None else "").strip()
    except OSError:
        return ""


def _cmd_join(args: argparse.Namespace) -> int:
    """``mindflock join CODE`` — route any pasted code by its format
    (:func:`backend.web.core.fleet.classify_code`): a peer invite goes to
    ``peer join``, one of your computers' codes to ``devices join``."""
    from backend.peer.invite import code_from_text
    from backend.web.core.fleet import classify_code

    text = " ".join(args.text or [])
    if not text.strip():
        text = _read_code()
    from backend.peer.fleet_pair import code_from_text as device_code_from_text

    if device_code_from_text(text):
        # A long code from one of your devices that isn't on this network
        # (docs/devices-anywhere.md §7): joined through its private tunnel.
        return _join_anywhere(args, device_code_from_text(text))
    # An invite link too, URL-encoded or not (…/join#mfp2%3A…).
    peer_code = code_from_text(text)
    hit = {"kind": "peer", "code": peer_code} if peer_code else classify_code(text)
    if hit["kind"] == "peer":
        return _cmd_peer(
            argparse.Namespace(
                host=args.host, port=args.port, peer_command="join", code=hit["code"]
            )
        )
    if hit["kind"] != "device":
        raise client.ClientError(
            "that isn't a code MindFlock knows — your computers' codes look like "
            "ABCD-EFGH, someone's invite starts with mfp1: or mfp2:"
        )
    device = hit["device"]
    if not device:
        base = client.discover(args.host, args.port)
        st = _fleet_status(base)
        from backend.web.core.join_flock import joinable as _joinable

        # The same rule as Join your flock on the page (one computer: that
        # one; several: name it — the code is never tried on each).
        joinable = _joinable(st.get("candidates") or [])
        if len(joinable) != 1:
            raise client.ClientError(
                "which computer showed that code? run: mindflock devices join "
                "COMPUTER %s%s"
                % (
                    hit["code"],
                    (
                        " (one of: %s)"
                        % ", ".join(str(c.get("device")) for c in joinable)
                        if joinable
                        else " — no other MindFlock can be joined right now"
                    ),
                )
            )
        device = str(joinable[0].get("device"))
    return _cmd_devices(
        argparse.Namespace(
            host=args.host,
            port=args.port,
            devices_command="join",
            device=device,
            code=[hit["code"]],
            yes=args.yes,
        )
    )


#: How long ``devices add-ssh`` waits for one step (an install downloads uv,
#: Python and the app there).
_SSH_STEP_WAIT_S = 960.0


def _print_ssh_plan(plan: dict, only: Optional[str] = None) -> None:
    """The dry run: each step, the ssh command and the script it feeds."""
    for i, st in enumerate(plan.get("steps") or [], 1):
        if only and st.get("name") != only:
            continue
        mark = (
            "changes that computer" if st.get("changes_remote") else "read-only there"
        )
        print("%d. %s — %s (%s)" % (i, st.get("name"), st.get("what"), mark))
        print("   $ %s" % st.get("command"))
        script = str(st.get("script") or "").rstrip("\n")
        if script:
            print("   stdin:")
            for line in script.splitlines():
                print("     " + line)


def _ssh_wait(base: str, dev_id: str) -> dict:
    """Poll the device until no step runs (or the budget is spent)."""
    deadline = time.monotonic() + _SSH_STEP_WAIT_S
    rec: dict = {}
    while time.monotonic() < deadline:
        rec = (
            client.get(
                base, "/api/devices/ssh/%s" % urllib.parse.quote(dev_id, safe="")
            )
            or {}
        )
        if not rec.get("running"):
            return rec
        time.sleep(1.0)
    raise client.ClientError(
        "still running after %d s — see Settings → Your computers"
        % int(_SSH_STEP_WAIT_S)
    )


def _cmd_devices_add_ssh(args: argparse.Namespace, base: str) -> int:
    """``mindflock devices add-ssh USER@HOST`` (also ``device add-ssh``): the
    Settings → Your computers → Add over SSH flow from a terminal. Everything
    runs in the server (core.ssh_device); this prints each step's outcome
    and asks before anything is installed or started there."""
    body = {
        "target": args.target,
        "ssh_port": args.ssh_port,
        "remote_port": args.remote_port,
    }
    plan = client.post(base, "/api/devices/ssh/plan", body) or {}
    if args.dry_run:
        print("Adding %s over SSH would run (nothing was run):" % plan.get("target"))
        _print_ssh_plan(plan)
        return 0
    rec = client.post(base, "/api/devices/ssh", body) or {}
    dev_id = str(rec.get("id") or "")
    print("checking %s over ssh…" % rec.get("target"))
    tried: set = set()
    posted: Dict[str, int] = {}
    while True:
        rec = _ssh_wait(base, dev_id)
        for name in ("probe", "install", "start", "forward", "pair"):
            st = (rec.get("steps") or {}).get(name) or {}
            if (
                st.get("state") in ("ok", "failed")
                and (name, st.get("at")) not in tried
            ):
                tried.add((name, st.get("at")))
                print(
                    "%s %s: %s"
                    % (
                        "✓" if st["state"] == "ok" else "✗",
                        name,
                        st.get("text") or st["state"],
                    )
                )
                if (
                    st["state"] == "failed"
                    and name in ("install", "start")
                    and st.get("output")
                ):
                    print("  output there (last lines):")
                    for line in str(st["output"]).splitlines()[-25:]:
                        print("    " + line)
        state, nxt = str(rec.get("state") or ""), str(rec.get("next") or "")
        if state == "paired":
            dev = rec.get("device")
            print(
                "connected: %s — its sessions show here as %s::<title> (forward %s)"
                % (dev, dev, (rec.get("forward") or {}).get("local") or "")
            )
            return 0
        last = (rec.get("steps") or {}).get(nxt) or {}
        posted[nxt] = posted.get(nxt, 0) + 1
        if not nxt or last.get("state") == "failed" or posted[nxt] > 2:
            print("! %s" % (rec.get("text") or state), file=sys.stderr)
            if rec.get("fix"):
                print(
                    "  run this once yourself, then try again:\n    %s" % rec["fix"],
                    file=sys.stderr,
                )
            return 1
        if nxt in ("install", "start"):
            how = (rec.get("assess") or {}).get("start_how") or "service"
            if nxt == "start" and how == "background":
                plan = (
                    client.post(
                        base,
                        "/api/devices/ssh/plan",
                        dict(body, start_how="background"),
                    )
                    or plan
                )
            print("\n%s\nNext, on %s:" % (rec.get("text") or "", rec.get("target")))
            _print_ssh_plan(plan, only=nxt)
            if not args.yes and not _confirm("Run this on %s?" % rec.get("target")):
                print(
                    "stopped before %s — run the same command again to continue" % nxt
                )
                return 1
            client.post(
                base,
                "/api/devices/ssh/%s/step" % urllib.parse.quote(dev_id, safe=""),
                {"step": nxt, "confirm": True},
            )
            print(
                "%s…"
                % ("installing (a few minutes)" if nxt == "install" else "starting")
            )
            continue
        client.post(
            base,
            "/api/devices/ssh/%s/step" % urllib.parse.quote(dev_id, safe=""),
            {"step": nxt},
        )
        print(
            "%s…"
            % {"pair": "connecting", "forward": "forwarding", "probe": "checking"}.get(
                nxt, nxt
            )
        )


def _cmd_devices(args: argparse.Namespace) -> int:
    """``mindflock devices …`` — thin client over ``/api/fleet`` (Settings →
    Your computers in the UI). The server does the device-to-device talking; the CLI
    only ever reaches its own server."""
    cmd = args.devices_command or "list"
    if cmd == "bootstrap" and getattr(args, "join", None):
        # The new computer: there may be no server yet — start one.
        return _bootstrap_join(_ensure_server(args), args.join, args)
    base = client.discover(args.host, args.port)
    if cmd == "add-ssh":
        return _cmd_devices_add_ssh(args, base)
    if cmd == "bootstrap":
        _print_bootstrap(client.post(base, "/api/fleet/bootstrap") or {})
        return 0
    if cmd == "list":
        st = _fleet_status(base)
        if getattr(args, "as_json", False):
            print(json.dumps(st, indent=2))
        else:
            _print_devices(st)
        return 0
    if cmd == "add":
        if args.device:
            st = _fleet_status(base)
            cand = _match_device(
                [c for c in st.get("candidates") or [] if isinstance(c, dict)],
                args.device,
                "device",
            )
            device = str(cand.get("device")) if cand else args.device
            host = str((cand or {}).get("host") or device)
            if cand and cand.get("member"):
                # A member whose hello lags the group: adding it again would
                # reset its settings to this computer's.
                raise client.ClientError("%s is already one of your computers" % host)
            if not args.yes and not _confirm(
                "%s Add %s to your computers?" % (_add_paired_note(host), host)
            ):
                print("not added")
                return 1
            # Talks to the other device and adopts it there: allow for its
            # settings-sync kick-off, not just one round-trip.
            res = client.post(
                base, "/api/fleet/add-paired", {"device": device}, timeout=60.0
            )
            print("added %s to your computers" % ((cand or {}).get("host") or device))
            _sync_error(res)
            return 0
        inv = client.post(base, "/api/fleet/invite") or {}
        code = str(inv.get("code") or "")
        if inv.get("warning") == "local_only":
            print(
                "! this computer is local-only (bound to 127.0.0.1): the new one "
                "can't reach it to use this code. Make it reachable first — "
                "Settings → Your computers → Make reachable, or `mindflock serve "
                "tailscale` with the access gate on.",
                file=sys.stderr,
            )
        # The code alone on stdout (scriptable); the instructions on stderr.
        print(code)
        print(
            "On the other computer run:  %s\n(or there: Settings → Your computers → "
            "choose %s → Enter code). Single use, expires in %s."
            % (
                inv.get("command")
                or "mindflock devices join %s %s" % (inv.get("device") or "?", code),
                inv.get("device") or "this computer",
                _time_left(inv.get("expires_at")),
            ),
            file=sys.stderr,
        )
        return 0
    if cmd == "join":
        st = _fleet_status(base)
        cand = _match_device(
            [c for c in st.get("candidates") or [] if isinstance(c, dict)],
            args.device,
            "device",
        )
        device = str(cand.get("device")) if cand else args.device
        code = " ".join(args.code).strip()
        host = (cand or {}).get("host") or device
        pending = st.get("join") or {}
        if pending.get("state") in ("waiting", "joining"):
            asked = {str(pending.get(k) or "").lower() for k in ("device", "host")}
            same = bool({device.lower(), args.device.lower()} & (asked - {""}))
            if code or not same:
                raise client.ClientError(
                    "already asking %s to join — stop that first: mindflock devices "
                    "cancel" % (pending.get("host") or pending.get("device"))
                )
            # The same request is still out (this command was interrupted, or
            # it was made in the app): wait for it instead of failing.
            print(
                "Still waiting for %s; check it shows code %s  (Ctrl-C to stop asking)"
                % (pending.get("host") or host, pending.get("code") or "?")
            )
            return _wait_for_join(base, pending.get("host") or host)
        if not args.yes and not _confirm(
            "This computer takes %s's shared settings where %s has them; your own "
            "stay where it has none. Join %s's computers?" % (host, host, host)
        ):
            print("not joined")
            return 1
        if code:
            # Redeem + adopt + first settings pull happen server-side.
            res = (
                client.post(
                    base,
                    "/api/fleet/join",
                    {"device": device, "code": code},
                    timeout=60.0,
                )
                or {}
            )
            return _report_join(res)
        res = (
            client.post(base, "/api/fleet/request", {"device": device}, timeout=30.0)
            or {}
        )
        if res.get("state") in _JOIN_DONE:
            return _report_join(res)
        host = res.get("host") or host
        print(
            "Approve on %s; check it shows code %s  (Ctrl-C to stop asking)"
            % (host, res.get("code") or "?")
        )
        return _wait_for_join(base, host)
    if cmd == "cancel":
        before = (_fleet_status(base).get("join") or {}).get("state")
        if before not in ("waiting", "joining"):
            print("not asking to join anything")
            return 0
        res = _withdraw_join(base)
        if res.get("state") == "joining":
            print(
                "too late to cancel — %s already approved; the join is finishing"
                % (res.get("host") or res.get("device") or "the other computer"),
                file=sys.stderr,
            )
            return 1
        print("stopped asking to join")
        return 0
    if cmd in ("approve", "deny"):
        req = _pending_request(_fleet_status(base), args.request)
        who = req.get("host") or req.get("device")
        if cmd == "approve" and not args.yes:
            # The code is the whole defence against approving a stranger who
            # asked at the same moment — make the person look at it.
            if not _confirm(
                "%s wants to join your computers — code %s. Does %s show the same "
                "code? Approve?" % (who, req.get("code") or "?", who)
            ):
                print(
                    "not approved (deny it with `mindflock devices deny %s`)"
                    % (req.get("device") or req.get("id"))
                )
                return 1
        path = "/api/fleet/requests/%s/%s" % (
            urllib.parse.quote(str(req.get("id") or ""), safe=""),
            cmd,
        )
        # A request waiting on another of your devices: the answer goes
        # there (``via``), with the code shown here.
        body = (
            {"via": req["via"], "code": req.get("code") or ""}
            if req.get("via")
            else None
        )
        # Approving also starts settings sync here (after_admit): allow for
        # that, not just one round-trip.
        res = client.post(base, path, body, timeout=60.0)
        print(
            "approved %s — it joins your computers now" % who
            if cmd == "approve"
            else "denied %s" % who
        )
        _sync_error(res)
        return 0
    if cmd == "remove":
        st = _fleet_status(base)
        members = [m for m in st.get("members") or [] if isinstance(m, dict)]
        m = _match_device(members, args.device, "key")
        if m is None:
            raise client.ClientError(
                "%r isn't one of your computers (%s)"
                % (args.device, ", ".join(str(x.get("key")) for x in members) or "none")
            )
        who = m.get("host") or m.get("key")
        if m.get("self"):
            # The server answers a self-removal by leaving ({"left": true}):
            # no new key, no token rotation — ask and report it as a leave.
            return _leave_devices(
                base,
                args,
                "/api/fleet/members/%s/remove"
                % urllib.parse.quote(str(m.get("key")), safe=""),
            )
        rotate = not args.keep_tokens
        if not args.yes and not _confirm(
            "Remove %s from your computers? It stops getting settings and ticket "
            "claims, your other computers get a new shared key, and %s %s"
            % (
                who,
                (
                    "every computer's own access token is replaced (phones and "
                    "other places holding one need the new token)."
                    if rotate
                    else "access tokens it already holds KEEP working "
                    "(--keep-tokens)."
                ),
                _tailnet_advice(who),
            )
        ):
            print("aborted")
            return 1
        res = (
            client.post(
                base,
                "/api/fleet/members/%s/remove"
                % urllib.parse.quote(str(m.get("key")), safe=""),
                {"rotate_tokens": rotate},
                timeout=60.0,
            )
            or {}
        )
        if res.get("left"):
            # Matched by host but it was this computer after all.
            print("left your computers — settings sync is off on this computer")
            return 0
        print("removed %s" % who)
        if res.get("rekeyed"):
            print("new key sent to: %s" % ", ".join(map(str, res["rekeyed"])))
        missed = [str(x) for x in res.get("missed") or []]
        if missed:
            # Not lost: the others keep the old key a while and hand the new
            # one over on their next contact with it.
            print(
                "%s offline — %s the new key when %s back"
                % (
                    ", ".join(missed) + (" were" if len(missed) > 1 else " was"),
                    "they get" if len(missed) > 1 else "it gets",
                    "they're" if len(missed) > 1 else "it's",
                )
            )
        if res.get("rotated"):
            print("new access token on: %s" % ", ".join(map(str, res["rotated"])))
        if res.get("rotate_failed"):
            print(
                "! couldn't replace the access token on %s — do it there "
                "(Settings → Security)" % ", ".join(map(str, res["rotate_failed"])),
                file=sys.stderr,
            )
        print(_tailnet_advice(who))
        return 0
    if cmd == "leave":
        return _leave_devices(base, args, "/api/fleet/leave")
    if cmd == "update":
        from backend import cli_update

        return cli_update.cmd_devices_update(args)
    print("error: unknown devices command %r" % cmd, file=sys.stderr)
    return 2


_SESSION_COMMANDS: dict[str, Callable[[argparse.Namespace], int]] = {
    "new": lambda args: _cli_plain().cmd_new(args),
    "logs": lambda args: _cli_plain().cmd_logs(args),
    "diff": lambda args: _cli_plain().cmd_diff(args),
    "wait": lambda args: _cli_plain().cmd_wait(args),
    "answer": lambda args: _cli_plain().cmd_answer(args),
    "ls": _cmd_ls,
    "status": _cmd_status,
    "attach": _cmd_attach,
    "close": _cmd_rm,
    "delete": _cmd_rm,
    "rm": _cmd_rm,
    "pause": _cmd_pause_resume,
    "resume": _cmd_pause_resume,
    "sleep": _cmd_sleep_wake,
    "wake": _cmd_sleep_wake,
    "rename": _cmd_rename,
    "send": _cmd_send,
    "allow-pr": _cmd_allow_pr,
    "send-files": _cmd_send_files,
    "hub": lambda args: _cli_hub_mod().cmd_hub(args),
    "reopen": _cmd_reopen,
    "recent": lambda args: _cli_recent().cmd_recent(args),
    "put-away": lambda args: _cli_recent().cmd_put_away(args),
    "search": _cmd_search,
    "open": _cmd_open,
    "events": _cmd_events,
    "msg": lambda args: _cli_plain().cmd_msg(args),
    "inbox": _cmd_inbox,
    "run": _cmd_run,
    "templates": _cmd_templates,
    "flights": _cmd_flights,
    "flight": _cmd_flight,
    "peer": _cmd_peer,
    "devices": _cmd_devices,
    "join": _cmd_join,
    "update": lambda args: _cli_update().cmd_update(args),
    "restart": lambda args: _cli_update().cmd_restart(args),
}


def _cli_plain():
    from backend import cli_plain

    return cli_plain


def _cli_hub_mod():
    from backend import cli_hub

    return cli_hub


def _cli_recent():
    from backend import cli_recent

    return cli_recent


def _cli_update():
    from backend import cli_update

    return cli_update


def _utf8_console() -> None:
    """On Windows a piped stdout is the ANSI code page (cp1252), which can't
    print the ✓ / ✗ the CLI prints: write UTF-8 there instead (a console
    takes it; an installer reading the pipe decodes it)."""
    if os.name != "nt":
        return
    for stream in (sys.stdout, sys.stderr):  # pragma: no cover - Windows
        try:
            if (getattr(stream, "encoding", "") or "").lower().replace(
                "-", ""
            ) != "utf8":
                stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):
            pass


def main(argv: Optional[List[str]] = None) -> int:
    """Parse ``argv`` and dispatch to the matching subcommand; return the exit code.

    ``slot`` is dispatched before the parser is even built (it wraps commit
    hooks: startup cost matters, and its command's flags must pass through),
    and so are ``agent`` and ``guide`` (:mod:`backend.mcp.agent_cli`: flags
    generated per tool, JSON errors).
    ``doctor``, ``mcp`` and the J1 session commands
    (new/ls/attach/close/delete/rm/pause/resume/sleep/wake/open/events/msg/inbox/run/
    templates/flights/flight) run in-process; any other invocation — including no subcommand at all — falls
    through to ``serve``. A session command that can't reach a server turns the
    :class:`client.ServerNotFound` / :class:`client.ClientError` into a one-line
    stderr message and exit 1, never a traceback.
    """
    _utf8_console()
    argv = sys.argv[1:] if argv is None else list(argv)
    if argv[:1] == ["slot"]:
        # Before the big parser on purpose: `slot` wraps every commit's test
        # run, takes its own options and passes everything after `--` through
        # verbatim (argparse would eat a wrapped command's own flags).
        from backend import slot

        return slot.main(argv[1:])
    if argv[:2] == ["device", "add-ssh"]:
        # `mindflock device add-ssh` reads naturally in the singular too.
        argv = ["devices"] + argv[1:]
    if argv[:2] == ["serve", "service"]:
        # `serve service install|status|uninstall` (backend.service): before
        # the big parser, whose `serve` takes an optional positional mode word
        # that a nested subcommand can't share.
        from backend import service

        return service.main(argv[2:])
    if argv[:1] in (["agent"], ["guide"]):
        # Before the big parser too: `agent` builds each tool's flags from the
        # MCP tool's own schema (backend.mcp.agent_cli), and both print JSON /
        # plain text an agent parses — never argparse's usage or a traceback.
        from backend.mcp import agent_cli

        if argv[0] == "agent":
            return agent_cli.agent_main(argv[1:])
        return agent_cli.guide_main(argv[1:])
    args = _build_parser().parse_args(argv)
    args.raw_argv = argv  # `msg NAME... -- TEXT`: argparse drops the `--`
    if args.command == "doctor":
        return _cmd_doctor(fix=args.fix, show_all=args.show_all)
    if args.command == "wsl-drive":
        from backend import wsl_drvfs

        return wsl_drvfs.main([args.action])
    if args.command == "init":
        # Like doctor and uninstall, not a session command: init is what you run
        # *before* there is a server, so it must never go through the
        # ServerNotFound handler below.
        return _cmd_init(assume_yes=args.yes, steps=args.steps)
    if args.command == "uninstall":
        # Not a session command: it works offline against state.json (and
        # refuses to run while a server is up), so it must never be wrapped in
        # the ServerNotFound handler below.
        return _cmd_uninstall(args)
    if args.command == "mcp":
        # A stdio protocol server (or a config printer): it discovers the
        # server lazily per tool call, so it never goes through the
        # ServerNotFound handler below either.
        return _cmd_mcp(args)
    if args.command == "git-credential":
        return _cmd_git_credential(args.operation)
    if args.command == "token":
        # Offline on purpose: it reads the same store the server does, so it
        # works when the only thing in the way is the sign-in page itself
        # (the desktop app runs this to sign in to its own server).
        return _cmd_token()
    if args.command == "clean":
        # Prefers a running server, else works from the files: ServerNotFound
        # is a routing decision here (cli_clean._backend), not an error.
        from backend import cli_clean

        try:
            return cli_clean.cmd_clean(args)
        except client.ClientError as err:
            print("error: %s" % _api_error_text(err), file=sys.stderr)
            return 1
    if args.command == "leftovers":
        # Through the running server only: it holds the holding folder's lock.
        from backend import cli_leftovers

        try:
            return cli_leftovers.cmd_leftovers(args)
        except client.ServerNotFound as err:
            print(str(err), file=sys.stderr)
            return 1
        except client.ClientError as err:
            print("error: %s" % _api_error_text(err), file=sys.stderr)
            return 1
    if args.command == "settings":
        # Prefers a running server, else the local settings.json: like clean
        # and accounts, ServerNotFound is a routing decision there.
        from backend import cli_settings

        return cli_settings.cmd_settings(args)
    if args.command == "accounts":
        # Not a session command either: it prefers a running server but falls
        # back to the local settings store, so ServerNotFound is a routing
        # decision here, not an error.
        try:
            return _cmd_accounts(args)
        except client.AuthRejected as err:
            # A server is up but refuses our token: editing the local store
            # behind its back is exactly what this routing exists to avoid.
            print("error: %s" % err, file=sys.stderr)
            return 1
    handler: Optional[Callable[[argparse.Namespace], int]] = _SESSION_COMMANDS.get(
        args.command or ""
    )
    if handler is not None:
        try:
            return handler(args)
        except client.ServerNotFound as err:
            print(str(err), file=sys.stderr)
            return 1
        except client.ClientError as err:
            # (The memory confirm's 409 names --start-anyway, not the field.)
            print("error: %s" % _api_error_text(err), file=sys.stderr)
            return 1
    # Default (no subcommand) = serve with defaults.
    mode = getattr(args, "mode", None)
    port = getattr(args, "port", None)
    cid = getattr(args, "github_client_id", None)
    if cid:
        os.environ["MINDFLOCK_GITHUB_CLIENT_ID"] = str(cid).strip()
    return _cmd_serve(mode, port, setup=bool(getattr(args, "setup", False)))


if __name__ == "__main__":
    raise SystemExit(main())
