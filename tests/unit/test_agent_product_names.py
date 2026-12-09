"""Every bundled agent has ONE product name, spelled the same in the four
places that carry the map: the server's agent cards (connections), the
red-zone pill (red_zone_monitor), the first-run wizard (init_wizard) and the
web UI (frontend/src/lib/agentNames.ts). A provider added to BUILTIN_CONFIGS
without a name reads as its capitalised id ("Minimax-code") — this fails
first."""

from __future__ import annotations

import re
from pathlib import Path

from backend import init_wizard, providers
from backend.web.addons import connections
from backend.web.core import red_zone_monitor

ROOT = Path(__file__).resolve().parents[2]


def _ts_names() -> dict:
    text = (ROOT / "frontend/src/lib/agentNames.ts").read_text(encoding="utf-8")
    body = text[text.index("AGENT_NAMES") : text.index("};")]
    return {
        k: v
        for k, v in re.findall(r'^\s*"?([a-z][a-z0-9-]*)"?:\s*"([^"]+)",', body, re.M)
    }


def test_every_bundled_agent_has_a_product_name():
    names = set(providers.BUILTIN_NAMES) - {"generic"}
    missing = names - set(connections.AGENT_NAMES)
    assert not missing, missing


def test_the_four_maps_agree():
    py = connections.AGENT_NAMES
    assert red_zone_monitor._CLI_LABELS == py
    assert init_wizard._AGENT_NAMES == py
    assert _ts_names() == py


def test_new_agents_read_as_products():
    assert connections.agent_product_name("minimax-code") == "MiniMax Code"
    assert connections.agent_product_name("grok") == "Grok Build"
    assert init_wizard.agent_name("qwen") == "Qwen Code"
    # A custom agent still reads as its id.
    assert connections.agent_product_name("mycli") == "Mycli"
