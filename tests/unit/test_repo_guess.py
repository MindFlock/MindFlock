"""The New dialog's place guess (backend.web.core.repo_guess): real-looking
prompts against a realistic set of repos, READMEs and past sessions."""

from __future__ import annotations

import os
import time

import pytest

from backend.web.core import repo_guess as rg

NOW = time.time()
DAY = 86400.0

READMES = {
    "MindFlock/app": "# MindFlock\nManage fleets of coding-agent sessions: a git "
    "worktree plus a tmux session running an agent CLI. Web UI, mobile page, "
    "Electron desktop app, the mindflock CLI, flights, routes and the MCP server.",
    "Allure_Security/sitecheck-bot7": "# sitecheck-bot\nFinds phishing sites that "
    "impersonate our customers' brands, files takedowns with registrars and "
    "hosts, runs whois lookups and down-detector checks on each domain.",
    "voice-lab": "# Voice Lab\nSpeech experiments: whisper and moonshine "
    "transcription, kokoro TTS, latency harness, phone STT.",
    "BalatroAI": "# BalatroAI\nReinforcement learning for a poker-style deck "
    "builder. JAX + PPO training runs, stage1 curriculum, gold stake win rate.",
}


@pytest.fixture()
def world(tmp_path):
    repos = {}
    for rel, text in READMES.items():
        d = tmp_path / rel
        d.mkdir(parents=True)
        (d / ".git").mkdir()
        (d / "README.md").write_text(text)
        repos[rel] = str(d)
    app, site, voice, balatro = (repos[k] for k in READMES)
    history = [
        {
            "title": "new-dialog-agent",
            "task": "New session dialog should remember " "the last agent per folder",
            "repo": app,
            "at": NOW - 2 * DAY,
        },
        {
            "title": "sky-grid",
            "task": "Sky view: readable grid names and one " "attention colour",
            "repo": app,
            "at": NOW - 1 * DAY,
        },
        {
            "title": "voice-router-flake",
            "task": "voice router test flakes under " "load",
            "repo": app,
            "at": NOW - 5 * DAY,
        },
        {
            "title": "sc-23293",
            "task": "Takedown bot should not submit takedowns " "for parked domains",
            "repo": site,
            "at": NOW - 3 * DAY,
        },
        {
            "title": "sc-27426",
            "task": "WHOIS for takedown and down checks",
            "repo": site,
            "at": NOW - 9 * DAY,
        },
        {
            "title": "tts-cost",
            "task": "measure kokoro TTS latency per request",
            "repo": voice,
            "at": NOW - 20 * DAY,
        },
        {
            "title": "disk-cleanup",
            "task": "find what is eating my disk space in " "WSL",
            "repo": "",
            "general": True,
            "at": NOW - 4 * DAY,
        },
        {
            "title": "flight-prices",
            "task": "compare flight prices to Lisbon in " "March",
            "repo": "",
            "general": True,
            "at": NOW - 6 * DAY,
        },
    ]
    order = [app, site, voice, balatro]  # newest-used first
    return repos, order, history


def _guess(world, prompt):
    repos, order, history = world
    return rg.guess(prompt, order, history, now=NOW)


def _name(world, rel):
    return os.path.realpath(world[0][rel])


@pytest.mark.parametrize(
    "prompt, want",
    [
        # Named outright.
        ("fix the flaky voice router test in mindflock", "MindFlock/app"),
        (
            "sitecheck: retry whois when the registrar times out",
            "Allure_Security/sitecheck-bot7",
        ),
        # Like past sessions there.
        (
            "takedown bot sends the same takedown twice for one domain",
            "Allure_Security/sitecheck-bot7",
        ),
        ("the New session dialog forgets which agent I picked", "MindFlock/app"),
        # The README speaks to it.
        ("whisper transcription is slow on long recordings", "voice-lab"),
        ("run another PPO training stage with a bigger JAX batch", "BalatroAI"),
        # About the computer, or a plain question.
        ("how much disk space is left on my laptop?", "general"),
        ("what's the difference between a Roth and a traditional IRA", "general"),
        ("summarize this pdf for me", "general"),
        ("compare hotel prices in Lisbon for next weekend", "general"),
        ("install the latest node with brew", "general"),
    ],
)
def test_real_prompts(world, prompt, want):
    got = _guess(world, prompt)
    if want == "general":
        assert got["kind"] == "general", got
        assert got["path"] == ""
    else:
        assert got["kind"] == "repo", got
        assert got["path"] == _name(world, want), got
    assert got["why"] and len(got["why"]) <= 60


def test_why_says_what_matched(world):
    named = _guess(world, "fix the flaky voice router test in mindflock")
    assert "mindflock" in named["why"]
    like = _guess(world, "takedown bot sends the same takedown twice for one domain")
    assert like["why"].startswith("like “") or "README" in like["why"]
    readme = _guess(world, "whisper transcription is slow on long recordings")
    assert "whisper" in readme["why"] or "transcription" in readme["why"]
    disk = _guess(world, "how much disk space is left on my laptop?")
    assert disk["why"]  # a past General session ("like …") or "a general question"
    chore = _guess(world, "clean up my downloads folder")
    assert chore["kind"] == "general" and chore["why"].startswith(
        "about the computer (“"
    )
    # a non-computer word is never called "about the computer"
    hotel = _guess(world, "find a hotel near the conference venue")
    assert hotel["kind"] == "general" and hotel["why"] == "not about code (“hotel”)"


def test_alternatives_offer_general_and_repos(world):
    got = _guess(world, "fix the flaky voice router test in mindflock")
    kinds = [a["kind"] for a in got["alternatives"]]
    assert "general" in kinds
    assert all(a["path"] != got["path"] for a in got["alternatives"])


def test_nothing_known_is_general():
    got = rg.guess("refactor the payment module", [], [], now=NOW)
    assert got["kind"] == "general"
    assert got["confident"] is False


def test_code_task_with_no_clue_takes_the_newest_repo_unconfidently(world):
    got = _guess(world, "the failing test in the build should pass")
    assert got["kind"] == "repo"
    assert got["path"] == _name(world, "MindFlock/app")
    assert got["confident"] is False
    assert "recent" in got["why"]


def test_words_and_name_parts():
    assert rg.words("Fix flakyTests in the voice_router") == [
        "flaky",
        "test",
        "voice",
        "router",
    ]
    assert "sitecheck" in rg.name_parts("/x/sitecheck-bot7")
    assert "bot" in rg.name_parts("/x/sitecheck-bot7")
    assert {"mind", "flock", "mindflock"} <= set(rg.name_parts("/x/MindFlock"))


def test_readme_words_cached_until_changed(tmp_path):
    (tmp_path / "README.md").write_text("alpha alpha beta")
    assert rg.readme_words(str(tmp_path))[:2] == ["alpha", "beta"]
    os.utime(tmp_path / "README.md", (1, 1))
    (tmp_path / "README.md").write_text("gamma gamma gamma")
    os.utime(tmp_path / "README.md", (2, 2))
    assert rg.readme_words(str(tmp_path))[0] == "gamma"


def test_history_rows_reads_live_and_closed(tmp_path):
    class _WT:
        def GetRepoPath(self):
            return "/r/app"

    class _Inst:
        Title = "x"
        Task = "do a thing"
        Path = "/r/app"
        General = False
        UpdatedAt = None
        _git_worktree = _WT()

    closed = [
        {
            "title": "g",
            "closed_at": "2026-12-01T10:00:00+00:00",
            "data": {
                "task": "weather",
                "general": True,
                "path": "/h/.mindflock/general/g",
            },
        },
        {
            "title": "w",
            "closed_at": "2026-12-01T10:00:00+00:00",
            "data": {
                "task": "fix",
                "path": "/r/site",
                "worktree": {"repo_path": "/r/site"},
            },
        },
    ]
    rows = rg.history_rows([_Inst()], closed)
    assert rows[0]["repo"] == "/r/app" and not rows[0]["general"]
    assert rows[1]["general"] and rows[1]["repo"] == ""
    assert rows[2]["repo"] == "/r/site" and rows[2]["at"] > 0


# --------------------------------------------------------------------------- #
# N2: a project named in the words is the project
# --------------------------------------------------------------------------- #
def test_a_hyphenated_project_named_in_full_beats_one_used_more(tmp_path):
    web = tmp_path / "acme-web"
    api = tmp_path / "acme-api"
    web.mkdir()
    api.mkdir()
    # acme-api has the recent history (the scratch app's sessions).
    history = [
        {
            "title": "bump-deps",
            "task": "bump the dependencies",
            "repo": str(api),
            "at": 0,
        }
        for _ in range(6)
    ]
    for text in (
        "tomorrow morning, bump the dependencies in acme-web",
        "update the README in acme-web",
    ):
        g = rg.guess(text, [str(api), str(web)], history, readme_of=lambda r: [])
        assert g["name"] == "acme-web", text
        assert g["confident"] is True, text
