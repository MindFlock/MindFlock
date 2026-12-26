# The push relay: iPhone notifications MindFlock cannot read

The push relay, which is to carry iPhone notifications that MindFlock cannot read,
is written and tested but **not deployed**: there is no host, no domain, no Apple key
and no Apple registration for it, and no phone or computer talks to it. This page describes the design and what the relay will do
once the owner sets it up ([relay/OPERATIONS.md](../relay/OPERATIONS.md)).

The iPhone app (SPEC §11.1) is meant to get a notification when a session needs you,
through one small service MindFlock will run: the push relay. Your computer will seal
each notification for your phone, the relay will pass the sealed note to Apple, and
only your phone (and your computer, which sealed it) will be able to open it. This is
not the peer-link relay ([peer-link.md](peer-link.md)), which carries traffic between
two people's MindFlocks; the push relay carries only sealed notifications to your own
phone.

## What the push relay sees

The app is to show this paragraph in Settings › About, word for word, once the relay
runs. It is written in the present tense for that moment; until then it describes
code, not a running service:

Apple delivers notifications to an iPhone app only from a server that holds the app maker's key, and your computer cannot hold it. So MindFlock runs one small push relay between your computer and Apple. When you pair your phone, your computer and your phone make a key that only the two of them have. Your computer locks each notification with that key; the relay hands the locked note to Apple, and only your phone and your computer can open it. The relay never sees a session name, a headline, code, or anything else you or your agents wrote. It keeps your phone's push addresses from Apple (with a random label for each Live Activity), whether the app is a test build, a check value that lets it recognise calls from your computer (your key cannot be worked out from it), and when these were registered and last used. For each notification it sees the kind of card (such as "asks you" or "ready to review"), the time, and the locked note's size, rounded up to one of four sizes; for a Live Activity, whether it starts, updates or ends, and the size of each locked part, rounded up to one of three sizes. Its log has one line for each call: which call it was, the kind of card, the result, how long it took and the time, with no internet address, push address, label or check value, so no line points to your phone; the relay deletes its log files after 14 days. Like any server, it sees the internet address your computer and phone call from: it uses it only to limit how often one address can call and how many of its calls run at once, and to notice a proxy that is set up wrong; it never writes it down, and forgets it about an hour after its last call, or about a day after a phone last registered from it. Apple sees what the relay sends it. Your answers go straight from your phone to your computer, never through the relay. A push address is deleted when Apple says it no longer works, and at the latest after 30 days without use. The relay's code is published, so you can read it or run your own.

Each sentence is held to the code by a test; the table is in
[relay/WHAT-THE-RELAY-SEES.md](../relay/WHAT-THE-RELAY-SEES.md).

## How it is meant to fit together

1. **Pairing.** When the phone pairs with a computer, each makes a key pair and they
   swap public keys, each checked against a secret that only the QR carries. From
   the keys and that secret both derive the same lock key and a sender token. The
   relay is not part of pairing.
2. **The phone registers** its Apple push address with the relay, using the sender
   token. The relay keeps the address and a hash of the token. The phone tells the
   computer whether the relay said the registration is proven. From pairing until
   Apple accepts a notification, the computer sends a background note to prove it
   (at once when told it is not proven, then about once a day), because the relay
   deletes a registration a day after it started unless Apple accepts a
   notification for it.
3. **A card opens** on the computer. The computer seals the card (session, headline,
   buttons) with the lock key, pads it to one of four sizes, and sends the relay the
   sealed note and the card's kind.
4. **The relay** checks the token, the kind (from a fixed list) and that the note is
   padded and sealed in shape, and hands Apple a notification with fixed words
   ("MindFlock · A session needs you"), the kind as its category, and the sealed note.
5. **The phone** opens the note in its notification extension and shows the real card
   with its two buttons. An answer goes straight to the computer.

Live Activities (a followed session on the Lock Screen) work the same way, with the
activity's state sealed, tied to that activity and numbered, so the phone always
shows the newest.

## Turning it off

OD-69 asks for the relay on by default, with a plain off switch on the computer.
The computer's side is built (T-153); the phone's side is T-157's, and the paragraph
above leaves the switch out until both ship.

The switch is the setting `notifications.app_push` (on by default). The relay's
address is `notifications.app_push_relay`, **empty by default**: no relay is hosted
yet, so MindFlock ships no address and invents none, and with none it never calls
anything. `MINDFLOCK_PUSH_RELAY` sets the address for tests and for people who run
their own relay. Both are this computer's own and are never synced to your other
devices. An address must start with `https://` (plain `http://` only for this
computer itself, such as `http://127.0.0.1:8080`) and may not carry a user name,
password, query or fragment; any other is refused with one sentence and treated as
no address.

The switch counts as on only while the setting is on **and** an address is set. Every
answer the computer gives a paired iPhone app carries it as `X-MindFlock-Push: on` or
`off`, read at that moment. Off means, from the moment the setting is saved: no
request of any kind to the relay, not even a DNS lookup of its name, and nothing kept
to send later but the background note that proves a phone's registration, which goes
when the switch is on again. Switching on makes every paired phone need that proof at
once. The phone, on hearing `off`, asks the relay to delete its push addresses;
notifications then come only while the app is open.
[relay/CONTRACT.md](../relay/CONTRACT.md) §6 defines exactly what the switch must do.

## The computer's sender

`backend/web/core/push_sender.py` sends to every paired phone that set up push, as
[relay/CONTRACT.md](../relay/CONTRACT.md) §4 says, and agrees state for state with
the reference client `relay/mindflock_relay/client.py` (a test drives both on the
same random answers).

- **What it keeps, per phone, on disk** (`phone_push.json`, beside `phones.json`):
  whether the relay's registration still needs proving, when the next proving note
  is due, when the phone was last heard from, whether its pushes are held after a
  `410`, the pause a `429` asked for, and when the last notification was accepted.
  A restart neither forgets a proof that is owed nor starts its day again.
- **The proving note** goes at once after pairing, switching on, or the phone's word
  that its registration is not proven; 10 minutes after a try that failed (or the
  relay's `Retry-After`, if longer); 23 hours after a `404` or `410`; and stops after
  30 quiet days until the phone's next word. A timer checks every minute, so it goes
  at most a minute late (the contract allows five).
- **Each answer**: `202` proves the registration and ends a hold; `410` holds that
  phone's pushes until its word or a `202`; `404` shows "Your phone is not set up for
  notifications" on its row; `429` drops the push and pauses that phone until
  `Retry-After`; `408`, `502`, `503`, `500` and no answer drop the push; `400`, `401`
  and `413` are faults in MindFlock and are never retried. Nothing is queued for later
  and nothing dropped is sent again.
- **How it calls**: off the server's event loop, on at most 4 worker threads, one call
  at a time per phone (a slow phone never holds up another), 5-second timeouts, and
  redirects are never followed (a redirect would carry the phone's relay token
  somewhere else). It deliberately ignores proxy settings (`HTTPS_PROXY` and the
  like): a proxy that inspects TLS would see that token, and "off sends nothing" can
  only be checked with no other party in the way. The ntfy channel's client also
  ignores them.
- **Nothing readable leaks**: no key, token, the phone's own id (`phone_uid`), push
  address or card text in a log line, an error, an event or the status.
- **Signing a phone out** sends the relay one request to delete that phone's
  registration, with its old token, while the switch is on; it never holds up the
  sign-out. A phone list (`phones.json`) that is missing or can't be read says
  nothing about who is paired: nothing is sent to any phone and no keys are
  deleted until it reads again. A push store that can't be looked at is never
  taken for an empty one either.
- **One sender per MindFlock home**: two servers on one home share the paired
  phones, so the first to need the relay takes a lock (`push_sender.lock`
  beside `phone_push.json`) and holds it while it runs. The other sends nothing
  at all (no card, clear, Live Activity or proving note), and its Settings says
  so in one sentence ("Another MindFlock server on this computer sends the
  notifications to your phones, so this one sends none."). When the holder
  stops, the other takes over within seconds. Nothing takes the lock with no
  address set, nor while the switch is off and no phone needs marking. Only the
  holder writes what the switch did; a server with no address, or a
  `settings.json` that can't be parsed, sends nothing and marks nothing.

Settings reads `GET /api/mobile/push` (each phone's state in one plain sentence) and
can send one harmless test notification to a phone with `POST /api/mobile/push/test`
([web-api.md](web-api.md)).

## What the computer sends, and when

**Cards** (`backend/web/addons/notify_app.py`, the `app` channel beside the browser's
and ntfy's, with its own switch per notify rule in Settings). The computer watches the
same card list every Needs you surface draws (`GET /api/decisions`), not the session
events, so one card gives at most one notification per phone:

- a card that can be answered with a plain Yes or No goes once it has waited 5
  seconds (answered at the desk sooner: nothing), if the notify rule for its kind is on
  for the app ([web-api.md](web-api.md) lists which rule governs which card);
- the rule that wins over the others: a card that waits in the list and was never
  put on a phone while the switch was on is tried once on it;
- a card goes to a phone **at most once while it stays in the list**, whatever the
  relay answered: it is written down before the call, and if that can't be saved
  nothing is sent. A phone holds at most 64 cards still in the list; one more waits
  until one of them is answered;
- turning the switch back on never sends the cards that were **listed while it was
  off**: while off, the computer keeps looking, sends nothing, and notes on disk each
  card it lists for the first time (never by the card's time: a card's "since" is
  often when its agent went idle). A card that was already waiting before it went
  off, or is first listed after it came on, goes, also after a restart or when
  another server sends. A restart that numbers a waiting card anew keeps its place;
  if the computer was not running while the switch was off, its cards count as new
  (one extra push beats silence). The computer looks at once when the switch comes
  on;
- a push that never left (the switch went off under it, the phone list could not be
  read) is not counted as tried: a later look sends it. A pause the relay asked for
  (429) and a hold (410) drop it, as the contract says; a pause never lasts past an
  hour, even when the computer's clock is set back;
- a server with no relay address never takes the sending role, so it never silences
  one that has an address; a settings file that could not be read is read again at
  each recheck;
- like ntfy, a card about a session someone is looking at waits while they look,
  and while a desktop window is in use it waits until it is idle (at most an hour,
  then it goes);
- when the card is answered anywhere, or asks something else, the phone gets a
  background `clear` for it, also for cards answered while the computer was off,
  once the card is missing from two looks five seconds apart (answered from the
  phone: at once). A card still in the list is never cleared. While part of the
  list can't be read (just after a start, before the sessions are first read, a
  store that fails) nothing is cleared for ten minutes, then only the cards that
  part makes wait; new cards are never held back, and an answer to a card it lacks
  is told to try again rather than that the card is gone. A `clear` with no answer
  is tried at most three times (again after a minute, then after five). A card
  that comes back after its clear is sent again quietly, at most three times an
  hour;
- a restart numbers questions anew, so the same question (same session, kind,
  headline, Yes and No) comes back under a new id: its notification is replaced at
  once and quietly (a `clear` for the old id, the new one marked quiet), never rung
  again. The same question asked again while the server runs is a new notification;
- twenty cards at once are twenty notifications but one sound: the first the relay
  accepts rings, the others are marked quiet inside the sealed note.

Inside the sealed note: the card's answer id, the session's name, the computer's name,
the headline, its Look at line, the card's own Yes and No words, whether the No needs a
note, whether the Yes needs Face ID, the Needs you count for the badge and the session
as the notification's thread. Never more than the card shows.

**Live Activities** (`backend/web/core/phone_follow.py`): when the app follows a
session (`POST /api/mobile/follow`), the computer starts one through the relay and
sends an update when the session's state, as its sidebar row shows it, changes, at most
one try every 15 seconds (a try that failed counts), and looks again every 30 seconds
while anything is followed, so a change whose row came late, or a try that failed, is
never lost. It ends it when the session closes or the app stops following; the end is
tried up to three times (again after 30 seconds, then after two minutes), since a lost
end leaves a wrong Lock Screen. A server that does not send (another holds the
lock, or the switch is off) leaves the end written down, and the sending server
ends it. Just after a start nothing ends a follow for a missing
row until the sessions have been read once. A renamed session is still followed,
under its new name. The follow call waits for the relay's answer to the start: a start
the computer could not even send in time is called off, never sent later, and one that
got no answer is ended, so no activity is left that nothing updates or ends. A Live
Activity lasts eight hours on the phone; following the session again after that
starts a new one. At most 8 per phone.

**What the relay can see of it**: for a card, its kind (such as `k-permission`), the
time, and the sealed note's size rounded up to 256, 512, 1024 or 2048 bytes; a `clear`
is one more call of kind `clear`. For a Live Activity, a random 32-hex label that
names no session, whether it starts, updates or ends, and the size of each sealed part
rounded up to 256, 512 or 1024 bytes. So it can count how often your computer sends and
of which kinds, but not what any of it says, which session it is about, or the badge
number. Everything readable is inside the sealed parts.

## Running your own

The relay's code is in [`relay/`](../relay/README.md). A person who builds the app
themselves will be able to run their own relay with their own Apple key and point the
app and the computer at it: [relay/OPERATIONS.md](../relay/OPERATIONS.md) §10.

## More

- [relay/CONTRACT.md](../relay/CONTRACT.md): keys, the sealed-note format, every call and answer (contract version 3).
- [relay/DECISIONS.md](../relay/DECISIONS.md): each security decision and what was turned down.
- [relay/APPLE.md](../relay/APPLE.md): the Apple push details the relay relies on, with sources.
- [relay/OPERATIONS.md](../relay/OPERATIONS.md): the steps to host it, the Apple key, monitoring, retention, deleting data.
