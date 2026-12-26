import Foundation

/// What the phone keeps per pairing for the relay (relay/CONTRACT.md §4.1,
/// §4.2, §6.4; reference `client.PhoneClient`, whose `owed_tell`,
/// `unregister_owed`, `off`, `removed` and `dropped` are storage). Lives in
/// the app group, so a relaunch keeps what is still owed. Nothing secret:
/// the sender token stays in the Keychain.
struct RelayPairingState: Codable, Equatable {
    /// A word the computer has not had yet: nil, or the latest register's
    /// `proven` (it says what the relay holds now).
    var owedTell: Bool?
    /// The phone owes the computer "no push" for this pairing (§2.7, row 5).
    var owedNoPush = false
    /// Why, as the word carries it (`version` or `no_key`); nil reads as
    /// `version` (a book written before the reason was kept).
    var noPushReason: NoPushReason?
    /// An unregister is owed until the relay answers 200.
    var unregisterOwed = false
    /// Not before this time (the relay's `Retry-After`).
    var unregisterNotBefore: Date?
    /// The switch value the phone last acted on: true after it heard "off".
    var off = false
    /// The person removed this computer, or signed out: final.
    var removed = false
    /// A newer pairing with the same computer replaced this one: final.
    var retired = false
    /// The relay said this push address already has 32 registrations.
    var tooManyPairings = false

    /// Whether only an unregister is left of this pairing (its keys are gone).
    var finished: Bool { removed || retired }
}

/// Everything the phone keeps for the relay, in one app-group file.
struct RelayBook: Codable, Equatable {
    var pairings: [String: RelayPairingState] = [:]
    /// Apple's push address for this app, hex (`didRegisterForRemoteNotifications`).
    var deviceToken: String?
    /// The Live Activity start address, hex (iOS 17.2+,
    /// `Activity.pushToStartTokenUpdates`), sent as `la_start_token` (§4.1).
    var startToken: String?
}

/// Why the phone will not take push for a pairing (§2.7), as the word to the
/// computer says it.
enum NoPushReason: String, Codable, Equatable {
    /// The computer answered another push contract version, or none.
    case version
    /// `{"push_contract": 3, "push": "none"}` with a key beside it: the phone
    /// holds no key it could use with the one the computer made.
    case noKey = "no_key"
}

/// What the phone tells a computer through the computer's own API (T-153;
/// docs/ios-bridge.md "What the app tells the computer").
enum ComputerWord: Equatable {
    /// After every register answered 200 (§4.1).
    case registered(proven: Bool)
    /// The phone will not use the push key the computer made (§2.7, row 5).
    case noPush(NoPushReason)
}

/// What came of telling a computer something.
enum WordResult: Equatable {
    case told
    case notTold
    /// The computer answered `"signed_out": true` (§2.8).
    case signedOut
    /// 409 `no_push`: this pairing has no push on the computer, so there is
    /// nothing to tell it about the relay; stop telling.
    case noPushHere
}

/// The phone's side of the relay (relay/CONTRACT.md §4, §5, §6.4). One for
/// the app; each call names the pairing by the app's id for the computer.
/// A dropped pairing (signed out) or a finished one (removed, replaced) never
/// registers again; a finished one keeps only its sender token, for the
/// unregister it owes, until the relay answers 200.
final class PhoneRelay {
    let base: URL
    let transport: HTTPTransport
    let store: SecretStore
    let prefix: String
    let book: LockedFile<RelayBook>
    /// Written at the first launch of an install: its absence is "no
    /// app-group state" (§2.9).
    let installMarker: LockedFile<[String: Int]>
    let env: String
    var clock: () -> Date
    /// Tells a pairing's computer a word; set by the app (it knows how to
    /// reach a computer and with which sign-in).
    var tell: ((String, ComputerWord) async -> WordResult)?
    /// Called after a computer answered `"signed_out": true` to a word.
    var onSignedOut: ((String) -> Void)?

    static let timeout: TimeInterval = 15
    /// Calls an owed unregister again after `Retry-After` while the app runs
    /// (off in tests, which drive the clock).
    var retryInProcess = true

    init(base: URL = PhoneRelay.configuredBase, transport: HTTPTransport = URLSessionTransport.shared,
         store: SecretStore, prefix: String = Shared.appID, folder: URL? = nil,
         env: String = PhoneRelay.buildEnv, clock: @escaping () -> Date = Date.init) {
        self.base = base
        self.transport = transport
        self.store = store
        self.prefix = prefix
        self.book = LockedFile(name: "relay.json", folder: folder)
        self.installMarker = LockedFile(name: "installed.json", folder: folder)
        self.env = env
        self.clock = clock
    }

    /// The relay's address from Info.plist (`MF_PUSH_RELAY_URL`; §4: it must
    /// be changeable, so a self-built app uses its own relay).
    static var configuredBase: URL {
        (Bundle.main.object(forInfoDictionaryKey: "MFPushRelayURL") as? String).flatMap(URL.init(string:))
            ?? URL(string: "https://push.mindflock.ai")!
    }

    /// The push environment of this build (§4.1 `env`).
    static var buildEnv: String {
        #if DEBUG
        return "development"
        #else
        return "production"
        #endif
    }

    private var pushService: String { prefix + ".push" }
    private var keptTokenService: String { prefix + ".relay-token" }

    // MARK: State

    func state(_ id: String) -> RelayPairingState { book.read()?.pairings[id] ?? RelayPairingState() }

    private func change(_ id: String, _ body: (inout RelayPairingState) -> Void) {
        book.update { (b: inout RelayBook?) in
            var all = b ?? RelayBook()
            var s = all.pairings[id] ?? RelayPairingState()
            body(&s)
            all.pairings[id] = s
            b = all
        }
    }

    private func forgetState(_ id: String) {
        book.update { (b: inout RelayBook?) in
            guard var all = b else { return }
            all.pairings[id] = nil
            b = all
        }
    }

    var deviceToken: String? { book.read()?.deviceToken }
    var startToken: String? { book.read()?.startToken }

    /// The sender token of a live pairing (its push keys), or the one kept
    /// for a finished pairing's unregister.
    func token(_ id: String) -> String? {
        if let raw = try? store.read(service: pushService, account: id),
           let keys = try? JSONDecoder().decode(PushKeys.self, from: raw) {
            return keys.senderToken
        }
        return (try? store.read(service: keptTokenService, account: id)).flatMap { $0.flatMap { String(data: $0, encoding: .utf8) } }
    }

    /// The pairings that have push keys, and the finished ones still owing
    /// an unregister.
    func knownPairings() -> [String] {
        let live = (try? store.accounts(service: pushService)) ?? []
        let kept = (try? store.accounts(service: keptTokenService)) ?? []
        return Array(Set(live + kept)).sorted()
    }

    // MARK: Apple's address

    /// Apple gave this app a (new) push address: register every pairing again.
    func newDeviceToken(_ hex: String) async {
        let changed = book.update { (b: inout RelayBook?) -> Bool in
            var all = b ?? RelayBook()
            defer { b = all }
            if all.deviceToken == hex { return false }
            all.deviceToken = hex
            return true
        }
        if changed { await launch() }
    }

    /// iOS gave this app a (new) Live Activity start address: register every
    /// pairing again, so each relay registration carries it (§4.1, §4.4).
    func newStartToken(_ hex: String) async {
        let changed = book.update { (b: inout RelayBook?) -> Bool in
            var all = b ?? RelayBook()
            defer { b = all }
            if all.startToken == hex { return false }
            all.startToken = hex
            return true
        }
        if changed { await launch() }
    }

    /// A Live Activity started by push gave its own push address: hand it to
    /// the relay with the pairing's sender token (§4.4: at most 8 per
    /// registration). Never while the switch is off or the pairing finished.
    @discardableResult
    func activityToken(_ id: String, activityID: String, token hex: String) async -> Int {
        let s = state(id)
        guard !s.finished, !s.off, let token = token(id) else { return 0 }
        return await post("v1/activity/token", token: token, body: ["activity_id": activityID, "token": hex]).status
    }

    // MARK: The calls (§4.1, §4.2)

    struct RelayAnswer: Equatable {
        let status: Int
        var proven: Bool?
        var error: String?
        var retryAfter: TimeInterval?
    }

    func post(_ path: String, token: String, body: [String: Any]) async -> RelayAnswer {
        var req = URLRequest(url: base.appendingPathComponent(path), cachePolicy: .reloadIgnoringLocalAndRemoteCacheData,
                             timeoutInterval: Self.timeout)
        req.httpMethod = "POST"
        req.httpShouldHandleCookies = false
        req.setValue("application/json", forHTTPHeaderField: "Content-Type")
        req.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        req.httpBody = try? JSONSerialization.data(withJSONObject: body, options: [.sortedKeys])
        guard let (data, http) = try? await transport.send(req) else { return RelayAnswer(status: 0) }
        let json = (try? JSONSerialization.jsonObject(with: data)) as? [String: Any]
        return RelayAnswer(status: http.statusCode, proven: json?["proven"] as? Bool, error: json?["error"] as? String,
                           retryAfter: (http.value(forHTTPHeaderField: "Retry-After")).flatMap(TimeInterval.init))
    }

    /// Registers one pairing's push address (§4.1). Never while an unregister
    /// is owed, the switch is off, or the pairing is finished; then 0 and
    /// nothing is sent. After a 200, the computer is told `proven`.
    @discardableResult
    func register(_ id: String) async -> Int {
        let s = state(id)
        guard !s.finished, !s.off, !s.unregisterOwed, let device = deviceToken,
              let token = (try? store.read(service: pushService, account: id))
                .flatMap({ $0.flatMap { try? JSONDecoder().decode(PushKeys.self, from: $0) } })?.senderToken
        else { return 0 }
        var body: [String: Any] = ["env": env, "device_token": device]
        if let start = startToken { body["la_start_token"] = start }
        let a = await post("v1/register", token: token, body: body)
        if a.status == 200 {
            // An answer without `proven`: prove it, to be safe.
            change(id) { $0.owedTell = a.proven == true; $0.tooManyPairings = false }
            await contactComputer(id)
        } else if a.status == 409, a.error == "too_many_pairings" {
            change(id) { $0.tooManyPairings = true }
        }
        // 429, 503, 500, no answer: register again at the next launch.
        return a.status
    }

    /// Deletes this pairing's registration (§4.2), again until 200. Keeps
    /// the sender token until then; a finished pairing's token goes at 200.
    @discardableResult
    func unregister(_ id: String) async -> Int {
        change(id) { $0.unregisterOwed = true }
        guard let token = token(id) else {
            // No token left to call with: nothing more can be done.
            change(id) { $0.unregisterOwed = false }
            return 0
        }
        if let wait = state(id).unregisterNotBefore, wait > clock() { return 0 }
        let a = await post("v1/unregister", token: token, body: [:])
        if a.status == 200 {
            change(id) { $0.unregisterOwed = false; $0.unregisterNotBefore = nil }
            if state(id).finished {
                try? store.delete(service: keptTokenService, account: id)
                forgetState(id)
            }
        } else if let after = a.retryAfter {
            change(id) { $0.unregisterNotBefore = self.clock().addingTimeInterval(after) }
            // Again after Retry-After while the app runs; else at the next launch.
            if retryInProcess, after <= 600 {
                Task { [weak self] in
                    try? await Task.sleep(nanoseconds: UInt64((after + 1) * 1_000_000_000))
                    if self?.state(id).unregisterOwed == true { await self?.unregister(id) }
                }
            }
        }
        return a.status
    }

    /// At every launch, for every pairing: an owed unregister first, then a
    /// register unless the switch is off or the pairing finished, then any
    /// word still owed (reference `PhoneClient.launch`).
    func launch() async {
        for id in knownPairings() {
            let s = state(id)
            if s.unregisterOwed || s.finished {
                // At the latest at the next launch, whatever Retry-After said.
                change(id) { $0.unregisterNotBefore = nil }
                await unregister(id)
                if state(id).finished { continue }
            }
            if !s.off { await register(id) }
            await contactComputer(id)
        }
    }

    /// Hands over a word still owed to this pairing's computer (§2.7, §4.1).
    /// Call after every register and at every contact with the computer.
    func contactComputer(_ id: String) async {
        let s = state(id)
        guard !s.finished, let tell else { return }
        if s.owedNoPush {
            switch await tell(id, .noPush(s.noPushReason ?? .version)) {
            case .told, .noPushHere: change(id) { $0.owedNoPush = false; $0.noPushReason = nil }
            case .signedOut: signedOut(id); return
            case .notTold: break
            }
        }
        if let proven = state(id).owedTell {
            switch await tell(id, .registered(proven: proven)) {
            case .told:
                // A later register may have replaced the word meanwhile.
                change(id) { if $0.owedTell == proven { $0.owedTell = nil } }
            case .noPushHere:
                // The computer keeps no push for this pairing: nothing it
                // could do with the word, so stop telling it.
                change(id) { $0.owedTell = nil }
            case .signedOut: signedOut(id)
            case .notTold: break
            }
        }
    }

    /// A pairing that set up no push owes the computer "no push" (§2.7).
    func owesNoPush(_ id: String, reason: NoPushReason) {
        change(id) { $0.owedNoPush = true; $0.noPushReason = reason }
    }

    /// Every answer from a computer carries its relay switch (§6.4); act on
    /// any difference from the value last acted on, and on nothing else.
    @discardableResult
    func heardSwitch(_ id: String, on: Bool) async -> Int {
        let s = state(id)
        guard !s.finished, on == s.off, token(id) != nil else { return 0 }
        if on {
            // Switching on again cancels an unregister owed for switching off.
            change(id) { $0.off = false; $0.unregisterOwed = false; $0.unregisterNotBefore = nil }
            return await register(id)
        }
        change(id) { $0.off = true }
        return await unregister(id)
    }

    /// The person removed this computer or signed out (§4.2): final. Its
    /// keys go now; the sender token is kept for the unregister alone.
    func remove(_ id: String) async { await finish(id) { $0.removed = true } }

    /// A newer pairing with the same computer, whose signed hello proved it,
    /// replaced this one (§2.9): final in the same way.
    func retire(_ id: String) async { await finish(id) { $0.retired = true } }

    private func finish(_ id: String, _ mark: (inout RelayPairingState) -> Void) async {
        let hadToken = token(id)
        if let t = hadToken { try? store.write(Data(t.utf8), service: keptTokenService, account: id) }
        try? store.delete(service: pushService, account: id)
        change(id) { s in
            mark(&s)
            s.owedTell = nil
            s.owedNoPush = false
            s.noPushReason = nil
            s.unregisterOwed = hadToken != nil
            s.unregisterNotBefore = nil
        }
        if hadToken == nil { forgetState(id); return }
        await unregister(id)
    }

    /// The computer answered `"signed_out": true` (§2.8): it signed this
    /// pairing out and sent the unregister itself. Delete its keys, token and
    /// anything it owed, with no call.
    func signedOut(_ id: String) {
        try? store.delete(service: pushService, account: id)
        try? store.delete(service: keptTokenService, account: id)
        forgetState(id)
        onSignedOut?(id)
    }

    /// A launch that finds no app-group state (§2.9, `e2e.phone_first_launch`).
    func wipeKeptTokens() {
        for id in (try? store.accounts(service: keptTokenService)) ?? [] {
            try? store.delete(service: keptTokenService, account: id)
        }
        book.delete()
    }
}
