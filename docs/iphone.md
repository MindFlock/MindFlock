# The iPhone app

The MindFlock iPhone app shows your computer's phone page (`/m`) in a native
shell: scan the code on **Settings › Your phone** and you are on Needs you.
It adds what a browser tab can't: several computers in one app, a scanner,
haptics and, in later builds, notifications and the Lock Screen. The source
is `ios/` ([ios/README.md](../ios/README.md) says how to build it); the
contract between the app and the page is [ios-bridge.md](ios-bridge.md).

## Connecting a computer

1. On the computer, open **Settings › Your phone**. It shows a code.
2. Open the app and point the camera at the code. The app connects and
   opens Needs you.

You can also tap **Paste a link instead** and paste the link under the code,
or scan the code with the iPhone's Camera app, which opens the computer's
`/pair` page and hands off to the app (it asks before connecting).

A code works once and for a few minutes. A spent code says so; make a new one
on the computer.

### What the code holds

```
https://<computer>/pair#<ticket>.<fingerprint>[.<push secret>]
```

| Part | What it is |
|---|---|
| `<computer>` | the address the app talks to for the pairing |
| `<ticket>` | the one-time ticket (16–128 URL-safe characters) |
| `<fingerprint>` | 32 hex characters: the first 16 bytes of SHA-256 of the computer's identity key. The app refuses a computer whose key doesn't match. |
| `<push secret>` | 64 hex characters, only in a code shown for the app: the secret that sets up notifications (relay contract version 3, `docs/push-relay.md`). Optional. |

The part after `#` never reaches a server. Only a code the app **scans**
keeps the push secret; a pasted link and a link opened from elsewhere connect
without notifications, and the app says so. The secret is used once, to prove
the notification keys, and then thrown away; it never leaves the phone.

> The computer's `/pair` page and its code do not yet carry the third part:
> that is the server's side of contract version 3 (T-151 follow-up). Until
> then every pairing connects without notifications, as with an older
> computer.

### An older computer

A computer whose MindFlock predates notifications (no `push_contract` in its
answer) still connects; the app shows "Connected to <computer>" with the line
"Notifications are off for this computer" and says to update it. A computer on another contract
version does the same. A computer that answers with notification keys whose
proof doesn't match is refused outright, and the new sign-in is handed back.

## Several computers

Each connected computer is one row in **Computers** (the button at the top of
the app, or the **Computers** quick action on the app icon). Tap a row to
switch. A link in one computer's page to another connected computer switches
natively. Scanning a computer you already have replaces the old connection
and signs the old one out.

Swipe a row to **Sign out**: the computer forgets this iPhone, and the app
deletes its keys. To connect again, scan its code.

## What the app will load

The web view shows **only the computers you connected**, and only the one you
are looking at:

- Navigations, redirects and new windows to any other origin are refused. A
  link you tap to somewhere else opens in Safari; nothing else opens at all.
- A content rule list blocks every request (images, scripts, `fetch`,
  WebSockets, frames) to any origin that isn't a connected computer. If the
  list can't be built, the app loads nothing.
- Custom schemes (`mindflock:`, `tel:`, …), `data:` and `file:` pages are
  refused.
- The bridge (`window.mfshell`) answers only the main frame of the computer
  showing.

## Where the sign-in goes

- The sign-in for each computer lives in the iPhone's Keychain, **on this
  iPhone only** (it isn't backed up to iCloud or moved to a new phone), readable
  after the first unlock so a notification can be answered while the phone
  is locked.
- The app sends it only to the computer's **https** addresses (Tailscale
  Serve, `*.ts.net`), and only after the computer proves it is the same
  computer: a signed hello (`GET /api/mobile/hello`) whose signature by the
  identity key covers the host, a fresh nonce and the list of addresses.
- In the web view it is a session cookie, HttpOnly, never written to disk;
  page script can't read it.
- It never appears in a log.

A computer reachable only over plain http (a Tailscale address without
https, a LAN address) connects, but the app won't open it: it says
"<computer> isn't reachable over https yet" and asks you to turn on **Make
reachable** on the computer (Settings, Your computers). The iPhone simulator
is the one exception: it may use a computer on `127.0.0.1`.

## When something is wrong

| You see | What to do |
|---|---|
| This iPhone can't reach <computer> yet | The computer is reached through Tailscale: install Tailscale on the iPhone, sign in with the same account, turn it on, then **Try again**. |
| Can't reach <computer> | It may be asleep, or the iPhone is off its network. **Try again**, or switch in **Computers**. |
| That code was already used, or it expired | Codes work once, for a few minutes. Make a new one in Settings › Your phone. |
| This computer doesn't take phone sign-ins | Turn on phone sign-ins in the computer's Settings › Your phone. |
| This isn't the computer whose code you scanned | The answer came from a different MindFlock, so nothing was saved. Scan the code again, on your own network. |
| The pairing was changed on the way | Something between the iPhone and the computer altered the notification keys, so nothing was saved. Scan again on your own network. |
| <computer> isn't reachable over https yet | Turn on Make reachable on the computer (Settings, Your computers). |
| This iPhone was signed out of <computer> from the computer | Someone signed it out in the computer's Settings › Your phone. Scan its code to connect again. |
| Notifications are off for this computer | The code was pasted or opened as a link, or the computer's MindFlock is older. Update it, then scan the code in the app. |
