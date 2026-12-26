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
  computer: { name: "ethan-laptop", computers: 2 },  // the computer showing, and how many are paired
  caps: { haptics: true, scan: true, speech: false, shareIn: false, follow: false, computers: true },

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
| `speech` | `speech.start`, `speech.stop` | not yet (T-158) |
| `shareIn` | `shareIn.take` | not yet (T-158) |
| `follow` | `follow`, `unfollow` | not yet (T-158, Live Activity) |

A later build turns a cap on without changing this version. A call that is
added later comes with a new cap; a page that does not know the cap ignores
it.

### Calls

| Call (`call` on the wire) | Arguments | Reply when it works | Notes |
|---|---|---|---|
| `haptic` | `{kind: "tap" \| "success" \| "warning"}` | `{ok: true}` | A light tap, a success or a warning buzz. Any other kind is `bad_request`. |
| `scan` | none | `{ok: true, kind: "text", text}` or `{ok: true, kind: "pair"}` | Opens the camera full screen. A MindFlock pairing code never reaches the page: the app pairs that computer itself and replies `kind: "pair"`. Closing the camera replies `{ok: false, error: "cancelled"}`. |
| `openComputers` | none | `{ok: true}` | Opens the app's Computers sheet (switch, add, sign out). |
| `speech.start` | `{lang?: "en-US"}` | `{ok: true}`, then `speech` events | T-158. Spoken words arrive as events; the page decides what to do with them. |
| `speech.stop` | none | `{ok: true}` | T-158. |
| `shareIn.take` | none | `{ok: true, items: [...]}` | T-158. What was shared to the app from another app, taken once. |
| `follow` | `{session: "<name>"}` | `{ok: true}` | T-158. Shows the session on the Lock Screen until it stops or `unfollow`. |
| `unfollow` | none | `{ok: true}` | T-158. |

### Errors

| `error` | Means |
|---|---|
| `unsupported` | this build cannot do it (its cap is `false`) |
| `bad_request` | the message is not version 1, or an argument is missing or wrong |
| `unknown` | no such call |
| `cancelled` | the person closed what the call opened |
| `refused` | (a rejection, not a reply) the message did not come from the main frame of the computer showing |

### Events

`mfshell.on(type, fn)` listens for one type and returns a function that stops
listening. The app sends an event as a `CustomEvent("mfshell")` on `window`
whose `detail` is `{type, ...}`; `on` filters it by `type`. No event types
are sent in version 1; T-158 adds `speech` (`{text, final}`) and `share`
(`{count}`, then `shareIn.take()`).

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
| `follow` | a session's ⋯ › **Follow on the Lock Screen** | not offered; the page's own notifications stay |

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
| `200` `{"ok": true, "outcome"}` | the `outcome`, else "Sent to ethan-laptop: All good" |
| no connection | "Couldn't reach ethan-laptop. Your answer was not sent." |
| a timeout or a cut connection after sending, a `5xx` | that it can't tell whether the answer arrived; it is not sent again |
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
or more choices opens the app instead of offering buttons. Yes asks for
Face ID (the phone's passcode) first on `k-permission`, `k-ship` and any
`outward` or `careful` card. No is a text reply when the card's No needs a
note. A note that does not open shows only "An agent needs you".

## Versioning

`v` is the contract version. Within one version, calls and caps are only
added, never changed or removed. A change a version 1 page would get wrong
bumps `v`; the app then keeps answering version 1 messages for as long as it
can, and a page checks `mfshell.v` before using anything newer.
