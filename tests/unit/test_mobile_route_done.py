"""The phone's Done on a route stop never answers "no such route".

The owner, on a phone: "i mark things as done and it says no such route".
Done on the phone (Home's Done pill, ⋯ → Done, the session's route card)
posts the stop the row showed to ``POST /api/flights/<id>/steps/<sid>/done``.
That id is only good on the server that holds the route, and only while it
does:

* a row of another of your devices (``<device>::<title>``) carries THAT
  device's route id — posted here it was 404 ``no such route`` (fixed in
  ba41f511 by the session-addressed ``/api/instances/<title>/route/<verb>``;
  a row is "elsewhere" by its ``device`` OR a namespaced title, as the
  desktop's lib/needsYou.ts ``elsewhere`` reads it);
* a row the phone held from before the route was replaced or removed (a
  page woken from the background acts on its last list): the id is gone
  here too.

The phone now asks again by the session when the id is gone, so the
session's current route takes the Done; with no route left it says so in
words. The API half runs the real server on a scratch store; the phone half
runs the page's own functions under node with a fake ``fetch``."""

from __future__ import annotations

import json
import shutil
import subprocess
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from backend.web import server
from backend.web.core import flights as F

STATIC = Path(__file__).resolve().parents[2] / "backend" / "web" / "static"


@pytest.fixture(autouse=True)
def _env(tmp_path, monkeypatch):
    monkeypatch.delenv("CS_WEB_MODE", raising=False)
    monkeypatch.setenv("MINDFLOCK_AUTH", "0")
    monkeypatch.setenv("MINDFLOCK_FLIGHTS_DIR", str(tmp_path / "flights"))
    from backend.web.core import flight_driver as D

    monkeypatch.setattr(D, "wake", lambda: None)
    yield


def _waiting(session="s"):
    """A route on ``session`` waiting on you at its stop s2 ("Read it")."""
    plan = F.save_plan(
        {
            "name": "Weekly blog post",
            "steps": [
                {"kind": "agent", "title": "Write it", "config": {"prompt": "x"}},
                {"kind": "you", "title": "Read it", "config": {"text": "Read it"}},
                {"kind": "command", "title": "Publish", "config": {"command": "true"}},
            ],
        }
    )
    f = F.take_off(plan, session=session)

    def fn(x):
        x["cursor"] = 1
        x["state"] = "waiting_you"
        x["step_states"]["s2"]["state"] = "waiting_you"
        x["step_states"]["s2"]["since"] = time.time()

    return F.mutate(f["id"], fn)


# --------------------------------------------------------------------------- #
# The API: a gone id is "no such route"; the session's own route takes it
# --------------------------------------------------------------------------- #
def test_a_stale_route_id_is_no_such_route_but_the_session_path_takes_the_done():
    old = _waiting()
    # The route the phone's row showed is replaced (cancelled, then cleared
    # away) and a new one on the same session now waits at the same stop.
    F.mutate(old["id"], lambda x: x.update(state="cancelled"))
    assert F.delete(old["id"])
    new = _waiting()
    c = TestClient(server.app)
    r = c.post("/api/flights/%s/steps/s2/done" % old["id"], json={})
    assert r.status_code == 404
    assert r.json()["detail"] == "no such route"  # what the owner saw
    r = c.post("/api/instances/s/route/done", json={"step": "s2"})
    assert r.status_code == 200, r.text
    assert F.get(new["id"])["step_states"]["s2"]["state"] == "done"


def test_with_no_route_left_the_session_path_says_so():
    old = _waiting()
    F.mutate(old["id"], lambda x: x.update(state="cancelled"))
    F.delete(old["id"])
    r = TestClient(server.app).post("/api/instances/s/route/done", json={"step": "s2"})
    assert r.status_code == 404 and r.json()["error"] == "no_route"


# --------------------------------------------------------------------------- #
# The phone: mobile.js's route helpers under node
# --------------------------------------------------------------------------- #
pytestmark_node = pytest.mark.skipif(shutil.which("node") is None, reason="needs node")


def _run(body: str) -> dict:
    js = (STATIC / "mobile.js").read_text()
    peer = js[
        js.index("  function isPeerRow(inst) {") : js.index(
            "  function peerWho(inst) {"
        )
    ]
    src = js[js.index("  var SESSION_STATES = {") : js.index("  // O1: attention rank")]
    res = subprocess.run(
        [shutil.which("node"), "-e", peer + src + body],
        capture_output=True,
        text=True,
        timeout=30,
    )
    assert res.returncode == 0, res.stderr
    return json.loads(res.stdout)


ROW = {
    "title": "post",
    "activity": "idle",
    "flight": {
        "id": "f_old",
        "plan_name": "Weekly blog post",
        "state": "waiting_you",
        "step": {"id": "s2", "title": "Read it", "kind": "you"},
    },
}

# A fake fetch: answers by path from `answers`, records every call.
FAKE_FETCH = """
function nameOf(t) { return t; }
var calls = [];
function fakeFetch(answers) {
  return function (path, opts) {
    calls.push([path, opts && opts.body]);
    var a = answers[path] || [404, {detail: 'Not Found'}];
    return Promise.resolve({ ok: a[0] < 300, status: a[0],
      json: function () { return Promise.resolve(a[1]); } });
  };
}
"""


@pytestmark_node
def test_the_phones_done_asks_again_by_the_session_when_the_id_is_gone():
    out = _run(
        FAKE_FETCH + "var row = %s, fl = row.flight;"
        "fetch = fakeFetch({"
        " '/api/flights/f_old/steps/s2/done': [404, {error: 'unknown_flight', detail: 'no such route'}],"
        " '/api/instances/post/route/done': [200, {ok: true, flight: {id: 'f_new'}}]});"
        "routeFetch(row, fl, 'done').then(function (x) {"
        " console.log(JSON.stringify({ok: x.r.ok, calls: calls, j: x.j}));"
        "});" % json.dumps(ROW)
    )
    assert out["ok"] is True
    assert [c[0] for c in out["calls"]] == [
        "/api/flights/f_old/steps/s2/done",
        "/api/instances/post/route/done",
    ]
    assert json.loads(out["calls"][1][1]) == {"step": "s2"}


@pytestmark_node
def test_with_no_route_left_the_phone_says_so_in_words_never_no_such_route():
    out = _run(
        FAKE_FETCH + "var row = %s, fl = row.flight;"
        "fetch = fakeFetch({"
        " '/api/flights/f_old/steps/s2/done': [404, {error: 'unknown_flight', detail: 'no such route'}],"
        " '/api/instances/post/route/done': [404, {error: 'no_route', detail: \"post isn't on a route now\"}]});"
        "routeFetch(row, fl, 'done').then(function (x) {"
        " console.log(JSON.stringify({ok: x.r.ok, words: routeErrWords(row, 'done', x.r.status, x.j)}));"
        "});" % json.dumps(ROW)
    )
    assert out["ok"] is False
    assert "no such route" not in out["words"]
    assert (
        out["words"]
        == "post isn't on that route any more: it finished or was replaced. Nothing is left to mark done there."
    )


@pytestmark_node
def test_a_namespaced_row_is_another_devices_route_like_the_desktop_reads_it():
    out = _run(
        "var fl = %s;"
        "console.log(JSON.stringify({"
        " ns: remoteRoute({title: 'mini::post', flight: fl}),"
        " dev: remoteRoute({title: 'post', device: 'mini', flight: fl}),"
        " here: remoteRoute({title: 'post', flight: fl}),"
        " peer: remoteRoute({title: 'p::post', device: 'p', remote_peer: true, flight: fl}),"
        " path: routeVerbPath({title: 'mini::post', flight: fl}, fl, 'done')"
        "}));" % json.dumps(ROW["flight"])
    )
    assert out == {
        "ns": True,
        "dev": True,
        "here": False,
        "peer": False,
        "path": "/api/instances/mini%3A%3Apost/route/done",
    }
