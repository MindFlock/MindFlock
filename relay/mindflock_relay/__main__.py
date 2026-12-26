"""Run the relay, or one operator command (OPERATIONS.md).

    python -m mindflock_relay serve [--host 127.0.0.1] [--port 8080]
    python -m mindflock_relay purge                 # retention, now, then VACUUM
    python -m mindflock_relay forget --push-id HEX  # delete one pairing, then VACUUM
    python -m mindflock_relay vacuum                # compact the file now
    python -m mindflock_relay stats                 # counts only

Settings come from the environment (config.py). ``serve`` speaks plain HTTP
for a TLS proxy on the same machine, so it listens on 127.0.0.1 unless told
otherwise (``MFR_HOST``), and turns uvicorn's access log off: it would write
every caller's address and path.
"""

from __future__ import annotations

import argparse
import logging
import os
import sys
import time

QUIET_LOGGERS = ("httpx", "httpcore", "hpack", "h2", "uvicorn.access")
LOG_FORMAT = "%(asctime)s %(levelname)s %(name)s %(message)s"


def setup_logging(cfg=None) -> None:
    """Our one line per request at INFO; everything else at WARNING.

    httpx logs each request's URL at INFO, and an Apple URL holds the push
    address, so it is held to WARNING here (test_disclosure checks it). With a
    config whose ``log_dir`` is not ``-``, lines go to daily files that the
    relay deletes after ``Limits.log_days`` days (logfiles.py), not to stderr.
    """
    handlers = None
    if cfg is not None and cfg.log_dir not in ("", "-"):
        from .logfiles import DailyFiles

        handler = DailyFiles(cfg.log_dir, cfg.limits.log_days)
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        handlers = [handler]
    logging.basicConfig(level=logging.WARNING, format=LOG_FORMAT, handlers=handlers)
    logging.getLogger("mindflock_relay").setLevel(logging.INFO)
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
    logging.getLogger("uvicorn.access").disabled = True


def startup_warnings(cfg) -> list:
    """Settings that work but should not be used in production."""
    out = []
    if cfg.fake_apple:
        out.append("MFR_FAKE_APPLE=1: nothing is sent to Apple (local trials only)")
    elif cfg.key_source == "env":
        out.append(
            "the Apple key came from MFR_APNS_KEY, which docker inspect and "
            "/proc show; mount it as a file and use MFR_APNS_KEY_FILE"
        )
    if cfg.allow_development:
        out.append(
            "MFR_ALLOW_DEVELOPMENT=1: development builds accepted; turn it off "
            "once only store builds are used"
        )
    if cfg.log_dir == "-":
        out.append("MFR_LOG_DIR=-: logging to stderr, which nothing here deletes")
    return out


def build(cfg):
    from .apns import FakeApns, HttpApns
    from .app import create_app

    for warning in startup_warnings(cfg):
        logging.getLogger("mindflock_relay").warning(warning)
    if cfg.fake_apple:
        apple = FakeApns()
    else:
        apple = HttpApns.production(cfg.apns_key_pem, cfg.key_id, cfg.team_id)
    return create_app(cfg, apple)


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="mindflock_relay")
    sub = p.add_subparsers(dest="cmd")
    s = sub.add_parser("serve")
    s.add_argument("--host", default=os.environ.get("MFR_HOST", "127.0.0.1"))
    s.add_argument("--port", type=int, default=int(os.environ.get("MFR_PORT", "8080")))
    sub.add_parser("purge")
    f = sub.add_parser("forget")
    f.add_argument(
        "--push-id", required=True, help="the push id the phone shows (16+ hex)"
    )
    sub.add_parser("vacuum")
    sub.add_parser("stats")
    return p


def serve_options(cfg, args) -> dict:
    """uvicorn's settings for ``serve`` (a test holds them)."""
    return dict(
        host=getattr(args, "host", "127.0.0.1"),
        port=getattr(args, "port", 8080),
        access_log=False,
        server_header=False,
        proxy_headers=True,
        forwarded_allow_ips=cfg.forwarded_allow_ips,
        limit_concurrency=cfg.limits.max_concurrency,
        log_config=None,
    )


def main(argv=None) -> int:
    # Everything the relay creates (the database, its journal, the log files)
    # is for its own user only, whatever umask the host or image starts with.
    os.umask(0o077)
    import sqlite3

    from .config import from_env
    from .store import CLI_BUSY_TIMEOUT, Store

    args = parser().parse_args(argv)

    if args.cmd in (None, "serve"):
        import uvicorn

        cfg = from_env()
        setup_logging(cfg)
        uvicorn.run(build(cfg), **serve_options(cfg, args))
        return 0

    db = os.environ.get("MFR_DB", "relay.db")
    store = Store(db, busy_timeout=CLI_BUSY_TIMEOUT)
    try:
        if args.cmd == "purge":
            from .config import Limits

            lim = Limits()
            print(
                store.purge(
                    int(time.time()),
                    lim.registration_ttl,
                    lim.activity_ttl,
                    lim.unproven_ttl,
                    batch=lim.purge_batch,  # holds the write lock one batch at a time
                ),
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
        elif args.cmd == "vacuum":
            store.dirty = True
        if store.dirty:
            # Rebuild the file so nothing removed stays in its unused space
            # (DECISIONS.md D37). It needs the relay idle for a moment; a
            # running relay also VACUUMs at its next tick only for what it
            # removed itself, so a failure here must be retried here.
            try:
                store.vacuum()
            except sqlite3.OperationalError:
                print(
                    "the database could not be compacted while something else "
                    "held it: run `python -m mindflock_relay vacuum`",
                    file=sys.stderr,
                )
                return 1
    finally:
        store.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
