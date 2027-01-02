# The MindFlock icon set: where each glyph comes from

Every glyph in `sprite.svg` is listed here, one row each (the icons test,
`icons.test.ts`, fails when a glyph has no row or a row has no glyph).

- **All of them are original**, drawn for MindFlock on one 24-unit grid at a
  1.6 stroke, and licensed with the app under Apache-2.0. None was copied,
  traced or adapted from another product or a third-party icon set.
- The `st-*`, `k-*` and most plain glyphs follow MindFlock's own 1.0 design
  prototype. The `stop-*` glyphs redraw MindFlock's own route stop icons
  (`components/flights/Bird.tsx`, `StopIcon`) at the 1.6 stroke; the old
  `StopIcon` keeps working until the routes are moved to `<Icon>`.
- `stop-you` replaces the perched bird that stood for "waits for you": the bird
  never stands or perches (SPEC §3.2), so it is a raised hand, the same as
  `k-stop`. `st-landed` is a check on a line, with no bird (OD-48).
- The only birds in the set are `bird` (the logo's bird, in flight) and
  `flock` (the count of agents at work).
- Vendor logos are not in this set. They are the vendors' own files, unmodified,
  with their own provenance file (`frontend/public/agents/`, SPEC §4.6).

To add a glyph: draw it on the 24 grid with the 1.6 stroke, round caps and
joins and no colour of its own, add it to `sprite.svg` under its family, to
`names.ts`, and a row here.

| Glyph | Family | What it shows | Source | Licence | Date | Author |
|---|---|---|---|---|---|---|
| `v-terminals` | Views | four panes in a grid: the Terminals view | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `route` | Views | three stops on a line: the Routes view | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `sidebar` | Views | a window with its left column: show or hide the sidebar | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `popout` | Views | a window with an arrow leaving it: open the pane in its own window | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `bird` | Views | the MindFlock bird in flight (the logo's bird; the Canvas tab) | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `st-working` | States | a dot in a dashed ring that turns: working (text colour) | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `st-asks` | States | a speech bubble with !: asks you (amber); also the Needs you view | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `st-review` | States | an eye: ready to review (amber) | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `st-paused` | States | two filled bars: paused at your stop (amber) | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `st-failed` | States | a triangle with !: failed (red) | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `st-offline` | States | a dashed ring with a slash: agent closed (red) | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `st-waiting` | States | a clock: queued, held, asleep, at a limit (muted) | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `st-idle` | States | an open ring: idle, your turn (muted) | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `st-landed` | States | a check on a line: landed (green); no bird | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `branch` | Git and shipping | a branch leaving a line | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `commit` | Git and shipping | a dot on a line | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `push` | Git and shipping | an arrow up from a line | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `pr` | Git and shipping | a pull request: a branch coming back with an arrow | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `merge` | Git and shipping | two lines joining | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `ci` | Git and shipping | a check in a ring: checks | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `diff` | Git and shipping | a page with plus and minus | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `plus` | Places | plus: New | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `incoming` | Places | a tray: Incoming | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `send` | Places | a paper plane: send to a session | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `idea` | Places | a bulb: an idea | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `schedule` | Places | a calendar with a clock hand | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `shared` | Places | a folder with a link: shared files | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `attach` | Places | a paper clip: add a photo or file | original, drawn for MindFlock | Apache-2.0 | 2027-01-01 | MindFlock (u10) |
| `gear` | Places | a gear: Settings | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `help` | Places | a ? in a ring: Help | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `bell` | Places | a bell: notifications | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `mic` | Places | a microphone | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `folder` | Places | a folder: a folder on disk (the folder pickers) | original, drawn for MindFlock | Apache-2.0 | 2026-12-24 | MindFlock (T-026) |
| `agent` | Actions | a four-point spark: an agent | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `terminal` | Actions | a window with a prompt | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `search` | Actions | a magnifier | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `restart` | Actions | a circle arrow: restart | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `play` | Actions | a triangle: play | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `pause` | Actions | two lines: pause | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop` | Actions | a rounded square: stop | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `copy` | Actions | two pages: copy | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `edit` | Actions | a pencil | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `trash` | Actions | a bin | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `more` | Actions | three dots: the one More | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `x` | Actions | a cross: the one Close | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `chev-l` | Actions | a chevron, left | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `chev-r` | Actions | a chevron, right; next | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `chev-u` | Actions | a chevron, up | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `chev-d` | Actions | a chevron, down | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `check` | Actions | a check: Yes | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `external` | Actions | an arrow out of a box: opens elsewhere | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `pin` | Actions | a pin: Favorites | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `star` | Actions | a star (route picker) | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `filter` | Actions | a funnel | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `sort` | Actions | an up and a down arrow | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `keyboard` | Actions | a keyboard: shortcuts | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `undo` | Actions | an arrow turning back | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `grip` | Actions | two columns of three dots: drag to move or reorder | original, drawn for MindFlock | Apache-2.0 | 2026-12-24 | MindFlock (T-026) |
| `dot` | Actions | a filled dot: a mark, a stop that has run | original, drawn for MindFlock | Apache-2.0 | 2026-12-24 | MindFlock (T-026) |
| `device` | Bar pills and popovers | a laptop: a device | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `phone` | Bar pills and popovers | a phone | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `queue` | Bar pills and popovers | lines with an arrow: the queue | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `port` | Bar pills and popovers | a plug: a port | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `memory` | Bar pills and popovers | a gauge: memory | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `cpu` | Bar pills and popovers | a pulse line: CPU | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `update` | Bar pills and popovers | an arrow down into a tray: update | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `account` | Bar pills and popovers | a person: an account | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `flock` | Bar pills and popovers | three birds in flight: the count of agents at work | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `cloud` | Bar pills and popovers | a cloud: usage weather (an account near its limit) | original, drawn for MindFlock | Apache-2.0 | 2026-12-24 | MindFlock (T-026) |
| `moon` | Bar pills and popovers | a crescent: quiet hours | original, drawn for MindFlock | Apache-2.0 | 2026-12-24 | MindFlock (T-026) |
| `swap` | Bar pills and popovers | two arrows, one each way: sessions continued on another account | original, drawn for MindFlock | Apache-2.0 | 2026-12-25 | MindFlock (T-119) |
| `disk` | Bar pills and popovers | a drive with its light: free disk space | original, drawn for MindFlock | Apache-2.0 | 2026-12-29 | MindFlock |
| `send-back` | Decisions | an arrow turning back: No that returns work | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `k-permission` | Decisions | a shield with a keyhole: a permission | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `k-review` | Decisions | an eye: a review | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `k-stop` | Decisions | a raised hand: waits for you at a stop | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `k-failed` | Decisions | an octagon with !: failed | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `k-paused` | Decisions | two outlined bars: paused | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `k-plan` | Decisions | a folded map: a plan | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `k-question` | Decisions | a speech bubble with ?: a question | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `k-followup` | Decisions | a magnifier over lines: a follow-up | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `k-ship` | Decisions | a pull request: ship it | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `k-account` | Decisions | two people: accounts | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `k-move` | Decisions | a device with an arrow: move to another device | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-agent` | Route stops | a spark: an Agent stop | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-task` | Route stops | a clipboard: the task handed to the agent | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-session` | Route stops | a window with a prompt: a session | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-ship` | Route stops | an arrow up out of a tray: ship | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-verify` | Route stops | a check in a square: verify | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-wait` | Route stops | a clock: wait | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-reviews` | Route stops | a speech bubble with lines: reviews | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-checks` | Route stops | a shield with a check: checks | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-command` | Route stops | a prompt and a line: a command | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-ticket` | Route stops | a ticket: a ticket | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-notify` | Route stops | a bell: notify | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-add` | Route stops | plus: add a stop | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-flown` | Route stops | two checks: what has flown | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-split` | Route stops | a line splitting in two: split into workers | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-join` | Route stops | two lines joining: join | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-test` | Route stops | a flask: run the tests | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-sync` | Route stops | two lines joining with an arrow: sync with the base branch | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-checkpoint` | Route stops | a flag: a checkpoint | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-land` | Route stops | a plane coming down to a line: land | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-budget` | Route stops | a coin: a budget | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-review` | Route stops | an eye: a review | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-judge` | Route stops | scales: a judge | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-call` | Route stops | a plug with an arrow: a call | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-listen` | Route stops | an antenna: listen for a webhook | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-someone` | Route stops | a person: someone else | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-preview` | Route stops | a screen with a globe: a preview | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-loop` | Route stops | a circle arrow: loop | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-screenshot` | Route stops | a camera: a screenshot | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-you` | Route stops | a raised hand: waits for you (was a perched bird) | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
| `stop-other` | Route stops | a ring: any other stop | original, drawn for MindFlock | Apache-2.0 | 2026-12-23 | MindFlock (T-003) |
