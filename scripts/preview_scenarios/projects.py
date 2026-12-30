"""The ``projects`` preview scenario: Projects' list, one project's page and
Tell, over a stand-in for Projects' server (``projects_fake_ext.py``, copied
into the scratch home as an extension; nothing of it ships)::

    preview up --scenario projects --detach
    preview shot --view '#projects' -o /tmp/list.png
    preview shot --view '#projects/p-0000000003' -o /tmp/page.png

The scene is ``<scratch>/extensions/projects-fake/scene.txt``: ``seven``
(seven projects in every state and one offer, the default), ``first`` (no
project yet: six groups to sort), ``forty`` (forty loose sessions in eight
groups), ``empty`` (nothing). Write another name there and take the next
picture. Every project, person and number in it is made up.
"""

from __future__ import annotations

import shutil
from pathlib import Path

SCENE_DEFAULT = "seven"


def prepare(sb) -> None:
    """Put the stand-in in the scratch home's extensions and turn on the
    experiment that loads extensions (the scratch settings only)."""
    from mfpreview.scenarios import write_settings

    d = sb.scratch / "extensions" / "projects-fake"
    d.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(Path(__file__).with_name("projects_fake_ext.py"), d / "extension.py")
    scene = d / "scene.txt"
    if not scene.exists():
        scene.write_text(SCENE_DEFAULT)
    write_settings(
        sb, {"ui": {"experimental": {"items": {"own-ext": True}, "kept": ["own-ext"]}}}
    )


def register(scenarios) -> None:
    scenarios.SCENARIOS["projects"] = {
        "summary": "Projects' list, page and Tell over a stand-in server: scene in "
        "extensions/projects-fake/scene.txt (seven, first, forty, empty).",
        "sessions": ["api-auth", "billing-export", "docs-refresh"],
        "routes": [],
        "todos": False,
        "worker_report": False,
        "prepare": prepare,
    }
