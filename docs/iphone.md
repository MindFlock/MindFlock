# The iPhone app

The MindFlock iPhone app shows your computer's phone page (`/m`) in a native
shell: scan the code on **Settings › Your phone** and you are on Needs you.
It adds what a browser tab can't: several computers in one app, a scanner,
haptics and, in later builds, notifications and the Lock Screen. The source
is `ios/` ([ios/README.md](../ios/README.md) says how to build it); the
contract between the app and the page is [ios-bridge.md](ios-bridge.md).

## Connecting a computer

1. On the computer, open **Settings › Your phone**. It shows a code.
2. Open the app and point the camera at the code. The app connects and
   opens Needs you.

You can also tap **Paste a link instead** and paste the link under the code,
or scan the code with the iPhone's Camera app, which opens the computer's
`/pair` page and hands off to the app (it asks before connecting).

A code works once and for a few minutes. A spent code says so; make a new one
on the computer.

### What the code holds

```
https://<computer>/pair#<ticket>.<fingerprint>[.<push secret>]
```

| Part | What it is |
|---|---|
| `<computer>` | the address the app talks to for the pairing |
| `<ticket>` | the one-time ticket (16–128 URL-safe characters) |
| `<fingerprint>` | 32 hex characters: the first 16 bytes of SHA-256 of the computer's identity key. The app refuses a computer whose key doesn't match. |
| `<push secret>` | 64 hex characters, only in a code shown for the app: the secret that sets up notifications (relay contract version 3, `docs/push-relay.md`). Optional. |

The part after `#` never reaches a server. Only a code the app **scans**
keeps the push secret; a pasted link and a link opened from elsewhere connect
without notifications, and the app says so. The secret is used once, to prove
the notification keys, and then thrown away; it never leaves the phone.

> The computer's `/pair` page and its code do not yet carry the third part:
> that is the server's side of contract version 3 (T-151 follow-up). Until
> then every pairing connects without notifications, as with an older
> computer.

### An older computer

A computer whose MindFlock predates notifications (no `push_contract` in its
answer) still connects; the app shows "Connected to <computer>" with the line
"Notifications are off for this computer" and says to update it. A computer on another contract
version does the same. A computer that answers with notification keys whose
proof doesn't match is refused outright, and the new sign-in is handed back.

## Several computers

Each connected computer is one row in **Computers** (the button at the top of
the app, or the **Computers** quick action on the app icon). Tap a row to
switch. A link in one computer's page to another connected computer switches
natively. Scanning a computer you already have replaces the old connection
and signs the old one out.

Swipe a row to **Sign out**: the computer forgets this iPhone, and the app
deletes its keys. To connect again, scan its code.

## What the app will load

The web view shows **only the computers you connected**, and only the one you
are looking at:

- Navigations, redirects and new windows to any other origin are refused. A
  link you tap to somewhere else opens in Safari; nothing else opens at all.
- A content rule list blocks every request (images, scripts, `fetch`,
  WebSockets, frames) to any origin that isn't a connected computer. If the
  list can't be built, the app loads nothing.
- Custom schemes (`mindflock:`, `tel:`, …), `data:` and `file:` pages are
  refused.
- The bridge (`window.mfshell`) answers only the main frame of the computer
  showing.

## Where the sign-in goes

- The sign-in for each computer lives in the iPhone's Keychain, **on this
  iPhone only** (it isn't backed up to iCloud or moved to a new phone), readable
  after the first unlock so a notification can be answered while the phone
  is locked.
- The app sends it only to the computer's **https** addresses (Tailscale
  Serve, `*.ts.net`), and only after the computer proves it is the same
  computer: a signed hello (`GET /api/mobile/hello`) whose signature by the
  identity key covers the host, a fresh nonce and the list of addresses.
- In the web view it is a session cookie, HttpOnly, never written to disk;
  page script can't read it.
- It never appears in a log.

A computer reachable only over plain http (a Tailscale address without
https, a LAN address) connects, but the app won't open it: it says
"<computer> isn't reachable over https yet" and asks you to turn on **Make
reachable** on the computer (Settings, Your computers). The iPhone simulator
is the one exception: it may use a computer on `127.0.0.1`.

## When a computer doesn't answer

The app checks the computer showing every 5 seconds (`GET /api/remote/hello`,
which is public: no sign-in is sent). After **10 seconds without an answer**
the page gives way to a native screen. It names the cause only when the
evidence shows it:

| The app says | When | Evidence |
|---|---|---|
| Can't reach <computer>. It may be asleep, or this iPhone is off its network. | Nothing answers, the iPhone has a network and, for a Tailscale address, Tailscale is on | every address timed out or refused; the network path is up; a `100.64.0.0/10` address is on the iPhone |
| This iPhone is not on your Tailscale network. | Every address is a Tailscale one and the iPhone has no Tailscale address | the network path is up, no `100.64.0.0/10` address on any interface |
| No internet connection. | The iPhone has no network | the network path is down, or every call failed as "not connected to the internet" |
| This iPhone was signed out of <computer> from the computer. | The computer turned the sign-in down | 401 at the signed hello or from the page |
| <computer> runs MindFlock <version>. | It answers but has no signed hello, and its version is older than 1.0 | 404 at `/api/mobile/hello`, `version` from `/api/remote/hello` |
| This address didn't prove it is <computer>. | Something answers, but its signature doesn't match | the signed hello failed its check |
| Can't reach <computer>. This iPhone can't tell why: … | The evidence disagrees, or isn't there | anything else |

Under the title: **Last reached 10:14 pm.** (or "yesterday …", or a date),
from the last answer this iPhone had, kept on the iPhone. Then:

- **Try again**, and a new try every 10 seconds by itself, and whenever the
  network changes. When the computer answers, its page comes back.
- **Use <other computer>** when another connected computer answers (the app
  checks the others with the same signed hello). At launch, if the last
  computer doesn't answer and another does, the app opens the other one and
  says "<computer> is not answering. Showing <other>."
- **Open Tailscale** when Tailscale is off (or may be).
- **Computers**, when there are others to switch to.
- **Look at how things were at 10:14 pm**: the last-seen view (below).
- A Dispatch box, **Send when <computer> is back** (below), on a computer
  this iPhone may type to.

A computer with an older MindFlock can't prove who it is, so the app sends
it no sign-in and doesn't load its page: it gets this native screen instead
of the page with a banner.

### The last-seen view

While the page shows, the app keeps a short summary of the flock (every
30 seconds): the needs-you count, which sessions are working or quiet, and
each one's task line. Not the terminal, the prompt, a diff or an answer. It
is a file on this iPhone only (protected until the first unlock, not backed
up), replaced each time and deleted when you sign out of the computer.

It opens as a sheet titled "<computer> · last seen" that says **How things
were at 10:14 pm. Read-only: nothing here can be answered or changed.** It
has no buttons but **Done**.

### Held text

Text typed into the Dispatch box while the computer doesn't answer is
**held** on this iPhone ("Held · goes when <computer> is back"; the ✕
discards it). Only Dispatch text is ever held: an answer to an agent (a Yes,
a No, a reply) is never queued and never sent later.

When the computer answers again, the app says "Sending your held message to
<computer> in 5 s" with **Undo**, then sends it once and says "Sent your held
message to <computer>." Text held for more than an hour asks "Still send
this?" first.

"Once" is kept by the computer when it can, by the app when it can't. Before
sending, the app lists the computer's Dispatch messages (`GET /api/dispatch`).

**A computer that says `request_ids: true`** (docs/web-api.md,
`POST /api/dispatch`): each held text has its own random id, made when it
was held and kept in the held file with it. The app writes "being sent" to
the file, then sends the text with that id as `request_id`. If the answer is
lost (the app is killed, the network drops), the next time the computer
answers the app simply sends the same request again. The computer remembers
the id: a repeat is answered with what the first send became
(`replayed: true`) and nothing is sent twice, so the app says "Your held
message had already reached <computer>. It was not sent again."

What can still go wrong with request ids, said plainly:

- The computer remembers its last 500 request ids. If more than 500 other
  messages carrying ids reached it between the lost answer and the repeat,
  the repeat is taken as new and sent again.
- If, at the repeat, the computer no longer says `request_ids: true` (its
  MindFlock was replaced by an older one), the app doesn't guess: it asks
  "This may already have been sent. Send it again?"

**A computer that doesn't say it** (an older MindFlock) gets no request id,
and the app keeps "once" itself:

1. Before sending, the app writes the ids of the messages it listed to the
   held file, with the text marked as being sent.
2. It sends. A good answer gives the new message's id, which the app keeps
   and the held text is gone.
3. If the app is killed, or the answer is lost, between the send and the
   answer, the next time the computer answers the app lists the messages
   again. A message that is new since step 1, has the same text and isn't
   one the app already counted means it was sent: nothing is sent again.
   If there is no such message, it wasn't sent, and it goes once.

What can still go wrong that way:

- If, in that window, someone sends the **same text** from another device,
  the app counts that message as its own and doesn't send its copy.
- If the computer's list moved on too far to tell (it keeps the last 50, and
  the ids seen before are gone), or was cleared, the app doesn't guess: it
  asks "This may already have been sent. Send it again?" with **Send** and
  **Discard**.
- If the list was cleared after the message landed and there were no
  messages before it, the app can't see that it was sent, and sends it
  again.

Either way, a computer whose MindFlock has no Dispatch keeps the text held,
and says so.

A computer that refuses the text (too long, this iPhone may only answer)
says why, and the held text stays until you discard it.

## Face ID

When a computer is connected, the app asks for Face ID (or the iPhone's
passcode, or Touch ID) **each time it is opened** ("When opening").
Computers › Face ID (or Passcode) changes that to **After 5 minutes** away or
**Never**. While locked, the app
shows only the logo and "MindFlock is locked"; it draws no session before
unlocking. The cover goes up the moment the app stops being in front, so the
picture in the app switcher is the cover too, and the keyboard is put away.
An iPhone with no passcode set has nothing to unlock with, so the app opens
unlocked and says so in that setting.

A Yes from the Lock Screen asks for Face ID as well; that is the
notifications' part (T-157).

## First launch

1. **Scan the code on your computer** (or **Paste a link instead**, or **Try
   a demo flock**).
2. Once connected, if the computer can send notifications: **Connected to
   <computer>**, a picture of what one looks like (a real waiting card from
   the computer when there is one, otherwise an example marked "Example"),
   and **Turn on notifications** or **Not now**. Turning them on is when
   iOS asks.
3. The flock.

## The demo flock

**Try a demo flock** opens a made-up flock: a "Demo computer" with three
cards to go through and six sessions. A band at the top of every demo screen
says **DEMO · Demo flock · nothing here is real** with **Leave the demo**.
Yes, No (a No asks for a note) and Dispatch change only the demo, and each
says so ("Done in the demo: nothing was sent."). It needs no computer and no
network, and nothing in it is stored. It is what Apple's reviewer uses.

### How the demo and the last-seen view are shown

Both are drawn by the app itself (SwiftUI), never in the web view. The web
view's rules above don't change for them: no origin is added to what it may
load, and neither the demo nor the last-seen view opens a page.

## When something is wrong

| You see | What to do |
|---|---|
| This iPhone can't reach <computer> yet | The computer is reached through Tailscale: install Tailscale on the iPhone, sign in with the same account, turn it on, then **Try again**. |
| Can't reach <computer> | It may be asleep, or the iPhone is off its network. Wake it, then **Try again** (it tries by itself every 10 seconds), or use another computer. |
| This iPhone is not on your Tailscale network | Open Tailscale on the iPhone and turn it on. |
| No internet connection | Turn off Airplane Mode, or join a network. |
| <computer> runs MindFlock <version> | Update MindFlock on the computer. |
| This address didn't prove it is <computer> | Something else answered at its address. Check you're on your own network. |
| This may already have been sent. Send it again? | The app can't tell whether held text reached the computer. Look at Dispatch on the computer, then **Send** or **Discard**. |
| That code was already used, or it expired | Codes work once, for a few minutes. Make a new one in Settings › Your phone. |
| This computer doesn't take phone sign-ins | Turn on phone sign-ins in the computer's Settings › Your phone. |
| This isn't the computer whose code you scanned | The answer came from a different MindFlock, so nothing was saved. Scan the code again, on your own network. |
| The pairing was changed on the way | Something between the iPhone and the computer altered the notification keys, so nothing was saved. Scan again on your own network. |
| <computer> isn't reachable over https yet | Turn on Make reachable on the computer (Settings, Your computers). |
| This iPhone was signed out of <computer> from the computer | Someone signed it out in the computer's Settings › Your phone. Scan its code to connect again. |
| Notifications are off for this computer | The code was pasted or opened as a link, or the computer's MindFlock is older. Update it, then scan the code in the app. |
