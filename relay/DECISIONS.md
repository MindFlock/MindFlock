# Security decisions in the push relay

T-152, 2026-12-24. Each entry: what was decided, why, and what was turned down.
Where a decision is held by a test, the test is named.

## Who can read a push

**D1. End-to-end encryption from the computer to the phone; the relay holds no key.**
Why: OD-69 says the relay "carries encrypted notes and sees only a push address, the
kind of card and the time". The relay forwards a sealed blob and checks only its shape.
Rejected: (a) TLS to the relay and plaintext inside, trusting the operator: that is
exactly what the owner ruled out; (b) the relay re-encrypting for the phone: it would
have to hold the phone's key.

**D2. Key agreement: X25519 between key pairs the phone and the computer each make at
pairing, then HKDF-SHA256.** Why: only public keys cross the pairing channel, so a
party that can read the pairing traffic but not change it (the shared link's tunnel
terminates TLS at a third party; the tailnet is encrypted) learns nothing. CryptoKit
offers X25519 (`Curve25519.KeyAgreement`) and HKDF on the iOS versions the app supports
(iOS 17 and later, OD-74; not re-checked against Apple's pages here). Rejected:
(a) the phone sends a random symmetric key at pairing: anyone who can read the pairing
traffic gets it; (b) HPKE: CryptoKit has it on recent iOS, but the repo's Python stack
has no HPKE without a new dependency, and HPKE's authenticated mode buys nothing here
over static-static X25519 between two parties who already met at pairing; (c) reusing
the peer identity's Ed25519 key: a signing key, and the spike showed phones need a
separate P-256 key for TLS anyway (`notes/iphone-spikes.md` spike 3).

**D3. A fresh key pair per pairing on both ends, not one per computer.** Why: signing
one phone out deletes exactly its keys; a leak of one pairing's secret exposes no other
phone. The QR may still carry one computer key per QR screen (CONTRACT.md §2.6): two
phones from the same screen get different secrets because their halves differ.

**D4. AES-256-GCM with a random 96-bit nonce, a version byte, and an AAD that names the
kind or field.** Why: AES-GCM is in CryptoKit and `cryptography`, and is the cipher the
spike notes already counted for export compliance (`notes/iphone-spikes.md` item 11:
encryption within Apple's OS, exempt). The AAD stops a relay from moving a blob to
another kind (which would put a "Push" button on a question) or from a Live Activity
into an alert. `test_e2e.py::test_blob_cannot_be_moved_to_another_kind_or_field`.
Random nonces are safe: one pairing sends far fewer than 2^32 notes. Rejected:
ChaCha20-Poly1305 (equally good; AES-GCM matches the export-compliance note);
deterministic or counter nonces (a counter needs state that survives restarts on both
ends; a reused nonce breaks GCM).

**D5. Padding to one of four sizes, and the relay refuses any other.** Why: without it
the relay would see each note's exact length, which leaks headline length. With it the
relay sees one of 256/512/1024/2048. The relay checking the size also catches a client
that forgot to seal (plain text is not padded and has no version byte).
`test_e2e.py::test_blob_shape_check_is_strict`, `test_relay_api.py::test_blob_must_be_padded_and_sealed_shape`.
Rejected: one fixed size (2048 for every card wastes Apple's 4 KB and the phone's
battery on nothing); no padding.

**D6. A relay cannot forge a readable push, and cannot replay one.** Forging needs the
pairing's key (D1, D4). Replay: each note carries a random `mid`, `iat` and `exp`; the
phone refuses a seen `mid`, an expired note, or one from more than 5 minutes in the
future. `test_e2e.py::test_phone_inbox_refuses_replay_expired_future_and_wrong_kind`.
What a relay operator (or a thief of Apple's key) *can* still do: send a push that
shows the relay's fixed alert, or drop pushes. Hiding a note that will not open needs
Apple's filtering entitlement (APPLE.md); the owner may apply for it.

**D7. The badge count and the thread id travel only inside the sealed note.** Why: a
badge in `aps` would tell the relay how many cards wait; a thread id would tell it which
pushes belong to one session. The service extension sets both after opening the note
(Apple declares them settable, APPLE.md [H]). Rejected: `aps.badge`, `aps.thread-id`,
`apns-collapse-id` (all readable by the relay and linkable).

**D8. The card kind is visible, as the spec allows, and becomes the notification's
category.** Why: SPEC §11.1 and OD-69 allow the kind; putting it in `aps.category` lets
iOS attach the card's own buttons even if the extension runs late. The kind comes from a
fixed list (config) and anything else is refused, so the field cannot carry text.
`test_relay_api.py::test_kind_must_be_on_the_list`. Rejected: hiding the kind too (the
extension can set the category itself): more private, and a later version can do it
without changing the relay's storage, but it would leave a timed-out extension with no
buttons; kept for a later decision.

**D9. The relay's alert words are fixed in the relay** ("MindFlock" / "A session needs
you"). Why: Apple runs the service extension only for a push with an alert (APPLE.md
[E]); the words must be there, and must not come from the computer. Shown only if the
extension fails or times out.

## Who can send to a phone

**D10. The sender token: a 256-bit secret derived from the pairing, presented as a
bearer token; the relay stores only its SHA-256.** Why: both ends derive it with no
extra exchange; nobody without the pairing can send to that phone through the relay
(256 bits cannot be guessed); a copy of the relay's database does not let anyone send
(only hashes); a fast hash is right for a uniformly random 256-bit secret (no password
to stretch). The lookup is by the hash, so the relay never compares secrets byte by
byte. Rejected: (a) per-request signatures with a computer key registered by the phone
(no gain while TLS protects the token in transit and logs never hold it, and more for
T-153 and the app to get right); (b) an account or API key per computer at the relay
(the relay would learn who owns which computer); (c) the relay issuing the token (it
would need to be carried back through the phone).

**D11. The registration is keyed by the token's hash, and the phone registers with the
same token.** Why: the relay never needs a separate id, and every call names its
registration by proving it knows the token. The computer can also unregister (it signs
phones out). Known gap, accepted: someone who learns a phone's Apple push address could
register it under their own token and send fixed alerts to it. Apple push addresses are
known only to the phone, Apple and the relay, and such pushes cannot show readable text
(D6). Rejected for 1.0: proving the phone owns the address with a challenge push (Apple
does not guarantee delivery of background pushes, APPLE.md [G], so registration would
fail at random) and App Attest (a large addition for the app; listed as a later
hardening).

**D12. Strict request shapes.** Exact field sets, a fixed error vocabulary, no error or
response repeats input, unknown fields refused. Why: a careless client cannot attach a
`session` field that gets forwarded or logged.
`test_disclosure.py::test_planted_card_text_appears_nowhere` (careless requests refused
without echo). Built on Starlette alone so there are no generated docs routes and no
validation errors that echo input (FastAPI's do).

## Abuse limits

**D13. Rate limits: per registration (30 burst, 1 per 2 s), per source address (120
burst, 2/s, any call), and a tighter one for register/unregister/activity-token (20
burst, 1/min).** Why: one computer cannot flood its phone or the relay; one address
cannot fill the database. IPv6 addresses are cut to /64 so a host cannot dodge the
limit by changing its last bits. `test_relay_api.py::test_rate_limit_*`. Rejected: a
shared rate-limit store (Redis): one instance is enough for this load, and a second
service holding addresses would undo D15.

**D14. Size limits on every body** (1024 bytes register, 512 small calls, 4096 sends;
streamed bodies are cut at the cap too), and a cap on registrations (500 000) and Live
Activities per registration (8). `test_relay_api.py::test_body_size_limits`,
`test_capacity_refuses_new_registrations_only`, `test_activity_tokens_are_capped_per_registration`.

**D15. Network addresses are never stored.** The rate-limit tables are keyed by an HMAC
of the address under a key made at each start, and entries are dropped an hour after
their last use (every bucket refills well within the hour, so forgetting loses nothing:
`test_relay_api.py::test_forgetting_after_an_hour_loses_no_limit`). Uvicorn's access log
is off; httpx is held to WARNING because it logs Apple URLs, which hold push addresses.
`test_disclosure.py::test_network_addresses_are_kept_only_scrambled_and_forgotten_in_an_hour`,
`test_with_the_relays_logging_no_line_holds_an_address_or_token`.

## Apple's side

**D16. Apple behind an interface (`ApnsSender`) with a fake; the real client is tested
over an httpx mock transport.** Why: no test can reach Apple; the real client's exact
URL, headers and JWT are still checked. `test_apns.py`.

**D17. Dead addresses.** 410 (`Unregistered`, `ExpiredToken`) and 400 `BadDeviceToken`
delete every registration with that address, unless it was registered again after
Apple's 410 timestamp. 400 `DeviceTokenNotForTopic` does **not** delete: a relay set up
with the wrong bundle id would otherwise wipe every phone. Deleting is always safe to
undo: the phone registers again at its next launch.

**D18. No retries and no queue in the relay.** A failed push answers 502/429 at once;
the computer drops it (the card is still on the computer). Why: a queue would hold
blobs, push addresses and times longer than the paragraph says.

**D19. The provider token is renewed at 40 minutes, and after `ExpiredProviderToken`
only if it is at least 20 minutes old.** Apple: no more than once every 20 minutes, no
less than once every 60 (APPLE.md). `test_apns.py::test_provider_token_*`,
`test_expired_provider_token_retries_once_only_when_allowed`.

## Keeping data

**D20. Store only what the paragraph lists.** No creation date, no address, no kind, no
blob. SQLite with `secure_delete` so deleted rows are overwritten in the file.
`test_disclosure.py::test_what_is_stored_is_exactly_what_the_paragraph_lists`.

**D21. Retention: 30 days without use for a registration, 24 hours for a Live
Activity's address, logs 14 days (operator setting), no database backups.** Why: phones
register again at every launch, so nothing is lost by deleting, and a backup would keep
deleted phones' data. `test_relay_api.py::test_retention_deletes_unused_registrations_and_old_activities`.

**D22. Deleting one phone's data**: the phone unregisters (Settings in the app), or the
operator deletes by the push id the app shows (`forget --push-id`, at least 16 hex so a
typo cannot match many). `test_relay_api.py::test_operator_forget_by_push_id`.

## The relay's packaging

**D23. Its own small project (`relay/pyproject.toml`): Starlette, uvicorn,
`cryptography`, httpx with HTTP/2.** Why: the main `mindflock` install does not grow
(the relay is not in its wheel); everything but `h2` is already in the repo's dev and
web sets, so the tests run in the main environment and CI picks them up with no change.
Rejected: a group in the main `pyproject.toml` (it would make the relay look like part
of the app install); `aioapns`/PyJWT (two more dependencies for what is 40 lines with
`cryptography`); FastAPI (D12).

**D24. One instance, SQLite on a persistent volume.** Why: pushes are small and rare;
one process keeps rate limits in memory (D13, D15) and the data in one file the operator
can delete. Rejected: a managed database (another party holding push addresses; backups
by default, against D21).

## The computer's off switch

**D25. "Off" means no request of any kind and no queue**, read at each call
(CONTRACT.md §6). The phone then unregisters itself once. Why: OD-69's off switch must
be plainly true, and a deletion request from the phone is better for the person than a
push address left for 30 days. The switch is T-153's to build; the reference client and
`test_off_switch.py` define it.
