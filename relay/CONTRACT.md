# The push relay's client contract

What the computer (T-153), the pairing (T-151) and the iPhone app (T-155, T-157,
T-158) must do so that the relay can carry pushes it cannot read. The words
**must**, **must not** and **should** are used in their plain sense.

The reference code is in `mindflock_relay/`: `e2e.py` (keys, sealing, the phone's
checks) and `client.py` (the computer's and the phone's calls, and the off
switch). The tests in `tests/unit/relay/` drive both. `contract/vectors.toml`
holds fixed inputs and outputs for checking another implementation (Swift,
CryptoKit) byte for byte.

**Not built here:** the computer's off switch and its sending code (T-153), the
pairing fields (T-151), and everything on the phone (T-155, T-157, T-158). This
document is what they must follow; the relay's side is built and tested.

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
   `push_public_key`: the raw 32-byte public key as 64 lowercase hex characters.
3. The computer makes a new X25519 key pair for this phone, keeps the private key
   in its own store (mode 0600 under the MindFlock home; never in `settings.json`,
   never in logs), and returns its `push_public_key` the same way in the pair
   response.
4. Both compute `shared = X25519(own private, other public)` and **must refuse an
   all-zero result** (a low-order key).
5. Both derive, with HKDF-SHA256 (RFC 5869), salt `"mindflock-push/v1"` (ASCII),
   and `info = label ‖ computer_public ‖ phone_public` (raw bytes, that order on
   both ends):
   - `aead_key` = 32 bytes, label `"c2p aead key"`;
   - `sender_token` = 32 bytes, label `"relay sender token"`, written as 64 lowercase hex.

   CryptoKit: `sharedSecret.hkdfDerivedSymmetricKey(using: SHA256.self, salt:
   "mindflock-push/v1".data(using: .ascii)!, sharedInfo: label + cpub + ppub,
   outputByteCount: 32)`.
6. **Should:** the pairing QR carries the first 16 bytes (hex) of SHA-256 of the
   computer's push public key, and the phone checks the pair response against it.
   Then even a party that can alter the pairing traffic (the shared link's tunnel
   provider, say) cannot slip in its own key. If T-151 makes one push key pair
   per QR screen, two phones paired from the same screen still get different
   keys, because their own halves differ.
7. Signing a phone out on the computer deletes that pairing's private key and
   tokens on the computer, and the computer sends `/v1/unregister` once (if the
   switch is on).

## 3. Sealed notes

### 3.1 Format

```
blob   = 0x01 ‖ nonce (12 random bytes) ‖ AES-256-GCM(aead_key, nonce, padded, aad) ‖ tag (16)
padded = uint16 big-endian length of the JSON ‖ the JSON (UTF-8) ‖ zero bytes
```

`padded` is exactly one of the allowed sizes: the smallest that fits.
Notifications: 256, 512, 1024 or 2048 bytes. Live Activity blobs: 256, 512 or
1024 (a start push carries two). A message that does not fit **must** be
shortened by the computer (cut the headline, drop the Look at line); the relay
refuses any other size. The blob is sent as standard base64 with padding (so
`Data(base64Encoded:)` reads it), and CryptoKit's `AES.GCM.SealedBox(combined:)`
takes the bytes after the version byte as they are.

The nonce **must** come from a secure random source for every note. Never reuse
one.

### 3.2 AAD: where a blob may be used

| Where | AAD (ASCII) |
|---|---|
| A notification of card kind `K` (alert or background) | `mindflock-push/v1\|notify\|K` |
| A Live Activity's `content-state` | `mindflock-push/v1\|activity-state` |
| A Live Activity's `attributes` | `mindflock-push/v1\|activity-attributes` |

The phone builds the AAD from the push it received (`k`, or which field it is
reading). A relay that moves a blob to another kind or field makes it fail to open.

### 3.3 Inside every message

| Field | Meaning |
|---|---|
| `v` | `1` |
| `mid` | 16 random bytes, hex: the message's own id |
| `iat` | when the computer made it, UNIX seconds |
| `exp` | after this the phone drops it (cards: `iat` + 24 h; Live Activities: + 8 h) |

Notifications add `kind` (must equal the push's `k`), `card` (the card as T-153
defines it: id, session, computer, headline, Look at, button words, `outward`,
`careful`), and optionally `badge` (the one count, SPEC §6.4) and `thread`
(groups a session's notifications). **The badge and thread go only here**: the
relay never sets `aps.badge` or `aps.thread-id`, so it cannot learn how many
cards wait or which pushes belong together. The `clear` kind carries the
`card_id` of a card answered elsewhere.

Live Activity messages add `aid` (the activity id, §4.4) and `state` or the static
attributes.

### 3.4 What the phone checks (reference: `e2e.PhoneInbox`)

After opening a blob the phone **must** refuse it unless: `v` is 1; `iat` is not
more than 5 minutes in the future; `exp` has not passed; `mid` was not seen before
(keep seen ids until their `exp`); for a notification, `kind` equals the push's
`k`; for a Live Activity start, the state's `aid` equals the attributes' `aid`.
A refused or unopenable note leaves the relay's fixed alert ("MindFlock · A
session needs you") on screen; tapping it opens the app, which fetches the real
card from the computer. (Hiding it needs Apple's filtering entitlement, which the
owner may apply for; APPLE.md.)

## 4. Calls to the relay

Base URL: `https://push.mindflock.ai` until the owner sets up another
(OPERATIONS.md §2); the computer and the app **must** let it be changed, so a
self-built app points at its own relay. Every call is `POST` with a JSON body
under the byte cap, and `Authorization: Bearer <sender_token>`. Answers are JSON:
`{"ok": true}` or `{"error": "<code>"}`. No answer ever repeats what was sent.

| Answer | Meaning | The caller should |
|---|---|---|
| 200 / 202 `ok` | done | — |
| 400 `bad_request`, `bad_json`, `missing_field`, `unknown_field`, `bad_kind`, `bad_blob`, `bad_env`, `bad_device_token`, `bad_start_token`, `bad_event`, `bad_activity_id`, `bad_token` | the caller's mistake | fix the code; do not retry |
| 401 `unauthorized` | no or malformed token | fix the code |
| 404 `not_registered` / `no_activity` | the phone has not registered (yet), or was removed | computer: show "Your phone is not set up for notifications" on the phone's row; phone: register again |
| 409 `no_start_address` / `too_many_activities` | no Live Activity start address; more than 8 Live Activities | computer: do not start one by push |
| 410 `gone` | Apple says the phone's address is dead; the relay deleted it | computer: stop sending to this phone until it registers again |
| 413 `too_large` | over the byte cap | fix the code |
| 429 `rate_limited` | too many calls; `Retry-After` says when | drop this push (cards are also on the computer); never queue |
| 502 `apple` | Apple refused or could not be reached | drop this push |
| 503 `full` | the relay holds too many registrations | phone: try again on the next launch |

### 4.1 `POST /v1/register` (phone)

`{"env": "production" | "development", "device_token": "<hex>", "la_start_token": "<hex>"}`
(`la_start_token` only when the phone has one, iOS 17.2+). A full replace,
idempotent. The phone **must** call it for each paired computer at every launch
and whenever Apple gives it a new address (Apple may change it). Cap 1024 bytes.

### 4.2 `POST /v1/unregister` (phone or computer)

Empty body or `{}`. Deletes this pairing's registration and Live Activities.
Always `200`. Cap 512 bytes.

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

Register (§4.1) for each computer at launch; send Live Activity addresses (§4.4);
unregister when the person removes a computer from the app, signs out, or when the
computer reports that its relay switch is off (§6). Open every note with the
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
