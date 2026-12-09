"""``mindflock agent <tool>`` and ``mindflock guide [topic]``: the MindFlock
MCP tools from a shell, so an agent on ANY CLI can spawn, message, wait and
report — not only the CLIs MindFlock attaches the MCP server to.

Nothing here is a second implementation. The tool list, each tool's input
schema, its handler, the identity rules (:mod:`backend.mcp.identity`) and the
scope policy (:mod:`backend.mcp.policy`) are the MCP server's own objects,
built by the same :func:`backend.mcp.tools.build_tools`; this module only
turns argv into the arguments object an MCP client would send, validates it
with the server's own :func:`backend.mcp.protocol.validate`, runs the handler
once and prints the result.

The contract an agent relies on:

* ``mindflock agent --list`` — every tool, one line each plus its arguments
  (``--format json``: the MCP ``tools/list`` definitions);
* ``mindflock agent <tool> --help`` — the tool's description and flags;
* ``mindflock agent <tool> [--json '<object>'] [--<arg> value …]`` — flags
  are generated from the tool's JSON schema (``timeout_s`` → ``--timeout-s``;
  a list flag repeats or takes a JSON list; a boolean is ``--x`` /
  ``--no-x``); flags override keys of ``--json`` (``--json -`` reads stdin);
* stdout = the tool's result exactly as the MCP server sends it as text (one
  JSON object, or the tool's plain text); exit 0;
* any failure = ``{"error": …, "kind": …}`` on stderr: exit 2 for bad
  arguments or an unknown tool, 1 for a tool error (``data`` keeps a
  refusal's details, ``hint`` marks a MindFlock fault), 130 when interrupted.

Who is calling. A shell inside a session has no MCP environment, so the
session is found the way the MCP server finds it without a baked title: the
tmux pane (``$TMUX_PANE``) → its tmux session → the row with that
``tmux_name``. When the caller runs inside a MindFlock tmux session (or names
one with ``MINDFLOCK_SESSION_TITLE``) the policy is told it is a MANAGED
caller, so an unresolvable identity fails closed to ``readonly`` exactly as an
attached server does; anywhere else it is an external client.

Which server. ``--host``/``--port``, then ``MINDFLOCK_HOST``/``MINDFLOCK_PORT``
(as every ``mindflock`` command). A session's shell has neither, and its
``PORT`` is the session's own dev-port block. So next comes the port the
server that launched the session exported into it
(``MINDFLOCK_AGENT_SERVER_PORT``, :data:`SERVER_PORT_ENV`), then — for a
session launched before that existed — the port the MindFlock server left in
the tmux server's environment (``MINDFLOCK_SERVER_PORT``/``UVICORN_PORT`` in
``tmux show-environment -g``), then the default address; inside a MindFlock
tmux session a candidate is kept only if that server lists this session.

Scope: ``--scope``, then ``MINDFLOCK_MCP_SCOPE``, then the scope the user set
for their agents' MCP (``general.agent_mcp_scope``), then ``children``.

Memory between calls. An MCP server process remembers three small things
across calls: when it last dispatched work to a session (the
``wait_for_session`` idle rule), which dialog ``read_output`` last showed
(``answer_prompt`` pins to it) and which sessions it spawned (what an external
client manages). One CLI call is one process, so those are kept in a small
JSON file per caller under ``<mindflock home>/agent_cli/``; losing it only
makes a wait a little less careful.

Not available from a shell: the ``hub`` actions that act FOR a session
(put/take/remove-own) need the per-session key the launcher hands only to the
attached MCP (:mod:`backend.session_key`) — the server refuses them.

Stdlib only, like the rest of :mod:`backend.mcp`.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from typing import IO, Any, Callable, Dict, List, Mapping, Optional, Tuple

from backend.mcp.protocol import (
    FAULT_HINT,
    LATEST_VERSION,
    Cancelled,
    SchemaError,
    Tool,
    ToolContext,
    ToolError,
    _fault_kind,
    validate,
)

__all__ = [
    "GUIDE_TOPICS",
    "agent_main",
    "build_toolset",
    "flag_name",
    "guide_main",
    "guide_text",
    "cli_text",
]

PROG = "mindflock agent"
#: tmux session names MindFlock gives its sessions (``tmux.to_mindflock_tmux_name``).
_SESSION_PREFIX = "mindflock_"
#: What the MindFlock server exports that names its own port (run.py sets
#: UVICORN_PORT; the server hands MINDFLOCK_SERVER_PORT to its children).
_SERVER_PORT_VARS = ("MINDFLOCK_SERVER_PORT", "UVICORN_PORT")
#: The port of the MindFlock server that launched this session, exported into
#: every session's environment (:func:`backend.web.core.ports.env_for`). Its
#: own name, never ``MINDFLOCK_PORT``: that one steers every ``mindflock``
#: command and every test's discovery, so a test run in a session's shell
#: would find the live server.
SERVER_PORT_ENV = "MINDFLOCK_AGENT_SERVER_PORT"
_MEMORY_DIR = "agent_cli"
_MEMORY_KEEP_S = 2 * 86400.0
_MEMORY_MAX = 300

#: Arguments of ``mindflock agent <tool>`` itself; a tool property must never
#: be spelled like one of these (pinned by a test).
RESERVED = ("help", "json", "host", "port", "scope")

EXIT_OK = 0
EXIT_TOOL = 1
EXIT_USAGE = 2
EXIT_INTERRUPTED = 130


class UsageError(Exception):
    """Bad argv / arguments: exit 2 with a JSON error."""


class _Parser(argparse.ArgumentParser):
    """argparse that raises instead of printing usage and exiting, so every
    error leaves as JSON on stderr."""

    def error(self, message: str) -> None:  # type: ignore[override]
        raise UsageError(message)


# --------------------------------------------------------------------------- #
# Text: the MCP's model-facing words, spelled for a shell
# --------------------------------------------------------------------------- #
_MCP_NAME = re.compile(r"mcp__mindflock__([a-z_]+)")


def cli_text(text: str) -> str:
    """``text`` with ``mcp__mindflock__<tool>`` spelled as the shell command
    (and Claude's built-in-name warning dropped: a shell has no SendMessage)."""
    text = re.sub(r"\s*\(NOT the built-in SendMessage\)", "", text)
    return _MCP_NAME.sub(r"`mindflock agent \1`", text)


def flag_name(prop: str) -> str:
    """The flag for schema property ``prop``: ``timeout_s`` → ``--timeout-s``."""
    return "--" + prop.replace("_", "-")


def _one_line(description: str, limit: int = 110) -> str:
    first = description.strip().split("\n", 1)[0]
    m = re.match(r"(.+?\.)(\s|$)", first)
    line = m.group(1) if m and len(m.group(1)) >= 20 else first
    line = cli_text(line)
    return line if len(line) <= limit else line[: limit - 1].rstrip() + "…"


def _wrap(text: str, width: int = 79) -> str:
    import textwrap

    return "\n".join(
        textwrap.fill(para, width, break_on_hyphens=False) if para.strip() else ""
        for para in text.split("\n")
    )


def _types(schema: dict) -> List[str]:
    if "anyOf" in schema:
        out: List[str] = []
        for alt in schema["anyOf"]:
            out.extend(t for t in _types(alt) if t not in out)
        return out
    typ = schema.get("type")
    return [typ] if isinstance(typ, str) else []


def _metavar(schema: dict) -> str:
    types = _types(schema)
    if types == ["boolean"]:
        return "BOOL"
    if types == ["integer"]:
        return "INT"
    if types == ["number"]:
        return "NUM"
    if types == ["object"]:
        return "JSON"
    if types == ["array"]:
        item = _types(schema.get("items") or {})
        return "JSON" if item and item[0] in ("object", "array") else "VALUE"
    if "enum" in schema:
        return "{%s}" % ",".join(str(e) for e in schema["enum"])
    return "VALUE"


def _param_help(schema: dict, required: bool) -> str:
    types = "|".join(_types(schema)) or "any"
    if "array" in _types(schema):
        types += " (repeat the flag, or one JSON list)"
    desc = cli_text(str(schema.get("description") or "")).strip()
    text = "%s%s%s" % (
        "REQUIRED. " if required else "",
        types,
        ". " + desc if desc else "",
    )
    return text.replace("%", "%%")  # argparse %-formats help strings


# --------------------------------------------------------------------------- #
# The toolset: the MCP server's own, built for one call
# --------------------------------------------------------------------------- #
def _settings_scope() -> str:
    """The scope the user gave their agents' MCP (Settings), else children."""
    try:
        from backend.providers.mcp_attach import configured_scope

        return configured_scope()
    except Exception:  # noqa: BLE001 — a settings read never blocks a call
        return "children"


def _in_session(identity) -> bool:
    """Whether this process runs inside a MindFlock session (or claims one)."""
    if identity.env_title or _valid_port(identity.env.get(SERVER_PORT_ENV)):
        return True
    return identity.tmux_session_name().startswith(_SESSION_PREFIX)


def _valid_port(raw: Any) -> Optional[int]:
    raw = str(raw or "").strip()
    return int(raw) if raw.isdigit() and 0 < int(raw) < 65536 else None


def _tmux_server_port(run: Callable[..., Any]) -> Optional[int]:
    """The MindFlock server's port as the tmux server it started remembers it
    (its global environment), or None."""
    for var in _SERVER_PORT_VARS:
        try:
            cp = run(
                ["tmux", "show-environment", "-g", var],
                capture_output=True,
                text=True,
                timeout=5,
            )
        except (OSError, subprocess.SubprocessError):
            return None
        if getattr(cp, "returncode", 1) != 0:
            continue
        line = str(cp.stdout or "").strip()
        if line.startswith(var + "="):
            got = _valid_port(line.split("=", 1)[1])
            if got is not None:
                return got
    return None


def _lists_session(base: str, tmux_name: str) -> bool:
    from backend import client

    want = {tmux_name}
    if tmux_name.endswith("_sh"):
        want.add(tmux_name[: -len("_sh")])
    try:
        rows = client.get(base, "/api/instances")
    except client.ClientError:
        return False
    return any(isinstance(r, dict) and r.get("tmux_name") in want for r in rows or ())


def _pick_port(
    identity, env: Mapping[str, str], host: Optional[str], port: Optional[int], run
) -> Optional[int]:
    """The port to use (None = the usual discovery). See the module docstring.

    Candidates, first that answers AND lists this session's tmux name wins
    (outside a MindFlock tmux session: first that answers): the port the
    server exported into the session (:data:`SERVER_PORT_ENV`), then the one
    in the tmux server's environment (looked up only if needed), then the
    default. None of them answering leaves the usual discovery's error."""
    if host or port or env.get("MINDFLOCK_HOST") or env.get("MINDFLOCK_PORT"):
        return port
    from backend import client

    name = identity.tmux_session_name()
    in_tmux = name.startswith(_SESSION_PREFIX)
    exported = _valid_port(env.get(SERVER_PORT_ENV))
    if exported is None and not in_tmux:
        return None

    def candidates():
        seen = set()
        for get in (
            lambda: exported,
            lambda: _tmux_server_port(run) if in_tmux else None,
            lambda: client.DEFAULT_PORT,
        ):
            cand = get()
            if cand is not None and cand not in seen:
                seen.add(cand)
                yield cand

    answering: List[int] = []
    for cand in candidates():
        try:
            base = client.discover(None, cand, {})
        except client.ClientError:
            continue
        if not in_tmux or _lists_session(base, name):
            return cand
        answering.append(cand)
    return answering[0] if answering else None


def build_toolset(
    env: Optional[Mapping[str, str]] = None,
    *,
    scope: Optional[str] = None,
    host: Optional[str] = None,
    port: Optional[int] = None,
    api=None,
    run: Optional[Callable[..., Any]] = None,
    resolve: bool = True,
):
    """``(tools by name, toolbox or None)`` — the MCP server's tools for one
    CLI call. ``resolve=False`` (listing, help) touches neither tmux nor the
    server. Peer mode (``MINDFLOCK_MCP_MODE=peer``) gets the peer toolset,
    as ``python -m backend.mcp`` does."""
    env = dict(os.environ if env is None else env)
    from backend.mcp import peer_tools

    if peer_tools.is_peer_mode(env):
        tools = peer_tools.build_peer_tools(peer_tools.PeerClient(env))
        return {t.name: t for t in tools}, None
    from backend import osflags
    from backend.mcp.api import Api
    from backend.mcp.identity import Identity
    from backend.mcp.policy import Policy
    from backend.mcp.tools import Toolbox, build_tools

    run = run or osflags.tmux_run
    identity = Identity(env, run=run)
    configured = scope or env.get("MINDFLOCK_MCP_SCOPE")
    if resolve:
        if _in_session(identity):
            # Fail closed like an attached server: inside a session but
            # unable to say which one → readonly (Policy.scope).
            env["MINDFLOCK_MCP_MANAGED"] = "1"
        if not configured:
            configured = _settings_scope()
        if api is None:
            api = Api(host, _pick_port(identity, env, host, port, run), env)
    if api is None:
        api = Api(host, port, env)
    policy = Policy(configured or "children", identity.managed)
    box = Toolbox(api, identity, policy)
    return {t.name: t for t in build_tools(box)}, box


# --------------------------------------------------------------------------- #
# Memory between calls
# --------------------------------------------------------------------------- #
def _memory_path(identity) -> Optional[str]:
    try:
        from backend.config.config import GetConfigDir

        root = os.path.join(GetConfigDir(), _MEMORY_DIR)
    except Exception:  # noqa: BLE001 — no home: no memory, the call still runs
        return None
    key = identity.env_title or identity.tmux_session_name() or "external"
    if key != "external" and key.endswith("_sh") and not identity.env_title:
        key = key[: -len("_sh")]  # the agent's shell pane is the same caller
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]
    return os.path.join(root, "%s.json" % digest)


def _read_memory(path: str) -> dict:
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _dict(data: dict, key: str) -> Dict[str, Any]:
    got = data.get(key)
    return dict(got) if isinstance(got, dict) else {}


def _load_memory(path: str, box) -> dict:
    data = _read_memory(path)
    for t, ts in _dict(data, "dispatched").items():
        if isinstance(ts, (int, float)):
            box.dispatched[t] = float(ts)
    for t, dialog in _dict(data, "seen_dialogs").items():
        if isinstance(dialog, str):
            box.seen_dialogs[t] = dialog
    box.policy.spawned_by_me.update(_dict(data, "spawned"))
    return {
        "dispatched": dict(box.dispatched),
        "seen_dialogs": dict(box.seen_dialogs),
        "spawned": set(box.policy.spawned_by_me),
    }


def _save_memory(path: str, box, before: dict) -> None:
    """Merge this call's memory into the file (another call of the same caller
    may have written it meanwhile): newest dispatch wins, what this call
    forgot (a closed session) is dropped, old entries expire."""
    now = time.time()
    disk = _read_memory(path)
    dispatched = _dict(disk, "dispatched")
    for t in set(before["dispatched"]) - set(box.dispatched):
        dispatched.pop(t, None)
    for t, ts in box.dispatched.items():
        old = dispatched.get(t)
        if not isinstance(old, (int, float)) or ts > old:
            dispatched[t] = ts
    seen = _dict(disk, "seen_dialogs")
    for t in set(before["seen_dialogs"]) - set(box.seen_dialogs):
        seen.pop(t, None)
    seen.update(box.seen_dialogs)
    spawned = _dict(disk, "spawned")
    for t in box.policy.spawned_by_me:
        if t not in before["spawned"] or t not in spawned:
            spawned[t] = now
    dispatched = {
        t: ts
        for t, ts in dispatched.items()
        if isinstance(ts, (int, float)) and now - ts < _MEMORY_KEEP_S
    }
    spawned = {
        t: ts
        for t, ts in spawned.items()
        if isinstance(ts, (int, float)) and now - ts < _MEMORY_KEEP_S
    }
    if len(seen) > _MEMORY_MAX:
        seen = dict(list(seen.items())[-_MEMORY_MAX:])
    out = {"dispatched": dispatched, "seen_dialogs": seen, "spawned": spawned}
    if out == {"dispatched": {}, "seen_dialogs": {}, "spawned": {}} and not disk:
        return
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = "%s.%d.tmp" % (path, os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(out, f)
        os.replace(tmp, path)
    except OSError:
        pass


# --------------------------------------------------------------------------- #
# argv → arguments
# --------------------------------------------------------------------------- #
def _tool_parser(tool: Tool) -> _Parser:
    schema = tool.input_schema
    props = schema.get("properties") or {}
    required = set(schema.get("required") or ())
    ann = tool.annotations or {}
    kind = (
        "read-only"
        if ann.get("readOnlyHint")
        else ("destructive" if ann.get("destructiveHint") else "changes things")
    )
    p = _Parser(
        prog="%s %s" % (PROG, tool.name),
        description="%s (%s)\n\n%s"
        % (tool.title, kind, _wrap(cli_text(tool.description)).replace("%", "%%")),
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="Output: the tool's JSON result on stdout. Errors: JSON on "
        "stderr, exit 1 (tool) or 2 (arguments).",
    )
    p.add_argument(
        "--json",
        dest="_json",
        metavar="JSON",
        default=None,
        help="all arguments as one JSON object ('-' reads it from stdin); "
        "flags override its keys",
    )
    for name, sub in props.items():
        if not isinstance(sub, dict):
            sub = {}
        flags = [flag_name(name)]
        if "_" in name:
            flags.append("--" + name)
        types = _types(sub)
        helptext = _param_help(sub, name in required)
        dest = "p_" + name
        if types == ["boolean"]:
            p.add_argument(
                *flags,
                dest=dest,
                nargs="?",
                const="true",
                default=None,
                metavar="BOOL",
                help=helptext,
            )
            p.add_argument(
                "--no-" + name.replace("_", "-"),
                dest=dest,
                action="store_const",
                const="false",
                help=argparse.SUPPRESS,
            )
        elif "array" in types:
            p.add_argument(
                *flags,
                dest=dest,
                action="append",
                default=None,
                metavar=_metavar(sub),
                help=helptext,
            )
        else:
            p.add_argument(
                *flags, dest=dest, default=None, metavar=_metavar(sub), help=helptext
            )
    return p


def _looks_json(text: str) -> bool:
    s = text.strip()
    return s[:1] in ("[", "{")


def _parse_json(text: str, what: str) -> Any:
    try:
        return json.loads(text)
    except ValueError as err:
        raise UsageError("%s is not valid JSON: %s" % (what, err)) from None


def _flag_value(name: str, schema: dict, raw: Any) -> Any:
    """One flag's argv string(s) → the JSON value an MCP client would send.
    Scalars stay strings: :func:`validate` coerces them exactly as it does
    for a lenient LLM client ("5" → 5, "true" → True)."""
    types = _types(schema)
    flag = flag_name(name)
    if types == ["object"]:
        return _parse_json(raw, flag)
    if isinstance(raw, list):
        item_types = _types(schema.get("items") or {}) if "array" in types else []
        out: List[Any] = []
        for v in raw:
            if _looks_json(v) and (
                not item_types
                or item_types[0] in ("object", "array")
                or v.strip()[:1] == "["
            ):
                parsed = _parse_json(v, flag)
                if isinstance(parsed, list) and not (
                    item_types and item_types[0] == "array"
                ):
                    out.extend(parsed)
                else:
                    out.append(parsed)
            else:
                out.append(v)
        if (
            len(out) == 1
            and "string" in types
            and len(raw) == 1
            and not _looks_json(raw[0])
        ):
            return out[0]  # a string-or-list argument given once: the string
        return out
    if len(types) > 1 and isinstance(raw, str) and _looks_json(raw):
        return _parse_json(raw, flag)
    return raw


def _read_json_arg(value: str, stdin: IO[str]) -> dict:
    text = stdin.read() if value == "-" else value
    obj = _parse_json(text, "--json")
    if not isinstance(obj, dict):
        raise UsageError("--json must be a JSON object of arguments")
    return obj


def parse_tool_args(tool: Tool, argv: List[str], stdin: IO[str]) -> dict:
    """argv after the tool name → the validated arguments object."""
    ns = _tool_parser(tool).parse_args(argv)
    args: Dict[str, Any] = {}
    if ns._json is not None:
        args.update(_read_json_arg(ns._json, stdin))
    props = tool.input_schema.get("properties") or {}
    for name, sub in props.items():
        raw = getattr(ns, "p_" + name, None)
        if raw is None:
            continue
        args[name] = _flag_value(name, sub if isinstance(sub, dict) else {}, raw)
    try:
        return validate(args, tool.input_schema)
    except SchemaError as err:
        raise UsageError(
            "invalid arguments for %s: %s (see `%s %s --help`)"
            % (tool.name, err, PROG, tool.name)
        ) from None


# --------------------------------------------------------------------------- #
# Output
# --------------------------------------------------------------------------- #
def _emit_error(
    stderr: IO[str], kind: str, message: str, tool: str = "", **extra: Any
) -> None:
    out: Dict[str, Any] = {"error": message, "kind": kind}
    if tool:
        out["tool"] = tool
    out.update({k: v for k, v in extra.items() if v})
    stderr.write(json.dumps(out, ensure_ascii=False, default=str) + "\n")


def _result_text(value: Any) -> str:
    """The result as the MCP server's text content (McpServer._success_result)."""
    if isinstance(value, str):
        return value
    return json.dumps(value, ensure_ascii=False, default=str)


_CLI_FAULT_HINT = FAULT_HINT.replace(
    "the report_issue tool", "`mindflock agent report_issue`"
)


def _list(tools: Dict[str, Tool], fmt: str, stdout: IO[str]) -> int:
    if fmt == "json":
        stdout.write(
            json.dumps(
                [t.definition(LATEST_VERSION) for t in tools.values()],
                ensure_ascii=False,
            )
            + "\n"
        )
        return EXIT_OK
    width = max(len(n) for n in tools) + 2
    lines = [
        "MindFlock agent tools: `%s <tool> --help` for one tool's arguments; "
        "`mindflock guide` for how to use them." % PROG,
        "",
    ]
    for name, tool in tools.items():
        lines.append(name.ljust(width) + _one_line(tool.description))
        props = tool.input_schema.get("properties") or {}
        req = set(tool.input_schema.get("required") or ())
        if props:
            params = ", ".join(flag_name(n) + ("*" if n in req else "") for n in props)
            lines.append(" " * width + "args: " + params)
    lines.append("")
    lines.append("* = required")
    stdout.write("\n".join(lines) + "\n")
    return EXIT_OK


def _top_parser() -> _Parser:
    p = _Parser(
        prog=PROG,
        add_help=False,
        usage="%s --list [--format text|json] | %s <tool> [--help] "
        "[--json JSON] [--<arg> VALUE ...]" % (PROG, PROG),
    )
    p.add_argument("--list", action="store_true")
    p.add_argument("--format", choices=("text", "json"), default="text")
    p.add_argument("-h", "--help", action="store_true")
    p.add_argument("--host", default=None)
    p.add_argument("--port", type=int, default=None)
    p.add_argument("--scope", choices=("readonly", "children", "all"), default=None)
    return p


_TOP_HELP = """\
usage: mindflock agent --list [--format text|json]
       mindflock agent <tool> --help
       mindflock agent [--host H] [--port P] [--scope S] <tool> [--json JSON] [--<arg> VALUE ...]

Run one MindFlock agent tool (the same tools the MindFlock MCP server serves:
spawn_session, send_message, wait_for_session, report_result, ...) from a
shell, as the session this shell runs in. The tool's JSON result goes to
stdout; an error goes to stderr as JSON, exit 1 (tool) or 2 (arguments).

options (before the tool name):
  --list            list the tools and their arguments
  --format F        --list output: text (default) or json (MCP definitions)
  --host, --port    the MindFlock server (default: $MINDFLOCK_HOST/$MINDFLOCK_PORT,
                    inside a session the server that runs it, else 127.0.0.1:8765)
  --scope S         readonly | children | all (default: $MINDFLOCK_MCP_SCOPE,
                    else Settings' agent MCP scope, else children)

`mindflock guide` prints how to use them (worker, orchestrator).
"""


_VALUED = ("--host", "--port", "--scope", "--format")


def agent_main(
    argv: Optional[List[str]] = None,
    *,
    env: Optional[Mapping[str, str]] = None,
    stdin: Optional[IO[str]] = None,
    stdout: Optional[IO[str]] = None,
    stderr: Optional[IO[str]] = None,
    api=None,
    run: Optional[Callable[..., Any]] = None,
) -> int:
    """``mindflock agent …`` → exit code (``api``/``run`` are test seams)."""
    argv = list(sys.argv[1:] if argv is None else argv)
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    # Global options come BEFORE the tool name; everything after it is the
    # tool's (so a tool argument can never be mistaken for one of ours).
    split = 0
    while split < len(argv) and argv[split].startswith("-"):
        valued = argv[split] in _VALUED
        split += 2 if valued else 1
    head, rest = argv[:split], argv[split:]
    try:
        top = _top_parser().parse_args(head)
    except UsageError as err:
        _emit_error(stderr, "usage", str(err))
        return EXIT_USAGE
    if top.help and not rest:
        stdout.write(_TOP_HELP)
        return EXIT_OK
    if top.list or not rest:
        tools, _ = build_toolset(env, resolve=False)
        return _list(tools, top.format, stdout)
    name = rest[0].replace("-", "_")
    tool_argv = rest[1:]
    if top.help:
        tool_argv = ["--help"]
    want_help = any(a in ("-h", "--help") for a in tool_argv)
    try:
        tools, box = build_toolset(
            env,
            scope=top.scope,
            host=top.host,
            port=top.port,
            api=api,
            run=run,
            resolve=not want_help,
        )
    except Exception as err:  # noqa: BLE001 — never a traceback
        _emit_error(stderr, "internal", "%s: %s" % (type(err).__name__, err))
        return EXIT_TOOL
    tool = tools.get(name)
    if tool is None:
        _emit_error(
            stderr,
            "unknown_tool",
            "unknown tool %r; `%s --list` lists them" % (rest[0], PROG),
        )
        return EXIT_USAGE
    if want_help:
        stdout.write(_tool_parser(tool).format_help())
        return EXIT_OK
    try:
        args = parse_tool_args(tool, tool_argv, stdin)
    except UsageError as err:
        _emit_error(stderr, "invalid_arguments", str(err), tool.name)
        return EXIT_USAGE
    return _run(tool, args, box, stdout, stderr)


def _run(tool: Tool, args: dict, box, stdout: IO[str], stderr: IO[str]) -> int:
    memory = _memory_path(box.identity) if box is not None else None
    before = _load_memory(memory, box) if memory else None
    ctx = ToolContext()
    try:
        value = tool.handler(args, ctx)
    except ToolError as err:
        hint = _CLI_FAULT_HINT if _fault_kind(err) else ""
        _emit_error(
            stderr, "tool_error", err.message, tool.name, data=err.data, hint=hint
        )
        return EXIT_TOOL
    except (KeyboardInterrupt, Cancelled):
        _emit_error(stderr, "interrupted", "interrupted", tool.name)
        return EXIT_INTERRUPTED
    except Exception as err:  # noqa: BLE001 — a crash is reported, not raised
        _emit_error(
            stderr,
            "internal",
            "internal error in %s: %s: %s" % (tool.name, type(err).__name__, err),
            tool.name,
            hint=_CLI_FAULT_HINT,
        )
        return EXIT_TOOL
    finally:
        if memory and before is not None:
            _save_memory(memory, box, before)
    stdout.write(_result_text(value) + "\n")
    return EXIT_OK


# --------------------------------------------------------------------------- #
# mindflock guide
# --------------------------------------------------------------------------- #
#: Section of each line of :data:`backend.mcp.tools.INSTRUCTIONS`, by its
#: opening words; a line that matches none belongs to the section above it
#: (the numbered orchestrator steps), so no line is ever dropped.
_SECTION_PREFIXES = (
    ("MindFlock runs", "intro"),
    ("MESSAGES", "messages"),
    ("WORKER", "worker"),
    ("ORCHESTRATOR", "orchestrator"),
    ("TEAM RUN", "orchestrator"),
    ("Routes", "orchestrator"),
    ("Also ", "orchestrator"),
    ("Devices", "orchestrator"),
    ("Long job", "common"),
    ("Result later", "common"),
    ("Person must act", "common"),
    ("MindFlock fault", "common"),
)

GUIDE_TOPICS = {
    "worker": (
        "being a worker: report back, fences, messages",
        ("intro", "messages", "worker", "common"),
    ),
    "orchestrator": (
        "spawning workers, waiting, merging, routes, team runs",
        ("intro", "messages", "orchestrator", "common"),
    ),
    "all": (
        "everything (the MCP server's whole instructions)",
        ("intro", "messages", "worker", "orchestrator", "common"),
    ),
}

_GUIDE_HEAD = """\
MindFlock agent tools from a shell: every tool named below is a command,
`mindflock agent <tool> --<arg> VALUE ...` (arg names as in the tool, with
- for _: timeout_s is --timeout-s). The result is JSON on stdout; an error is
JSON on stderr with a non-zero exit. A list argument repeats its flag
(--titles a --titles b) or takes one JSON list; a boolean is --x / --no-x;
--json '{...}' passes every argument at once (--json - reads stdin).
`mindflock agent --list` lists the tools, `mindflock agent <tool> --help` its
arguments. Waits (wait_for_session, wait_for_message) block until done or
--timeout-s: keep it under your shell tool's own time limit and call again.
"""

_GUIDE_WORKER_TAIL = """
Report back (once, when finished):
  mindflock agent report_result --status done --summary "what changed, tests run" \\
    --claims '[{"text": "...", "evidence": "...", "how": "..."}]' \\
    --how-to-check '[{"text": "...", "expect": "..."}]'
"""


def _sections() -> List[Tuple[str, str]]:
    from backend.mcp.tools import INSTRUCTIONS

    out: List[Tuple[str, str]] = []
    current = "intro"
    for line in INSTRUCTIONS.splitlines():
        for prefix, section in _SECTION_PREFIXES:
            if line.startswith(prefix):
                current = section
                break
        out.append((current, line))
    return out


def guide_text(topic: str = "all") -> str:
    """The playbook for ``topic`` (see :data:`GUIDE_TOPICS`): the MCP server's
    own instructions, the lines that topic needs, spelled for a shell."""
    if topic not in GUIDE_TOPICS:
        raise KeyError(topic)
    keep = GUIDE_TOPICS[topic][1]
    body = "\n".join(line for section, line in _sections() if section in keep)
    text = _GUIDE_HEAD + "\n" + cli_text(body) + "\n"
    if "worker" in keep:
        text += _GUIDE_WORKER_TAIL
    return text


def guide_main(
    argv: Optional[List[str]] = None,
    *,
    stdout: Optional[IO[str]] = None,
    stderr: Optional[IO[str]] = None,
) -> int:
    """``mindflock guide [topic]`` → exit code."""
    argv = list(sys.argv[1:] if argv is None else argv)
    stdout = stdout or sys.stdout
    stderr = stderr or sys.stderr
    p = _Parser(prog="mindflock guide", add_help=False)
    p.add_argument("topic", nargs="?", default="all")
    p.add_argument("--list", action="store_true")
    p.add_argument("-h", "--help", action="store_true")
    try:
        ns = p.parse_args(argv)
    except UsageError as err:
        _emit_error(stderr, "usage", str(err))
        return EXIT_USAGE
    if ns.help or ns.list:
        lines = ["usage: mindflock guide [topic]", "", "topics:"]
        width = max(len(t) for t in GUIDE_TOPICS) + 2
        for name, (what, _keep) in GUIDE_TOPICS.items():
            lines.append("  " + name.ljust(width) + what)
        stdout.write("\n".join(lines) + "\n")
        return EXIT_OK
    try:
        stdout.write(guide_text(ns.topic))
    except KeyError:
        _emit_error(
            stderr,
            "usage",
            "unknown topic %r; topics: %s" % (ns.topic, ", ".join(GUIDE_TOPICS)),
        )
        return EXIT_USAGE
    return EXIT_OK
