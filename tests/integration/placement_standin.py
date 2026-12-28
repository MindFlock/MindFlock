"""A stand-in computer for the loopback placement tests (not a test module).

A small HTTP server on 127.0.0.1, run as its own process with its own home
(its own receipt store, flights store and decision log), answering what a
MindFlock answers when another computer of yours places a start on it — with
the REAL receiving code: ``spawn_intent`` receipts (as ``server.
_once_per_request`` uses them), ``placement_apply.receive_carried`` /
``finish_carried`` (as ``session_create.create_requested`` calls them),
``placement_apply.received_status`` / ``received_cancel``. Only the session
itself is pretend: a create appends its title to ``sessions.json``.

``python placement_standin.py --dir D --port P``. The chosen port is written
to ``D/port``. What the next create does is read from ``D/mode`` on every
request, so a test changes it between requests or restarts:

``ok``                  arm the route, make the session, answer.
``full``                arm the route, then answer as a computer low on
                        memory does (409 ``memory_confirm``): nothing made.
``slow``                arm, make the session, then answer only after
                        ``D/delay`` seconds (the sender gives up first).
``late``                wait ``D/delay`` seconds BEFORE taking the create (it
                        arrives after the sender started asking about it).
``crash_after_arm``     arm the route, then die before making the session.
``crash_after_create``  arm, make the session, then die before answering.
``old``                 a MindFlock from before T-111 and before request ids:
                        no ``/api/placement/requests`` route; ``route_start``
                        and ``ticket`` mean nothing to it; a ``plan`` it has no
                        saved route of is refused (400), as every MindFlock
                        with routes on create does; without a ``plan`` it
                        makes the session (with no route).

Nothing here contacts anything but 127.0.0.1.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))

SENDER = {"device": "laptop", "verified": True}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", required=True)
    ap.add_argument("--port", type=int, default=0)
    args = ap.parse_args()
    home = Path(args.dir)
    home.mkdir(parents=True, exist_ok=True)
    os.environ["MINDFLOCK_PLACEMENT_REQUESTS_FILE"] = str(home / "requests.json")
    os.environ["MINDFLOCK_PLACEMENT_LOG"] = str(home / "placement_log.jsonl")
    os.environ["MINDFLOCK_PLACEMENT_FILE"] = str(home / "placement.json")
    os.environ["MINDFLOCK_PLACEMENT_UNSETTLED_FILE"] = str(home / "unsettled.json")
    os.environ["MINDFLOCK_FLIGHTS_DIR"] = str(home / "flights")
    (home / "flights").mkdir(exist_ok=True)

    from backend.web.core import placement_apply as A
    from backend.web.core import placement_log as L
    from backend.web.core import spawn_intent as SI

    L.FAIR_SHARE["mod"] = False  # its own decision log, in its own home

    lock = threading.Lock()
    sessions_path = home / "sessions.json"

    def sessions() -> list:
        try:
            return json.loads(sessions_path.read_text())
        except (OSError, ValueError):
            return []

    def make(title: str) -> None:
        with lock:
            rows = sessions()
            rows.append(title)
            tmp = sessions_path.with_suffix(".tmp")
            tmp.write_text(json.dumps(rows))
            os.replace(tmp, sessions_path)

    def exists(title: str) -> bool:
        return title in sessions()

    # "Does a session with this name exist here": its pretend sessions.
    A._local_exists = exists

    def mode() -> str:
        try:
            return (home / "mode").read_text().strip() or "ok"
        except OSError:
            return "ok"

    def delay() -> float:
        try:
            return float((home / "delay").read_text().strip())
        except (OSError, ValueError):
            return 3.0

    def create(body: dict):
        """POST /api/instances, as the server runs a placed create."""
        m = mode()
        if m == "late":
            time.sleep(delay())
        rid = body.pop("request_id", None)
        title = str(body.get("title") or "")
        if m == "old":
            body.pop("placed_by", None)
            if body.get("plan"):
                return 400, {
                    "error": "no such route: %s" % body["plan"],
                    "code": "unknown_plan",
                    "field": "plan",
                }
            if exists(title):
                return 409, {"error": "instance %s already exists" % title}
            make(title)
            return 202, {"title": title, "status": "loading"}
        if rid is not None:
            got = SI.receipt_begin("spawn", rid, meta={"title": title, **SENDER})
            if got is not None and got[0] == "done":
                return got[1], dict(got[2], replayed=True, request_id=rid)
            if got is not None and got[0] == "cancelled":
                return 409, {"error": "cancelled", "cancelled": True}
            if got is not None:
                return 409, {"in_progress": True, "error": "still being handled"}
        body.pop("placed_by", None)
        flight, refused = A.receive_carried(body, dict(SENDER))
        if refused is not None:
            out = json.loads(refused.body)
            if rid is not None:
                SI.receipt_finish("spawn", rid, refused.status_code, out)
            return refused.status_code, out
        if m == "crash_after_arm":
            os._exit(3)
        if m == "full":
            from fastapi.responses import JSONResponse

            resp = A.finish_carried(
                flight,
                JSONResponse(
                    {"memory_confirm": True, "message": "memory is low here"},
                    status_code=409,
                ),
            )
            out = json.loads(resp.body)
            if rid is not None:
                SI.receipt_finish("spawn", rid, 409, out)
            return 409, out
        if exists(title):
            from fastapi.responses import JSONResponse

            resp = A.finish_carried(
                flight,
                JSONResponse(
                    {"error": "a session named %s already exists" % title},
                    status_code=409,
                ),
            )
            out = json.loads(resp.body)
            if rid is not None:
                SI.receipt_finish("spawn", rid, 409, out)
            return 409, out
        make(title)
        SI.place_made(title)
        SI.place_saved([title])  # sessions.json is written: a restart keeps it
        if m == "crash_after_create":
            os._exit(3)
        from fastapi.responses import JSONResponse

        resp = A.finish_carried(
            flight, JSONResponse({"title": title, "status": "loading"}, status_code=202)
        )
        out = json.loads(resp.body)
        if rid is not None:
            SI.receipt_finish("spawn", rid, 202, out)
        if m == "slow":
            time.sleep(delay())
        return 202, out

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a) -> None:  # quiet
            pass

        def _send(self, status: int, body) -> None:
            data = json.dumps(body).encode("utf-8")
            try:
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
            except OSError:
                pass  # the sender gave up waiting

        def do_GET(self) -> None:  # noqa: N802
            path = self.path
            if path == "/api/instances":
                return self._send(200, [{"title": t} for t in sessions()])
            if path.startswith("/api/repos/find"):
                return self._send(200, {"matches": [{"path": str(home / "checkout")}]})
            if path.startswith("/api/placement/requests/"):
                if mode() == "old":
                    return self._send(404, {"detail": "Not Found"})
                rid = path.rsplit("/", 1)[-1]
                code, body = A.received_status(rid, dict(SENDER), exists=exists)
                return self._send(code, body)
            self._send(404, {"detail": "Not Found"})

        def do_POST(self) -> None:  # noqa: N802
            n = int(self.headers.get("Content-Length") or 0)
            try:
                body = json.loads(self.rfile.read(n).decode("utf-8") or "{}")
            except ValueError:
                body = {}
            path = self.path
            if path == "/api/instances":
                with lock:
                    with open(home / "bodies.jsonl", "a") as f:
                        f.write(json.dumps(body) + "\n")
                code, out = create(dict(body))
                return self._send(code, out)
            if path.startswith("/api/placement/requests/") and path.endswith("/cancel"):
                if mode() == "old":
                    return self._send(404, {"detail": "Not Found"})
                rid = path.split("/")[-2]
                code, out = A.received_cancel(rid, dict(SENDER), exists=exists)
                return self._send(code, out)
            self._send(404, {"detail": "Not Found"})

    srv = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    srv.daemon_threads = True
    (home / "port").write_text(str(srv.server_address[1]))
    srv.serve_forever()


if __name__ == "__main__":
    main()
