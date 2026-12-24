# iPhone spikes (T-150): the page in a web view, a locked-phone answer, pinned TLS

2026-12-23 · SPEC §11.1 · OD-68, OD-69, OD-70, OD-71, OD-75 · study: `research/round-5-iphone.md`

**Question:** does the iPhone plan (a small Swift app around the same `/m` page, answers from the
Lock Screen, pinned TLS for the no-Tailscale path later) hold before anyone builds it?

**Answer in one line:** yes for the web view and for Lock Screen answers; **no for pinning the current
peer certificate**: Apple's TLS client does not offer Ed25519, so phones need a second, P-256 key, and with
one the pinned path works. And **the name "MindFlock" is already taken on the App Store** (an unrelated
screen-time app, since November 2026), which stops OD-75 as written.

**What this is measured on:** the iOS Simulator (Xcode 26.6, iOS 26.5, an iPhone 17 Pro simulator made for
this spike), against a sealed scratch MindFlock (`scripts/preview.py`, scenario `decisions`) on this Mac,
reached over this Mac's real tailnet name and address. **Not on a real iPhone.** The ticket's acceptance asks
for a real phone; that needs the owner's Apple Developer account and a real iPhone, which the worker may not use.
Every result below says what the simulator cannot prove, and the exact steps for the real-phone run are in
"For the owner" at the end. The simulator runs the iPhone's own WebKit, Network.framework and notification
system, so a yes here is strong but not final; the gaps are the radio (Wi-Fi/cellular), Tailscale's VPN on the
phone, a passcode (Data Protection), real APNs delivery, and a person's thumb.

The throwaway project, raw JSON lines and screenshots: `~/mindflock-spikes/t150/` (outside the repo; its
`README.md` maps it). The front in `server/proxy.py` plays the gate: the scratch server runs with its gate off,
so the front refuses any request without the `mf_auth` cookie or a `Bearer` header and logs which one came.

| Spike | Plan holds? | Measured (simulator) |
|---|---|---|
| 1. `/m` in a WKWebView over the tailnet | **Yes**, over `https://…ts.net` with no transport exception | page, native cookie on every request, terminal WebSocket, safe areas, keyboard |
| 2. Answer a notification while locked, app not running | **Yes** (pending a real phone) | 14 of 14 locked answers reached the computer, median 0.74 s from tap |
| 3. TLS 1.3 pinned on the peer identity | **No** with today's Ed25519 cert; **yes** with a P-256 key | Apple's ClientHello has no `ed25519`; P-256 pinned TLS 1.3 serves the page and terminal through a loopback proxy |

---

## Spike 1: `/m` in a WKWebView over the tailnet

**Yes.** Over HTTPS (the `ts.net` name with its normal certificate, as `tailscale serve` provides it) the
page needs **no transport exception at all**: page, sign-in cookie, terminal WebSocket, safe areas and keyboard
all work. Plain `http://` works only by a name without dots or by loopback; to a `100.x` address or a full
`ts.net` name it needs an exception.

**Setup.** `app/Sources/WebScreen.swift`: a SwiftUI app whose only screen is a `WKWebView`, edge to edge
(`contentInsetAdjustmentBehavior = .never`, the page pads itself with `env(safe-area-inset-*)`; `/m` already
declares `viewport-fit=cover`). Before the first load the app clears the web view's data, reads the credential
from the Keychain and sets it as an `HttpOnly` `mf_auth` cookie for the computer's host through
`WKHTTPCookieStore`. Two seconds after load an in-page probe runs: `fetch('/api/instances')`, then opens
`/api/instances/<first>/terminal` and counts the bytes for 4 s, and records what the page can use.

**Results.**

| Check | Result | Evidence |
|---|---|---|
| Page loads over `https://<mac>.<tailnet>.ts.net:<port>/m`, no ATS keys | yes; load median 238 ms, worst 715 ms (15 loads) | `results/A-plain-https-tsnet.{jsonl,png}` |
| Cookie set natively reaches the server | yes, on every request: 2 346 web-view requests (page, scripts, `fetch`, XHR, WebSocket upgrades), the only 2 without it are from the first run, before the app was signed so the Keychain worked | `logs/*.jsonl`, field `cookie` |
| Cookie is `HttpOnly` (page script cannot read it) | yes, `document.cookie` has no `mf_auth` | probe `cookieInJS: false` |
| Terminal WebSocket | opens and streams; first bytes median 148 ms, worst 208 ms (15 runs, ~5 kB in 4 s) | probe `terminalWS` |
| WebSocket `Origin` | always the page's own origin, equal to `Host`, so today's `auth.origin_ok` passes in tailscale mode | `logs/*.jsonl`, fields `origin`, `host` |
| Safe areas | `env(safe-area-inset-top)` 62 pt, bottom 34 pt; the head clears the Dynamic Island, the Dispatch bar sits above the home bar | probe `safeTop/safeBottom`; `results/A-plain-https-tsnet.png` |
| Keyboard | tapping "Start something new…" brings the keyboard up; the page resizes and the box moves from y 788 to 419 pt, above the keyboard (top 583 pt); typing lands in the box | UI test `testKeyboardAndSafeArea`, `results/keyboard.png` |

**Transport exceptions (App Transport Security), per address the page can be on:**

| Address of `/m` | No keys | `NSAllowsLocalNetworking` | `ts.net` exception (insecure HTTP) | `100.64.0.0/10` exception (insecure HTTP) | `NSAllowsArbitraryLoadsInWebContent` |
|---|---|---|---|---|---|
| `https://<mac>.<tailnet>.ts.net/m` (tailscale serve) | **loads** | loads | loads | not run | loads |
| `http://100.x.y.z:<port>/m` (tailnet address) | blocked (-1022) | blocked | blocked | **loads** | loads |
| `http://<mac>.<tailnet>.ts.net:<port>/m` | blocked | blocked | loads | blocked | loads |
| `http://<mac>:<port>/m` (MagicDNS short name) | loads | loads | loads | not run | loads |
| `http://127.0.0.1:<port>/m` (loopback; spike 3's proxy) | loads | loads | loads | not run | loads |

All cells: `results/M*.jsonl`. "Blocked" is `NSURLErrorDomain -1022` ("…App Transport Security policy
requires the use of a secure connection"). `NSAllowsLocalNetworking` does **not** cover a `100.x` address. That
matches Apple's note that from iOS 17 "ATS no longer allows connections to IP addresses by default"; single
addresses and CIDR ranges go in `NSExceptionDomains` instead, and the `100.64.0.0/10` (tailnet range) exception
opens exactly the tailnet addresses and nothing else (`results/M.cidr-*.jsonl`).

**What the page cannot use inside the shell** (probe, iOS 26.5): `Notification` is undefined, no `PushManager`,
no `navigator.serviceWorker`, no `navigator.vibrate`. `navigator.mediaDevices.getUserMedia` exists only once
the app declares `NSMicrophoneUsageDescription` (`results/mic-probe.jsonl`). `webkitSpeechRecognition` **is**
defined in the web view (the study expected it missing); whether it recognises anything was not tested.
Service workers appear only when the exact host is listed in `WKAppBoundDomains` at build time: with
`ts.net` listed, loading `<mac>.<tailnet>.ts.net` is refused ("navigate away from an app-bound domain",
`results/SW-bound-tsnet.jsonl`); with the exact host listed, `serviceWorker.register('/mobile-sw.js')`
succeeds but `Notification` and `PushManager` are still absent (`results/SW-bound-exact.jsonl`). Since each
person's computer has its own name, the app cannot list it: **service workers are out, notifications must be
native, as the study planned.**

**What this changes in the plan.**

1. Keep "HTTPS for the phone in *Make reachable*" (turn on `tailscale serve`) as a hard requirement of the
   app, not a nice-to-have: it is the only way to ship with **no** ATS exception. The shared link is already
   HTTPS.
2. If a computer cannot serve HTTPS, there are two fallbacks. One is the MagicDNS **short** name over
   `http://`, which ATS allows with no key (simulator); whether the phone resolves the short name depends on
   Tailscale's iOS DNS settings, a real-phone check. The other is an `NSExceptionDomains` entry for
   `100.64.0.0/10` with insecure HTTP allowed, which opens only tailnet addresses. Avoid
   `NSAllowsArbitraryLoadsInWebContent`: it opens every page the web view loads, and Apple lists it among the
   exceptions that need a reason in App Review. Whether App Review asks for a reason for the CIDR entry is not
   settled; WireGuard already encrypts tailnet traffic, which is the reason to give.
3. The bridge must offer what the probe found missing: notifications, haptics; and the app needs
   `NSMicrophoneUsageDescription` for the page's own mic.
4. App Review: the guideline closest to this app is 4.2.7 (remote desktop clients), which pictures the
   computer and the phone on the same local network. The review notes should say plainly that the phone
   reaches the person's own computer over their private Tailscale network, and give the demo flock.
5. Today's host and origin checks (`auth.host_ok`, `auth.origin_ok`) need no change for the shell: the web view
   sends the page's own origin.

**Not proven here (real phone):** the Tailscale VPN on the phone (MagicDNS short names, first request after
waking), a real notch and keyboard, cellular latency.

---

## Spike 2: answer a notification while the phone is locked and the app is not running

**Yes, on the simulator: 14 of 14 locked answers reached the computer, median 0.74 s from the tap.** The
action handler runs in a background launch, reads the credential from the Keychain, POSTs, and replaces the
notification with the outcome. The final yes needs the real-phone run, because the simulator has no passcode
(so the Keychain's locked state never engages), no cellular radio, and no real APNs.

**Setup.** `app/Sources/SpikeApp.swift`: two categories, `card` (actions: **Looks good**, a plain background
action; **Not quite…**, a text-input action with a **Send** button) and `card-auth` (the same, Yes with
`.authenticationRequired`). The handler `userNotificationCenter(_:didReceive:)` reads the credential from the
Keychain (`kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`), POSTs `{action, card, text, timestamps}` with
`Authorization: Bearer` to `https://<mac>.<tailnet>.ts.net:<port>/spike/answer`, waits for the reply, posts the
outcome as a new notification and only then calls the completion handler. The UI test
`testAnswersWhileLocked` drives it like a person: launch the app (it schedules a notification in 6 s), kill it,
press the lock button, wait for the notification on the Lock Screen, swipe it left › **View**, tap **Looks
good** or **Not quite…** › type › **Send**, and log the tap time to the front.

**Results** (`python3 analyze.py logs`, raw in `logs/tailhttps.jsonl`, `logs/loop.jsonl`):

| Run | Delivered | Tap → computer |
|---|---|---|
| Locked, 10 trials, Yes and reply alternating | 10 / 10 | median 740 ms, 704–948 ms |
| Locked, `.authenticationRequired` on Yes, 2 trials | 2 / 2 | 1 192 ms, 854 ms |
| Locked, 2 earlier trials | 2 / 2 | 1 025 ms, 735 ms |
| Unlocked (banner), 2 trials | 2 / 2 | not timed |
| Locked, computer unreachable (closed port), 2 trials | 0 / 2, as it should be | the notification is replaced by "Couldn't reach the computer. Your answer was not sent." (`results/n9-after0.png`) |

- The tap time is taken just before the UI test synthesises the tap, so these delays are upper bounds. Phone
  side: iOS cold-launches the app in the background (78–154 ms from launch to the handler), and the handler's
  POST reaches the computer 86–104 ms after iOS hands it the action (`analyze.py … --device`).
- Every answer arrived with the Keychain readable (`keychain_ok: true`), the reply's text intact, and the
  Bearer credential (no cookie: native callers send the header, as the study planned).
- The reply field works on the Lock Screen: the system keyboard comes up under the notification and **Send**
  is the system's button (`results/n7-reply1.png`).
- A push in APNs form (`xcrun simctl push`, `results/push.json`: title, body, `category: card`, `badge: 4`)
  shows the same way and sets the badge (`results/remote-push-s.png`).
- Registering for remote pushes fails without the `aps-environment` entitlement ("no valid aps-environment
  entitlement string found"), which only a signed build from the owner's account carries.
- How a person reaches the buttons on a locked phone: long-press the notification, or swipe it left › **View**.
  A short tap opens the app instead. Worth one line in the first-launch preview (SPEC §11.1, screen 2).

**What this changes in the plan.**

1. The answer route must accept the phone credential as a `Bearer` header (already in the study's server
   tickets; today phone credentials are cookie-only, `auth.phone_credential_presented`).
2. Store the credential with `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly` (or it is unreadable from a
   locked phone), and finish the network call **before** calling the completion handler, then replace the
   notification with the outcome. That pattern worked every time here.
3. The unreachable case is fast and honest (connection refused → the "not sent" line at once). On a real phone
   the slow case is a timeout (no route, Tailscale reconnecting): keep the request timeout well under the time
   iOS allows the handler (the spike used 20 s; see "verify" item 14).

**Not proven here (real phone):** Data Protection with a passcode (the simulator reported `protected_data:
true` even locked), Face ID on `.authenticationRequired`, Tailscale's tunnel after the phone has slept locked,
cellular, real APNs delivery time. The run is step 6 and 7 of "For the owner".

---

## Spike 3: TLS 1.3 pinned on the peer identity (only for the no-Tailscale path, OD-71)

**No with today's identity certificate; yes with a second, P-256 key.** Apple's TLS client does not offer
the `ed25519` signature algorithm, so it cannot complete a handshake with the peer identity's Ed25519 certificate
(`backend/peer/identity.py`). With a P-256 certificate the handshake is TLS 1.3, the app pins the key itself,
a wrong pin is refused, and a loopback proxy in the app serves the page and its terminal WebSocket to the web
view.

**Setup.** `server/proxy.py --tls identity` serves the real peer identity through
`backend.peer.transport.server_ssl_context` (TLS 1.3 only, Ed25519 cert from `identity.load_or_create`).
`app/Sources/PinnedProxy.swift`: an `NWListener` on `127.0.0.1:<any>`; each connection opens an
`NWConnection` with TLS 1.3 min and max and a `sec_protocol_options_set_verify_block` that takes the leaf
certificate's public key, hashes it with SHA-256 and compares it with the stored pin (no chain validation, as
peer links do); bytes are pumped both ways. The web view loads `http://127.0.0.1:<port>/m`.

**Results.**

| Check | Result | Evidence |
|---|---|---|
| Handshake with the Ed25519 identity | fails at once: `-9816 server closed session with no notification` | `results/P-pinned-ok.jsonl` |
| Why | the iPhone's ClientHello offers `ecdsa_secp256r1_sha256, rsa_pss_rsae_sha256, rsa_pkcs1_sha256, ecdsa_secp384r1_sha384, rsa_pss_rsae_sha384, rsa_pkcs1_sha384, rsa_pss_rsae_sha512, rsa_pkcs1_sha512, rsa_pkcs1_sha1`: no `ed25519` (0x0807). OpenSSL's client, which offers it, completes the same handshake ("Peer signature type: ed25519"); restricted to ECDSA/RSA-PSS it fails the same way | `results/clienthello-ios.json` (`server/hello_dump.py`) |
| Handshake with a P-256 certificate | TLS 1.3 (`0x0304`), `TLS_AES_256_GCM_SHA384` (`0x1302`), pin matches, first connection ready in 25 ms | `results/P-p256-ok.jsonl` |
| Page and terminal through the loopback proxy | page signed in (`fetch` 200), terminal WebSocket open, first bytes 129 ms | same |
| `http://127.0.0.1` in the web view | loads with no ATS key | spike 1 table |
| Wrong pin | refused in the handshake (`pin ok false`, `-9808`); nothing reaches the server | `results/P-p256-wrongpin.jsonl` |
| Post-quantum | the iPhone offers `X25519MLKEM768` first among key-exchange groups | `results/clienthello-ios.json` |

**What this changes in the plan (OD-71, study §5.5).**

1. The phone path needs **a second identity key, P-256**, beside the Ed25519 one. It should not be a free-standing
   key: sign its certificate (or its raw key) with the Ed25519 identity, and have the pairing response carry the
   P-256 key's fingerprint, so the phone pins a key the peer identity vouches for. The Ed25519 key stays the
   identity for peer links.
2. The loopback-proxy shape works as the study drew it (the desktop's `DeviceProxy`). The spike opened one TLS
   connection per HTTP request (the front closes after each); a real proxy keeps connections alive.
3. Not tested: the pinned stream **inside** the Cloudflare WebSocket, and how the phone learns a quick tunnel's
   new address. Those are still the two hard parts of "from anywhere", and the reason to keep Tailscale for the
   TestFlight beta (OD-71's recommendation stands).

---

## The study's "verify" items, answered

The ticket says to write these into `research/round-5-iphone.md`; that folder is read-only for build workers
(WORKER-RULES), so the answers are here, to be copied into the study by whoever owns it. "Simulator" means
measured in this spike; "Apple" means Apple's documentation, quoted with its link.

| # | Study's "verify" | Answer | How we know |
|---|---|---|---|
| 1 | Does iOS Web Push show action buttons or a reply field? (§2.1, §2.2) | **No.** WebKit's notification options have no `actions` member, so a web push can show neither buttons nor a reply field | WebKit source `Source/WebCore/Modules/notifications/NotificationOptions.idl` (only `dir, lang, body, navigate, tag, icon, silent, data`); MDN compat data lists Safari `actions` as unsupported. Apple's docs never say it outright |
| 2 | `NSAllowsArbitraryLoadsInWebContent` / `NSAllowsLocalNetworking` rules; does a `100.x` address count as local? (§2.4) | **No, `100.x` is not local.** From iOS 17, ATS stops allowing IP addresses by default; `NSAllowsLocalNetworking` still covers short names and `.local`, and IPs or CIDR ranges go in `NSExceptionDomains`. `NSAllowsArbitraryLoadsInWebContent` exempts only web views and needs a reason in App Review. HTTPS over `ts.net` needs no key | Simulator: the ATS table above. Apple: [NSAllowsLocalNetworking](https://developer.apple.com/documentation/bundleresources/information-property-list/nsapptransportsecurity/nsallowslocalnetworking) ("In iOS 17 … ATS no longer allows connections to IP addresses by default"), [NSExceptionDomains](https://developer.apple.com/documentation/bundleresources/information-property-list/nsapptransportsecurity/nsexceptiondomains) (IPv4, IPv6 and CIDR from iOS 17), [Preventing insecure network connections](https://developer.apple.com/documentation/security/preventing-insecure-network-connections) ("Exceptions that require justification are: … NSAllowsArbitraryLoadsInWebContent"; ATS does not cover Network.framework) |
| 3 | Service workers in a WKWebView only for app-bound domains? (§2.4) | **Yes, plus loopback**, at most 10 domains fixed at build and 3 registrations. Each entry counts as its registrable domain, so `ts.net` (a public suffix) matches no machine, and a person's own tailnet cannot be known at build time. Even with a service worker, `Notification` and `PushManager` are absent. Notifications must be native | Simulator: `results/SW-bound-tsnet.jsonl` (refused), `results/SW-bound-exact.jsonl` (registers; no `Notification`). WebKit source `SWServer.cpp` ("Job rejected for non app-bound domain", `defaultMaxRegistrationCount = 3`), `WebsiteDataStoreCocoa.mm` (`maxAppBoundDomainCount = 10`, `RegistrableDomain`); [WebKit blog](https://webkit.org/blog/10882/app-bound-domains/) |
| 4 | Is a Home Screen web app's storage separate from Safari's? (§2.2, pairing) | **Yes** on iOS: separate cookies and storage, so a scan that opens Safari does not sign in the Home Screen web app. One more reason for the in-app scanner | Apple, [WWDC23 10120](https://developer.apple.com/videos/play/wwdc2023/10120/): "…with separate cookies and storage from the browser" |
| 5 | Over-the-air JS updates under store rules (§2.2) | **Allowed only within limits.** Downloaded interpreted code must not change the app's primary purpose or bypass OS security (license agreement 3.3.1(B)); guideline 2.5.2 bars downloaded code that "introduces or changes features". The shell is a different case: it shows the person's own computer's page. The closest guideline is **4.2.7 (remote desktop clients)**, which says the host must be the user's own computer and "both the host device and client must be connected on a local and LAN-based network". A tailnet away from home stretches that wording, so the review notes should explain it. 4.2 still asks for more than "a repackaged website", which the native parts cover | Apple: [App Review Guidelines](https://developer.apple.com/app-store/review/guidelines/) 2.5.2, 4.2, 4.2.7, 4.7; [Program License Agreement](https://developer.apple.com/support/terms/apple-developer-program-license-agreement/) 3.3.1(B). Reading 4.2.7 as the rule App Review applies is our inference |
| 6 | Must a Siri phrase contain the app's name? (§3 item 8) | **Yes, every phrase**, enforced at build time; up to 10 App Shortcuts per app | Simulator build: a phrase without it fails with "Invalid Utterance. Every App Shortcut utterance should have one '${applicationName}' in it." (`results/siri-build.log`); with `\(.applicationName)` it builds (`results/siri-build2.log`). Apple: [HIG, App Shortcuts](https://developer.apple.com/design/human-interface-guidelines/app-shortcuts) |
| 7 | Vibration API in WebKit? (§3 item 10) | **No.** `navigator.vibrate` is undefined in the web view; WebKit formally opposes the API. Haptics go through the bridge | Simulator probe (`vibrate: "undefined"`); [WebKit standards position #267](https://github.com/WebKit/standards-positions/issues/267) ("oppose") |
| 8 | Does Apple's TLS accept the identity's Ed25519 certificate? (§5.5) | **No.** The ClientHello offers no `ed25519`; the handshake fails. A P-256 key works (spike 3) | Simulator: `results/clienthello-ios.json`, `results/P-pinned-ok.jsonl`. Apple's docs are silent; Apple's open-source trust test `KeySizeTests.m` `testEdDSA` expects an Ed25519 chain to fail; ATS asks for "RSA … or … ECC" keys |
| 9 | Organisation account requirements (§6) | **Moot for 1.0**: the owner chose a personal account (decision 72); the owner's legal name shows as the seller. An organisation needs a legal entity (no trade names), a D-U-N-S number, a work email on its domain and a public website | Apple, [Enrollment](https://developer.apple.com/programs/enroll/) |
| 10 | The privacy label: what is "collected"? (§6) | **The push token kept by the relay is collected** (Apple: data that leaves the device and that you can reach "for a period longer than what is necessary to service the transmitted request in real time"); label it *Device ID · App functionality · not linked · no tracking*. Data that goes only to the person's own computer is **not** collected (neither MindFlock nor a partner can reach it). Apple's own opt-in crash reports do not count; a crash SDK of our own would | Apple, [App privacy details](https://developer.apple.com/app-store/app-privacy-details/). Mapping the push token to "Device ID" is our inference |
| 11 | Export compliance (§6) | **Exempt; set `ITSAppUsesNonExemptEncryption` to `NO`.** HTTPS through Apple's APIs and AES-GCM through CryptoKit are "encryption limited to that within the Apple operating system": no documents to upload | Apple, [ITSAppUsesNonExemptEncryption](https://developer.apple.com/documentation/bundleresources/information-property-list/itsappusesnonexemptencryption), [Complying with encryption export regulations](https://developer.apple.com/documentation/security/complying-with-encryption-export-regulations), [App Store Connect help](https://developer.apple.com/help/app-store-connect/reference/export-compliance-documentation-for-encryption) |
| 12 | TestFlight build life (§7 item 5) | **90 days** per build; up to 100 internal and 10 000 external testers; the first build sent to an external group goes through App Review, later builds may not | Apple, [TestFlight overview](https://developer.apple.com/help/app-store-connect/test-a-beta-version/testflight-overview) |
| 13 | Is "MindFlock" free on the App Store? (§7 item 7) | **No: taken** by an unrelated app (see "For the owner" item 1) | Apple's public search API, 2026-12-23 |
| 14 | Live Activities started by a push from iOS 17.2? (§7 item 11) | **Yes**: `pushToStartToken` is iOS 17.2+; interactive widgets (`Button(intent:)`) are iOS 17.0+. On a locked phone, widget buttons need an unlock first, unlike notification actions | iOS 26.5 SDK: `ActivityKit.swiftinterface` (`@available(iOS 17.2, *)` on `pushToStartToken`), `_AppIntents_SwiftUI.swiftinterface` (`@available(iOS 17.0, …)` on `Button.init(intent:label:)`). Apple: [push-to-start](https://developer.apple.com/documentation/activitykit/starting-and-updating-live-activities-with-activitykit-push-notifications), [widget interactivity](https://developer.apple.com/documentation/widgetkit/adding-interactivity-to-widgets-and-live-activities) |

Two more facts that the spikes rest on, also checked against Apple:

- A notification action **without** `.foreground` launches the app in the background and works while locked;
  `.authenticationRequired` asks for an unlock first
  ([declaring actionable notifications](https://developer.apple.com/documentation/usernotifications/declaring-your-actionable-notification-types),
  [authenticationRequired](https://developer.apple.com/documentation/usernotifications/unnotificationactionoptions/authenticationrequired)).
  Apple gives no time limit for `didReceive`; the nearest figure is 30 s for a background remote notification.
  Plan for well under that.
- `kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly`: readable from first unlock until restart, so also while
  locked; never moved to another device or a backup restored elsewhere
  ([Apple](https://developer.apple.com/documentation/security/ksecattraccessibleafterfirstunlockthisdeviceonly)).
  After a restart, before the first unlock, an answer from the Lock Screen cannot read the credential: the app
  should then show the "not sent" line, not fail silently.

---

## For the app (T-155): where the phone credential may go

Set by the security review of T-151 (the server side). The app follows these; the server cannot enforce them
for it.

1. **The credential is sent only over https on the tailnet name, or over the pinned P-256 connection.** Never
   over plain http, whatever the hello says. The hello (`GET /api/mobile/hello`) proves which computer signed
   it, not who the app is talking to: a relay on a plain-http path with the same name could pass a real hello
   through and keep the Bearer it is then sent.
2. **Use what the server says.** The pair answer and the hello list https origins in `addresses` and the
   plain-http ones apart in `plain_http`, each marked `credential: false`; `credential_rule` says the rule in
   words. The hello (`v: 2`) signs these exact bytes: `"mfphone-hello-v2\n" + host + "\n" + nonce + "\n" + N`,
   then `"\n" + len + ":" + origin` for each of the N https origins in the order sent (`len` the origin's
   UTF-8 length in decimal). So a relay cannot drop, add, swap or run together origins without breaking it, and
   no v1 signature verifies as v2: check `v == 2` and build the bytes the same way. Store the https origins at
   pairing; send the credential to an address only when it is one of them, or over the pinned connection
   (whose key the identity vouches for: `identity.tls_key.vouch`). The server lists an https origin only for
   the `tailscale serve` entry MindFlock itself serves (443 on the computer's tailnet name, `/` proxied to
   MindFlock's port), never another app's entry nor a shared link's service.
   **When the https list is empty** (no such entry: Make reachable is off, Tailscale HTTPS certificates are
   disabled, or another app holds 443), the app sends the credential nowhere (except over the pinned
   connection, once it exists), and tells the person: "Turn on Make reachable on your computer (Settings ›
   Your devices) so this iPhone can reach it over https."
3. **The pair call itself.** When the QR's origin is plain http (no `tailscale serve` yet), the pair call
   travels over plain http and its answer carries the credential once. The server still allows this, because
   the documented web path signs a browser in by a cookie on `http://<tailnet name or IP>:<port>/m`. Refusing
   to issue or accept a phone Bearer over non-loopback plain http would not break that cookie path, but it
   would stop the app from pairing (and from answering a notification) on any computer where Make reachable's
   https is off: Tailscale HTTPS certificates disabled for the tailnet, MagicDNS off, or another app holding
   port 443 on the name. Not done; the lead decides.
4. **Answer-only phones answer through the decision cards.** A phone set to answer only gets 403 from
   `POST /api/instances/{title}/send`, `…/answer` and every other route that types, sends a prompt, starts a
   session or runs a command. A notification action answers with `POST /api/decisions/{id}/{op}`, using an op
   the card offers, with no note (a note is free text: 403 `code: "answer_only"`). The reply field of a
   notification types free text, so do not offer it to an answer-only phone (`can_type: false` in the pair
   answer). A **No** that needs a note is accepted from an answer-only phone without one: the server writes
   "Declined from an answer-only iPhone, no note." So offer No on every card. An answer-only phone reaches
   only a short allow-list (`docs/web-api.md`, "Answer only": the phone page's own reads, the cards, the
   events socket, its own sign-out); everything else is 403 with the answer-only words, so build its screens
   only on that list. A terminal socket attaches watch-only and never wakes a sleeping session (close 4409
   with "This session isn't running…"); flipping the typing switch closes a terminal with 4012: reconnect.
5. **Lasting credentials never go to a phone** (403 "This holds a credential that would keep working…"),
   whether it may type or not: the access token, the settings export, device invites and join codes. The
   settings, ntfy, devices, flights and shared-files answers drop their secret fields for a phone instead.
   `docs/web-api.md`, "No phone receives a credential that outlives its sign-out", has the list.
6. **Sign out from the app.** `POST /api/mobile/phones/<its own id>/revoke` with its own credential as the
   Bearer signs it out (200 `{ok: true}`); any other id is 403. Delete the credential from the Keychain after.
7. **Sign-out is immediate.** A signed-out phone's next call gets 401 `{error: "This iPhone was signed out",
   signed_out: true}` and its open sockets close with code 4401 and the same words. Delete the credential from
   the Keychain when that happens.

---

## For the owner: what only you can do

1. **The App Store name (OD-75), first.** "MindFlock" is taken: an app of that exact name by another seller is
   live on the US App Store (Productivity, first released 2026-11-23, version 1.0.2,
   `https://apps.apple.com/us/app/mindflock/id6757451351`; from Apple's public search API,
   `itunes.apple.com/search?term=MindFlock&entity=software`). Names must be unique on the store, so the listing
   needs another name, for example "MindFlock: Coding Agents" or "MindFlock Agents"; whether a given name is
   free is only known when you create the app record in App Store Connect. Decide the name before the Apple
   Developer identifiers ticket.
2. **The real-iPhone run** (the acceptance line). The steps, exactly, are in
   `~/mindflock-spikes/t150/README.md` › "On a real iPhone": add your developer account in Xcode, put your
   Team ID and your own bundle ids in `project.yml`, turn on Developer Mode on the phone, then three short runs.
   What to look for:
   - Spike 1: the page signed in, a live terminal, the keyboard keeps the box visible, nothing under the
     Dynamic Island; then `http://<short name>:47101/m` loads with no exception while `http://100.x…` is blocked.
   - Spike 2: ten answers from the locked phone (three on cellular, two after 30 minutes locked, two with
     Face ID), every one listed by `analyze.py --device` with `protected_data False` and `keychain True`.
   - Spike 3: with Tailscale off on the phone, the page through the P-256 pin; the Ed25519 port fails with
     `-9816`; a wrong pin shows nothing.
3. **Real APNs (optional before the relay ticket):** step 7 of the README (an APNs key from your account and
   one `curl`).

## Cleanup done

Scratch MindFlock stopped (`preview.py down`), fronts stopped, the spike simulator deleted, the build output
deleted, and the copy of this Mac's ts.net certificate and private key deleted from the scratch folder
(`tailscale cert` makes them again; this Mac's `tailscale serve` setup was only read, never changed). The
scratch identity keys in `~/mindflock-spikes/t150/identity*` are throwaway and never touched `~/.mindflock`.
