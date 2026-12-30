# The iPhone app's bridge (`window.mfshell` on iOS)

The MindFlock iPhone app (`ios/`, T-155) shows the computer's phone page
(`/m`) in a web view and adds a few things only a native app can do. This
file is the contract between the two sides: the app defines it, and the phone
page (T-154) is built from it. **Version 1.**

The page must work without the bridge. In mobile Safari, a home-screen web
app or an older app there is no `window.mfshell`; with one, every call is
still optional. Test `caps`, never the app version.

## Where it appears

- **Only in the iPhone app**, only in the **main frame**, and only when the
  page's path is `/m` or starts with `/m/`. Frames inside the page never see
  it, and the app refuses any message that does not come from the main frame
  of the computer showing (see [The rules](#the-rules)).
- The desktop app (`electron/preload.js`) also defines a `window.mfshell` for
  the desktop page. The two never meet: the desktop app never loads `/m`, and
  the iPhone app never loads the desktop page. Tell them apart by `kind`:
  the iPhone app's is `"ios"`; the desktop's has no `kind`. Code that only
  wants to know "am I in the desktop app" must not use `!!window.mfshell` on
  `/m`.

## Shape

`window.mfshell` is a frozen object, defined before any page script runs:

```js
window.mfshell = {
  kind: "ios",            // which shell
  platform: "ios",
  v: 1,                   // this contract's version
  app: { version: "1.0 (1)" },
  computer: { name: "studio-laptop", computers: 2 },  // the computer showing, and how many are paired
  caps: { haptics: true, scan: true, speech: true, shareIn: true, follow: true, computers: true },

  haptic(kind),           // → Promise<Reply>
  scan(),                 // → Promise<Reply>
  speech: { start({lang}), stop() },
  shareIn: { take() },
  follow(session), unfollow(),
  openComputers(),
  on(type, fn),           // → a function that stops listening
}
```

Every call returns a promise of a **reply**: `{ok: true, ...}` or
`{ok: false, error: "<word>"}`. A call whose cap is `false` resolves
`{ok: false, error: "unsupported"}` at once, without reaching the app. A
message the app refuses outright (see [The rules](#the-rules)) **rejects**
with `Error("refused")`.

### Caps

| Cap | Calls | In 1.0 |
|---|---|---|
| `haptics` | `haptic` | yes (T-155) |
| `scan` | `scan` | yes (T-155) |
| `computers` | `openComputers` | yes (T-155) |
| `speech` | `speech.start`, `speech.stop` | where this iPhone recognises its language **on the device** (T-158) |
| `shareIn` | `shareIn.take` | yes (T-158) |
| `follow` | `follow`, `unfollow` | on iOS 17.2 or later, with Live Activities allowed, for a computer whose notifications are set up (T-158) |

The app sets the caps for each page it shows, so they can differ between
computers and change when the person changes a setting. `speech`: false
where the iPhone's language has no on-device recogniser; the app never
sends audio to Apple's servers, so the page then uses its own recogniser.
`follow`: false before iOS 17.2 (a computer can only start a Live Activity
by push from 17.2), with Live Activities turned off for MindFlock in
Settings, or when this computer has no notifications set up (an older
MindFlock, no relay key, the relay off). `shareIn`: always true; what fills
it is below.

A later build turns a cap on without changing this version. A call that is
added later comes with a new cap; a page that does not know the cap ignores
it.

### Calls

| Call (`call` on the wire) | Arguments | Reply when it works | Notes |
|---|---|---|---|
| `haptic` | `{kind: "tap" \| "success" \| "warning"}` | `{ok: true}` | A light tap, a success or a warning buzz. Any other kind is `bad_request`. |
| `scan` | none | `{ok: true, kind: "text", text}` or `{ok: true, kind: "pair"}` | Opens the camera full screen. A MindFlock pairing code never reaches the page: the app pairs that computer itself and replies `kind: "pair"`. Closing the camera replies `{ok: false, error: "cancelled"}`. |
| `openComputers` | none | `{ok: true}` | Opens the app's Computers sheet (switch, add, sign out). |
| `speech.start` | `{lang?: "en-US"}` | `{ok: true}`, then `speech` events | T-158. Listens with the iPhone's on-device recogniser (`lang`, else the iPhone's language); iOS asks for the microphone and speech recognition the first time. Words arrive as `speech` events, each with the text so far; the last has `final: true`, and listening stops by itself after it. The page decides what to do with them: nothing is sent. `unsupported` where that language has no on-device recogniser, `denied` when the person said no. |
| `speech.stop` | none | `{ok: true}` | T-158. Stops listening; a last `final` event may follow. |
| `shareIn.take` | none | `{ok: true, items: ["<text>", ...]}` | T-158. The text a `mindflock://dispatch?text=` link left for the Dispatch box of the computer showing, oldest first, each taken once. The page puts it in the box; the person sends it. The share sheet does not use this: it sends to Dispatch itself, after the person presses Send (see [Sharing into Dispatch](#sharing-into-dispatch)). |
| `follow` | `{session: "<name>"}` | `{ok: true}` | T-158. Asks the computer to follow the session (`POST /api/mobile/follow`); the computer starts its Live Activity by push. One session at a time: following another stops the first. Following the one already followed replies `{ok: true}` and asks nothing. |
| `unfollow` | none | `{ok: true}` | T-158. Stops following on the computer and ends the Live Activity here at once. `{ok: true}` when nothing was followed. |

### Errors

| `error` | Means |
|---|---|
| `unsupported` | this build cannot do it (its cap is `false`); from `follow`, also a computer whose MindFlock has no follow route |
| `bad_request` | the message is not version 1, or an argument is missing or wrong |
| `unknown` | no such call |
| `cancelled` | the person closed what the call opened |
| `denied` | `speech.start`: the person said no to the microphone or speech recognition (Settings › MindFlock turns it back on) |
| `too_many` | `follow`: the computer already follows 8 sessions for this iPhone (409 `too_many`) |
| `no_session` | `follow`: the computer has no session by that name (404) |
| `unreachable` | `follow`, `unfollow`: the computer could not be reached over a proven address; nothing changed |
| `signed_out` | `follow`, `unfollow`: the computer signed this iPhone out (401 `signed_out`) |
| `not_taken` | `follow`, `unfollow`: the computer answered, but not with a follow it took (another status, or no `activity_id`) |
| `elsewhere` | `follow`: another MindFlock server on that computer sends the notifications (409 `elsewhere`) |
| `no_push` | `follow`: this iPhone was paired without notifications (409 `no_push`) |
| `push_off` | `follow`: the computer's switch for the app's notifications is off (409 `push_off`) |
| `no_start_address` | `follow`: the relay has no Lock Screen start address of this iPhone yet (409 `no_start_address`) |
| `rate_limited` | `follow`: 429 |
| `relay` | `follow`: the relay could not be reached or refused the start (502 `relay`) |
| `busy` | `follow`, `unfollow`: 503 `busy`, also after one try again after its `Retry-After` (at most 10 s); nothing changed |

A refused `follow` or `unfollow` also carries `message`: one plain sentence
for the person, naming the computer ("This iPhone already follows 8
sessions on studio-laptop. Stop following one first."), for the page to show
as it is.
| `refused` | (a rejection, not a reply) the message did not come from the main frame of the computer showing |

### Events

`mfshell.on(type, fn)` listens for one type and returns a function that stops
listening. The app sends an event as a `CustomEvent("mfshell")` on `window`
whose `detail` is `{type, ...}`; `on` filters it by `type`.

| Event | Fields | Sent when |
|---|---|---|
| `speech` | `{text, final}` | the recogniser heard more; `text` is everything so far, `final` on the last one |
| `share` | `{count}` | a `mindflock://dispatch` link left text for the computer showing while its page was open: call `shareIn.take()`. When the page was not open, the app opens it and the page takes the text at load. |

## On the wire

The page script posts `{v: 1, call, args}` to
`window.webkit.messageHandlers.mfshell` (`postMessage` with a reply). Pages
call the methods above, not the handler: the shape on the wire may change
within version 1.

## The rules

1. **Main frame of the computer showing only.** Every message is checked in
   native code: it must come from the main frame, and that frame's origin
   must be the paired computer the app is showing. Anything else rejects with
   `refused`, so a frame inside the page, or a page that somehow loaded from
   elsewhere, gets nothing. `ios/MindFlockTests/WebShellTests.swift` checks
   that a same-origin iframe's direct `postMessage` is refused.
2. **The page never sees a secret.** The app signs in with an HttpOnly cookie
   page script cannot read; a scanned pairing code goes to native pairing,
   not to the page.
3. **Nothing is required.** Every call may be missing or `unsupported`;
   the page keeps a way to do the same thing without it.

## The page's side

`backend/web/static/mobile-bridge.js` (`window.MindFlockBridge`) is the only
code on `/m` that touches `window.mfshell`. Every other file asks it, by cap:

| Cap | Where the page uses it | Without it |
|---|---|---|
| `haptics` | a tap as a card's swipe crosses the line, success when a Yes lands, a warning when an answer fails (the stack and the session card) | `navigator.vibrate` where the browser has it; else nothing |
| `scan` | Your computers › **Scan a code** (connect this iPhone to another computer) | the sheet says to scan the code on *Settings › Your phone* with the camera |
| `computers` | Your computers › **Computers on this iPhone**; an answer-only phone's head chip | the page's own Your computers sheet (`mobile-computers.js`) |
| `speech` | Dispatch's mic | the page's own speech recognition |
| `shareIn` | shared text opens Dispatch with it in the box | the web manifest's `share_target` (`/m?text=…`) |
| `follow` | a session's ⋯ › **Follow on the Lock Screen**; the session the page asked the app to follow (kept by the page, `mf_followed`: the app has no call that says what it follows) has ⋯ › **Stop following on the Lock Screen** (`unfollow`) in its place | not offered; the page's own notifications stay |

The native screens' own haptics: the share sheet buzzes success or warning
with its outcome (and VoiceOver says it).

## Links (`mindflock://`)

Each link opens a screen; **none answers, sends or pairs by itself**. A
link that opens a page waits for Face ID first when the app is locked.
`computer=<id>`, where given, switches to that computer if it is on this
iPhone; else the computer showing is used. Any other host or shape is
ignored.

| Link | Opens | Page |
|---|---|---|
| `mindflock://session/<name>` | that session's page | `/m?s=<name>` |
| `mindflock://home` | the phone page's start (Home on a 1.36+ computer) | `/m` |
| `mindflock://needs-you` | Needs you | `/m` |
| `mindflock://needs-you/<card id>` | Needs you, at that card. An answer id (`<card id>.<8 hex>`) is cut to the card id. | `/m#card=<card id>`: the page opens its stack at that card, and says so when it was already answered. It never answers by itself |
| `mindflock://projects/<id>` (or `project/<id>`) | that project's page; one segment, at most 200 characters | `/m#projects/<id>`, the id percent-encoded. The page must know the fragment: a computer that doesn't shows its start |
| `mindflock://dispatch?text=<words>` | the page, with the words in the Dispatch box (`shareIn`); at most 20 000 characters | `/m`, then `shareIn.take()` |
| `mindflock://computers` | the Computers sheet | — |
| `mindflock://pair#…` | the pairing sheet, which asks first (T-155) | — |

The page also takes `/m#home` (Home, from any screen; the fragment is then
cleared) and the computer's own `#needs-you/<card id>` (that card, as
`#card=`). A card a link names always ends on top: Home never covers it, on a
fresh load or when the link comes while the answer to the card before it is
still on its way.

A tap on a notification opens `mindflock://needs-you/<card id>` for its
computer. The widgets open `mindflock://needs-you`.

When the computer's `/m` is already showing, a link whose page is `/m#…`
(a card, a project) sets the fragment on that page instead of loading it
again: the page's own `hashchange` opens the card over Home. Loaded fresh
with the fragment, the card opened before Home had read its list and Home
then covered it (`WebShell.inPlaceFragment`, w156). Any other link loads.

The web view runs edge to edge (the page pads itself with
`env(safe-area-inset-*)`), but not under the keyboard: the keyboard shrinks
it, as `/m` asks with `interactive-widget=resizes-content`, so Home's field
and a session's box stay above the keyboard. The back swipe
(`allowsBackForwardNavigationGestures`) goes back within the page; a step
back to another computer's page is refused (`NavigationPolicy`).

## Sharing into Dispatch

The share sheet (a share extension, `ios/ShareExtension/`) takes text and one
web link from any app; pictures and files are left out and it says so. It
shows where the thought goes (**To: Dispatch on <computer>**, a picker when
several are paired, starting at the one the app shows), what goes, and an
optional line of the person's own. **Send to Dispatch** posts it with this
iPhone's sign-in over a proven address (the hello check of T-156):

1. `GET /api/dispatch`. A 404 means a MindFlock without Dispatch: nothing is sent.
2. `POST /api/dispatch {"message"}`, with `"request_id"` (8–64 letters,
   digits or `-`, one per text) when the list said `request_ids: true`.
3. A lost answer with a request id: **Send again** repeats the same request,
   which the computer answers once (`replayed: true`). Without request ids
   (an older computer), a lost answer is not repeated: the sheet says to look
   at Dispatch on the computer.

An answer-only iPhone cannot send. Siri's **Tell my agents** sends the same
way after asking *"Send … to Dispatch on <computer>?"*, and repeats once by
itself on a lost answer with a request id.

## What the widgets and the Live Activity read (T-158)

### The summary

`GET /api/mobile/summary` with this iPhone's sign-in, each time the app
refreshes the computer showing (as its page opens, then every 30 seconds
while the app is in front), and for Siri's **What needs me?**:

```json
{"v": 1, "at": 1767225600, "computer": {"name": "studio-laptop"},
 "count": 3, "counts": {"incoming": 2, "routes": 4, "needs": 3},
 "top": {"id": "c_9.0a1b2c3d", "kind": "k-permission", "headline": "Run npm install?"},
 "usage": "Claude 42%", "computers": [{"name": "mac-mini", "state": "off"}]}
```

- `v` must be 1; any other answer is ignored and the last summary stays.
- `at`: unix seconds or ISO 8601. Every widget shows it (**As of 2:14 pm**);
  after 5 minutes the number is drawn grey with a clock beside the time, so
  an old number is never shown as now.
- `count` is the Needs you count; `counts` may say `incoming`, `routes`
  (also read as `on_routes` or `flying`) and `needs` (also `need_you`,
  `needs_you`). **A part that is missing, empty or `null` is not known and
  shows `–`, never 0.**
- `top.id` is an answer id; a widget tap opens Needs you. The headline is
  shown only as far as the Lock Screen setting allows.
- `computers[].state` is `on`, `off` or `no_access`; another word shows `–`.

A note's `badge` (CONTRACT.md §3.2) updates the kept count as the
notification arrives (in the notification service extension), when the note
is newer than the summary and comes from the computer shown; a changed count
drops the kept top card and the other counts until the next summary. So the
widget's number equals the page's within one push.

### Following

`POST /api/mobile/follow {"session", "on": true|false}` → `{"ok": true,
"activity_id": "<32 hex>"}` (on) or `{"ok": true}` (off). 409 `too_many` at 8
per iPhone; 404 no such session; 401 `signed_out`.

The computer then starts the Live Activity by push through the relay
(CONTRACT.md §4.4): the app registers its start address as `la_start_token`
(iOS 17.2+) and, for each activity iOS starts, hands the relay that
activity's own push address (`POST /v1/activity/token`, never while the relay
switch is off). The Swift type is `SessionActivityAttributes`, the relay's
`attributes-type`. The app and the widget extension open the sealed
attributes and states with the pairing key and draw them by CONTRACT.md §3.4:
the newest `seq` wins, an `end` stays, the memory lives in the app group, and
an activity that replays a start already shown (rule 5) is ended at once.
Swiping the Live Activity away stops following on the computer.

The state fields read: `step`, `n`, `of`, `state` (`working`, `needs_you`,
`failed`, `done`), `headline`, `dots` (`done`, `now`, `you`, `todo`,
`failed`). The attributes give the session's `title`.

### The Lock Screen setting

Computers › **Lock Screen and Siri**: *Session and headline* (the default)
or *Only "A session needs you"*. iOS's Show Previews for MindFlock counts
too, and the stricter of the two wins: with previews *Never* or the minimal
choice, the widgets, the Live Activity and notifications show no session
name or headline ("A session needs you", "A session you follow"); with
*When Unlocked*, they are marked private, so iOS hides them while the iPhone
is locked. Siri's **What needs me?** follows the app setting.

The install basics ride along: `mobile.webmanifest` (standalone, the icons,
the share target) and, in Safari on an iPhone outside the app, a one-line
**Open in the app** banner (`mindflock://computers`) that remembers *Not now*.

## What the app tells the computer (notifications, T-157)

Not part of `window.mfshell`: these are native calls the app makes with the
phone's own sign-in (`Authorization: Bearer`), written down here so the
computer's side can be checked against them. The pairing, the keys and the
relay calls are `relay/CONTRACT.md` (push contract 3); this lists only what
the contract leaves to the computer's own API.

**The phone's word about push** (CONTRACT.md §2.7 and §4.1 say "through the
computer's own API", T-153):

| When | Call | Answer |
|---|---|---|
| after each relay register answered `200` | `POST /api/mobile/push/registered` `{"proven": <the relay's proven>}` | `200` `{"ok": true}`; `409` code `no_push`: this pairing has no push on that computer, so the app stops telling it |
| the phone will not take push for this pairing | `POST /api/mobile/push/none` `{"reason": "version" \| "no_key"}` | `200` `{"ok": true}` |

`reason` is `version` when the computer answered another push contract
version (or none) with a key, and `no_key` when it answered
`{"push_contract": 3, "push": "none"}` with a key beside it. A `200` means
told; anything else (no answer, another status) is said again at the next
launch, and a newer register's `proven` replaces an older word still owed.

**The relay switch** (CONTRACT.md §6.4): every answer the computer gives a
paired phone carries the header `X-MindFlock-Push: on | off`. There is no
JSON field for it. The app acts only when the header differs from what it
last acted on: `off` unregisters (until `200`), `on` registers again. A
missing header means "not known", never off: it changes nothing.

**Signed out** (CONTRACT.md §2.8): a `401` whose JSON carries
`"signed_out": true` drops that pairing on the phone, keys and all, with no
call to the relay.

**Answering from a notification**: `POST /api/mobile/cards/answer` with

```json
{"id": "<answer id>", "kind": "k-…", "answer": "yes" | "no", "note": "…"}
```

`id` is the answer id the sealed note's card carries,
`<card id>.<8 hex>`, sent back unchanged: it names this one asking of the
card, so a Yes pressed on an old notification can never approve a newer
question (the computer answers `404` `gone` and does nothing). `note` goes
only with a No typed on the notification. A link into the app (tapping the
notification, a widget) uses the card id, the part before the last dot. The
app sends it only to an address the computer's signed hello lists, at most
once per answer id, and never to any other route: an older computer
without this route is told to update, not answered another way. The
notification then says:

| The computer answers | The notification says |
|---|---|
| `200` `{"ok": true, "outcome"}` | the `outcome`, else "Sent to studio-laptop: All good" |
| no connection | "Couldn't reach studio-laptop. Your answer was not sent." |
| a timeout or a cut connection after sending, a `5xx` | that it can't tell whether the answer arrived; it is not sent again |
| `503` `busy` | nothing was done: asked once more after its `Retry-After` (5 s when missing) when that wait and a try still fit in the time iOS gives an action (27 s in all); else, or busy again, "studio-laptop couldn't check this question just now, so nothing was done. Tap to answer it in MindFlock." (a tap opens the card) |
| `400` `note_required` | the computer needs a note: answer it in the app |
| `400` `not_plain` | the question needs more than a button: open it in the app |
| `400` `bad_request` | the computer's `error`, and that the answer was not sent |
| `403` `answer_only` | this iPhone may only answer, so it can't send a note |
| `403` `not_a_phone` | the computer didn't take the sign-in as this phone's: scan its code again |
| `404` `gone` | answered already, or the question changed: nothing was done |
| `409` `kind` | the question changed: open the app to see it |
| `401` signed out | this iPhone was signed out; not sent |
| `404` without a code, `405` | the computer's MindFlock is older: update it |

**The card in a sealed note** (CONTRACT.md §3, the `card` field of the
message): the app reads `id` (required), `session.title`,
`computer.name`, `headline`, `look_at.text`, `yes` and `no`
(`{label, op, note_required}`), `outward` and `careful` (on the card or its
`yes`) and `choice`; and from the message, `badge` and `thread`. A string
may stand in for any `{text}`/`{title}`/`{name}` object. A card with three
or more choices opens the app instead of offering buttons. `quiet: true`
in the message shows the card without a sound or vibration and removes a
delivered notification of the same card from the same computer (its answer
id or its card id). The test notification (`k-followup`, the card's `test:
true` and an empty `id`) shows its headline with no buttons; a tap opens the
app on that computer. An empty `id` on any other card shows only "An agent
needs you". Yes asks for
Face ID (the phone's passcode) first on `k-permission`, `k-ship` and any
`outward` or `careful` card. No is a text reply when the card's No needs a
note. A note that does not open shows only "An agent needs you".

## Versioning

`v` is the contract version. Within one version, calls and caps are only
added, never changed or removed. A change a version 1 page would get wrong
bumps `v`; the app then keeps answering version 1 messages for as long as it
can, and a page checks `mfshell.v` before using anything newer.
