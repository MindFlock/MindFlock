"""L9: the phone reads GET /api/decisions ONCE for Home, the stack and the
session's card (mobile-home.js ``share``), and backs off 2 → 4 → 8 → 30 s
while the read fails, back to its pace on the first answer. Three readers on
fixed clocks were battery and server load on a phone."""

from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path

import pytest

STATIC = Path(__file__).resolve().parents[2] / "backend" / "web" / "static"

pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")

_HARNESS = """
let NOW = 1000000;
Date.now = () => NOW;
global.window = {}; global.document = {hidden: false};
global.MindFlockMarks = {due: () => true, mark: () => 0, saw: () => {}};
const calls = [];
let answer = "ok";   // "ok" | "fail" | "hang"
const pending = [];
global.fetch = (url) => {
  calls.push(url);
  const body = {count: 1, counts: {blocked: 1}, cards: [{id: "c" + calls.length, band: "blocked", session: {title: "lg"}}]};
  if (answer === "hang") return new Promise((r) => pending.push(() => r({ok: true, json: () => Promise.resolve(body)})));
  if (answer === "fail") return Promise.resolve({ok: false, status: 502, json: () => Promise.resolve({})});
  return Promise.resolve({ok: true, json: () => Promise.resolve(body)});
};
const settle = () => new Promise((r) => setTimeout(r, 0));
"""


def _run(body: str):
    script = _HARNESS + (STATIC / "mobile-home.js").read_text() + body
    res = subprocess.run(
        ["node", "-e", script], capture_output=True, text=True, timeout=30
    )
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout.strip().splitlines()[-1])


def test_three_readers_on_their_clocks_make_one_read_and_all_get_it():
    out = _run("""
(async () => {
  const H = window.MindFlockHome;
  const got = {stack: 0, card: 0};
  H.listen((b) => { got.stack += 1; });
  H.listen((b) => { got.card += 1; });
  H.readDecisions(false);  // Home's clock
  H.share(false);          // the stack's clock, while that read is out
  H.share(false);          // the card's clock
  await settle(); await settle();
  NOW += 1500; H.share(false); H.share(false);   // fresh: served by that answer
  await settle(); await settle();
  const one = calls.length;
  NOW += 1000; H.share(false);                   // older than 2 s: read again
  await settle(); await settle();
  console.log(JSON.stringify({one, two: calls.length, got, home: H.decisions().cards.length}));
})();
""")
    assert out["one"] == 1
    assert out["two"] == 2
    assert out["got"] == {"stack": 2, "card": 2}
    assert out["home"] == 1


def test_a_failing_read_waits_2_4_8_then_30_s_and_one_answer_ends_it():
    out = _run("""
(async () => {
  const H = window.MindFlockHome;
  answer = "fail";
  const at = [];
  const tryEvery = async (upTo) => {   // every clock tick for upTo ms, 500 ms apart
    for (let t = 0; t < upTo; t += 500) {
      const n = calls.length;
      H.share(false);
      await settle(); await settle();
      if (calls.length > n) at.push(NOW);
      NOW += 500;
    }
  };
  const t0 = NOW;
  await tryEvery(80000);
  const gaps = at.slice(1).map((t, i) => t - at[i]);
  answer = "ok";
  NOW += 30000; H.share(false); await settle(); await settle();
  const after = calls.length;
  NOW += 2500; H.share(false); await settle(); await settle();
  console.log(JSON.stringify({gaps: gaps.slice(0, 6), back: calls.length - after}));
})();
""")
    assert out["gaps"][:5] == [2000, 4000, 8000, 30000, 30000]
    assert out["back"] == 1  # the first answer: back to the normal pace


def test_a_forced_read_skips_the_wait_and_never_takes_the_older_answer():
    out = _run("""
(async () => {
  const H = window.MindFlockHome;
  answer = "fail"; H.share(false); await settle(); await settle();
  const a = calls.length;
  H.share(false); await settle();
  const waited = calls.length === a;
  answer = "ok"; H.share(true); await settle(); await settle();
  const forced = calls.length === a + 1;
  // A forced ask while a read is out reads again right after it.
  NOW += 5000; answer = "hang"; H.share(false); H.share(true);
  const before = calls.length;
  answer = "ok"; pending.shift()(); await settle(); await settle(); await settle();
  console.log(JSON.stringify({waited, forced, again: calls.length - before}));
})();
""")
    assert out == {"waited": True, "forced": True, "again": 1}


def test_the_stack_and_the_card_ask_home_and_keep_their_own_read_only_without_it():
    stack = (STATIC / "mobile-stack.js").read_text()
    work = (STATIC / "mobile-work.js").read_text()
    for js in (stack, work):
        assert "h.listen(listened);" in js
    assert "h.share(force !== false);" in stack
    assert "read(false); }, READ_MS);" in stack  # the clock: not forced
    assert "h.share(!!force);" in work


def test_an_answer_with_only_the_count_paints_home_and_is_not_a_failure():
    """An older server answers the count and its groups, no cards: Home
    paints them (take) and nothing backs off (CI, test_phone_away: Home
    stayed on its grey rows)."""
    out = _run("""
global.fetch = (url) => { calls.push(url); return Promise.resolve({ok: true, json: () => Promise.resolve({count: 5, counts: {blocked: 2}})}); };
(async () => {
  const H = window.MindFlockHome;
  let heard = 0;
  H.listen(() => { heard += 1; });
  H.share(true); await settle(); await settle();
  const count = H.decisions() && H.decisions().count;
  NOW += 2500; H.share(false); await settle(); await settle();
  console.log(JSON.stringify({count, heard, reads: calls.length}));
})();
""")
    assert out == {"count": 5, "heard": 2, "reads": 2}
