"""All 44 agents, evenly: every bundled CLI has each 1.0 feature or says it lacks it.

MindFlock 1.0 promises the same experience whatever agent CLI a session
runs. backend/providers/capabilities.py reads, from each provider's own data
and methods, whether it has each feature (start, resume, first message,
working / idle / needs-you, permission / question / plan cards answered from
the card, sleep and wake, usage, MindFlock's tools, model choice). A CLI that
lacks one must say so in its data (``ProviderConfig.lacks``), so the UI shows
a plain sentence instead of a control that does nothing.

These tests fail when a bundled CLI neither has a feature nor declares the
lack — so the 45th agent cannot arrive half-wired — and when a claim has no
proof: every card kind a parser claims is pinned by a golden screen of the
real CLI whose answer keys the answer endpoint accepts, and every CLI whose
activity is read from its screen has captured lines in
tests/fixtures/providers/activity_panes.json that its patterns read right.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest

from backend import providers
from backend.providers import LaunchContext, capabilities, dialogs
from backend.providers.config import BUILTIN_CONFIGS, _config_from_toml
from backend.providers.generic import GenericProvider

ROOT = Path(__file__).resolve().parents[2]
GOLDEN = ROOT / "tests" / "unit" / "data" / "dialogs"
PANES = json.loads(
    (ROOT / "tests" / "fixtures" / "providers" / "activity_panes.json").read_text(
        encoding="utf-8"
    )
)


@pytest.fixture(autouse=True)
def _bundled_only(tmp_path, monkeypatch):
    """The registry holds exactly the bundled set (no user TOML from this
    machine), restored clean afterwards."""
    monkeypatch.setenv("MINDFLOCK_PROVIDERS_DIR", str(tmp_path / "providers"))
    for var in list(os.environ):
        if var.startswith("MINDFLOCK_PROVIDER_BIN_"):
            monkeypatch.delenv(var, raising=False)
    providers.rebuild_registry()
    yield
    os.environ.pop("MINDFLOCK_PROVIDERS_DIR", None)
    providers.rebuild_registry()


def _bundled():
    return list(providers.BUILTIN_NAMES)


# --------------------------------------------------------------------------- #
# The guard: has it, or says it lacks it
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("name", _bundled())
def test_every_feature_is_had_or_declared_lacking(name):
    p = providers.get(name)
    assert p is not None, name
    missing = capabilities.undeclared(p)
    assert not missing, (
        "%s neither has nor declares it lacks: %s. Wire the feature in its "
        "provider data, or add it to the config's lacks=(...) so the UI says "
        "so in plain words (backend/providers/capabilities.py)."
        % (name, ", ".join(missing))
    )


@pytest.mark.parametrize("name", _bundled())
def test_no_declared_lack_contradicts_the_data(name):
    p = providers.get(name)
    wrong = capabilities.stale(p)
    assert (
        not wrong
    ), "%s declares it lacks %s, but its data has it: drop it from lacks." % (
        name,
        ", ".join(wrong),
    )


@pytest.mark.parametrize("name", _bundled())
def test_the_words_for_a_lack_are_one_plain_sentence(name):
    p = providers.get(name)
    for row in capabilities.report(p):
        if row["has"]:
            assert row["words"] is None
            continue
        words = row["words"]
        assert words and len(words) <= 240, (name, row["feature"])
        assert "{" not in words and "}" not in words, words
        if name != "claude":
            label = providers.config.provider_identity(p).get("label") or ""
            assert "Claude" not in words.replace(label, ""), words


def test_every_bundled_cli_is_measured():
    # Claude + every BUILTIN_CONFIGS entry + the catch-all fallback.
    assert len(_bundled()) == len(BUILTIN_CONFIGS) + 2
    assert set(capabilities.CAPABILITIES) == {
        "launch",
        "resume",
        "seed",
        "activity",
        "permission",
        "question",
        "plan",
        "wake",
        "usage",
        "mcp",
        "model",
    }


def test_claude_has_every_feature():
    rows = capabilities.report(providers.get("claude"))
    assert [r["feature"] for r in rows if not r["has"]] == []


def test_a_half_wired_user_cli_is_caught():
    cfg = _config_from_toml({"provider": {"name": "half", "program": "half"}})
    missing = capabilities.undeclared(GenericProvider(cfg))
    assert "activity" in missing and "permission" in missing


# --------------------------------------------------------------------------- #
# Card claims are proven by the real CLI's screens, and answerable
# --------------------------------------------------------------------------- #
_PARSERS = dict(dialogs.LAYOUTS, claude=dialogs.parse_claude, codex=dialogs.parse_codex)

#: (layout, card kind) -> a golden screen of the real CLI showing it.
_PROOF = {
    ("claude", "permission"): "claude2_bash.screen.txt",
    ("claude", "question"): "claude2_ask_single_w100.screen.txt",
    ("claude", "plan"): "claude_plan_2_1_358.screen.txt",
    ("codex", "permission"): "codex_exec.screen.txt",
    ("aider", "permission"): "aider_shell_w120.screen.txt",
    ("opencode", "permission"): "opencode_bash_w120.screen.txt",
    ("opencode", "question"): "opencode_question_w120.screen.txt",
    ("cline", "permission"): "cline_command_w120.screen.txt",
    ("cline", "question"): "cline_question_w80.screen.txt",
    ("goose", "permission"): "goose_shell_w120.screen.txt",
    ("antigravity", "permission"): "antigravity_permission_w120.screen.txt",
    ("antigravity", "question"): "antigravity_question_w100.screen.txt",
    ("copilot", "permission"): "copilot_command_w80.screen.txt",
    ("copilot", "question"): "copilot_ask_w80.screen.txt",
}


def _answer_keys():
    from backend.web.core.agent_io import ANSWER_KEYS

    return ANSWER_KEYS


def test_every_claimed_card_kind_has_a_golden_screen():
    claimed = {(lay, k) for lay, kinds in dialogs.LAYOUT_KINDS.items() for k in kinds}
    assert claimed == set(_PROOF), (
        "a parser claims a card kind with no golden screen (or a proof is "
        "left over): %s" % sorted(claimed ^ set(_PROOF))
    )
    assert set(dialogs.LAYOUT_KINDS) == set(_PARSERS)


@pytest.mark.parametrize("layout,kind", sorted(_PROOF))
def test_each_card_kind_parses_into_answer_buttons(layout, kind):
    screen = (GOLDEN / _PROOF[(layout, kind)]).read_text(encoding="utf-8")
    parsed = _PARSERS[layout](screen)
    assert parsed and parsed.get("options"), (layout, kind)
    allowed = _answer_keys()
    for opt in parsed["options"]:
        keys = opt.get("keys") or [opt.get("key")]
        assert keys and all(k in allowed for k in keys), (layout, kind, opt)


@pytest.mark.parametrize(
    "screen", sorted(p.name for p in GOLDEN.glob("*.screen.txt")), ids=str
)
def test_every_parsed_golden_screen_is_answerable_from_the_card(screen):
    """A button whose keys the answer endpoint refuses is a dead control."""
    layout = re.match(r"[a-z]+", screen).group(0)
    parse = _PARSERS.get(layout)
    if parse is None:
        pytest.skip("no parser for %s" % layout)
    parsed = parse((GOLDEN / screen).read_text(encoding="utf-8"))
    if not parsed:
        return
    allowed = _answer_keys()
    for opt in parsed.get("options") or []:
        keys = opt.get("keys") or [opt.get("key")]
        assert all(k in allowed for k in keys), (screen, opt)


# --------------------------------------------------------------------------- #
# Activity read from the screen is proven by captured lines
# --------------------------------------------------------------------------- #
def _screen_activity(p):
    return not p.reports_activity() and capabilities.has(p, "activity")[0]


@pytest.mark.parametrize("name", _bundled())
def test_screen_read_activity_has_captured_lines(name):
    p = providers.get(name)
    if not _screen_activity(p):
        return
    assert name in PANES, (
        "%s reads working / needs-you from its screen: add its captured lines "
        "to tests/fixtures/providers/activity_panes.json" % name
    )


@pytest.mark.parametrize("name", sorted(k for k in PANES if not k.startswith("_")))
def test_captured_lines_read_right(name):
    p = providers.get(name)
    entry = PANES[name]
    assert entry.get("source"), name
    wp, qp = p.working_pane_patterns(), p.waiting_prompt_patterns()
    for line in entry["working"]:
        assert any(re.search(x, line) for x in wp), (name, "working", line)
    for line in entry["waiting"]:
        assert any(re.search(x, line) for x in qp) or p.parse_dialog(line), (
            name,
            "waiting",
            line,
        )
    for line in entry["idle"]:
        assert not any(re.search(x, line) for x in wp + qp), (name, "idle", line)


# --------------------------------------------------------------------------- #
# The fixes this measurement made (each failed before it)
# --------------------------------------------------------------------------- #
def test_goose_skips_permissions_when_told():
    # goose has no flag; GOOSE_MODE=auto is its switch. Before, a session
    # started with "skip permissions" still asked before every tool.
    p = providers.resolve("goose")
    assert p.build_launch_command(
        LaunchContext(program="goose", skip_permissions=True)
    ) == ("GOOSE_MODE=auto goose session")
    assert p.build_launch_command(LaunchContext(program="goose")) == "goose session"


def test_cline_asks_before_tools_unless_permissions_are_skipped():
    # cline auto-approves every tool by default (cline 3.0.77
    # `--auto-approve <boolean>`, default true): a session that should ask
    # never showed a permission card.
    p = providers.resolve("cline")
    assert p.build_launch_command(LaunchContext(program="cline")) == (
        "cline -i --auto-approve false"
    )
    assert p.build_launch_command(
        LaunchContext(program="cline", skip_permissions=True)
    ) == ("cline -i --auto-approve false --auto-approve true")


@pytest.mark.parametrize("name", ["gemini", "qwen"])
def test_gemini_family_reads_working_and_needs_you(name):
    # Before, neither had a working or waiting pattern: a permission prompt
    # read idle and a queued message was typed into it.
    p = providers.resolve(name)
    assert capabilities.has(p, "activity")[0]
    assert p.dialog_on_screen(PANES[name]["waiting"][0])


def test_toml_declares_lacks_with_its_own_words():
    cfg = _config_from_toml(
        {
            "provider": {"name": "mine", "label": "Mine"},
            "capabilities": {
                "lacks": ["plan", "usage"],
                "words": {"plan": "Mine has no plan step: it just starts."},
            },
        }
    )
    p = GenericProvider(cfg)
    assert p.lacks() == ("plan", "usage")
    rows = {r["feature"]: r for r in capabilities.report(p)}
    assert rows["plan"]["words"] == "Mine has no plan step: it just starts."
    assert rows["usage"]["words"].startswith("MindFlock can't read Mine's")
    with pytest.raises(ValueError):
        _config_from_toml(
            {"provider": {"name": "x"}, "capabilities": {"lacks": ["telepathy"]}}
        )


@pytest.mark.parametrize("name", ["copilot", "cline"])
def test_a_chosen_model_reaches_the_launch(name):
    # Both CLIs take --model (copilot 1.0.129, cline 3.0.77 --help); before,
    # a session's chosen model was dropped without a word.
    p = providers.resolve(name)
    assert p.session_model_args("gpt-5.5") == ("--model", "gpt-5.5")
    assert capabilities.has(p, "model")[0]


def test_codex_plan_approval_is_needs_you():
    # codex 0.180 "Implement this plan?": a typed Enter would accept it.
    p = providers.resolve("codex")
    screen = "Implement this plan?\n› 1. Yes, implement this plan\n  3. No, stay in Plan mode"
    assert any(re.search(x, screen) for x in p.waiting_prompt_patterns())
    assert p.dialog_on_screen(screen)


def test_resume_by_id_without_a_way_to_learn_the_id_is_not_resume():
    # ante/jcode/prime-agent declare `--resume {id}` but nothing records the
    # id, so every relaunch starts fresh: that is no resume.
    for name in ("ante", "jcode", "prime-agent"):
        p = providers.resolve(name)
        assert not capabilities.has(p, "resume")[0], name
        assert "resume" in p.lacks(), name


# --------------------------------------------------------------------------- #
# The UI reads it from GET /api/providers
# --------------------------------------------------------------------------- #
def test_api_providers_sends_each_agents_capability_words():
    from fastapi.testclient import TestClient

    from backend.web.server import app

    rows = {
        r["name"]: r for r in TestClient(app).get("/api/providers").json()["providers"]
    }
    features = list(capabilities.CAPABILITIES)
    for name, row in rows.items():
        caps = row["capabilities"]
        assert [c["feature"] for c in caps] == features, name
        for c in caps:
            assert set(c) == {"feature", "title", "has", "words"}
            assert (c["words"] is None) == c["has"], (name, c)
    assert all(c["has"] for c in rows["claude"]["capabilities"])
    plan = {c["feature"]: c for c in rows["aider"]["capabilities"]}["plan"]
    assert plan == {
        "feature": "plan",
        "title": "Plan first",
        "has": False,
        "words": "Plan first isn't available for Aider: it starts working right away.",
    }
