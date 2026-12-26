# MindFlock for iPhone

The native shell around the phone page (`/m`). What it does for people:
[docs/iphone.md](../docs/iphone.md). The page-side contract:
[docs/ios-bridge.md](../docs/ios-bridge.md).

SwiftUI, iOS 17 and later, iPhone only, Swift 5 language mode. No packages:
everything is Apple's frameworks (SwiftUI, WebKit, AVFoundation, CryptoKit,
Security, Network).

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

Simulator builds sign ad hoc and need no team. Keep your team out of git:
put it in an untracked `Config/Local.xcconfig` and add
`#include? "Local.xcconfig"` at the end of `MindFlock.xcconfig` locally, or
pass `DEVELOPMENT_TEAM=...` to `xcodebuild`.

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
| `MindFlock/Widgets/`, `Share/`, `Intents/` | T-158 | widgets, share sheet, App Intents |
| `MindFlock/Resources/` | — | the asset catalog |
| `Config/` | — | the xcconfig and Info.plist (outside the synced folder on purpose) |

An app extension (the notification service, widgets, share) is its own
target. Give it its own folder **outside** `MindFlock/` (for example
`NotificationService/`) and its own synchronised group, or add a membership
exception so the app target doesn't compile its files. Code shared with an
extension (the Keychain store, `Computer`) moves the Keychain items into a
shared access group; T-157 does that and migrates the items written here.

## Keys and secrets

- Each computer's sign-in and notification keys are Keychain items
  (`kSecClassGenericPassword`, `AfterFirstUnlockThisDeviceOnly`, never
  synchronised). The record beside them holds nothing secret.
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
