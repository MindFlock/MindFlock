#!/usr/bin/env python3
"""A scratch MindFlock the iPhone simulator can pair with (w156).

    uv run --group dev --group web python ios/scripts/sim_server.py \\
        [--scenario phone-v1] [--out /tmp/mf-sim.json]

It is ``scripts/preview.py up`` (an isolated scratch MindFlock with sample
sessions, cards and routes: its own home, tmux socket, spare port and stub
agent; never the real ``~/.mindflock``, tmux server or ports 9000/8765) with
the two things a phone's sign-in needs and a preview turns off:

- the sign-in gate on (``general.auth_mode = "on"``, set once the sample
  data is in: the preview seeds through its API without a sign-in) with
  phone sign-ins on (``general.phone_pairing``), and
- a ``tailscale`` stub whose ``serve status`` says it fronts the scratch
  port, so the server has a phone address and mints a pairing code.

Once seeded it mints one pairing code the way Settings › Your phone does and
prints it twice: as the computer gives it (its https name, which nothing
answers) and on ``http://127.0.0.1:<port>``, the one address the simulator
may use over plain http. Hand the second to the app:

    xcrun simctl launch <device> ai.mindflock.app -MFSimulatedScan '<link>'

A code works once, for ten minutes: ``--ticket`` on a running one mints
another. Ctrl-C (or SIGTERM) stops the server and removes the scratch dir.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import secrets
import signal
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(REPO), str(REPO / "scripts")]

from mfpreview import scenarios  # noqa: E402
from mfpreview.sandbox import PreviewError, Sandbox  # noqa: E402
from preview_scenarios import register  # noqa: E402

register(scenarios)

# v1-fleet plus a plan waiting for its go: every kind of card the app answers
# (permission, choice, plan, finished work, failed check, a stop) on one
# computer, for LiveServerUITests.
if "phone-v1" not in scenarios.SCENARIOS:
    _fleet = scenarios.SCENARIOS["v1-fleet"]
    scenarios.SCENARIOS["phone-v1"] = dict(
        _fleet,
        summary="v1-fleet and a plan waiting for its go (rate-limit-plan): "
        "every card kind the iPhone app answers.",
        sessions=list(_fleet["sessions"]) + ["rate-limit-plan"],
    )

#: The scratch computer's own (stub) tailnet name.
NAME = "sim-laptop"


class PhoneSandbox(Sandbox):
    """A preview sandbox whose server takes phone sign-ins."""

    def build_env(self):
        env = super().build_env()
        # The gate follows the settings file (auth_mode = on), not the
        # preview's MINDFLOCK_AUTH=0.
        env.pop("MINDFLOCK_AUTH", None)
        self.env = env
        return env

    def lay_out(self) -> None:
        super().lay_out()
        s = json.loads(self.settings_path.read_text())
        g = s.setdefault("general", {})
        g["auth_mode"] = "off"  # on once seeded (gate_on)
        g["auth_token"] = self.token = secrets.token_urlsafe(24)
        g["phone_pairing"] = True
        self.settings_path.write_text(json.dumps(s, indent=2))
        self.settings_path.chmod(0o600)
        doc = {
            "BackendState": "Running",
            "Self": {
                "DNSName": NAME + ".sim.ts.net.",
                "HostName": NAME,
                "TailscaleIPs": ["100.64.0.1"],
                "Online": True,
                "OS": "macOS",
            },
            "Peer": {},
        }
        (self.scratch / "no-tailnet.json").write_text(json.dumps(doc))
        stub = self.bin_dir / "tailscale"
        stub.write_text(
            "#!/bin/sh\n"
            'if [ "$1 $2" = "serve status" ]; then\n'
            "  echo 'https://%s.sim.ts.net (tailnet only)'\n"
            "  echo '|-- / proxy http://127.0.0.1:%d'\n"
            "  exit 0\n"
            "fi\n"
            'echo "tailscale: a stub in the iPhone simulator harness" >&2\n'
            "exit 1\n" % (NAME, self.port)
        )
        stub.chmod(0o755)


    def gate_on(self) -> None:
        """The sign-in gate on, as Settings › Security turns it on (read
        fresh by every request)."""
        s = json.loads(self.settings_path.read_text())
        s.setdefault("general", {})["auth_mode"] = "on"
        self.settings_path.write_text(json.dumps(s, indent=2))


def browser_call(base: str, token: str, method: str, path: str, body=None):
    """A call as the person's own browser on this machine makes it: signed
    in with the computer's own cookie, no bearer, a same-origin fetch (what
    minting a phone code requires)."""
    cookie = "mf_auth_%s=%s" % (hashlib.sha256(token.encode()).hexdigest()[:12], token)
    req = urllib.request.Request(
        base + path,
        data=None if body is None else json.dumps(body).encode(),
        headers={
            "Content-Type": "application/json",
            "Sec-Fetch-Site": "same-origin",
            "Cookie": cookie,
        },
        method=method,
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as err:
        try:
            return err.code, json.loads(err.read() or b"{}")
        except ValueError:
            return err.code, {}


def mint(base: str, token: str) -> dict:
    """One pairing code: ``{link, simulator_link, expires_at}``."""
    status, doc = browser_call(base, token, "POST", "/api/mobile/ticket", {})
    url = str((doc or {}).get("url") or "")
    if status != 200 or "#" not in url:
        raise PreviewError("no pairing code (%s): %r" % (status, doc))
    frag = urllib.parse.urlsplit(url).fragment
    return {
        "link": url,
        "simulator_link": "%s/pair#%s" % (base, frag),
        "expires_at": doc.get("expires_at"),
    }


def stall_control(sb: "PhoneSandbox") -> "tuple":
    """A control port on 127.0.0.1 for LiveServerUITests: ``GET
    /stall?seconds=N`` (1 to 60) stops the scratch server's own process
    (SIGSTOP on ``sb.proc``, nothing else) and lets it go on after N seconds
    (SIGCONT): a computer that goes quiet and comes back. Returns ``(base
    url, resume)``; ``resume`` lets it go on at once (before stopping)."""
    import http.server
    import threading

    lock = threading.Lock()
    timers = []

    def resume() -> None:
        with lock:
            for t in timers:
                t.cancel()
            timers.clear()
            if sb.proc and sb.proc.poll() is None:
                os.kill(sb.proc.pid, signal.SIGCONT)

    class Handler(http.server.BaseHTTPRequestHandler):
        def log_message(self, *args):  # quiet
            pass

        def do_GET(self):
            u = urllib.parse.urlparse(self.path)
            q = urllib.parse.parse_qs(u.query)
            try:
                n = float((q.get("seconds") or ["0"])[0])
            except ValueError:
                n = 0
            if u.path != "/stall" or not 1 <= n <= 60 or not sb.proc or sb.proc.poll() is not None:
                self.send_response(400)
                self.end_headers()
                return
            with lock:
                os.kill(sb.proc.pid, signal.SIGSTOP)
                t = threading.Timer(n, resume)
                t.daemon = True
                timers.append(t)
                t.start()
            body = json.dumps({"stalled": n}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return "http://127.0.0.1:%d" % srv.server_address[1], resume


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    p.add_argument("--scenario", default="phone-v1")
    p.add_argument("--out", help="also write the URL and pairing code here (JSON)")
    p.add_argument("--port", type=int, default=0)
    p.add_argument("--ticket", metavar="OUT_JSON", help="mint another code on a running one (its --out file)")
    a = p.parse_args()
    if a.ticket:
        was = json.loads(Path(a.ticket).read_text())
        print(json.dumps(mint(was["url"], was["token"]), indent=2))
        return 0

    stop = {"now": False}

    def _stop(*_):
        stop["now"] = True

    for sig in (signal.SIGTERM, signal.SIGHUP, signal.SIGINT):
        signal.signal(sig, _stop)
    run_dir = Path(tempfile.gettempdir()) / "mindflock-sim-run"
    sc = scenarios.get(a.scenario)
    sb = PhoneSandbox(
        scenario=a.scenario,
        run_dir=run_dir,
        port=a.port,
        onboarded=sc.get("onboarded", True),
        keep=False,
    )
    resume = None
    try:
        sb.start()
        made = scenarios.seed(sb, a.scenario)
        sb.gate_on()
        state = {}
        for _ in range(40):
            # The settings are read again when the file changes: wait for
            # the gate and phone sign-ins to read as on.
            _st, state = browser_call(sb.base_url, sb.token, "GET", "/api/mobile/pairing")
            if state.get("live"):
                break
            time.sleep(0.5)
            sb.gate_on()
        else:
            raise PreviewError("phone sign-ins never came on: %r" % (state,))
        code = mint(sb.base_url, sb.token)
        control, resume = stall_control(sb)
        out = dict(
            code,
            # The scratch computer's own access token: a sign-in to a
            # throwaway server on 127.0.0.1, gone with it.
            token=sb.token,
            url=sb.base_url,
            phone=sb.base_url + "/m",
            scenario=a.scenario,
            seeded=made,
            scratch=str(sb.scratch),
            tmux_socket=str(sb.tmux_socket),
            log=str(sb.log_path),
            # GET <control>/stall?seconds=N: the server goes quiet N seconds.
            control=control,
        )
        text = json.dumps(out, indent=2, default=str)
        print(text, flush=True)
        if a.out:
            Path(a.out).write_text(text)
        while not stop["now"]:
            time.sleep(1)
    except PreviewError as err:
        print("sim_server: %s" % err, file=sys.stderr, flush=True)
        return 2
    finally:
        if resume is not None:
            resume()  # never stop a server that is itself stopped
        report = sb.stop()
        print("sim_server stopped: %s" % json.dumps(report, default=str), file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
