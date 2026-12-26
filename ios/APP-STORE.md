# The App Store files (T-159)

Everything App Store Connect asks for, ready to paste or upload, with
**nothing sent**: no Apple account was used, no certificate, profile or app
record was made, nothing was uploaded and nothing was installed. What only the
owner can do, in order, is the checklist in
[docs/iphone.md › For the owner](../docs/iphone.md#for-the-owner-what-only-your-apple-account-can-do).

Apple's rules were read on Apple's own pages on 2026-12-26: the
[App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/)
(last updated 16 October 2026), the
[screenshot specifications](https://developer.apple.com/help/app-store-connect/reference/screenshot-specifications/),
the [platform version properties](https://developer.apple.com/help/app-store-connect/reference/platform-version-information/),
[App privacy details](https://developer.apple.com/app-store/app-privacy-details/),
[required-reason APIs](https://developer.apple.com/documentation/bundleresources/describing-use-of-required-reason-api),
and the export compliance pages named below.

## What is where

| What | File | Goes to |
|---|---|---|
| Name, subtitle, description, keywords, promotional text, What's New | `fastlane/metadata/en-US/*.txt` | App Store Connect › the app › the version's App Store tab (paste each file) |
| Support, marketing and privacy addresses | `fastlane/metadata/en-US/*_url.txt` | the same tab (Support URL, Marketing URL) and App Information (Privacy Policy URL) |
| Copyright, categories | `fastlane/metadata/copyright.txt`, `primary_category.txt`, `secondary_category.txt` | the version tab (Copyright), App Information (Category) |
| Review notes, contact | `fastlane/metadata/review_information/*.txt` | the version tab › App Review Information |
| Screenshots | `fastlane/screenshots/en-US/*.png` (made by `scripts/app_store_shots.sh`) | the version tab › iPhone screenshots: the `6.9-inch_*` files in the large Dynamic Island slot, the `6.3-inch_*` files in the medium (required) slot |
| Privacy policy text, App Privacy answers | [`docs/ios-privacy.md`](../docs/ios-privacy.md) | the policy on a public https page; the answers in App Store Connect › App Privacy |
| Privacy manifest | `Shared/PrivacyInfo.xcprivacy` | built into the app and each extension (nothing to do) |
| Export compliance | `Config/Info.plist` (`ITSAppUsesNonExemptEncryption`) and [below](#export-compliance) | built in; confirm the answer below |

The files follow fastlane's `deliver` layout so they can be uploaded by it
later, but **nothing here needs fastlane**: each `.txt` is the text of one
field, to paste as it is. No Fastfile or Appfile is written (they would need
the team id and Apple ID, and are useless without fastlane). The folder is
`ios/fastlane/`, not `ios/MindFlock/fastlane/` as the ticket names it:
`ios/MindFlock/` is a synchronised folder, so every file in it would be copied
into the app.

`tests/unit/test_ios_app_store.py` checks the lengths against Apple's limits,
that the description says the app needs a computer, that every blank is
listed below, the manifest against the code, and the screenshots' sizes.

## The name (decision 75, open)

OD-75 recommends **"MindFlock"**, "to check before anything else". It is
**taken**: Apple's public search (`itunes.apple.com/search?term=MindFlock&entity=software`,
US and GB storefronts, 2026-12-26) lists an app named exactly "MindFlock" by
another seller, live since November 2026. No app's name starts with
"MindFlock" otherwise. Names must be unique (Guideline 2.3.7), so the listing
needs another. Candidates (from `notes/iphone-spikes.md`, both under the 30
characters allowed):

| Candidate | Length | Note |
|---|---|---|
| MindFlock: Coding Agents | 24 | says what it is in search results |
| MindFlock Agents | 16 | shorter |

Whether a name is free is known only when the app record is made in App Store
Connect. `fastlane/metadata/en-US/name.txt` holds the blank with these
candidates. The name under the icon (`MF_DISPLAY_NAME`, now "MindFlock") may
stay shorter than the store name.

## The listing

| Field | Text | Length (limit) |
|---|---|---|
| Subtitle | Answer your coding agents | 25 (30) |
| Promotional text | `promotional_text.txt` | 147 (170) |
| Description | `description.txt`; first paragraph after the opening says plainly "It needs MindFlock running on your computer", that there is no cloud or account, and that Tailscale is needed on both | 2634 (4000) |
| Keywords | `keywords.txt`, comma separated | 98 bytes (100) |
| What's New | `release_notes.txt` | App Store Connect does not ask for it on the first version; use it as TestFlight's "What to Test" |
| Categories | Developer Tools, then Productivity | recommendation |

**Age rating** (App Store Connect asks a questionnaire): the app has no user
content from strangers, no web browsing (the web view opens only the
person's own paired computers; other links open in Safari), no purchases, no
ads. Suggested answers: "None" or "No" throughout, which gives the lowest
rating. The owner answers it; it was not filled here.

## Export compliance

What the code uses (`grep` of every Swift file the app and its extensions
build; no third-party code, `test_ios_app_store.py` checks the imports):

| Use | Where | Framework |
|---|---|---|
| HTTPS to the person's computer and to the relay | `URLSession`, `WKWebView` | Apple's (iOS TLS) |
| Checking the computer's identity: Ed25519 signature check | `Shared/PairClient.swift` | CryptoKit |
| Notification keys: X25519 key agreement, HKDF-SHA256, HMAC-SHA256 | `MindFlock/Pairing/PushPairing.swift`, `Shared/PushKeys.swift` | CryptoKit |
| Opening sealed notes: AES-256-GCM decryption | `Shared/SealedNote.swift` | CryptoKit |
| Keychain storage | `Shared/Keychain.swift` | Security |

All of it is standard algorithms through Apple's own frameworks; nothing is
proprietary and nothing is implemented by the app itself.

**The answer to confirm:** in App Store Connect's encryption questions, "Your
app uses encryption limited to that within the Apple operating system", which
Apple's
[export compliance documentation](https://developer.apple.com/help/app-store-connect/reference/export-compliance-documentation-for-encryption)
lists as "No documentation required in App Store Connect". The matching
Info.plist key is already in `Config/Info.plist`:

```xml
<key>ITSAppUsesNonExemptEncryption</key>
<false/>
```

Apple's
[key documentation](https://developer.apple.com/documentation/bundleresources/information-property-list/itsappusesnonexemptencryption):
"Set the value … to NO … to indicate that your app … either uses no
encryption, or only uses encryption that's exempt from export compliance
requirements", and
[Complying with encryption export regulations](https://developer.apple.com/documentation/security/complying-with-encryption-export-regulations):
"Typically, the use of encryption that's built into the operating system—for
example, when your app makes HTTPS connections using URLSession—is exempt from
export documentation upload requirements".

What to weigh before confirming (not settled here):

- The AES-GCM is for **confidentiality** of the notification's content, not
  only authentication. It runs through CryptoKit, which is part of iOS, so it
  is "encryption within the Apple operating system"; Apple's pages name HTTPS
  and URLSession as the example and do not name CryptoKit.
- Apple's overview page lists "Crypto functionality within Apple's operating
  system" among things that "require an export compliance determination", while
  its documentation table says the same case needs no documentation. Read
  together: the determination is the answer above; no upload follows.
- The same page says an app using exempt encryption "might alternatively be
  required to submit a year-end self-classification report to the U.S.
  government". Whether that applies to a free app using only the OS's
  encryption under current U.S. rules was **not checked**; it is the owner's
  call (or an adviser's).
- France: Apple's table asks for a French declaration only for standard
  algorithms **not** provided by the OS, or proprietary ones. Not needed with
  the answer above.

## Review notes and what is native

The notes to paste are `fastlane/metadata/review_information/notes.txt`
(2758 of 4000 bytes): how to try the app with no computer (the demo, step by
step), why there is no demo account, what is native, and that it neither
mirrors the computer's screen nor downloads code.

**The demo was checked from a real first launch**, not from a launch
argument: `MindFlockUITests/ReviewerPathUITests` installs the app on a fresh
simulator and taps, as a reviewer would, *About MindFlock* (the policy row and
the relay paragraph are there before any pairing), *Try a demo flock*, *Go
through them*, Yes, *No…* (Send stays off until there are words) with a note,
Yes, *Back to the home*, a session page, the Dispatch bar, and *Leave the
demo*. It passes on iOS 26.5 (iPhone 17 Pro and 17 Pro Max). The demo needs no
network (`DemoTests.testOpeningTheDemoTouchesNoComputer` uses a transport that
fails any request).

## Likely refusals

From the guidelines as Apple publishes them today, most likely first:

1. **4.2.3: needs another app.** "…work on its own without requiring
   installation of another app to function." In 1.0 the app reaches a
   computer only through Tailscale's https name, so the iPhone needs Tailscale
   installed, **even on the same Wi-Fi** (see docs/ios-privacy.md, "Where the
   code and a promise differ", item 1). The reviewer sees a full demo without
   it, and the computer program itself is not an iOS app, but a reviewer who
   reads the description may cite this. The prepared answer: the app's own
   functions (the demo, pairing, the lock, the Can't reach screen) work
   without it; Tailscale is the person's network, as a VPN is. The real fix is
   OD-71's "no Tailscale" path (pinned TLS, T-150 spike 3).
2. **4.2: "a repackaged website".** "Your app should include features,
   content, and UI that elevate it beyond a repackaged website." The main
   screen is a web view of the computer's page. The answer is in the notes:
   the native list, the demo, notifications answered from the Lock Screen.
   The study budgets one rejection round on this (research/round-5-iphone.md).
3. **2.1(a): demo mode needs Apple's approval.** "…you may include a built-in
   demo mode in lieu of a demo account with prior approval by Apple. Ensure the
   demo mode exhibits your app's full features and functionality." The demo
   shows the home, cards, answers, a session and Dispatch, but not
   notifications, the lock, widgets or the real terminal. The notes ask the
   reviewer to use it and offer (blank) a screen recording with a real
   computer; recording one is recommended.
4. **4.2.7: remote desktop clients**, if a reviewer files the app there: "(a)
   … both the host device and client must be connected on a local and
   LAN-based network." Tailscale is not a LAN. The notes say the app does not
   mirror the computer's screen; the terminal it shows is the computer's page,
   not a screen stream.
5. **2.5.2: code that changes the app.** "…may not download, install, or
   execute code which introduces or changes features or functionality of the
   app." By design (SPEC §11.1) "a page fix reaches the app with the next
   server update". The page is content from the person's own computer in
   WebKit, as in a browser; the notes say so. A strict reviewer could still
   cite it.
6. **5.1.1(i): privacy policy.** "All apps must include a link to their
   privacy policy in the App Store Connect metadata field and within the app."
   Settings › About now carries it (added here), but the address is a blank:
   **submitting with `MF_PRIVACY_POLICY_URL` empty is a certain refusal**.
7. **2.3.7: the name.** "MindFlock" is taken (above).
8. **2.1: back end live.** "Enable backend services so that they're live and
   accessible during review." The push relay is not deployed
   (relay/OPERATIONS.md). Review does not reach it (no computer), but a
   TestFlight external build without it gets no notifications.

Checked and not expected to be a problem: 4.5.4 (notifications are optional:
the app works without them, and asks only from the notifications screen after
a pairing), 5.1.2(i) (no permission is forced: the camera has *Paste a link
instead*; notifications have *Not now*), 2.5.19 hidden features (the
simulator launch arguments compile only under `DEBUG && targetEnvironment(simulator)`),
2.3.3 (the screenshots show the app in use, marked as the demo).

## Screenshots

`scripts/app_store_shots.sh` makes them again from nothing: a new simulator
per size (it never touches one you use), the status bar at 9:41 with full
bars and battery, a fresh install, and the same UI test, which writes one PNG
per step with no alpha channel. Nothing personal is in them: every name is the
demo's (Demo computer, docs-refresh, billing-export, search-index, …).

| Set | Pixels | Apple's slot |
|---|---|---|
| `6.9-inch_01-home` … `05-dispatch` | 1320 × 2868 | iPhone Dynamic Island (large display) |
| `6.3-inch_01-home` … `05-dispatch` | 1206 × 2622 | iPhone Dynamic Island (medium display), the required set |

The five: the demo's home (3 need you), a card (git push) with No and Yes, a
No with its note, a session page, the Dispatch bar. Every shot carries the
demo's band ("DEMO · Demo flock · nothing here is real"). They show the
native demo, not the computer's page; screenshots of the real page would need
a scratch MindFlock paired with the simulator (`scripts/preview.py`), which
was not done.

`--dark` makes a dark set; `--review-out DIR` keeps the first screen and
About as well (for checking, not for the store). Run it with nothing else
heavy running: it boots one simulator at a time.

## The blanks

Each is marked `[OWNER: …]` in its file. Nothing was invented for them.

| File | What goes there |
|---|---|
| `fastlane/metadata/en-US/name.txt` | the store name (decision 75, candidates above) |
| `fastlane/metadata/en-US/support_url.txt` | a support page, https, with a way to contact you |
| `fastlane/metadata/en-US/marketing_url.txt` | optional: a marketing page, or empty the file |
| `fastlane/metadata/en-US/privacy_url.txt` | the privacy policy's address |
| `fastlane/metadata/copyright.txt` | year and seller name as your developer account shows it |
| `fastlane/metadata/review_information/first_name.txt` | App Review contact |
| `fastlane/metadata/review_information/last_name.txt` | App Review contact |
| `fastlane/metadata/review_information/phone_number.txt` | App Review contact, international form (+1 …) |
| `fastlane/metadata/review_information/email_address.txt` | App Review contact |
| `fastlane/metadata/review_information/notes.txt` | optional: a link to a screen recording with a real computer (last line) |
| `Config/MindFlock.xcconfig` `MF_PRIVACY_POLICY_URL` | the same privacy address (Settings › About links to it) |
| `Config/MindFlock.xcconfig` `DEVELOPMENT_TEAM` | your Team ID (keep it out of git: README › Signing) |
| `Config/MindFlock.xcconfig` `MF_BUNDLE_ID` | the registered bundle id (`ai.mindflock.app` is a placeholder) |
| `Config/MindFlock.xcconfig` `MF_PUSH_RELAY_URL` | the deployed relay's address (`push.mindflock.ai` is a placeholder) |
| `docs/ios-privacy.md` | the policy's date, the responsible name, a privacy contact, the relay's host and its logging |

`demo_user.txt` and `demo_password.txt` are empty on purpose: there is no
sign-in.

## Not checked here

- Anything on a real iPhone, a real Apple account, or with Apple's servers.
- That Xcode's App Store export turns `aps-environment` from `development`
  into `production` by itself (the xcconfig says it does; the README's table
  says to set `MF_APS_ENVIRONMENT = production` for TestFlight and the App
  Store; do one or check the exported entitlements).
- The year-end self-classification question (export compliance, above).
- How App Store Connect's privacy questionnaire words its pages today (only
  Apple's definitions page was read).
- Localisations other than English.
