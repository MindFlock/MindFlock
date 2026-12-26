# Running the push relay: steps for the owner

Nothing here has been done. No host, domain, Apple key or account was created or
touched while building T-152. These are the steps, in order, for the owner (or anyone
running their own relay for a self-built app). Commands for a host are examples to
check against that host's current documentation before running.

## 1. What runs

One small Python service (`python -m mindflock_relay serve`, plain HTTP on
127.0.0.1:8080 behind a TLS proxy) and one SQLite file on a disk that survives
restarts, with its log files beside it. **One instance only**: rate limits live
in its memory. Memory use is tens of megabytes; one shared CPU is plenty. It needs
outbound HTTPS to Apple (`api.push.apple.com`, `api.sandbox.push.apple.com`, port 443)
and inbound HTTPS from the internet, to the proxy only.

**The relay's own port must never be reachable from anything but the proxy**, whichever
option below you use: bind it to loopback (Option A) or to a network only the proxy is
on (Option B), and firewall it. Its limits on slow bodies and on requests in progress
assume the proxy buffers every body, and its server counts every open connection, even
one that never sends a request and has no timeout before its first, toward its limit of
256: anyone who can reach the port directly can make it answer 503 to everyone
(DECISIONS.md D32).

## 2. The domain

Use a name under a domain MindFlock already controls, for example
`push.mindflock.ai`; nothing needs buying if the owner holds `mindflock.ai`. No name
is set up yet. The computer (T-153) and the app (T-157), neither built yet, are to
default to this address and let a self-builder change it (CONTRACT.md §4).

1. Create the host (§3) first; it gives an IPv4 and an IPv6 address, or a name.
2. At the DNS provider for `mindflock.ai`, add `A` and `AAAA` records for `push`
   pointing at those addresses (or a `CNAME` to the host's name). TTL 300.
3. Have the host issue a TLS certificate for `push.mindflock.ai` (both options below
   do this automatically). Check: `curl -sS https://push.mindflock.ai/v1/health`
   prints `{"ok":true}`.

## 3. Which host

What the host must offer: an always-on small machine or container, a persistent disk,
a secret store (or a file only root can read), automatic TLS, IPv6, a health check,
a clock kept right by time sync (retention counts wall-clock time, DECISIONS.md D38;
on Ubuntu `timedatectl` shows `System clock synchronized: yes`), and **no request
logs of its own, or a way to turn them off**. The paragraph "What the
relay sees" promises that the relay never writes down a caller's internet address;
that is true of the relay's code, and only true of the whole service if the host in
front of it writes no logs with addresses either: no access logs and no error logs
(for Caddy, §3 step 3).

**Option A (recommended for the fewest moving parts): one small virtual machine with
Caddy in front.** Everything that could log an address is under the owner's control:
the Caddyfile below turns Caddy's own log off (step 3).

1. Create the smallest VM at a provider of your choice, Ubuntu LTS, with an IPv6
   address. Allow inbound 22 (your address only), 80 and 443, and nothing else: never
   8080.
2. Install Docker and Caddy (from their official packages).
3. `/etc/caddy/Caddyfile`:

   ```
   {
       log default {
           output discard
       }
       servers {
           timeouts {
               read_header 10s
               read_body   10s
           }
       }
   }

   push.mindflock.ai {
       request_body {
           max_size 8KB
       }
       reverse_proxy 127.0.0.1:8080 {
           request_buffers 8KiB
       }
   }
   ```

   **The proxy must buffer request bodies.** `request_buffers` makes Caddy read the
   body (every relay body is at most 4096 bytes) before it opens the request to the
   relay, so a caller that sends its body slowly holds one of Caddy's connections,
   not one of the relay's 256 request slots. The relay gives a body only 2 seconds
   and lets one internet address hold at most 8 requests at once (DECISIONS.md D32);
   both assume the body arrives at once from the proxy. `request_body` refuses larger
   bodies at the edge, and the two timeouts drop a caller that sends its headers or
   body slowly. Caddy's global options page (read 2026-12-24) lists `read_body`,
   `read_body_idle`, `read_header`, `write`, `write_idle`, `write_max_chunk` and
   `idle`; as that page was read, `read_body` has no default limit for the whole body,
   `read_body_idle` (a body that stalls) defaults to a minute and `read_header` to a
   minute. Those defaults were not confirmed against an installed Caddy: set the two
   timeouts above rather than relying on them. These are Caddy's documented options
   (`reverse_proxy` › Streaming, `request_body`, global `servers` › `timeouts`);
   check them against the docs of the Caddy version installed. Any other proxy must
   do the same: buffer the whole request body before forwarding it.

   **Caddy's log is off.** With no `log` directive Caddy writes no access log, but
   it still has its `default` log, which writes to stderr, and the official service
   file sends Caddy's output to the system journal (`journalctl -u caddy`). Caddy's
   documentation (read 2026-12-24) says access entries carry the caller's address
   (`remote_ip`, `client_ip`) and that 5xx answers are logged at `ERROR`; it does not
   say whether a failed request (the relay down, a 502) is logged when access logs
   are off, or with which fields, so assume it can be, with the caller's address.
   `log default { output discard }` sends every Caddy message nowhere ("By default,
   all messages go to all configured logs", and `discard` is "No output"), which is
   what keeps the paragraph's "it never writes it down" true of this deployment. Not
   confirmed by the documentation: that nothing Caddy prints goes around its logging
   (a crash, say); check it once (§5, step 4). What this costs: Caddy's certificate
   errors are not written anywhere either, so monitoring checks the certificate from
   outside (§6). To look into a Caddy fault, set `output stderr` for as long as it
   takes: while it is on, the journal can keep callers' addresses, under the
   journal's own retention, so delete those entries afterwards or say so next to the
   paragraph. Caddy sets `X-Forwarded-For`;
   the relay trusts it only from `127.0.0.1` (the default of `MFR_FORWARDED_ALLOW_IPS`).
   That is why §5.3 runs the container with `--network host`: with Docker's usual
   `-p 127.0.0.1:8080:8080`, Caddy's connection reaches the container from the
   bridge's gateway (typically `172.17.0.1`), not from `127.0.0.1`, so the relay
   would ignore `X-Forwarded-For` and every caller in the world would share one
   rate limit. The relay logs `proxy: … not trusted …` once if that happens. (If
   you must use the bridge, set `MFR_FORWARDED_ALLOW_IPS` to the gateway's address,
   from `docker network inspect bridge`, and publish the port on 127.0.0.1 only:
   `-p 127.0.0.1:8080:8080`, never `-p 8080:8080`, which publishes the port on
   every address and can bypass a host firewall such as ufw.)
4. Build and run the relay (§5).
5. Turn on unattended security updates (`unattended-upgrades`).

**Option B: a managed container platform** with volumes and secrets (for example
Fly.io: `fly launch --no-deploy` in `relay/`, `fly volumes create relay_data --size 1`,
`fly certs add push.mindflock.ai`, `fly secrets set …`, `fly deploy`). Less to look
after, but the platform's edge proxy sits in front of the relay: read its privacy terms
for what it keeps about requests, and if it keeps addresses, say so next to the
paragraph. Set `MFR_HOST=0.0.0.0` (the platform's proxy reaches the container from
outside it) and `MFR_FORWARDED_ALLOW_IPS` to the address range the platform's own
documentation gives for its proxy. With `MFR_HOST=0.0.0.0` the relay listens on every
address the container has, so the platform must let nothing but its own proxy reach
that port: no public port or address straight to the container, and no other service
or machine on the platform's private network (check the platform's documentation for
both). The relay refuses `*`: with it uvicorn takes the leftmost `X-Forwarded-For`
entry, which a proxy that appends leaves to the caller, so anyone could pick a new
address for each request and pass every per-address limit; a caller whose own address
is inside a trusted range can do the same, since uvicorn skips trusted entries from
the right. So it also refuses a list whose entries together cover more than one /8 of
public IPv4 or one /24 of public IPv6 (`0.0.0.0/1,128.0.0.0/1` is every address), any
NAT64, 6to4 or Teredo range (they hold every IPv4 address), and any entry that is not
an IP address or network (DECISIONS.md D26). The platform's proxy must buffer request
bodies too (Option A, step 3); if it does not, publishes no proxy range, or cannot keep
everything else away from the container's port, use Option A.
Mount the Apple key as a file if the platform can (`MFR_APNS_KEY_FILE`); a key in
`MFR_APNS_KEY` works but logs a startup warning, since environment variables show in
the platform's inspect commands and in `/proc`.

Either way: no database backups (§7), and only the owner has shell access.

## 4. Settings

All from the environment. The relay refuses to start if an Apple setting is missing.

| Variable | Meaning |
|---|---|
| `MFR_APNS_TOPIC` | the app's bundle id (Apple's topic), e.g. the id chosen in the Apple identifiers ticket |
| `MFR_APNS_TEAM_ID` | the 10-character Team ID (Apple Developer › Membership) |
| `MFR_APNS_KEY_ID` | the 10-character id of the APNs key |
| `MFR_APNS_KEY_FILE` | path to the `.p8` key, mounted from the secret store (preferred), **or** |
| `MFR_APNS_KEY` | the `.p8` file's text itself, from the secret store |
| `MFR_DB` | the SQLite file, on the persistent disk, e.g. `/data/relay.db` |
| `MFR_FORWARDED_ALLOW_IPS` | which proxy may set the caller's address (default `127.0.0.1`), as IP addresses and networks separated by commas; refused: `*`, anything that is not an address or network, NAT64, 6to4 and Teredo ranges, and lists covering more than a /8 of public IPv4 or a /24 of public IPv6 in all |
| `MFR_HOST`, `MFR_PORT` | where `serve` listens (default `127.0.0.1`, `8080`); only the proxy may be able to reach it (§1) |
| `MFR_LOG_DIR` | the relay's log files, one per UTC day, deleted after 14 days (default: `logs` beside `MFR_DB`, e.g. `/data/logs`); `-` writes to stderr instead and nothing deletes it: local trials only |
| `MFR_ALLOW_DEVELOPMENT` | `0` (default) refuses development builds (Xcode); `1` accepts them while you test with Xcode builds, with a startup warning. With it on, someone who knows a phone's push address can register it as development; the relay then deletes only that person's registration (DECISIONS.md D17) |
| `MFR_KINDS`, `MFR_BACKGROUND_KINDS` | the card kinds (defaults match SPEC §6.1.2 and `clear`); change only with the app's categories |
| `MFR_ACTIVITY_ATTRIBUTES_TYPE` | the Live Activity attributes type name in the app (default `SessionActivityAttributes`) |
| `MFR_FAKE_APPLE` | `1` sends nothing to Apple: local trials only, never in production |

## 5. The Apple key and deployment

1. **Create the key** (needs the Apple Developer account, OD-72): developer.apple.com ›
   Certificates, Identifiers & Profiles › Keys › **+** › name "MindFlock push relay" ›
   tick **Apple Push Notifications service (APNs)** › configure for **Sandbox &
   Production** (or the team-scoped option the page offers) › Continue › Register.
   **Download** the `AuthKey_<KEYID>.p8` file: Apple lets you download it once. Note the
   Key ID. Choose a **team-scoped** key: Apple allows at most two team-scoped keys per
   environment. Apple's pages disagree on whether a new key can cover both Sandbox and
   Production (APPLE.md, "Keys per environment"); the relay needs Production for store
   and TestFlight builds, and Sandbox only while `MFR_ALLOW_DEVELOPMENT=1`.
2. **Put it in the secret store, nowhere else.**
   - Option A: `sudo install -m 0400 -o root AuthKey_<KEYID>.p8 /etc/mindflock-relay/apns.p8`
     and mount it read-only into the container (`-v /etc/mindflock-relay/apns.p8:/run/secrets/apns.p8:ro`,
     `MFR_APNS_KEY_FILE=/run/secrets/apns.p8`). The container runs as a non-root user,
     so give that user read access only (`chown 10001` on the file, mode 0400).
   - Option B: `fly secrets set MFR_APNS_KEY="$(cat AuthKey_<KEYID>.p8)" MFR_APNS_KEY_ID=<KEYID> MFR_APNS_TEAM_ID=<TEAMID> MFR_APNS_TOPIC=<bundle id>`.
   - Then keep one copy in the owner's password manager and delete every other copy
     (Downloads, the VM's home). Never put the key in the repository, an issue, a chat
     or a session's terminal.
3. **Build and run** (Option A):

   ```
   cd relay
   docker build -t mindflock-relay .
   sudo mkdir -p /srv/relay-data && sudo chown 10001 /srv/relay-data
   docker run -d --name relay --restart unless-stopped --network host \
     -e MFR_HOST=127.0.0.1 \
     -v /srv/relay-data:/data \
     -v /etc/mindflock-relay/apns.p8:/run/secrets/apns.p8:ro \
     -e MFR_APNS_KEY_FILE=/run/secrets/apns.p8 -e MFR_APNS_KEY_ID=<KEYID> \
     -e MFR_APNS_TEAM_ID=<TEAMID> -e MFR_APNS_TOPIC=<bundle id> \
     --log-opt max-size=1m --log-opt max-file=2 \
     mindflock-relay
   ```

   `--network host` with `MFR_HOST=127.0.0.1`: the relay listens on the VM's own
   loopback only, so Caddy's requests arrive from `127.0.0.1`, the one proxy the relay
   trusts (§3), and port 8080 is not reachable from outside even without the firewall.
   The relay writes its own log to `/srv/relay-data/logs/relay-<UTC date>.log` and
   deletes files older than 14 days; Docker's log holds only what Python prints to
   stderr (a startup error), so it is kept small.
4. **Check**: `curl https://push.mindflock.ai/v1/health` → `{"ok":true}`. Then, with
   a TestFlight build on the owner's iPhone paired to a computer with T-153: a card
   opens on the computer, the phone shows it;
   `tail /srv/relay-data/logs/relay-$(date -u +%F).log` shows one line
   `event=send kind=k-… status=202 apple=200 ms=…` and nothing else about it, and no
   `proxy:` warning (§3). Then check that Caddy writes nothing down even on an
   error: `docker stop relay`, `curl -sS -X POST https://push.mindflock.ai/v1/send`
   from another machine (Caddy answers 502), `docker start relay`, and
   `journalctl -u caddy --since "-10 min"` must show no line holding that machine's
   address (only systemd's own lines, if any).

## 6. Monitoring

- **Uptime**: an external check of `https://push.mindflock.ai/v1/health` every minute;
  alert after 3 failures.
- **Certificate**: Caddy's own log is off (§3), so a failed renewal shows nowhere on
  the host. Use the uptime service's certificate-expiry alert (most have one) at 14
  days left; Caddy renews well before that.
- **Log alerts** (the relay writes one line per request:
  `event=<route> kind=<kind> status=<code> apple=<Apple's status> ms=<n>`):
  - any `apple=403`: the Apple key is wrong, revoked or expired for that environment
    (production or the sandbox). Act at once (§9). For the next 60 seconds the relay
    sends nothing to that environment and logs `apple=held` for pushes to it; the
    other environment is not held.
  - a `proxy:` line: the proxy in front is not trusted and every caller shares one
    rate limit (§3). Fix `MFR_FORWARDED_ALLOW_IPS` or the network setup.
  - an `event=maintain error=…` line: the hourly clean-up failed once (it keeps
    running); if it repeats, retention is not happening, find out why.
  - `apple=network` or `status=502` on more than 5 % of sends in 10 minutes: Apple or
    the host's network; check Apple's System Status page.
  - `event=register … status=503` while other calls are answered normally: the
    registration cap was reached (`full`); look for abuse before raising
    `max_registrations`.
  - `status=503` on calls of every kind: another process holds the database (an
    `sqlite3` shell, a backup tool, a long operator command), and the relay answers
    `503 busy` after waiting 0.2 s (DECISIONS.md D48). Close whatever has
    `relay.db` open. A push Apple already accepted is still answered `202`.
  - an `event=vacuum error=…` line: a VACUUM could not run (most often another
    process held the database); it is tried at the next tick, and deleted rows stay
    in the file's unused space until one finishes (§7). If it repeats, find what
    holds the file.
  - any `status=500`: a bug; the line names only the exception type.
  - `status=499`: a caller hung up before its body arrived; nothing was answered.
    Normal now and then (a phone losing signal); many of them, like many `408`, point
    at a proxy that is not buffering bodies.
  - a jump in `status=429`: someone is hammering one address or one phone (one
    internet address may have 8 requests in progress at once, and one phone's push
    address takes a burst of 60 sends, then 1 every 2 seconds, plus a reserve of 10,
    then 1 a minute, for each pairing that holds it); many
    `event=register … status=429` lines from everywhere mean someone is using up the
    shared budget for new registrations (DECISIONS.md D13; each address may start 10
    a day, so it takes thousands of addresses): new pairings, phones whose
    registration was deleted and that register again, and phones whose push address
    Apple changed (they stay on the old one) wait; phones registered on an unchanged
    address are fine.
  - many `status=408`: bodies take more than 2 seconds to reach the relay, so the
    proxy is not buffering them (§3, step 3).
- **The hourly clean-up** runs in a worker thread in batches of 500 rows; a call that
  needs the database waits for at most one batch (20–110 ms on the build laptop, longer
  only while the disk is slow to `fsync`, which a call's own write waits for anyway;
  DECISIONS.md D33) instead of failing. **The VACUUM** that follows it, and that runs
  at a minute's tick after any deletion, holds calls the same way for its own time:
  17–20 ms at 5 000 registrations, 0.15–0.18 s at 50 000, 1.9–3.8 s at 500 000, the
  most allowed (DECISIONS.md D44). So no call waits longer than one batch or one
  VACUUM. VACUUMs start at least `max(60 s, 20 × the last one's time)` apart (at
  most an hour), so they hold calls at most a twentieth of the time, whoever causes
  the deletions. The first tick after every start VACUUMs, and a normal stop
  (`docker stop`) runs one that is owed when the last one took 5 s or less.
- **Disk**: the database is small (well under 1 GB for 500 000 phones); alert at 80 %.
- Log retention: 14 days, enforced by the relay (one file per UTC day under
  `MFR_LOG_DIR`, older files deleted when a day's first line is written and by the
  hourly clean-up). The lines hold no address, push address, token or card text; they
  do hold card kinds and times.
- Patching: rebuild the image monthly (`docker build --pull`) for Python and library
  security fixes; refresh `relay/uv.lock` with `uv lock --upgrade` when doing so.

## 7. How long data is kept

| What | Kept | Where it goes |
|---|---|---|
| A registration (push addresses, test-build flag, check value, times) | until 30 days with no register and no notification; one that Apple never accepted a notification for, a day after its push address was registered | deleted by the hourly clean-up (`purge`) |
| A Live Activity's push address | until it ends, or 24 h after its last update | deleted |
| A push address Apple calls dead | until Apple says so on the next send | deleted at once (410: every registration with it in that environment; 400: the registration that sent) |
| What a deletion leaves in the database file's unused space | until the next VACUUM finishes: at most the spacing (`max(60 s, 20 ×` the last VACUUM's time`)`, at most an hour) plus one VACUUM's time after the deletion, while nothing else holds the file: about a minute at a realistic size, up to 76 s at the most allowed registrations | the relay's maintenance tick VACUUMs whenever anything was deleted, and at every start (DECISIONS.md D44); `purge` and `forget` VACUUM before they return |
| A caller's internet address | never stored; a scrambled form of its network in memory until an hour after its last call, or a day after a phone last started a new registration from it (swept every minute) | dropped from memory |
| Log lines (route, kind, status, time) | 14 days | the relay deletes the day files |
| Backups | **none**: phones register again at every launch, and a backup would keep deleted phones' data | — |

SQLite runs with `secure_delete` and its rollback journal, not WAL, and the relay
VACUUMs the file about a minute after any deletion (see the table), since `secure_delete` alone can
leave an old copy of a row in a page's unused space (DECISIONS.md D37, D44); no other
file keeps a deleted row. The files are readable by the relay's user only (mode
0600).

**Nothing needs backing up.** A lost database costs each phone one register at its
next launch (and its computer one proving `clear`), nothing more. So take no backups
or disk snapshots of `/srv/relay-data`: a copy keeps what was deleted after it. Do
not open `relay.db` with another tool while the relay runs: an `sqlite3` shell or a
backup tool can hold SQLite's lock, and every call that needs the database is then
answered `503 busy` (§6). To look at it, use `python -m mindflock_relay stats`, which
holds the lock only for a moment. If you must copy the file (moving hosts), stop the
relay first and delete the copy once it is in place.

## 8. Deleting one phone's data

- **From the phone** (the normal way): removing a computer in the app, signing out, or
  the computer's relay switch going off makes the phone call `/v1/unregister`; the
  rows go at once.
- **From the computer**: signing a phone out sends `/v1/unregister` (switch on).
- **By the operator**, when a person asks and cannot use the app: ask for the **push
  id** the app shows in Settings › About (CONTRACT.md §4.7), then
  `docker exec relay python -m mindflock_relay forget --push-id <id>`. It prints how
  many pairings were removed, then VACUUMs the file so nothing of them stays in its
  unused space (DECISIONS.md D44); calls to the relay wait, or get `503 busy`, for
  the VACUUM's time. Each paired computer has its own push id. If it says the
  database could not be compacted, run
  `docker exec relay python -m mindflock_relay vacuum` until it succeeds.
- **Everything**: stop the relay and delete `/srv/relay-data/relay.db*`. Phones register
  again on their next launch.

The operator cannot look a person up by name or email: the relay has neither.

## 9. Rotating the key, and if it leaks

**Rotation** (yearly, and whenever someone with access to it leaves):

1. Create a second APNs key (§5.1); Apple allows two team-scoped keys per environment.
2. Put it in the secret store under the same variable names; restart the relay.
3. Check one push reaches the owner's phone and the logs show `apple=200`.
4. Revoke the old key in the developer portal; delete its copy from the password manager.

**If the key leaks** (it was committed, pasted, or the host was broken into):

1. **Revoke it at once** in the developer portal (Keys › the key › Revoke). Pushes stop
   for every phone until step 3; that is the price of stopping the misuse.
2. Create a new key (§5.1).
3. Put it in the secret store and restart the relay; check §5.4.
4. Find how it leaked. If the database may have leaked too (host broken into), treat
   push addresses as known: someone with a valid key could have sent the fixed alert
   ("MindFlock · A session needs you") to those phones. They could not have shown any
   readable text or triggered an action, because the notes are sealed with keys only
   the phones and computers have (DECISIONS.md D6). Say so plainly to users, and meet
   any legal duty to report a breach where they live.
5. If the repository held the key: removing the commit is not enough (copies exist);
   the revocation in step 1 is what makes it useless.

A leaked key alone cannot reach any phone without its push address, and push
addresses are only in the relay's database.

## 10. Running your own relay (a self-built app)

The relay is published so a person who builds the app themselves can run their own:
the same steps with their own Apple Developer account, their own bundle id as
`MFR_APNS_TOPIC`, their own key, and their own domain. Then set that relay's address in
the app and in the computer's settings (CONTRACT.md §4). Pushes from MindFlock's relay
cannot reach a self-built app (Apple ties keys to a team), and the other way round.

## 11. The App Store privacy label

From the spike (`notes/iphone-spikes.md` item 10): the push address the relay keeps
counts as collected. Label it **Device ID · App functionality · not linked to the user ·
no tracking**. Mapping the push address to "Device ID" is an inference, not Apple's
wording.
