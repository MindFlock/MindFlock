# Running the push relay: steps for the owner

Nothing here has been done. No host, domain, Apple key or account was created or
touched while building T-152. These are the steps, in order, for the owner (or anyone
running their own relay for a self-built app). Commands for a host are examples to
check against that host's current documentation before running.

## 1. What runs

One small Python service (`python -m mindflock_relay serve`, port 8080) and one
SQLite file on a disk that survives restarts. **One instance only**: rate limits live
in its memory. Memory use is tens of megabytes; one shared CPU is plenty. It needs
outbound HTTPS to Apple (`api.push.apple.com`, `api.sandbox.push.apple.com`, port 443)
and inbound HTTPS from the internet.

## 2. The domain

Use a name under a domain MindFlock already controls, for example
`push.mindflock.ai`; nothing needs buying if the owner holds `mindflock.ai`. The
computer (T-153) and the app (T-157) default to this address, and both let a
self-builder change it (CONTRACT.md §4).

1. Create the host (§3) first; it gives an IPv4 and an IPv6 address, or a name.
2. At the DNS provider for `mindflock.ai`, add `A` and `AAAA` records for `push`
   pointing at those addresses (or a `CNAME` to the host's name). TTL 300.
3. Have the host issue a TLS certificate for `push.mindflock.ai` (both options below
   do this automatically). Check: `curl -sS https://push.mindflock.ai/v1/health`
   prints `{"ok":true}`.

## 3. Which host

What the host must offer: an always-on small machine or container, a persistent disk,
a secret store (or a file only root can read), automatic TLS, IPv6, a health check,
and **no request logs of its own, or a way to turn them off**. The paragraph "What the
relay sees" promises that the relay never writes down a caller's internet address;
that is true of the relay's code, and only true of the whole service if the host in
front of it keeps no access logs either.

**Option A (recommended for the fewest moving parts): one small virtual machine with
Caddy in front.** Everything that could log an address is under the owner's control:
Caddy writes no access log unless told to.

1. Create the smallest VM at a provider of your choice, Ubuntu LTS, with an IPv6
   address. Allow inbound 22 (your address only), 80 and 443.
2. Install Docker and Caddy (from their official packages).
3. `/etc/caddy/Caddyfile`:

   ```
   push.mindflock.ai {
       reverse_proxy 127.0.0.1:8080
   }
   ```

   No `log` directive: Caddy then keeps no access log. Caddy sets `X-Forwarded-For`;
   the relay trusts it only from `127.0.0.1` (the default of `MFR_FORWARDED_ALLOW_IPS`).
4. Build and run the relay (§5).
5. Turn on unattended security updates (`unattended-upgrades`).

**Option B: a managed container platform** with volumes and secrets (for example
Fly.io: `fly launch --no-deploy` in `relay/`, `fly volumes create relay_data --size 1`,
`fly certs add push.mindflock.ai`, `fly secrets set …`, `fly deploy`). Less to look
after, but the platform's edge proxy sits in front of the relay: read its privacy terms
for what it keeps about requests, and if it keeps addresses, say so next to the
paragraph. Set `MFR_FORWARDED_ALLOW_IPS` to the platform's proxy range (or `*` if the
container is reachable only through the proxy).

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
| `MFR_FORWARDED_ALLOW_IPS` | which proxy may set the caller's address (default `127.0.0.1`) |
| `MFR_ALLOW_DEVELOPMENT` | `1` (default) accepts development builds (Xcode); `0` once only store builds are used |
| `MFR_KINDS`, `MFR_BACKGROUND_KINDS` | the card kinds (defaults match SPEC §6.1.2 and `clear`); change only with the app's categories |
| `MFR_ACTIVITY_ATTRIBUTES_TYPE` | the Live Activity attributes type name in the app (default `SessionActivityAttributes`) |
| `MFR_FAKE_APPLE` | `1` sends nothing to Apple: local trials only, never in production |

## 5. The Apple key and deployment

1. **Create the key** (needs the Apple Developer account, OD-72): developer.apple.com ›
   Certificates, Identifiers & Profiles › Keys › **+** › name "MindFlock push relay" ›
   tick **Apple Push Notifications service (APNs)** › configure for **Sandbox &
   Production** (or the team-scoped option the page offers) › Continue › Register.
   **Download** the `AuthKey_<KEYID>.p8` file: Apple lets you download it once. Note the
   Key ID. Apple allows at most two such keys per environment (APPLE.md).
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
   docker run -d --name relay --restart unless-stopped -p 127.0.0.1:8080:8080 \
     -v /srv/relay-data:/data \
     -v /etc/mindflock-relay/apns.p8:/run/secrets/apns.p8:ro \
     -e MFR_APNS_KEY_FILE=/run/secrets/apns.p8 -e MFR_APNS_KEY_ID=<KEYID> \
     -e MFR_APNS_TEAM_ID=<TEAMID> -e MFR_APNS_TOPIC=<bundle id> \
     --log-opt max-size=10m --log-opt max-file=14 \
     mindflock-relay
   ```
4. **Check**: `curl https://push.mindflock.ai/v1/health` → `{"ok":true}`. Then, with
   a TestFlight build on the owner's iPhone paired to a computer with T-153: a card
   opens on the computer, the phone shows it; `docker logs relay` shows one line
   `event=send kind=k-… status=202 apple=200 ms=…` and nothing else about it.

## 6. Monitoring

- **Uptime**: an external check of `https://push.mindflock.ai/v1/health` every minute;
  alert after 3 failures.
- **Log alerts** (the relay writes one line per request:
  `event=<route> kind=<kind> status=<code> apple=<Apple's status> ms=<n>`):
  - any `apple=403`: the Apple key is wrong, revoked or expired. Act at once (§9).
  - `apple=network` or `status=502` on more than 5 % of sends in 10 minutes: Apple or
    the host's network; check Apple's System Status page.
  - any `status=503` (`full`): the registration cap was reached; look for abuse before
    raising `max_registrations`.
  - any `status=500`: a bug; the line names only the exception type.
  - a jump in `status=429`: someone is hammering one address or one phone.
- **Disk**: the database is small (well under 1 GB for 500 000 phones); alert at 80 %.
- Log retention: 14 days (the `docker run` above keeps 14 files of 10 MB). The lines
  hold no address, push address, token or card text; they do hold card kinds and times.
- Patching: rebuild the image monthly (`docker build --pull`) for Python and library
  security fixes; refresh `relay/uv.lock` with `uv lock --upgrade` when doing so.

## 7. How long data is kept

| What | Kept | Where it goes |
|---|---|---|
| A registration (push addresses, test-build flag, check value, times) | until 30 days with no register and no send | deleted by the hourly clean-up (`purge`) |
| A Live Activity's push address | until it ends, or 24 h after its last update | deleted |
| A push address Apple calls dead | until Apple says so on the next send | deleted at once |
| A caller's internet address | never stored; a scrambled form in memory until an hour after its last call | dropped from memory |
| Log lines (kind, time, status) | 14 days | rotated away |
| Backups | **none**: phones register again at every launch, and a backup would keep deleted phones' data | — |

SQLite runs with `secure_delete`, so deleted rows are overwritten in the file.

## 8. Deleting one phone's data

- **From the phone** (the normal way): removing a computer in the app, signing out, or
  the computer's relay switch going off makes the phone call `/v1/unregister`; the
  rows go at once.
- **From the computer**: signing a phone out sends `/v1/unregister` (switch on).
- **By the operator**, when a person asks and cannot use the app: ask for the **push
  id** the app shows in Settings › About (CONTRACT.md §4.7), then
  `docker exec relay python -m mindflock_relay forget --push-id <id>`. It prints how
  many pairings were removed. Each paired computer has its own push id.
- **Everything**: stop the relay and delete `/srv/relay-data/relay.db*`. Phones register
  again on their next launch.

The operator cannot look a person up by name or email: the relay has neither.

## 9. Rotating the key, and if it leaks

**Rotation** (yearly, and whenever someone with access to it leaves):

1. Create a second APNs key (§5.1); Apple allows two per environment.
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
