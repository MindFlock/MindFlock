# A sentence a person typed is never lost (w176)

MindFlock 1.0 promises that what you say once reaches the right agent. Its
worst fault is a sentence that silently goes nowhere. This note covers every
sender: what happens to the text when its step fails, before and after this
change, the test that proves the "after", and the frontend lines the UI
still needs. (The UI components were another helper's while this was
done: the backend serves every word and button below, and the lines to add
are at the end.)

## The rule now

* A sentence MindFlock may already have typed is **never typed again by
  MindFlock on its own**. The queue writes each item down as "being typed"
  (on disk) before its keys go in. A send that was seen arriving leaves the
  queue. A send tmux refused is an ordinary queued item again. A send never
  seen in the input box (**unconfirmed**), and one cut short by a server
  that stopped mid-send, **stay in the queue, held**. The whole queue waits
  on them.
* A held sentence is settled by evidence, or by the person:
  * the agent was seen **working after** the send (any CLI MindFlock reads
    working / idle for);
  * the CLI's **transcript** shows it as the newest prompt (Claude Code;
    not for a looping queue, whose earlier copy proves nothing);
  * the person answers **Send again** (typed once more, once) or **It
    arrived** (recorded as sent).
* Text that is in no queue is **kept**: a new session's first prompt the
  queue refused, a person's own send that was unconfirmed, and a person's
  submitted send that did not go at all (tmux refused, the queue was full,
  the agent could not start or wake; the error says `kept: true`). It is kept
  whole in `kept_sentences.json` beside the queue store (in memory when that
  file can't be written), across a restart, until the agent works after it
  (never for text that was never typed: the agent working proves nothing
  about it) or the person answers. A refused first prompt is retried
  into the queue on every drain pass.
* The session's row (`queue.unsure`, `queue.kept`), the Queue tab and
  **Needs you** (one `unsent` card per session, band "blocked") say so in
  plain words, with the two answers. Send again is a click only, never a
  key: it may type a sentence that arrived already.

## Which CLIs can confirm a send by themselves

From `send_outcome.confirm_ways`, read from each provider's own methods
(`tests/unit/test_never_lose_a_sentence.py::test_which_providers_can_confirm_a_send`):

| Confirms by | CLIs |
|---|---|
| input box, transcript, activity | Claude Code |
| input box, activity | Aider, Goose |
| activity | Antigravity, Claudekiro, Cline, Codex, GitHub Copilot, Gemini CLI, OpenCode, Qwen Code |
| none of the three | the other 35 (amp, ante, auggie, autohand, codebuddy, command-code, continue, crush, cursor, devin, droid, dsh, freebuff, generic, grok, hermes, jcode, kilo, kimi, kiro, mimo-code, minimax-code, mistral-vibe, muse, omp, openclaude, openclaw, pi, prime-agent, qoder, qoder-cn, reasonix, rovo, trae, zcode) |

"Input box": the text is seen typed before the Enter, so the send is `sent`
and never unconfirmed. "Activity": working after the send settles a held
one. With none of the three, the screen check at send time (the end of the
text appearing on screen) is the only proof, and an unconfirmed send waits
for the person.

## Sender × failure

Every person-facing sender ends in `POST /api/instances/{title}/send`
(`_deliver_to_agent`) or the prompt queue's drain; the phone types through
`POST /api/router/send` and Dispatch through `_send_to`, both into `/send`.
Tests are in `tests/unit/`; `nlas` = `test_never_lose_a_sentence.py`,
`risks` = `test_first_prompt_risks.py`.

| Sender | Failure | Before | After | Test |
|---|---|---|---|---|
| New session, CLI with no prompt argument | queue refuses the first prompt | set on `inst.Prompt`, which that launch never carries: **lost** | kept on the row and in Needs you; retried into the queue every pass, first in line | `risks::test_a_failed_enqueue_still_delivers_the_first_prompt` |
| New session, launch that carries a prompt | queue refuses | seeded at launch | the same | `risks::test_a_failed_enqueue_seeds_a_launch_that_carries_the_prompt` |
| New session, held worker | queue refuses at park | the create seeds it instead | unchanged | `test_held_flights_review_fixes.py::test_a_full_launch_queue_keeps_the_worker_held` (launch side) |
| Moved session's carried brief | brief can't be held | create refused 409; the original stays on the sender | unchanged (nothing lost: the sender keeps it) | no test for the 409 itself; `test_placement_handoff.py::test_rollback_aborts_the_copy_by_id_and_keeps_what_was_queued_there` |
| The queue | tmux refuses | stays queued | stays queued, unmarked, retried | `nlas::test_a_send_tmux_refused_stays_queued_unmarked_and_goes_again` |
| The queue | typed, never seen in the box | popped; a banner for 6 h: **lost after that** | held in the queue; row + Needs you ask; nothing behind it goes first | `risks::test_an_unconfirmed_send_keeps_the_sentence_in_the_queue`, `nlas::test_an_unconfirmed_send_is_held_never_typed_again_and_said`, `nlas::test_later_items_wait_behind_a_sentence_that_may_not_have_arrived` |
| The queue | server stops mid-send | still at the head: **typed a second time** after the restart | written down as "being typed" first; held for the person after the restart | `nlas::test_the_item_is_written_down_as_being_typed_before_the_keys_go_in`, `nlas::test_a_restart_in_the_middle_of_a_send_holds_the_item_for_the_person` |
| The queue | queue file can't be written | typed, then the pop failed: **typed again** next pass | nothing typed; the item stays | `nlas::test_a_send_that_cant_be_written_down_types_nothing` |
| The queue | dialog on screen | held for a later pass | unchanged | `test_typing_guard.py::test_the_drain_holds_a_queued_prompt_while_a_dialog_is_up` |
| The queue | server restart with items queued | kept (file) | unchanged | `test_held_workers_lazy_start.py::test_a_queued_turn_comes_back_after_a_restart` |
| Send box / phone / Dispatch / Send now | typed, never seen in the box | 200-character banner for 6 h, memory only | kept whole across a restart; Send again / It arrived | `nlas::test_a_persons_unconfirmed_send_is_kept_whole_across_a_restart`, `nlas::test_send_again_on_a_kept_send_queues_it_once` |
| Send box / phone / Dispatch | tmux refuses (502) | error to the client; **the server kept nothing** | kept on the row and in Needs you; body `kept: true`; Send again / Leave it | `nlas::test_a_refused_send_is_kept_with_send_again` |
| Send box / phone / Dispatch | agent can't start (starting, workspace gone, its turn) or a person's wake fails (409) | error to the client; **the server kept nothing** | kept, as above | `nlas::test_an_agent_that_cant_start_keeps_the_send` |
| Send box / phone / Dispatch | queue full (dialog, half-written words, asleep, moving) | 409 with the error; **the server kept nothing** | kept, as above | `nlas::test_a_refused_send_is_kept_with_send_again` (same branch) |
| Send box / phone / Dispatch | permission dialog up | queued (dialog-safe sends) | unchanged | `test_typing_guard.py::test_dialog_safe_send_queues_when_the_screen_shows_a_dialog` |
| Send box | asleep | woken, queued first | unchanged | `test_sleep.py::test_send_wakes_it_and_queues_the_prompt_first` |
| Send box | held offline | queued, 409 `queued: true` | unchanged | `test_held_offline.py::test_send_queues_the_prompt_and_answers_409_held` |
| Send box | being moved | queued | unchanged; queue full now kept | `test_placement_handoff.py::test_input_routes_while_it_moves` |
| Phone | any refusal | router history line with `status: "failed"` and the text | that, plus kept on the row | `test_prompt_router.py::test_a_failed_send_is_recorded_with_its_status` |
| Home say / Dispatch | target refuses | piece settled `failed`, text kept in the batch, Move sends it again | that, plus kept on the row | no test for the failed piece (not in this fence) |
| Dispatch / Home, to a session on another computer that went away | its computer isn't connected, nothing sent | piece `failed` (text left in the batch for Move) | waits as `later` ("It goes to … when … is back", Undo), sent once when it is back | `test_top_box_computers.py::test_a_session_there_whose_computer_went_away_waits_for_it` |
| Dispatch / Home, to a session on another computer | the link dropped mid-send (may have arrived) | `failed`, "look there before resending" | unchanged: never sent again by itself | `test_top_box_computers.py::test_a_link_that_dropped_mid_send_is_never_sent_again_by_itself` |
| The send box, straight to another computer's session (proxied `/send`) | proxy 502 / 503 | error to the client | **not closed**: there is no row on this computer to keep it on; Dispatch (above) is the path that keeps it | `test_remote_devices.py::test_fwd_timeout_says_what_happened` |
| Paste without Enter / live dictation | refused | refused | unchanged (no sentence was sent) | `nlas::test_a_paste_without_enter_is_not_kept` |

## Frontend lines needed

1. Done in this change: `frontend/src/words/parity.fixture.json` has the
   `unsent` card (`c35`), which
   `tests/unit/test_words_table.py::test_the_phone_desktop_fixture_has_a_card_of_every_kind_the_server_makes`
   wanted; its shape, for reference:

   ```json
   {
     "id": "c40",
     "kind": "unsent",
     "glyph": "k-question",
     "band": "blocked",
     "session": {"title": "fix-login"},
     "subject": "fix-login",
     "since": 1798300000,
     "headline": "Sent? MindFlock couldn't confirm this message reached the agent: Send again, or say It arrived.",
     "short": "Did your message arrive?",
     "ref": "session:fix-login",
     "yes": {"label": "Send again", "effect": "MindFlock types it into the agent once more, when it is ready", "op": "yes", "careful": true},
     "no": {"label": "It arrived", "effect": "Off the list; nothing is typed", "op": "no", "note_required": false}
   }
   ```

Not made here (`frontend/src/components`, `frontend/src/lib` were
another helper's):

2. `frontend/src/api/types.ts`, beside `UnconfirmedSend`:

   ```ts
   export interface UnsureAction { op: "again" | "arrived"; label: string }
   export interface UnsureSend {
     item_id: string; text: string; chars: number; why: "sending" | "unconfirmed";
     via: string; at: number; words: string; actions: UnsureAction[];
   }
   export interface KeptSentence {
     id: string; text: string; chars: number; why: "not_queued" | "unconfirmed";
     via: "first prompt" | "you"; at: number; words: string; actions: UnsureAction[];
   }
   ```

   and on the queue state / row queue summary: `unsure?: UnsureSend | null;
   kept?: KeptSentence[];`.

3. `frontend/src/components/grid/QueueTab.tsx`, replacing the
   `state.unconfirmed` banner (its words "— it won't be resent." are no longer
   the whole truth):

   ```tsx
   {[...(state.unsure ? [{ ...state.unsure, ref: { item_id: state.unsure.item_id } }] : []),
     ...(state.kept || []).map((k) => ({ ...k, ref: { kept_id: k.id } }))].map((u) => (
     <div key={JSON.stringify(u.ref)} className="queue-status queue-unconfirmed" role="status">
       <span aria-hidden="true">◌ </span>{u.words}{" "}
       {u.actions.map((a) => (
         <button key={a.op} type="button" className="btn btn-secondary btn-sm"
           onClick={() => api.post(`/api/instances/${encodeURIComponent(title)}/unsure/${a.op}`, u.ref).then(refresh)}>
           {a.label}
         </button>
       ))}
     </div>
   ))}
   ```

   keeping the old banner only for an `unconfirmed` with no `item_id` (an
   agent's message or the usage-limit resume, which no person typed).
   Button labels come from `actions` (`not_sent` says "Leave it").

5. The send box and the phone: on an error body with `kept: true`, say
   "Kept on the session: Send again from Needs you" instead of only the
   error (the text is safe whatever the draft does).

4. The session row (sidebar `rowStatus.ts`): while `queue.unsure` or
   `queue.kept` is set, the row's hint is its `words` (the first one).

## What a person can check

* In a scratch MindFlock (`scripts/preview.py up`), make the folder that
  holds `prompt_queues.json` read-only and start a session on Aider with a
  prompt: the row says "This session's first message couldn't be queued
  …". Make the folder writable again: the prompt goes into the queue within
  a drain pass (5 s) and reaches the agent once it is idle.
* Queue two messages to a CLI whose screen can't be read: after the first,
  the Queue tab and Needs you ask "Sent? …"; the second waits. It arrived →
  the second goes; Send again → the first is typed once more.
