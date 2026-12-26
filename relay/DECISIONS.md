# Security decisions in the push relay

T-152, 2026-12-24. Each entry: what was decided, why, and what was turned down.
Where a decision is held by a test, the test is named. D26–D30 and the changes to
D2, D4–D6, D11, D13, D15, D17 and D21 came from the second security read
(`tests/unit/relay/test_second_read.py`). D31–D35 and the changes to D11, D13,
D14, D17, D26 and D29 came from the lead's pre-deploy findings
(`tests/unit/relay/test_pre_deploy.py`, contract version 3). D36 and the changes to
D13, D15, D17, D26 and D31–D34 came from the independent read of that hardening
(`tests/unit/relay/test_third_read.py`). D37–D43 and the changes to D13, D15, D20,
D33 and D36 came from the lead's review of the hardening
(`tests/unit/relay/test_lead_review.py`). D44–D50 and the changes to D20, D33, D37,
D39 and D40 came from the independent read of that review's fixes
(`tests/unit/relay/test_hardening_read.py`). D51 and the changes to D44–D47 came
from the fourth read (`tests/unit/relay/test_fourth_read.py`). D52 came with the
server half of the pairing code (`tests/unit/test_pair_qr_secret.py`).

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
terminates TLS at a third party; the tailnet is encrypted) learns nothing. A party
that can change it is stopped by D28. CryptoKit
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
phone. The computer makes its key pair when the pair request arrives (CONTRACT.md
§2.3), so two phones from the same QR screen get different keys.

**D4. AES-256-GCM with a random 96-bit nonce, a version byte, and an AAD that names the
kind or field.** Why: AES-GCM is in CryptoKit and `cryptography`, and is the cipher the
spike notes already counted for export compliance (`notes/iphone-spikes.md` item 11:
encryption within Apple's OS, exempt). The AAD stops a relay from moving a blob to
another kind (which would put a "Push" button on a question), from a Live Activity
into an alert, or from one Live Activity to another (the state's AAD names the
activity, D27). `test_e2e.py::test_blob_cannot_be_moved_to_another_kind_or_field`,
`test_m5_a_state_cannot_be_moved_to_another_activity`.
Random nonces are safe: one pairing sends far fewer than 2^32 notes. Rejected:
ChaCha20-Poly1305 (equally good; AES-GCM matches the export-compliance note);
deterministic or counter nonces (a counter needs state that survives restarts on both
ends; a reused nonce breaks GCM).

**D5. Padding to fixed sizes, and the relay refuses any other.** Why: without it
the relay would see each note's exact length, which leaks headline length. With it the
relay sees one of four sizes for a notification (256/512/1024/2048) and one of three
for each Live Activity blob (256/512/1024, so a start's two blobs fit Apple's 4 KB). The relay checking the size also catches a client
that forgot to seal (plain text is not padded and has no version byte).
`test_e2e.py::test_blob_shape_check_is_strict`, `test_relay_api.py::test_blob_must_be_padded_and_sealed_shape`.
Rejected: one fixed size (2048 for every card wastes Apple's 4 KB and the phone's
battery on nothing); no padding.

**D6. A relay cannot forge a readable push; it cannot get a notification shown twice,
or an old Live Activity state shown over a newer one.** Forging needs the pairing's
key (D1, D4). Notifications: each note carries a random `mid`, `iat` and `exp`; the
phone refuses a seen `mid` (kept in the app group, since the service extension is a
new process per push), an expired note, or one from more than 5 minutes in the
future. `test_e2e.py::test_phone_inbox_refuses_replay_expired_future_and_wrong_kind`,
`test_second_read.py::test_minor_the_seen_set_is_shared_storage_not_one_process`.
Live Activities: a seen-id rule cannot work in a widget that opens the same state on
every redraw, so a relay *can* re-send an older state or an old start; the phone then
draws the newest state it has (D27), so the replay changes nothing on screen. What a
relay operator (or a thief of Apple's key) *can* still do: send a push that shows the
relay's fixed alert, drop or delay pushes, or end a Live Activity early (Apple acts on
the push's own `event`; the phone still shows the last state the computer sealed). Hiding a note that will not open needs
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
(D6). Such a registration never makes the real phone's registrations go away (D17), it
holds one of the 32 places for that address (D13), and however many registrations hold
the address, pushes to it share one send limit (D34). Rejected for 1.0: proving the
phone owns the address with a challenge push (Apple does not guarantee delivery of
background pushes, APPLE.md [G], so registration would fail at random) and App Attest
(a large addition for the app; listed as a later hardening).

**D12. Strict request shapes.** Exact field sets, a fixed error vocabulary, no error or
response repeats input, unknown fields refused. Why: a careless client cannot attach a
`session` field that gets forwarded or logged.
`test_disclosure.py::test_planted_card_text_appears_nowhere` (careless requests refused
without echo). Built on Starlette alone so there are no generated docs routes and no
validation errors that echo input (FastAPI's do).

## Abuse limits

**D13. Rate limits and junk registrations.** Per registration (30 burst, 1 per 2 s),
per push address (60 burst, 1 per 2 s, D34), per source address (120 burst, 2/s, any
call, and at most 8 requests in progress at once, D32), a tighter one for
register and activity-token (20 burst, 1/min; not unregister, D40), and, for every start of an
unproven registration's day, one bucket per source (10 burst, 10 a day) and then one
bucket for all callers together (1000 burst, 1/s).
IPv6 addresses are cut to /48 (a site is usually given a /48 or /56, so it cannot
dodge the limit by moving between its 65 536 /64s); IPv4 to the single address.
Anyone can register a well-formed random token, so the table is protected by how
long junk lives rather than by who may register. The rule, as built:

- A registration is **proven** while Apple has accepted a notification for the push
  address and environment it holds (`store.touch` matches all three, D31); a Live
  Activity push proves nothing (it reaches another address).
- An **unproven** registration is deleted a day (`unproven_ttl`, 86 400 s) after its
  day started, and its day never restarts: registering again, with the same address,
  a new address or the other environment, leaves `updated_at` where it was
  (`store.upsert`).
- A day starts only when a sender token the relay has not seen registers, or a proven
  registration registers a new address or environment (it is then unproven again).
  **Each start takes one token from its source's bucket, then one from the global
  bucket** (`app.h_register`); a refusal leaves a proven registration on its old
  address. When the global bucket refuses, or the table is full (`503 full`), the
  source's token is given back: no day started, so it is not the source's to spend
  (D41). The bound below counts only global takes, which a refund does not touch.
- So every unproven row alive at a moment had its day start within the last 86 400 s,
  each start was a distinct take from one bucket, and the bucket gives at most
  burst + rate × 86 400 takes in any 86 400 s: **at most 1000 + 1 × 86 400 = 87 400
  unproven rows, whatever the attacker does**, under a fifth of the 500 000 cap.
  Proven rows need push addresses Apple accepts, at most 32 registrations each, so
  filling the remaining 412 600 needs about 12 900 real push addresses.

Before this fix (the lead's reviewer, #582) a new push address reset an unproven
row's day and only an unknown token took from the global bucket: one source could
keep about 1440 rows a day alive by moving each to a new address before its day
ended, so about 350 sources could hold the whole cap. The test attacks the rule
instead of checking the arithmetic: 30 sources with every per-source and per-send
limit opened wide, over eight simulated days with the hourly clean-up, register new
tokens, move every row to a fresh address every six hours, and launder half of them
through one real phone they own (register it, get a push accepted, move to junk);
with a bucket of 10 and 20 a day, the bound is 10 + 20 + 32 = 62 and the table peaks
at 45, while the attacker was given 165 rows in all
(`test_pre_deploy.py::test_pd1_many_sources_rotating_addresses_stay_under_the_bound`).
Measured on the same test: with the old clock rule the table reaches 115 and keeps
growing; with the clock rule but without the charge on a proven row's move, 95.
The global bucket is never forgotten (the other tables forget an entry idle an hour,
D15): it names no caller, and forgetting it would hand out a fresh burst after every
idle hour. With the defaults that changed nothing (1000 tokens refill in 1000 s, inside
the hour), but the bound must not depend on that ratio; the test above, whose bucket
refills in 12 hours, fails if the bucket is forgotten.
**The global bucket is a lever, so each source has a bucket for day starts that is
taken first** (`source_new_registration_*`: 10 at once, then 10 a day, per IPv4
address or IPv6 /48). Without it (the independent read): a source could register 20 at
once and then 1 a minute, about 1440 a day, against a global refill of 86 400 a day, so
50 sources emptied the 1000 burst and about 60 kept the bucket empty.
What holding sign-up shut costs now: emptying the burst takes 1000 / 10 = 100
sources; keeping it empty takes the whole refill, 86 400 / 10 = **8640 sources (IPv4
addresses or IPv6 /48s) at it every day**. Fewer sources only slow it: N sources take
10 × N a day, so 1000 sources leave 76 400 of the 86 400 to everyone else. IPv6 makes
sources cheap for anyone who holds a large block: a /36 holds 4096 /48s (40 960 a day,
under half the refill), a /35 holds 8192 (nearly all of it), a /32 holds 65 536 (all of
it), so whoever controls an IPv6 /35 or more can still hold sign-up shut. Grouping
IPv6 more coarsely for this bucket would put a whole provider's customers behind one
bucket.
Why 10 a day: a start is a new pairing (one per computer), a registration the relay
deleted and the phone makes again, or a proven phone moving to a new push address.
A household behind one address pairing two phones with four computers in one evening
is 8 starts; a refusal carries `Retry-After` and the phone registers again at its next
launch. A busy shared address (carrier-grade NAT, or a mobile carrier's /48) can see
more than 10 new pairings in a day; the rest wait for the bucket. Registering again
with an unchanged address starts no day and costs nothing.
Why its entries are kept a day: forgetting an entry refills it, so a bucket forgotten
after an hour idle would give every source a fresh 10 each hour (240 a day, and 360
sources to drain sign-up). An entry is kept until its bucket is full again (burst /
rate = 86 400 s, `Relay.per_source_new`) and swept the minute after; the paragraph says
so ("or about a day after a phone last registered from it").
`test_third_read.py::test_f1_sixty_sources_cannot_drain_sign_up_for_everyone`,
`test_f1_a_sources_entry_is_kept_until_its_bucket_is_full_again`.
Who an emptied global bucket still hits: new pairings; a phone whose registration was
deleted (after Apple's 410, or an unproven one a day after it was registered) and that
registers again, since the relay then sees a new registration; and a proven phone whose
push address Apple changed, which stays on its old address, with its computer's pushes
going there, until a register gets through, or until Apple answers 410 for the old
address and the row is deleted (it is then in the group before). A phone whose
registration stands and whose address has not changed keeps working, which is the
trade for no 30-day outage. When a rate-limit table is full the least recently used
entry goes, so losing a busy caller's state needs more than 100 000 other networks
active since its last call.
`test_relay_api.py::test_rate_limit_*`, `test_second_read.py::test_m3_*`,
`test_pre_deploy.py::test_pd1_*`.
Rejected: a per-source bucket that is safe to forget after an hour (its burst at most
its hourly rate): 2 at once and 2 an hour makes draining cost 3600 / 2 = 1800 sources
and lets a household pair only two computers at once; 10 an hour would be 360 sources;
a shared rate-limit store (Redis): one instance is enough for this load,
and a second service holding addresses would undo D15; /64 for IPv6 (one /48
customer has 65 536 of them); a challenge push at registration (D11); charging every
address change, unproven ones too, to the global bucket (not needed for the bound,
since an unproven day never restarts, and it would let one busy attacker slow every
phone whose address Apple changes on its first day).

**D14. Size limits on every body** (1024 bytes register, 512 small calls, 4096 sends;
streamed bodies are cut at the cap too), 2 seconds to send a body (408 after, D32),
at most 256 requests at once (uvicorn answers 503 past it), at most 8 of them from
one source (D32), and caps on registrations
(500 000), registrations per push address (32) and Live Activities per registration
(8). `test_relay_api.py::test_body_size_limits`,
`test_capacity_refuses_new_registrations_only`, `test_activity_tokens_are_capped_per_registration`,
`test_second_read.py::test_minor_every_post_route_enforces_its_cap`,
`test_minor_a_slow_body_is_cut_off`, `test_m1_serve_options_carry_the_trusted_proxy_and_a_concurrency_cap`.

**D15. Network addresses are never stored.** The rate-limit tables are keyed by an HMAC
of the address under a key made at each start (the count of a source's requests in
progress too, D32, and that entry goes as soon as the count is zero), and entries are
dropped an hour after their last use by a sweep that runs every minute, all on a monotonic clock (D38) (every bucket but
one refills well within the hour, so forgetting loses nothing; the per-source bucket for
day starts keeps an entry until it is full again, a day, D13:
`test_relay_api.py::test_forgetting_after_an_hour_loses_no_limit`,
`test_second_read.py::test_minor_rate_limit_tables_are_swept_every_minute`). Uvicorn's access log
is off; httpx is held to WARNING because it logs Apple URLs, which hold push addresses.
`test_disclosure.py::test_network_addresses_are_kept_only_scrambled_and_forgotten_in_an_hour`,
`test_with_the_relays_logging_no_line_holds_an_address_or_token`.

## Apple's side

**D16. Apple behind an interface (`ApnsSender`) with a fake; the real client is tested
over an httpx mock transport.** Why: no test can reach Apple; the real client's exact
URL, headers and JWT are still checked. `test_apns.py`.

**D17. Dead addresses, and nobody deletes another person's registration.** 410
(`Unregistered`, `ExpiredToken`) deletes every registration holding that address **in
the same environment**, unless it was registered again after Apple's 410 timestamp:
one phone paired with several computers loses them all at once, as it should. 400
`BadDeviceToken` deletes **only the registration that sent**: anyone who knows a
phone's address can register it as `development` and send, and Apple's sandbox then
answers BadDeviceToken for a production address; before this fix that deleted the
real owner's registration. Stated, not changed: an unproven registration's
`updated_at` is when it was first registered and never moves (D13), so one that
registered again after Apple's 410 timestamp is still deleted; the phone's next
register makes it anew, at the cost of a day start (`store.gone_device`,
`test_third_read.py::test_f6_*`). Keeping the last register time for unproven rows
would need another stored column for a narrow race. Dead Live Activity start and activity addresses are
cleared only on the registration that sent. Development builds are refused unless the
operator turns them on (`MFR_ALLOW_DEVELOPMENT=1`). Every deletion or proof after a
push applies only if the registration still holds the address and environment the push
went to (D31). 400 `DeviceTokenNotForTopic` does
**not** delete: a relay set up with the wrong bundle id would otherwise wipe every
phone. Deleting is always safe to undo: the phone registers again at its next launch.
`test_second_read.py::test_m4_*`.

**D18. No retries and no queue in the relay.** A failed push answers 502/429 at once;
the computer drops it (the card is still on the computer). Why: a queue would hold
blobs, push addresses and times longer than the paragraph says.

**D19. The provider token is renewed at 40 minutes, and after `ExpiredProviderToken`
only if it is at least 20 minutes old.** Apple: no more than once every 20 minutes, no
less than once every 60 (APPLE.md). `test_apns.py::test_provider_token_*`,
`test_expired_provider_token_retries_once_only_when_allowed`.

## Keeping data

**D20. Store only what the paragraph lists.** No creation date, no address, no kind, no
blob. SQLite with `secure_delete` so deleted rows are overwritten in the file, a
VACUUM within a minute for the copies `secure_delete` does not reach (D44), and no
copy left in its other files (D37).
`test_disclosure.py::test_what_is_stored_is_exactly_what_the_paragraph_lists`.

**D21. Retention: 30 days without use for a registration, a day for one that never
carried a notification (D13), 24 hours for a Live Activity's address, log files 14
days, no database backups.** Why: phones register again at every launch, so nothing is
lost by deleting, and a backup would keep deleted phones' data. The relay deletes its
own log files (one per UTC day, `logfiles.py`) instead of trusting the host's rotation,
which for Docker's default driver is by size, not age. The clean-up loop logs an error
by its type and keeps going, so one failing run cannot stop the 30-day promise.
`test_relay_api.py::test_retention_deletes_unused_registrations_and_old_activities`,
`test_disclosure.py::test_log_files_are_deleted_after_14_days`,
`test_second_read.py::test_minor_the_maintenance_loop_survives_an_error`.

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

## From the second security read

**D26. The caller's address comes only from a proxy the operator names.** uvicorn
believes X-Forwarded-For only from `MFR_FORWARDED_ALLOW_IPS` (default `127.0.0.1`).
The relay refuses to start with `*`, with an entry that touches a range embedding all
of IPv4 (NAT64 `64:ff9b::/96` and `64:ff9b:1::/48`, 6to4 `2002::/16`, Teredo
`2001::/32`: a short prefix there covers every IPv4 caller, and no proxy connects from
them), or with a list whose entries together cover more than one /8 of public IPv4
(2^24 addresses) or one /24 of public IPv6 (2^104; real proxy ranges are /29 to /32),
counting IPv4-mapped IPv6 as IPv4 and leaving out loopback, private, CGNAT, link-local
and ULA ranges (no caller on the internet connects from them). The reason, in uvicorn
0.58.0 (the version `relay/uv.lock` pins; `_TrustedHosts.get_trusted_client_address` in
`uvicorn/middleware/proxy_headers.py`, read here): from a trusted peer it walks
X-Forwarded-For from the right and takes the first entry that is not itself trusted,
and the leftmost only with `*` or when every entry is trusted. A proxy that appends
leaves everything left of the caller's own address to the caller, so a caller whose
address is inside a trusted range has it skipped and the address it wrote believed: a
new address per request. `0.0.0.0/1,128.0.0.0/1` is every IPv4 address in two entries.
`test_third_read.py::test_f8_uvicorn_believes_the_first_untrusted_entry_from_the_right`
runs this against the uvicorn of the test environment (0.51.0, from the app's own
lock; its `proxy_headers.py` was not compared line by line with 0.58.0's). An entry
that is not an IP address or network is refused too: uvicorn 0.58.0 keeps it as a
literal that matches no address (`_TrustedHosts.__init__`, `trusted_literals`), so the
proxy would silently not be trusted; a network with host bits set (`10.0.0.1/8`) is
such an entry, because uvicorn parses with `ip_network(strict)`.
A real proxy is one machine or one provider's published ranges, far under either
limit (`test_pre_deploy.py::test_pd7_proxy_lists_of_real_size_are_accepted`). A request from a private address that still
carries X-Forwarded-For is logged once as a warning (without either address): it
means the proxy is not trusted and every caller shares its limits, as with Caddy
reaching a container through Docker's bridge. The documented deployment runs the
container on the host's network, listening on 127.0.0.1, so Caddy arrives from
127.0.0.1. `serve` listens on 127.0.0.1 unless told otherwise. `test_second_read.py::test_m1_*`,
`test_m2_forwarded_allow_ips_star_is_refused`,
`test_pre_deploy.py::test_pd7_trusted_proxy_lists_that_cover_too_much_are_refused`.
Rejected: reading a platform's own client-address header (one more setting to get
wrong; no platform is chosen yet); refusing any public range at all (a platform's
published proxy ranges are public).

**D27. A Live Activity state is bound to its activity, its event and an order.** The
state's AAD names the activity id; the state carries the id, the event and `seq`
(0 at the start, +1 per state, kept on disk by the computer); the phone draws the
newest state it has opened for that activity (kept in the app group) and the end once
it has one, and the app ends a push-started activity whose id it already knows.
Contract version 2. `test_e2e.py::test_m5_*`. Rejected: putting the event in the AAD
(the widget does not see the push's event, so it could not build it); a seen-id rule
(breaks redraws); a time instead of a counter (a computer clock that steps back would
hide new states).

**D28. Pairing binds both public keys to a secret only the QR carries.** The phone
sends an HMAC of its key under the QR's 32-byte push secret; the computer answers with
an HMAC of both keys; both checks are a **must** (CONTRACT.md §2.6). The secret never
crosses a network, so a party that can alter the pairing traffic cannot swap either
key. `test_e2e.py::test_m6_*`. Rejected: only a fingerprint of the computer's key in
the QR (it leaves the phone's key open to a swap, and needs the computer's key before
the request); reusing the pair code (it travels in the pair request, so whoever swaps
the key also has it). Open: someone who can read the QR and alter the traffic, or a
second phone paired from the same QR screen.

**D29. After Apple answers 403, nothing goes to that environment for 60 seconds.** A
refused provider token or key fails every push to that host the same way; the relay
answers 502 at once (logged `apple=held`) instead of hammering Apple, and tries again
after the minute. One breaker per environment: a team-scoped key is for Sandbox or
Production (APPLE.md, "Keys per environment"), so a development push refused by the
sandbox must not stop every production push.
`test_second_read.py::test_minor_apple_403_opens_a_short_breaker`,
`test_pre_deploy.py::test_pd5_a_403_from_one_environment_does_not_hold_the_other`.

**D30. Small strictness fixes.** Every pattern is matched with `fullmatch` (`$` with
`match` let a trailing newline into a stored push address); a parser that recurses too
deep answers `bad_json`, not 500; the Apple key read from `MFR_APNS_KEY` (visible in
`docker inspect` and `/proc`) logs a startup warning that names the file setting.
`test_second_read.py::test_minor_*`.

## From the lead's pre-deploy findings

**D31. What Apple answered applies only to the address it was sent to.** A send reads
the registration, then waits for Apple; meanwhile the phone may register a new address
or environment. Proving (`store.touch`) and deleting after `BadDeviceToken`
(`store.delete_if`) both match `reg_key`, `device_token` and `env` as the push used
them, and a dead start address is cleared only in that environment. Before, both were
keyed by `reg_key` alone: a phone that registered again mid-flight lost its new
registration to the old one's `BadDeviceToken`, and anyone with one real phone could
send to it, move the registration to a junk address while the push was with Apple, and
have the junk row marked proven (kept 30 days instead of one, against D13). 410 was
already matched by address and environment (`gone_device`).
`test_pre_deploy.py::test_pd2_*` (a new address, and the same address in the other
environment). The answer follows the same rule: `410 gone` only when the sender's
registration was deleted. When it survives Apple's answer (it moved meanwhile, it
registered again after Apple's 410 timestamp, or only a Live Activity address died) the
answer is `502 apple`, drop this push; before, `410` made the computer stop sending
until the phone's next launch although nothing was deleted
(`test_third_read.py::test_f3_*`). Live Activity rows follow the same rule: a move to a
new address or environment deletes the registration's Live Activities (`store.upsert`:
their addresses belong to the old install or environment), and after Apple takes an
update or an end, `touch_activity` and `delete_activity` match the address the push
went to, so a newer one the phone sent meanwhile stays; a dead activity address is
cleared only while the registration is in that environment (`test_f5_*`).

**D32. Slow bodies cannot hold the relay's request slots, if only the proxy can reach
it.** A caller has 2 seconds to send its body (at most 4096 bytes); one source (IPv4
/32, IPv6 /48) may have at most 8 requests in progress, and the 9th is answered 429
with `Retry-After: 1` before any body is read. The count is kept per HMAC of the source
(D15) and removed when it falls to zero, however the request ends (an error, a
cancellation, a client that hangs up: `test_third_read.py::test_in_flight_*`), so
nothing about a caller stays in memory after its last request ends. The proxy in front
must buffer request bodies (OPERATIONS.md §3: Caddy's `request_buffers`, which per
Caddy's `reverse_proxy` documentation "read[s] up to <size> amount of bytes from the
request body into a buffer before sending it upstream"), so a slow client holds the
proxy's connection, not one of the relay's 256. With buffering on, a real request's body
arrives at once, so 2 seconds loses nothing. Before, 10 seconds and no per-source cap
let one caller hold all 256 slots by sending bodies slowly.
`test_pre_deploy.py::test_pd4_*`, `test_second_read.py::test_minor_a_slow_body_is_cut_off`.
Both limits rest on the proxy, and **the relay's port must be reachable from nothing
but the proxy** (OPERATIONS.md §3, for every option). Two cases, read in uvicorn 0.58.0
(the version `relay/uv.lock` pins; the image installs no `httptools`, so uvicorn uses
`protocols/http/h11_impl.py`):
- *No buffering proxy.* 8 slots per source and 2 seconds per body: each source's
  burst of 120 calls holds its 8 slots for about 30 s, then its 2 calls a second × 2 s
  hold 4; so 32 sources hold all 256 slots for half a minute, and 64 sources (IPv4
  addresses or IPv6 /48s) hold them for as long as they keep going.
- *Connections that send nothing.* uvicorn answers 503 once its open connections *or*
  its running requests reach `limit_concurrency` (`h11_impl.py` lines 236–239), so a
  connection counts from the moment it opens. It sets no timer on a connection before
  its first response: the keep-alive timer is armed only in `on_response_complete`
  (line 332), and `limit_connection_max_age` only decides keep-alive after a response
  (line 257). 256 connections that never send a byte make it answer 503 to everyone
  for as long as they stay open, and the relay's own limits never see them, since
  they start only when a request reaches the app. uvicorn 0.58.0 has no setting that
  bounds this (its `Config` parameters, read in `config.py`, include no timeout before
  the first request). A proxy opens a connection to the relay only to forward a
  request, so behind one this cannot happen; reachable directly, it can.
Rejected: a lower cap (a computer sends a few pushes at once, and many phones can share
one carrier-grade NAT address); reading the body in the proxy only (a self-hoster may
run another proxy; the relay keeps its own bound).

**D33. The retention purge runs in short batches in a worker thread, and requests run
between them.** `store.purge_batch` is one transaction: `BEGIN IMMEDIATE`, a `SELECT`
of at most 500 registrations past their window (`Limits.purge_batch`; the
`registrations_age` index on `(used_at, updated_at)` serves it), one `DELETE` of their
Live Activities and one of them, one `DELETE` of at most 500 Live Activities past their
own window (`activities_updated` index), then `COMMIT` (the store's connection uses
`isolation_level=None`, with which Python's `sqlite3` "no transactions are implicitly
opened at all", so the explicit `BEGIN`/`COMMIT` is the one transaction). The hourly
loop runs batch after batch, each with `asyncio.to_thread`, so the event loop keeps
accepting connections, reading bodies and answering health checks. The store has one
connection behind one lock, so a request that touched the database while a batch held
it would block the loop on that lock: instead every handler awaits `Relay.settled()`
after its last `await` and before its store calls, which waits on the running batch
without blocking, and nothing between that and the store calls yields. After each
batch the loop lets every waiting request run its store calls (each does them in one
step) before it starts the next, so **no request waits for more than one batch**.
Measured on the build laptop (WSL2, a disk other work shares), a 487 400-row file
database with 87 400 expired rows: a batch of 500 took a median of 20–45 ms and at most
40–110 ms in most runs; in runs while other work used the disk, single batches took
0.6–1.8 s, which is SQLite's `fsync` at `COMMIT` (with `synchronous = NORMAL` the tail
shrank, so the disk, not the batch, sets it; a register's own commit waits for the same
`fsync`). The whole purge took 3.5–12 s in batches against 1.3 s as one transaction,
which every request used to wait for in full (`test_third_read.py::test_f13_*`, on a
file database through `maintain_async`). Those numbers were taken with WAL. Since D37
the database uses the rollback journal; measured again on the same laptop, same
487 400 rows, batches of 500: a median of 53–75 ms and at most 88–128 ms per batch,
9.4–12.8 s in all, against 38–39 ms, at most 97 ms (one run had a single 2.5 s
batch) and 7.0–11.3 s with WAL in the same runs. Each commit now syncs the journal
and the database file, so a batch costs about half as much again; still no request
waits for more than one batch. Deleted rows are independent, a registration
goes with its Live Activities in one batch, and an orphaned Live Activity still goes
`activity_ttl` after its last update. Log files are pruned in a thread after the
batches, holding nothing back. The operator's `purge` command runs the same batches, so
it holds SQLite's write lock one batch at a time and a request waits on it for one
batch at most, or gets `503 busy` after the relay's 0.2-second busy timeout (D48).
Since D44 a VACUUM runs the same way, after the purge and at the minute's tick
after any deletion, so **no request waits longer than one batch or one VACUUM**:
measured VACUUM times are in D44 (17–20 ms at 5 000 registrations, up to 3.8 s at
the largest allowed table).
Rejected: one transaction for the whole purge (every request waited behind it, 1.3 s
on the laptop and more under load); a second connection for the purge (an in-memory
test database is one per connection, and a write from a handler would still wait on
SQLite's lock inside the loop); `synchronous = NORMAL` (shorter batches, but a power
cut could undo a committed unregister).
`store.upsert` relies on SQLite evaluating every `SET` expression from the row as it
was ("all scalar expressions are evaluated before any assignments are made",
sqlite.org/lang_update.html).

**D34. A send limit per push address, with a small reserve per registration.** Up to
32 registrations may hold one push address (D13), each with its own send bucket, so one
phone could be sent 32 times the per-registration rate, and someone who registered a
known address under their own tokens (D11) could add to it. Every send (notification or
Live Activity) also takes from a bucket for the address it goes to and its environment:
60 burst, 1 per 2 s. When that bucket is empty the send may still go on a reserve of
the sending registration's own: 10 burst, 1 a minute (`address_reserve_*`). Without the
reserve (the independent read), one registration of a stranger who holds a victim's
push address could send at 1 per 2 s and keep the address's bucket empty, and the
victim's real computer got 429 for every note; the stranger's row also becomes proven
from Apple's answers, so "proven" does not tell the two apart, and the reserve is
given to every registration (a new real pairing must get its first note through too).
What a flood of one address costs the phone now: the address's 60 and 1 per 2 s, plus
10 and 1 a minute for each registration that holds it, at most 32 (32 a minute): about
1 a second at most, against 16 a second if each registration's own send bucket counted.
The phone's real computer always has its reserve, so its notes still go, at least one a
minute after a burst of 10. `test_third_read.py::test_f4_*`.
The bucket's key is an HMAC of the environment and address under a key made at each
start and never written, so the table holds no push address in any form a reader of
the process's memory could match without that key, and an entry idle an hour is
dropped by the minute sweep, like every other bucket (D15). Nothing about it is
logged. `test_pre_deploy.py::test_pd6_registrations_sharing_a_push_address_share_its_send_limit`.
Rejected: keying by SHA-256 of the address (anyone holding an address could find its
entry); a lower rate (a phone paired with several busy computers); letting a
registration past the address's bucket on its own send bucket (30 burst, 1 per 2 s: 32
of them are the spam this limit is for); the reserve only for proven registrations
(the stranger's are proven too, and a new real pairing would be shut out).

**D35. The QR's push secret is part of the key derivation (contract version 3).** The
HKDF info is `label ‖ computer_public ‖ phone_public ‖ push_secret`. D28's checks are a
**must** for T-151, but an implementation that skips them must fail closed rather than
let a key swap through: whoever swapped a public key knows the X25519 result for that
key and every public key, but not the 32 random bytes only the QR carries, so cannot
compute HKDF-Expand's HMAC-SHA256 output over an info that holds them, and the two
honest ends end up with different keys, so no note opens and the relay refuses the
sender token. This rests on SHA-256 as a hash (an attacker who knows the HMAC key must
still guess 256 bits of its input), not on HMAC's keyed-PRF property; the push secret
is uniformly random and as long as the hash. A pairing with no push secret cannot
derive push keys at all, which matches CONTRACT.md §2.6.6. Changed with it: `v` is 3
in every message, and the phone refuses any other. Not changed, because the design did
not need it: the salt, the HKDF labels, every AAD and proof label (they still read
`mindflock-push/v2|…` and name their own layout), and the blob's version byte.
`test_pre_deploy.py::test_pd7_a_skipped_key_check_fails_closed`,
`test_pd7_derive_needs_the_qr_secret`, `test_pd7_contract_version_3_refuses_version_2_messages`,
`test_e2e.py::test_vectors_recomputed_without_e2e` (every vector rebuilt with plain
`hmac`/`hashlib` and the `cryptography` primitives, never `e2e.py`).
Rejected: putting the secret in the salt or the input keying material (equally sound,
and arguably cleaner, since HKDF-Extract then keys HMAC with a secret; the lead asked
for the info, and either way every implementation changes once); renaming the AAD
prefix to `v3` (every T-151/T-157 constant would change for no gain, since keys from
version 2 cannot open version 3 notes anyway).

## From the independent read of the hardening

**D36. The pair request and response carry the contract version, and a mismatch is
refused in plain words** (CONTRACT.md §2.7: `"push_contract": 3`; reference
`e2e.accept_pair_request`, `accept_pair_response`). A version 2 end and a version 3
end use the same proof labels, so their proofs pass; their keys then differ (version 3
puts the QR's secret in the HKDF info, D35), so the computer's sends get `404
not_registered` and the phone sees nothing, with no error anywhere. Each end now checks
the other's `push_contract` before the proofs and sets up no push on a missing or
different value, saying the two use different versions and the older one needs an
update. One end that checks is enough: a version 2 end ignores the field, the version 3
end refuses. A mismatch is told apart from a bad proof (the lead's review): the
reference raises `e2e.ContractMismatch` (a kind of `E2EError`) for a version
mismatch, which means pair without push, and every other `E2EError` of the pairing
checks means refuse the whole pairing (CONTRACT.md §2.6.3, §2.6.5, §2.7); before,
both raised the same error and both docstrings said "set up no push", so a forged
key would have read as an old version. Not in the proof's MAC, and checked before
the proof: so removing `push_contract` in transit turns "refuse the whole pairing"
into "pair without push". Someone who can change the pairing traffic, swaps a key
and removes the field gets a pairing without notifications and the version message
instead of a refused pairing; they get no push key, since no push is set up.
Accepted: it costs the warning a refused pairing would have given, not a key.
`test_lead_review.py::test_r2_*`.
Still contract version 3, not 4: nothing has shipped, version 3 was written the same
day, and no implementation of it exists outside this reference code (T-151, T-153 and
T-157 are not built). The field exists to tell versions apart that exist; an end
written to the earlier text of version 3, without the field, is refused as version 2
(a plain refusal, never the silent failure). Moving to 4 would change `v` in every
message and every vector for no end that could tell the difference.
`test_third_read.py::test_f9_*`, `test_e2e.py::test_vectors_recomputed_without_e2e`.

## From the lead's review of the hardening

**D37. No copy of deleted data in any of SQLite's files, and the files are the
relay's own.** Corrected by the independent read (D44): `secure_delete` does not
reach every copy inside the database file. SQLite can leave an old copy of a row in
a page's unused space when it rebalances pages, and deleting the row later does not
overwrite that copy; the r4 tests deleted one row or every row and could not see
it. So "no copy" now holds from the first VACUUM after the deletion, within about a
minute (D44), not at the deletion. Before (the lead's review, reproduced): with `journal_mode = WAL` a
deleted push address stayed readable in `relay.db-wal` until a checkpoint, and the
database, its WAL and its shared-memory file were created 0644. Now:
- **Rollback journal, not WAL** (`PRAGMA journal_mode = DELETE`, set at every
  start). SQLite's documentation, read 2026-12-24: in WAL mode "the checkpoint does
  not normally truncate the WAL file (unless the journal_size_limit pragma is set)"
  (wal.html §6), and the WAL holds the old copies of pages that readers pull from
  (§2.2); `SQLITE_CHECKPOINT_TRUNCATE` "blocks (calls the busy-handler callback)
  until all readers are reading from the database file only" and returns
  `SQLITE_BUSY` if they do not (c3ref/wal_checkpoint_v2.html), and it truncates the
  file only "just prior to a successful return". So a checkpoint after each deletion
  would leave the data whenever a reader (the operator's `stats` or `forget`, a
  backup tool) holds the WAL, and every deleting path would need it: unregister,
  `forget`, the purge, Apple's 410 and 400, a move to a new address, a dead start
  or Live Activity address. With the rollback journal, the journal holds old pages
  only while a write runs: in `DELETE` mode deleting it "is the instant where the
  transaction commits" (atomiccommit.html §3.11), and a writer waits for readers'
  SHARED locks before it may write the database file (lockingv3.html §3, §5), so a
  reader delays a deletion (up to Python's 5-second busy timeout) and cannot keep
  it. "PRAGMA journal_mode=WAL is persistent" (wal.html §3.3), so a database once
  made with WAL is turned back at start, and the relay refuses to start if that
  fails (another process has the file open).
- **`secure_delete = ON`, not `FAST`** (not enough alone: D44). pragma.html: "When
  secure_delete is on, SQLite overwrites deleted content with zeros"; `FAST` overwrites only where that
  adds no I/O and leaves traces on free-list pages (pragma.html, read through a
  summary of that section, not verbatim). Measured here: 400 rows inserted and
  deleted, 23 pages on the free list; with `OFF` 382 of the 400 push addresses were
  still in the file, with `FAST` 231, with `ON` none
  (`test_lead_review.py::test_r4_freed_pages_inside_the_database_are_zeroed`).
- The shared-memory file "contains no persistent content" (tempfiles.html §2.3),
  and none is made without WAL.
- **Modes.** `main()` sets `umask 0o077` before anything else, so every file the
  relay creates is its user's only, and `Store` creates the database file 0600 (or
  takes group and other access off one that exists). SQLite gives the journal the
  database file's mode: seen in the test (0600 under umask 022), not found in
  SQLite's documentation, so the umask is what the promise rests on.
Held by `test_lead_review.py::test_r4_*` (the bytes of every `relay.db*` file
searched for the push address, the start address, a Live Activity address and the
check value after an unregister, the purge, the operator's `forget`, Apple's 410 and
a move to a new address, with the relay's connection still open and after it closes;
and a reader holding a read transaction through an unregister), `test_r5_*`, and,
for the copies a rebalance leaves, `test_hardening_read.py::test_h1_*` (thousands of
mixed rows, half deleted).
What this does not reach: copies below SQLite, such as disk blocks a deleted
journal used, a copy-on-write file system's old blocks, or a host's disk snapshots;
OPERATIONS.md asks for no backups or snapshots (§7). Cost: D33.
Rejected: WAL with a `TRUNCATE` checkpoint after each deletion (above);
`journal_mode = PERSIST` (it keeps the journal file and zeroes only its header,
tempfiles.html §2.1, so old pages could stay in it); `secure_delete = FAST`.

**D38. Rate limits run on a monotonic clock; what is stored stays wall clock.**
Before (the lead's review): every bucket used `time.time`, so a clock stepped back
two hours put the global sign-up bucket 7200 tokens short and blocked sign-ups for
about 1.7 hours, and a step forward refilled every bucket at once. Now `Relay` takes
two clocks: `monotonic` (`time.monotonic`) runs every bucket and their sweep, and
`clock` (`time.time`) gives what is stored and sent to Apple.
`test_lead_review.py::test_r9_*`. A step in the wall clock still moves what is kept
by wall time, by the size of the step: stepped forward, registrations, Live
Activity addresses and log files reach their age early and go early (a phone then
registers again at its next launch); stepped back, they are kept that much longer,
so "at the latest after 30 days" and "after 14 days" hold only on a host whose
clock is right (OPERATIONS.md §3 asks for a synced clock). Apple's expiry time on
each push and the comparison with Apple's 410 time (`store.gone_device`) use the
wall clock too. Rejected: storing monotonic times (they restart at every boot).

**D39. After a 410 the computer holds the phone's pushes until the phone says it
registered, and proves the new registration** (the daily try changed in D45: a
timer's `clear`, not the next card; the word carries `proven`, not "fresh"). Before (the lead's review): the computer stopped "until
it registers again", but it cannot see a phone register with the relay, and the only
word from the phone was a **should** for new pairings, so after one 410 a phone
could get nothing until it was paired again. Now (CONTRACT.md §4.1): the phone
**must** tell each computer after every register answered `200`, and again at its
next contact if it could not reach it; the computer, told, ends the hold and sends
one `clear` when the register was fresh or its last push was answered `404` or
`410` (the relay holds a new, unproven registration then, D13); and the computer
tries one push a day while held, so a lost word heals within a day. A try answered
`202` ends the hold; anything else holds another day. Held by
`test_lead_review.py::test_r1_*` on a fake clock, through the relay in memory, and
`test_hardening_read.py::test_h2_*`, `test_h3_*`.
Rejected: a relay route that says whether a registration exists (a new route for
what one push a day already learns); trying every hour (24 times the calls for a
rare case, against a phone that is most likely gone).

**D40. Unregister always gets through the register limit, and the phone calls it
until 200.** Before (the lead's review): unregister took from the register bucket
(20, then 1 a minute), so a phone that had just registered could get `429` for its
deletion while the contract said "always 200", and its address stayed up to 30 days.
Now it takes nothing from that bucket; the limits every call shares (120 at once,
then 2 a second, and 8 in progress, per source) still apply, and the relay's server
can still answer `408` or `503`, so CONTRACT.md §4.2 says what those answers are
and that the phone keeps the sender token and calls again, after `Retry-After` or
at its next launch, until it gets `200`. `test_lead_review.py::test_r7_*`. Rejected:
no limit at all on unregister (one that deletes a row is a write transaction that
syncs the disk and makes the next minute's tick VACUUM, D44, so an unlimited route
would let anyone with sender tokens of live registrations keep the disk busy; one
that matches no row writes nothing, measured: the file's bytes and SQLite's change
counter do not move and no journal is made,
`test_hardening_read.py::test_h_minor_an_unregister_that_matches_nothing_writes_nothing`,
but it still takes the write lock for a moment). Corrected by the independent read:
this used to say every unregister syncs the disk.

**D41. A sign-up refused for everyone gives the source its token back.** Before
(the lead's review): a register refused by the global bucket or by `503 full` had
already spent its source's own day token, so a household behind one address lost
its 10 sign-ups to a flood it had no part in. Now `h_register` gives the source's
token back (`Buckets.refund`) when the global bucket or `full` refuses. A refund
cannot add to the allowance: it runs in the same request as its own take, with no
`await` between (so no other request can spend or refill in between), at most once,
capped at the burst, and it never makes an entry (a missing entry was full already).
So a source still starts at most its burst at once and its rate after:
`test_r8_a_global_refusal_refunds_the_sources_day_token_exactly` signs up 3 with a
burst of 3 across two global refusals, and the 4th is refused by the source's own
bucket. The global token a `full` took stays spent, so the global bucket still
bounds how often the table is counted; while the table is full nobody signs up
anyway. `test_lead_review.py::test_r8_*`.

**D42. The documented proxy writes no log.** The lead's reviewer flagged, without
checking, that Caddy may log the caller's address on errors even with no `log`
directive. Caddy's documentation, read 2026-12-24: "there is always a default log
named `default`" and "By default, all messages go to all configured logs"
(caddyserver.com/docs/logging); access logs emit "`ERROR` for responses with a
`5xx` status" and carry `remote_ip` and `client_ip`, with the `Authorization`
header logged as `REDACTED` (caddyfile/directives/log); with the official service
file "Caddy's output will be redirected to `journalctl`" (docs/running). Not
confirmed by the documentation: whether Caddy logs a failed request (an upstream it
cannot reach, a 502) when no `log` directive is set, under which logger, and with
which fields; what TLS handshake errors log; and whether anything Caddy prints
bypasses its logging configuration. So the documented Caddyfile sets
`log default { output discard }` (an `output` of `discard` is "No output",
caddyfile/directives/log), which by the routing rule above leaves no Caddy message
anywhere, and OPERATIONS.md §3 and §5.4 say what is lost (certificate errors), how
to check the journal after a deliberate 502, and that turning the log on again for
a fault can keep callers' addresses in the journal. "It never writes it down" stays
true of the documented deployment on that basis; the unconfirmed points are named
in OPERATIONS.md. `test_lead_review.py::test_r6_*` holds the Caddyfile.

**D43. Small fixes.** `store.gone_device` and `store.delete` are one transaction
each (`test_r10_gone_device_is_one_transaction`): before, `gone_device` chose the
rows and deleted them one by one in separate transactions, so a register in between
could be lost to a verdict that came before it. Two log prunes that meet (a day's
first line and the hourly clean-up) no longer fail on a file the other removed
(`test_r10_two_prunes_meeting_do_not_fail`). A caller that hangs up before its body
arrives is logged `status=499` (nobody is left to read an answer), not as a `500`
error with its exception type (`test_r10_a_caller_hanging_up_mid_body_is_not_logged_as_a_bug`;
before, seen by reading, now run). `contract/vectors.toml` holds a Live Activity
attributes blob too (`test_e2e.py::test_vectors_recomputed_without_e2e`,
`test_the_vectors_open_with_the_reference_code`).

## From the independent read of the lead's fixes

The read of 80f862182 (seven majors, three minors, four notes on the tests). Every
finding was reproduced in a test before it was fixed:
`tests/unit/relay/test_hardening_read.py` (h1 … h7, the minors), and all but one of
its tests fail on 80f862182 (the `forget` case of
`test_h1_the_operators_purge_and_forget_vacuum_before_they_return`, where ten single
forgets happen to leave no copy; its `purge` case fails there).

**D44. A deleted row leaves the database file within a minute: a VACUUM**
(amended by the fourth read: VACUUMs spaced by their duration, `dirty` at every
start, a VACUUM at a normal stop; see the end of this file). Before
(the read, reproduced): with `secure_delete = ON` and the rollback journal, deleting
half of 2 000 mixed rows (push addresses of 32, 64 or 100 bytes, start and Live
Activity addresses) left deleted push addresses, start and Live Activity addresses or
check values readable in `relay.db` in 4 of 5 seeds by the purge and in 4 of 5 by
single deletes; deleting rows in a regular pattern left none, which fits SQLite
leaving an old copy of a row in a page's unused space when it rebalances pages
(inferred; not found in SQLite's documentation). A VACUUM after the deletions left
none in every run. Now:
- The store marks itself `dirty` on any write that removes or replaces a push
  address, a start or Live Activity address or a registration (unregister, Apple's
  410 or 400, a dead start or Live Activity address, a move to a new address, a Live
  Activity's end or new address, the purge, `forget`); a register of the same
  addresses, a touch or a Live Activity update does not.
- The relay's maintenance loop runs `VACUUM` at its next tick when `dirty` (every
  60 seconds, `Limits.sweep_every`), and after every hourly purge, in a worker thread
  with requests held exactly as a purge batch is (D33); `dirty` is cleared only when
  the VACUUM finishes. The operator's `purge` and `forget` VACUUM before they return
  (and fail with a message naming the new `vacuum` command if something holds the
  file).
- **How long a deleted address can remain in the file:** until the first VACUUM
  that finishes after the deletion: with nothing else holding the database, at most
  60 seconds plus that VACUUM's own time after the deletion (the tick may also be
  late by however long the hourly purge before it takes). If another process holds
  the database at a tick, the VACUUM fails, is logged `event=vacuum
  error=OperationalError`, and is tried at the next tick.
- **Measured** on the build laptop (WSL2, a disk other work shares), one VACUUM
  after one delete: 5 000 registrations with 5 000 Live Activities (3.3 MB):
  17–20 ms; 50 000 and 50 000 (33 MB): 0.15–0.18 s; 500 000 registrations, the most
  allowed (`max_registrations`), with 500 000 Live Activities (334 MB): 1.9–3.8 s.
  Not measured: the largest possible file, 500 000 registrations with 8 Live
  Activities each (about 1.5 GB by extrapolation, so roughly 10–17 s by the same
  rate).
- Cost: requests that need the database wait for a VACUUM, so **no request waits
  longer than one purge batch or one VACUUM** (D33): a few tens of milliseconds at a
  realistic size, up to about 4 s once a minute at the most allowed registrations.
  Each VACUUM rewrites the whole file, so at the largest size that is about 330 MB
  of writes a minute while deletions keep coming; at a realistic size a few MB.
  VACUUM's temporary copy goes to SQLite's temporary directory and holds only live
  rows; the rollback journal holds the old pages, unused space included, while the
  VACUUM runs and is deleted when it commits (D37's limit below SQLite applies).
- The paragraph's "A push address is deleted when Apple says it no longer works,
  and at the latest after 30 days without use" stays as it is: the row is deleted
  at that moment and is never used again, and its last bytes leave the file within
  the minute; WHAT-THE-RELAY-SEES.md says so in its table.
`test_hardening_read.py::test_h1_*`.
Rejected: a VACUUM in every deleting request (17 ms at a realistic size, but up to
4 s at the largest, once for every unregister and every 410, which anyone holding a
live sender token could trigger); only after the hourly purge (simple, but a deleted
address could stay an hour); storing each address encrypted under a key derived from
the sender token, which the relay sees on every call but never stores (stolen files
would hold nothing usable, deleted or not, but every lookup by push address, Apple's
410 for all of a phone's registrations and the 32-per-address cap, would need a
second, keyed index, which is more code and a bigger change to the stored columns
the paragraph lists); `auto_vacuum` (it moves free pages, not the unused space inside
pages).

**D45. The register answer says whether the registration is proven, and the
computer proves it on a timer** (amended by the fourth read: "needs proving" from
pairing and switching on, never cleared by the word, a try every 23 hours, a stop
after 30 quiet days; see the end of this file). Before (the read, reproduced): the computer sent
its proving `clear` only when the phone's word was "fresh" (a new address) or its own
last push had been answered `404` or `410`. So a registration made again with the
same address after switching the relay off and on, or after another computer's `410`
deleted it (one phone, two computers), was never proven and was deleted a day later;
a proving `clear` that failed (502, 429, 503, a network error, the switch off) was
never tried again; a Live Activity answered `202` ended a hold and the "missing"
mark, though it proves nothing; and the daily try was "the next card", so a phone
that registered just after a try, with its word lost, saw its registration deleted
before the next card came. Now (CONTRACT.md §4.1): the register answer carries
`"proven"`; the phone passes it on with its word; the computer keeps "needs proving"
on disk and clears it only on a `/v1/send` answered `202`; a timer sends the proving
`clear` at once on `proven: false`, `600` seconds (or `Retry-After`) after a failed
try, and exactly a day after a `404 not_registered` or `410`, then daily. A day after
the last try is never later than the deletion of any registration made since that
try, so the first try after a register finds it
(`test_h3_a_daily_clear_finds_any_row_registered_since_the_last_try`, 30 register
times on a fake clock with the relay's purge run first at every step, words lost).
The lead's settled rule (one push a day after a `410`) is kept, as a timer; a `404`
now arms the same timer, since it means the same to the relay (no registration).
Cost: a pairing whose phone never registers again gets one `clear` a day for as long
as the computer keeps the pairing; a proving `clear` that keeps failing is tried
every 10 minutes. Still contract version 3: an added field in an answer only the
phone reads, and the phone is not built (CONTRACT.md "Versions").
`test_hardening_read.py::test_h2_*`, `test_h3_*`.
Rejected: halving the try to 12 hours (the lead settled one a day, and the timer
makes a day enough); "fresh" kept beside `proven` (only the relay knows whether a
registration is proven; the phone's guess was what failed).

**D46. Every pair answer means one thing** (CONTRACT.md §2.7's table; amended by
the fourth read: a refused pairing is `403 pair_refused`, and "no push" beside a key
is told to the computer). Before (the
read): an answer carrying only `push_contract` after the computer saw another version
read as a forged pairing on the phone; if only the phone saw a mismatch, nothing told
the computer to drop the key it made; a pairing by typed code read as "version 2,
update the older one". Now the answer is "with push", an explicit "no push"
(`{"push_contract": 3, "push": "none"}`) or no push field at all; both ends check in a
fixed order (no push secret first, then the version, then the no-push form, then the
proof); the phone tells the computer "no push" when the computer made a key it will
not use; the table says when each end deletes its keys and the secret.
`e2e.computer_pair`, `e2e.phone_pair`; `test_hardening_read.py::test_h4_*` (every
row). Accepted: whoever can change the pairing traffic can answer "no push" and get
a pairing without notifications instead of a refused one (as D36 already accepted
for removing `push_contract`); they still get no key.

**D47. Switching the relay on again cancels an owed unregister; removing a computer
is final** (amended by the fourth read: the switch is a state reported at every
contact). Before (the read): CONTRACT.md §4.2 said a phone owing an unregister does
not register that pairing again, §6 said each phone registers again when the switch
goes on, and `PhoneClient.register` succeeded with an unregister owed, so the next
launch's owed unregister deleted the live registration. Now `relay_on` cancels an
unregister owed for switching off and registers; `remove` is final: its unregister
is never cancelled and `register` refuses (sends nothing) while any unregister is
owed or the switch is off. `test_hardening_read.py::test_h5_*`.

**D48. Another process holding the database: 0.2 seconds, then `503 busy`; a
delivered push stays delivered.** Before (the read, reproduced for the lock errors):
Python's default busy timeout is 5 seconds, and the store's calls run on the event
loop, so an operator's `sqlite3` shell or a backup tool holding the file stalled every
request for 5 seconds and then answered an undocumented `500`, even after Apple had
accepted the push. Now the relay's connection waits at most `store.BUSY_TIMEOUT`
(0.2 s) and a lock error is answered `503 {"error": "busy"}` with `Retry-After: 5`
(CONTRACT.md §4). After Apple accepted a push, the store writes that follow (the
proof, a Live Activity's update or end) go through `after_delivery`: a lock error
there leaves the answer `202` and the write owed in memory (at most 10 000), tried at
every minute's tick. A register answered `busy` gives its source's day token back
(D41's rule: no day started), `test_h6_a_busy_database_gives_back_the_sources_day_token`.
A busy timeout still blocks the event loop for up to 0.2 s per
store call; that is the new longest stall while another process holds the file. The
operator's commands wait up to 5 s (`store.CLI_BUSY_TIMEOUT`). OPERATIONS.md §7 says
nothing needs backing up and not to open the database while the relay runs.
`test_hardening_read.py::test_h6_*`. Rejected: a longer timeout (every request
waits it); running store calls in threads (a larger change, and requests would still
wait for the lock); losing the owed writes being impossible (they are in memory: a
restart forgets them, and the computer's next `clear` proves the registration).

**D49. A daily try with no answer counts as a try.** Before (the read, 3 of 3
probed): a network error during the hold's daily try left its day where it was, so
every card tried again, and two cards at once both went. Now the try is the timer's
`clear`, scheduled `600` seconds ahead before the call, so a lost answer is tried
again once 10 minutes later and a second sender meanwhile finds nothing due; cards
never try during a hold. CONTRACT.md §4.1 defines "no answer".
`test_hardening_read.py::test_h_minor_a_daily_try_with_no_answer_is_tried_once_later`.

**D50. Apple's 403 breaker and the token's age run on the monotonic clock.** Before
(the read, by reading; it predates the lead's review): both used the wall clock, so a
clock stepped back two hours just after a 403 held that environment about two hours
instead of 60 seconds, and delayed the token's renewal by as much. Now `HttpApns` and
`TokenCache` take `monotonic` for both; only the token's `iat`, which Apple checks,
is wall time. `test_hardening_read.py::test_h7_*`.

Also from this read: a WAL database another process holds open now fails start-up
with the relay's own message, not a raw `OperationalError`
(`test_h_minor_a_wal_database_held_open_elsewhere_gives_the_plain_error`); and three
tests that proved less than they claimed were fixed:
`test_lead_review.py::test_r4_a_database_left_in_wal_mode_is_turned_back` now leaves
a real `-wal` file behind before the store opens it; the single-row and all-rows r4
tests are joined by `test_h1_*` (thousands of mixed rows, half deleted);
`test_r1_the_contract_…`, which only matched text, is gone (the r1, h2 and h3 tests
hold the behaviour), and `test_r6` now checks the Caddyfile's blocks, not one line of
text (it still does not run Caddy).

## From the fourth read

The read of d82abe449 (no blocker, five majors, three minors). Every finding was
reproduced in a test before it was fixed: `tests/unit/relay/test_fourth_read.py`
(f1 … f5, the minors). The lead settled the rules (no feature added; the simplest
rule two people cannot read two ways).

**D44, amended. VACUUM spacing, a restart, a stop.** Before (the read, probed):
`dirty` lived only in memory, so a restart before the tick (or a crash mid-VACUUM)
left deleted data in `relay.db` for good, 3 of 3 runs; `gone_start_token` never set
it; and one address sending a new Live Activity token every minute caused 1 379
VACUUMs in 1 380 minutes, which at the largest size would hold requests 2–4 s each
minute. Now:
- `Store.dirty` starts `True` for a file database, so the first tick after every
  start VACUUMs; `gone_start_token` marks it like every other removal
  (`test_f5_*`).
- The relay's own VACUUMs are spaced: the next starts no sooner than
  `max(60 s, 20 × the last one's duration)` after the last one started, and never
  waits more than an hour for the spacing (`app.VACUUM_GAP_FACTOR`, `_MIN`,
  `_MAX`). So VACUUM holds requests at most a twentieth of the time, whoever triggers it.
  The operator's `purge`, `forget` and `vacuum` are not spaced.
- **How long a deleted address can remain in the file:** until the first VACUUM
  that starts after the deletion and finishes: with nothing else holding the file,
  at most the spacing plus one VACUUM's time. At a realistic size (5 000
  registrations, 17–20 ms each) the spacing is 60 s, so still about a minute; at
  50 000 (0.15–0.18 s) also 60 s; at the most allowed registrations (1.9–3.8 s)
  up to 76 s; an hour only if one VACUUM took 3 minutes or more, which no measured
  size comes near.
- A normal stop (the server's shutdown) runs an owed VACUUM when the last one took
  at most `STOP_VACUUM_MAX` (5 s, half of Docker's 10 s from its stop signal to its
  kill). A VACUUM killed midway leaves the file as it was (the read: intact in 3 of
  3), and the next start does it.
`test_fourth_read.py::test_f5_*`, `test_f_minor_vacuums_are_spaced_*`,
`test_f_minor_a_live_activity_churn_*`, `test_f_minor_a_normal_stop_*`.

**D45, amended. "Needs proving" is cleared only by a `202`, and set from the
start.** Before (the read, probed): the word `proven: true` cleared "needs proving",
so a stale word arriving after a `410` stopped every `clear` (none in 3 days); and
nothing set it at pairing, so a lost first word left the registration to be deleted
a day later. Now (CONTRACT.md §4.1): it is set at pairing, at switching on (both
due at once), by `proven: false` and by a `404` or `410`; only a `/v1/send`
answered `202` clears it; the word ends a hold and restarts the 30 days, nothing
more. The daily try is every `82 800` seconds (23 hours), sent at or at most `300`
seconds after it is due, so two tries are at most 23 h 5 min apart, 55 minutes
inside the relay's day for an unproven registration: a try `60` s late (the read's
probe, which missed registrations 1 s and 30 s after the previous try) and one
`300` s late, each with a purge just before, find them. Tries stop 30 days after the
last `202` or word, and the next word starts them again. One `clear` too many is
harmless (the lead). `test_fourth_read.py::test_f1_*`,
`test_f_minor_a_late_daily_try_*`. Rejected: a try every 12 hours (twice the
`clear`s for the same margin the 23 hours already gives).

**D46, amended. A refused pairing has one answer; "no push" beside a key is told.**
Before (the read, probed): `computer_pair` returned an empty answer for a refused
pairing, which, sent as a normal response, the phone read as "older version" and
paired without push while the computer had refused everything; and a no-push answer
with a key beside it told the computer nothing, so it kept a key nobody uses. Now a
refused pairing is HTTP `403` with exactly `{"error": "pair_refused"}`, no session,
credential or key created, and the phone reads the status before any field; a
no-push answer with a key beside it makes the phone tell the computer "no push".
`test_fourth_read.py::test_f2_*`, `test_f_minor_no_push_beside_a_key_*`.

**D47, amended. The switch is a state.** Before (the read): "the computer tells the
phones" left open whether a phone that missed "on" ever heard it again, and §6.3's
"nothing is kept for later" contradicted §4.1's proving `clear` kept due while off.
Now every answer of the computer's API to a phone carries the switch's current
value and the phone acts on any difference from what it last acted on
(`PhoneClient.heard_switch`); §6.3 names the due proving `clear` as the one thing
kept, not sent, while off. `test_fourth_read.py::test_f4_*`.

**D51. One pairing per phone on each computer; a reinstall starts clean.** Before
(the read): nothing retired an old pairing when the same phone paired again, so the
computer could send every card twice; and after a reinstall (iOS keeps Keychain
items, deletes the app group) one builder might revive a removed pairing from the
Keychain and another start clean, while the old pairing got a `clear` every day for
ever. Now (CONTRACT.md §2.9): the phone makes one random 16-byte id, keeps it in the
Keychain, and sends it only to the computer, in every pair request, inside the
phone's key proof (HMAC input `label ‖ phone public key ‖ phone uid`: fixed lengths,
no new primitive, so nobody on the way can change which pairing a new one
replaces, since the computer replaces by uid only where the proof was checked);
a pairing with push (row 9 of §2.7) with a uid the computer holds replaces the old
one (the old unregister sent once with the old token, nothing when the switch is
off; the old keys deleted; the old phone credential revoked; its tries end), and
in every other row nothing is replaced or revoked; a launch with
no app-group state deletes every push key and pairing left in the Keychain but
keeps the id. The relay never sees the id: the paragraph shown to users is
unchanged. `contract/vectors.toml` gains `phone_uid_hex` and its label; the
phone's proof and the request JSON change. `test_fourth_read.py::test_f3_*`.
Rejected: keeping the old unregister owed until `200` on the computer (the relay
deletes an unused registration after 30 days anyway, and the old pairing's keys
are deleted, so nothing uses it); the id outside the proof (anyone on the way could
make a pairing replace another phone's).

Amended in the last round before the push (the lead): (1) the phone keeps one
pairing per computer, by the computer's identity fingerprint, and drops the old
one (keys, token, any owed word or unregister; never registered again) when it
completes a new pairing with that computer in any row, or when the computer
answers `"signed_out": true` (CONTRACT.md §2.8, §2.9; `client.phone_paired`,
`PhoneClient.drop`, `signed_out`). Before, a re-paired phone kept registering the
old pairing's token at every launch. (2) The computer replaces by uid only in row
9: in rows 1–8 the request's uid was never checked by a proof, so honouring it
would let whoever carries the traffic make a pairing revoke another phone's; there
both pairings stay and the person signs the old one out in Settings › Your phone
(`e2e.ComputerPairing.phone_uid` is set in row 9 alone; `client.replace_pairing`
acts only on it). (3) The field is `phone_uid`, not `phone_id`: today's pair
answer already has a `phone_id`, the computer's record id for the phone. The
vectors are regenerated (`phone_uid_hex`, `labels.phone_uid`; the phone's proof and
`pair_request_push_json` change with the label). (4) The phone retires
the old pairing: its keys go at once, and its unregister is owed until the relay
answers `200`, with the token kept for that alone (`PhoneClient.retire`). Sending it
only once was tried first: outside row 9 the computer's own pushes keep the old
registration in use, so after one lost call it never lapsed (the reader saw it alive
after 60 days), and iOS may show the relay's fixed text for each note the phone
cannot open. (5) It retires only when the computer's signed hello proves the
identity for the address it paired with: a fingerprint is public, and a made-up QR
naming a real computer's could otherwise make a phone give that computer up. Without
the proof both pairings stay. `test_fourth_read.py::test_f6_*`.

**D52. The push secret is the third segment of the pairing link's fragment.** Before:
"in the fragment, or in a payload only the app reads", which two builders could place
differently, and a rule that no web page may read the fragment, which the Camera path
breaks: the Camera app opens the computer's `/pair` page, and that page hands the code
to the app. Now (CONTRACT.md §2.6.1): `/pair#<ticket>.<fingerprint>.<push secret>`,
the form the phone app reads. The computer adds the third segment only when the link
is `https` on its own address and the person asking is at the computer itself. Then the
page that sees the fragment came over TLS that ends on this computer, so the party the
secret guards against (whoever carries the traffic of a shared link or a tunnel) can
neither change that page nor read the QR's answer. In every other case the link stays
as it was and the phone pairs without push. The secret lives in memory with its
one-use ticket, so "a second phone from the same QR screen" (the wording of D3 and D28) no
longer happens: the next code has a new secret. Server half:
`backend/web/core/mobile_pair.py`, `tests/unit/test_pair_qr_secret.py`.
Still open: a reverse proxy on this computer that rewrites `Host` to a loopback name
and adds no forwarding header looks like the person at the computer, and so does a
program running here as the person; both can already mint a pairing code.
Rejected: the secret on every link, with the page trusted (over plain `http` or a
tunnel the page can be changed on the way); a second QR for the app alone (two codes
on one screen, and the Camera path would never set up push).
