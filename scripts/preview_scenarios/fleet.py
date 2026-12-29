"""The ``fleet`` preview scenario: sessions on two devices.

Everything ``sky`` has (sessions in every state, routes, to-dos, check
cards), plus:

* ``worker-charts``: a third worker under ``orchestrator``, asking a
  permission question, so the lead has three workers and one needs you;
* four more sessions on this device (``api-rate-limit``, ``i18n-strings``,
  ``perf-budget``, ``onboarding-copy``), so Home scrolls;
* a second device, ``ethans-mac-mini``, with six sessions: ``ios-push`` and
  its two workers, ``android-release`` asking a permission, and two quiet
  ones. Its rows carry ``purpose`` (the one-line description).

The second device is a small fake MindFlock that answers
``/api/remote/hello`` and ``/api/instances`` on 127.0.0.2, on the preview's
own port (discovery tries a device's tailnet address on this server's port).
The sandbox's tailnet (the ``tailscale status --json`` document the server
reads from ``<scratch>/no-tailnet.json``) gets it as an online peer, so the
preview server finds it the way it finds a real device and lists its
sessions as ``ethans-mac-mini::<title>``. The
fake lives as long as the preview process (a daemon thread); its rows are
copies of this device's rows, renamed, taken once at seed time.
"""

from __future__ import annotations

import copy
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, List

DEVICE = "ethans-mac-mini"
DEVICE_IP = "127.0.0.2"

#: Sessions made on this device for the scenario (mfpreview.scenarios
#: SESSIONS shape).
LOCAL_SESSIONS: Dict[str, Dict[str, Any]] = {
    "worker-charts": {
        "repo": "acme-web",
        "parent": "orchestrator",
        "prompt": "Draw the dashboard's usage charts",
        "role": {
            "screen": "ask",
            "lines": ["The charts need a plotting library; I'll add one."],
            "ask": {
                "tool": "Bash command",
                "command": "npm install chart.js",
                "why": "Add chart.js as a dependency",
            },
        },
    },
    "api-rate-limit": {
        "repo": "acme-api",
        "prompt": "Rate limit the public API per key",
        "role": {
            "screen": "working",
            "lines": ["Adding a token bucket per API key in app/ratelimit.py"],
        },
    },
    "i18n-strings": {
        "repo": "acme-web",
        "prompt": "Move the dashboard's text into translation files",
        "role": {
            "screen": "working",
            "lines": ["Moving strings from src/App.tsx into locales/en.json"],
        },
    },
    "perf-budget": {
        "repo": "acme-web",
        "prompt": "Set a bundle size budget in CI",
        "role": {
            "screen": "idle",
            "lines": ["Added a 250 kB budget; the build is at 212 kB."],
        },
    },
    "onboarding-copy": {
        "repo": "acme-web",
        "prompt": "Tighten the onboarding screens' copy",
        "role": {"screen": "idle", "lines": ["Shortened the three welcome screens."]},
    },
}

#: The second device's sessions: (title, template, parent, task, purpose).
#: The template is a session of this device whose row is copied: its state is
#: what the copy shows.
REMOTE: List[tuple] = [
    (
        "ios-push",
        "orchestrator",
        "",
        "Add push notifications to the iOS app",
        "Push notifications for the iOS app",
    ),
    (
        "push-certs",
        "worker-ui",
        "ios-push",
        "Rotate the APNs certificates",
        "Rotating the push certificates",
    ),
    (
        "push-settings",
        "worker-api",
        "ios-push",
        "Add a notifications screen to Settings",
        "A notifications screen in Settings",
    ),
    (
        "android-release",
        "billing-export",
        "",
        "Fix the Android release build",
        "Getting the Android release build green",
    ),
    (
        "nightly-backup",
        "worker-api",
        "",
        "Check last night's database backup",
        "Checks the nightly backup",
    ),
    (
        "design-tokens",
        "worker-api",
        "",
        "Move the colours into design tokens",
        "Colours as design tokens",
    ),
]


def register(scenarios) -> None:
    scenarios.SESSIONS.update(LOCAL_SESSIONS)
    sky = scenarios.SCENARIOS["sky"]
    scenarios.SCENARIOS["fleet"] = {
        "summary": "Two devices: everything in sky, a lead with three workers "
        "(one asking), more sessions to scroll, and " + DEVICE + " with six "
        "sessions (one asking, a lead with two workers).",
        "sessions": list(sky["sessions"]) + list(LOCAL_SESSIONS),
        "routes": list(sky["routes"]),
        "todos": True,
        "worker_report": True,
        "fleet": True,
    }
    base = scenarios.seed

    def seed(sb, name):
        made = base(sb, name)
        if scenarios.get(name).get("fleet"):
            made["device"] = seed_device(sb, scenarios, made["problems"])
        return made

    scenarios.seed = seed


def _remote_rows(rows: List[dict]) -> List[dict]:
    by = {r.get("title"): r for r in rows}
    out = []
    now = time.time()
    for k, (title, template, parent, task, purpose) in enumerate(REMOTE):
        src = by.get(template)
        if not src:
            continue
        r = copy.deepcopy(src)
        r.update(
            title=title,
            name="",
            parent=parent,
            spawned=bool(parent),
            task=task,
            task_headline=task,
            task_headline_prompt=task,
            last_prompt=task,
            last_prompt_full=task,
            purpose=purpose,
            purpose_source="model",
            flight=None,
            branch="ethan/" + title,
            tmux_name="mindflock_" + title,
            activity_since=now - 60 * (k + 2),
            owner="",
            person="",
        )
        for key in ("path", "folder"):
            if r.get(key):
                r[key] = "/Users/ethan/acme/" + title
        if r.get("asking") and template == "billing-export":
            a = r["asking"]
            a["text"] = (
                "Bash command — Run the Gradle release build. Do you want to proceed?"
            )
        out.append(r)
    return out


def _serve(port: int, hello: dict, rows: List[dict]) -> ThreadingHTTPServer:
    body_hello = json.dumps(hello).encode()
    body_rows = json.dumps(rows).encode()

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 — http.server's name
            path = self.path.split("?", 1)[0]
            if path == "/api/remote/hello":
                body, status = body_hello, 200
            elif path == "/api/instances":
                body, status = body_rows, 200
            else:
                body, status = b'{"error": "not in the fleet preview"}', 404
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *a):  # quiet
            pass

    srv = ThreadingHTTPServer((DEVICE_IP, port), Handler)
    srv.daemon_threads = True
    threading.Thread(target=srv.serve_forever, name="fleet-device", daemon=True).start()
    return srv


def seed_device(sb, scenarios, log: List[str]) -> Dict[str, Any]:
    """Stand up the second device and wait until the preview lists it."""
    from mfpreview.sandbox import call

    rows = scenarios._rows(sb)
    remote = _remote_rows(rows)
    status, hello = call(sb.base_url, "GET", "/api/remote/hello")
    hello = dict(hello) if isinstance(hello, dict) else {"app": "mindflock"}
    hello.update(
        device=DEVICE,
        host=DEVICE,
        remote_control=True,
        auth=False,
        fleet="",
        shared_link="",
        shared_link_live=None,
    )
    try:
        _serve(sb.port, hello, remote)
    except OSError as err:
        log.append(
            "fleet: could not serve %s on %s:%d (%s)"
            % (DEVICE, DEVICE_IP, sb.port, err)
        )
        return {"device": DEVICE, "sessions": []}
    status_doc = {
        "BackendState": "Running",
        "Self": {
            "DNSName": "preview-laptop.preview.ts.net.",
            "HostName": "preview-laptop",
            "TailscaleIPs": ["127.0.0.1"],
            "Online": True,
            "OS": "linux",
        },
        "Peer": {
            "nodekey:fleet-preview": {
                "DNSName": DEVICE + ".preview.ts.net.",
                "HostName": DEVICE,
                "TailscaleIPs": [DEVICE_IP],
                "Online": True,
                "OS": "macOS",
            }
        },
    }
    # The file the sandbox names in MINDFLOCK_TAILSCALE_STATUS_FILE, read
    # afresh on every discovery sweep.
    (sb.scratch / "no-tailnet.json").write_text(json.dumps(status_doc))
    want = {DEVICE + "::" + r["title"] for r in remote}
    deadline = time.time() + 90
    seen: set = set()
    while time.time() < deadline:
        call(sb.base_url, "POST", "/api/devices/refresh", {})
        seen = {r.get("title") for r in scenarios._rows(sb)} & want
        if seen == want:
            break
        time.sleep(2)
    if seen != want:
        log.append("fleet: %s lists %d of %d sessions" % (DEVICE, len(seen), len(want)))
    return {"device": DEVICE, "sessions": sorted(seen)}
