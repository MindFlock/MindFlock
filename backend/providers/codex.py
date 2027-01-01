"""The OpenAI Codex CLI provider.

Config-driven like the other bundled CLIs (launch/resume/trust all come from its
:class:`ProviderConfig` in ``config.py``), but with live plan usage, paid-mode
detection, and per-session token telemetry wired to ``codex_usage_api`` — the
same three things the Claude provider surfaces, read from Codex's own on-disk
session rollout files. Everything degrades to the generic behaviour on failure.
"""

from __future__ import annotations

import json
from typing import Optional

from .base import TrustSpec
from .generic import GenericProvider


class CodexProvider(GenericProvider):
    def device_carry(self):
        # This module's conversation_* functions (core.session_handoff);
        # carry_off() says whether they are used yet (E3).
        import sys

        return sys.modules[__name__]

    # --- launch ----------------------------------------------------------- #
    def build_launch_command(self, ctx):
        """The generic launch, except for a session MOVED here from another
        device (T-103, :func:`expect_moved_conversation`): while its current
        thread is the conversation that was carried, every launch resumes
        THAT id with ``-C <its folder now>`` — ``codex -C <dir> resume <id>``
        (spike T-008 B0b). Without ``-C`` Codex 0.172 stops on a "Working
        directory · resume" question that defaults to the old device's
        folder. The folder is the launch's own (``ctx.workdir``), so a
        session whose folder changed since it arrived resumes where it is
        now; a launch that names no folder (the web relaunch) passes the
        pane's, ``"$PWD"``, filled by the shell (the pane starts in the
        session's folder, as :func:`launch_script.runtime_env_assignments`
        does for ``{worktree}``). Every other launch is byte-for-byte the
        generic one."""
        tid = moved_conversation(ctx.session_name) if ctx.session_name else ""
        if not tid:
            return super().build_launch_command(ctx)
        import dataclasses
        import os

        from . import carried

        folder = ctx.workdir if os.path.isabs(ctx.workdir or "") else _PANE_DIR
        cmd = super().build_launch_command(
            dataclasses.replace(
                ctx,
                resume=True,
                launch_args=tuple(ctx.launch_args or ()) + ("-C", folder),
            )
        )
        if folder == _PANE_DIR:
            # shlex quoted the stand-in; the shell fills the real folder.
            cmd = cmd.replace(_PANE_DIR, '"$PWD"')
        carried.mark_launched(ctx.session_name, _MOVED_SUFFIX)
        return cmd

    # --- MindFlock MCP auto-attach ----------------------------------------- #
    def mcp_launch_args(self, spec) -> tuple:
        """ONE ``-c mcp_servers.mindflock={...}`` override (a TOML inline table,
        see :func:`backend.providers.mcp_attach.codex_server_table`).

        ``-c`` is a global option, so it stays valid in front of the generic
        launch's ``resume`` subcommand. A per-launch override rather than a
        ``config.toml`` edit: an auth profile points ``CODEX_HOME`` at its own
        per-account directory, which a global file would miss.
        """
        from . import mcp_attach

        return (
            "-c",
            "mcp_servers.%s=%s"
            % (mcp_attach.SERVER_NAME, mcp_attach.codex_server_table(spec)),
        )

    def peer_mcp_args(self, spec) -> tuple:
        """ONE ``-c mcp_servers.mindflock={...}`` table for peer mode: the peer
        env only (no host env forwarded), every peer tool pre-approved — the
        sandbox is the boundary."""
        from . import mcp_attach

        return (
            "-c",
            "mcp_servers.%s=%s"
            % (
                mcp_attach.SERVER_NAME,
                mcp_attach.peer_codex_server_table(spec.share_id, spec.token),
            ),
        )

    # --- a fresh context (a flight's Loop stop) ----------------------------- #
    def clear_context_command(self) -> Optional[str]:
        """Codex's ``/new`` ("start a new chat during a conversation",
        verified in the 0.164 TUI's slash-command list; ``/clear`` there also
        wipes the terminal, which a watcher of the pane would lose)."""
        return "/new"

    # --- terminal classification ------------------------------------------ #
    def trust_prompt(self) -> Optional[TrustSpec]:
        """The folder-trust gate (both wordings, see the config), accepted with
        Enter on the option naming "trust" (0.164: "Trust and continue") or
        "yes" (older: "Yes, continue") — walked onto first if the cursor moved,
        so the Enter can never land on "Quit"."""
        spec = super().trust_prompt()
        if spec is None:
            return None
        return TrustSpec(
            patterns=spec.patterns,
            keystroke=spec.keystroke,
            accept_words=("trust", "yes"),
        )

    def parse_dialog(self, screen_text: str) -> Optional[dict]:
        """The approval overlay (run a command / make edits / grant
        permissions), a request for input or the folder-trust screen: the
        question, an optional ``Reason:``, the ``$ command`` and ``› 1.``
        options (see :func:`backend.providers.dialogs.parse_codex`)."""
        from . import dialogs

        return dialogs.parse_codex(screen_text)

    def dialog_kinds(self) -> tuple:
        from . import dialogs

        return tuple(dialogs.LAYOUT_KINDS["codex"])

    # --- usage-window knowledge ------------------------------------------- #
    def usage_mode(self) -> str:
        """Prefer the real auth mode from ``~/.codex/auth.json`` (ChatGPT plan
        -> windowed, API key -> metered); fall back to the config's window-kind
        default when auth is unknown."""
        try:
            from . import codex_usage_api

            mode = codex_usage_api.usage_mode()
            if mode:
                return mode
        except Exception:  # noqa: BLE001 — auth probe is best-effort
            pass
        return super().usage_mode()

    def usage_live(self) -> Optional[dict]:
        """Live window %/reset from Codex's newest session rollout snapshot."""
        try:
            from . import codex_usage_api

            return codex_usage_api.live_usage()
        except Exception:  # noqa: BLE001 — live is enrichment only
            return None

    def account_usage(self, profile_id: str = "") -> Optional[dict]:
        """One Codex account's plan usage (``""`` = this computer's own
        login) from the newest rollout in that account's own ``CODEX_HOME``:
        the reading the pool's chooser counts an account spent on
        (``profile_home.limit_swap_target``). A local file read; ``auth.json``
        is never opened."""
        try:
            from . import codex_usage_api

            return codex_usage_api.account_usage(profile_id)
        except Exception:  # noqa: BLE001 — a meter never breaks its caller
            return None

    def usage_periods(self) -> Optional[dict]:
        """Rolling day/week/month/year token+cost totals from Codex's rollout
        history (parity with Claude's transcript-derived breakdown)."""
        try:
            from . import codex_usage_api

            return codex_usage_api.windows()
        except Exception:  # noqa: BLE001 — history is optional
            return None

    def carries_conversation(self) -> bool:
        # (Across folders on ONE device. Across devices see
        # conversation_files below.) Rollouts are keyed by session id and the window's thread marker by
        # its tmux name, so `codex resume <id>` works from any folder.
        return True

    def carry_workdir(self, old: str, new: str) -> None:
        """Nothing to carry: rollouts live under ``~/.codex/sessions/<date>/``
        keyed by session id (the folder is only a ``cwd`` field inside), and
        the window's thread marker is keyed by its tmux name, so ``codex
        resume <id>`` in the new folder finds the same conversation."""
        return None

    # --- per-session resume thread ----------------------------------------- #
    def record_thread(
        self,
        session_name: str,
        workdir: str,
        since_ts=None,
        profile_id: str = "",
    ) -> None:
        """Bind this window to its own codex session id (from the rollout file
        created for the current run), so a crash-resume targets ``codex resume
        <id>`` instead of ``resume --last`` (which grabs whichever sibling on
        the same directory spoke last)."""
        try:
            from . import codex_usage_api, thread_markers

            sid = codex_usage_api.find_thread_id(
                workdir,
                since_ts,
                exclude=thread_markers.claimed(exclude_session=session_name),
            )
            if sid and sid != thread_markers.read(session_name):
                thread_markers.record(session_name, sid, profile_id)
        except Exception:  # noqa: BLE001 — thread binding is enrichment only
            pass

    # --- transcript ------------------------------------------------------- #
    def last_assistant_text(
        self,
        session_name: str,
        workdir: str,
        contains=None,
        transcript_path=None,
    ):
        """The newest assistant message of THIS window's codex conversation
        (the rollout named after the thread id ``record_thread`` bound —
        never the directory's newest rollout, which may be a sibling's),
        optionally containing ``contains``. Cached on the file's (path,
        mtime, size), so a poll costs a stat. None without a bound thread or
        a readable rollout. Never raises."""
        return _codex_last_assistant_text(session_name, contains, transcript_path)

    # --- telemetry -------------------------------------------------------- #
    def session_tokens(
        self,
        workdir: str,
        since_ts: Optional[float],
        until_ts: Optional[float] = None,
        shared_cwd: bool = False,
        threads=None,
        other_threads=None,
    ) -> dict:
        """Tokens for Codex sessions in ``workdir`` since ``since_ts`` (parsed
        from the CLI's rollout ``token_count`` events). Falls back to the
        generic empty telemetry when there's nothing on disk yet."""
        try:
            from . import codex_usage_api

            got = codex_usage_api.session_usage(workdir, since_ts, until_ts)
            if got:
                return got
        except Exception:  # noqa: BLE001 — telemetry is best-effort
            pass
        return super().session_tokens(workdir, since_ts, until_ts, shared_cwd)


# --------------------------------------------------------------------------- #
# Carrying a conversation to another device (T-103, docs/placement.md)
# --------------------------------------------------------------------------- #
# The Codex half of ``core.session_handoff`` (the same interface as
# ``backend.providers.claude``): where one conversation's rollout lives, the
# bytes that travel, where it goes on the target and how the copy launches.
#
# - ``transcript/YYYY/MM/DD/rollout-<stamp>-<id>.jsonl``  ↔
#   ``$CODEX_HOME/sessions/YYYY/MM/DD/<same name>``: rollouts are found by id
#   under any date folder (spike T-008 B0b, E3 uses ``sessions/x/y/z``), so
#   the source's date folders are kept as they are;
# - the copy that travels has no ``reasoning`` records (:func:`carried_bytes`):
#   Codex resends the earlier turns' encrypted reasoning, and another
#   organization refuses it ("invalid_encrypted_content"); the spike proved
#   offline (a stub model API, no real account) that a copy without those
#   records resumes with the whole visible conversation. Which account the
#   other device signs in to can't be told from here, so the copy is ALWAYS
#   without them: the hidden reasoning of earlier turns is lost, the
#   conversation, tool calls and results are not. Only that one record shape
#   is removed; a rollout that still holds encrypted content or a reasoning
#   item anywhere else (a compaction, a compacted history) does not travel
#   (:func:`carried_refusal`), and the move continues from a summary;
# - the copy launches ``codex -C <its folder> resume <id>``
#   (:meth:`CodexProvider.build_launch_command`).
#
# A login file is never one of them: only the one rollout is ever named.

#: Login and account files: never part of a moved conversation.
CONVERSATION_NEVER = frozenset(
    {"auth.json", ".credentials.json", ".claude.json", "claude.json"}
)
_DATE_PARTS = (r"[0-9]{4}", r"[0-9]{2}", r"[0-9]{2}")
#: The suffix of the per-session file that names a moved conversation
#: (:mod:`backend.providers.carried`).
_MOVED_SUFFIX = ".codex-moved"
#: The stand-in for the pane's folder in a launch that names none.
_PANE_DIR = "MINDFLOCK_PANE_DIR_FOR_C"
#: Why a rollout that still holds hidden reasoning stays here.
REASONING_STAYS = (
    "its Codex history holds hidden reasoning that can't be removed safely "
    "(a compacted conversation); the other computer's account could refuse it"
)


#: Owner experiment E3 (docs/notes/spike-resume.md): a real OpenAI account
#: accepts a Codex conversation copied WITHOUT its reasoning records. Until
#: it has been run that copy is unproven everywhere, so a Codex move sends
#: nothing of the conversation and continues from a summary. The carry code
#: and its tests stay; the tests set this True.
E3_CODEX_COPY_PROVEN = False
#: Why a Codex conversation stays here while :data:`E3_CODEX_COPY_PROVEN`
#: is off.
CARRY_OFF = (
    "a Codex conversation is not moved to another computer yet: a copy without "
    "its hidden reasoning has not been tried with a real account"
)


def carry_off() -> str:
    """Why this device neither sends nor places a Codex conversation, or
    ``""`` once :data:`E3_CODEX_COPY_PROVEN` is on."""
    return "" if E3_CODEX_COPY_PROVEN else CARRY_OFF


class ConversationStays(ValueError):
    """This conversation does not travel; ``carry_reason`` says why."""

    def __init__(self, reason: str):
        super().__init__(reason)
        self.carry_reason = reason


def valid_conversation_id(session_id: str) -> bool:
    from . import carried

    return carried.valid_id(session_id)


def conversation_matches(program: str) -> bool:
    """Whether ``program`` runs Codex (the bundled provider)."""
    try:
        from . import resolve

        return isinstance(resolve(program or ""), CodexProvider)
    except Exception:  # noqa: BLE001
        return False


def conversation_config_dir(profile_id: str = "") -> str:
    """The ``CODEX_HOME`` a Codex launch of a session with ``profile_id``
    uses (its account's dir, else the own login's, ``profile_home.own_home``): the
    same answer the launch's auth overlay gives, read without provisioning
    anything."""
    import os

    env: dict = {}
    try:
        from . import auth_profiles

        prof = auth_profiles.get_profile(
            auth_profiles.effective_profile_id(profile_id or "")
        )
        env, _args = auth_profiles.overlay_for("codex", prof)
    except Exception:  # noqa: BLE001 — no profile layer: the ambient home
        env = {}
    if env.get("CODEX_HOME"):
        return os.path.expanduser(env["CODEX_HOME"])
    from . import profile_home

    return profile_home.own_home("codex")


def _rollout_name_ok(name: str, session_id: str) -> bool:
    import re

    from . import carried

    return bool(
        isinstance(name, str)
        and re.fullmatch(
            r"rollout-[0-9A-Za-z_-]{1,64}-%s\.jsonl" % re.escape(session_id), name
        )
        and carried.portable(name)
    )


def conversation_files(config_dir: str, workdir: str, session_id: str) -> list:
    """``[("transcript", wire path, absolute path)]`` for conversation
    ``session_id``'s rollout under ``config_dir/sessions/Y/M/D/``, or ``[]``
    (none, more than one, a link on the way). ``workdir`` is not used:
    rollouts are not kept per folder."""
    import os
    import re
    import stat as _stat

    if not config_dir or not valid_conversation_id(session_id):
        return []
    sessions = os.path.join(config_dir, "sessions")
    found = []
    try:
        years = sorted(os.listdir(sessions))
    except OSError:
        return []
    for y in years:
        if not re.fullmatch(_DATE_PARTS[0], y):
            continue
        yd = os.path.join(sessions, y)
        if os.path.islink(yd) or not os.path.isdir(yd):
            continue
        for m in sorted(os.listdir(yd)):
            md = os.path.join(yd, m)
            if not re.fullmatch(_DATE_PARTS[1], m) or os.path.islink(md):
                continue
            if not os.path.isdir(md):
                continue
            for d in sorted(os.listdir(md)):
                dd = os.path.join(md, d)
                if not re.fullmatch(_DATE_PARTS[2], d) or os.path.islink(dd):
                    continue
                if not os.path.isdir(dd):
                    continue
                for n in os.listdir(dd):
                    if not _rollout_name_ok(n, session_id):
                        continue
                    full = os.path.join(dd, n)
                    try:
                        if _stat.S_ISREG(os.lstat(full).st_mode):
                            found.append(
                                ("transcript/%s/%s/%s/%s" % (y, m, d, n), full)
                            )
                    except OSError:
                        continue
    if len(found) != 1:
        return []  # none, or two copies of one id: not ours to pick
    wire, full = found[0]
    return [("transcript", wire, full)]


def conversation_dest(config_dir: str, workdir: str, session_id: str, wire: str):
    """``(history folder, destination)`` for a carried rollout's wire path
    under the TARGET's ``config_dir`` — or None for any name
    :func:`conversation_files` does not make (names come from another
    device)."""
    import os
    import re

    if (
        not config_dir
        or not workdir
        or not valid_conversation_id(session_id)
        or not isinstance(wire, str)
        or "\\" in wire
        or wire.startswith("/")
    ):
        return None
    parts = wire.split("/")
    if len(parts) != 5 or parts[0] != "transcript":
        return None
    if any(p.lower() in CONVERSATION_NEVER for p in parts):
        return None
    if not all(re.fullmatch(rx, p) for rx, p in zip(_DATE_PARTS, parts[1:4])):
        return None
    if not _rollout_name_ok(parts[4], session_id):
        return None
    root = os.path.join(config_dir, "sessions")
    return root, os.path.join(root, *parts[1:])


def _holds_reasoning(node) -> bool:
    """Whether ``node`` (one parsed record) holds, at any depth, an
    ``encrypted_content`` field or an item whose ``type`` is ``reasoning``."""
    stack = [node]
    while stack:
        n = stack.pop()
        if isinstance(n, dict):
            if "encrypted_content" in n or n.get("type") == "reasoning":
                return True
            stack.extend(n.values())
        elif isinstance(n, list):
            stack.extend(n)
    return False


def _maybe_reasoning(line: bytes) -> bool:
    """Whether ``line`` must be parsed to tell (the field names appear in
    it, or an escape could spell them)."""
    return b"encrypted_content" in line or b"reasoning" in line or b"\\u" in line


def _strippable(doc) -> bool:
    """The one record shape removed from the copy: a ``response_item`` whose
    ``payload.type`` is ``reasoning`` (spike B0b)."""
    return (
        isinstance(doc, dict)
        and doc.get("type") == "response_item"
        and isinstance(doc.get("payload"), dict)
        and doc["payload"].get("type") == "reasoning"
    )


def _line_stays(line: bytes) -> bool:
    """Whether ``line`` (not a strippable record) keeps the rollout here: it
    holds hidden reasoning, or it can't be parsed while it may."""
    if not _maybe_reasoning(line):
        return False
    try:
        doc = json.loads(line)
    except ValueError:
        return True
    return _holds_reasoning(doc)


def carried_bytes(kind: str, src: str, dst: str) -> bool:
    """Write the copy of ``src`` that travels to ``dst``: the rollout without
    its ``response_item`` records whose ``payload.type`` is ``reasoning``
    (the spike's fallback, proven offline to resume with the whole visible
    conversation). Every other line goes byte for byte. True when it wrote
    ``dst``; False for a kind it does not change. Raises OSError, and
    :class:`ConversationStays` when encrypted content or a reasoning item
    is left anywhere after that strip (a compaction record, a compacted
    history holding reasoning): such a copy could be refused on the other
    device after the session here has closed."""
    if kind != "transcript":
        return False
    with open(src, "rb") as r, open(dst, "wb") as w:
        for line in r:
            if _maybe_reasoning(line):
                try:
                    doc = json.loads(line)
                except ValueError:
                    raise ConversationStays(REASONING_STAYS) from None
                if _strippable(doc):
                    continue
                if _holds_reasoning(doc):
                    raise ConversationStays(REASONING_STAYS)
            w.write(line)
    return True


def carried_refusal(kind: str, path: str) -> str:
    """Why the copy at ``path`` must not be placed (the receiving side's
    check of the same rule, for a sender that did not strip it), else
    ``""``."""
    if kind != "transcript":
        return ""
    try:
        with open(path, "rb") as f:
            for line in f:
                if _line_stays(line):
                    return REASONING_STAYS
    except OSError as err:
        return "its rollout could not be read (%s)" % (
            err.strerror or type(err).__name__
        )
    return ""


def expect_moved_conversation(session_name: str, thread_id: str) -> None:
    """``session_name`` here continues conversation ``thread_id``, carried
    from another device: while its current thread is that id, its launches
    resume it with ``-C <its folder>``. Only the id is kept, on disk beside
    the thread markers (a restart keeps it, a rename moves it with them)."""
    from . import carried

    carried.expect(session_name, thread_id, _MOVED_SUFFIX)


def forget_moved_conversation(session_name: str) -> None:
    from . import carried

    carried.forget(session_name, _MOVED_SUFFIX)


def moved_conversation(session_name: str) -> str:
    """The carried conversation's id while it is ``session_name``'s current
    thread, else ``""`` (a record the window has left is dropped)."""
    from . import carried

    return carried.current(session_name, _MOVED_SUFFIX)


def moved_resumed(session_name: str) -> str:
    """The carried conversation's id once a launch command that resumes it
    was built, else ``""``. Not proof that Codex resumed it, and Codex gives
    none before its first turn (no start hook, nothing written to the
    rollout until a turn): this module has no ``moved_resume_seen``, so a
    moved Codex session keeps the summary in its first line."""
    from . import carried

    return carried.launched(session_name, _MOVED_SUFFIX)


# --------------------------------------------------------------------------- #
# The newest assistant message, from this window's rollout
# --------------------------------------------------------------------------- #
#: Bytes read off a rollout's tail when looking for its newest assistant
#: message — a turn's own records, not the whole conversation.
_TAIL_BYTES = 2 * 1024 * 1024
_ROLLOUT_PATHS: dict = {}  # thread id -> rollout path
_LAST_ASSISTANT_CACHE: dict = {}  # (path, mtime_ns, size, contains) -> text|None
_CACHE_MAX = 256


def _rollout_for(thread_id: str):
    """The rollout file Codex named after ``thread_id``
    (``rollout-<stamp>-<id>.jsonl`` under any config root's ``sessions``),
    or None. The path is remembered per id; a vanished file is looked up
    again."""
    import os

    hit = _ROLLOUT_PATHS.get(thread_id)
    if hit is not None and os.path.isfile(hit):
        return hit
    from . import codex_usage_api

    for root in codex_usage_api._sessions_dirs():
        try:
            for p in root.glob("*/*/*/rollout-*-%s.jsonl" % thread_id):
                if p.is_file():
                    if len(_ROLLOUT_PATHS) >= _CACHE_MAX:
                        _ROLLOUT_PATHS.clear()
                    _ROLLOUT_PATHS[thread_id] = str(p)
                    return str(p)
        except Exception:  # noqa: BLE001 — an unreadable root holds nothing
            continue
    return None


def _message_text(doc) -> Optional[str]:
    """The text of one rollout record when it is an assistant message
    (``response_item`` / ``message`` / ``role: assistant``), else None."""
    if not isinstance(doc, dict) or doc.get("type") != "response_item":
        return None
    payload = doc.get("payload")
    if not isinstance(payload, dict) or payload.get("type") != "message":
        return None
    if payload.get("role") != "assistant":
        return None
    parts = [
        str(c.get("text") or "")
        for c in payload.get("content") or ()
        if isinstance(c, dict) and c.get("type") in ("output_text", "text")
    ]
    text = "\n".join(p for p in parts if p)
    return text if text.strip() else None


def _codex_last_assistant_text(
    session_name: str, contains=None, transcript_path=None
) -> Optional[str]:
    import json
    import os

    try:
        path = None
        if transcript_path and os.path.isfile(transcript_path):
            path = transcript_path
        else:
            from . import thread_markers

            tid = thread_markers.read(session_name) if session_name else ""
            if tid:
                path = _rollout_for(tid)
        if not path:
            return None
        st = os.stat(path)
        key = (path, st.st_mtime_ns, st.st_size, contains or "")
        if key in _LAST_ASSISTANT_CACHE:
            return _LAST_ASSISTANT_CACHE[key]
        with open(path, "rb") as f:
            if st.st_size > _TAIL_BYTES:
                f.seek(st.st_size - _TAIL_BYTES)
                f.readline()  # a partial first line
            lines = f.read().decode("utf-8", "replace").splitlines()
        result = None
        for line in reversed(lines):
            if '"assistant"' not in line:
                continue
            if contains and contains not in line:
                continue
            try:
                text = _message_text(json.loads(line))
            except ValueError:
                continue
            if text is None or (contains and contains not in text):
                continue
            result = text
            break
        if len(_LAST_ASSISTANT_CACHE) >= _CACHE_MAX:
            _LAST_ASSISTANT_CACHE.clear()
        _LAST_ASSISTANT_CACHE[key] = result
        return result
    except Exception:  # noqa: BLE001 — no transcript reads as no reply
        return None
