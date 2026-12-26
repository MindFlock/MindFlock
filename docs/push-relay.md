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
**Not built yet:** the switch is T-153's and the phone's side T-157's, and the
paragraph above leaves it out until both ship. Off will mean the computer sends the
relay nothing at all, keeps nothing to send later but that background note, and the
phone asks the relay to delete its push addresses; notifications then come only while the app is open.
[relay/CONTRACT.md](../relay/CONTRACT.md) §6 defines exactly what the switch must do.

## Running your own

The relay's code is in [`relay/`](../relay/README.md). A person who builds the app
themselves will be able to run their own relay with their own Apple key and point the
app and the computer at it: [relay/OPERATIONS.md](../relay/OPERATIONS.md) §10.

## More

- [relay/CONTRACT.md](../relay/CONTRACT.md): keys, the sealed-note format, every call and answer (contract version 3).
- [relay/DECISIONS.md](../relay/DECISIONS.md): each security decision and what was turned down.
- [relay/APPLE.md](../relay/APPLE.md): the Apple push details the relay relies on, with sources.
- [relay/OPERATIONS.md](../relay/OPERATIONS.md): the steps to host it, the Apple key, monitoring, retention, deleting data.
