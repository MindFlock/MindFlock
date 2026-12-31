"""Home's "talking to" target: an invented corpus of conversations, heavy in
follow-ups that name nothing, on the fleet of :mod:`router_seamless_corpus`.

Each thread is a conversation with one session: the field shows "Talking
to <it>" (the session the last message went to), and each line is typed in
order. What a line should do (``want``):

* ``@``: go to the session talked to (whatever it is by then);
* ``s:<title>``: that session (the line names it); talking to it after;
* ``new:<project>@<computer>``: new work there (``*``: any project);
* ``remind`` / ``idea`` / ``schedule``: your list, by a clear cue;
* ``look:<title>``: opens that session (a question about it);
* ``help``: a question about MindFlock itself;
* ``ask``: a question is right (the target lapsed and the words are vague);
* ``A or B``: either.

A line's ``tag`` says its kind. The kinds of line that went asked when the
owner's own prompts were replayed with nothing on screen, in the
proportions the lead counted (no picks: other-choice 667, which-session
406, session-or-new 356, opens-session 35, one-session 29, which-project 6,
ask-help 4): ``note`` (a note, a time, an idea-like aside, a pasted log),
``short`` (a short follow-up in common words), ``work`` (reads like new
work), ``open``, ``one`` (vague, one session near), ``project``, ``help``.
Then the lines that must still go by their words: ``named``, ``new``,
``remind``, ``press`` (the target changed by hand first) and ``lapsed``
(typed after the quiet time: Best place).

A third of the threads is held out, chosen by a hash of the thread's id
and fixed before any run (:func:`split`).
"""

from __future__ import annotations

import hashlib
from typing import Dict, List, Optional

#: A thread: (id, the session talked to first, [(text, want, tag, opts)]).
#: opts: ``{"press": title}`` the field changed by hand before the line;
#: ``{"lapsed": True}`` typed after the quiet time (the field shows Best
#: place).


def _t(tid: str, start: str, lines: list) -> dict:
    out = []
    for x in lines:
        text, want, tag = x[:3]
        opts = x[3] if len(x) > 3 else {}
        out.append({"text": text, "want": want, "tag": tag, "opts": opts})
    return {"id": tid, "start": start, "lines": out}


THREADS = [
    _t(
        "tax-1",
        "checkout-tax",
        [
            ("also round each line before the total, not after", "@", "note"),
            ("run the tests again", "@", "short"),
            ("the ontario one still shows 13.01", "@", "one"),
            ("note: quebec has two taxes, gst and qst, show both lines", "@", "note"),
            ("add a test for a cart with only exempt items", "@", "work"),
            (
                "tell coupon-codes the discount must come before tax",
                "s:coupon-codes",
                "named",
            ),
            ("and the code field should ignore case", "@", "short"),
        ],
    ),
    _t(
        "tax-2",
        "checkout-tax",
        [
            ("why did the ci fail", "@", "short"),
            (
                "Traceback (most recent call last):\n  File \"tax.py\", line 88, in line_total\n    rate = RATES[province]\nKeyError: 'NU'",
                "@",
                "note",
            ),
            ("nunavut is missing from the table, add it with 5%", "@", "work"),
            ("later we should load the rates from a file instead", "@", "note"),
            ("push it", "@", "short"),
            ("remind me at 4pm to check the tax pr", "remind", "remind"),
            ("one more thing, the receipt should show the province", "@", "note"),
        ],
    ),
    _t(
        "cart-1",
        "cart-badge",
        [
            ("make the badge a bit smaller on mobile", "@", "short"),
            ("it still overlaps the icon when the count is 3 digits", "@", "one"),
            ("cap it at 99+", "@", "short"),
            ("idea: animate the badge when an item is added", "idea", "note"),
            ("write a story for the badge in the component gallery", "@", "work"),
            (
                "show me price-page",
                "look:mac-mini::price-page or s:mac-mini::price-page",
                "open",
            ),
            (
                "@price-page the plans should use the same badge style",
                "s:mac-mini::price-page",
                "named",
            ),
        ],
    ),
    _t(
        "coupon-1",
        "coupon-codes",
        [
            ("codes should be case insensitive", "@", "short"),
            ("and trim spaces people paste in", "@", "short"),
            (
                "note for later: marketing wants codes that expire at midnight local time",
                "@",
                "note",
            ),
            ("add a limit of one use per customer", "@", "work"),
            ("the test for expired codes is flaky", "@", "one"),
            ("try freezing the clock in that test", "@", "short"),
            (
                "new session: add gift cards to the shopfront checkout",
                "new:shopfront@laptop or new:*@laptop",
                "new",
            ),
        ],
    ),
    _t(
        "csv-1",
        "export-csv",
        [
            ("the dates should be iso, not us format", "@", "short"),
            ("add the currency as its own column", "@", "work"),
            ("excel opens it with broken accents", "@", "one"),
            ("write the bom at the start of the file then", "@", "work"),
            (
                "note: finance imports this into their sheet every monday at 9",
                "@",
                "note",
            ),
            (
                "run it on last month's invoices and tell me how long it takes",
                "@",
                "short",
            ),
            ("ask report-csv to use the same date format", "s:report-csv", "named"),
            ("and the same column order where it can", "@", "short"),
        ],
    ),
    _t(
        "refund-1",
        "refund-api",
        [
            ("partial refunds should never exceed what was paid", "@", "note"),
            ("return a 422 with a clear message when they do", "@", "work"),
            ("what does stripe return for a refund on a disputed charge", "@", "short"),
            ("ok handle that case too, refuse it", "@", "short"),
            ("yes", "@", "short"),
            (
                "receipts-email should send a refund receipt too, tell it",
                "s:receipts-email",
                "named",
            ),
            ("with the refunded amount and the remaining total", "@", "short"),
        ],
    ),
    _t(
        "sync-1",
        "offline-sync",
        [
            (
                "when two phones edit the same note offline the second one wins, that's wrong",
                "@",
                "note",
            ),
            ("keep both and mark the conflict", "@", "short"),
            (
                "add a conflict screen that shows both versions side by side",
                "@",
                "work",
            ),
            (
                "E/SyncWorker: conflict on note 4411 rev 7 vs 8\nE/SyncWorker: dropping local change",
                "@",
                "note",
            ),
            (
                "that's the log from the old build, try again on the new one",
                "@",
                "short",
            ),
            ("idea: show a small dot on notes that were merged", "idea", "note"),
        ],
    ),
    _t(
        "search-1",
        "handbook-search",
        [
            ("search should find words in headings first", "@", "short"),
            ("index the code blocks too but rank them lower", "@", "work"),
            ("the results page jumps when you type fast", "@", "one"),
            ("debounce it, 150 ms", "@", "short"),
            ("note: the handbook will move to a new domain in march", "@", "note"),
            (
                "tell sidebar-nav to leave room for the search box",
                "s:sidebar-nav",
                "named",
            ),
            ("about 240px wide on desktop", "@", "short"),
            ("and hide it on phones", "@", "short"),
        ],
    ),
    _t(
        "pager-1",
        "pager-alerts",
        [
            (
                "page only after five minutes over the line, not on one spike",
                "@",
                "note",
            ),
            ("memory at 90% for 5 min, disk at 85%", "@", "short"),
            ("write a runbook link into each alert", "@", "work"),
            ("test it by filling the disk on staging", "@", "short"),
            ("at night page the backup person too", "@", "note"),
            (
                "every monday at 9 send me a summary of last week's pages",
                "schedule or @",
                "remind",
            ),
        ],
    ),
    _t(
        "ci-1",
        "ci-cache",
        [
            ("cache the pip downloads keyed on the lock file", "@", "short"),
            ("and node_modules for the docs job", "@", "short"),
            ("how much faster is it now", "@", "short"),
            ("the cache restore step fails on the windows runner", "@", "one"),
            ("skip the cache there for now and leave a comment", "@", "short"),
            (
                "note: the runners get new images next week, the keys may need a bump",
                "@",
                "note",
            ),
            ("tell gpu-ci to use the same cache key scheme", "s:rig::gpu-ci", "named"),
            ("and the same restore fallbacks", "@", "short"),
        ],
    ),
    _t(
        "receipts-1",
        "receipts-email",
        [
            ("send the receipt as html with a plain text part", "@", "work"),
            ("put the logo at the top, 120px", "@", "short"),
            ("gmail clips it, the email is too long", "@", "one"),
            ("drop the footer links then", "@", "short"),
            (
                "note: legal wants the vat number on every receipt from january",
                "@",
                "note",
            ),
            ("add the vat number from the settings", "@", "work"),
            ("send me a test one", "@", "short"),
            (
                "remind me tomorrow at 10 to ask legal about the wording",
                "remind",
                "remind",
            ),
        ],
    ),
    _t(
        "icons-1",
        "app-icons",
        [
            ("the android adaptive icon is cut at the edges", "@", "one"),
            ("move the mark in by 8%", "@", "short"),
            ("export all the ios sizes again", "@", "work"),
            ("note: the designer sends the dark variant on friday", "@", "note"),
            ("use the old one until then", "@", "short"),
            ("commit and open a pr", "@", "short"),
            (
                "@dark-theme the icon will have a dark variant soon, leave a slot for it",
                "s:mac-mini::dark-theme",
                "named",
            ),
        ],
    ),
    _t(
        "nav-1",
        "sidebar-nav",
        [
            ("collapse all sections but the current one", "@", "short"),
            ("remember which ones were open between visits", "@", "work"),
            ("the arrow points the wrong way when closed", "@", "one"),
            ("flip it", "@", "short"),
            (
                "note: the docs team wants keyboard support, arrows and enter",
                "@",
                "note",
            ),
            ("add that now", "@", "short"),
            ("does it work with a screen reader", "@", "short"),
            ("check with voiceover and fix what's missing", "@", "short"),
        ],
    ),
    _t(
        "push-1",
        "mac-mini::push-notify",
        [
            ("only notify for notebooks you follow", "@", "short"),
            ("batch them, one push per notebook per 10 minutes", "@", "note"),
            ("the token refresh fails after the app is killed", "@", "one"),
            (
                "2026-12-29 09:14:03 APNs: BadDeviceToken for device 7f3a\n2026-12-29 09:14:03 retry in 30s",
                "@",
                "note",
            ),
            ("that token is from the simulator, ignore it", "@", "short"),
            ("write a settings switch to turn pushes off per notebook", "@", "work"),
        ],
    ),
    _t(
        "crash-1",
        "mac-mini::ios-crash",
        [
            ("yes, go with the second fix", "@", "short"),
            ("it still crashes on the iphone 8 simulator", "@", "one"),
            (
                "Thread 0 Crashed:\n0 libswiftCore.dylib swift_unknownObjectRetain\n1 FieldNotes NoteStore.load() + 212",
                "@",
                "note",
            ),
            ("the store loads before the keychain is ready", "@", "note"),
            ("wait for it on launch", "@", "short"),
            ("add a test that launches with an empty keychain", "@", "work"),
            (
                "tell push-notify the launch order changed",
                "s:mac-mini::push-notify",
                "named",
            ),
        ],
    ),
    _t(
        "price-1",
        "mac-mini::price-page",
        [
            ("three plans, the middle one highlighted", "@", "short"),
            ("monthly and yearly toggle, yearly saves 20%", "@", "work"),
            (
                "note: prices go up in february, keep them in one config file",
                "@",
                "note",
            ),
            ("the toggle jumps on safari", "@", "one"),
            ("use a fixed width for the price", "@", "short"),
            ("make it look right in dark mode too", "@", "short"),
        ],
    ),
    _t(
        "webhook-1",
        "mac-mini::webhook-retry",
        [
            ("retry with backoff, 1, 5, 30 minutes, then give up", "@", "note"),
            ("log each attempt with the event id", "@", "short"),
            ("write a small admin page to replay a failed webhook", "@", "work"),
            ("the replay should check the event wasn't handled already", "@", "note"),
            ("run the tests", "@", "short"),
            ("why is one skipped", "@", "short"),
            ("unskip it and fix it", "@", "short"),
            (
                "refund-api: refunds come in through these webhooks too, check you handle a replay",
                "s:refund-api",
                "named",
            ),
        ],
    ),
    _t(
        "dns-1",
        "mac-mini::terraform-dns",
        [
            ("import the existing records first, don't recreate them", "@", "note"),
            ("plan only, show me the diff", "@", "short"),
            ("the mx records are missing from the plan", "@", "one"),
            ("add them as they are now", "@", "short"),
            (
                "note: the old registrar account closes at the end of january",
                "@",
                "note",
            ),
            ("apply it", "@", "short"),
            ("set up a check that fails ci if someone edits dns by hand", "@", "work"),
        ],
    ),
    _t(
        "dark-1",
        "mac-mini::dark-theme",
        [
            ("follow the system setting by default", "@", "short"),
            ("the note editor is still white", "@", "one"),
            ("use the surface color there", "@", "short"),
            ("note: the contrast on links fails the accessibility check", "@", "note"),
            ("make links a lighter blue in dark mode", "@", "short"),
            ("add a switch in settings to force light or dark", "@", "work"),
        ],
    ),
    _t(
        "ship-1",
        "mac-mini::shipping-rates",
        [
            ("show the rates as soon as the postcode is typed", "@", "short"),
            ("cache them for 10 minutes per postcode", "@", "work"),
            ("the carrier api times out sometimes", "@", "one"),
            ("fall back to the flat rate after 2 seconds", "@", "short"),
            (
                "note: the carrier contract changes on the 1st, the api key too",
                "@",
                "note",
            ),
            (
                "tell checkout-tax that shipping is taxed in some provinces",
                "s:checkout-tax",
                "named",
            ),
            ("hst provinces only", "@", "short"),
        ],
    ),
    _t(
        "train-1",
        "rig::train-tagger",
        [
            ("how far along is it", "@", "short"),
            ("the loss went flat after epoch 6", "@", "one"),
            ("try a lower learning rate, 3e-4", "@", "short"),
            ("note: the new labels from the field team arrive thursday", "@", "note"),
            (
                "epoch 7/20 loss 0.412 val 0.455\nepoch 8/20 loss 0.409 val 0.457\nepoch 9/20 loss 0.411 val 0.461",
                "@",
                "note",
            ),
            ("stop it, it's overfitting", "@", "short"),
            ("add early stopping on the val loss", "@", "work"),
            (
                "eval-tagger should run on this checkpoint when it's done, tell it",
                "s:rig::eval-tagger",
                "named",
            ),
        ],
    ),
    _t(
        "eval-1",
        "rig::eval-tagger",
        [
            ("report precision and recall per label", "@", "short"),
            ("and a confusion matrix as a png", "@", "work"),
            ("the 'todo' label is way worse than the others", "@", "one"),
            ("show me 20 of its misses", "@", "short"),
            ("note: half of those were labeled by the old guide", "@", "note"),
            ("drop the old-guide ones and run it again", "@", "short"),
            ("ok", "@", "short"),
            (
                "@onnx-export use this checkpoint for the export",
                "s:rig::onnx-export",
                "named",
            ),
        ],
    ),
    _t(
        "backup-1",
        "rig::backup-db",
        [
            ("keep 7 daily and 4 weekly backups", "@", "short"),
            ("check the restore works on a scratch database", "@", "short"),
            ("it took 40 minutes, too slow", "@", "one"),
            ("compress with zstd instead of gzip", "@", "short"),
            (
                "note: the nas is replaced next month, the mount path will change",
                "@",
                "note",
            ),
            ("write the path in one place then", "@", "work"),
            ("remind me friday at 5pm to test a restore by hand", "remind", "remind"),
        ],
    ),
    _t(
        "flaky-1",
        "flaky-tests",
        [
            ("the checkout test fails one run in ten", "@", "one"),
            ("it's the payment iframe loading late", "@", "note"),
            ("wait for the iframe instead of sleeping", "@", "short"),
            ("run it 50 times", "@", "short"),
            (
                "write a script that reruns a test n times and reports the failures",
                "@",
                "work",
            ),
            (
                "note: the e2e suite moves to the new runner after the holidays",
                "@",
                "note",
            ),
        ],
    ),
    _t(
        "onnx-1",
        "rig::onnx-export",
        [
            ("export with dynamic batch size", "@", "short"),
            ("check the outputs match torch to 1e-4", "@", "short"),
            ("opset 17 fails on the tokenizer op", "@", "one"),
            ("try opset 15", "@", "short"),
            ("note: the phone app needs it under 20 mb", "@", "note"),
            ("write a size check into the export script", "@", "work"),
        ],
    ),
    _t(
        "gpu-1",
        "rig::gpu-ci",
        [
            ("run the gpu tests only when the model code changes", "@", "short"),
            ("the runner can't see the gpu in docker", "@", "one"),
            ("pass the nvidia runtime flag", "@", "short"),
            ("note: the rig reboots for updates sunday night", "@", "note"),
            ("set up a nightly run too", "@", "work"),
            (
                "tell train-tagger the ci now runs its tests on the gpu",
                "s:rig::train-tagger",
                "named",
            ),
        ],
    ),
    _t(
        "report-1",
        "report-csv",
        [
            ("one row per month, newest first", "@", "short"),
            ("add a totals row at the bottom", "@", "work"),
            ("the totals don't match the dashboard", "@", "one"),
            ("refunds are counted twice, I think", "@", "note"),
            ("check it against october by hand", "@", "short"),
            ("note: the board meeting uses this on the 15th", "@", "note"),
        ],
    ),
    _t(
        "press-1",
        "checkout-tax",
        [
            ("round the gst line separately", "@", "short"),
            (
                "the badge should hide at zero",
                "s:cart-badge",
                "press",
                {"press": "cart-badge"},
            ),
            ("and fade it out instead of popping", "@", "short"),
            ("commit it", "@", "short"),
            (
                "the plans need a monthly toggle",
                "s:mac-mini::price-page",
                "press",
                {"press": "mac-mini::price-page"},
            ),
            ("yearly saves 20%", "@", "short"),
            ("make the middle plan stand out", "@", "short"),
        ],
    ),
    _t(
        "press-2",
        "rig::eval-tagger",
        [
            ("per label scores please", "@", "short"),
            (
                "try a smaller batch, it runs out of memory",
                "s:rig::train-tagger",
                "press",
                {"press": "rig::train-tagger"},
            ),
            ("and save a checkpoint every epoch", "@", "short"),
            (
                "the restore drill is due",
                "s:rig::backup-db",
                "press",
                {"press": "rig::backup-db"},
            ),
            ("run it on the scratch database", "@", "short"),
            ("yes", "@", "short"),
        ],
    ),
    _t(
        "lapse-1",
        "export-csv",
        [
            ("quote fields that have commas", "@", "short"),
            (
                "export-csv: the header should be bold in excel too",
                "s:export-csv",
                "lapsed",
                {"lapsed": True},
            ),
            ("can't, it's csv, never mind", "@", "short"),
            ("ok leave it", "@", "short"),
            ("fix it", "ask or @", "lapsed", {"lapsed": True}),
        ],
    ),
    _t(
        "lapse-2",
        "offline-sync",
        [
            ("merge the conflicting edits by paragraph", "@", "short"),
            (
                "the cart badge overlaps the cart icon again",
                "s:cart-badge or ask",
                "lapsed",
                {"lapsed": True},
            ),
            ("move it 2px left", "@", "short"),
            ("continue", "ask or @", "lapsed", {"lapsed": True}),
            (
                "partial refunds over the paid amount must fail",
                "s:refund-api or ask",
                "lapsed",
                {"lapsed": True},
            ),
        ],
    ),
    _t(
        "lapse-3",
        "pager-alerts",
        [
            ("send the alert to the team channel too", "@", "short"),
            ("yes do that", "ask or @", "lapsed", {"lapsed": True}),
            (
                "the handbook search results jump while typing",
                "s:handbook-search or ask",
                "lapsed",
                {"lapsed": True},
            ),
            ("debounce it", "@", "short"),
        ],
    ),
    _t(
        "help-1",
        "coupon-codes",
        [
            ("how do I add another computer to mindflock", "help or @", "help"),
            ("one code per order only", "@", "short"),
            (
                "new session: build a referral program for the shopfront",
                "new:shopfront@laptop or new:*@laptop",
                "project",
            ),
        ],
    ),
    _t(
        "open-1",
        "report-csv",
        [
            ("open refund-api", "look:refund-api or s:refund-api", "open"),
            ("show me checkout-tax", "look:checkout-tax or s:checkout-tax", "open"),
            ("the report should skip test invoices", "@", "short"),
            (
                "show me what eval-tagger said",
                "look:rig::eval-tagger or s:rig::eval-tagger",
                "open",
            ),
            ("mark them with a flag in the invoice table first", "@", "work"),
        ],
    ),
    _t(
        "new-1",
        "handbook-search",
        [
            ("rank exact title matches first", "@", "short"),
            (
                "start a new session to add a changelog page to the handbook",
                "new:handbook@laptop",
                "new",
            ),
        ],
    ),
    _t(
        "new-2",
        "rig::backup-db",
        [
            ("restore test passed, good", "@", "short"),
            ("new session on the rig: dedupe the backup logs", "new:*@rig", "new"),
        ],
    ),
    _t(
        "new-3",
        "mac-mini::webhook-retry",
        [
            ("the admin replay page works", "@", "short"),
            (
                "in a new session, write a load test for the payment webhooks in ledger-api",
                "new:ledger-api@laptop or new:ledger-api@mac-mini",
                "new",
            ),
        ],
    ),
    _t(
        "named-1",
        "cart-badge",
        [
            ("make the count bold", "@", "short"),
            (
                "coupon-codes, show the saved amount under the code field",
                "s:coupon-codes",
                "named",
            ),
            ("in green", "@", "short"),
            (
                "shipping-rates: free shipping over 75 dollars",
                "s:mac-mini::shipping-rates",
                "named",
            ),
            ("show it as a line in the summary", "@", "short"),
            (
                "checkout-tax, don't tax the free shipping line",
                "s:checkout-tax",
                "named",
            ),
        ],
    ),
    _t(
        "named-2",
        "rig::train-tagger",
        [
            ("resume from the last checkpoint", "@", "short"),
            (
                "data-dedupe: run again on the new labels before training",
                "s:rig::data-dedupe",
                "named",
            ),
            ("keep the near duplicates under 0.95 similarity", "@", "short"),
            (
                "onnx-export should wait for the new model",
                "s:rig::onnx-export",
                "named",
            ),
            ("leave the old export where it is", "@", "short"),
        ],
    ),
    _t(
        "remind-1",
        "ci-cache",
        [
            ("bump the cache key", "@", "short"),
            ("remind me at 6pm to look at the ci times", "remind", "remind"),
            ("and drop the old cache entries", "@", "short"),
            (
                "remind me on monday at 9am to tell the team about the faster ci",
                "remind",
                "remind",
            ),
            ("ok", "@", "short"),
        ],
    ),
    _t(
        "note-1",
        "refund-api",
        [
            ("tomorrow also handle refunds on gift card payments", "@", "note"),
            (
                "note to self: the finance export needs refunds as negative rows",
                "@",
                "note",
            ),
            (
                "TODO later: rename refund_amount to amount_refunded everywhere",
                "@",
                "note",
            ),
            ("at 3pm the payments freeze starts so push before that", "@", "note"),
            (
                "WARN refund 8812: amount 40.00 > paid 39.99, refused\nWARN refund 8813: amount 10.00 > paid 0.00, refused",
                "@",
                "note",
            ),
            ("those are the right refusals, good", "@", "short"),
            ("every refund over 500 should need a second approval", "@", "work"),
        ],
    ),
    _t(
        "brief-1",
        "checkout-tax",
        [
            (
                "Here is what the accountant sent, please follow it:\n\n1. Every line of the receipt shows its own tax, rounded half up to the cent.\n2. Provinces with HST show one tax line; Quebec shows GST and QST as two lines; Alberta and the territories show GST only.\n3. Exempt items (groceries, children's clothing) show 0.00 tax and are marked with an E.\n4. The total at the bottom is the sum of the rounded lines, never a tax on the subtotal.\n5. When a coupon applies, the tax is computed after the discount on each line it touches.\n6. Shipping is taxed at the destination province's rate, as its own line.\n\nThey will check this against twenty sample orders from last quarter before the filing on the 30th, so it has to be exact. Ask me if any rule is unclear before you change the code, and keep the old behaviour behind a flag until the check passes.",
                "@",
                "note",
            ),
            ("does that match what you did so far", "@", "short"),
            (
                "note: the filing deadline is the 30th, the flag goes off after their check",
                "@",
                "note",
            ),
            ("write the twenty sample orders as test fixtures", "@", "work"),
            ("on wednesday the accountant reviews the fixtures", "@", "note"),
            (
                "later: a page in the admin that shows the tax per province for a month",
                "@",
                "note",
            ),
        ],
    ),
    _t(
        "brief-2",
        "offline-sync",
        [
            (
                "Notes from the call with the field team this morning:\n\n- They work for days without signal and sync when they get back to the truck.\n- Two people often edit the same site note; today the second sync silently wins.\n- Photos are attached to notes and can be 8 MB each; a sync should not redo photos already sent.\n- When the sync fails halfway, the app shows nothing; they only find out the next day.\n- They asked for a small banner that says how many notes are waiting to sync.\n- The oldest phones are iPhone 8s and three-year-old Androids with little storage.\n\nWhat I want from you first: keep both versions on a conflict and show them side by side, resume photo uploads where they stopped, and the waiting banner. Leave the storage work for later. Tell me what you plan before writing code, and how you will test it without a real truck full of field workers.",
                "@",
                "note",
            ),
            ("the banner can be plain text for now", "@", "note"),
            (
                "tomorrow morning I'll send you a recording of a failed sync",
                "@",
                "note",
            ),
            ("set up a fake server that drops the connection halfway", "@", "work"),
            ("we could also show the last sync time under the banner", "@", "note"),
            ("photos first, the banner after", "@", "note"),
        ],
    ),
    _t(
        "brief-3",
        "rig::backup-db",
        [
            (
                "2026-12-29T08:01:12Z INFO  backup: starting nightly dump of ledger (12.4 GB)\n2026-12-29T08:19:55Z INFO  backup: dump done in 18m43s\n2026-12-29T08:20:01Z INFO  backup: compressing with gzip -6\n2026-12-29T08:41:37Z INFO  backup: compressed to 3.1 GB in 21m36s\n2026-12-29T08:41:40Z INFO  backup: copying to /mnt/nas/backups/ledger/2026-12-29.sql.gz\n2026-12-29T08:52:10Z WARN  backup: copy slow (4.9 MB/s), nas busy?\n2026-12-29T09:03:44Z INFO  backup: copy done\n2026-12-29T09:03:45Z INFO  backup: pruning: keeping 7 daily, 4 weekly\n2026-12-29T09:03:46Z ERROR backup: prune failed: permission denied on 2026-11-30.sql.gz\n2026-12-29T09:03:46Z INFO  backup: finished with 1 error\n\nthat's last night's run, the prune error is new",
                "@",
                "note",
            ),
            ("the file was made by root by hand last month, I think", "@", "note"),
            (
                "fix the owner and make the prune skip files it can't delete, with a warning",
                "@",
                "work",
            ),
            (
                "on the new nas next month the user will be backup, not root",
                "@",
                "note",
            ),
            (
                "note: the copy speed is the nas, it runs a scrub on mondays",
                "@",
                "note",
            ),
            ("add the time each step took to the morning summary", "@", "work"),
        ],
    ),
    _t(
        "brief-4",
        "mac-mini::price-page",
        [
            (
                "Copy for the pricing page from marketing, use it as it is:\n\nStarter: for one person trying it out. 1 notebook shared with up to 3 people, offline notes, photo attachments up to 2 GB. Free.\n\nTeam: for small crews in the field. Unlimited notebooks, 25 people, conflict-free sync, push notifications for followed notebooks, 50 GB of photos. 12 dollars per person per month, or 115 per year.\n\nBusiness: for companies with several crews. Everything in Team, single sign-on, an audit log, a export of every note as CSV or PDF, priority support with an answer within one working day. Talk to us.\n\nThe Team plan is the one to highlight. Under the plans: a short FAQ with the four questions from the doc they shared last week, and a line saying prices are in US dollars before tax.",
                "@",
                "note",
            ),
            (
                "the faq questions are in the doc, I'll paste them after lunch",
                "@",
                "note",
            ),
            (
                "note: business has no price on purpose, the button opens a form",
                "@",
                "note",
            ),
            (
                "build the contact form for business, name, company, crew size, message",
                "@",
                "work",
            ),
            ("make the yearly price show the monthly equivalent under it", "@", "work"),
            (
                "by friday this goes live, so keep the old page at /pricing-old",
                "@",
                "note",
            ),
        ],
    ),
    _t(
        "notes-2",
        "export-csv",
        [
            (
                "note: some customers have semicolons as the separator in their excel",
                "@",
                "note",
            ),
            ("add a setting for the separator, comma or semicolon", "@", "work"),
            ("next quarter the invoices get a second currency column", "@", "note"),
            ("TODO: the filename should have the date range in it", "@", "note"),
            (
                "the big accounts have 80k invoices a month, stream it instead of building it in memory",
                "@",
                "work",
            ),
            ("WARNING: export took 41.2s for account 1182 (79,410 rows)", "@", "note"),
            ("thats before streaming, try again", "@", "short"),
        ],
    ),
    _t(
        "notes-3",
        "handbook-search",
        [
            (
                "note: the search index rebuilds on every deploy, about 30 seconds",
                "@",
                "note",
            ),
            ("could we keep the old index until the new one is ready", "@", "note"),
            (
                "write a script that checks every handbook page is in the index",
                "@",
                "work",
            ),
            (
                "after the move to the new domain the old links should still find the pages",
                "@",
                "note",
            ),
            (
                "12:04:11 index: 412 pages, 3 skipped (no title)\n12:04:12 index: done in 28.7s",
                "@",
                "note",
            ),
            (
                "give the 3 pages without a title their file name as a title",
                "@",
                "work",
            ),
        ],
    ),
    _t(
        "notes-4",
        "mac-mini::webhook-retry",
        [
            (
                "note: stripe sends the same event again if we answer after 10 seconds",
                "@",
                "note",
            ),
            ("so answer at once and do the work after", "@", "note"),
            ("put the work on a queue, with the event id as the key", "@", "work"),
            (
                "on black friday last year we got 30 events a second for an hour",
                "@",
                "note",
            ),
            ("load test it at 50 a second", "@", "short"),
            ("p99 1.8s, 0 failed, queue depth max 212", "@", "note"),
            ("good enough, write it in the pr", "@", "short"),
        ],
    ),
    _t(
        "notes-5",
        "rig::eval-tagger",
        [
            (
                "note: the field team's new guide merges 'todo' and 'followup'",
                "@",
                "note",
            ),
            ("report both ways until they decide", "@", "note"),
            (
                "make a small html page with the scores per label, kept for every run",
                "@",
                "work",
            ),
            ("on monday the field lead looks at it, keep it simple", "@", "note"),
            (
                "label  p     r\ntodo   0.71  0.64\nfix    0.88  0.90\nsafety 0.93  0.81",
                "@",
                "note",
            ),
            ("safety recall matters most, lower its threshold", "@", "short"),
        ],
    ),
    _t(
        "notes-6",
        "receipts-email",
        [
            (
                "note: support gets a lot of 'I didn't get my receipt' on outlook addresses",
                "@",
                "note",
            ),
            ("could be the spf record, check the headers of a test email", "@", "note"),
            (
                "Authentication-Results: spf=softfail smtp.mailfrom=receipts@ledger.example\ndkim=pass",
                "@",
                "note",
            ),
            (
                "so spf is the problem, write down the record we need and I'll add it",
                "@",
                "short",
            ),
            ("add a resend button in the admin for one receipt", "@", "work"),
            (
                "next month we switch email providers, keep the sender behind one setting",
                "@",
                "note",
            ),
        ],
    ),
    _t(
        "notes-7",
        "mac-mini::terraform-dns",
        [
            (
                "note: the marketing site moves hosts in february, its records will change",
                "@",
                "note",
            ),
            ("keep the marketing records in their own file", "@", "work"),
            ("after the registrar move the nameservers change too", "@", "note"),
            ("Plan: 3 to add, 0 to change, 0 to destroy.", "@", "note"),
            ("those 3 are the mx ones, apply", "@", "short"),
            ("write a short readme on how to add a record", "@", "work"),
        ],
    ),
    _t(
        "notes-8",
        "flaky-tests",
        [
            (
                "note: the login test also fails when the clock crosses midnight",
                "@",
                "note",
            ),
            (
                "FAILED tests/e2e/test_checkout.py::test_pay_with_card - TimeoutError: iframe not ready after 10000ms",
                "@",
                "note",
            ),
            ("same iframe again, give it 20 seconds on ci only", "@", "short"),
            (
                "build a small report of the slowest e2e tests after each run",
                "@",
                "work",
            ),
            (
                "on the new runner next month timings will change, keep the report",
                "@",
                "note",
            ),
            ("we could also retry once before failing, but only on ci", "@", "note"),
        ],
    ),
    _t(
        "notes-9",
        "coupon-codes",
        [
            (
                "note: last year's black friday codes were shared on a forum and used 4000 times",
                "@",
                "note",
            ),
            ("so codes need a total use limit too, not only per customer", "@", "note"),
            ("add a total limit field to the code form", "@", "work"),
            (
                "on the 1st marketing makes 200 single use codes, a csv import would help",
                "@",
                "note",
            ),
            ("write the csv import for codes", "@", "work"),
            ("code,percent,uses\nWINTER10,10,1\nWINTER15,15,1", "@", "note"),
        ],
    ),
    _t(
        "notes-10",
        "pager-alerts",
        [
            ("note: the on-call changes every monday at 10", "@", "note"),
            (
                "the schedule lives in the team calendar, read it from there",
                "@",
                "note",
            ),
            ("write the calendar reader with a cache of one hour", "@", "work"),
            (
                "over the holidays only two people are on call, alternate days",
                "@",
                "note",
            ),
            ("ALERT disk /var 86% on db-2 (threshold 85%) for 5m", "@", "note"),
            (
                "that one was real, the logs weren't rotated, add log rotation to the checks",
                "@",
                "work",
            ),
        ],
    ),
    _t(
        "notes-11",
        "app-icons",
        [
            (
                "note: the store review rejected the icon last time for transparent corners",
                "@",
                "note",
            ),
            ("fill the corners on the ios ones", "@", "note"),
            ("make a script that builds every size from the one svg", "@", "work"),
            (
                "next release has a holiday variant from the 20th to the 2nd",
                "@",
                "note",
            ),
            (
                "ERROR ITMS-90717: Invalid App Store Icon. The App Store icon can't be transparent.",
                "@",
                "note",
            ),
            ("same error as before, the 1024 one", "@", "note"),
        ],
    ),
    _t(
        "notes-12",
        "rig::onnx-export",
        [
            ("note: the phone team uses onnxruntime 1.16, not the latest", "@", "note"),
            ("test the export with that version", "@", "note"),
            (
                "write a tiny benchmark that runs the model 100 times on cpu",
                "@",
                "work",
            ),
            (
                "in january the app moves to the new runtime, keep both tests until then",
                "@",
                "note",
            ),
            ("avg 14.2 ms, p95 19.8 ms, size 18.7 MB", "@", "note"),
            ("good, under both limits, write it in the readme", "@", "work"),
        ],
    ),
    _t(
        "notes-13",
        "report-csv",
        [
            ("note: the board wants growth month over month as a percent", "@", "note"),
            ("add a column for it", "@", "work"),
            ("december is always low, nobody should panic about it", "@", "note"),
            ("TODO: the first month has no growth, leave it empty not 0", "@", "note"),
            ("month,revenue,growth\n2026-11,48210,\n2026-10,45980,4.8", "@", "note"),
            ("newest first, like that, ship it", "@", "short"),
        ],
    ),
    _t(
        "notes-14",
        "mac-mini::dark-theme",
        [
            ("note: android 9 has no system dark setting", "@", "note"),
            ("default to light there", "@", "note"),
            ("add the switch to the onboarding too", "@", "work"),
            ("the designer said maybe a sepia theme later", "@", "note"),
            ("contrast ratio 3.9:1 on link text (needs 4.5:1)", "@", "note"),
            ("lighter blue again, then check", "@", "short"),
        ],
    ),
    # ------------------------------------------------------------------ #
    # Round 2 (attention): the field talks to the session the person has
    # open; another session's name in a line leaves it only when talked
    # to ("tell x ...", "@x", "x: ...", "x should ..."); only mentioned,
    # nearly named or one of its files pasted, the line stays with the
    # session talked to. "new session", "reminder" or a time further into
    # a line are the work's own words. Written before the round's rule
    # changed; a third held out by hash. (The mentions were first graded
    # "the target, or a question with it first"; the lead, after the real
    # replay's 231 such lines all belonged to the session typed into, made
    # them "the target".)
    # ------------------------------------------------------------------ #
    _t(
        "b2-badge",
        "cart-badge",
        [
            ("the badge counter looks off on refund-api too", "@", "mention"),
            ("yes", "@", "short"),
            ("hide it when the count is zero", "@", "work"),
            ("cart-badge: also cap it at 99+", "@", "self"),
            (
                "the coupon-codes session uses the same counter, copy what it does",
                "@",
                "mention",
            ),
            (
                "tell coupon-codes to read the count from the same store",
                "s:coupon-codes",
                "named",
            ),
            ("and make it update when a code is removed", "@", "short"),
            (
                "ok back to the badge, make it bounce once on add",
                "@",
                "short",
                {"press": "cart-badge"},
            ),
            ("run the tests", "@", "short"),
        ],
    ),
    _t(
        "b2-sidebar",
        "sidebar-nav",
        [
            (
                "the new session button in the sidebar should stay pinned at the top",
                "@",
                "midcue",
            ),
            (
                "handbook-search puts its box in the header, keep the sidebar clear of it",
                "@",
                "mention",
            ),
            ("collapse it below 900px", "@", "work"),
            (
                "handbook-search, index the code blocks too",
                "s:handbook-search",
                "named",
            ),
            ("and skip the changelog pages", "@", "short"),
            (
                "back to the sidebar: remember the open sections per page",
                "@",
                "short",
                {"press": "sidebar-nav"},
            ),
            ("looks right, commit it", "@", "short"),
        ],
    ),
    _t(
        "b2-receipt",
        "receipts-email",
        [
            (
                "add a reminder line at the bottom of the receipt about the return window",
                "@",
                "midcue",
            ),
            (
                "the amounts come from /Users/me/code/ledger-api/app/api/refunds.py, read them from there",
                "@",
                "path",
            ),
            (
                "the refund api sends its own email, so don't send a second one",
                "@",
                "mention",
            ),
            ("send it in the customer's language", "@", "work"),
            (
                "@refund-api the partial refund response needs the currency",
                "s:refund-api",
                "named",
            ),
            ("and the original payment id", "@", "short"),
            (
                "receipts again: attach the pdf only above 50 dollars",
                "@",
                "short",
                {"press": "receipts-email"},
            ),
            ("why is the pdf 2mb", "@", "short"),
            ("shrink the logo", "@", "short"),
        ],
    ),
    _t(
        "b2-pager",
        "pager-alerts",
        [
            (
                "ci-cache filled the disk last night, page at 80% not 90%",
                "@",
                "mention",
            ),
            ("remind me to check the alert thresholds on friday", "remind", "remind"),
            (
                "the on-call rotation changes every monday at 9, read it from the calendar",
                "@",
                "midcue",
            ),
            ("ci-cache should prune caches older than a week", "s:ci-cache", "named"),
            ("and log what it pruned", "@", "short"),
            (
                "pager again: group alerts from the same host",
                "@",
                "short",
                {"press": "pager-alerts"},
            ),
            ("yes do that", "@", "short"),
            ("test it with a fake disk", "@", "short"),
        ],
    ),
    _t(
        "b2-export",
        "export-csv",
        [
            ("use the same date format as report-csv", "@", "mention"),
            ("2", "@", "short"),
            ("export-csv: the totals row is missing", "@", "self"),
            ("ask report-csv whether march is in yet", "s:report-csv", "named"),
            ("and april", "@", "short"),
            (
                "ok, the export: quote fields that have commas",
                "@",
                "short",
                {"press": "export-csv"},
            ),
            (
                "in a new session, write a script that diffs two invoice exports",
                "new:ledger-api@laptop or new:*@laptop",
                "new",
            ),
            (
                "the exports, again: add the currency column",
                "@",
                "short",
                {"press": "export-csv"},
            ),
            ("ship it", "@", "short"),
        ],
    ),
    _t(
        "b2-train",
        "rig::train-tagger",
        [
            (
                "the loader reads /home/me/src/tinyml/data/dedupe.py first, skip it for this run",
                "@",
                "path",
            ),
            ("go on", "@", "short"),
            (
                "data-dedupe: drop notes shorter than 3 words",
                "s:rig::data-dedupe",
                "named",
            ),
            ("and log how many it drops", "@", "short"),
            (
                "training again: lower the learning rate to 3e-4",
                "@",
                "short",
                {"press": "rig::train-tagger"},
            ),
            (
                "eval-tagger expects the checkpoint in runs/latest, save it there",
                "@",
                "mention",
            ),
            ("how long is left", "@", "short"),
            (
                "new session on the rig: plot the loss curves of the last five runs",
                "new:*@rig",
                "new",
            ),
        ],
    ),
    _t(
        "b2-icons",
        "app-icons",
        [
            (
                "the dark-theme work needs a dark icon variant, add one",
                "@",
                "mention",
            ),
            ("make the corners rounder", "@", "short"),
            ("idea: let people pick the icon in settings", "idea", "note"),
            (
                "an idea for later, not now: a seasonal icon in december",
                "@ or idea",
                "midcue",
            ),
            (
                "send this to dark-theme: the icon set has a dark variant now",
                "s:mac-mini::dark-theme",
                "named",
            ),
            ("and the splash screen too", "@", "short"),
            (
                "icons again: export the android adaptive layers",
                "@",
                "short",
                {"press": "app-icons"},
            ),
            ("looks good", "@", "short"),
        ],
    ),
    _t(
        "b2-flaky",
        "flaky-tests",
        [
            ("it only fails after checkout-tax's change landed", "@", "mention"),
            ("rerun it ten times", "@", "short"),
            (
                "checkout-tax should not touch the cart fixture",
                "s:checkout-tax",
                "named",
            ),
            ("and say why in the pr", "@", "short"),
            (
                "the tests again: quarantine the payment one for now",
                "@",
                "short",
                {"press": "flaky-tests"},
            ),
            (
                "start a new session to add a retry wrapper for e2e steps",
                "new:shopfront@laptop or new:*@laptop",
                "new",
            ),
            ("flaky again: what's still red", "@", "short", {"press": "flaky-tests"}),
            ("fix the first one", "@", "short"),
        ],
    ),
    _t(
        "b2-offline",
        "offline-sync",
        [
            (
                "push-notify wakes the app too, so sync could start twice, guard against it",
                "@",
                "mention",
            ),
            ("add a test", "@", "short"),
            (
                "open push-notify",
                "look:mac-mini::push-notify or s:mac-mini::push-notify",
                "open",
            ),
            ("offline-sync, retry three times on wake", "s:offline-sync", "self"),
            ("and back off between tries", "@", "short"),
            ("show the last sync time in settings", "@", "work"),
            ("yes", "@", "short"),
        ],
    ),
    _t(
        "b2-tax",
        "checkout-tax",
        [
            (
                "shipping-rates already rounds per line, do the same here",
                "@",
                "mention",
            ),
            ("do that", "@", "short"),
            (
                "a new session should not be needed for this, keep it here",
                "@",
                "midcue",
            ),
            (
                "tell shipping-rates that shipping is taxed in some provinces",
                "s:mac-mini::shipping-rates",
                "named",
            ),
            ("and quebec taxes it differently", "@", "short"),
            (
                "tax again: show the rate next to each tax line",
                "@",
                "short",
                {"press": "checkout-tax"},
            ),
            (
                "remind me tomorrow at 10 to ask finance about nunavut",
                "remind",
                "remind",
            ),
            ("commit", "@", "short"),
        ],
    ),
]


def lines() -> List[dict]:
    """Every line, with its thread's id."""
    return [dict(l, thread=t["id"]) for t in THREADS for l in t["lines"]]


def split() -> Dict[str, List[dict]]:
    """A third of the threads held out, by a hash of their id (fixed before
    any run): ``{"tune": [...], "holdout": [...]}``."""

    held = set()
    # Each round's threads on their own (round 2's ids start "b2-"), so
    # adding a round never moves a thread of an earlier one between parts.
    for rnd in (False, True):
        mine = [t for t in THREADS if t["id"].startswith("b2-") == rnd]
        order = sorted(mine, key=lambda t: hashlib.sha256(t["id"].encode()).hexdigest())
        held |= {t["id"] for t in order[::3]}
    return {
        "tune": [t for t in THREADS if t["id"] not in held],
        "holdout": [t for t in THREADS if t["id"] in held],
    }


# --------------------------------------------------------------------------- #
# Running and grading
# --------------------------------------------------------------------------- #
def grade_piece(piece: Optional[dict], want: str, target: str) -> str:
    """One piece against its want (``@`` read as ``s:<target>``) → as
    :func:`router_seamless_corpus.grade_piece`, and ``right`` for a
    ``look``, ``help``, ``remind`` or ``schedule`` want met."""
    from . import router_seamless_corpus as C

    p = piece or {}
    to = p.get("to") or {}
    alts = [("s:" + target) if a == "@" else a for a in want.split(" or ")]
    for a in alts:
        if a.startswith("look:") and p.get("look") == a[5:]:
            return "right"
        if a == "help" and p.get("ask") == "help":
            return "right"
        if a in ("remind", "schedule") and to.get("kind") == a:
            return "right"
    rest = [
        a
        for a in alts
        if not a.startswith("look:") and a not in ("help", "remind", "schedule")
    ]
    if not rest:
        if p.get("to") is None and not p.get("look") and p.get("ask") is None:
            return "asked_needless"
        kind = to.get("kind")
        return (
            "wrong_session"
            if kind == "session"
            else ("needless_new" if kind == "new" else "other")
        )
    return C.grade_piece(piece, " or ".join(rest))


def run(client, threads: List[dict]) -> Dict[str, object]:
    """Each thread in order through ``POST /api/dispatch/preview`` with the
    field's target → counts and misses. The target is the thread's first
    session, then the session each line went to (the last send), a session
    picked by hand (``press``), or Best place after the quiet time
    (``lapsed``: the field shows none)."""
    from . import router_seamless_corpus as C

    counts = {k: 0 for k in C.ORDER}
    asked = n = 0
    misses, by_tag = [], {}
    for t in threads:
        target = t["start"]
        for line in t["lines"]:
            opts = line["opts"]
            if opts.get("press"):
                target = opts["press"]
            shown = "" if opts.get("lapsed") else target
            r = client.post(
                "/api/dispatch/preview", json={"text": line["text"], "target": shown}
            )
            assert r.status_code == 200, r.text
            pieces = r.json()["pieces"]
            grades = [grade_piece(p, line["want"], target) for p in pieces] or ["other"]
            g = C.worst(grades)
            n += 1
            counts[g] += 1
            held = any(
                p.get("to") is None and not p.get("look") and p.get("ask") is None
                for p in pieces
            )
            asked += held
            tag = by_tag.setdefault(line["tag"], {"n": 0, "right": 0, "asked": 0})
            tag["n"] += 1
            tag["right"] += g == "right"
            tag["asked"] += held
            if g != "right":
                misses.append(
                    (
                        t["id"],
                        target,
                        line["text"][:70],
                        line["want"],
                        g,
                        [(p.get("to"), p.get("how"), p.get("why")) for p in pieces],
                    )
                )
            # Where it went is who the field talks to next (a session).
            to = next(
                (p.get("to") for p in pieces if isinstance(p.get("to"), dict)), None
            )
            if to and to.get("kind") == "session" and g == "right":
                target = to["title"]
    return {
        "n": n,
        "asked": asked,
        "counts": counts,
        "misses": misses,
        "by_tag": by_tag,
    }
