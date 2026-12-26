# What the push relay sees

The paragraph below is meant to be used word for word: in the iPhone app (Settings ›
About, SPEC §11.1, OD-69) and in the docs. Its source is
`mindflock_relay/disclosure.py`; `tests/unit/relay/test_disclosure.py` fails if this
copy or the one in `docs/push-relay.md` differs from it by one character.

## The paragraph

Apple delivers notifications to an iPhone app only from a server that holds the app maker's key, and your computer cannot hold it. So MindFlock runs one small push relay between your computer and Apple. When you pair your phone, your computer and your phone make a key that only the two of them have. Your computer locks each notification with that key; the relay hands the locked note to Apple, and only your phone and your computer can open it. The relay never sees a session name, a headline, code, or anything else you or your agents wrote. It keeps your phone's push addresses from Apple (with a random label for each Live Activity), whether the app is a test build, a check value that lets it recognise calls from your computer (your key cannot be worked out from it), and when these were registered and last used. For each notification it sees the kind of card (such as "asks you" or "ready to review"), the time, and the locked note's size, rounded up to one of four sizes; for a Live Activity, whether it starts, updates or ends, and the size of each locked part, rounded up to one of three sizes. Its log has one line for each call: which call it was, the kind of card, the result, how long it took and the time, with no internet address, push address, label or check value, so no line points to your phone; the relay deletes its log files after 14 days. Like any server, it sees the internet address your computer and phone call from: it uses it only to limit how often one address can call and how many of its calls run at once, and to notice a proxy that is set up wrong; it never writes it down, and forgets it about an hour after its last call, or about a day after a phone last registered from it. Apple sees what the relay sends it. Your answers go straight from your phone to your computer, never through the relay. A push address is deleted when Apple says it no longer works, and at the latest after 30 days without use. The relay's code is published, so you can read it or run your own.

## Each sentence, and what holds it true

| Sentence | Held by | How |
|---|---|---|
| "a key that only the two of them have" | `e2e.derive`, `e2e.check_phone_key`, `e2e.check_computer_key`; CONTRACT.md §2 | X25519 between the phone's and the computer's own key pairs; only public keys cross the pairing, and both are bound to the QR's secret, which never crosses a network. `test_e2e.py::test_both_ends_derive_the_same_keys_and_pairings_differ`, `test_m6_a_swapped_phone_key_is_refused_by_the_computer`, `test_m6_a_swapped_computer_key_is_refused_by_the_phone`. The QR's secret is also part of the key derivation (contract version 3), so a pairing that skipped a check would fail closed: the swapper still cannot derive the keys, `test_pre_deploy.py::test_pd7_a_skipped_key_check_fails_closed`. The pairing itself is T-151's code, which **must** make both checks (CONTRACT.md §2.6) |
| "only your phone and your computer can open it" | `e2e.seal` / `open_sealed` | AES-256-GCM with the pairing's key, which only the two ends derive; the relay holds no key. A wrong key or one changed byte fails. `test_e2e.py::test_wrong_key_or_any_changed_byte_fails`, `test_blob_cannot_be_moved_to_another_kind_or_field` |
| "never sees a session name, a headline, code, or anything else" | the whole request path | `test_disclosure.py::test_planted_card_text_appears_nowhere`: planted session name, headline, code and computer name, absent from every request to the relay, every request to Apple (real client, mock wire), every log line at DEBUG, and the database file; raw and base64-decoded; with a positive control that the phone reads them |
| "It keeps … push addresses … a random label for each Live Activity … whether the app is a test build … a check value … when these were registered and last used" | `store.py` | `test_disclosure.py::test_what_is_stored_is_exactly_what_the_paragraph_lists` pins the columns: `reg_key` (SHA-256 of the sender token), `env`, `device_token`, `la_start_token`, `updated_at` (when the push address was registered; for a registration Apple has not yet accepted a notification for, when it was first registered, which registering again does not move), `used_at` (when Apple last accepted a notification for it, 0 until then); `activity_id` (32 random hex, CONTRACT.md §4.4), `token`, `updated_at` |
| "your key cannot be worked out from it" | `e2e.token_hash` | the check value is SHA-256 of the sender token, itself an HKDF output independent of the lock key |
| "the kind of card … the time … size, rounded up to one of four sizes … starts, updates or ends … each locked part, rounded up to one of three sizes" | `app.py` `h_send`, `h_activity_send`; `e2e.blob_shape_ok` | a request has only `kind` (from a fixed list), `c`, and for Live Activities `event`, the random `activity_id` and, at the start, `a`; unknown fields refused; a notification blob whose padded size is not 256/512/1024/2048, or a Live Activity blob not 256/512/1024, is refused. `test_relay_api.py::test_unknown_or_missing_fields_are_refused`, `test_kind_must_be_on_the_list`, `test_blob_must_be_padded_and_sealed_shape`, `test_live_activity_validation`; `test_disclosure.py::test_numbers_in_the_paragraph_match_the_code` |
| "Its log has one line for each call: which call it was, the kind of card, the result, how long it took and the time, with no internet address, push address, label or check value … deletes its log files after 14 days" | `app.py` `endpoint`, `logfiles.py`, `__main__.setup_logging` | the line is `event=<route> kind=<kind> status=<code> apple=<Apple's status> ms=<n>` after the time; `test_disclosure.py::test_with_the_relays_logging_no_line_holds_an_address_or_token` checks every line against that form and against the addresses, push addresses and token. `serve` writes daily files (`MFR_LOG_DIR`, default `logs` beside the database) and deletes those older than 14 days when a day's first line is written and in the hourly clean-up: `test_log_files_are_deleted_after_14_days`, `test_serve_logs_to_files_by_default`. With `MFR_LOG_DIR=-` (local trials, a startup warning) lines go to stderr and nothing deletes them |
| "uses it only to limit how often one address can call and how many of its calls run at once, and to notice a proxy that is set up wrong; it never writes it down, and forgets it about an hour after its last call, or about a day after a phone last registered from it" | `ratelimit.py`, `app.endpoint`, `app.Relay.check_proxy`, `app.maintenance_loop`, `__main__.setup_logging` | keyed by an HMAC of the address's network (IPv4 /32, IPv6 /48) under a key made at each start; an entry idle 3600 s is dropped by the sweep that runs every 60 s, except in the per-source bucket for new registrations, which only a register call that starts a registration's day touches and which keeps an entry 86 400 s after its last use, until it is full again (DECISIONS.md D13); the count of one network's requests in progress (at most 8) is dropped as soon as it is zero; `check_proxy` tests whether a request carrying X-Forwarded-For comes from a private address, and its one warning names no address; uvicorn's access log off; httpx held to WARNING. `test_third_read.py::test_f1_a_sources_entry_is_kept_until_its_bucket_is_full_again`, `test_in_flight_*`; `test_disclosure.py::test_network_addresses_are_kept_only_scrambled_and_forgotten_in_an_hour`, `test_second_read.py::test_minor_rate_limit_tables_are_swept_every_minute`, `test_m1_a_private_proxy_that_is_not_trusted_is_reported_once`, `test_pre_deploy.py::test_pd4_one_source_holds_only_a_few_request_slots` |
| "Apple sees what the relay sends it" | `app.py` | Apple gets the push address, the relay's own fixed alert words, the kind as the category, and the sealed note. `test_disclosure.py::test_apple_gets_only_the_relays_own_words_kind_and_blob` |
| "Your answers go straight from your phone to your computer" | `app.py` routes | `test_disclosure.py::test_the_relay_has_no_route_for_answers` (the relay has no route an answer could use; the phone's answer route is T-153's) |
| "deleted when Apple says it no longer works, and at the latest after 30 days without use" | `store.gone_device`, `store.purge` | Apple's 410 deletes the address in that environment; its 400 `BadDeviceToken` deletes the registration that sent, if it still holds that address in that environment; a registration that never carried a notification goes a day after its address was registered; any other after 30 days with no register and no notification. `test_relay_api.py::test_unregistered_at_apple_deletes_every_registration_with_it`, `test_bad_device_token_is_dead_but_wrong_topic_is_not`, `test_retention_deletes_unused_registrations_and_old_activities`; `test_second_read.py::test_m3_*`, `test_m4_*`; `test_pre_deploy.py::test_pd1_*`, `test_pd2_*`; `test_third_read.py::test_f13_*` (the purge, batch by batch, on a file database). Deleted means gone from the table at that moment, never used again, and gone from every file SQLite keeps within about a minute: rollback journal and `secure_delete = ON` (DECISIONS.md D37), and, for the old copies of rows that `secure_delete` does not reach in a page's unused space, a VACUUM at a maintenance tick after any deletion and at every start. VACUUMs start at least `max(60 s, 20 ×` the last one's time`)` apart, so the residue lasts at most that spacing plus one VACUUM's time: about a minute at 5 000 registrations (17–20 ms each), up to 76 s at the 500 000 allowed (up to 3.8 s each; DECISIONS.md D44). `test_lead_review.py::test_r4_*`, `test_hardening_read.py::test_h1_*` (thousands of mixed rows, half deleted), `test_fourth_read.py::test_f5_*` (a restart), `test_f_minor_vacuums_are_spaced_*` |
| "The relay's code is published" | this folder | the repository is public; a self-built app can run its own relay (README.md) |

## Sentences waiting for other tickets

**Not to ship before T-153 and T-157.** The sentence below describes the computer's
relay switch (T-153) and the phone's side of it (T-157), which do not exist yet
(CONTRACT.md §6). It is kept out of the paragraph, in `disclosure.OFF_SWITCH_SENTENCE`,
and `test_disclosure.py::test_the_off_switch_sentence_waits_for_t153_and_t157` fails
if it is put back. Whoever ships the last of those two tickets adds it after "A push
address is deleted …", with the test that holds it:

> You can turn the relay off on your computer: it then stops calling the relay, your
> phone asks the relay to delete its push addresses, and notifications come only while
> the app is open.

## What the relay cannot see

Session names, headlines, Look at lines, code, diffs, file names, branch names,
computer names, card ids, the count of cards waiting (the badge is inside the note),
which notifications belong together (the thread is inside the note), the person's
answers, and anything from the person's computer other than the kind, the time and
the internet address it calls from.

## Where the paragraph stops

- **The host.** The paragraph is true of the relay's code. The hosting platform in
  front of it can keep its own request logs with addresses; OPERATIONS.md §3 says to
  turn them off and which hosts allow it. In the deployment it describes, Caddy's own
  log is sent nowhere (`log default { output discard }`), since Caddy may log a failed
  request with the caller's address even with access logs off (DECISIONS.md D42);
  whoever turns that log on to look into a fault must delete what it kept, or say so.
  If the host cannot keep addresses out of its logs, the operator must say so next to
  this paragraph. The 14 days hold for the relay's own log files; a host's
  process log (Docker's, systemd's) holds only startup errors, if any.
- **The clock.** "After 30 days" and "after 14 days" are counted on the host's wall
  clock; a clock set back an hour keeps data an hour longer. OPERATIONS.md §3 asks
  for a synced clock. The rate limits do not depend on it (DECISIONS.md D38).
- **Apple.** Apple, which carries every iPhone notification, sees what any app's
  pushes show it: the push address, the time, and here the fixed words, the kind and
  the sealed note. Apple does not see the computer's address (the relay calls Apple).
- **Linking.** The relay could tell that two phones were sent pushes from the same
  internet address in the same hour, and it sees the rhythm of one phone's pushes over
  time. The paragraph's "the time" covers this; it is said here so nobody is surprised.
- **The note's size.** Rounded to one of four sizes (three for a Live Activity), a
  long card and a short card can still differ in size. Most cards fit the smallest size.
- **Other tickets' code.** "A key that only the two of them have" rests on the pairing
  (T-151) deriving with the QR's secret (contract version 3) and making both key checks
  of CONTRACT.md §2.6; a pairing that skipped the checks would leave notifications
  unopenable rather than readable by someone else. "Your answers go straight" rests on
  the answer route (T-153). The relay and the reference code here hold their part.
- **Not running yet.** The paragraph says what the relay does once it runs. Nothing
  is deployed: no host, Apple key or registration exists (OPERATIONS.md).
