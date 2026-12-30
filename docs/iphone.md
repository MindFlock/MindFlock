# The iPhone app

The MindFlock iPhone app shows your computer's phone page (`/m`) in a native
shell: scan the code on **Settings › Your phone** and you are on Needs you.
It adds what a browser tab can't: a scanner, a sign-in of its own for each
iPhone, notifications you answer from the Lock Screen, Face ID, an honest
"Can't reach" screen, widgets, a Live Activity, sharing, Siri and several
computers in one app. The source is `ios/` ([ios/README.md](../ios/README.md)
says how to build it); the contract between the app and the page is
[ios-bridge.md](ios-bridge.md). The App Store files are in
[ios/APP-STORE.md](../ios/APP-STORE.md), the privacy policy in
[ios-privacy.md](ios-privacy.md).

## What you need

- **MindFlock 1.0 or later running on your computer** (Mac, Windows or
  Linux), with phone sign-ins on (Settings › Your phone). There is no
  MindFlock cloud: without your computer the app has nothing to show but the
  demo.
- **Tailscale on the computer and on the iPhone**, signed in to the same
  account, and **Make reachable** on the computer (Settings › Your computers),
  which gives it an https name (`tailscale serve`).
- iOS 17 or later; following a session on the Lock Screen needs iOS 17.2.

The app sends its sign-in only to a computer's https address, and in 1.0 the
only https address a computer has is its Tailscale name. So the iPhone needs
Tailscale **at home too**, not only away from it: on the same Wi-Fi, a plain
`http://` address connects but the app won't open it (see "isn't reachable
over https yet" below). Reaching a computer without Tailscale is the release
after 1.0 (OD-71).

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

Swipe a row to **Sign out**: see [Signing a phone out](#signing-a-phone-out).

## Signing a phone out

**From the iPhone:** Computers › swipe the computer › **Sign out** (or press
and hold › *Sign this iPhone out*), then confirm "Sign this iPhone out of
<computer>?". In that order the app:

1. hands the sign-in back to the computer (`POST /api/mobile/phones/<id>/revoke`,
   over an address the computer has just proved is its own);
2. asks the push relay to delete this pairing's push addresses, and keeps
   asking at each launch until the relay says done; this pairing never
   registers again;
3. deletes the computer's sign-in and keys from the Keychain, its last-seen
   summary and held text, and its numbers in the widgets.

If the computer doesn't answer, the iPhone is still signed out on its side
and says "Signed out on this iPhone. <computer> didn't answer, so sign this
iPhone out there too, in Settings, Your phone."

**From the computer:** Settings › Your phone lists each paired iPhone; signing
one out there ends its sign-in at once. The iPhone learns it at its next call
("This iPhone was signed out of <computer> from the computer") and deletes
that computer's keys; notifications for it stop.

**Deleting the app** cannot tell anyone: the computer keeps the iPhone in its
list until you sign it out there, and the relay deletes the push addresses
when Apple says they no longer work, at the latest after 30 days unused. A
new install starts clean: it deletes anything an old install left in the
Keychain (iOS keeps Keychain items across a reinstall), and you scan again.

**Scanning a computer you already have** replaces the old pairing and signs
the old one out.

## What the relay sees

Notifications need one small server run by MindFlock, the push relay,
because Apple delivers a push only from a server holding the app maker's key.
This paragraph is the relay's own account (its source is
`relay/mindflock_relay/disclosure.py`), and the app shows it word for word in
Computers › **About**:

> Apple delivers notifications to an iPhone app only from a server that holds the app maker's key, and your computer cannot hold it. So MindFlock runs one small push relay between your computer and Apple. When you pair your phone, your computer and your phone make a key that only the two of them have. Your computer locks each notification with that key; the relay hands the locked note to Apple, and only your phone and your computer can open it. The relay never sees a session name, a headline, code, or anything else you or your agents wrote. It keeps your phone's push addresses from Apple (with a random label for each Live Activity), whether the app is a test build, a check value that lets it recognise calls from your computer (your key cannot be worked out from it), and when these were registered and last used. For each notification it sees the kind of card (such as "asks you" or "ready to review"), the time, and the locked note's size, rounded up to one of four sizes; for a Live Activity, whether it starts, updates or ends, and the size of each locked part, rounded up to one of three sizes. Its log has one line for each call: which call it was, the kind of card, the result, how long it took and the time, with no internet address, push address, label or check value, so no line points to your phone; the relay deletes its log files after 14 days. Like any server, it sees the internet address your computer and phone call from: it uses it only to limit how often one address can call and how many of its calls run at once, and to notice a proxy that is set up wrong; it never writes it down, and forgets it about an hour after its last call, or about a day after a phone last registered from it. Apple sees what the relay sends it. Your answers go straight from your phone to your computer, never through the relay. A push address is deleted when Apple says it no longer works, and at the latest after 30 days without use. The relay's code is published, so you can read it or run your own.

What the phone itself sends the relay: Apple's push address for the app, the
Live Activity start address (iOS 17.2+), whether it is a test build, and for a
followed session the Live Activity's address under a random label; each call
signed with the pairing's sender token, never the computer's sign-in
(`ios/MindFlock/Notifications/PhoneRelay.swift`). A pasted link or an older
computer pairs without notifications, and then the phone never calls the
relay for that computer. The relay's full account, sentence by sentence with
the code and test behind each, is
[relay/WHAT-THE-RELAY-SEES.md](../relay/WHAT-THE-RELAY-SEES.md).

The relay is not running yet (relay/OPERATIONS.md): until it is, a build
pairs and works but gets no notifications.

## About

Computers › **About** (and *About MindFlock* on the first screen, before any
pairing) shows the app's version, the privacy policy, and the paragraph
above. The policy's address is `MF_PRIVACY_POLICY_URL` in
`ios/Config/MindFlock.xcconfig`; while it is empty the row says "Not set in
this build".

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
  After a short stall the page comes back **as it was**: the card you had
  open and the words you typed stay, and the page reconnects by itself. The
  app loads the page afresh only when it no longer answers, when the computer
  answers at another address, or when the native screen showed for more than
  2 minutes. A notification you open meanwhile waits, then opens its card on
  the page that came back. The keyboard goes away while the native screen
  shows; the words stay in the page.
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

## Widgets

Home Screen: **Need you** (small: the count, the question on top, and when
the number is from) and **Your flock** (medium: incoming › on routes › need
you, usage, and any other computer that is off). Lock Screen: the count in a
circle, and a line above the clock ("3 need you · 2:14 pm"). They show the
computer the app shows, and a tap opens Needs you.

Every number says when it is from. After 5 minutes it turns grey with a
clock beside the time, so an old number is never taken for now; a number
the computer didn't send shows **–**, never 0. The app refreshes them each
time it talks to the computer; a notification moves the count as it arrives,
so the widget matches the page within one push.

## Following a session (Live Activity)

On a session's page, ⋯ › **Follow on the Lock Screen** shows it on the Lock
Screen and in the Dynamic Island: its step ("Step 3 of 5 · Run the tests"),
the dots of its route, and, when it needs you, its question. One session at a
time: following another replaces it. To stop, the followed session's ⋯ has
**Stop following on the Lock Screen**, or swipe it away on the Lock Screen;
the computer stops too.
It needs iOS 17.2 or later, Live Activities allowed for MindFlock (Settings ›
MindFlock), and notifications set up with that computer; otherwise the page
doesn't offer it.

## Sharing to Dispatch

In Safari (or any app), Share › **MindFlock** sends a link or text to
Dispatch. The sheet says where it goes (**To: Dispatch on studio-laptop**, or
a choice when several computers are connected), shows what goes, and takes
an optional line of your own. Nothing is sent until you press **Send to
Dispatch**. Pictures and files are left out, and the sheet says so.

If the answer is lost on the way, **Send again** is safe with a current
MindFlock: the computer takes the same thought once. With an older one the
sheet says to look at Dispatch on the computer instead.

## Siri and Shortcuts

- **"Tell my agents with MindFlock"**: asks what to say, then asks *Send …
  to Dispatch on studio-laptop?* before it sends.
- **"What needs me in MindFlock"**: the count, and the question on top if
  your Lock Screen setting allows it. When the computer can't be reached, it
  says the last count and when it was from.
- **"Open a session in MindFlock"**: opens that session's page. Nothing is
  sent.

They act on the computer the app shows. Computers › **Lock Screen and Siri**
lists them.

## Dictation

The Dispatch mic uses the iPhone's own speech recognition, **on the device**:
nothing you say leaves the iPhone for it. Where your language has no
on-device recognition, the page uses its own. iOS asks for the microphone and
speech recognition the first time.

## Links

`mindflock://home`, `mindflock://session/<name>`, `mindflock://needs-you`,
`mindflock://needs-you/<card id>`, `mindflock://projects/<id>`,
`mindflock://dispatch?text=…` and `mindflock://computers` open the app at
that place (after Face ID when it is locked). A link never answers, sends or
connects by itself: a Dispatch link only fills the box, and a pairing link
asks first. The full list is in [ios-bridge.md](ios-bridge.md#links-mindflock).

### Cards that only open

A finish line (is this what "done" means for the project?) deserves the
whole page, its points read before you agree, so its notification shows its
headline and one button, **Open in MindFlock**, which opens that card in the
page. So does a notification for a kind of card newer than the app: it
never shows Yes or No it can't stand behind. Fields the app doesn't know are
ignored, on every native screen and widget.

## The Lock Screen setting

Computers › **Lock Screen and Siri** › *Session and headline* (the default)
or *Only "A session needs you"*. It covers the widgets, the Live Activity,
notifications and Siri's answer. iOS's **Show Previews** (Settings ›
Notifications › MindFlock) counts too, and the stricter wins: *Never* hides
names and headlines like the minimal choice; *When Unlocked* hides them while
the iPhone is locked.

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
network, and nothing in it is stored. It is what Apple's reviewer uses:
`ios/MindFlockUITests/ReviewerPathUITests` taps through it from a fresh
install, as a reviewer would, and makes the App Store screenshots
(`ios/scripts/app_store_shots.sh`).

### How the demo and the last-seen view are shown

Both are drawn by the app itself (SwiftUI), never in the web view. The web
view's rules above don't change for them: no origin is added to what it may
load, and neither the demo nor the last-seen view opens a page.

## When something is wrong

| You see | What to do |
|---|---|
| This iPhone can't reach <computer> yet | The computer is reached through Tailscale, at home too: install Tailscale on the iPhone, sign in with the same account as the computer, turn it on, then **Try again**. |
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
| <computer> isn't reachable over https yet | The app opens a computer only at its https (Tailscale) name. Turn on Make reachable on the computer (Settings, Your computers), and Tailscale on both. |
| This iPhone was signed out of <computer> from the computer | Someone signed it out in the computer's Settings › Your phone. Scan its code to connect again. |
| Notifications are off for this computer | The code was pasted or opened as a link, or the computer's MindFlock is older. Update it, then scan the code in the app. |
| A widget shows **–** | The computer didn't send that number, or this iPhone hasn't reached it yet. Open MindFlock. |
| A widget's number is grey, with a clock | It is from the time shown. Open MindFlock to refresh it. |
| No Follow on the Lock Screen | It needs iOS 17.2 or later, Live Activities on for MindFlock in Settings, and notifications set up with that computer. |
| No word back from <computer> (sharing) | **Send again** is safe: the computer takes it once. With an older MindFlock, look at Dispatch on the computer first. |
| Notifications stopped for one computer | Look in Computers: "No notifications" means it paired from a pasted link or an older MindFlock; scan its code in the app. If it was signed out on the computer, the app says so when it next reaches it. |

### A checklist for "Can't reach"

1. Is the computer awake, with MindFlock running? Open it there.
2. Is Tailscale on, on the iPhone, signed in to the same account as the
   computer? (The screen offers **Open Tailscale** when it can tell it is
   off.)
3. Does the computer have its https name? Settings › Your computers › Make
   reachable on the computer.
4. Was this iPhone signed out on the computer? The screen says so; scan the
   code again.
5. Still nothing: **Use <other computer>** if you have one, **Look at how
   things were** for the last state, and type into Dispatch: it is held and
   goes when the computer is back. A Yes or a No is never held.

## For the owner: what only your Apple account can do

In this order. Nothing below has been done; every file named is in the
repository, ready. The App Store details (the name, export
compliance, likely refusals, every blank) are in
[ios/APP-STORE.md](../ios/APP-STORE.md).

1. **The store name (OD-75)** is chosen: "MindFlock: Coding Agents", in
   `ios/fastlane/metadata/en-US/name.txt`. Step 7 shows whether it is free.
2. **Choose the bundle id** under a domain you control and write it in
   `MF_BUNDLE_ID` (`ios/Config/MindFlock.xcconfig`; `ai.mindflock.app` is a
   placeholder). The extensions follow it: `<id>.NotificationService`,
   `<id>.Widgets`, `<id>.Share`.
3. **Team id.** developer.apple.com › Membership: put it in an untracked
   `ios/Config/Local.xcconfig` as `DEVELOPMENT_TEAM = …` and add
   `#include? "Local.xcconfig"` at the end of `MindFlock.xcconfig` on your Mac
   only (ios/README.md › Signing). Never commit it.
4. **Register the identifiers** (Certificates, Identifiers & Profiles ›
   Identifiers): the app id with **Push Notifications** and **App Groups**
   (`group.<id>`) and Keychain sharing; `<id>.NotificationService`,
   `<id>.Widgets` and `<id>.Share`, each with the same app group. The
   entitlements are already in `ios/Config/*.entitlements`.
5. **The push key and the relay.** Make an APNs key (Keys, team-scoped,
   production), deploy the relay with it as relay/OPERATIONS.md says, turn
   off the host's request logs (OPERATIONS.md §3), and put the relay's
   address in `MF_PUSH_RELAY_URL`.
6. **Publish the privacy policy.** Fill the blanks in
   [ios-privacy.md](ios-privacy.md) (date, your name as seller, a contact, the
   relay's host), publish that section on an https page, and put its address
   in `MF_PRIVACY_POLICY_URL` and in
   `ios/fastlane/metadata/en-US/privacy_url.txt`. A support page too
   (`support_url.txt`).
7. **Create the app record** in App Store Connect (My Apps › +): the name,
   the bundle id, SKU, primary language English (U.S.). This is when you learn
   whether the name is free.
8. **Archive and upload a build.** In Xcode, signed in with your account:
   Product › Archive (scheme MindFlock, Any iOS Device), then Distribute App
   › App Store Connect. Check the exported entitlements say
   `aps-environment = production` (or set `MF_APS_ENVIRONMENT = production`
   first). The encryption question is answered by `ITSAppUsesNonExemptEncryption`
   = NO in `ios/Config/Info.plist`: confirm it is right (ios/APP-STORE.md ›
   Export compliance).
9. **TestFlight, internal**: add yourself, install from TestFlight on your
   iPhone, scan the code on your computer, and answer a card from a
   notification while the phone is locked. Use `release_notes.txt` as "What to
   Test".
10. **TestFlight, external**: make a group, add testers, submit the build for
    Beta App Review with the review notes
    (`ios/fastlane/metadata/review_information/notes.txt`) and your contact
    (`first_name.txt`, `last_name.txt`, `phone_number.txt`,
    `email_address.txt`). The ticket's acceptance: an external tester installs,
    pairs and answers a card from a notification.
11. **App Privacy** (App Store Connect › App Privacy): answer as
    [ios-privacy.md › App Privacy answers](ios-privacy.md#app-privacy-answers)
    says, with the policy's address.
12. **The listing**: paste each file of `ios/fastlane/metadata/en-US/` into
    its field (subtitle, promotional text, description, keywords, support and
    marketing URLs), `copyright.txt`, the categories, and the age rating
    questionnaire. Upload `ios/fastlane/screenshots/en-US/6.9-inch_*.png` to
    the large Dynamic Island slot and `6.3-inch_*.png` to the medium one.
13. **Submit for review** when notifications are solid (OD-72): the same notes,
    and a short screen recording with a real computer if you can (its link
    goes on the last line of `notes.txt`).
