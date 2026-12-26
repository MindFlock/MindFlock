"""Which launch flags may travel with a start to another computer of yours.

An Incoming ticket's session may start on another computer when this one
has no room (core.placement_apply ``place_ticket``). Its effort level rides
as the neutral rung (core.placement_apply ``carried_launch``); the flags in
its agent command (``claude --model opus``) ride beside it only through
:func:`check`, a strict ALLOW-LIST that both computers run: the sender to
decide, the receiver to refuse what it would not have sent.

What may travel is read from the provider's own data, never written here
(AGENTS.md: providers own CLI-specific behavior):

* a model flag: the provider's ``session_model_args`` (``[launch]
  model_args``), its ``model_launch_args`` and its bare model route
  (``auth_profiles``), each a flag followed by one value;
* an effort flag: the provider's ``effort_spec().args``, with a value that
  is one of its own levels;
* permission-lowering flags (``launcher_spec().skip_perms_flag``, and any
  flag NAMED like one: skip-permissions, bypass, yolo…) are never carried
  and keep nothing here: the receiving computer's create applies its own
  default launch flags (Settings → Coding CLI), so its own setting decides
  and a session's rights there are never raised from here.

Every value must look like a plain name: no path (``/``, ``~``, ``./``, a
drive letter, a backslash), no web address, no ``NAME=value``, nothing that
starts with a dash, no control or invisible character, at most
:data:`MAX_VALUE` characters. ``--flag=value``, bundled short flags, a bare
``--``, a stray argument and any flag the provider does not name keep the
ticket here. The reason names the FLAG, never its value. Pure: no network,
no settings, never raises.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import dataclass, field
from typing import Dict, FrozenSet, List, Optional, Sequence, Tuple

#: Longest value a carried flag may have.
MAX_VALUE = 80
#: Longest token read at all (anything longer stays, unread).
_MAX_TOKEN = 200

#: A flag name plain enough to name in a reason.
_FLAG_NAME = re.compile(r"^--?[A-Za-z0-9][A-Za-z0-9_.-]{0,40}$")
#: A value's allowed shape (a model or level name: ``claude-opus-4-1``,
#: ``sonnet[1m]``, ``llama3:8b``).
_VALUE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@+\[\]-]*$")
#: An agent command's executable, as a bare name.
_EXE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,63}$")
#: A drive letter (``C:``, ``c:\\``).
_DRIVE = re.compile(r"^[A-Za-z]:")
#: Flag names that point at this computer's own state: never carried, even
#: should a provider's data name one as its model or effort flag.
_NEVER = re.compile(
    r"key|token|secret|passw|header|config|setting|mcp|plugin|dir|path|env|"
    r"file|url|auth|cred|cookie|proxy|endpoint|home|profile|cwd",
    re.I,
)
#: Flag names that lower a session's permissions.
_PERMISSIONISH = re.compile(
    r"skip-?permission|bypass|yolo|danger|auto-?approve|always-?approve|"
    r"trust-?all|unrestricted|yes-?always|full-?auto|allow-?all",
    re.I,
)

#: ... unless the name turns one off (``--no-auto-approve``): a flag that
#: restricts is never dropped in silence; it keeps the ticket here.
_RESTRICTS = re.compile(r"^--?(no|disable|deny|without)-", re.I)

#: Stands in for a model name when reading a provider's model template.
_MARK = "MINDFLOCKMODELMARK"

UNKNOWN = "which may hold something only this computer has"


@dataclass(frozen=True)
class _Rules:
    """What one agent's provider data allows."""

    #: flags that take one model name
    models: FrozenSet[str] = frozenset()
    #: effort flag -> the exact values it may take
    efforts: Dict[str, FrozenSet[str]] = field(default_factory=dict)
    #: permission-lowering flag groups (a flag and its values), longest first
    permissions: Tuple[Tuple[str, ...], ...] = ()


def _flag_groups(tokens: Sequence[str]) -> List[Tuple[str, ...]]:
    groups: List[List[str]] = []
    for t in tokens:
        if not groups or t.startswith("-"):
            groups.append([t])
        else:
            groups[-1].append(t)
    return [tuple(g) for g in groups if g and g[0].startswith("-")]


def _model_flag(tokens: Sequence[str]) -> str:
    """The flag of a two-token model template (``--model <MARK>``), or ""."""
    t = tuple(str(x) for x in tokens or ())
    if len(t) == 2 and t[1] == _MARK and _FLAG_NAME.match(t[0]):
        return t[0]
    return ""


def _rules(agent: str) -> _Rules:
    """The allow-list ``agent``'s provider data gives (empty for a program no
    provider claims). Never raises."""
    if not _EXE.match(str(agent or "")):
        return _Rules()
    try:
        from backend import providers as _providers

        provider = _providers.resolve(agent)
    except Exception:  # noqa: BLE001
        return _Rules()
    if getattr(provider, "name", "generic") == "generic":
        return _Rules()
    models = set()
    try:
        models.add(_model_flag(provider.session_model_args(_MARK)))
    except Exception:  # noqa: BLE001
        pass
    try:
        ladder = [str(m) for m in provider.model_ladder() or () if str(m).strip()]
        if ladder:
            got = provider.model_launch_args(ladder[0])
            models.add(
                _model_flag([_MARK if str(x) == ladder[0] else x for x in got or ()])
            )
    except Exception:  # noqa: BLE001
        pass
    try:
        from backend.providers import auth_profiles as _auth

        _env, args = _auth._bare_model_overlay(provider.name, _MARK)
        models.add(_model_flag(args))
    except Exception:  # noqa: BLE001
        pass
    models = {m for m in models if m and not _NEVER.search(m)}
    efforts: Dict[str, FrozenSet[str]] = {}
    try:
        spec = provider.effort_spec()
        args = tuple(str(a) for a in spec.args or ())
        levels = [str(x) for x in spec.levels or ()]
        if spec.ultra_level:
            levels.append(str(spec.ultra_level))
        if (
            len(args) == 2
            and "{level}" not in args[0]
            and "{level}" in args[1]
            and _FLAG_NAME.match(args[0])
            and not _NEVER.search(args[0])
            and levels
        ):
            efforts[args[0]] = frozenset(args[1].format(level=lv) for lv in levels)
    except Exception:  # noqa: BLE001
        pass
    groups: List[Tuple[str, ...]] = []
    try:
        raw = str(provider.launcher_spec().skip_perms_flag or "")
        groups = _flag_groups(shlex.split(raw)) if raw.strip() else []
    except Exception:  # noqa: BLE001
        groups = []
    return _Rules(
        models=frozenset(models),
        efforts=efforts,
        permissions=tuple(sorted(set(groups), key=len, reverse=True)),
    )


def _value_problem(value: Optional[str]) -> str:
    """Why ``value`` may not travel, as the end of a sentence ("" = it may)."""
    if value is None or value == "":
        return "has no value"
    if not value.isprintable():
        return "has a value with characters that can't be shown"
    if len(value) > MAX_VALUE:
        return "has a value that is too long"
    if value.startswith("-"):
        return "has a value that starts with a dash"
    if "://" in value or value.lower().startswith("www."):
        return "has a value that looks like a web address"
    if (
        "/" in value
        or "\\" in value
        or value.startswith("~")
        or value.startswith(".")
        or _DRIVE.match(value)
    ):
        return "has a value that looks like a path"
    if "=" in value:
        return "has a value that looks like a setting (NAME=value)"
    if not _VALUE.match(value):
        return "has a value with characters a name never has"
    return ""


def _named(flag: str) -> str:
    return flag if _FLAG_NAME.match(flag) else ""


def _unknown(flag: str) -> str:
    name = _named(flag)
    if name:
        return "it has the launch flag %s, %s" % (name, UNKNOWN)
    return "it has a launch flag MindFlock can't name, %s" % UNKNOWN


def check(agent: str, argv) -> Tuple[Tuple[str, ...], str]:
    """``(flags that may travel, "")`` or ``((), reason it stays)`` for the
    launch flags ``argv`` of ``agent`` (a bare command name: see
    :func:`split_agent`). Permission-lowering flags are left out of the
    flags and keep nothing here. Pure; never raises."""
    try:
        return _check(str(agent or ""), argv)
    except Exception:  # noqa: BLE001 — unreadable = it stays
        return (), "its launch flags can't be checked"


def _check(agent: str, argv) -> Tuple[Tuple[str, ...], str]:
    if argv is None:
        return (), ""
    if not isinstance(argv, (list, tuple)):
        return (), "its launch flags can't be read"
    tokens = list(argv)
    if not tokens:
        return (), ""
    for tok in tokens:
        if not isinstance(tok, str):
            return (), "its launch flags can't be read"
    rules = _rules(agent)
    out: List[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if not tok.isprintable() or len(tok) > _MAX_TOKEN:
            return (), "it has a launch flag MindFlock can't read"
        if not tok.startswith("-") or tok in ("-", "--"):
            return (), "it has a launch argument that is not a flag MindFlock knows"
        if "=" in tok:
            name = _named(tok.split("=", 1)[0])
            return (), (
                "it has the launch flag %s with its value joined by =, which "
                "MindFlock does not check" % name
                if name
                else "it has a launch flag MindFlock can't name, %s" % UNKNOWN
            )
        group = next(
            (g for g in rules.permissions if tuple(tokens[i : i + len(g)]) == g),
            None,
        )
        if group is not None:
            i += len(group)  # never carried: the other computer's own default
            continue
        if tok in rules.models or tok in rules.efforts:
            value = tokens[i + 1] if i + 1 < len(tokens) else None
            # One of the provider's own levels is known whole (codex's is
            # ``model_reasoning_effort=high``); any other value must look plain.
            known = value in rules.efforts.get(tok, ())
            why = "" if known else _value_problem(value)
            if why:
                return (), "its launch flag %s %s" % (tok, why)
            if tok in rules.efforts and value not in rules.efforts[tok]:
                return (), (
                    "its launch flag %s has a value this agent does not take" % tok
                )
            out += [tok, str(value)]
            i += 2
            continue
        if (
            _FLAG_NAME.match(tok)
            and _PERMISSIONISH.search(tok)
            and not _RESTRICTS.match(tok)
        ):
            i += 1  # named like a permission bypass: never carried
            continue
        return (), _unknown(tok)
    return tuple(out), ""


def split_agent(program: str) -> Tuple[str, List[str], str]:
    """``(executable, argv, "")`` of an agent command (``claude --model
    opus``), or ``(executable, [], reason it stays)`` when the command names
    a path on this computer or can't be read. ``("", [], "")`` for none (the
    receiving computer's own default agent). Pure; never raises."""
    try:
        from backend.providers.base import split_program

        exe, rest = split_program(str(program or ""))
    except Exception:  # noqa: BLE001
        return "", [], "its agent command can't be read"
    if not exe:
        return "", [], ""
    if (
        "/" in exe
        or "\\" in exe
        or exe.startswith("~")
        or exe.startswith(".")
        or _DRIVE.match(exe)
    ):
        return exe, [], "its agent command is a path on this computer"
    if not _EXE.match(exe):
        return exe, [], "its agent command can't be read"
    try:
        argv = shlex.split(rest) if rest else []
    except ValueError:
        return exe, [], "its agent command can't be read"
    return exe, argv, ""
