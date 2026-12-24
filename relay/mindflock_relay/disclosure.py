"""The paragraph "What the push relay sees", word for word.

This text is meant to be shown as it is in the iPhone app (Settings › About)
and in the docs. It appears verbatim in ``relay/WHAT-THE-RELAY-SEES.md`` and
``docs/push-relay.md``; ``tests/unit/relay/test_disclosure.py`` fails if
either copy drifts, and holds each sentence it can to the code (the claim
table in WHAT-THE-RELAY-SEES.md names the test for each).

Change a sentence only together with the code it describes.
"""

TITLE = "What the push relay sees"

WHAT_THE_RELAY_SEES = (
    "Apple delivers notifications to an iPhone app only from a server that holds the "
    "app maker's key, and your computer cannot hold it. So MindFlock runs one small "
    "push relay between your computer and Apple. When you pair your phone, your "
    "computer and your phone make a key that only the two of them have. Your computer "
    "locks each notification with that key; the relay hands the locked note to Apple, "
    "and only your phone can open it. The relay never sees a session name, a headline, "
    "code, or anything else you or your agents wrote. It keeps your phone's push "
    "addresses from Apple (with a random label for each Live Activity), whether the app "
    "is a test build, a check value that lets it recognise calls from your computer "
    "(your key cannot be worked out from it), and when these were last used. For each "
    'notification it sees the kind of card (such as "asks you" or "ready to '
    "review\"), the time, and the locked note's size, rounded up to one of four sizes; "
    "for a Live Activity, whether it starts, updates or ends. Like any server, it sees "
    "the internet address your computer and phone call from: it uses it only to limit "
    "how often one address can call, never writes it down, and forgets it an hour after "
    "the last call. Apple sees what the relay sends it. Your answers go straight from "
    "your phone to your computer, never through the relay. A push address is deleted "
    "when Apple says it no longer works, and at the latest after 30 days without use. "
    "You can turn the relay off on your computer: it then stops calling the relay, your "
    "phone asks the relay to delete its push addresses, and notifications come only "
    "while the app is open. The relay's code is published, so you can read it or run "
    "your own."
)
