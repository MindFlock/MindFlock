"""SPEC §14.2 (T-130): a person's own 0.24 keys carry over by action id. Every
keymap id 0.24 had is still an id in 1.0, so a binding saved under it still
binds; frontend/src/__tests__/migration14.test.ts drives the keys and pins the
same list, which this test holds to the v0.24.0 tag."""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
ID = re.compile(r'^\s+id: "([a-z-]+)"', re.M)


def _ids(text: str) -> set:
    return set(ID.findall(text))


def _at_tag() -> str:
    try:
        return subprocess.run(
            ["git", "show", "v0.24.0:frontend/src/lib/keymap.ts"],
            cwd=ROOT,
            capture_output=True,
            text=True,
            check=True,
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        pytest.skip("no v0.24.0 tag here (a shallow clone)")


def test_every_0_24_keymap_id_is_still_an_action():
    old = _ids(_at_tag())
    now = _ids((ROOT / "frontend/src/lib/keymap.ts").read_text())
    assert old, "the 0.24 keymap read no ids"
    assert sorted(old - now) == []


def test_the_vitest_list_is_0_24s_own():
    old = _ids(_at_tag())
    src = (ROOT / "frontend/src/__tests__/migration14.test.ts").read_text()
    block = src[
        src.index("const IDS_0_24 = [") : src.index(
            "];", src.index("const IDS_0_24 = [")
        )
    ]
    assert sorted(re.findall(r'"([a-z-]+)"', block)) == sorted(old)
