"""Settings › Experimental (SPEC §9.7, T-162): the switches, the one-time
seed from what this computer already used, and the two server-side gates."""

import asyncio
import json
import os
import re
from pathlib import Path

import pytest

from backend.config import settings as settings_store
from backend.web.core import events, experimental

ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture
def home(tmp_path, monkeypatch):
    """A scratch MindFlock home with every store the evidence reads in it."""
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("MINDFLOCK_HOME", str(h))
    monkeypatch.setenv("MINDFLOCK_SETTINGS_FILE", str(h / "settings.json"))
    monkeypatch.setenv("MINDFLOCK_HOOKS_DIR", str(h / "hooks"))
    monkeypatch.setenv("MINDFLOCK_EXTENSIONS_DIR", str(h / "extensions"))
    monkeypatch.setenv("MINDFLOCK_PROMPT_QUEUE_FILE", str(h / "prompt_queues.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_FILE", str(h / "placement.json"))
    monkeypatch.setenv("MINDFLOCK_PLACEMENT_LOG", str(h / "placement_log.jsonl"))
    monkeypatch.setenv("MINDFLOCK_PEER_HOME", str(h / "peer"))
    settings_store.invalidate()
    yield h
    settings_store.invalidate()


def _write(path: Path, data) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data), encoding="utf-8")


def _hook(home: Path, event: str = "all") -> Path:
    p = home / "hooks" / event / "ping.sh"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text('#!/bin/sh\necho hi >> "$MINDFLOCK_HOME/ran"\n')
    p.chmod(0o755)
    return p


def test_a_new_install_uses_nothing_and_seeds_everything_off(home):
    assert experimental.used() == []
    assert experimental.stored() is None
    assert experimental.seed_once() == {}
    settings_store.invalidate()
    assert experimental.stored() == {}
    for eid in experimental.EXPERIMENT_IDS:
        assert experimental.is_on(eid) is False


def test_an_updating_user_with_queue_loops_keeps_them_on(home):
    """The ticket's acceptance: queue loops in use before 1.0 are still on
    after the update, and only they (and what else was used) are."""
    _write(
        home / "prompt_queues.json",
        {"api-auth": {"items": [{"id": "a", "text": "run the tests"}], "loop": True}},
    )
    assert experimental.used() == ["loops"]
    assert experimental.is_on("loops") is True  # before the seed: from evidence
    assert experimental.seed_once() == {"loops": True}
    settings_store.invalidate()
    doc = json.loads((home / "settings.json").read_text())
    assert doc["ui"]["experimental"] == {"items": {"loops": True}, "kept": ["loops"]}
    assert experimental.is_on("loops") is True
    assert experimental.is_on("trust") is False


def test_the_seed_is_written_once_and_never_overrides_the_person(home):
    _write(home / "prompt_queues.json", {"s": {"items": [], "loop": True}})
    settings_store.update_settings(ui={"experimental": {"items": {"loops": False}}})
    assert experimental.seed_once() is None
    settings_store.invalidate()
    assert experimental.is_on("loops") is False


def test_evidence_for_each_server_side_experiment(home):
    (home / "extensions" / "mine").mkdir(parents=True)
    (home / "extensions" / "mine" / "extension.py").write_text("")
    _hook(home, "session_created")
    _write(home / "placement.json", {"tags": ["gpu"]})
    _write(home / "peer" / "joint" / "link1.json", {"task": "x"})
    _write(home / "guest_links.json", {"g1": {"token": "t"}})
    _write(home / "peer" / "links.json", {"link1": {"name": "Maya"}})
    _write(home / "remote_devices.json", {"mac-mini": "tok"})
    settings_store.update_settings(general={"heavy_slots": 3})
    settings_store.invalidate()
    assert experimental.used() == [
        "own-ext",
        "shell-hooks",
        "placement",
        "engine",
        "joint",
        "guest-chat",
        "people-canvas",
        "trust",
    ]


def test_a_queue_that_does_not_loop_is_not_use(home):
    _write(home / "prompt_queues.json", {"s": {"items": [{"id": "a"}], "loop": False}})
    _write(home / "placement.json", {"auto": "on"})
    assert experimental.used() == []


def test_shell_hooks_run_only_while_the_switch_is_on(home):
    _hook(home)
    env = {"event": "session_created", "session": "api"}
    asyncio.run(events.run_shell_hooks(env))  # unseeded, folder in use: runs
    assert (home / "ran").exists()
    (home / "ran").unlink()
    settings_store.update_settings(
        ui={"experimental": {"items": {"shell-hooks": False}}}
    )
    asyncio.run(events.run_shell_hooks(env))
    assert not (home / "ran").exists()


def test_own_extensions_load_only_while_the_switch_is_on(home):
    from backend.web import addons

    ext = home / "extensions" / "mine"
    ext.mkdir(parents=True)
    (ext / "extension.py").write_text("raise RuntimeError('loaded')\n")
    addons.discover_extensions(None)
    assert [f["id"] for f in addons._LOAD_FAILURES] == ["mine"]  # it was tried
    settings_store.update_settings(ui={"experimental": {"items": {"own-ext": False}}})
    assert addons.discover_extensions(None) == []
    assert addons._LOAD_FAILURES == []  # not even imported


def test_the_flags_are_cleaned_like_the_bars():
    ui = settings_store.UiSettings.from_dict(
        {
            "experimental": {"items": {"loops": True, "x": "yes", 3: True}},
            "row_items": "no",
        }
    )
    assert ui.experimental == {"items": {"loops": True}}
    assert ui.row_items is None
    kept = settings_store.UiSettings.from_dict(
        {"experimental": {"items": {}, "kept": ["loops", 4, ""]}}
    )
    assert kept.to_dict() == {"experimental": {"items": {}, "kept": ["loops"]}}
    assert settings_store.UiSettings.from_dict({}).to_dict() == {}


def test_the_browser_keeps_the_same_ids():
    src = (ROOT / "frontend/src/lib/experiments.ts").read_text(encoding="utf-8")
    block = re.search(r"EXPERIMENT_IDS = \[(.*?)\] as const", src, re.S)
    assert block, "EXPERIMENT_IDS not found in lib/experiments.ts"
    ids = tuple(re.findall(r'"([a-z-]+)"', block.group(1)))
    assert ids == experimental.EXPERIMENT_IDS
