# The iPhone app: privacy policy and App Privacy answers

This page holds three things for the App Store (T-159): the **privacy
policy** to publish at the address App Store Connect asks for, the **App
Privacy answers** (the "nutrition label") with the reason for each, and the
**check of every line against the code**, including where the code and a
promise differ. The app's privacy manifest is
[`ios/Shared/PrivacyInfo.xcprivacy`](../ios/Shared/PrivacyInfo.xcprivacy);
the relay's own account is
[`relay/WHAT-THE-RELAY-SEES.md`](../relay/WHAT-THE-RELAY-SEES.md).

Checked against the code on 2026-12-26 (branch `v1`), and against Apple's
[App privacy details](https://developer.apple.com/app-store/app-privacy-details/)
and [privacy manifest](https://developer.apple.com/documentation/bundleresources/privacy-manifest-files)
pages read the same day.

Blanks the owner fills are marked **[OWNER: …]**; the full list is in
[`ios/APP-STORE.md`](../ios/APP-STORE.md#the-blanks).

---

## The privacy policy

*Text to publish as it is, once the blanks are filled. Its address goes in
App Store Connect (Privacy Policy URL) and in `MF_PRIVACY_POLICY_URL`
(`ios/Config/MindFlock.xcconfig`), which Settings › About in the app links to.*

### MindFlock for iPhone: privacy policy

Last changed: **[OWNER: date of publication]**.
Who is responsible: **[OWNER: the seller name your Apple Developer account
shows]**. Contact: **[OWNER: an email address for privacy questions]**.

MindFlock for iPhone is the phone side of MindFlock, which runs on your own
computer. There is no MindFlock account and no MindFlock cloud that holds your
work. The app does not show ads, does not track you, and has no analytics or
crash-reporting code of its own.

**What goes to your own computer.** When you pair, the app sends your computer
the one-time code you scanned, the name iOS gives apps for your phone (iOS
gives "iPhone", not the name you chose), a random number made for this
installation of the app, and, if you scanned the code in the app, a public key
for notifications. After that it sends your answers, the text you give
Dispatch, what you share to MindFlock, and which session you follow on the
Lock Screen. All of this goes to your computer, which you run; we, the makers,
never receive it. How your computer keeps it is described in MindFlock's
documentation on your computer.

**What goes to us: the push relay.** Apple delivers notifications to an iPhone
app only from a server that holds the app maker's key, so we run one small
server, the push relay, between your computer and Apple. It is used only if
you turn on notifications. What it sees and keeps:

> Apple delivers notifications to an iPhone app only from a server that holds the app maker's key, and your computer cannot hold it. So MindFlock runs one small push relay between your computer and Apple. When you pair your phone, your computer and your phone make a key that only the two of them have. Your computer locks each notification with that key; the relay hands the locked note to Apple, and only your phone and your computer can open it. The relay never sees a session name, a headline, code, or anything else you or your agents wrote. It keeps your phone's push addresses from Apple (with a random label for each Live Activity), whether the app is a test build, a check value that lets it recognise calls from your computer (your key cannot be worked out from it), and when these were registered and last used. For each notification it sees the kind of card (such as "asks you" or "ready to review"), the time, and the locked note's size, rounded up to one of four sizes; for a Live Activity, whether it starts, updates or ends, and the size of each locked part, rounded up to one of three sizes. Its log has one line for each call: which call it was, the kind of card, the result, how long it took and the time, with no internet address, push address, label or check value, so no line points to your phone; the relay deletes its log files after 14 days. Like any server, it sees the internet address your computer and phone call from: it uses it only to limit how often one address can call and how many of its calls run at once, and to notice a proxy that is set up wrong; it never writes it down, and forgets it about an hour after its last call, or about a day after a phone last registered from it. Apple sees what the relay sends it. Your answers go straight from your phone to your computer, never through the relay. A push address is deleted when Apple says it no longer works, and at the latest after 30 days without use. The relay's code is published, so you can read it or run your own.

The relay runs at **[OWNER: the hosting company and the country it runs
in]**. **[OWNER: either "The host keeps no request logs with internet
addresses", or what it keeps and for how long; relay/OPERATIONS.md §3.]**

**What stays on your iPhone.** Each computer's sign-in and notification keys
are kept in the iPhone's Keychain, on this iPhone only (not in backups, not
moved to a new phone). The app also keeps, on this iPhone: which computer is
showing, the Face ID setting, when each computer last answered, a short
summary of your flock for the widgets and for the "Can't reach" screen (counts,
session names and task lines, never terminal text, prompts or answers), text
you typed for Dispatch while your computer did not answer, and for one day a
note of each answer sent so a second tap does not send it twice. The page your
computer serves may keep its own settings in the app's web storage, as a
browser would. Signing the iPhone out of a computer deletes that computer's
keys, summary and held text from the iPhone.

**Apple.** Face ID is checked by iOS; the app is told only yes or no.
Dictation uses the iPhone's own speech recognition on the device. Apple
carries every notification and sees what the relay sends it (above). If you
choose to share analytics with app developers in iOS Settings, Apple may give
us crash reports and usage figures; that is Apple's feature, under Apple's
policy.

**Tailscale.** Your iPhone reaches your computer through Tailscale, which you
install and sign in to yourself; it is a separate app with its own policy.

**Deleting your data.** In the app, Computers › swipe a computer › Sign out:
your computer forgets this iPhone, the iPhone deletes that computer's keys,
and the app asks the relay to delete this pairing's push addresses. On your
computer, Settings › Your phone signs an iPhone out from that side. If you
delete the app without signing out, your computer keeps the iPhone in its list
until you sign it out there; the relay deletes the push addresses when Apple
says they no longer work, and at the latest after 30 days without use.

**Children.** The app is a tool for software developers and is not directed
at children.

**Changes.** We will change this page when the app or the relay changes what
it sends or keeps, and put the date at the top.

---

## App Privacy answers

What to answer in App Store Connect › App Privacy. Apple's rule: data is
**collected** when it is sent off the iPhone and the app maker (or a partner)
can reach it for longer than it takes to answer the request. What the app
sends to the person's own computer is not collected: the maker cannot read it.
What the app keeps on the iPhone is not collected.

| Question | Answer | Why |
|---|---|---|
| Do you or your third-party partners collect data from this app? | **Yes** | The push relay keeps push addresses (only when notifications are on) |
| Identifiers › **Device ID** | **Collected** · not linked to the user · not used for tracking · purpose **App Functionality** | Apple's push addresses for this app on this iPhone (`device_token`, `la_start_token`, Live Activity tokens), kept up to 30 days after last use (`relay/mindflock_relay/store.py`, `config.registration_ttl`). Apple's Device ID is "other device-level ID"; a push address is the closest type. No account, name or email exists to link it to |
| Diagnostics › **Other Diagnostic Data** | **Collected** · not linked · not tracking · **App Functionality** | The relay's log, one line per call (`event=<call> kind=<kind> status=<code> apple=<…> ms=<n>` and the time), 14 days (`relay/mindflock_relay/logfiles.py`). It holds no address or token, so it points to no phone. **Owner's choice:** it is declared to be safe; it can be left out if you judge a line that names no device is not data "from this app" about a user |
| Location (Coarse) | **Not collected** | The relay never infers a location. The internet address is held only as a keyed hash in memory, for rate limits, an hour (a day for the new-registration limit), and never written down (`ratelimit.py`). **Judgment call, said plainly:** Apple says an address "sent on a server call and not retained" needs no answer; this one is retained in memory, scrambled, for up to a day. The policy says so in words. If you want the label to show it, the type is Identifiers › Device ID (already declared), purpose App Functionality (rate limits are fraud prevention) |
| Contact info, Health, Financial, User content, Browsing, Search, Purchases, Usage data, Contacts, Sensitive info | **Not collected** | Sessions, code, prompts, answers, Dispatch text and shared items go only to the person's own computer. Face ID results stay in iOS. Speech is recognised on the device (`SpeechListener.swift`: `requiresOnDeviceRecognition = true`) |
| Tracking | **No** | No advertising, no data broker, no third-party SDK (the app links only Apple's frameworks) |

The manifest says the same:
`NSPrivacyCollectedDataTypeDeviceID` and
`NSPrivacyCollectedDataTypeOtherDiagnosticData`, each not linked, not
tracking, `NSPrivacyCollectedDataTypePurposeAppFunctionality`;
`NSPrivacyTracking` false. If you drop Other Diagnostic Data from the label,
drop it from the manifest too (`tests/unit/test_ios_app_store.py` keeps the
two in step with this table).

### Required-reason APIs

Only `UserDefaults`, the app's own (`.standard`), reason **CA92.1** ("only
accessible to the app itself"): which computer is showing
(`Shared/ComputerStore.swift`), the Face ID timing
(`MindFlock/Lock/LockController.swift`), when each computer last answered
(`MindFlock/Connection/LastSeen.swift`), and, in debug simulator builds only,
the launch arguments (`AppModel.swift`, `DemoView.swift`). The extensions
compile `ComputerStore` too, each with its own defaults: the same reason.
No file-timestamp, boot-time, disk-space or active-keyboard API is used
anywhere under `ios/` (searched for every API Apple lists;
`test_ios_app_store.py` repeats the search). The app group files are plain
files read and written whole (`LockedFile`), not `UserDefaults(suiteName:)`,
so 1C8F.1 is not needed.

The manifest is in `ios/Shared/`, which every target builds from, so the app
and each extension carry their own copy (Apple: each bundle with an executable
that uses a required-reason API needs one).

---

## Each line against the code

| Promise | Where it holds | Holds? |
|---|---|---|
| The relay sees no session name, headline or code | the note is sealed with AES-256-GCM on the computer and opened on the phone (`Shared/SealedNote.swift`); `tests/unit/relay/test_disclosure.py::test_planted_card_text_appears_nowhere` | yes |
| The phone sends the relay only the push address, the start address, the environment and Live Activity tokens | `PhoneRelay.swift`: `v1/register` body `{env, device_token, la_start_token?}`, `v1/activity/token` `{activity_id, token}`, `v1/unregister` `{}`; bearer = the pairing's sender token, never the computer's sign-in | yes |
| Answers go straight to the computer | `AnswerSender.swift`: `POST /api/mobile/cards/answer` to the computer's own signed https address; the relay has no answer route (`test_the_relay_has_no_route_for_answers`) | yes |
| Push addresses deleted after 30 days unused | `config.registration_ttl = 30 * 86400`, `store.purge` | yes, once the relay runs |
| Logs deleted after 14 days | `config.log_days = 14`, `logfiles.prune` | yes for the relay's own files; the **host's** logs are the operator's to turn off (OPERATIONS.md §3) |
| The internet address is never written down | uvicorn access log off (`__main__.py`, `access_log=False`), keyed hash in memory (`ratelimit.py`) | yes in the relay's code; the host in front of it is a blank above |
| The sign-in stays on this iPhone | Keychain, `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`, never synchronised (`Shared/Keychain.swift`) | yes |
| The sign-in goes only to the computer's https address, after it proves who it is | `Computer.usable` keeps https origins only; `PairClient.hello` checks the Ed25519 signature over host, nonce and addresses | yes |
| The web view's sign-in cookie is not written to disk | a session cookie (no expiry) set in `WebShell.swift`; the web view uses the default (persistent) data store, so other web storage the page writes **is** kept on the iPhone | yes for the cookie; the policy says the page may keep its own settings |
| Last-seen summary and held text: not backed up, deleted at sign-out | `ProtectedFile` (`isExcludedFromBackup`, `completeUntilFirstUserAuthentication`), deleted with the computer | yes |
| Nothing logs a secret | `Log` is `os.Logger`, on the device; names marked `.private`; `tests/unit/test_ios_project.py::test_nothing_logs_a_secret` | yes |
| Dictation stays on the iPhone | `SpeechListener.swift`: `requiresOnDeviceRecognition = true`; without on-device support the native mic is not used and the page's own input applies | yes for the native mic; what the page's own fallback does is the page's (web speech in WebKit is Apple's) |
| The phone's name sent at pairing | `UIDevice.current.name`; without Apple's user-assigned-device-name entitlement iOS returns the model ("iPhone") | yes: the computer sees "iPhone" |

### Where the code and a promise differ

Said here rather than smoothed over:

1. **"On the same Wi-Fi it works as is" is not true of the app.** The spec
   (§11.1) and the desktop's *Your phone* copy say only "away from home" needs
   Tailscale. The app sends its sign-in only to a computer's **https**
   address, and the only https address a computer offers is its
   `tailscale serve` name (`docs/web-api.md`, `GET /api/mobile/hello`: "a
   shared link's service never counts"; `Shared/Computer.swift`,
   `usable(https:…)`). A plain-http LAN address connects but the app will not
   open it ("isn't reachable over https yet"). So in 1.0 the iPhone app needs
   Tailscale on the computer **and** on the iPhone, at home too. The listing
   and `docs/iphone.md` say so; the spec and the desktop copy are outside this
   ticket and still say otherwise.
2. **The relay is not running.** No host, Apple key or registration exists
   (`relay/OPERATIONS.md`). Every relay sentence above describes the code. The
   app's relay address (`MF_PUSH_RELAY_URL = https://push.mindflock.ai`) is a
   placeholder until the owner deploys it; until then a TestFlight build pairs
   and works but gets no notifications.
3. **The off switch sentence is still held back.** `disclosure.py` keeps
   "You can turn the relay off on your computer…" out of the paragraph until
   T-153 and T-157 both ship. The phone already obeys the computer's switch
   (`PhoneRelay.heardSwitch`, which unregisters); whoever confirms the
   computer's switch adds the sentence with its test, and then to this policy.
4. **Settings › About did not exist.** SPEC §11.1 puts the relay paragraph in
   the phone's Settings › About, and Guideline 5.1.1(i) wants the policy
   inside the app. T-159 added `AboutView` (Computers › About, and *About
   MindFlock* on the first screen), whose copy of the paragraph
   `test_ios_app_store.py` holds equal to `disclosure.py`. The policy row says
   "Not set in this build" until `MF_PRIVACY_POLICY_URL` is filled.
5. **Deleting the app does not sign the iPhone out of the computer.** The app
   cannot run at deletion. The next install wipes the old Keychain items
   (`firstLaunchCheck`, CONTRACT.md §2.9), but the computer keeps the old
   entry until someone signs it out there. The policy says so.
