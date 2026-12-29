"""The ``home`` preview scenario: Home, the one pane for every computer.

Home is the session list's first row and a pane in the grid: what you typed,
whole, and under it where each part went and what came of it. Until Home's
server parts land (the home-server branch), this scenario serves them with a
stand-in that follows the contract (``home_fake_ext.py``, copied into the
scratch home as an extension; nothing of it ships)::

    preview up --scenario home --detach
    preview shot --view grid -o /tmp/home.png

The stand-in's scene is ``<scratch>/extensions/home-fake/scene.txt``:
``ten`` (ten things sent today on three computers, the default), ``empty``
(the first day), ``asks`` (a session asks a long question), ``wrong`` (a
send held as not sure), ``off`` (Home's computer is off), ``agentoff``
(the Assistant setting off) and ``many`` (300 entries). Write another name
there and take the next picture.

The sessions are three of the preview's stub sessions on this computer;
mac-mini and rig exist only in the stand-in's answers.
"""

from __future__ import annotations

import shutil
from pathlib import Path

SCENE_DEFAULT = "ten"


def prepare(sb) -> None:
    """Put the stand-in in the scratch home's extensions and turn on the
    experiment that loads extensions (the scratch settings only)."""
    from mfpreview.scenarios import write_settings

    d = sb.scratch / "extensions" / "home-fake"
    d.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path(__file__).with_name("home_fake_ext.py"), d / "extension.py")
    scene = d / "scene.txt"
    if not scene.exists():
        scene.write_text(SCENE_DEFAULT)
    write_settings(
        sb, {"ui": {"experimental": {"items": {"own-ext": True}, "kept": ["own-ext"]}}}
    )


def register(scenarios) -> None:
    scenarios.SCENARIOS["home"] = {
        "summary": "Home's row and pane over a stand-in Home server: scene "
        "in extensions/home-fake/scene.txt (ten, empty, asks, wrong, off, agentoff, many).",
        "sessions": ["api-auth", "billing-export", "docs-refresh"],
        "routes": [],
        "todos": False,
        "worker_report": False,
        "prepare": prepare,
    }
