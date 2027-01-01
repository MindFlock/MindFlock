"""The 1.0 features, evenly: what each agent CLI has, and what it says it lacks.

MindFlock 1.0 promises one experience whatever agent CLI a session runs: it
starts on a first message, picks its conversation up again, shows working /
idle / needs-you, turns permission prompts and questions into cards answered
from the card, sleeps and wakes on the next message, shows usage, gives the
agent MindFlock's tools and starts it on a chosen model. A CLI either has a
feature — its provider data wires it, read here from the provider's own
methods, never from its name — or declares that it does not
(``ProviderConfig.lacks``, ``BaseProvider.LACKS``), and then the UI shows the
feature's plain sentence instead of a control that does nothing.

:func:`report` is the one answer for a provider; tests/unit/
test_all_agents_even.py runs it over every bundled CLI and fails one that
neither has a feature nor declares it lacks it (and one that declares a lack
its data contradicts), so a newly added CLI cannot arrive half-wired.

Each feature's ``has`` rule reads what the engine and web server actually
consult (see docs/providers.md "The 1.0 features, evenly"):

* ``launch`` — :meth:`build_launch_command` returns a command.
* ``resume`` — a resume flag, or resume by a recorded conversation id.
* ``seed`` — the first message reaches the CLI by argument
  (``prompt_arg``), or is typed once the CLI shows it is ready for it
  (``ready_pattern``, an input-box reader); without either the queue types
  it after a quiet spell, blind.
* ``activity`` — the CLI's hooks report its state, or its screen shows both
  a live-turn status line and a paused-for-you sign (waiting patterns or a
  dialog parser): without the second, a permission prompt reads as idle.
* ``permission`` / ``question`` / ``plan`` — its dialog parser reads that
  kind of prompt into answer buttons (``dialogs.LAYOUT_KINDS``); ``plan``
  also needs the plan loop (:meth:`plan_supported`).
* ``wake`` — sleep needs ``launcher_spec().resume_flag`` (web/core/sleep.py
  vetoes it otherwise); the queued message is typed once it is back.
* ``usage`` — it reports token use or live plan usage.
* ``mcp`` — MindFlock's MCP server is attached to every launch.
* ``model`` — a session's chosen model reaches the launch (an account route
  or ``model_args``).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Tuple

__all__ = ["Capability", "CAPABILITIES", "has", "report", "undeclared", "stale"]


@dataclass(frozen=True)
class Capability:
    #: What a person calls it.
    title: str
    #: The sentence the UI shows for a CLI that lacks it, ``{label}`` = the
    #: CLI's name. Plain words, no dead control.
    words: str


CAPABILITIES: Dict[str, Capability] = {
    "launch": Capability("Start", "MindFlock can't start {label}."),
    "resume": Capability(
        "Resume",
        "{label} can't pick up its last conversation: a restart begins a new one.",
    ),
    "seed": Capability(
        "First message",
        "{label} gets its first message typed in after a quiet moment, since "
        "MindFlock can't tell when it is ready for it.",
    ),
    "activity": Capability(
        "Working / idle / needs you",
        "MindFlock can't see when {label} is waiting for you: open it to check.",
    ),
    "permission": Capability(
        "Permission cards",
        "MindFlock can't read {label}'s permission prompts yet: answer them "
        "in the session.",
    ),
    "question": Capability(
        "Question cards",
        "MindFlock can't read {label}'s questions as cards yet: answer them "
        "in the session.",
    ),
    "plan": Capability(
        "Plan first",
        "Plan first isn't available for {label}: it starts working right away.",
    ),
    "wake": Capability(
        "Sleep and wake",
        "{label} doesn't sleep: it can't resume its conversation, so it stays "
        "running.",
    ),
    "usage": Capability(
        "Usage",
        "MindFlock can't read {label}'s token use: its cost is unknown, not $0.",
    ),
    "mcp": Capability(
        "MindFlock tools",
        "{label} doesn't get MindFlock's tools: it can't see or message other "
        "sessions.",
    ),
    "model": Capability(
        "Model choice",
        "{label} runs on its own default model: MindFlock can't choose one for it.",
    ),
}


def _label(provider) -> str:
    from .config import provider_identity

    try:
        label = provider_identity(provider).get("label") or ""
    except Exception:  # noqa: BLE001
        label = ""
    name = str(getattr(provider, "name", "") or "")
    return label or (name[:1].upper() + name[1:]) or "This agent"


def _cfg(provider):
    return getattr(provider, "cfg", None)


def _program(provider) -> str:
    aliases = tuple(getattr(provider, "program_aliases", ()) or ())
    return aliases[0] if aliases else str(getattr(provider, "name", "") or "")


def _overrides(provider, method: str) -> bool:
    from .base import BaseProvider

    impl = getattr(type(provider), method, None)
    return impl is not None and impl is not getattr(BaseProvider, method, None)


def _launch(p) -> Tuple[bool, str]:
    from .base import LaunchContext

    cmd = p.build_launch_command(LaunchContext(program=_program(p)))
    return bool(cmd), "build_launch_command"


def _learns_thread_id(p) -> bool:
    """Whether MindFlock can learn the id :attr:`resume_id_flag` needs: it
    names the session itself (``session_id_flag``), finds its file
    (``session_glob``), its hooks report it, or the provider reads it its
    own way (a ``record_thread`` of its own)."""
    from .generic import GenericProvider

    cfg = _cfg(p)
    if cfg is not None and (cfg.session_id_flag or cfg.session_glob):
        return True
    if p.reports_activity():
        return True
    return type(p).record_thread is not GenericProvider.record_thread


def _resume(p) -> Tuple[bool, str]:
    cfg = _cfg(p)
    if cfg is None:
        return bool(p.launcher_spec().resume_flag), "launcher_spec().resume_flag"
    if cfg.resume_flag:
        return True, "resume_flag"
    # A resume-by-id flag alone resumes nothing when the id is never learnt:
    # the launch falls back to a fresh start every time.
    if cfg.resume_id_flag and _learns_thread_id(p):
        return True, "resume_id_flag"
    return False, ""


def _seed(p) -> Tuple[bool, str]:
    spec = p.launcher_spec()
    if spec.prompt_arg:
        return True, "prompt_arg"
    if spec.ready_pattern:
        return True, "ready_pattern"
    if p.reads_input_box():
        return True, "input_prompt"
    return False, ""


def _activity(p) -> Tuple[bool, str]:
    if p.reports_activity():
        return True, "activity hooks"
    if p.working_pane_patterns() and (
        p.waiting_prompt_patterns() or p.parses_dialogs()
    ):
        return True, "working + waiting patterns"
    return False, ""


def _card(kind: str):
    def rule(p) -> Tuple[bool, str]:
        if not p.parses_dialogs():
            return False, ""
        ok = kind in tuple(p.dialog_kinds() or ())
        if kind == "plan":
            ok = ok and bool(p.plan_supported())
        return ok, "dialog parser" if ok else ""

    return rule


def _wake(p) -> Tuple[bool, str]:
    return bool(p.launcher_spec().resume_flag), "launcher_spec().resume_flag"


def _usage(p) -> Tuple[bool, str]:
    for m in ("session_tokens", "usage_live", "account_usage"):
        if _overrides(p, m):
            return True, m
    return False, ""


def _mcp(p) -> Tuple[bool, str]:
    from .base import BaseProvider
    from .generic import GenericProvider

    impl = getattr(type(p), "mcp_launch_args", None)
    if impl is GenericProvider.mcp_launch_args:
        return bool(getattr(_cfg(p), "mcp_args", ())), "mcp_args"
    ok = impl is not None and impl is not BaseProvider.mcp_launch_args
    return ok, "mcp_launch_args" if ok else ""


def _model(p) -> Tuple[bool, str]:
    from .auth_profiles import _BARE_MODEL_ROUTE

    if getattr(p, "name", "") in _BARE_MODEL_ROUTE:
        return True, "account model route"
    try:
        ok = bool(p.session_model_args("some-model"))
    except Exception:  # noqa: BLE001
        ok = False
    return ok, "model_args" if ok else ""


_RULES = {
    "launch": _launch,
    "resume": _resume,
    "seed": _seed,
    "activity": _activity,
    "permission": _card("permission"),
    "question": _card("question"),
    "plan": _card("plan"),
    "wake": _wake,
    "usage": _usage,
    "mcp": _mcp,
    "model": _model,
}


def has(provider, feature: str) -> Tuple[bool, str]:
    """``(has it, what wires it)`` for one feature. Never raises: a provider
    whose method breaks is read as not having the feature."""
    rule = _RULES[feature]  # an unknown feature name is a caller's bug
    try:
        return rule(provider)
    except Exception:  # noqa: BLE001
        return False, ""


def report(provider) -> List[dict]:
    """One row per feature, in :data:`CAPABILITIES` order::

        {"feature", "title", "has": bool, "via": str,
         "declared_lack": bool, "words": str|None}

    ``words`` is the sentence to show in place of the control when the CLI
    lacks the feature (its own words, else the template), None when it has
    it. What the web UI and the phone should read to decide between a
    control and a plain sentence."""
    label = _label(provider)
    try:
        lacks = set(provider.lacks())
        own = dict(provider.lack_words())
    except Exception:  # noqa: BLE001
        lacks, own = set(), {}
    rows = []
    for name, cap in CAPABILITIES.items():
        ok, via = has(provider, name)
        words = None
        if not ok:
            words = own.get(name) or cap.words.format(label=label)
        rows.append(
            {
                "feature": name,
                "title": cap.title,
                "has": ok,
                "via": via,
                "declared_lack": name in lacks,
                "words": words,
            }
        )
    return rows


def undeclared(provider) -> List[str]:
    """Features the provider neither has nor declares it lacks."""
    return [
        r["feature"]
        for r in report(provider)
        if not r["has"] and not r["declared_lack"]
    ]


def stale(provider) -> List[str]:
    """Features the provider declares it lacks although its data has them."""
    return [r["feature"] for r in report(provider) if r["has"] and r["declared_lack"]]
