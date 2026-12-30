# MindFlock for iPhone

The native shell around the phone page (`/m`). What it does for people:
[docs/iphone.md](../docs/iphone.md). The page-side contract:
[docs/ios-bridge.md](../docs/ios-bridge.md).

SwiftUI, iOS 17 and later, iPhone only, Swift 5 language mode. No packages:
everything is Apple's frameworks (SwiftUI, WebKit, AVFoundation, CryptoKit,
Security, Network, WidgetKit, ActivityKit, AppIntents, Speech).

## Build and test

Xcode 26 or later. From this folder:

```bash
# Build for a simulator
xcodebuild build -project MindFlock.xcodeproj -scheme MindFlock \
  -destination 'platform=iOS Simulator,name=iPhone 17 Pro' \
  -derivedDataPath /tmp/mf-ios-dd

# The unit tests (they also run a real web view against two local servers)
xcodebuild test -project MindFlock.xcodeproj -scheme MindFlock \
  -destination 'platform=iOS Simulator,name=iPhone 17 Pro' \
  -derivedDataPath /tmp/mf-ios-dd
```

The project files' consistency is checked without Xcode by
`tests/unit/test_ios_project.py` (part of the Python suite).

To try it against a computer, run MindFlock with phone pairing on, open
**Settings › Your phone** and paste the link into the app (the simulator has
no camera). In the simulator only, a computer on `127.0.0.1` is allowed over
plain http; a real iPhone needs the computer's https address.

A debug build in the simulator also takes launch arguments that stand in
for a person's hands (they do nothing in a release build or on an iPhone):

```bash
xcrun simctl launch <device> ai.mindflock.app -MFSimulatedScan '<pairing link>'  # one scan, fresh install
xcrun simctl launch <device> ai.mindflock.app -MFSimulatedAdd '<pairing link>'   # one more computer
xcrun simctl launch <device> ai.mindflock.app -MFOpenComputers YES               # open Computers
xcrun simctl launch <device> ai.mindflock.app -MFOpenDemo YES                    # the demo (no computer); "stack" opens its cards
xcrun simctl launch <device> ai.mindflock.app -MFHoldText 'words'                # hold these on the Can't reach screen
xcrun simctl launch <device> ai.mindflock.app -MFHoldText 'words' -MFOpenLastSeen YES  # then open the last-seen view
xcrun simctl launch <device> ai.mindflock.app -MFShowNotificationsScreen YES     # the notifications screen, for the current computer
```

### Against a live computer

`scripts/sim_server.py` starts a scratch MindFlock (the preview sandbox: its
own home, tmux socket and port, stub agents) seeded with `phone-v1` (v1-fleet
and a plan: every kind of card the app answers), turns phone pairing on
behind a stub tailnet name and prints a pairing code as JSON. It never
touches `~/.mindflock`, port 8765 or the real tmux server, and removes its
folder on SIGTERM. `scripts/live_ui.sh` then runs
`MindFlockUITests/LiveServerUITests` on one simulator from a fresh install:
pair by the simulated scan; Home's field above the keyboard and what was
said reaching `/api/home`; Sessions from two computers; a session's box
above the keyboard and typing to it; the back swipe; each card kind
(permission, choice, plan, finished work, failed check, a stop) opened by its
notification link and answered in the app, until `/api/decisions` no longer
lists it; back from the background with no "Can't reach"; then the summary
the widgets draw, read from the app group. On a shared Mac:

```bash
uv run --group dev --group web python ios/scripts/sim_server.py --out /tmp/mf-sim.json &
mindflock slot --pool heavy -- ios/scripts/live_ui.sh /tmp/mf-sim.json
kill -TERM %1
```

`sim_server.py` also opens a control port (`control` in its JSON):
`GET <control>/stall?seconds=N` stops its own server process for N seconds
(SIGSTOP, then SIGCONT). The live test uses it twice: a 15 s stall with a
card open and words typed (the page must come back with both, not
reloaded), and one during which a notification's address arrives (applied
in place once the page is back).

The live test launches the app with `-MFPressTrace YES` (debug builds in
the simulator only, `App/PressTrace.swift`): every press on the page logs
`press trace: {…}` to the app log, with pointer down, pointer up, the click
(or `no-click`), the "N need you" count, the top card, whether the button
was replaced, what the page rebuilt in between, and each POST the page sent
with its status. The web shell also logs each step of a page load
(`navigation: …`).

`MF_LIVE_ROUNDS=<n>` adds n more rounds of the cards the stub agents ask
again (permission, choice, plan); each answer fails if the app's own
loading screen (`mf.waiting`) shows while the computer takes it. The app's
log for the run is kept beside the result (`<result>.app.log`): each page
load names its caller (`page: loading … from <file>:<line>`), and a
takeover says `computer stopped answering`.

Without the `MF_LIVE_*` variables the test skips, so a plain
`xcodebuild test` is unchanged. `tests/unit/test_ios_calls.py` lists every
call the app makes and fails when the server stops routing one, when the
phone gate stops letting an answer-only phone make it, or when the app
makes a call the list doesn't name.

The simulator reports a passcode, so the Face ID lock asks for it and nothing
can type it. Turn the lock off for a flow with
`xcrun simctl spawn <device> defaults write ai.mindflock.app MindFlock.lock.timing never`,
or enrol Face ID (Features › Face ID) and answer with Matching Face.
`simctl uninstall` keeps the Keychain: `xcrun simctl keychain <device> reset`
for a real first launch.

## Signing

Everything an Apple account touches is in one file,
[`Config/MindFlock.xcconfig`](Config/MindFlock.xcconfig):

| Setting | Committed value | Set it to |
|---|---|---|
| `DEVELOPMENT_TEAM` | empty | your team id |
| `MF_BUNDLE_ID` | `ai.mindflock.app` (placeholder) | the registered bundle id |
| `MF_DISPLAY_NAME` | `MindFlock` | the name under the icon |
| `MF_PUSH_RELAY_URL` | `https://push.mindflock.ai` | the push relay (T-157) |
| `MF_APS_ENVIRONMENT` | `development` | `production` for TestFlight and the App Store |

Simulator builds sign ad hoc and need no team. Keep your team out of git:
put it in an untracked `Config/Local.xcconfig` and add
`#include? "Local.xcconfig"` at the end of `MindFlock.xcconfig` locally, or
pass `DEVELOPMENT_TEAM=...` to `xcodebuild`.

Notifications (T-157) need, on the registered App ID: the Push
Notifications capability, the app group `group.<MF_BUNDLE_ID>` on both the
app and `<MF_BUNDLE_ID>.NotificationService`, and the same id as a Keychain
sharing group. The entitlements are `Config/MindFlock.entitlements` and
`Config/NotificationService.entitlements`; the app group id doubles as the
Keychain access group, so no team prefix is written anywhere.

T-158 adds two more extensions, each needing the same app group and Keychain
sharing group on its own App ID: `<MF_BUNDLE_ID>.Widgets` (widgets and the
Live Activity; `Config/Widgets.entitlements`) and `<MF_BUNDLE_ID>.Share` (the
share sheet; `Config/Share.entitlements`). Live Activities need nothing on
the App ID; `NSSupportsLiveActivities` is in `Config/Info.plist`.

## Layout

The project uses Xcode's synchronised folders: **every Swift file under
`MindFlock/` is in the app target, and every file under `MindFlockTests/` is
in the tests**, with no project-file edit. A ticket adds its folder and its
files appear.

| Folder | Ticket | What |
|---|---|---|
| `MindFlock/App/` | T-155 | the app, the web view and its origin policy, the bridge, brand |
| `MindFlock/Pairing/` | T-155 | pairing codes, the pairing call, push keys, the Keychain, Computers |
| `MindFlock/Connection/` | T-156 | the liveness watch, why a computer doesn't answer (`Reachability.swift`), the Can't reach screen, the last-seen view, held Dispatch text |
| `MindFlock/Lock/` | T-156 | the Face ID lock and the cover over the app switcher |
| `MindFlock/FirstLaunch/` | T-156 | the notifications screen after the first pairing |
| `MindFlock/Demo/` | T-156 | the demo flock: in memory, no network |
| `MindFlock/Notifications/` | T-157 | push registration, the notification service and its actions |
| `MindFlock/Widgets/` | T-158 | the app's side of the widgets and the Live Activity: the summary, following a session, the Lock Screen setting |
| `MindFlock/Share/` | T-158 | text a link left for the Dispatch box (`shareIn`) |
| `MindFlock/Intents/` | T-158 | Siri and Shortcuts: Tell my agents, What needs me?, Open session |
| `MindFlock/Speech/` | T-158 | on-device dictation for the Dispatch mic |
| `MindFlock/Resources/` | — | the asset catalog |
| `Shared/` | T-157, T-158 | compiled into the app and every extension: the Keychain store, push keys, sealed notes, the card's notification and its buttons, the computers and the pairing call, the summary, the Lock Screen setting, sending to Dispatch |
| `NotificationService/` | T-157 | the notification service extension: opens a sealed note, else shows "An agent needs you" |
| `Glance/` | T-158 | compiled into the app and the widget extension: the Live Activity's type and drawing rules, the widget views |
| `WidgetExtension/` | T-158 | the widget extension: Home and Lock Screen widgets, the Live Activity and Dynamic Island |
| `ShareExtension/` | T-158 | the share extension: the sheet that sends to Dispatch |
| `ExtensionAssets/` | T-158 | the extensions' copy of the app's colour sets (kept equal by `test_ios_project.py`) |
| `Config/` | — | the xcconfig, the Info.plists and the entitlements (outside the synced folders on purpose) |
| `MindFlockUITests/` | T-159 | the reviewer's path: a fresh install, About, the demo all the way through; writes the App Store screenshots when asked |
| `Shared/PrivacyInfo.xcprivacy` | T-159 | the privacy manifest; in `Shared/`, so the app and every extension carry it (docs/ios-privacy.md) |
| `fastlane/` | T-159 | the App Store listing as plain text files and the screenshots (APP-STORE.md); not compiled, and nothing in it needs fastlane |
| `scripts/app_store_shots.sh` | T-159 | makes the screenshots again, size by size, each on a simulator of its own |

An app extension (the notification service, widgets, share) is its own
target with its own folder **outside** `MindFlock/` and its own synchronised
group, as `NotificationService/`, `WidgetExtension/` and `ShareExtension/`
are. Code an extension needs goes in
`Shared/`, which both targets compile. Keychain items live in the shared
access group. Builds before T-157 wrote them to the app's own group; those
builds never shipped, and the first launch after installing counts as a
fresh install (CONTRACT.md §2.9), so their items are not carried over: such
a phone pairs again.

A simulator takes a push file: `xcrun simctl push <device> ai.mindflock.app
note.apns`. On the simulator used for T-157 (iOS 26.5) the notification
arrived but the service extension was never started, so a sealed note
showed the relay's plain words; the extension is checked by the unit tests
and needs a real iPhone to see.

The widget views are drawn to PNGs, light and dark, at the default and the
largest text size, by `GlanceShotTests` when a folder is given:
`TEST_RUNNER_MF_SHOTS=/tmp/mf-shots xcodebuild test ...
-only-testing:MindFlockTests/GlanceShotTests`.

## The App Store

[APP-STORE.md](APP-STORE.md): the listing, the name decision, export
compliance, the review notes, the likely refusals and every blank the owner
fills. What only the owner's Apple account can do, in order:
[docs/iphone.md › For the owner](../docs/iphone.md#for-the-owner-what-only-your-apple-account-can-do).
The privacy policy and the App Privacy answers:
[docs/ios-privacy.md](../docs/ios-privacy.md).

```bash
ios/scripts/app_store_shots.sh            # the screenshots, light, both sizes
ios/scripts/app_store_shots.sh --dark --size 6.3-inch --out /tmp/dark --review-out /tmp/review
```

## Keys and secrets

- Each computer's sign-in and notification keys are Keychain items
  (`kSecClassGenericPassword`, `AfterFirstUnlockThisDeviceOnly`, never
  synchronised). The record beside them holds nothing secret.
- The widgets' summary, the Lock Screen setting, the computer shown and
  the Live Activities' newest states are small files in the app group
  (`LockedFile`): counts, names and headlines only, as far as the Lock
  Screen setting shows them; no sign-in or key.
- The last-seen summary and held Dispatch text are files in Application
  Support (`ProtectedFile`): written whole, protected until the first unlock,
  excluded from backup, deleted with the computer. No terminal, prompt or
  answer text is kept.
- `Log` (`App/Brand.swift`) is the only logger. Never log a sign-in, a
  ticket, a pairing link, a cookie or a key; `test_ios_project.py` fails on a
  log line that names one.

## Brand

Colours are the 1.0 tokens from `frontend/src/styles/tokens.css`, light and
dark, in `Resources/Assets.xcassets` (`test_ios_project.py` checks they
match). `Logo` is `backend/web/static/logo.png`. The app icon (light, dark
and tinted, 1024 px) is drawn from the logo by:

```bash
swift ios/scripts/make_icons.swift    # from the repository root
```
