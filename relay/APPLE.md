# Apple's push service: what the relay relies on, and where it comes from

Checked on 2026-12-24 against Apple's developer documentation. Apple's pages are
drawn by script, so they were read in their JSON form
(`https://developer.apple.com/tutorials/data/documentation/<path>.json`); the links
below are the normal pages. No request was ever sent to Apple: the tests pin
these details against a mock transport (`tests/unit/relay/test_apns.py`).

**Status** says how each detail is known:

- **confirmed**: quoted from the cited page.
- **inferred**: follows from a cited page, but the page does not say it in so many words.
- **assumed**: not found in Apple's documentation; must be checked on a real phone (see
  "Checks for a real phone" at the end).

The pages:

- [A] [Sending notification requests to APNs](https://developer.apple.com/documentation/usernotifications/sending-notification-requests-to-apns)
- [B] [Handling notification responses from APNs](https://developer.apple.com/documentation/usernotifications/handling-notification-responses-from-apns)
- [C] [Establishing a token-based connection to APNs](https://developer.apple.com/documentation/usernotifications/establishing-a-token-based-connection-to-apns)
- [D] [Starting and updating Live Activities with ActivityKit push notifications](https://developer.apple.com/documentation/activitykit/starting-and-updating-live-activities-with-activitykit-push-notifications)
- [E] [Modifying content in newly delivered notifications](https://developer.apple.com/documentation/usernotifications/modifying-content-in-newly-delivered-notifications)
- [F] [Generating a remote notification](https://developer.apple.com/documentation/usernotifications/generating-a-remote-notification)
- [G] [Pushing background updates to your app](https://developer.apple.com/documentation/usernotifications/pushing-background-updates-to-your-app)
- [H] [UNMutableNotificationContent](https://developer.apple.com/documentation/usernotifications/unmutablenotificationcontent)
- [I] [UNNotificationServiceExtension](https://developer.apple.com/documentation/usernotifications/unnotificationserviceextension)
- [J] [com.apple.developer.usernotifications.filtering](https://developer.apple.com/documentation/bundleresources/entitlements/com.apple.developer.usernotifications.filtering)
- [K] [Communicate with APNs using authentication tokens](https://developer.apple.com/help/account/capabilities/communicate-with-apns-using-authentication-tokens/) (Apple Developer account help)
- [L] [Create a private key to access a service](https://developer.apple.com/help/account/keys/create-a-private-key/) (Apple Developer account help)

## Connection and request

| Detail | What the relay does | Status | Source and quote |
|---|---|---|---|
| Hosts | `https://api.push.apple.com` (production), `https://api.sandbox.push.apple.com` (development), port 443 | confirmed | [A] "Development server: https://api.sandbox.push.apple.com:443", "Production server: https://api.push.apple.com:443" (port 2197 also allowed) |
| Protocol | HTTP/2 over TLS (`httpx` with `http2=True`, needs `h2`) | confirmed | [A] "Use HTTP/2 and TLS 1.2 or later to establish a connection." |
| Method and path | `POST /3/device/<push address in hex>` | confirmed | [A] `:method` "The value POST."; path "/3/device/<device_token>" |
| `authorization` | `bearer <provider token>` | confirmed | [A] "Required for token-based authentication", value "bearer <provider_token>" |
| `apns-push-type` | `alert` for a card, `background` for `clear`, `liveactivity` for a Live Activity | confirmed | [A] "must accurately reflect the contents of your notification's payload"; push type list |
| `apns-topic` | the app's bundle id; `<bundle id>.push-type.liveactivity` for Live Activities | confirmed | [A] alert and background "must use your app's bundle ID as the topic"; liveactivity "your app's bundle ID with push-type.liveactivity appended to the end"; [D] "`<your bundleID>.push-type.liveactivity`" |
| `apns-priority` | 10 for a card; 5 for `background` (always); Live Activity start and end 10, update 5 | confirmed | [A] "Specify 10 to send the notification immediately." / "Specify 5 to send the notification based on power considerations."; background: "Always use priority 5. Using priority 10 is an error."; [D] "Set the value for the `apns-priority` header field to `5` or `10`." |
| `apns-expiration` | relay clock + 24 h (card), + 1 h (background, Live Activity) | confirmed (header); the lengths are our choice | [A] "This value is a UNIX epoch expressed in seconds (UTC)." Nonzero: "APNs stores the notification and tries to deliver it at least once." |
| `apns-collapse-id`, `apns-id` | **not sent** (a collapse id would let anyone on the way link pushes) | confirmed optional | [A] both listed as optional |
| Payload limit | 4096 bytes; the relay refuses to build a larger one (413) | confirmed | [A] "limited to a maximum size of 4 KB (4096 bytes)"; [F] "For all other remote notifications, the maximum payload size is 4 KB (4096 bytes)." |
| Live Activity payload limit | the same 4096 bytes | inferred | [D] gives no figure; [F]'s 4 KB applies to "all other remote notifications" |
| Custom keys | the relay's `k` and `c` sit beside `aps`, never inside it | confirmed | [F] "Don't add your own custom keys to the `aps` dictionary; APNs ignores custom keys. Instead, add your custom keys as peers of the `aps` dictionary." |
| Connection reuse | one `httpx` client per relay process, kept open | confirmed | [A] "Reuse a connection as long as possible." |
| DNS | `httpx` asks the system resolver for each new connection; it keeps no cache of its own | inferred | [A] "Make an uncached DNS query to resolve the APNs server name, before each connection." (Whether the host's resolver caches is the host's setting; see OPERATIONS.md.) |

## Provider token (token-based auth)

| Detail | What the relay does | Status | Source and quote |
|---|---|---|---|
| Key | a `.p8` signing key, P-256; the relay refuses any other | confirmed | [C] "An authentication token signing key, specified as a text file (with a .p8 file extension)." |
| JWT header | `{"alg": "ES256", "kid": <10-character key id>}` | confirmed | [C] "APNs supports only the ES256 algorithm"; `kid` is "The 10-character Key ID." |
| JWT claims | `{"iss": <10-character Team ID>, "iat": <seconds>}` | confirmed | [C] `iss`: "the 10-character Team ID"; `iat`: "seconds since Epoch, in UTC … no more than one hour from the current time" |
| Signature form | ES256 as JOSE `r‖s` (64 bytes), base64url | inferred | [C] "Base64URL-encoded JWT format"; JOSE ES256 is RFC 7518 §3.4 |
| Refresh | renew at 40 minutes; after `ExpiredProviderToken`, renew and retry once, but only if the token is at least 20 minutes old | confirmed | [C] "Refresh your token no more than once every 20 minutes and no less than once every 60 minutes."; [B] 429 `TooManyProviderTokenUpdates`: "Update the authentication token no more than once every 20 minutes." |
| Keys per environment | the relay uses one **team-scoped** key; there may be at most two per environment, so rotation is: add the second, switch, revoke the first | confirmed for team-scoped keys (re-checked 2026-12-24 after a reviewer recalled "two per team"; no page read says that) | [C], section on team-scoped keys: "Use team-scoped keys to generate authentication tokens for sending notifications to any topic in a team. These keys restrict usage to either Sandbox or Production, enhancing security. They apply to all existing and new topics in the team. Each environment can have a maximum of two keys." Topic-specific keys have other limits: "You can create a maximum of 200 keys for Sandbox and 200 for Production, with up to 400 topics per topic-based key." [L] offers both types: "choose the environment configuration and type of key (Team Scoped or Topic Specific)". **Conflict:** [K] still says "The signing key works for both the development and production environments." and names no limit; [C] also says older team-scoped keys "that work in both the Sandbox and Production environments" stay supported. Whether one key may cover both environments therefore depends on when and how it was made: check the portal when creating it (OPERATIONS.md §5) |
| Revoking a key | close connections and open new ones (a restart does it) | confirmed | [A] "if you revoke your authentication token, close all connections to APNs, fix the problem, and then open new connections." |

## Answers from Apple

| Answer | What the relay does | Status | Source and quote |
|---|---|---|---|
| 200 | sent; the registration's "last used" time is updated | confirmed | [B] status table |
| 410 `Unregistered` / `ExpiredToken` | the push address is dead in this environment: delete every registration holding it **in the same environment**, unless it was registered again after Apple's `timestamp` (only a registration Apple has accepted a notification for can be saved so: DECISIONS.md D17) | confirmed | [B] 410 "The device token is no longer active for the topic."; `Unregistered`: "There is no need to send further pushes to the same device token"; `ExpiredToken`: "The device token has expired."; `timestamp`: "milliseconds since Epoch, at which APNs confirmed the token was no longer valid … included only when … 410" |
| 400 `BadDeviceToken` | delete **only the registration that sent** (bad or wrong-environment address; anyone could register someone else's production address as development and cause this answer); the phone registers again on its next launch | confirmed (meaning); deleting is our choice | [B] "The specified device token is invalid. Verify that the request contains a valid token and that the token matches the environment."; "Don't retry … BadDeviceToken" |
| 400 `DeviceTokenNotForTopic` | **not** deleted: if the relay were set up for the wrong app, deleting would wipe every phone; answered 502 for the operator to notice | confirmed (meaning) | [B] "The device token doesn't match the specified topic." |
| 429 `TooManyRequests` | answered 429 with `Retry-After: 60` | confirmed | [B] "Too many requests were made consecutively to the same device token."; may be retried "with a delay" |
| 403 (`InvalidProviderToken`, `ExpiredProviderToken`, …) | 502 to the sender; nothing more goes to Apple for 60 seconds (each such push answered 502, logged `apple=held`); the operator's alert (OPERATIONS.md §6) | confirmed (code); the 60-second pause is our choice | [B] 403 "There was an error with the certificate or with the provider's authentication token." |
| 413, 5xx, network failure | 502 to the sender; no retry by the relay (the computer decides) | confirmed (codes) | [B] 413 "The notification payload was too large."; "After 15 minutes, you can retry … 5XX." |
| `reason` | read only to decide what an answer means (dead address, renew the token); only Apple's own listed codes are kept, anything else is dropped; the sender never sees a reason, only the relay's own error codes | our choice | [B] reason table |

## Notifications the phone decrypts

| Detail | What the relay does | Status | Source and quote |
|---|---|---|---|
| The service extension runs only with `mutable-content: 1` **and** an alert | every card push carries `mutable-content: 1` and the relay's fixed alert ("MindFlock" / "A session needs you") | confirmed | [E] "The payload must include the `mutable-content` key with a value of `1`." / "The payload must include an `alert` dictionary with title, subtitle, or body information." |
| If the extension does not finish | Apple shows the relay's fixed alert, never anything from the computer | confirmed | [E] "only about 30 seconds"; then "the system displays the original contents of the notification" |
| Extension can set badge, category, thread, title, body | the badge and thread live inside the sealed note; the extension sets them after opening it | confirmed (declared `var`) | [H] `var badge: NSNumber?`, `var categoryIdentifier: String`, `var threadIdentifier: String`, `var title`, `var body`, `var userInfo` |
| Category from the push | `aps.category` = the card kind, so iOS can attach the card's buttons | confirmed | [F] `category`: "must correspond to the identifier of one of the `UNNotificationCategory` objects you register at launch time" |
| Hiding a note that will not open | not possible without Apple's filtering entitlement; without it the fixed alert shows | confirmed | [J] "allows a notification service extension to receive remote notifications without displaying the notification"; applied for through Apple's request form |

## Background pushes (`clear`)

| Detail | What the relay does | Status | Source and quote |
|---|---|---|---|
| Form | `apns-push-type: background`, priority 5, `aps` = `{"content-available": 1}` only, sealed note beside it | confirmed | [G] "`apns-push-type` header field with a value of `background`, and the `apns-priority` field with a value of `5`"; aps "includes only the `content-available` key" |
| Delivery | best effort; the computer must not rely on it (CONTRACT.md §4.5) | confirmed | [G] "the system doesn't guarantee their delivery … may throttle"; "don't try to send more than two or three per hour" |

## Live Activities

| Detail | What the relay does | Status | Source and quote |
|---|---|---|---|
| Start goes to the push-to-start address | `la_start_token` in the path | confirmed | [D] "use the push-to-start token to send JSON payloads to APNs that start a new Live Activity" |
| Update and end go to the activity's own address | the address the phone sent to `/v1/activity/token` | confirmed | [D] test command sends to `/3/device/$ACTIVITY_PUSH_TOKEN` |
| Start payload | `timestamp`, `event: "start"`, `attributes-type`, `attributes`, `content-state`, `alert` (fixed words) | confirmed | [D] "Set the value of the `event` field to `start`." / "Include an `alert` in the JSON payload." / "Include the `attributes-type` and `attributes` keys." |
| Update payload | `timestamp`, `event: "update"`, `content-state`; no alert | confirmed | [D] "set the value for the `event` key to `update`"; alert optional |
| End payload | `timestamp`, `event: "end"`, `content-state` (the final state) | confirmed | [D] "If you end a Live Activity, include the final content state." |
| `timestamp` | the relay's clock, seconds | confirmed | [D] "Set the `timestamp` to the current time in seconds since 1970." |
| Push-to-start needs iOS 17.2 | the app (T-158) registers a start address only where it has one | confirmed | `notes/iphone-spikes.md` item 14 (iOS SDK `@available(iOS 17.2, *)` on `pushToStartToken`); [D] "On devices that run iOS or iPadOS 17.1 and earlier, you can't start Live Activities with ActivityKit push notifications." |
| `content-state` is decoded by the system with default JSON decoding | `content-state` and `attributes` are `{"c": "<sealed note>"}`: one `String` field each | confirmed | [D] "the system always decodes JSON payloads for Live Activity updates using its default encoding strategies" |
| The widget extension can open the sealed note while drawing | the Live Activity view opens `c` with the pairing's key (shared Keychain group) | **assumed** | not in Apple's documentation; check 3 below |
| `stale-date`, `dismissal-date`, `relevance-score`, `input-push-token` | **not used** (they would be the computer's data in the clear) | confirmed optional | [D] "optionally set the `stale-date`"; `input-push-token` is iOS 18+ |

## Checks for a real phone (only the owner can run them)

1. A card push from a relay with the owner's key reaches a locked iPhone; the service
   extension opens the note and shows the real headline; with the extension made to
   fail, the phone shows "MindFlock · A session needs you".
2. With the phone restarted and not yet unlocked, the extension cannot read the Keychain
   (`AfterFirstUnlockThisDeviceOnly`): the fixed alert shows, and its buttons say the
   answer was not sent (`notes/iphone-spikes.md`, the Keychain note).
3. A Live Activity started by push shows the opened state: the widget extension can read
   the key from the shared Keychain group and decrypt `content-state.c` while drawing.
   If it cannot, the fallback is a Live Activity that shows only fixed words
   ("Following a session") and opens the app when tapped; T-158 decides.
4. A 410 for a deleted app's push address arrives as Apple describes and the relay drops
   the registration (watch the `event=send … status=410` line).
