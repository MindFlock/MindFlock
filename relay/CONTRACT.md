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
version 2, except that the phone key proof's input gained the phone uid in
version 3 (its fourth amendment, §2.6.2) under the same label; the HKDF salt `mindflock-push/v1` and the blob's version byte `0x01`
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
    Its only place is the third segment of the pairing link's fragment,
    `/pair#<ticket>.<fingerprint>.<push secret>`, and the computer adds it only for
    the person at the computer itself, on its own `https` address (§2.6.1, D52).
    The computer keeps it in memory with its ticket until the ticket's time is up; the phone keeps it until it has checked the computer's proof and
    derived, then deletes it. A pairing with no push secret cannot derive push
    keys (§2.6.6 already said it must not set up push). Put `"push_contract": 3` in
    the pair request (phone) and the pair response (computer). Build every row of
    §2.7's table, in its order: a pairing with no push secret first (no push
    fields at all, no message), then the version, then the explicit no-push answer
    `{"push_contract": 3, "push": "none"}`, then the key proof. A proof that does
    not match refuses the whole pairing; a version mismatch or the no-push answer
    means "pair without push"; the phone tells the computer "no push" when the
    computer made a key the phone will not use, or may have (a no-push answer
    with a key beside it) (reference: `e2e.computer_pair`, `e2e.phone_pair`,
    every row tested in `test_hardening_read.py::test_h4_*`). A refused pairing
    is HTTP `403` `{"error": "pair_refused"}` with no session, credential or key
    created, and the phone reads the status before any push field (§2.7, row 7).
    The phone sends its `phone_uid` in every pair request, and the phone's key
    proof covers it; in row 9 alone, a new pairing with a uid the computer holds
    replaces the old one: the old unregister sent once, the old keys deleted, the
    old phone credential revoked; in every other row nothing is replaced (§2.9,
    `client.replace_pairing`). Answer `"signed_out": true` to a phone calling
    with a pairing the person signed out (§2.8). Only add the push secret's
    segment when the person is at the computer, and treat a proxy or port
    forward that rewrites `Host` to a loopback name with no forwarding header as
    not proving that (§2.6.1).
  - **T-153 (computer)**: derive with the push secret at the end of the info; put
    `"v": 3` in every message. Keep, per pairing on disk, whether the relay's
    registration needs proving, when the next proving `clear` is due, and when
    the phone was last heard from (§4.1). "Needs proving" is set at pairing, at
    switching on, by the word `proven: false` and by a `404 not_registered` or
    `410`; only a `/v1/send` answered `202` clears it. Run a timer that sends the
    `clear` at or at most `300` seconds after it is due: at once after pairing,
    switching on or `proven: false`; `600` seconds (or `Retry-After`, if longer)
    after a failed try; `82 800` seconds (23 hours) after a `404` or `410`; and
    stop 30 days after the last `202` or word, until the next word (reference:
    `ComputerClient.phone_registered`, `switched_on`, `tick`). Put the switch's
    current value in every answer of your API to a phone (§6.4). Keep one
    pairing per phone uid (§2.9). Act on each answer as §4 says:
    `410` holds that phone's pushes until the phone's word or a `202`; `502`
    drops only that push; `404 no_activity` stops updating that Live
    Activity (it does not mean the phone is not set up); `429` drops the push and
    sends nothing more to that pairing until `Retry-After` passes (a computer may
    end that pause after an hour, so a wrong clock or answer never silences a phone
    for long); `408`, `503` drop the push; `400`, `401`, `413` are bugs, never retried (reference:
    `client.Answer`). When the phone says "no push" for a pairing (§2.7), delete
    that pairing's push key, lock key and sender token.
  - **T-157 (phone, and T-155/T-158 where they open notes)**: derive with the push
    secret at the end of the info; refuse a note or Live Activity part whose `v` is
    not 3; check against the regenerated vectors. T-155/T-157's side of pairing does
    T-151's checks of the response (§2.7). After every register answered `200`,
    tell that computer whether the answer said `proven`, and again at the next
    contact if it could not be reached (§4.1); call `/v1/unregister` again until it
    answers `200`, registering that pairing again only when the computer reports
    its switch on again (which cancels an unregister owed for switching it off) and
    never after the person removed the computer (§4.2) (reference:
    `client.PhoneClient`). Act on the switch value in every answer from the
    computer, on any difference from the value last acted on (§6.4,
    `PhoneClient.heard_switch`). Keep one phone uid in the Keychain and send it,
    as `phone_uid`, in every pair request; keep one pairing per computer
    fingerprint: on a new pairing with that computer, once its signed hello
    proves it is that computer, retire every old one (delete its keys, never register
    it again, call unregister with its old token until `200`, then delete the
    token); on an answer `"signed_out": true`, delete it and anything it owes without that call, which the
    computer made (§2.8, §2.9, `client.phone_paired`,
    `PhoneClient.signed_out`); at a launch with no app-group state, delete every push key
    and pairing left in the Keychain but keep the id (§2.9,
    `e2e.phone_first_launch`).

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

  Amended a third time, 2026-12-25, before anything was built on it, from the
  independent read of the hardening (DECISIONS.md D44–D50): the register answer
  `200` carries `"proven": true | false` (it was `{"ok": true}`), and the phone's
  word to the computer carries that value where it carried "fresh" (§4.1); the
  computer's daily try after a `404 not_registered` or `410` is a `clear` sent by
  a timer, not the next card, and a proving `clear` that fails is tried again
  (§4.1); `503 busy` with `Retry-After` (another process holds the relay's
  database) joins the answers, and `500 internal` is named (§4); the pair
  responses are defined for every case, with an explicit no-push answer
  `{"push_contract": 3, "push": "none"}` and a pairing by typed code checked before
  the version (§2.7); switching the relay on again cancels an unregister owed for
  switching it off, and removing a computer is final (§4.2, §6). Still version 3:
  nothing has shipped and nothing was built on version 3 but this reference code; a
  field added to an answer is read only by the phone, which ignores what it does
  not know, and the phone of version 3 is not built yet. `v`, every key, label,
  AAD, blob and vector are unchanged.

  Amended a fourth time, 2026-12-25, before anything was built on it, from the
  fourth read of the hardening (DECISIONS.md D44–D47 amended, D51): the phone's key
  proof covers a new `phone_uid` (not `phone_id`, which today's pair answer uses
  for the computer's record id), which every pair request carries, and a computer
  replaces an old pairing by it only in row 9 of §2.7; the phone keeps one pairing
  per computer fingerprint: it retires the old one on a new pairing whose signed
  hello proves the computer, and drops it on `"signed_out": true` (§2.2, §2.6.2, §2.8, §2.9); a refused pairing is HTTP
  `403` `{"error": "pair_refused"}`, read by the phone before any field (§2.7);
  "needs proving" is set from pairing and switching on, cleared only by a `202`,
  never by the word, and the proving `clear` comes about once a day (every
  `82 800` seconds, at most `300` late) and stops after 30 quiet days (§4.1); the
  switch is a state the computer reports at every contact, and a due proving
  `clear` is the one thing kept while it is off (§6.3, §6.4); a no-push answer with
  a key beside it makes the phone tell the computer "no push" (§2.7).
  `contract/vectors.toml` is regenerated: changed `phone_key_proof_hex` and
  `pair_request_push_json`; added `phone_uid_hex` and `labels.phone_uid`; nothing
  else changed. Still version 3: nothing has shipped and nothing was built on
  version 3 but this reference code; no request to the relay and no answer from it
  changed, and the phone uid goes only to the computer, so the relay is as before.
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
   `phone_uid`: the phone's own id, 32 lowercase hex characters (§2.9), in every
   pair request the app sends, with or without push (named `phone_uid`, not
   `phone_id`, because today's pair answer already has a `phone_id`: the
   computer's record id for the phone); and, with push,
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
   1. **The push secret and its place.** 32 bytes from a secure random source,
      made with the pairing code (the ticket) and written as 64 lowercase hex.
      Its only place is the **third segment of the pairing link's fragment**:

      ```
      https://<host>/pair#<ticket>.<identity fingerprint, 32 lowercase hex>.<push secret, 64 lowercase hex>
      ```

      **The computer must** add the segment only when all of these hold:
      - the link is `https` on this computer's own address: never the shared
        link, a tunnel address or plain `http`;
      - the fingerprint is there;
      - the person asking for the QR is at this computer itself, not reading its
        screens from another machine, through a relay or through a proxy.
        Beware: a proxy or port forward on the computer that rewrites `Host` to
        a loopback name and adds no forwarding header makes a request from
        elsewhere look like the person at the computer.

      Otherwise, or on any doubt, the link has two segments (`<ticket>.<fingerprint>`)
      or one (`<ticket>`), and the phone pairs without push. The secret **must
      never** be in a URL's path or query, in a log, in a stored file, or in any
      answer but the QR's own link and picture.

      **The phone** reads an absent third segment as "pair without push" and a
      malformed one (not exactly 64 lowercase hex, or without a fingerprint
      before it) as an invalid code: it pairs nothing.

      **The `/pair` page.** Scanned inside the app, no page is involved. Scanned
      with the Camera, the computer's own `/pair` page opens and sees the
      fragment. It **must** remove the fragment from the address bar at once,
      hand it to the app's own link (`mindflock://pair`) and to nothing else, and
      never send, log or store the secret. "Use the web page instead" sends the
      ticket alone. No other page may read the fragment. This one may because it
      came over TLS that ends on the computer itself (D52).

      **How long.** The computer keeps the secret in memory only, with its
      ticket, until the ticket's time is up, also after the ticket was used, so
      the pair call that spends it can check the proof. A ticket pairs one phone
      once; the next code has a new ticket and a new secret. **The phone** deletes
      it once it has checked the computer's proof and derived the pairing's keys
      (§2.5), or when the pairing fails.
   2. The pair request carries, beside `push_public_key`,
      `push_key_proof` = HMAC-SHA256(key = push secret,
      `"mindflock-push/v2|phone key|"` ‖ phone public key ‖ phone uid), as 64
      lowercase hex. The phone uid is its 16 raw bytes (§2.9); both parts have a
      fixed length, so the concatenation reads one way. The proof covers the uid,
      and the computer replaces an old pairing by uid only when this proof was
      checked (row 9 of §2.7, §2.9), so nobody on the way can make a pairing
      replace another phone's.
   3. The computer **must** recompute it (with the request's `phone_uid`, which
      must be 32 lowercase hex characters) and compare in constant time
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
      not** set up push; it can pair without notifications. The phone then makes
      no key pair and sends no push field, and the computer answers with none
      (§2.7, row 1).
   What stays open: a person who can both read the QR (over a shoulder, from a
   screenshot) and alter the pairing traffic can still pair in the phone's place;
   a proxy on this computer that hides that a request came from elsewhere can also
   show the segment to someone who is not at it (D52). Each
   code pairs one phone once, and the next code has a new secret.
7. **Must: both ends speak the same contract version, and every pair answer
   means one thing.** The pair request and the pair response each carry
   `"push_contract": 3` (a JSON number) when they carry push fields; a missing field
   is version 2. Why: the proof labels did not change from version 2, so a version 2
   end's proofs pass, and without this check the two ends would pair, derive
   different keys (§2.5) and silently get no notifications. One end that checks is
   enough: a version 2 end ignores the field, the version 3 end refuses. The pair
   response takes one of three forms:

   - **with push**: `push_public_key`, `push_key_proof` and `"push_contract": 3`;
   - **no push**, on purpose: exactly `{"push_contract": 3, "push": "none"}` among
     its push fields, with no key and no proof. The phone reads it as "pair without
     push", never as a forged pairing; a `"push": "none"` wins over any key beside
     it, and when a key is beside it the phone tells the computer "no push" as in
     row 5 (the computer may hold a key);
   - **none at all**: no push field, when the request carried none.

   A **refused** pairing (row 7) is not a pair response: the computer answers HTTP
   `403` with exactly the body `{"error": "pair_refused"}`, and creates no
   session, no phone credential and no key (reference: `e2e.PAIR_REFUSED_STATUS`,
   `e2e.PAIR_REFUSED`).

   Each end makes its checks **in this order** (reference: `e2e.computer_pair`,
   `e2e.phone_pair`; `accept_pair_request`, `accept_pair_response` and
   `check_contract` underneath; vectors `pair_request_push_json`,
   `pair_response_push_json`):

   - **The computer**: (1) does it hold a push secret for this pairing's code? (2)
     does the request carry any push field? (3) the version; (4) the phone's key
     proof.
   - **The phone**: (0) the HTTP status, before any field: `403` with the body
     `{"error": "pair_refused"}` is row 7, any other status but `200` is a
     pairing that failed for T-151's own reasons, and either way nothing is
     paired and no field is read; (1) did it send push fields (it holds a push
     secret)? (2) the version; (3) the no-push form; (4) the computer's key proof.

   | # | Case | The computer | The phone | Told to the person |
   |---|---|---|---|---|
   | 1 | Pairing by typed code or link (no push secret on either end) | makes no key; answers with no push field (a request with push fields but no secret is row 2) | sent no push field and made no key; ignores any push field in the answer, **before** the version | nothing about versions (no "update the older one") |
   | 2 | The phone scanned a QR but the computer holds no secret for the code (its ticket expired) | makes no key; answers **no push** | pairs without push; deletes its key pair and the secret | phone: "Notifications were not set up for this computer. Pair again from the QR code on the computer to get them." |
   | 3 | The request carries no push field (a page or app without notifications) | makes no key; answers with no push field | — | nothing |
   | 4 | Only the computer sees another version (the request's `push_contract` missing or not `3`; with a version 3 phone, someone changed it on the way) | makes no key; answers **no push** | its own version matches, so it reads the no-push form: pairs without push, deletes its key pair and the secret | computer: the version message; phone: "not set up, pair again" (row 2's words) |
   | 5 | Only the phone sees another version (the answer's `push_contract` missing or not `3`, while the computer made a key) | made a key | pairs without push; deletes its key pair and the secret; **must** tell the computer "no push" for this pairing through the computer's own API (T-153), kept owed in the app group until the computer has it | phone: the version message; computer, when told: the version message |
   | 6 | Both see another version (each speaks a version the other does not) | makes no key; answers **no push** with its own `push_contract` | the version check comes first: pairs without push, deletes its key pair and the secret; tells the computer nothing (it made no key) | both: the version message |
   | 7 | The phone's key, id or proof is missing, malformed or does not match the QR | refuses the **whole pairing**: answers `403` `{"error": "pair_refused"}`; creates no session, no phone credential, no key | reads the status first: the pairing fails; deletes its key pair and the secret | both: the pairing was refused, try again from the QR |
   | 8 | The computer's key or proof is missing, malformed or does not match the QR, in an answer with `"push_contract": 3` and no `"push": "none"` | made a key, and may list the phone | refuses the **whole pairing**; deletes its key pair and the secret | phone: refused, and "if the computer lists this phone, remove it there" |
   | 9 | Everything matches | makes its key pair, derives, answers **with push** | derives; deletes the secret; keeps its private key | nothing |

   An answer with no push field at all to a request that carried push fields comes
   from a computer older than version 3 or one without notifications: the phone
   reads it by its order (the version check fails), so as row 5 without a key: the
   version message, and nothing to tell the computer.

   The version message, on whichever end shows it: the phone and the computer use
   different versions of MindFlock's notification code, and updating the older one,
   then pairing again, brings notifications. **The computer** keeps the push
   secret in every row until its ticket's time is up (§2.6.1),
   makes a push key only in row 9, and deletes it when the phone tells it "no push"
   (row 5, or a no-push answer with a key beside it) or the phone is signed out
   (§2.8); "no push" also deletes that pairing's
   lock key and sender token, and the computer sends no unregister for it (the
   phone never registered). **The phone** deletes the push secret once it has
   handled the answer in every row (or when the pairing fails with no answer), and
   its key pair in every row but 9.

   The version field is not in the proof, and it is checked first, so removing it in
   transit turns "refuse the whole pairing" into "pair without push": whoever swaps
   a key and also removes `push_contract` (or answers **no push**) gets a pairing
   without notifications and a message, where a swapped key alone gets the pairing
   refused. It gets them no push key: no push is set up, so nothing is derived from
   the swapped key. The reference raises `e2e.ContractMismatch` for a version
   mismatch; every other `E2EError` from `accept_pair_request` and
   `accept_pair_response` means refuse the whole pairing (§2.6.3, §2.6.5).
8. Signing a phone out on the computer deletes that pairing's private key and
   tokens on the computer, and the computer sends `/v1/unregister` once (if the
   switch is on). When that phone next calls the computer's API with the
   signed-out pairing, the computer answers `"signed_out": true`, and the phone
   **must** drop that pairing: delete its keys and token and any word or
   unregister it still owes, and never register it again (reference:
   `PhoneClient.signed_out`, `drop`).
9. **Must: one pairing per phone on each computer.** The phone makes one
   **phone uid** the first time it needs one: 16 bytes from a secure random
   source, kept in the Keychain (the access group of §2.1,
   `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`), so it survives a
   reinstall. It sends it, as `phone_uid`, only to the computer, in every pair
   request (§2.2), inside the key proof's input (§2.6.2); never to the relay,
   never in a log.
   - **The computer** replaces an old pairing by uid **only in row 9 of §2.7**,
     where the phone's key proof covering the uid was checked: when such a
     pairing succeeds with a `phone_uid` it already holds a pairing for, it sends
     the old pairing's `/v1/unregister` once, with the old sender token (nothing
     when the switch is off; the relay deletes a registration nobody uses 30 days
     after its last use, §4.1), then deletes the old pairing's private key, lock
     key and sender token, revokes the old phone credential (T-151), and stops
     the old pairing's proving tries. **In every other row** (a typed code, no
     push secret, no push fields, a version mismatch, a no-push answer) the uid
     was not checked, so nothing is replaced or revoked: both pairings stay, and
     the person signs the old one out in Settings › Your phone (§2.8) (reference:
     `client.replace_pairing`, which acts only on `e2e.ComputerPairing.phone_uid`,
     set in row 9 alone).
   - **The phone** keeps one pairing per computer, known by the computer's
     identity fingerprint. It **must** retire every old one when it completes a new
     pairing (in any row that pairs) with a computer whose fingerprint it already
     has a pairing for, **and has proof that this is that computer**: it checked
     the computer's signed hello (`GET /api/mobile/hello`) for the address it
     paired with, and that address is in the hello's signed `https` list. A
     fingerprint is public, so without that proof a made-up QR could make a phone
     give up its real computer; then nothing is retired and
     both pairings stay, until a later pairing that has the proof retires them all.
     To retire is to delete the old pairing's keys and any owed word at once,
     never to register it again, and to call `/v1/unregister` with its old token
     until the relay answers `200` (§4.2); the token is kept for that call alone
     and then deleted. The registration does not lapse by itself: in every row
     but 9 the computer may go on pushing to it. In row 9 the computer sends the
     same call, and the second one changes nothing (reference:
     `client.phone_paired`, `PhoneClient.retire`).
   - **The phone, at a launch that finds no app-group state** (a new install, or a
     reinstall: iOS keeps Keychain items and deletes the app group), deletes every
     push key pair and pairing left in the Keychain and starts with no pairing,
     but keeps its phone uid, so its next pairing with push (row 9) replaces the
     old one there (reference: `e2e.phone_first_launch`). It sends no unregister for
     what it deleted: the computer does, at the next pairing.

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
(groups a session's notifications). `quiet` (optional, `true` only): the
computer sends this card without a sound (a burst after the first, or the same
question again under a new id after a restart); the phone shows it without a
sound or vibration and otherwise as any card. **The badge and thread go only here**: the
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
| 200 / 202 `ok` | done; a register's `200` also says `"proven": true` or `false` (§4.1) | phone, after a register: tell the computer `proven` (§4.1) |
| 400 `bad_request`, `bad_json`, `missing_field`, `unknown_field`, `bad_kind`, `bad_blob`, `bad_env`, `bad_device_token`, `bad_start_token`, `bad_event`, `bad_activity_id`, `bad_token` | the caller's mistake (`bad_env` for `development` also when the relay does not accept development builds, its default) | fix the code; do not retry |
| 401 `unauthorized` | no or malformed token | fix the code |
| 408 `timeout` | the body did not arrive within 2 seconds | drop this call |
| 404 `not_registered` | the phone has not registered (yet), or was removed | computer: show "Your phone is not set up for notifications" on the phone's row (not for the proving `clear`'s own `404`), and send a proving `clear` about once a day on a timer (§4.1); phone: register again |
| 404 `no_activity` | the relay holds no address for this Live Activity (the phone has not sent it yet, or it ended, expired or died) | computer: stop updating this Live Activity; the phone's registration is not affected |
| 409 `no_start_address` / `too_many_activities` | no Live Activity start address; more than 8 Live Activities | computer: do not start one by push |
| 409 `too_many_pairings` | this push address already has 32 registrations | phone: tell the person to remove a computer they no longer use |
| 410 `gone` | Apple says the phone's address is dead, and the relay deleted this pairing's registration | computer: hold this phone's pushes: send nothing to it until the phone's word or a `202`; a timer sends a proving `clear` about once a day, so a lost word heals by itself (§4.1) |
| 413 `too_large` | over the byte cap | fix the code |
| 429 `rate_limited` | too many calls (from this pairing, from this internet address, to this phone's push address, or more than 8 at once from one address); `Retry-After` (seconds) says when to call again. On register it can also mean the relay is taking new registrations slowly, from this address or for everyone | computer: drop this push (cards are also on the computer) and send nothing more to this pairing until `Retry-After` has passed; never queue. Phone: register again at the next launch; unregister again after `Retry-After` (§4.2) |
| 502 `apple` | Apple refused or could not be reached; or Apple called an address dead that this registration no longer holds (the phone registered a new one meanwhile, or again after Apple's verdict), or only a Live Activity's address died: the registration stands | drop this push; keep sending later ones |
| 503 `full` | the relay holds too many registrations | phone: try again on the next launch |
| 503 `busy` | another process holds the relay's database (an operator's tool); `Retry-After` (seconds) says when to call again. Answered within about 0.2 s. On `/v1/send` it never follows a push Apple accepted: that answer is `202` | computer: drop this push. Phone: register again at the next launch; unregister again after `Retry-After` (§4.2) |
| 503, not JSON | the relay is handling as many requests as it can at once (its server answers before the relay sees the call) | drop this push |
| 500 `internal` | a fault in the relay (a bug, a disk error) | drop this push; phone: as for `503` |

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

The answer `200` is `{"ok": true, "proven": true}` when the registration was
proven before this register and still holds the same push address and
environment, and `{"ok": true, "proven": false}` otherwise (a new registration,
one that never carried a notification, or one that just moved to a new address
or environment).

After every register answered `200`, **the phone must tell that computer**
through the computer's own API (T-153) that it registered, and the answer's
`proven`. If it cannot reach the computer then, it keeps the word owed, per pairing
in the app group, and **must** tell it at its next contact with that computer; a
later register replaces an owed word with its own `proven`, which says what the
relay holds now. Reference: `PhoneClient.register`, `PhoneClient.contact_computer`.

**Proving, on the computer** (reference: `ComputerClient.phone_registered`,
`tick`, `switched_on`, `client.DAILY_TRY`, `TRY_LATE`, `PROVE_RETRY`,
`STOP_AFTER`). The computer keeps, per pairing on disk, whether the relay's
registration **needs proving**, when the next proving `clear` is due
(`send_clear` with an empty id is fine), and when it last heard from the phone.
"Needs proving" is **set**: at the moment of pairing; at the moment the person
turns the switch on; when the phone's word says `proven: false`; and when a
`/v1/send` is answered `404 not_registered` or `410` (the relay holds no
registration, so the phone's next one is new). It is **cleared only** when a
`/v1/send` is answered `202`. Nothing else clears it: not the word `proven:
true` (a word can be older than a `410` the computer has seen since), not a Live
Activity push answered `202`, which reaches another push address (§4.4). Sending
one `clear` too many is harmless.

While it needs proving, the computer sends a `clear` when it is due, at that time
or **at most `300` seconds after it** (`TRY_LATE`). Every `/v1/send`, a card or
the proving `clear`, counts as a try and sets the next due time from its answer:

| What happened | The next `clear` is due |
|---|---|
| pairing; the switch turned on; the word `proven: false` | **at once** |
| a `/v1/send` answered `404 not_registered` or `410` | **`82 800` seconds (23 hours) later**, and the same after each try answered so again |
| a `/v1/send` answered `502`, `503`, `500`, `408` or `429`; no answer at all (a network error, which **must** count as a failed try, scheduled before the call so a second sender meanwhile finds nothing due); or it could not go because the switch was off | **`600` seconds later**, or after `Retry-After` if that is longer |
| a `/v1/send` answered `400`, `401` or `413` (a bug) | `82 800` seconds later |

The tries **stop** once `2 592 000` seconds (30 days) have passed since the last
`/v1/send` answered `202`, the last word from the phone (`proven` true or false),
or the pairing or switching on, whichever is latest; the next word starts them
again. A clock that steps back before the time a try was scheduled makes it due at
once, never later. The computer **must** run this timer itself (a check at least
once a minute, or a timer set for the due time): no card has to come for the proof
to go. While the switch is off the due `clear` is kept, not sent (§6.3).

The word from the phone ends any hold after a `410` and restarts the 30 days;
`proven: true` does nothing more, and `proven: false` also sets "needs proving"
with its `clear` due at once.

Why about once a day is enough: the relay deletes an unproven registration once
more than `86 400` seconds have passed since it was first registered, and
registering again does not restart that day. Two tries are at most `82 800 + 300`
seconds apart, `3 300` seconds less than that day, so a registration made at any
moment after one try is still there at the next, even with the relay's purge
running just before it, and the first try after the phone registers proves it
however many words were lost (`test_hardening_read.py::test_h3_*`, 30 register
times; `test_fourth_read.py::test_f_minor_a_late_daily_try_*`, tries up to
`300` seconds late with a purge just before). This holds while the computer is
awake and its clock agrees with the relay's within minutes; a computer that sleeps
through a try sends it when it wakes, and a registration the relay deleted
meanwhile is replaced at the phone's next launch, whose register tells the
computer again.

**After a `410`** the relay has deleted the registration; only the phone can make a
new one, and the computer cannot see it do so. So the computer also **holds** that
phone's pushes: it sends nothing else to it (no card, no Live Activity) until the
phone's word arrives or a `/v1/send` is answered `202`. The proving `clear`
goes through the hold. An unregister is never held. Reference:
`ComputerClient.held`.

### 4.2 `POST /v1/unregister` (phone or computer)

Empty body or `{}`. Deletes this pairing's registration and Live Activities. Cap 512
bytes. Answers `200` whether or not there was a registration to delete, and the
register limit of §4.1 does not apply to it. The limits every call shares still do,
and so does the relay's server: `429` (too many calls, or more than 8 at once, from
one internet address, with `Retry-After`), `408`, `503 busy` (with `Retry-After`), a
`503` that is not JSON, or `500`. So **the phone must call it again until it gets
`200`**: after `Retry-After`, and at the latest at its next launch; it keeps the
pairing's sender token until then (reference: `PhoneClient.unregister`,
`unregister_owed`, `launch`).

While an unregister is owed, the phone does not register that pairing, and why it unregistered
decides what can change that:

- **The computer's relay switch went off** (§6): when the computer reports the
  switch on again, that cancels the owed unregister, and the phone registers the
  pairing (reference: `PhoneClient.heard_switch`, `relay_off`, `relay_on`).
- **The person removed the computer, or signed out:** final. The owed unregister is
  never cancelled, the pairing never registers again, and the phone sends it no
  word (reference: `PhoneClient.remove`).
- **A new pairing with the same computer replaced it** (§2.9): final in the same
  way; only its token is kept, for this call (reference: `PhoneClient.retire`).

One case ends an owed unregister without a `200`: the computer answered
`"signed_out": true` (§2.8). The phone then deletes the token and calls no more.

The computer's one unregister when it signs a phone out (§2.8) is best effort.

### 4.3 `POST /v1/send` (computer)

`{"kind": "<card kind>", "c": "<sealed note>"}`. Kinds: `k-permission`,
`k-question`, `k-review`, `k-paused`, `k-stop`, `k-failed`, `k-plan`, `k-ship`,
`k-followup`, `k-account`, `k-move`, `k-finish` (alerts) and `clear`
(background). `k-finish` only opens: its note has no Yes or No, and the
computer refuses an answer sent under it. The kind is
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
`200` whether the answer said `proven`; send Live Activity addresses (§4.4);
unregister, until the relay answers `200` (§4.2), when the person removes a
computer from the app, signs out, or when the computer reports that its relay
switch is off (§6); register again only when it reports the switch on again. Open every note with the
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
3. Nothing is kept for later, with one exception: a push that would have gone
   while off is dropped, and turning the switch on again sends only new cards. The
   exception is the proving `clear` of §4.1: one that falls due while off is kept,
   not sent, and goes when the switch is on.
4. The switch is a **state**, not an event: every answer of the computer's own API
   to a paired phone (T-153) carries the switch as it is at that moment, `on` or
   `off`, and the phone acts on any difference from the value it last acted on,
   and on nothing else (reference: `PhoneClient.heard_switch`). A phone that was
   unreachable when the switch changed learns it at its next contact. On `off`
   the phone unregisters that pairing (§4.2: again until `200`) and then makes no
   relay call for it until it learns `on`. This is the
   phone's own request, and it removes the push address at once instead of after
   30 days.
5. While off, the phone gets notifications only while the app is open (the app
   shows this as one line in Settings › Notifications).

Turning the switch back on: the computer sets "needs proving" for every pairing,
due at once (§4.1); each phone learns `on` at its next contact and registers again.
For each phone this cancels an unregister still owed for switching off (§4.2); the
register's answer says `proven: false` (the relay deleted the registration), so the
phone's word makes the computer send its proving `clear` (§4.1). A computer the
person removed from the phone stays removed: its owed unregister is never
cancelled, and switching on registers nothing for it.

`tests/unit/relay/test_off_switch.py` holds the reference client to points 1–3:
with the switch off it calls no transport at all, the switch is read on every
call, and nothing sent while off is delivered later. T-153 **must** carry an
equivalent test for the real sender (the ticket's acceptance line "Turning the
relay off on the computer stops every request to it").
