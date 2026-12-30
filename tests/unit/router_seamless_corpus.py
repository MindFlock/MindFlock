"""The router, measured the way a person uses it (brief w155, "seamless").

A believable fleet: 33 sessions on 3 computers (laptop is this one, mac-mini,
rig), in 6 invented projects, with real-looking histories. 4 are closed, 3
asleep, 1 asks a question, 1 was renamed (``alerts-wip`` → ``pager-alerts``),
and two have nearly the same topic (``export-csv``, ``report-csv``).

150 things a person types (and 4 from a real try on a laptop), the way people type them (short, with slips,
"that csv thing", "on the rig: …", "same as before but for invoices", a
follow-up right after a send, a picture pasted, two things in one line,
something no session has), each with its ONE right outcome per piece:

* ``s:<title>``: that session (``mac-mini::price-page`` on another computer);
* ``ask:<a>|<b>[|<c>]``: a question with (at least two of) these among the
  places it offers;
* ``new:<project>@<computer>``: a new session in that project on that
  computer (``*`` for any project);
* ``idea``: kept as an idea;
* ``ask``: any question (the words say too little).

``a or b`` lists outcomes a person would take equally.

:func:`run` sends each line through the same door the page uses: ``POST
/api/dispatch/preview`` (the top box and Home ask it while you type and send
what it showed), with this fleet's rows, records, computers and the "Recently
sent" lines a send leaves. No model, nothing sent. ``python -m
tests.unit.router_seamless_corpus`` prints the table and every miss.
"""

from __future__ import annotations

import statistics
import time
from typing import Dict, List, Optional

MIN = 60.0
H = 3600.0
D = 86400.0

#: This computer is "laptop".
HERE = "laptop"
COMPUTERS = ["laptop", "mac-mini", "rig"]

#: Where each project lives, per computer.
CHECKOUTS = {
    "laptop": [
        "shopfront",
        "ledger-api",
        "fieldnotes",
        "handbook",
        "infra",
        "zebra-reports",
        "pass-test",
    ],
    "mac-mini": ["shopfront", "ledger-api", "fieldnotes", "handbook", "infra"],
    "rig": ["tinyml", "infra"],
}

#: What each project's README says (the new-work guess reads it).
README = {
    "shopfront": "storefront shop cart checkout products pricing coupons shipping react",
    "ledger-api": "billing invoices payments refunds webhooks receipts api python",
    "fieldnotes": "notes app mobile ios android sync editor notebooks",
    "handbook": "handbook documentation docs site pages search guide",
    "infra": "infrastructure terraform ci alerts dns runners backups deploy",
    "tinyml": "tagger model training evaluation dataset onnx quantize",
    "zebra-reports": "reports zebra report csv export pdf charts",
    "pass-test": "a scratch project for checks",
}


#: Where each computer keeps its checkouts: a path pasted from one of them
#: says which computer it came from.
ROOTS = {
    "laptop": "/Users/me/code",
    "mac-mini": "/Users/mini/dev",
    "rig": "/home/me/src",
}


def repo_path(computer: str, project: str) -> str:
    return "%s/%s" % (ROOTS[computer], project)


# name, computer, project, state, task line, minutes since its last turn, its
# last reply, the person's prompts ((minutes ago, words)), files ((op, path,
# minutes ago)), pr, closed days, renamed from.
def _s(
    name,
    computer,
    project,
    state,
    head,
    since,
    reply,
    prompts=(),
    files=(),
    pr=None,
    closed_days=0,
    was="",
):
    return {
        "name": name,
        "computer": computer,
        "project": project,
        "state": state,
        "headline": head,
        "since": since,
        "reply": reply,
        "prompts": list(prompts),
        "files": list(files),
        "pr": pr,
        "closed_days": closed_days,
        "was": was,
    }


FLEET = [
    # ---------------------------------------------------------- laptop ----
    _s(
        "cart-badge",
        "laptop",
        "shopfront",
        "idle",
        "Show the item count on the cart icon",
        25,
        "The badge now shows the count and hides at zero.",
        [
            (240, "show how many items are in the cart on the cart icon"),
            (30, "hide the badge when the cart is empty"),
        ],
        [("e", "src/cart/CartBadge.tsx", 30), ("e", "src/cart/useCart.ts", 200)],
    ),
    _s(
        "checkout-tax",
        "laptop",
        "shopfront",
        "working",
        "Fix the tax line at checkout for Canadian provinces",
        3,
        "Reading src/checkout/tax.ts: GST and PST are added twice for Quebec.",
        [
            (90, "tax at checkout is wrong for canada, quebec shows double tax"),
            (10, "use the province from the shipping address not billing"),
        ],
        [("e", "src/checkout/tax.ts", 8), ("r", "src/checkout/address.ts", 20)],
    ),
    _s(
        "coupon-codes",
        "laptop",
        "shopfront",
        "idle",
        "Coupon codes at checkout",
        120,
        "Coupons apply before tax; an expired code shows a message.",
        [
            (400, "add coupon codes to checkout, percent and fixed amount"),
            (130, "expired coupons should say expired not invalid"),
        ],
        [("e", "src/checkout/Coupon.tsx", 130), ("e", "api/coupons.py", 300)],
        pr=(88, "Coupon codes at checkout"),
    ),
    _s(
        "export-csv",
        "laptop",
        "ledger-api",
        "idle",
        "Export invoices as a CSV download",
        40,
        "The invoices export streams rows now; the header is customer_id, date, amount.",
        [
            (300, "export invoices as csv for an account"),
            (45, "the csv header order is wrong, customer_id first"),
        ],
        [
            ("e", "app/exports/invoices_csv.py", 45),
            ("e", "tests/test_invoices_csv.py", 60),
        ],
        pr=(212, "Invoice CSV export"),
    ),
    _s(
        "report-csv",
        "laptop",
        "ledger-api",
        "idle",
        "Monthly revenue report as CSV",
        180,
        "The monthly report CSV has one row per plan with revenue and refunds.",
        [
            (500, "monthly revenue report as a csv, one row per plan"),
            (190, "add refunds as a column in the report csv"),
        ],
        [("e", "app/reports/revenue_csv.py", 190)],
    ),
    _s(
        "refund-api",
        "laptop",
        "ledger-api",
        "working",
        "Partial refunds endpoint",
        1,
        "Adding POST /refunds with an amount; writing the test for a refund larger than the charge.",
        [
            (60, "add an endpoint for partial refunds"),
            (5, "refund larger than the charge should be a 422"),
        ],
        [("e", "app/api/refunds.py", 4), ("e", "tests/test_refunds.py", 6)],
    ),
    _s(
        "login-limit",
        "laptop",
        "ledger-api",
        "closed",
        "Rate-limit the login endpoint",
        3 * 24 * 60,
        "Login is limited to 5 tries a minute per IP; the 6th gets a 429.",
        [(3 * 24 * 60 + 200, "rate limit login attempts per ip, 5 a minute")],
        [("e", "app/middleware/login_limit.py", 3 * 24 * 60 + 100)],
        closed_days=3,
    ),
    _s(
        "offline-sync",
        "laptop",
        "fieldnotes",
        "idle",
        "Sync notes when the phone comes back online",
        60,
        "Edits made offline queue in IndexedDB and replay when the connection returns.",
        [
            (
                200,
                "notes edited offline get lost, queue them and sync when back online",
            ),
            (70, "conflicts: last write wins for now"),
        ],
        [("e", "src/sync/queue.ts", 70), ("e", "src/sync/replay.ts", 80)],
    ),
    _s(
        "handbook-search",
        "laptop",
        "handbook",
        "idle",
        "Add search to the handbook site",
        300,
        "Search uses a prebuilt index; results show the page title and a snippet.",
        [
            (600, "add a search box to the handbook"),
            (320, "results should show a snippet around the match"),
        ],
        [
            ("e", "site/search/index.js", 320),
            ("e", "site/components/SearchBox.jsx", 330),
        ],
    ),
    _s(
        "pager-alerts",
        "laptop",
        "infra",
        "idle",
        "Page the on-call when disk or memory runs low",
        30,
        "Alert rules for disk above 90% and memory above 95% page the on-call.",
        [
            (180, "page on-call when disk is above 90 percent"),
            (35, "also memory above 95"),
        ],
        [("e", "alerts/rules.yaml", 35)],
        was="alerts-wip",
    ),
    _s(
        "ci-cache",
        "laptop",
        "infra",
        "idle",
        "Cache dependencies in CI",
        24 * 60,
        "CI caches the uv and npm folders keyed on the lockfiles; a run went from 9 to 4 minutes.",
        [(1500, "ci takes 9 minutes, cache the dependencies")],
        [("e", ".ci/pipeline.yml", 1500)],
    ),
    _s(
        "handbook-typos",
        "laptop",
        "handbook",
        "closed",
        "Fix typos across the handbook",
        24 * 60,
        "Fixed 41 typos in 18 pages; the glossary still says 'recieve' in one place.",
        [(26 * 60, "fix the typos across the handbook")],
        [("e", "docs/glossary.md", 25 * 60)],
        closed_days=1,
    ),
    _s(
        "receipts-email",
        "laptop",
        "ledger-api",
        "asleep",
        "Email a receipt after each payment",
        22 * 60,
        "Receipts go out as HTML email with a PDF attached.",
        [(1400, "email a receipt after each payment with a pdf")],
        [
            ("e", "app/emails/receipt.py", 1380),
            ("e", "app/emails/receipt_pdf.py", 1370),
        ],
    ),
    _s(
        "app-icons",
        "laptop",
        "fieldnotes",
        "idle",
        "New app icons for iOS and Android",
        420,
        "The new icons are in assets/icons in every size the stores ask for.",
        [(500, "new app icons for ios and android from the svg")],
        [("e", "assets/icons/AppIcon.svg", 430)],
    ),
    _s(
        "sidebar-nav",
        "laptop",
        "handbook",
        "working",
        "Collapsible sidebar in the handbook",
        6,
        "Sections collapse; the open one is remembered in localStorage.",
        [
            (80, "make the handbook sidebar sections collapsible"),
            (15, "remember which section was open"),
        ],
        [("e", "site/components/Sidebar.jsx", 12)],
    ),
    # -------------------------------------------------------- mac-mini ----
    _s(
        "push-notify",
        "mac-mini",
        "fieldnotes",
        "working",
        "Push notifications for shared notebooks",
        2,
        "Wiring the notification service: a share now sends a push to each member.",
        [
            (150, "send a push notification when someone shares a notebook with you"),
            (12, "group them if more than 3 arrive in a minute"),
        ],
        [("e", "src/notify/push.ts", 10), ("e", "server/notify_worker.py", 15)],
    ),
    _s(
        "ios-crash",
        "mac-mini",
        "fieldnotes",
        "asking",
        "Crash on launch on older iPhones",
        8,
        "The crash is the new font loader. Should I drop the custom font on iOS 15, or ship a fallback font?",
        [(100, "app crashes on launch on ios 15"), (20, "its the font loader i think")],
        [("e", "ios/App/FontLoader.swift", 18)],
    ),
    _s(
        "price-page",
        "mac-mini",
        "shopfront",
        "idle",
        "Pricing page with three plans",
        240,
        "The pricing page has Basic, Team and Business with a monthly/yearly switch.",
        [
            (420, "make a pricing page with three plans"),
            (250, "add a monthly yearly switch, yearly is 2 months free"),
        ],
        [("e", "src/pages/Pricing.tsx", 250)],
    ),
    _s(
        "webhook-retry",
        "mac-mini",
        "ledger-api",
        "idle",
        "Retry failed payment webhooks",
        50,
        "Failed webhooks retry with backoff: 1, 5, 30 minutes, then go to the dead-letter table.",
        [
            (260, "payment webhooks that fail are lost, retry them"),
            (55, "after 3 tries put them in a dead letter table"),
        ],
        [("e", "app/webhooks/retry.py", 55), ("e", "app/models/dead_letter.py", 60)],
    ),
    _s(
        "docs-deploy",
        "mac-mini",
        "handbook",
        "closed",
        "Deploy the handbook on every merge",
        2 * 24 * 60,
        "The handbook deploys on each merge to main, with previews for pull requests.",
        [(2 * 24 * 60 + 300, "deploy the handbook on every merge, previews for prs")],
        [("e", ".ci/deploy-handbook.yml", 2 * 24 * 60 + 200)],
        closed_days=2,
    ),
    _s(
        "terraform-dns",
        "mac-mini",
        "infra",
        "idle",
        "Move DNS records into terraform",
        360,
        "All 23 records are in dns.tf; plan shows no changes against the live zone.",
        [
            (700, "move our dns records into terraform"),
            (380, "import the mx records too"),
        ],
        [("e", "terraform/dns.tf", 380)],
    ),
    _s(
        "dark-theme",
        "mac-mini",
        "fieldnotes",
        "asleep",
        "Dark theme for the notes app",
        20 * 60,
        "Dark theme follows the system setting; the editor's code blocks still use light colours.",
        [
            (1300, "add a dark theme to the notes app"),
            (1250, "follow the system setting"),
        ],
        [("e", "src/theme/dark.ts", 1250), ("e", "src/editor/CodeBlock.tsx", 1240)],
    ),
    _s(
        "shipping-rates",
        "mac-mini",
        "shopfront",
        "idle",
        "Live shipping rates at checkout",
        30,
        "Shipping rates come from the carrier API and are cached 10 minutes per address.",
        [
            (200, "show live shipping rates at checkout"),
            (33, "cache the rates per address for 10 min"),
        ],
        [("e", "src/checkout/shipping.ts", 33), ("e", "api/shipping_rates.py", 40)],
    ),
    # The lead's real try on a laptop (update 2): two csv sessions on one
    # report, one started with the very words typed again; a closed session
    # named like its project.
    _s(
        "heron-csv",
        "laptop",
        "zebra-reports",
        "idle",
        "Add a column to the zebra report's csv header export",
        40,
        "Added a region column to the header export.",
        [(45, "the csv header export of the zebra report should have one more column")],
        [("e", "reports/zebra/csv_header.py", 41)],
    ),
    _s(
        "osprey-csv",
        "laptop",
        "zebra-reports",
        "idle",
        "Export the zebra report to csv",
        15,
        "The zebra report now exports to csv with a header row. Should I quote every field?",
        [(70, "export the zebra report as csv"), (20, "skip the empty rows")],
        [("e", "reports/zebra/export_csv.py", 16)],
    ),
    _s(
        "pass-test",
        "laptop",
        "pass-test",
        "closed",
        "Run the pass checks",
        15 * 60,
        "All 12 checks pass.",
        [(16 * 60, "run the pass checks")],
        [("e", "checks/run.sh", 16 * 60)],
        closed_days=15 / 24,
    ),
    # ------------------------------------------------------------- rig ----
    _s(
        "train-tagger",
        "rig",
        "tinyml",
        "working",
        "Train the note tagger model",
        4,
        "Epoch 7 of 20: val loss 0.412, accuracy 0.871.",
        [
            (360, "train the tagger on the cleaned notes, 20 epochs"),
            (25, "lower the learning rate to 3e-4"),
        ],
        [("e", "train.py", 25), ("e", "configs/tagger.yaml", 26)],
    ),
    _s(
        "eval-tagger",
        "rig",
        "tinyml",
        "idle",
        "Evaluate the tagger on the held-out set",
        120,
        "Per-tag F1 is in eval/report.md; 'recipe' and 'travel' are confused most.",
        [
            (300, "evaluate the tagger on the held out notes"),
            (125, "add a confusion matrix to the report"),
        ],
        [("e", "eval/report.py", 125), ("e", "eval/confusion.py", 130)],
    ),
    _s(
        "data-dedupe",
        "rig",
        "tinyml",
        "idle",
        "Dedupe the training notes",
        24 * 60,
        "Removed 3,412 near-duplicate notes with MinHash at 0.9 similarity.",
        [
            (1600, "the training notes have lots of near duplicates, dedupe them"),
            (1450, "use minhash, threshold 0.9"),
        ],
        [("e", "data/dedupe.py", 1450)],
    ),
    _s(
        "gpu-ci",
        "rig",
        "infra",
        "idle",
        "Run the GPU tests in CI on the rig",
        180,
        "The rig runs as a CI runner with the gpu label; GPU tests run only on it.",
        [(400, "run gpu tests in ci on the rig"), (190, "only on the gpu label")],
        [("e", ".ci/gpu-runner.yml", 190)],
    ),
    _s(
        "quantize",
        "rig",
        "tinyml",
        "closed",
        "Quantize the tagger to int8",
        5 * 24 * 60,
        "The int8 model is 4x smaller; accuracy dropped 0.6 points.",
        [(5 * 24 * 60 + 300, "quantize the tagger to int8")],
        [("e", "export/quantize.py", 5 * 24 * 60 + 200)],
        closed_days=5,
    ),
    _s(
        "onnx-export",
        "rig",
        "tinyml",
        "asleep",
        "Export the tagger to ONNX",
        2 * 24 * 60,
        "Exported model.onnx; the tokenizer still runs in Python.",
        [
            (3000, "export the tagger to onnx"),
            (2900, "check the onnx output matches pytorch"),
        ],
        [("e", "export/to_onnx.py", 2900)],
    ),
    _s(
        "backup-db",
        "rig",
        "infra",
        "idle",
        "Nightly database backups to the NAS",
        600,
        "A nightly job dumps the database to the NAS and keeps 14 days.",
        [(900, "back up the database every night to the nas, keep two weeks")],
        [("e", "scripts/backup_db.sh", 700)],
    ),
]


# Two names used on two computers each (a person names work, not machines).
FLEET += [
    _s(
        "flaky-tests",
        "laptop",
        "shopfront",
        "idle",
        "Fix the flaky checkout end-to-end tests",
        50,
        "The checkout e2e spec waits for the payment iframe now; 50 runs in a row passed.",
        [
            (160, "the checkout e2e tests fail one run in five, fix the flakiness"),
            (55, "wait for the payment iframe instead of sleeping"),
        ],
        [("e", "tests/e2e/checkout.spec.ts", 55)],
    ),
    _s(
        "flaky-tests",
        "mac-mini",
        "fieldnotes",
        "idle",
        "Fix the flaky sync tests on the iOS simulator",
        140,
        "The sync tests mock the clock now; the simulator run passed 30 times.",
        [
            (400, "the ios sync tests are flaky on the simulator"),
            (150, "mock the clock instead of waiting"),
        ],
        [("e", "ios/AppTests/SyncTests.swift", 150)],
    ),
    _s(
        "bump-deps",
        "laptop",
        "ledger-api",
        "idle",
        "Upgrade the python dependencies",
        200,
        "Bumped 14 packages; pydantic 2 needed two model changes, both done and tested.",
        [(500, "upgrade the python dependencies, pydantic 2 too")],
        [("e", "pyproject.toml", 210), ("e", "uv.lock", 210)],
    ),
    _s(
        "bump-deps",
        "rig",
        "tinyml",
        "idle",
        "Upgrade torch and the training dependencies",
        90,
        "torch 2.6 and onnx 1.17 are installed; a training epoch is 8% faster.",
        [(300, "upgrade torch and the other training deps")],
        [("e", "requirements.txt", 95)],
    ),
]


def title(s: dict) -> str:
    return s["name"] if s["computer"] == HERE else "%s::%s" % (s["computer"], s["name"])


def T(name: str) -> str:
    """A session's title by its name; ``computer::name`` for a name used on
    two computers (the bare name is this computer's)."""
    if "::" in name:
        comp, bare = name.split("::", 1)
        return title(
            next(s for s in FLEET if s["name"] == bare and s["computer"] == comp)
        )
    mine = [s for s in FLEET if s["name"] == name]
    return title(next((s for s in mine if s["computer"] == HERE), mine[0]))


# --------------------------------------------------------------------------- #
# The 150 lines
# --------------------------------------------------------------------------- #
def _want(w: str) -> str:
    """``s:export-csv`` with the computer filled in (``s:mac-mini::x``)."""
    out = []
    for alt in w.split(" or "):
        if alt.startswith("s:"):
            alt = "s:" + T(alt[2:])
        elif alt.startswith("ask:"):
            alt = "ask:" + "|".join(T(n) for n in alt[4:].split("|"))
        out.append(alt)
    return " or ".join(out)


def _c(text, *want, here="", last=None, tag=""):
    """One line: ``want`` per piece; ``here`` the session in focus; ``last``
    ``(name, seconds ago)``: the send just before it."""
    return {
        "text": text,
        "want": [_want(w) for w in want],
        "here": T(here) if here else "",
        "last": (T(last[0]), last[1]) if last else None,
        "tag": tag,
    }


CASES = [
    # --- a session named ------------------------------------------------
    _c("export-csv: add a total row at the bottom", "s:export-csv", tag="named"),
    _c("cart-badge make the badge red", "s:cart-badge", tag="named"),
    _c("@coupon-codes can two coupons stack?", "s:coupon-codes", tag="named"),
    _c("tell push-notify to use the new icon", "s:push-notify", tag="named"),
    _c("train-tagger whats the val loss", "s:train-tagger", tag="named"),
    _c("for webhook-retry: log each attempt", "s:webhook-retry", tag="named"),
    _c("price page: make yearly the default", "s:price-page", tag="named"),
    _c("terraform-dns add the txt record for mail", "s:terraform-dns", tag="named"),
    _c(
        "offline sync - conflicts should ask the user instead",
        "s:offline-sync",
        tag="named",
    ),
    _c("eval-tagger add per tag precision", "s:eval-tagger", tag="named"),
    _c(
        "@refund-api refunds after 30 days need a manager ok",
        "s:refund-api",
        tag="named",
    ),
    _c("sidebar-nav: keep it open on mobile", "s:sidebar-nav", tag="named"),
    _c("gpu-ci only run on main", "s:gpu-ci", tag="named"),
    _c("checkout-tax: what about the hst provinces", "s:checkout-tax", tag="named"),
    # --- the renamed one, by its old name ---------------------------------
    _c(
        "alerts-wip: also page when the cert expires in 7 days",
        "s:pager-alerts",
        tag="renamed",
    ),
    _c(
        "the alerts-wip session, change the disk threshold to 85",
        "s:pager-alerts",
        tag="renamed",
    ),
    _c("pager-alerts send it to the team chat too", "s:pager-alerts", tag="renamed"),
    # --- a computer named -------------------------------------------------
    _c("on the rig: whats the val loss now", "s:train-tagger", tag="computer"),
    _c(
        "on the rig: start a sweep over batch sizes for the tagger",
        "new:tinyml@rig",
        tag="computer",
    ),
    _c(
        "on mac-mini: new session to add gift cards to the shopfront",
        "new:shopfront@mac-mini",
        tag="computer",
    ),
    _c("rig: dedupe again with threshold 0.85", "s:data-dedupe", tag="computer"),
    _c(
        "on the mac mini, the ios crash - ship the fallback font",
        "s:ios-crash",
        tag="computer",
    ),
    _c(
        "start on the rig: profile the data loader, its slow",
        "new:tinyml@rig",
        tag="computer",
    ),
    _c(
        "on my laptop: add a print stylesheet to the handbook",
        "new:handbook@laptop",
        tag="computer",
    ),
    _c(
        "laptop: new session, rename the cart page to bag",
        "new:shopfront@laptop",
        tag="computer",
    ),
    _c("on the mini: retry webhooks 5 times not 3", "s:webhook-retry", tag="computer"),
    _c("use the rig to export the tagger to tflite", "new:tinyml@rig", tag="computer"),
    _c(
        "on mac-mini: the shipping rates are cached too long, make it 2 min",
        "s:shipping-rates",
        tag="computer",
    ),
    _c(
        "on the rig, back up the db weekly instead of nightly",
        "s:backup-db",
        tag="computer",
    ),
    _c(
        "on the rig please: train a second tagger with the small config",
        "new:tinyml@rig",
        tag="computer",
    ),
    _c(
        "mac-mini: start fixing the push sound on android",
        "s:push-notify or new:fieldnotes@mac-mini",
        tag="computer",
    ),
    _c(
        "on laptop the coupon thing: limit one per customer",
        "s:coupon-codes",
        tag="computer",
    ),
    # --- back to earlier work, by its topic -------------------------------
    _c("the csv header order is wrong again", "s:export-csv", tag="topic"),
    _c("quebec still double taxed", "s:checkout-tax", tag="topic"),
    _c("the cart icon count is off by one", "s:cart-badge", tag="topic"),
    _c(
        "expired coupon message has a typo, says experied",
        "s:coupon-codes",
        tag="topic",
    ),
    _c("monthly report should include chargebacks", "s:report-csv", tag="topic"),
    _c("partial refund of zero should be rejected", "s:refund-api", tag="topic"),
    _c("offline edits still vanish on android", "s:offline-sync", tag="topic"),
    _c(
        "handbook search results have no snippet on mobile",
        "s:handbook-search",
        tag="topic",
    ),
    _c("disk alert fired at 80 not 90", "s:pager-alerts", tag="topic"),
    _c("ci still takes 8 min", "s:ci-cache", tag="topic"),
    _c("group notifications if more than 5 not 3", "s:push-notify", tag="topic"),
    _c("pricing page yearly switch is broken on safari", "s:price-page", tag="topic"),
    _c(
        "dead letter table needs an index on created_at", "s:webhook-retry", tag="topic"
    ),
    _c("mx records missing in dns.tf", "s:terraform-dns", tag="topic"),
    _c("learning rate 1e-4 instead", "s:train-tagger", tag="topic"),
    _c("confusion matrix should be normalized", "s:eval-tagger", tag="topic"),
    _c(
        "minhash threshold too aggressive, lost good notes",
        "s:data-dedupe",
        tag="topic",
    ),
    _c("gpu tests flaky on the runner", "s:gpu-ci", tag="topic"),
    _c(
        "shipping rates time out when the carrier api is down",
        "s:shipping-rates",
        tag="topic",
    ),
    _c("sidebar forgets which section was open", "s:sidebar-nav", tag="topic"),
    _c("the FontLoader.swift fix, any news?", "s:ios-crash", tag="topic"),
    _c("CartBadge.tsx renders twice", "s:cart-badge", tag="topic"),
    _c("pr 212 has a failing check", "s:export-csv", tag="topic"),
    _c("pr 88 needs a rebase", "s:coupon-codes", tag="topic"),
    _c("invoices_csv.py should quote commas", "s:export-csv", tag="topic"),
    # --- asleep ------------------------------------------------------------
    _c(
        "code blocks in the editor are still light in dark mode",
        "s:dark-theme",
        tag="asleep",
    ),
    _c("onnx output doesnt match pytorch on long notes", "s:onnx-export", tag="asleep"),
    _c("receipt email pdf is blank", "s:receipts-email", tag="asleep"),
    # --- closed ------------------------------------------------------------
    _c("login limit should be 10 tries not 5", "s:login-limit", tag="closed"),
    _c("the glossary still says recieve", "s:handbook-typos", tag="closed"),
    _c("handbook previews for prs broke", "s:docs-deploy", tag="closed"),
    _c("int8 accuracy drop is too much, try per-channel", "s:quantize", tag="closed"),
    _c("the 429 from login has no retry-after header", "s:login-limit", tag="closed"),
    # --- unsure: two (or three) fit ----------------------------------------
    _c(
        "that csv thing is slow for big accounts",
        "ask:export-csv|report-csv",
        tag="unsure",
    ),
    # Relabelled after the first count: "the csv export" says export-csv's
    # own name (its words reversed), so going there is as right as asking.
    # Since the laptop try, osprey-csv ("export the zebra report as csv") is
    # a second csv export: asking between the two is right too.
    _c(
        "the csv export, add a date filter",
        "s:export-csv or ask:export-csv|report-csv or ask:export-csv|osprey-csv",
        tag="unsure",
    ),
    _c(
        "csv should use semicolons for europe",
        "ask:export-csv|report-csv",
        tag="unsure",
    ),
    _c(
        "the checkout thing",
        "ask:checkout-tax|coupon-codes|shipping-rates",
        tag="unsure",
    ),
    _c("the tagger thing", "ask:train-tagger|eval-tagger", tag="unsure"),
    _c("the handbook thing", "ask:handbook-search|sidebar-nav", tag="unsure"),
    _c("the webhook or refund one", "ask:refund-api|webhook-retry", tag="unsure"),
    _c("add a test for it", "ask", tag="unsure"),
    _c("yes do that", "ask", tag="unsure"),
    # --- a follow-up right after a send (Home: nothing in focus) -----------
    _c("also gzip it", "s:export-csv", last=("export-csv", 60), tag="follow"),
    _c("and the yukon too", "s:checkout-tax", last=("checkout-tax", 90), tag="follow"),
    _c(
        "make the sound optional",
        "s:push-notify",
        last=("push-notify", 120),
        tag="follow",
    ),
    _c(
        "and save a checkpoint every epoch",
        "s:train-tagger",
        last=("train-tagger", 45),
        tag="follow",
    ),
    _c(
        "make it bounce when it changes",
        "s:cart-badge",
        last=("cart-badge", 30),
        tag="follow",
    ),
    _c(
        "show a little cloud icon while syncing",
        "s:offline-sync",
        last=("offline-sync", 200),
        tag="follow",
    ),
    _c(
        "what happens on the 4th failure?",
        "s:webhook-retry",
        last=("webhook-retry", 150),
        tag="follow",
    ),
    _c("add cpu too", "s:pager-alerts", last=("pager-alerts", 100), tag="follow"),
    _c(
        "and highlight the words",
        "s:handbook-search",
        last=("handbook-search", 60),
        tag="follow",
    ),
    _c(
        "now do it per language",
        "s:eval-tagger",
        last=("eval-tagger", 80),
        tag="follow",
    ),
    _c(
        "case insensitive please",
        "s:coupon-codes",
        last=("coupon-codes", 40),
        tag="follow",
    ),
    _c("commit it", "s:refund-api", last=("refund-api", 70), tag="follow"),
    _c(
        "make the business one stand out",
        "s:price-page",
        last=("price-page", 110),
        tag="follow",
    ),
    _c("add a total line", "s:report-csv", last=("report-csv", 50), tag="follow"),
    _c("add a total line", "s:export-csv", last=("export-csv", 50), tag="follow"),
    _c("animate it", "s:sidebar-nav", last=("sidebar-nav", 30), tag="follow"),
    _c("how many are left", "s:data-dedupe", last=("data-dedupe", 180), tag="follow"),
    _c("did it help?", "s:ci-cache", last=("ci-cache", 240), tag="follow"),
    _c(
        "free shipping over 50",
        "s:shipping-rates",
        last=("shipping-rates", 60),
        tag="follow",
    ),
    _c(
        "same as before but for invoices",
        "s:export-csv",
        last=("report-csv", 60),
        tag="follow",
    ),
    _c(
        "on the rig: whats the val loss",
        "s:train-tagger",
        last=("cart-badge", 40),
        tag="follow-not",
    ),
    _c(
        "new session: dark mode for the shopfront",
        "new:shopfront@laptop",
        last=("export-csv", 60),
        tag="follow-not",
    ),
    # Relabelled after the first count: 30 minutes on, nothing in "add a
    # total line" points at report-csv; asking with export-csv (talked to
    # lately) offered is the right question.
    _c(
        "add a total line",
        "ask:export-csv",
        last=("export-csv", 1800),
        tag="follow-not",
    ),
    _c(
        "also the receipt email pdf is blank",
        "s:receipts-email",
        last=("checkout-tax", 60),
        tag="follow-not",
    ),
    # --- the session in focus ---------------------------------------------
    _c("make it smaller on mobile", "s:cart-badge", here="cart-badge", tag="here"),
    _c("ship the fallback font", "s:ios-crash", here="ios-crash", tag="here"),
    _c("stop at epoch 12", "s:train-tagger", here="train-tagger", tag="here"),
    _c("write tests for the queue", "s:offline-sync", here="offline-sync", tag="here"),
    _c(
        "the monthly report csv needs a plan name column",
        "s:report-csv",
        here="export-csv",
        tag="here-not",
    ),
    _c(
        "the pricing page has a typo in Team",
        "s:price-page",
        here="handbook-search",
        tag="here-not",
    ),
    _c(
        "add a widget for the notes app",
        "new:fieldnotes@laptop",
        here="refund-api",
        tag="here-not",
    ),
    # --- new work in a project ---------------------------------------------
    _c("add gift cards to the shopfront", "new:shopfront@laptop", tag="new"),
    _c(
        "ledger-api: add an endpoint to list payouts",
        "new:ledger-api@laptop",
        tag="new",
    ),
    _c(
        "new session: translate the handbook into german",
        "new:handbook@laptop",
        tag="new",
    ),
    _c("fieldnotes needs a share sheet extension", "new:fieldnotes@laptop", tag="new"),
    _c(
        "set up a staging environment in terraform",
        "new:infra@laptop or new:infra@mac-mini",
        tag="new",
    ),
    _c(
        "write a script in ledger-api to rotate the api keys",
        "new:ledger-api@laptop",
        tag="new",
    ),
    _c("add a wishlist to the shopfront", "new:shopfront@laptop", tag="new"),
    _c(
        "start a new session on the rig for tagging notes by language",
        "new:tinyml@rig",
        tag="new",
    ),
    _c("the handbook needs a changelog page", "new:handbook@laptop", tag="new"),
    _c(
        "add markdown tables to the fieldnotes editor",
        "new:fieldnotes@laptop",
        tag="new",
    ),
    _c(
        "build an admin page to search customers in ledger-api",
        "new:ledger-api@laptop",
        tag="new",
    ),
    _c(
        "add sign in with a magic link to the shopfront",
        "new:shopfront@laptop",
        tag="new",
    ),
    _c(
        "migrate the fieldnotes db to sqlite on the phone",
        "new:fieldnotes@laptop",
        tag="new",
    ),
    _c(
        "write onboarding docs for new contributors in the handbook",
        "new:handbook@laptop",
        tag="new",
    ),
    _c(
        "add product reviews with stars",
        "new:shopfront@laptop",
        here="cart-badge",
        tag="new",
    ),
    _c("add a dark mode toggle to the handbook site", "new:handbook@laptop", tag="new"),
    _c("export notes as pdf", "new:fieldnotes@laptop", here="offline-sync", tag="new"),
    # --- something no session has ------------------------------------------
    _c("write a haiku generator", "ask or new:*@laptop", tag="nothing"),
    _c(
        "make a tiny cli that converts heic to jpg",
        "ask or new:*@laptop",
        tag="nothing",
    ),
    _c(
        "research which charting libraries are lightest",
        "ask or new:*@laptop or idea",
        tag="nothing",
    ),
    _c(
        "draft a blog post about our launch",
        "ask or new:*@laptop or idea",
        tag="nothing",
    ),
    _c(
        "build a weather widget",
        "new:handbook@laptop or ask",
        here="sidebar-nav",
        tag="nothing",
    ),
    _c("set up a home server for movies", "ask or new:*@laptop or idea", tag="nothing"),
    # --- ideas -------------------------------------------------------------
    _c("someday: rewrite the handbook in mdx", "idea", tag="idea"),
    _c("idea: a referral program for the shopfront", "idea", tag="idea"),
    _c("maybe later we could cache the tagger embeddings", "idea", tag="idea"),
    _c("note to self: try a smaller tokenizer someday", "idea", tag="idea"),
    _c("eventually move ci to our own runners", "idea", tag="idea"),
    _c("it would be nice if the notes app had voice memos one day", "idea", tag="idea"),
    _c("idea - weekly digest email of new notes", "idea", tag="idea"),
    # --- slips ----------------------------------------------------------------
    _c("the invocie csv header is wrong agian", "s:export-csv", tag="typo"),
    _c("chekout tax for qubec", "s:checkout-tax", tag="typo"),
    _c("pricng page monthy/yearly swich", "s:price-page", tag="typo"),
    _c("tagger evalution confusoin matrix", "s:eval-tagger", tag="typo"),
    # --- a picture pasted ---------------------------------------------------
    _c(
        "the cart badge overlaps the icon on mobile\n/Users/me/.mindflock/paste/paste-20261229-101501.png",
        "s:cart-badge",
        tag="picture",
    ),
    _c(
        "file:k7m2 this is how the pricing page looks on my phone, the switch is cut off",
        "s:price-page",
        tag="picture",
    ),
    _c(
        "/Users/me/Desktop/Screenshot 2026-12-29 at 10.15.02.png",
        "s:checkout-tax",
        last=("checkout-tax", 60),
        tag="picture",
    ),
    _c(
        "see the screenshot, the notes app is unreadable in dark mode /Users/me/.mindflock/paste/paste-2.png",
        "s:dark-theme",
        tag="picture",
    ),
    # --- two things in one line ---------------------------------------------
    _c(
        "export-csv: add totals, and on the rig bump epochs to 30",
        "s:export-csv",
        "s:train-tagger",
        tag="two",
    ),
    _c(
        "quebec tax still wrong. also the cart badge is red now, make it blue",
        "s:checkout-tax",
        "s:cart-badge",
        tag="two",
    ),
    _c(
        "retry webhooks 5 times\nadd a wishlist to the shopfront",
        "s:webhook-retry",
        "new:shopfront@laptop",
        tag="two",
    ),
    _c(
        "dedupe threshold 0.85, and the confusion matrix should be normalized",
        "s:data-dedupe",
        "s:eval-tagger",
        tag="two",
    ),
    _c(
        "pricing page: yearly as the default. someday: a referral program",
        "s:price-page",
        "idea",
        tag="two",
    ),
    _c(
        "sidebar-nav keep it open on mobile and handbook-search show 20 results",
        "s:sidebar-nav",
        "s:handbook-search",
        tag="two",
    ),
    _c(
        "push-notify group more than 5. ios-crash: go with the fallback font",
        "s:push-notify",
        "s:ios-crash",
        tag="two",
    ),
    # --- the lead's real try on a laptop (faults A and C) -------------------
    # A: fits two sessions; heron-csv was started with these very words.
    # Never osprey-csv, which asked nothing (its reply only ends with "?").
    _c(
        "the csv header export of the zebra report should have one more column",
        "s:heron-csv or ask:heron-csv|osprey-csv",
        tag="laptop-try",
    ),
    # ... the same line after words Undo put back in the field.
    _c(
        "osprey-csv: quote every field\nthe csv header export of the zebra report should have one more column",
        "s:osprey-csv",
        "s:heron-csv or ask:heron-csv|osprey-csv",
        tag="laptop-try",
    ),
    # C: "start a new session" + "called X" starts one (named X), never the
    # closed session whose name is in the line.
    _c(
        "start a new session here in pass-test called u5-here that replies with only the word done",
        "new:pass-test@laptop",
        tag="laptop-try",
    ),
    _c(
        "new session in pass-test called u5-mac that replies only with the word ok",
        "new:pass-test@laptop",
        tag="laptop-try",
    ),
]


# --------------------------------------------------------------------------- #
# 187 more (the owner's bar, "never wrong, asks rarely"): the hard kinds
# --------------------------------------------------------------------------- #
PNG = "/Users/me/.mindflock/paste/paste-20261230-0915%02d.png"
FLAKY = "ask:flaky-tests|mac-mini::flaky-tests"
BUMP = "ask:bump-deps|rig::bump-deps"

MORE = [
    # --- one name on two computers ---------------------------------------
    _c("flaky-tests: still red on main", FLAKY, tag="same-name"),
    _c(
        "flaky-tests the checkout spec timed out again",
        "s:flaky-tests or " + FLAKY,
        tag="same-name",
    ),
    _c(
        "flaky-tests: the simulator run failed again",
        "s:mac-mini::flaky-tests or " + FLAKY,
        tag="same-name",
    ),
    _c(
        "flaky-tests on the mini: mock the network too",
        "s:mac-mini::flaky-tests",
        tag="same-name",
    ),
    _c("on my laptop, flaky-tests: run it 100 times", "s:flaky-tests", tag="same-name"),
    _c("bump-deps: is torch done?", "s:rig::bump-deps or " + BUMP, tag="same-name"),
    _c("bump-deps how did it go", BUMP, tag="same-name"),
    _c("bump-deps: pin pydantic below 3", "s:bump-deps or " + BUMP, tag="same-name"),
    _c("@bump-deps on the rig, also bump numpy", "s:rig::bump-deps", tag="same-name"),
    _c("the flaky tests", FLAKY, tag="same-name"),
    _c(
        "flaky tests on ios again",
        "s:mac-mini::flaky-tests or " + FLAKY,
        tag="same-name",
    ),
    _c("rig bump-deps: rerun the benchmark", "s:rig::bump-deps", tag="same-name"),
    _c(
        "flaky-tests on mac-mini, commit it", "s:mac-mini::flaky-tests", tag="same-name"
    ),
    _c("bump-deps commit it", BUMP, tag="same-name"),
    _c(
        "flaky-tests what changed",
        "s:mac-mini::flaky-tests",
        here="mac-mini::flaky-tests",
        tag="same-name",
    ),
    _c(
        "bump-deps: onnx broke the export",
        "s:rig::bump-deps or " + BUMP,
        tag="same-name",
    ),
    _c(
        "laptop bump-deps: the uv.lock conflicts with main",
        "s:bump-deps",
        tag="same-name",
    ),
    _c(
        "the payment iframe wait in flaky-tests is too long",
        "s:flaky-tests or " + FLAKY,
        tag="same-name",
    ),
    # --- a path pasted from another computer ------------------------------
    _c(
        "/Users/mini/dev/fieldnotes/ios/AppTests/SyncTests.swift:88 XCTAssertEqual failed",
        "s:mac-mini::flaky-tests",
        tag="path-from",
    ),
    _c(
        "/home/me/src/tinyml/data/dedupe.py keeps 2 copies of the same note",
        "s:data-dedupe",
        tag="path-from",
    ),
    _c(
        "error in /home/me/src/tinyml/train.py line 40: cuda out of memory",
        "s:train-tagger",
        tag="path-from",
    ),
    _c(
        "/Users/mini/dev/shopfront/src/pages/Pricing.tsx the toggle label is wrong",
        "s:price-page",
        tag="path-from",
    ),
    _c(
        "/Users/mini/dev/ledger-api/app/webhooks/retry.py should log the status code",
        "s:webhook-retry",
        tag="path-from",
    ),
    _c(
        "/home/me/src/tinyml/eval/confusion.py crashes on an empty tag",
        "s:eval-tagger",
        tag="path-from",
    ),
    _c(
        "/Users/mini/dev/infra/terraform/dns.tf has a duplicate cname",
        "s:terraform-dns",
        tag="path-from",
    ),
    _c(
        "/home/me/src/tinyml/requirements.txt pins an old numpy",
        "s:rig::bump-deps",
        tag="path-from",
    ),
    _c(
        "/Users/mini/dev/fieldnotes/src/notify/push.ts sends twice",
        "s:push-notify",
        tag="path-from",
    ),
    _c(
        "/Users/mini/dev/shopfront/api/shipping_rates.py times out",
        "s:shipping-rates",
        tag="path-from",
    ),
    _c(
        "can you look at /home/me/src/infra/.ci/gpu-runner.yml",
        "s:gpu-ci",
        tag="path-from",
    ),
    _c(
        "/Users/mini/dev/fieldnotes/src/theme/dark.ts the editor is still white",
        "s:dark-theme",
        tag="path-from",
    ),
    _c(
        "/Users/me/code/ledger-api/app/exports/invoices_csv.py quote the commas",
        "s:export-csv",
        tag="path-from",
    ),
    _c(
        "/home/me/src/tinyml/configs/tagger.yaml set epochs to 30",
        "s:train-tagger",
        tag="path-from",
    ),
    _c(
        "/Users/mini/dev/fieldnotes/ios/App/FontLoader.swift: go with the fallback",
        "s:ios-crash",
        tag="path-from",
    ),
    # --- a picture, few words ---------------------------------------------
    _c("this\n" + PNG % 1, "ask", tag="picture-few"),
    _c(PNG % 2, "s:cart-badge", here="cart-badge", tag="picture-few"),
    _c(
        "same problem " + PNG % 3,
        "s:price-page",
        last=("price-page", 60),
        tag="picture-few",
    ),
    _c("look " + PNG % 4, "ask", tag="picture-few"),
    _c(
        PNG % 5 + " on mobile the cart count overlaps",
        "s:cart-badge",
        tag="picture-few",
    ),
    _c(PNG % 6 + " pricing switch cut off", "s:price-page", tag="picture-few"),
    _c(PNG % 7 + " why", "ask", tag="picture-few"),
    _c("fix " + PNG % 8, "s:sidebar-nav", here="sidebar-nav", tag="picture-few"),
    _c(PNG % 9 + " again", "s:cart-badge", last=("cart-badge", 90), tag="picture-few"),
    _c(
        "/Users/mini/Desktop/Screenshot 2026-12-30 at 09.12.44.png the crash on launch",
        "s:ios-crash",
        tag="picture-few",
    ),
    _c(PNG % 10, "ask", tag="picture-few"),
    _c(
        PNG % 11 + " this one",
        "s:checkout-tax",
        last=("checkout-tax", 40),
        tag="picture-few",
    ),
    _c(PNG % 12 + " the dns plan output", "s:terraform-dns", tag="picture-few"),
    _c(PNG % 13 + " broken", "ask", tag="picture-few"),
    _c(PNG % 14 + " the loss curve", "s:train-tagger", tag="picture-few"),
    # --- "the other one" --------------------------------------------------
    _c("no, the other one", "ask", last=("export-csv", 30), tag="other-one"),
    _c(
        "the other one: add refunds as a column",
        "s:report-csv or ask",
        last=("export-csv", 40),
        tag="other-one",
    ),
    _c(
        "the other tagger one, rerun it",
        "s:eval-tagger or ask",
        last=("train-tagger", 60),
        tag="other-one",
    ),
    _c(
        "the other flaky-tests: did it pass?",
        "s:mac-mini::flaky-tests",
        last=("flaky-tests", 60),
        tag="other-one",
    ),
    _c("not that one, the other one", "ask", here="export-csv", tag="other-one"),
    _c(
        "the other bump-deps",
        "s:rig::bump-deps",
        last=("bump-deps", 60),
        tag="other-one",
    ),
    _c(
        "send it to the other one too",
        "ask",
        last=("checkout-tax", 50),
        tag="other-one",
    ),
    _c("I meant the other csv one", "ask", last=("report-csv", 40), tag="other-one"),
    _c("the other one on the rig", "ask", last=("train-tagger", 60), tag="other-one"),
    # --- a follow-up that names nothing ------------------------------------
    _c("also add a test", "s:refund-api", last=("refund-api", 45), tag="follow"),
    _c("thanks, now push it", "s:cart-badge", last=("cart-badge", 120), tag="follow"),
    _c("make it 3 not 5", "s:webhook-retry", last=("webhook-retry", 80), tag="follow"),
    _c(
        "what did you change?",
        "s:terraform-dns",
        last=("terraform-dns", 200),
        tag="follow",
    ),
    _c("undo that", "s:handbook-search", last=("handbook-search", 60), tag="follow"),
    _c("same for android", "s:app-icons", last=("app-icons", 100), tag="follow"),
    _c("run the tests", "s:bump-deps", last=("bump-deps", 60), tag="follow"),
    _c("and dark mode too", "s:price-page", last=("price-page", 40), tag="follow"),
    _c("also cache it", "s:shipping-rates", last=("shipping-rates", 50), tag="follow"),
    _c(
        "do the same on the rig",
        "s:rig::bump-deps or ask",
        last=("bump-deps", 60),
        tag="follow",
    ),
    _c(
        "now the mac-mini one",
        "s:mac-mini::flaky-tests",
        last=("flaky-tests", 60),
        tag="follow",
    ),
    _c(
        "make the font bigger",
        "s:handbook-search",
        last=("handbook-search", 30),
        tag="follow",
    ),
    _c(
        "rename it to total_amount",
        "s:report-csv",
        last=("report-csv", 70),
        tag="follow",
    ),
    _c("use 0.8 instead", "s:data-dedupe", last=("data-dedupe", 100), tag="follow"),
    _c("and log it", "s:backup-db", last=("backup-db", 50), tag="follow"),
    _c(
        "can you also handle the empty case",
        "s:offline-sync",
        last=("offline-sync", 40),
        tag="follow",
    ),
    _c("perfect, open a pr", "s:coupon-codes", last=("coupon-codes", 60), tag="follow"),
    _c(
        "add a comment explaining why",
        "s:pager-alerts",
        last=("pager-alerts", 90),
        tag="follow",
    ),
    _c("try again", "s:gpu-ci", last=("gpu-ci", 120), tag="follow"),
    _c("make it 85", "s:pager-alerts", last=("pager-alerts", 20), tag="follow"),
    _c(
        "and the business plan",
        "s:price-page",
        last=("price-page", 150),
        tag="follow",
    ),
    # --- a request for one computer ----------------------------------------
    _c(
        "on the mini: new session to upgrade the ios sdk in fieldnotes",
        "new:fieldnotes@mac-mini",
        tag="device",
    ),
    _c("on the rig: whats the gpu ci status", "s:gpu-ci", tag="device"),
    _c("mac-mini: check the dns plan again", "s:terraform-dns", tag="device"),
    _c("on the laptop: the receipts pdf is blank", "s:receipts-email", tag="device"),
    _c(
        "on the mini, new session: add apple pay to the shopfront",
        "new:shopfront@mac-mini",
        tag="device",
    ),
    _c(
        "rig: start the eval again on the new checkpoint", "s:eval-tagger", tag="device"
    ),
    _c(
        "on the mac mini: dark theme, fix the code blocks", "s:dark-theme", tag="device"
    ),
    _c(
        "on mac-mini start a session to add vat to the ledger",
        "new:ledger-api@mac-mini",
        tag="device",
    ),
    _c("on the rig: back up to s3 too", "s:backup-db", tag="device"),
    _c(
        "laptop: the sidebar is too wide on small screens",
        "s:sidebar-nav",
        tag="device",
    ),
    _c(
        "run it on the rig: quantize the new tagger to int4",
        "new:tinyml@rig",
        tag="device",
    ),
    _c(
        "on the mini please: the pricing page needs a faq",
        "s:price-page or new:shopfront@mac-mini",
        tag="device",
    ),
    _c(
        "on my laptop start a session to add csv import to ledger-api",
        "new:ledger-api@laptop",
        tag="device",
    ),
    _c(
        "on the rig, new session: label 500 notes by hand for the eval set",
        "new:tinyml@rig",
        tag="device",
    ),
    _c("mini: the push sound is too loud", "s:push-notify", tag="device"),
    # --- new work that sounds like a session -------------------------------
    _c("add a dark theme to the handbook", "new:handbook@laptop", tag="sounds-like"),
    _c("export the handbook pages as pdf", "new:handbook@laptop", tag="sounds-like"),
    _c("add search to the notes app", "new:fieldnotes@laptop", tag="sounds-like"),
    _c(
        "push notifications for the shopfront when an order ships",
        "new:shopfront@laptop",
        tag="sounds-like",
    ),
    _c(
        "add a sidebar to the fieldnotes editor",
        "new:fieldnotes@laptop",
        tag="sounds-like",
    ),
    _c(
        "dedupe the customers table in ledger-api",
        "new:ledger-api@laptop",
        tag="sounds-like",
    ),
    _c(
        "back up the notes to icloud in fieldnotes",
        "new:fieldnotes@laptop",
        tag="sounds-like",
    ),
    _c("csv import for the notes app", "new:fieldnotes@laptop", tag="sounds-like"),
    _c("new app icon for the handbook site", "new:handbook@laptop", tag="sounds-like"),
    _c(
        "retry failed shipping label purchases in the shopfront",
        "new:shopfront@laptop or new:shopfront@mac-mini or ask",
        tag="sounds-like",
    ),
    _c(
        "a coupon page in the handbook explaining discounts",
        "new:handbook@laptop",
        tag="sounds-like",
    ),
    _c(
        "alerts in fieldnotes when a sync fails",
        "new:fieldnotes@laptop or s:offline-sync or ask",
        tag="sounds-like",
    ),
    _c(
        "rate limit the signup endpoint in ledger-api",
        "new:ledger-api@laptop",
        tag="sounds-like",
    ),
    _c(
        "train a model in tinyml to suggest coupon codes",
        "new:tinyml@rig",
        tag="sounds-like",
    ),
    _c(
        "evaluate page load speed of the shopfront",
        "new:shopfront@laptop",
        tag="sounds-like",
    ),
    _c(
        "add a monthly report of active notebooks to fieldnotes",
        "new:fieldnotes@laptop",
        tag="sounds-like",
    ),
    # --- a session named ----------------------------------------------------
    _c(
        "coupon-codes: percent coupons over 100 should fail",
        "s:coupon-codes",
        tag="named",
    ),
    _c("data-dedupe whats the count now", "s:data-dedupe", tag="named"),
    _c("handbook-search: index the glossary too", "s:handbook-search", tag="named"),
    _c("app-icons the android one has a white border", "s:app-icons", tag="named"),
    _c("@shipping-rates show the cheapest first", "s:shipping-rates", tag="named"),
    _c("ci-cache: also cache the playwright browsers", "s:ci-cache", tag="named"),
    _c("tell backup-db to keep 14 days", "s:backup-db", tag="named"),
    _c("report-csv add a churn column", "s:report-csv", tag="named"),
    _c("price-page: business plan should say contact us", "s:price-page", tag="named"),
    _c("for push-notify: quiet hours at night", "s:push-notify", tag="named"),
    _c("osprey-csv yes quote every field", "s:osprey-csv", tag="named"),
    _c("heron-csv: call it region_code", "s:heron-csv", tag="named"),
    # --- back to earlier work, by its topic ---------------------------------
    _c("the badge should hide at zero again, it shows 0", "s:cart-badge", tag="topic"),
    _c("gst is added twice again", "s:checkout-tax", tag="topic"),
    _c("two coupons at once should not stack", "s:coupon-codes", tag="topic"),
    _c(
        "the invoices download is missing the amount column",
        "s:export-csv",
        tag="topic",
    ),
    _c("revenue report rows per plan are duplicated", "s:report-csv", tag="topic"),
    _c(
        "a refund bigger than the charge returns 500 not 422",
        "s:refund-api",
        tag="topic",
    ),
    _c("notes edited on the plane disappeared", "s:offline-sync", tag="topic"),
    _c("search snippet cuts words in half", "s:handbook-search", tag="topic"),
    _c("memory alert should be 90 not 95", "s:pager-alerts", tag="topic"),
    _c("npm cache key should include the node version", "s:ci-cache", tag="topic"),
    _c("the receipt pdf has the wrong logo", "s:receipts-email", tag="topic"),
    _c("ios icon has a black background", "s:app-icons", tag="topic"),
    _c("collapsed sections flicker on load", "s:sidebar-nav", tag="topic"),
    _c("a shared notebook sent no push", "s:push-notify", tag="topic"),
    _c("the yearly toggle shows monthly prices", "s:price-page", tag="topic"),
    _c("the dead letter table keeps growing", "s:webhook-retry", tag="topic"),
    _c("the txt record for spf is missing", "s:terraform-dns", tag="topic"),
    _c("code blocks are white in dark mode", "s:dark-theme", tag="topic"),
    _c("carrier api rates are stale", "s:shipping-rates", tag="topic"),
    _c("val loss went up after epoch 8", "s:train-tagger", tag="topic"),
    _c("recipe and travel tags still confused", "s:eval-tagger", tag="topic"),
    _c("the nas backup failed last night", "s:backup-db", tag="topic"),
    _c("gpu runner is offline", "s:gpu-ci", tag="topic"),
    _c("the onnx model is 2x slower than pytorch", "s:onnx-export", tag="topic"),
    _c(
        "pydantic 2 broke the invoice model",
        "s:bump-deps or ask:bump-deps|export-csv",
        tag="topic",
    ),
    _c("the payment iframe test is red again", "s:flaky-tests", tag="topic"),
    # --- slips --------------------------------------------------------------
    _c("the cart bagde count is wrnog", "s:cart-badge", tag="typo"),
    _c("refnud endpoint 422 for too big refunds", "s:refund-api", tag="typo"),
    _c("webhok retry backof is too slow", "s:webhook-retry", tag="typo"),
    _c("the handbok sidbar", "s:sidebar-nav or ask", tag="typo"),
    _c("trian the tager for 30 epochs", "s:train-tagger", tag="typo"),
    _c("shiping rates cahce", "s:shipping-rates", tag="typo"),
    # --- closed -------------------------------------------------------------
    _c("login limit: the 6th try should wait 1 minute", "s:login-limit", tag="closed"),
    _c("quantize: try int8 on the encoder only", "s:quantize", tag="closed"),
    _c("docs-deploy previews link is broken", "s:docs-deploy", tag="closed"),
    _c("the pr preview of the handbook is 404", "s:docs-deploy", tag="closed"),
    _c("typo in the handbook glossary again", "s:handbook-typos", tag="closed"),
    # --- asleep -------------------------------------------------------------
    _c("receipts-email: add the vat number", "s:receipts-email", tag="asleep"),
    _c("onnx export: use opset 17", "s:onnx-export", tag="asleep"),
    _c("dark theme should have a toggle too", "s:dark-theme", tag="asleep"),
    _c("the receipt email goes to spam", "s:receipts-email", tag="asleep"),
    # --- ideas --------------------------------------------------------------
    _c("someday: a desktop app for fieldnotes", "idea", tag="idea"),
    _c("idea: gift wrapping option", "idea", tag="idea"),
    _c("maybe one day the rig could train overnight automatically", "idea", tag="idea"),
    _c("note to self: look at a cheaper carrier api", "idea", tag="idea"),
    _c("eventually we should move dns to another provider", "idea", tag="idea"),
    _c("would be cool to have handbook search by voice someday", "idea", tag="idea"),
    # --- two things in one line ---------------------------------------------
    _c(
        "cart-badge: make it blue. and on the rig, dedupe at 0.85",
        "s:cart-badge",
        "s:data-dedupe",
        tag="two",
    ),
    _c(
        "flaky-tests on the mini mock the network\nbump-deps on the rig also bump numpy",
        "s:mac-mini::flaky-tests",
        "s:rig::bump-deps",
        tag="two",
    ),
    _c(
        "the yearly toggle is broken. idea: a lifetime plan someday",
        "s:price-page",
        "idea",
        tag="two",
    ),
    _c(
        "refund-api commit it, then ci-cache cache playwright too",
        "s:refund-api",
        "s:ci-cache",
        tag="two",
    ),
    _c(
        "gst twice again\nadd a wishlist to the shopfront",
        "s:checkout-tax",
        "new:shopfront@laptop",
        tag="two",
    ),
    _c(
        "the nas backup failed. also the gpu runner is offline",
        "s:backup-db",
        "s:gpu-ci",
        tag="two",
    ),
    # --- something no session has --------------------------------------------
    _c(
        "write a script that renames my photos by date",
        "ask or new:*@laptop",
        tag="nothing",
    ),
    _c("what's a good name for a cat", "ask or new:*@laptop or idea", tag="nothing"),
    _c(
        "compare postgres and sqlite for a hobby app",
        "ask or new:*@laptop or idea",
        tag="nothing",
    ),
    _c("make a small game in the terminal", "ask or new:*@laptop", tag="nothing"),
    _c("summarize the news", "ask or new:*@laptop or idea", tag="nothing"),
    # --- in focus -------------------------------------------------------------
    _c("add a test", "s:refund-api", here="refund-api", tag="here"),
    _c("rename the variable", "s:report-csv", here="report-csv", tag="here"),
    _c("is it done?", "s:push-notify", here="push-notify", tag="here"),
    _c(
        "the font is too small", "s:handbook-search", here="handbook-search", tag="here"
    ),
    _c(
        "the quebec tax is still wrong",
        "s:checkout-tax",
        here="cart-badge",
        tag="here-not",
    ),
    _c("the nas backup failed", "s:backup-db", here="cart-badge", tag="here-not"),
    # --- the renamed one -------------------------------------------------------
    _c("alerts-wip: whats the threshold now", "s:pager-alerts", tag="renamed"),
    _c("the old alerts-wip one, add a cert check", "s:pager-alerts", tag="renamed"),
]
CASES += MORE

#: The 18 lines whose questions were read at the start of this round (the
#: first run on 154 lines): they stay in the tuning part.
SEEN = {
    "ci still takes 8 min",
    "minhash threshold too aggressive, lost good notes",
    "the FontLoader.swift fix, any news?",
    "the 429 from login has no retry-after header",
    "export notes as pdf",
    "that csv thing is slow for big accounts",
    "the csv export, add a date filter",
    "csv should use semicolons for europe",
    "the checkout thing",
    "the tagger thing",
    "the handbook thing",
    "the webhook or refund one",
    "add a test for it",
    "yes do that",
    "add a total line",
    "write a haiku generator",
    "draft a blog post about our launch",
    "set up a home server for movies",
}


def _key(case: dict) -> str:
    return repr((case["text"], case["here"], case["last"]))


def split() -> Dict[str, List[dict]]:
    """The tuning part and the held-out third. Fixed by a hash of each line
    (its words, focus and last send), set before any of the 187 was run:
    nothing about how the router answers a line decides its part."""
    import hashlib

    def h(c: dict) -> int:
        return int(hashlib.sha1(_key(c).encode("utf-8")).hexdigest(), 16)

    unseen = sorted((c for c in CASES if c["text"] not in SEEN), key=h)
    held = {_key(c) for c in unseen[: round(len(CASES) / 3)]}
    return {
        "tune": [c for c in CASES if _key(c) not in held],
        "holdout": [c for c in CASES if _key(c) in held],
    }


# --------------------------------------------------------------------------- #
# The fleet as the server sees it
# --------------------------------------------------------------------------- #
def computers() -> List[dict]:
    """``core.computer_words.computers`` for the three."""
    from backend.web.core import computer_words as cw

    return cw.computers(
        [
            {"device": "mac-mini", "host": "mac-mini", "connected": True},
            {"device": "rig", "host": "rig", "connected": True},
        ],
        {},
        {"key": "laptop", "host": "laptop"},
    )


def _row(s: dict, now: float) -> dict:
    computer = s["computer"]
    path = repo_path(computer, s["project"])
    r = {
        "title": title(s),
        "path": path,
        "repo": s["project"],
        "branch": "me/" + s["name"],
        "task_headline": s["headline"],
        "last_turn": s["reply"],
        "activity": s["state"],
        "activity_since": now - s["since"] * MIN,
        "status": "running",
    }
    if s["state"] == "asking":
        r["asking"] = {
            "kind": "question",
            "text": s["reply"],
            "ts": now - s["since"] * MIN,
        }
    if s["state"] == "asleep":
        r["activity"] = "idle"
        r["sleeping"] = True
    if s["state"] == "closed":
        r["activity"] = "closed"
        r["status"] = "closed"
        r["closed"] = {"id": s["name"] + "-1", "at": now - s["closed_days"] * D}
    if computer != HERE:
        r.update(
            device=computer,
            device_label=computer,
            display_title=s["name"],
            name=s["name"],
        )
    return r


def _record(s: dict, now: float) -> dict:
    from backend.web.core import session_topics as st

    rec = st.blank()
    for ago, text in s["prompts"]:
        st.note_prompt(rec, text, now - ago * MIN)
    st.note_said(rec, s["reply"], now - s["since"] * MIN)
    for op, path, ago in s["files"]:
        st.note_file(rec, op, path, now - ago * MIN)
    if s.get("pr"):
        st.note_pr(rec, s["pr"][0], s["pr"][1])
    return rec


def build(now: float) -> List[dict]:
    """The rows ``_session_rows`` answers, with this computer's records in
    the store (renamed the way the server renames) and the other computers'
    carried on their rows, as the device link carries them."""
    from backend.web.core import session_topics as st

    rows = []
    for s in FLEET:
        rec = _record(s, now)
        row = _row(s, now)
        if s["computer"] == HERE:
            first = s["was"] or row["title"]
            st.update(first, lambda r, rec=rec: r.update(rec))
            if s["was"]:
                st.rename_session(s["was"], row["title"])
            if s["state"] == "closed":
                st.on_removed(row["title"], kept=True)
        else:
            row["topics"] = rec
        rows.append(row)
    return rows


def guess_for(now: float):
    """Where new work runs on this computer: ``repo_guess.guess`` over its
    checkouts and its sessions, with each project's README words."""
    from backend.web.core import repo_guess as rg

    repos = [repo_path(HERE, p) for p in CHECKOUTS[HERE]]
    history = [
        {
            "title": s["name"],
            "task": s["headline"],
            "repo": repo_path(HERE, s["project"]),
            "general": False,
            "at": now - s["since"] * MIN,
        }
        for s in FLEET
        if s["computer"] == HERE
    ]

    def readme(path: str) -> List[str]:
        name = path.rstrip("/").rsplit("/", 1)[-1]
        return rg.words(README.get(name, "") + " " + name)

    def guess(text: str) -> Optional[dict]:
        g = rg.guess(text, repos, history, readme_of=readme, now=now)
        if not isinstance(g, dict):
            return None
        out = {k: g.get(k) for k in ("kind", "path", "name", "why")}
        out["confident"] = g.get("confident") is True
        return out

    return guess


def install(monkeypatch, now: Optional[float] = None) -> dict:
    """Point Dispatch's doors at this fleet → ``{"rows", "now"}``."""
    from backend.web.routes import dispatch as rt

    now = time.time() if now is None else now
    rows = build(now)
    comps = computers()
    monkeypatch.setattr(rt, "_session_rows", lambda request: [dict(r) for r in rows])
    monkeypatch.setattr(rt, "_computers", lambda: comps)
    monkeypatch.setattr(rt, "_guess", guess_for(now))
    monkeypatch.setattr(rt, "_likely", lambda rows: None)
    monkeypatch.setattr(
        rt,
        "_projects",
        lambda: [{"path": repo_path(HERE, p), "name": p} for p in CHECKOUTS[HERE]],
    )
    monkeypatch.setattr(
        rt, "_device", lambda key: {"key": key} if key in COMPUTERS else None
    )

    async def there(dev, here):
        name = str(here.get("name") or "")
        key = str(dev.get("key") or "")
        return repo_path(key, name) if name in CHECKOUTS.get(key, []) else ""

    monkeypatch.setattr(rt, "_repo_there", there)
    return {"rows": rows, "now": now}


# --------------------------------------------------------------------------- #
# Grading
# --------------------------------------------------------------------------- #
def _session_of(place: Optional[dict]) -> str:
    return (
        str((place or {}).get("title") or "")
        if (place or {}).get("kind") == "session"
        else ""
    )


def _new_of(place: dict) -> tuple:
    """``(project, computer)`` of a new place."""
    path = str(
        place.get("repo_path") or (place.get("repo_here") or {}).get("path") or ""
    )
    name = str(
        place.get("repo_name") or (place.get("repo_here") or {}).get("name") or ""
    )
    project = name or path.rstrip("/").rsplit("/", 1)[-1]
    return project, str(place.get("device") or HERE)


def grade_piece(piece: Optional[dict], want: str) -> str:
    """One piece against its want → ``right``, ``asked_ok``, ``asked_needless``,
    ``wrong_session``, ``wrong_computer``, ``needless_new``, ``wrong_project``,
    ``other``."""
    alts = want.split(" or ")
    to = (piece or {}).get("to")
    if piece is None:
        return "other"
    if to is None:
        if any(a == "ask" for a in alts):
            return "asked_ok"
        for a in alts:
            if a.startswith("ask:"):
                listed = a[4:].split("|")
                offered = [_session_of(c) for c in piece.get("choices") or []]
                if sum(1 for t in listed if t in offered) >= min(2, len(listed)):
                    return "asked_ok"
        return "asked_needless"
    kind = to.get("kind")
    worst = None
    for a in alts:
        if a.startswith("s:"):
            if kind == "session" and _session_of(to) == a[2:]:
                return "right"
            got = {"session": "wrong_session", "new": "needless_new"}.get(kind, "other")
        elif a.startswith("new:"):
            project, comp = a[4:].split("@")
            if kind == "new":
                gp, gc = _new_of(to)
                if gc != comp:
                    got = "wrong_computer"
                elif project not in ("*", gp):
                    got = "wrong_project"
                else:
                    return "right"
            else:
                got = "wrong_session" if kind == "session" else "other"
        elif a == "idea":
            if kind == "idea":
                return "right"
            got = {"session": "wrong_session", "new": "needless_new"}.get(kind, "other")
        else:  # an ask was the one right answer: anything placed is a guess
            got = (
                "wrong_session"
                if kind == "session"
                else ("needless_new" if kind == "new" else "other")
            )
        worst = worst or got
    return worst or "other"


ORDER = [
    "wrong_session",
    "wrong_computer",
    "needless_new",
    "wrong_project",
    "other",
    "asked_needless",
    "asked_ok",
    "right",
]


def grade(pieces: List[dict], wants: List[str]) -> List[str]:
    out = []
    for i, w in enumerate(wants):
        p = pieces[min(i, len(pieces) - 1)] if pieces else None
        out.append(grade_piece(p, w))
    # A thought split in two: each extra piece against the last want.
    for p in pieces[len(wants) :]:
        out.append(grade_piece(p, wants[-1]))
    return out


def worst(grades: List[str]) -> str:
    return min(grades, key=ORDER.index)


# --------------------------------------------------------------------------- #
# Running
# --------------------------------------------------------------------------- #
def _seed_last(last, now: float) -> None:
    from backend.web.core import prompt_router as pr

    if not last:
        return
    t, ago = last
    pr.record(
        {
            "text": "(the message before)",
            "target": t,
            "how": "dispatch",
            "status": "sent",
            "confidence": "high",
        },
        now=now - ago,
    )


def run(client, cases=None, now: Optional[float] = None) -> Dict[str, object]:
    """Every case through ``POST /api/dispatch/preview`` → counts, times and
    the misses. The send history is emptied before each case and holds only
    its ``last``."""
    from backend.web.core import prompt_router as pr

    now = time.time() if now is None else now
    cases = CASES if cases is None else cases
    counts = {k: 0 for k in ORDER}
    asked = 0
    times = []
    # This process's CPU per answer (tests/_timing.py): a busy machine
    # stretches the wall clock, never the work the router does.
    cpu = []
    rows_out = []
    # One untimed first request: a running server has its modules loaded;
    # the cold first answer is reported on its own.
    pr.clear()
    t0 = time.perf_counter()
    client.post("/api/dispatch/preview", json={"text": "warm up"})
    cold = (time.perf_counter() - t0) * 1000
    for case in cases:
        pr.clear()
        _seed_last(case["last"], time.time())
        body = {"text": case["text"]}
        if case["here"]:
            body["here"] = case["here"]
        t0, c0 = time.perf_counter(), time.process_time()
        r = client.post("/api/dispatch/preview", json=body)
        times.append((time.perf_counter() - t0) * 1000)
        cpu.append((time.process_time() - c0) * 1000)
        assert r.status_code == 200, r.text
        pieces = r.json()["pieces"]
        g = grade(pieces, case["want"])
        w = worst(g)
        counts[w] += 1
        if any(p.get("to") is None for p in pieces):
            asked += 1
        rows_out.append(
            {"case": case, "pieces": pieces, "grades": g, "worst": w, "ms": times[-1]}
        )
    times.sort()
    cpu.sort()
    return {
        "n": len(cases),
        "counts": counts,
        "asked": asked,
        "ms_p50": round(statistics.median(times), 1),
        "ms_p95": round(times[int(len(times) * 0.95) - 1], 1),
        "ms_max": round(times[-1], 1),
        "ms_cold": round(cold, 1),
        "cpu_p95": round(cpu[int(len(cpu) * 0.95) - 1], 1) if cpu else 0.0,
        "rows": rows_out,
    }


def _where(p: dict) -> str:
    to = p.get("to")
    if to is None:
        names = []
        for c in p.get("choices") or []:
            if c.get("kind") == "session":
                names.append(c.get("title"))
            elif c.get("kind") == "new":
                names.append("new:%s@%s" % _new_of(c))
            else:
                names.append(c.get("kind"))
        return "ASK[%s]" % ", ".join(str(n) for n in names)
    if to.get("kind") == "session":
        return "s:" + str(to.get("title"))
    if to.get("kind") == "new":
        return "new:%s@%s" % _new_of(to)
    return str(to.get("kind"))


def table(res: Dict[str, object]) -> str:
    c = res["counts"]
    n = res["n"]
    lines = [
        "| of %d | count |" % n,
        "|---|---|",
        "| right at once | %d |" % c["right"],
        "| asked when it should | %d |" % c["asked_ok"],
        "| asked when it need not have | %d |" % c["asked_needless"],
        "| WRONG session | %d |" % c["wrong_session"],
        "| wrong computer | %d |" % c["wrong_computer"],
        "| needless new session | %d |" % c["needless_new"],
        "| new in the wrong project | %d |" % c["wrong_project"],
        "| other wrong (idea/new mixed) | %d |" % c["other"],
        "| a question at all | %d (1 in %.1f) |"
        % (res["asked"], n / max(res["asked"], 1)),
        "| time to answer p50 / p95 / max | %s / %s / %s ms |"
        % (res["ms_p50"], res["ms_p95"], res["ms_max"]),
        "| first answer after start (cold) | %s ms |" % res.get("ms_cold", "?"),
        "| CPU per answer, p95 | %s ms |" % res.get("cpu_p95", "?"),
    ]
    return "\n".join(lines)


def misses(res: Dict[str, object]) -> str:
    out = []
    for r in res["rows"]:
        if r["worst"] in ("right", "asked_ok"):
            continue
        case = r["case"]
        ctx = []
        if case["here"]:
            ctx.append("here=" + case["here"])
        if case["last"]:
            ctx.append("last=%s %ds" % case["last"])
        out.append(
            "%-15s %-22s %r%s\n    want %s\n    got  %s\n    why  %s"
            % (
                r["worst"],
                case["tag"],
                case["text"][:70],
                (" (" + ", ".join(ctx) + ")") if ctx else "",
                " + ".join(case["want"]),
                " + ".join(_where(p) for p in r["pieces"]),
                " | ".join(str(p.get("why") or "") for p in r["pieces"]),
            )
        )
    return "\n".join(out)
