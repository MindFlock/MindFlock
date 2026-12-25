# The push relay's client contract

**Contract version 3.** What the computer (T-153), the pairing (T-151) and the
iPhone app (T-155, T-157, T-158) must do so that the relay can carry pushes it
cannot read. The words **must**, **must not** and **should** are used in their
plain sense.

The reference code is in `mindflock_relay/`: `e2e.py` (keys, sealing, the phone's
checks) and `client.py` (the computer's and the phone's calls, and the off
switch). The tests in `tests/unit/relay/` drive both. `contract/vectors.toml`
holds fixed inputs and outputs for checking another implementation (Swift,
CryptoKit) byte for byte.

**Not built here:** the computer's off switch and its sending code (T-153), the
pairing fields (T-151), and everything on the phone (T-155, T-157, T-158). This
document is what they must follow; the relay's side is built and tested.

## Versions

The version is the `v` inside every sealed message. The `v2` in the AAD and
proof labels (`mindflock-push/v2|…`) names their layout, which last changed in
version 2; the HKDF salt `mindflock-push/v1` and the blob's version byte `0x01`
name what last changed in version 1.

- **3** (2026-12-24, before the relay is first deployed; amended the same day,
  before anything was built on it, with `push_contract` and the answers below): the
  QR's push secret is appended to the HKDF info (§2.5), so a pairing that skips the
  key checks of §2.6 fails closed: whoever swapped a key cannot derive the keys the
  other end uses, and the two ends' keys do not match. Messages carry `"v": 3` and the
  phone refuses any other `v` (§3.3, §3.4). The pair request and response carry
  `"push_contract": 3`, and each end refuses push set-up on a missing or other value
  (§2.7): a version 2 end's proofs pass a version 3 end's checks, so without it the
  two would pair and then silently get no notifications. This is still version 3, not
  4: nothing has shipped and no implementation of version 3 exists but the reference
  code, and an end written without the field is refused as version 2, plainly, never
  silently. The relay's answers changed in meaning, not in form: `410 gone` now only
  when the registration was deleted, and `502 apple` when it survives (§4). Nothing
  else changed: the salt, the HKDF labels, every AAD and proof label, the blob layout,
  the padding and every request to the relay are as in version 2.
  `contract/vectors.toml` is regenerated (changed: `aead_key_hex`, `sender_token_hex`,
  `sender_token_sha256_hex`, both blobs, both message JSONs and `contract_version`;
  added: `hkdf_info_aead_hex`, `pair_request_push_json`, `pair_response_push_json`;
  unchanged: the key pairs, the shared secret, the push secret, both proofs, the AADs
  and the nonces). What each ticket must do differently from version 2:
  - **T-151 (pairing)**: hand the push secret to the key derivation on both ends.
    The QR carries it in the URL's fragment or a payload only the app reads, never
    in a URL's path or query (§2.6.1). The computer keeps it until that QR screen
    closes or its code expires, so a second phone or a retry from the same screen
    works; the phone keeps it until it has checked the computer's proof and
    derived, then deletes it. A pairing with no push secret cannot derive push
    keys (§2.6.6 already said it must not set up push). Put `"push_contract": 3` in
    the pair request (phone) and the pair response (computer); each end checks the
    other's before the key proof and, on a missing or other value, sets up no push
    and tells the person in plain words that the phone and the computer use different
    versions and the older one needs an update (§2.7). A proof that does not match
    refuses the whole pairing; only a version mismatch means "pair without push"
    (reference: `e2e.ContractMismatch` against every other `E2EError`).
  - **T-153 (computer)**: derive with the push secret at the end of the info; put
    `"v": 3` in every message. Act on each answer as §4 says: `410` holds that phone's
    pushes, except one a day, until the phone says it registered or one of them is
    delivered (§4.1); when the phone says it registered, end the hold and send one
    `clear` if the register was fresh or the last push was answered `404
    not_registered` or `410` (reference: `ComputerClient.phone_registered`); `502`
    drops only that push; `404 no_activity` stops updating that Live
    Activity (it does not mean the phone is not set up); `429` drops the push and
    sends nothing more to that pairing until `Retry-After` passes; `408`, `503` drop
    the push; `400`, `401`, `413` are bugs, never retried (reference:
    `client.Answer`).
  - **T-157 (phone, and T-155/T-158 where they open notes)**: derive with the push
    secret at the end of the info; refuse a note or Live Activity part whose `v` is
    not 3; check against the regenerated vectors. T-155/T-157's side of pairing does
    T-151's `push_contract` check on the response. After every register answered
    `200`, tell that computer, and again at the next contact if it could not be
    reached (§4.1); call `/v1/unregister` again until it answers `200` (§4.2)
    (reference: `client.PhoneClient`).

  Amended once more the same day, before anything was built on it, from the lead's
  review of the hardening: the words above for T-151, T-153 and T-155/T-157 (the
  phone **must** tell the computer after every `200` register, where before it only
  **should** tell it about a pairing it had not yet seen a notification from; the
  computer's one push a day after a `410`; the push secret never in a URL's path or
  query, and the computer keeping it until the screen closes, where before both
  ends deleted it after the derive; a bad proof refusing the pairing while a version
  mismatch only means no push; the phone calling unregister again until `200`,
  which the register limit no longer refuses). Added to `contract/vectors.toml`: a
  Live Activity attributes blob (`activity_attributes_*`,
  `labels.attributes_nonce`); no existing value changed. Still version 3: nothing
  on the wire to the relay changed, so two readers of version 3 cannot disagree
  there; the word from the phone goes through the computer's own API, which T-153
  defines.
- **2** (2026-12-24, after the second security read): pairing binds both public
  keys to a secret only the QR carries, and both checks are a **must** (§2.6); a
  Live Activity state is sealed for its activity (in the AAD), carries its event and
  a counter, and the phone shows only the newest (§3.2–§3.4); the phone's seen ids
  and Live Activity memory live in the app group (§3.4); `clear` carries
  `card.id` (§3.3). The HKDF salt (`mindflock-push/v1`) and the blob's version byte
  (`0x01`) did not change: they name the key derivation and the blob layout.
- **1**: never shipped.

## 1. Who does what

| Party | Holds | Does |
|---|---|---|
| Phone | its X25519 private key per paired computer; the pairing's lock key and sender token; Apple's push addresses | pairs, registers its push addresses with the relay, opens each sealed note, answers the computer directly |
| Computer | its X25519 private key per paired phone; the same lock key and sender token | seals each note and sends it to the relay; honours the off switch |
| Relay | SHA-256 of each sender token; push addresses; last-used times | checks the caller, the kind and the blob's shape; builds Apple's request; forwards; forgets |
| Apple | the app maker's key on file | delivers to the phone |

The relay is never part of pairing and never sees an answer.

## 2. Key agreement, once per pairing

1. The phone makes a new X25519 key pair for this computer (CryptoKit
   `Curve25519.KeyAgreement.PrivateKey()`), and keeps the private key in the
   Keychain, in an access group the notification service extension and the widget
   extension share, with `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`
   (`notes/iphone-spikes.md`: readable while locked, never leaves the device).
2. The pair request (T-151, `POST /api/mobile/pair`) carries
   `push_public_key`: the raw 32-byte public key as 64 lowercase hex characters, and
   `push_contract`: `3` (§2.7).
3. The computer makes a new X25519 key pair for this phone when the pair request
   arrives, keeps the private key in its own store (mode 0600 under the MindFlock
   home; never in `settings.json`, never in logs), and returns its
   `push_public_key` the same way in the pair response, with `push_contract`: `3`.
4. Both compute `shared = X25519(own private, other public)` and **must refuse an
   all-zero result** (a low-order key).
5. Both derive, with HKDF-SHA256 (RFC 5869), salt `"mindflock-push/v1"` (ASCII),
   and `info = label ‖ computer_public ‖ phone_public ‖ push_secret` (raw bytes,
   that order on both ends; `push_secret` is the QR's 32 bytes, §2.6):
   - `aead_key` = 32 bytes, label `"c2p aead key"`;
   - `sender_token` = 32 bytes, label `"relay sender token"`, written as 64 lowercase hex.

   CryptoKit: `sharedSecret.hkdfDerivedSymmetricKey(using: SHA256.self, salt:
   "mindflock-push/v1".data(using: .ascii)!, sharedInfo: label + cpub + ppub +
   pushSecret, outputByteCount: 32)`.

   The push secret is in the info so that a pairing that skips a check of §2.6
   fails closed: whoever swapped a public key knows the X25519 result for that key
   but not the secret, so cannot derive the keys the other end uses, and the two
   ends' keys differ (`test_pre_deploy.py::test_pd7_a_skipped_key_check_fails_closed`).
6. **Must: both public keys are checked against the QR** (reference:
   `e2e.new_push_secret`, `phone_key_proof`, `computer_key_proof`,
   `check_phone_key`, `check_computer_key`; vectors in `contract/vectors.toml`).
   Without this, a party that can alter the pairing traffic (the shared link's
   tunnel provider, say) can put its own key in the pair request, derive the
   computer's lock key and sender token, register its own device and read every
   note. For T-151 and T-155:
   1. Each QR screen makes a new **push secret**: 32 bytes from a secure random
      source. The QR carries it (`push_secret`, 64 lowercase hex) in the URL's
      fragment (after `#`) or in a payload only the app reads, and **must
      never** put it in a URL's path or query: a browser sends those to the
      server, and the tunnel provider and any proxy on the way can read and log
      them (today's QR is `/m?ticket=…`; the push secret must not join `ticket`
      there). Only the app reads it: a web page the QR opens must not read the
      fragment or send it on, since that page can come through the channel the
      secret guards against. It is never sent over any network, never written to
      `settings.json` or a log. **The computer** keeps it until that QR screen
      closes or its code expires, not only until the first pairing, so a second
      phone or a retried pairing from the same screen works. **The phone**
      deletes it once it has checked the computer's proof and derived the
      pairing's keys (§2.5), or when the pairing fails.
   2. The pair request carries, beside `push_public_key`,
      `push_key_proof` = HMAC-SHA256(key = push secret,
      `"mindflock-push/v2|phone key|"` ‖ phone public key), as 64 lowercase hex.
   3. The computer **must** recompute it and compare in constant time
      (`hmac.compare_digest`, CryptoKit `HMAC.isValidAuthenticationCode`); on a
      mismatch it refuses the whole pairing, not only push, and makes no key
      (reference: `accept_pair_request` raises an `E2EError` that is not a
      `ContractMismatch`).
   4. The pair response carries, beside the computer's `push_public_key`,
      `push_key_proof` = HMAC-SHA256(key = push secret,
      `"mindflock-push/v2|computer key|"` ‖ computer public key ‖ phone public key).
      It covers the phone key the computer received, so the phone also learns that
      its own key arrived unchanged.
   5. The phone **must** check it the same way and, on a mismatch, refuse the
      whole pairing and delete its new key pair (reference:
      `accept_pair_response`, likewise).
   6. Labels are ASCII; keys are the raw 32 bytes. A pairing that does not come
      from scanning the QR (a typed code, a link) has no push secret and **must
      not** set up push; it can pair without notifications.
   What stays open: a person who can both read the QR (over a shoulder, from a
   screenshot) and alter the pairing traffic can still pair in the phone's place;
   so can a second phone paired from the same QR screen, which holds the same
   secret. Two phones paired from one screen still get different keys, because
   their own halves differ.
7. **Must: both ends speak the same contract version.** The pair request and the
   pair response each carry `"push_contract": 3` (a JSON number). Each end checks the
   other's value **before** the key proof (reference: `e2e.check_contract`,
   `accept_pair_request`, `accept_pair_response`; vectors `pair_request_push_json`,
   `pair_response_push_json`). A missing field is version 2. On a missing or different
   value the end sets up no push, makes or keeps no push key, and tells the person in
   plain words: the phone and the computer use different versions of MindFlock's
   notification code, and updating the older one, then pairing again, brings
   notifications. The rest of the pairing may go ahead without notifications. Why:
   the proof labels did not change from version 2, so a version 2 end's proofs pass,
   and without this check the two ends would pair, derive different keys (§2.5) and
   silently get no notifications. One end that checks is enough to stop that: a
   version 2 end ignores the field; the version 3 end refuses. The reference raises
   `e2e.ContractMismatch` for this (pair without push); every other `E2EError` from
   `accept_pair_request` and `accept_pair_response` means refuse the whole pairing
   (§2.6.3, §2.6.5). The field is not in the proof, and it is checked first, so
   removing it in transit turns "refuse the whole pairing" into "pair without push":
   whoever swaps a key and also removes `push_contract` gets a pairing without
   notifications and the version message, where a swapped key alone gets the pairing
   refused. It gets them no push key: no push is set up, so nothing is derived from
   the swapped key.
8. Signing a phone out on the computer deletes that pairing's private key and
   tokens on the computer, and the computer sends `/v1/unregister` once (if the
   switch is on).

## 3. Sealed notes

### 3.1 Format

```
blob   = 0x01 ‖ nonce (12 random bytes) ‖ AES-256-GCM(aead_key, nonce, padded, aad) ‖ tag (16)
padded = uint16 big-endian length of the JSON ‖ the JSON (UTF-8) ‖ zero bytes
```

`padded` is exactly one of the allowed sizes: the smallest that fits.
Notifications: 256, 512, 1024 or 2048 bytes (four sizes). Live Activity blobs:
256, 512 or 1024 (three sizes; a start push carries two blobs). A message that does not fit **must** be
shortened by the computer (cut the headline, drop the Look at line); the relay
refuses any other size. The blob is sent as standard base64 with padding (so
`Data(base64Encoded:)` reads it), and CryptoKit's `AES.GCM.SealedBox(combined:)`
takes the bytes after the version byte as they are.

The nonce **must** come from a secure random source for every note. Never reuse
one.

### 3.2 AAD: where a blob may be used

| Where | AAD (ASCII) |
|---|---|
| A notification of card kind `K` (alert or background) | `mindflock-push/v2\|notify\|K` |
| A Live Activity's `content-state`, activity id `A` (32 hex) | `mindflock-push/v2\|activity-state\|A` |
| A Live Activity's `attributes` | `mindflock-push/v2\|activity-attributes` |

The phone builds the AAD from the push it received (`k`, or which field it is
reading); for a Live Activity state it takes `A` from the activity's opened
attributes. A relay that moves a blob to another kind or field, or one activity's
state to another activity, makes it fail to open.

### 3.3 Inside every message

| Field | Meaning |
|---|---|
| `v` | `3` (the contract version) |
| `mid` | 16 random bytes, hex: the message's own id |
| `iat` | when the computer made it, UNIX seconds |
| `exp` | after this the phone drops it (cards: `iat` + 24 h; Live Activities: + 8 h) |

Notifications add `kind` (must equal the push's `k`), `card` (the card as T-153
defines it: id, session, computer, headline, Look at, button words, `outward`,
`careful`), and optionally `badge` (the one count, SPEC §6.4) and `thread`
(groups a session's notifications). **The badge and thread go only here**: the
relay never sets `aps.badge` or `aps.thread-id`, so it cannot learn how many
cards wait or which pushes belong together. The `clear` kind's `card` holds only
`id`, the id of a card answered elsewhere (reference: `ComputerClient.send_clear`).

A Live Activity's attributes add `aid` (the activity id, §4.4) and the static
attributes. Each Live Activity state adds `aid`, `event` (`start`, `update` or
`end`: the same as the push's event, but sealed, so the relay cannot change what
the phone shows as final), `seq` (an integer: `0` for the start, one more for each
later state of that activity) and `state`. The computer **must** keep each
activity's last `seq` with its activity id on disk, so a restart never reuses a
number, and **must** give every state of one activity the same lifetime (`exp` −
`iat`).

### 3.4 What the phone checks

**Notifications** (reference: `e2e.PhoneInbox`). After opening a blob the phone
**must** refuse it unless: `v` is 3; `iat` is not more than 5 minutes in the
future; `exp` has not passed; `mid` was not seen before; `kind` equals the push's
`k`. The seen ids (each kept until its `exp`) **must** live in the app group the
app and its extensions share: a notification service extension is a new process
for each push, so a set in memory would forget every id.

**Live Activities** (reference: `e2e.ActivityView`). The widget opens the
attributes and the state on every redraw, so a seen-id rule cannot work; order
does. On every draw the phone **must**:

1. open the attributes; refuse unless `v` is 3, `aid` is 32 hex and `iat` is not
   more than 5 minutes in the future (and, the first time this activity is drawn,
   `exp` has not passed);
2. open the state with the AAD built from that `aid` (§3.2); refuse unless `v` is
   3, its `aid` equals the attributes' `aid`, `event` is `start`, `update` or `end`,
   `seq` is a whole number of 0 or more, and `iat` is not more than 5 minutes in the
   future;
3. keep, per activity id, the newest state opened (highest `seq`) and its `exp`, in
   the app group, so the widget's and the app's processes share it; draw that
   newest state whenever the state opened now has a lower or equal `seq`, and
   always the `end` once an `end` has been opened; refuse a state that would be
   the newest but whose `exp` has passed;
4. drop an activity's entry once its newest state's `exp` has passed (every older
   state has expired by then too);
5. in the app, end at once any activity started by push whose id already has an
   entry: it is a replay of a start the phone has already shown.

The relay can still drop a push, delay it, or end an activity early by sending
`end` with an update's blob (as it can drop any push); it cannot make the phone
show another activity's state, an older state, a state the computer did not seal
as final as the end, or bring back an activity that has ended.

A refused or unopenable note leaves the relay's fixed alert ("MindFlock · A
session needs you") on screen; tapping it opens the app, which fetches the real
card from the computer. (Hiding it needs Apple's filtering entitlement, which the
owner may apply for; APPLE.md.)

## 4. Calls to the relay

**No relay runs yet:** nothing is deployed and no domain is set up (OPERATIONS.md).
The planned base URL is `https://push.mindflock.ai`, once the owner sets it up
(OPERATIONS.md §2); the computer and the app **must** let it be changed, so a
self-built app points at its own relay. Every call is `POST` with a JSON body
under the byte cap, and `Authorization: Bearer <sender_token>`. Answers are JSON:
`{"ok": true}` or `{"error": "<code>"}`. No answer ever repeats what was sent.

| Answer | Meaning | The caller should |
|---|---|---|
| 200 / 202 `ok` | done | — |
| 400 `bad_request`, `bad_json`, `missing_field`, `unknown_field`, `bad_kind`, `bad_blob`, `bad_env`, `bad_device_token`, `bad_start_token`, `bad_event`, `bad_activity_id`, `bad_token` | the caller's mistake (`bad_env` for `development` also when the relay does not accept development builds, its default) | fix the code; do not retry |
| 401 `unauthorized` | no or malformed token | fix the code |
| 408 `timeout` | the body did not arrive within 2 seconds | drop this call |
| 404 `not_registered` | the phone has not registered (yet), or was removed | computer: show "Your phone is not set up for notifications" on the phone's row; phone: register again |
| 404 `no_activity` | the relay holds no address for this Live Activity (the phone has not sent it yet, or it ended, expired or died) | computer: stop updating this Live Activity; the phone's registration is not affected |
| 409 `no_start_address` / `too_many_activities` | no Live Activity start address; more than 8 Live Activities | computer: do not start one by push |
| 409 `too_many_pairings` | this push address already has 32 registrations | phone: tell the person to remove a computer they no longer use |
| 410 `gone` | Apple says the phone's address is dead, and the relay deleted this pairing's registration | computer: hold this phone's pushes: send nothing to it until the phone says it registered again, except one push a day, so a lost word heals by itself (§4.1) |
| 413 `too_large` | over the byte cap | fix the code |
| 429 `rate_limited` | too many calls (from this pairing, from this internet address, to this phone's push address, or more than 8 at once from one address); `Retry-After` (seconds) says when to call again. On register it can also mean the relay is taking new registrations slowly, from this address or for everyone | computer: drop this push (cards are also on the computer) and send nothing more to this pairing until `Retry-After` has passed; never queue. Phone: register again at the next launch; unregister again after `Retry-After` (§4.2) |
| 502 `apple` | Apple refused or could not be reached; or Apple called an address dead that this registration no longer holds (the phone registered a new one meanwhile, or again after Apple's verdict), or only a Live Activity's address died: the registration stands | drop this push; keep sending later ones |
| 503 `full` | the relay holds too many registrations | phone: try again on the next launch |
| 503, not JSON | the relay is handling as many requests as it can at once (its server answers before the relay sees the call) | drop this push |

### 4.1 `POST /v1/register` (phone)

`{"env": "production" | "development", "device_token": "<hex>", "la_start_token": "<hex>"}`
(`la_start_token` only when the phone has one, iOS 17.2+). A full replace,
idempotent. The phone **must** call it for each paired computer at every launch
and whenever Apple gives it a new address (Apple may change it). Cap 1024 bytes.
The relay accepts `development` only when its operator turned development builds
on (`MFR_ALLOW_DEVELOPMENT=1`; off by default).

A registration counts as **proven** once Apple has accepted one notification
(`/v1/send`) for the push address and environment it holds at that moment (a
push accepted for an address the phone has since replaced proves nothing). One
that is never proven is deleted a day after it was first registered: registering
again, with the same address or a new one, or in the other environment, does not
restart that day. A proven registration that registers a new address or
environment is unproven again and gets a fresh day, which the relay counts like
a new registration (it can answer 429 while new registrations are slow for
everyone; the registration then keeps its old, proven address). A proven
registration is kept until 30 days pass with no register and no notification.

After every register answered `200`, **the phone must tell that computer**
through the computer's own API (T-153) that it registered, and whether the register
was **fresh**: its first for this pairing, or one with another push address or
environment than its last register answered `200`. If it cannot reach the computer
then, it keeps the word owed, per pairing in the app group, and **must** tell it at
its next contact with that computer (an owed fresh word stays fresh). Reference:
`PhoneClient.register`, `PhoneClient.contact_computer`. The computer, when told
(`ComputerClient.phone_registered`), ends any hold after a `410` (below) and sends
one `clear` note (`send_clear` with an empty id is fine) when the word is fresh or
when its own last push to that phone was answered `404 not_registered` or `410`:
the relay then holds a new registration, which it deletes a day later unless Apple
accepts a notification for it, and the `clear` proves it, so a phone whose computer
has nothing to say for a day stays registered.

**After a `410`** the relay has deleted the registration; only the phone can make
a new one, and the computer cannot see it do so. So the computer holds that phone's
pushes: it sends nothing to it until the phone tells it that it registered,
**except one push a day**, the first push due once 86 400 seconds have passed since
the `410` or since the last such try. A try answered `202` ends the hold; any other
answer (most often `404 not_registered`, while the phone has not registered again)
holds it another day. So a word from the phone that was lost heals by itself within
a day. The computer keeps when the hold last started with the pairing on disk, in
wall-clock time; a clock that steps back before it lets the next push go rather than
wait longer. An unregister is never held. Reference: `ComputerClient.held`,
`client.GONE_RETRY`.

### 4.2 `POST /v1/unregister` (phone or computer)

Empty body or `{}`. Deletes this pairing's registration and Live Activities. Cap 512
bytes. Answers `200` whether or not there was a registration to delete, and the
register limit of §4.1 does not apply to it. The limits every call shares still do,
and so does the relay's server: `429` (too many calls, or more than 8 at once, from
one internet address, with `Retry-After`), `408`, or a `503` that is not JSON. So
**the phone must call it again until it gets `200`**: after `Retry-After`, and at
the latest at its next launch; it keeps the pairing's sender token until then and
does not register that pairing again (reference: `PhoneClient.unregister`,
`unregister_owed`). The computer's one unregister when it signs a phone out (§2.8)
is best effort.

### 4.3 `POST /v1/send` (computer)

`{"kind": "<card kind>", "c": "<sealed note>"}`. Kinds: `k-permission`,
`k-question`, `k-review`, `k-paused`, `k-stop`, `k-failed`, `k-plan`, `k-ship`,
`k-followup`, `k-account`, `k-move` (alerts) and `clear` (background). The kind is
also the notification's category, so the app (T-157) **must** register one
`UNNotificationCategory` per kind with that id. Cap 4096 bytes.

### 4.4 Live Activities

- `POST /v1/activity/send` (computer), start:
  `{"event": "start", "c": "<sealed state>", "a": "<sealed attributes>"}`. The
  computer picks the activity id: 16 random bytes as 32 hex (`client.new_activity_id`),
  never derived from a session name, and puts it inside both blobs as `aid`.
- `POST /v1/activity/token` (phone): `{"activity_id": "<32 hex>", "token": "<hex>"}`,
  sent once the started activity gives the phone its own push address. At most 8
  per registration. Cap 512 bytes.
- `POST /v1/activity/send` (computer), update or end:
  `{"event": "update" | "end", "activity_id": "<32 hex>", "c": "<sealed state>"}`.
  After `end` the relay forgets the activity.
- Every state is sealed for its activity and numbered (§3.2, §3.3): the computer's
  `seq` for the activity, one more than the last, with the same `event` as the
  push. A Live Activity push does not prove a registration (§4.1): it reaches
  another push address.

The Live Activity's `ContentState` and attributes in the app are each
`{ c: String }`; the widget extension opens `c` while drawing (an assumption to
check on a real phone: APPLE.md, check 3).

### 4.5 Background `clear`

Best effort only: Apple may delay or drop background pushes (APPLE.md). The
computer **must not** depend on it; the app also clears stale notifications when
it next talks to the computer.

### 4.6 What the computer must never do

- Put anything readable outside `c`: no session name, headline, code, computer
  name, card id or count in `kind`, in headers, in the URL or in any other field
  (the relay refuses unknown fields; `kind` must be on the fixed list).
- Retry in a loop or keep a queue of pushes for later.
- Send the sender token anywhere but the relay, or log it, or the keys.
- Call the relay while the switch is off (§6).

### 4.7 Push id, for deleting one phone's data by hand

The app **should** show, in Settings › About, a "push id": the first 16 hex
characters of SHA-256 of the sender token's 32 bytes (the relay's `reg_key`).
A person who cannot use the app can give it to the operator, who deletes that
pairing's data with `python -m mindflock_relay forget --push-id <id>`
(OPERATIONS.md §8). The push id identifies a pairing to the relay and nothing else.

## 5. The phone and the relay, in short

Register (§4.1) for each computer at launch, and tell that computer after every
`200`; send Live Activity addresses (§4.4); unregister, until the relay answers
`200` (§4.2), when the person removes a computer from the app, signs out, or when
the computer reports that its relay switch is off (§6). Open every note with the
checks in §3.4. Never send an answer through the relay: answers go to the
computer's own answer route (T-153), as `notes/iphone-spikes.md` spike 2 measured.

## 6. The off switch: what "off" means

The switch is the computer's setting (T-153 builds and names it; OD-69: on by
default, a plain off switch). **Off means:**

1. From the moment the setting is saved, the computer starts **no request of any
   kind** to the relay: no send, no Live Activity, no unregister, no health check,
   and no DNS lookup of the relay's name. One request already on the wire at that
   moment may finish; nothing starts after it.
2. The switch is read at the moment of each call, in the process that sends; never
   cached at start (reference: `ComputerClient.is_on`, read before sealing).
3. Nothing is kept for later: a push that would have gone while off is dropped,
   and turning the switch on again sends only new cards.
4. The computer tells its paired phones that the relay is off, through its own API
   (T-153), and each phone sends one `/v1/unregister` for that computer and then
   no relay call for it until the switch is on again. This is the phone's own
   request, and it removes the push address at once instead of after 30 days.
5. While off, the phone gets notifications only while the app is open (the app
   shows this as one line in Settings › Notifications).

Turning the switch back on: the computer tells the phones, and each registers again.

`tests/unit/relay/test_off_switch.py` holds the reference client to points 1–3:
with the switch off it calls no transport at all, the switch is read on every
call, and nothing sent while off is delivered later. T-153 **must** carry an
equivalent test for the real sender (the ticket's acceptance line "Turning the
relay off on the computer stops every request to it").
