# What the push relay sees

The paragraph below is meant to be used word for word: in the iPhone app (Settings ›
About, SPEC §11.1, OD-69) and in the docs. Its source is
`mindflock_relay/disclosure.py`; `tests/unit/relay/test_disclosure.py` fails if this
copy or the one in `docs/push-relay.md` differs from it by one character.

## The paragraph

Apple delivers notifications to an iPhone app only from a server that holds the app maker's key, and your computer cannot hold it. So MindFlock runs one small push relay between your computer and Apple. When you pair your phone, your computer and your phone make a key that only the two of them have. Your computer locks each notification with that key; the relay hands the locked note to Apple, and only your phone can open it. The relay never sees a session name, a headline, code, or anything else you or your agents wrote. It keeps your phone's push addresses from Apple (with a random label for each Live Activity), whether the app is a test build, a check value that lets it recognise calls from your computer (your key cannot be worked out from it), and when these were last used. For each notification it sees the kind of card (such as "asks you" or "ready to review"), the time, and the locked note's size, rounded up to one of four sizes; for a Live Activity, whether it starts, updates or ends. Like any server, it sees the internet address your computer and phone call from: it uses it only to limit how often one address can call, never writes it down, and forgets it an hour after the last call. Apple sees what the relay sends it. Your answers go straight from your phone to your computer, never through the relay. A push address is deleted when Apple says it no longer works, and at the latest after 30 days without use. You can turn the relay off on your computer: it then stops calling the relay, your phone asks the relay to delete its push addresses, and notifications come only while the app is open. The relay's code is published, so you can read it or run your own.

## Each sentence, and what holds it true

| Sentence | Held by | How |
|---|---|---|
| "a key that only the two of them have" | `e2e.derive`; CONTRACT.md §2 | X25519 between the phone's and the computer's own key pairs; only public keys cross the pairing. `test_e2e.py::test_both_ends_derive_the_same_keys_and_pairings_differ` |
| "only your phone can open it" | `e2e.seal` / `open_sealed` | AES-256-GCM with the pairing's key; a wrong key or one changed byte fails. `test_e2e.py::test_wrong_key_or_any_changed_byte_fails`, `test_blob_cannot_be_moved_to_another_kind_or_field` |
| "never sees a session name, a headline, code, or anything else" | the whole request path | `test_disclosure.py::test_planted_card_text_appears_nowhere`: planted session name, headline, code and computer name, absent from every request to the relay, every request to Apple (real client, mock wire), every log line at DEBUG, and the database file; raw and base64-decoded; with a positive control that the phone reads them |
| "It keeps … push addresses … a random label for each Live Activity … whether the app is a test build … a check value … when these were last used" | `store.py` | `test_disclosure.py::test_what_is_stored_is_exactly_what_the_paragraph_lists` pins the columns: `reg_key` (SHA-256 of the sender token), `env`, `device_token`, `la_start_token`, `updated_at`, `used_at`; `activity_id` (32 random hex, CONTRACT.md §4.4), `token`, `updated_at` |
| "your key cannot be worked out from it" | `e2e.token_hash` | the check value is SHA-256 of the sender token, itself an HKDF output independent of the lock key |
| "the kind of card … the time … size, rounded up to one of four sizes … starts, updates or ends" | `app.py` `h_send`, `h_activity_send`; `e2e.blob_shape_ok` | a request has only `kind` (from a fixed list), `c`, and for Live Activities `event` and the random `activity_id`; unknown fields refused; a blob whose padded size is not 256/512/1024/2048 is refused. `test_relay_api.py::test_unknown_or_missing_fields_are_refused`, `test_kind_must_be_on_the_list`, `test_blob_must_be_padded_and_sealed_shape`; `test_disclosure.py::test_numbers_in_the_paragraph_match_the_code` |
| "uses it only to limit how often one address can call, never writes it down, and forgets it an hour after the last call" | `ratelimit.py`, `__main__.setup_logging` | keyed by an HMAC of the address under a key made at each start; idle entries dropped after 3600 s; uvicorn's access log off; httpx held to WARNING. `test_disclosure.py::test_network_addresses_are_kept_only_scrambled_and_forgotten_in_an_hour`, `test_with_the_relays_logging_no_line_holds_an_address_or_token` |
| "Apple sees what the relay sends it" | `app.py` | Apple gets the push address, the relay's own fixed alert words, the kind as the category, and the sealed note. `test_disclosure.py::test_apple_gets_only_the_relays_own_words_kind_and_blob` |
| "Your answers go straight from your phone to your computer" | `app.py` routes | `test_disclosure.py::test_the_relay_has_no_route_for_answers` |
| "deleted when Apple says it no longer works, and at the latest after 30 days without use" | `store.gone_device`, `store.purge` | `test_relay_api.py::test_unregistered_at_apple_deletes_every_registration_with_it`, `test_bad_device_token_is_dead_but_wrong_topic_is_not`, `test_retention_deletes_unused_registrations_and_old_activities` |
| "You can turn the relay off on your computer: it then stops calling the relay, your phone asks the relay to delete its push addresses" | **T-153 and T-157**, following CONTRACT.md §6 | the reference client is held to it (`test_off_switch.py`); the real switch is not built in this ticket. Until T-153 and T-157 ship it, this sentence is a requirement on them, not yet a fact of the app |
| "The relay's code is published" | this folder | the repository is public; a self-built app can run its own relay (README.md) |

## What the relay cannot see

Session names, headlines, Look at lines, code, diffs, file names, branch names,
computer names, card ids, the count of cards waiting (the badge is inside the note),
which notifications belong together (the thread is inside the note), the person's
answers, and anything from the person's computer other than the kind, the time and
the internet address it calls from.

## Where the paragraph stops

- **The host.** The paragraph is true of the relay's code. The hosting platform in
  front of it can keep its own request logs with addresses; OPERATIONS.md §3 says to
  turn them off and which hosts allow it. If the host cannot, the operator must say so
  next to this paragraph.
- **Apple.** Apple, which carries every iPhone notification, sees what any app's
  pushes show it: the push address, the time, and here the fixed words, the kind and
  the sealed note. Apple does not see the computer's address (the relay calls Apple).
- **Linking.** The relay could tell that two phones were sent pushes from the same
  internet address in the same hour, and it sees the rhythm of one phone's pushes over
  time. The paragraph's "the time" covers this; it is said here so nobody is surprised.
- **The note's size.** Rounded to one of four sizes, a long card and a short card can
  still differ in size. Most cards fit the smallest size.
