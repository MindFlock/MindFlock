"""Run the relay, or one operator command (OPERATIONS.md).

    python -m mindflock_relay serve [--host 0.0.0.0] [--port 8080]
    python -m mindflock_relay purge                 # retention, now
    python -m mindflock_relay forget --push-id HEX  # delete one phone's pairing
    python -m mindflock_relay stats                 # counts only

Settings come from the environment (config.py). ``serve`` turns uvicorn's
access log off: it would write every caller's address and path.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time

QUIET_LOGGERS = ("httpx", "httpcore", "hpack", "h2", "uvicorn.access")


def setup_logging() -> None:
    """Our one line per request at INFO; everything else at WARNING.

    httpx logs each request's URL at INFO, and an Apple URL holds the push
    address, so it is held to WARNING here (test_disclosure checks it).
    """
    logging.basicConfig(
        level=logging.WARNING, format="%(asctime)s %(levelname)s %(name)s %(message)s"
    )
    logging.getLogger("mindflock_relay").setLevel(logging.INFO)
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").disabled = True


def build(cfg):
    from .apns import FakeApns, HttpApns
    from .app import create_app

    if cfg.fake_apple:
        logging.getLogger("mindflock_relay").warning(
            "MFR_FAKE_APPLE=1: nothing is sent to Apple (local trials only)"
        )
        apple = FakeApns()
    else:
        apple = HttpApns.production(cfg.apns_key_pem, cfg.key_id, cfg.team_id)
    return create_app(cfg, apple)


def main(argv=None) -> int:
    from .config import from_env
    from .store import Store

    p = argparse.ArgumentParser(prog="mindflock_relay")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("serve")
    s.add_argument("--host", default=os.environ.get("MFR_HOST", "0.0.0.0"))
    s.add_argument("--port", type=int, default=int(os.environ.get("MFR_PORT", "8080")))
    sub.add_parser("purge")
    f = sub.add_parser("forget")
    f.add_argument(
        "--push-id", required=True, help="the push id the phone shows (16+ hex)"
    )
    sub.add_parser("stats")
    args = p.parse_args(argv)

    if args.cmd in (None, "serve"):
        import uvicorn

        setup_logging()

        cfg = from_env()
        uvicorn.run(
            build(cfg),
            host=getattr(args, "host", "0.0.0.0"),
            port=getattr(args, "port", 8080),
            access_log=False,
            server_header=False,
            proxy_headers=True,
            forwarded_allow_ips=os.environ.get("MFR_FORWARDED_ALLOW_IPS", "127.0.0.1"),
            log_config=None,
        )
        return 0

    db = os.environ.get("MFR_DB", "relay.db")
    store = Store(db)
    try:
        if args.cmd == "purge":
            from .config import Limits

            lim = Limits()
            print(
                store.purge(int(time.time()), lim.registration_ttl, lim.activity_ttl),
                "removed",
            )
        elif args.cmd == "forget":
            push_id = args.push_id.lower()
            if len(push_id) < 16 or any(c not in "0123456789abcdef" for c in push_id):
                print("a push id is at least 16 hex characters", file=sys.stderr)
                return 2
            print(store.delete_prefix(push_id), "removed")
        elif args.cmd == "stats":
            print("registrations", store.count())
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
