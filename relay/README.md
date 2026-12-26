# MindFlock push relay

Apple delivers a notification to an iPhone app only from a server that holds the app
maker's key, and a person's own computer cannot hold it. This small service sits
between every person's computer and Apple: the computer seals each notification for
the phone, the relay forwards the sealed note, the phone opens it. The relay cannot
read it (SPEC §11.1, OD-69).

**Not deployed.** No host, domain, Apple key or registration exists yet;
[OPERATIONS.md](OPERATIONS.md) lists the owner's steps.

| File | What it is |
|---|---|
| [WHAT-THE-RELAY-SEES.md](WHAT-THE-RELAY-SEES.md) | the paragraph used word for word in the app and docs, and the test behind each sentence |
| [CONTRACT.md](CONTRACT.md) | what the computer (T-153), the pairing (T-151) and the app (T-157, T-158) must do: keys, sealing, calls, the off switch |
| [DECISIONS.md](DECISIONS.md) | every security decision: what, why, what was turned down |
| [APPLE.md](APPLE.md) | each detail of Apple's push service the relay relies on, with the page it comes from |
| [OPERATIONS.md](OPERATIONS.md) | hosting, the domain, the Apple key, monitoring, rotation, leaks, retention, deleting a phone's data |
| `mindflock_relay/app.py` | the HTTP API (Starlette) |
| `mindflock_relay/e2e.py` | key agreement and sealing: the reference for both the computer and the phone |
| `mindflock_relay/client.py` | reference clients for the computer (with the off switch) and the phone |
| `mindflock_relay/apns.py` | Apple behind an interface: the real HTTP/2 client and a fake |
| `mindflock_relay/store.py` | the SQLite store: exactly what the paragraph lists |
| `mindflock_relay/ratelimit.py` | rate limits in memory |
| `mindflock_relay/logfiles.py` | the relay's daily log files, deleted after 14 days |
| `mindflock_relay/disclosure.py` | the paragraph's source text |
| `contract/vectors.toml` | fixed inputs and outputs of the crypto, for another implementation to check against |

## The API in one screen

All calls but health: `POST`, JSON, `Authorization: Bearer <sender token>` (64 hex,
derived at pairing; the relay keeps only its SHA-256). Details: CONTRACT.md §4.

| Route | Caller | Body |
|---|---|---|
| `GET /v1/health` | monitoring | — |
| `POST /v1/register` | phone | `env`, `device_token`, optional `la_start_token` |
| `POST /v1/unregister` | phone or computer | `{}` |
| `POST /v1/activity/token` | phone | `activity_id`, `token` |
| `POST /v1/send` | computer | `kind` (fixed list), `c` (sealed note) |
| `POST /v1/activity/send` | computer | `event` (`start` with `c` + `a`; `update`/`end` with `c` + `activity_id`) |

Contract version 3 (CONTRACT.md "Versions").

## Run it locally (no Apple)

```bash
cd relay
uv sync
MFR_FAKE_APPLE=1 MFR_DB=/tmp/relay-trial.db MFR_LOG_DIR=- uv run python -m mindflock_relay serve --port 8080
curl -s localhost:8080/v1/health
```

`MFR_FAKE_APPLE=1` sends nothing anywhere; `MFR_LOG_DIR=-` logs to the terminal
instead of daily files (a startup warning says nothing deletes those lines). With real Apple settings it needs the
owner's key (OPERATIONS.md); never put a real key in the repository.

## Tests

The tests live in the app's test tree and run in the app's own environment (every
dependency but `h2` is already there, and the tests never use HTTP/2):

```bash
env -u CS_WEB_MODE MINDFLOCK_AUTH=0 uv run pytest -n 2 -q tests/unit/relay
```

They use a fake Apple, or the real Apple client over an httpx mock transport, and keys
made for each run. CI runs them with the rest of `tests/`.

## Dependencies

Its own small project (`pyproject.toml`, `uv.lock` here): Starlette, uvicorn,
`cryptography`, httpx with HTTP/2. The `mindflock` app's install does not include the
relay and does not grow.
