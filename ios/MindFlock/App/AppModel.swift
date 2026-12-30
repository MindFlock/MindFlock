import SwiftUI
import UIKit

/// A native screen with a title, a line or two and its buttons.
struct Message: Identifiable, Equatable {
    struct Button: Identifiable {
        let id = UUID()
        let label: String
        var primary = false
        let action: @MainActor () -> Void
    }

    let id = UUID()
    let title: String
    let body: String
    var buttons: [Button] = []

    static func == (a: Message, b: Message) -> Bool { a.id == b.id }
}

/// The app's state: the paired computers, which one shows, and which native
/// screen (if any) is over the web view.
@MainActor final class AppModel: ObservableObject {
    enum Screen: Equatable {
        /// Scan the code. `adding`: a computer is already paired (Cancel goes back).
        case pair(adding: Bool)
        case pairing(host: String)
        /// "Connected to …" with the one line about notifications.
        case connected(name: String, note: String)
        /// First launch, screen 2: "Connected to …" and Turn on notifications.
        case notifications(name: String)
        case web
        case message(Message)
        /// The honest Can't reach screen for one computer (`reach.state` says why).
        case unreachable(computerID: String)
        /// The bundled demo flock: no computer, no network.
        case demo
    }

    @Published private(set) var computers: [Computer] = []
    @Published private(set) var currentID: String?
    @Published var screen: Screen = .pair(adding: false)
    @Published var showingComputers = false
    @Published var showingPaste = false
    @Published var pageLoading = false
    @Published var linkToConfirm: LinkToConfirm?
    @Published var scanning = false

    struct LinkToConfirm: Identifiable {
        let id = UUID()
        let link: PairLink
    }

    let store: ComputerStore
    let client: PairClient
    let shell: WebShell
    let reach: ReachModel
    let lock: LockController
    /// The phone's side of the push relay (T-157).
    let relay: PhoneRelay
    /// The Live Activity of a followed session (T-158).
    let follow: FollowController
    /// On-device dictation for the Dispatch mic (T-158).
    let speech = SpeechListener()
    /// Text a link or Siri put in the Dispatch box, until the page takes it.
    let sharedInbox = SharedInbox()
    /// Whether the app is in front (the watch sleeps otherwise).
    var sceneActive = true
    var locked: Bool { lock.locked }
    /// Computer id + origin pairs whose hello was verified since the last
    /// time that computer stopped answering.
    var proven: Set<String> = []
    private var scanContinuation: CheckedContinuation<String?, Never>?

    init(store: ComputerStore = ComputerStore(store: Shared.keychain),
         client: PairClient = PairClient(transport: URLSessionTransport.shared),
         reach: ReachModel? = nil, lock: LockController? = nil, relay: PhoneRelay? = nil) {
        self.store = store
        self.client = client
        self.shell = WebShell()
        self.reach = reach ?? ReachModel()
        self.lock = lock ?? LockController()
        self.relay = relay ?? PhoneRelay(store: store.store, prefix: store.prefix)
        self.follow = FollowController(relay: self.relay, client: client)
        shell.host = self
        follow.reach = { [weak self] id in await self?.reachFor(id) }
        speech.onWords = { [weak self] text, final in
            self?.shell.emit(type: "speech", payload: ["text": text, "final": final])
        }
        self.relay.tell = { [weak self] id, word in await self?.tellComputer(id, word) ?? .notTold }
        self.relay.onSignedOut = { [weak self] id in
            Task { @MainActor in
                if let c = self?.computers.first(where: { $0.id == id }) { self?.signedOutFromComputer(c) }
            }
        }
    }

    var current: Computer? { computers.first { $0.id == currentID } }

    var allowedOrigins: [Origin] { computers.flatMap(\.usableOrigins) }

    private var started = false

    func start() {
        guard !started else { return }
        started = true
        firstLaunchCheck()
        attachNotifications()
        computers = store.all()
        currentID = store.currentID.flatMap { id in computers.contains { $0.id == id } ? id : nil }
            ?? computers.last?.id
        lock.hasComputers = { [weak self] in !(self?.computers.isEmpty ?? true) }
        if current != nil {
            // Behind the lock nothing of the computer is fetched or drawn:
            // the page loads once it is unlocked.
            pageLoading = true
            screen = .web
        }
        lock.launched { [weak self] in
            guard let self else { return }
            if let c = self.current {
                Task { await self.open(c, launching: true) }
            } else if self.screen != .demo {
                self.screen = .pair(adding: false)
            }
        }
        startWatch()
        startGlance()
        simulatorArguments()
        Task {
            await relay.launch()
            await NotificationHub.shared.registerIfAllowed()
        }
    }

    /// Reads the paired computers again from the Keychain.
    func reloadComputers() { computers = store.all() }

    /// How long one address gets to answer the signed hello when opening.
    static let helloTimeout: TimeInterval = 5

    func forgetProof(_ computerID: String) {
        proven = proven.filter { !$0.hasPrefix(computerID + "|") }
    }

    /// What a person's hands do on a real iPhone, for a debug build in the
    /// simulator only (it has no camera, and nothing can tap): the launch
    /// arguments `-MFSimulatedScan <code>` (one scan of a code, on a fresh
    /// install) and `-MFOpenComputers YES` (open the Computers sheet).
    private func simulatorArguments() {
        #if DEBUG && targetEnvironment(simulator)
        let args = UserDefaults.standard
        if computers.isEmpty, let code = args.string(forKey: "MFSimulatedScan") {
            Task {
                try? await Task.sleep(nanoseconds: 1_500_000_000)
                scanned(code)
            }
        }
        if computers.isEmpty, args.string(forKey: "MFOpenDemo") != nil {  // YES, or "stack"
            screen = .demo
        }
        // T-156: `-MFSimulatedAdd <code>` scans one more computer;
        // `-MFHoldText <words>` types them into the Can't reach screen's
        // Dispatch box; `-MFNotificationsNotNow YES` presses Not now.
        if !computers.isEmpty, let code = args.string(forKey: "MFSimulatedAdd") {
            Task {
                try? await Task.sleep(nanoseconds: 3_000_000_000)
                scanned(code)
            }
        }
        if let words = args.string(forKey: "MFHoldText") {
            Task {
                for _ in 0..<120 {
                    if case .unreachable(let id) = screen, let c = computers.first(where: { $0.id == id }) {
                        try? await Task.sleep(nanoseconds: 1_000_000_000)
                        hold(words, for: c)
                        if args.bool(forKey: "MFOpenLastSeen") {
                            // `-MFOpenLastSeen YES`: then open the last-seen view.
                            try? await Task.sleep(nanoseconds: 8_000_000_000)
                            reach.showingLastSeen = true
                        }
                        return
                    }
                    try? await Task.sleep(nanoseconds: 1_000_000_000)
                }
            }
        }
        // `-MFShowNotificationsScreen YES`: first launch's screen 2 for the
        // computer showing (a computer without the notification contract
        // skips it, so this is the only way to look at it before T-151 ships).
        if args.bool(forKey: "MFShowNotificationsScreen") {
            Task {
                for _ in 0..<60 {
                    if screen == .web, !pageLoading, let c = current {
                        screen = .notifications(name: c.name)
                        return
                    }
                    try? await Task.sleep(nanoseconds: 500_000_000)
                }
            }
        }
        if args.bool(forKey: "MFNotificationsNotNow") {
            Task {
                for _ in 0..<60 {
                    if case .notifications = screen {
                        try? await Task.sleep(nanoseconds: 4_000_000_000)
                        finishNotifications(turnOn: false)
                        return
                    }
                    try? await Task.sleep(nanoseconds: 500_000_000)
                }
            }
        }
        if args.bool(forKey: "MFOpenComputers"), !computers.isEmpty {
            Task {
                try? await Task.sleep(nanoseconds: 3_000_000_000)
                showingComputers = true
            }
        }
        #endif
    }

    // MARK: Pairing

    func scanned(_ text: String) { pair(text, source: .scan) }
    func pasted(_ text: String) { pair(text, source: .paste) }

    func addComputer() {
        showingComputers = false
        screen = .pair(adding: !computers.isEmpty)
    }

    func cancelAdding() {
        if let c = current { screen = .web; if shell.current == nil { Task { await open(c) } } }
        else { screen = .pair(adding: false) }
    }

    /// *Try a demo flock*: the bundled demo, no computer and no network.
    func openDemo() {
        showingPaste = false
        screen = .demo
    }

    func leaveDemo() {
        if let c = current { Task { await open(c) } } else { screen = .pair(adding: false) }
    }

    /// A `mindflock://` link (`AppLink`). None answers, sends or pairs by
    /// itself: each opens a screen where the person presses, and only once
    /// the app is unlocked.
    func handle(url: URL) {
        guard let link = AppLink.parse(url) else { return }
        switch link {
        case .pair:
            // A link always asks first (research/round-5-iphone.md §3 item 11).
            switch PairLink.parse(url.absoluteString, source: .link) {
            case .success(let link): linkToConfirm = LinkToConfirm(link: link)
            case .failure(let f): show(PairFailure.from(f))
            }
        case .computers:
            if !computers.isEmpty { showingComputers = true }
        case .session, .needsYou, .dispatch, .home, .project:
            lock.whenUnlocked { [weak self] in self?.openLink(link) }
        }
    }

    func quickAction(_ type: String) {
        if type == "computers", !computers.isEmpty { showingComputers = true }
    }

    func pair(_ text: String, source: PairSource) {
        switch PairLink.parse(text, source: source) {
        case .success(let link): Task { await run(link) }
        case .failure(let f): show(PairFailure.from(f))
        }
    }

    func run(_ link: PairLink) async {
        showingPaste = false
        linkToConfirm = nil
        screen = .pairing(host: link.origin.host)
        do {
            let uid: Data
            do { uid = try PhoneUID.get(store: store.store, prefix: store.prefix) }
            catch { link.pushSecret?.erase(); throw PairFailure.keychainLocked }
            let flow = PairingFlow(client: client, deviceName: UIDevice.current.name, phoneUID: uid)
            let outcome = try await flow.run(link)
            let proven = await provesIdentity(outcome.computer, at: link.origin)
            try store.save(outcome.computer, secrets: outcome.secrets)
            if proven { await retireEarlierPairings(of: outcome.computer) }
            computers = store.all()
            select(outcome.computer.id)
            let newID = outcome.computer.id
            if let why = outcome.noPushReason { relay.owesNoPush(newID, reason: why) }
            Task { [relay] in
                await relay.register(newID)
                await relay.contactComputer(newID)
            }
            Log.pairing.info("paired with \(outcome.computer.name, privacy: .private)")
            if let note = outcome.pushNote {
                // Say once what is off, then carry on to Needs you by itself.
                screen = .connected(name: outcome.computer.name, note: note)
                let id = outcome.computer.id
                Task {
                    try? await Task.sleep(nanoseconds: 4_000_000_000)
                    if case .connected = screen, currentID == id, let c = current { await open(c) }
                }
            } else if await FirstLaunch.asksForNotifications() {
                // First launch, screen 2: the preview of a real notification.
                screen = .notifications(name: outcome.computer.name)
            } else {
                await open(outcome.computer)
            }
        } catch let f as PairFailure {
            show(f, link: link)
        } catch {
            show(PairFailure.badAnswer, link: link)
        }
    }

    /// One pairing per computer (relay/CONTRACT.md §2.9): a new pairing with
    /// a computer whose signed hello proved it is that computer retires every
    /// older one: its keys go now, it never registers again, its sender token
    /// is kept only to unregister until the relay answers 200, and its
    /// sign-in is handed back. Without that proof nothing is retired: a
    /// fingerprint is public, so a made-up code could name another computer.
    private func retireEarlierPairings(of new: Computer) async {
        for old in computers where old.id != new.id && Self.sameComputer(old, new) {
            await relay.retire(old.id)
            await revoke(old)
            store.remove(id: old.id)
            forgetProof(old.id)
            reach.forget(old.id)
        }
    }

    /// Whether the computer just paired signed a hello for the address the
    /// code was scanned at, listing that address among its own https ones.
    func provesIdentity(_ c: Computer, at origin: Origin) async -> Bool {
        guard let keyText = c.identityKey, let key = Data(base64Encoded: keyText) else { return false }
        let nonce = HelloCheck.newNonce()
        guard let a = try? await client.hello(origin: origin, nonce: nonce, timeout: Self.helloTimeout),
              a.status == 200,
              let signed = HelloCheck.verify(a.json, expectedHost: origin.hostHeader, nonce: nonce, identityKey: key)
        else { return false }
        return signed.contains(origin) || (origin.isLoopback && Computer.loopbackAllowed)
    }

    static func sameComputer(_ a: Computer, _ b: Computer) -> Bool {
        if let fa = a.fingerprint ?? a.identityKey.flatMap({ Data(base64Encoded: $0) }).map(HelloCheck.fingerprint),
           let fb = b.fingerprint ?? b.identityKey.flatMap({ Data(base64Encoded: $0) }).map(HelloCheck.fingerprint) {
            return fa == fb
        }
        return a.pairedOrigin == b.pairedOrigin
    }

    private func show(_ f: PairFailure, link: PairLink? = nil) {
        var buttons: [Message.Button] = []
        if f.canTryAgain, let link {
            buttons.append(.init(label: "Try again", primary: true) { [weak self] in
                Task { await self?.run(link) }
            })
        }
        if case .unreachable(_, true) = f, let url = URL(string: "https://tailscale.com/download/ios") {
            buttons.append(.init(label: "Get Tailscale") { UIApplication.shared.open(url) })
        }
        buttons.append(.init(label: "Scan again", primary: buttons.isEmpty) { [weak self] in
            guard let self else { return }
            self.screen = .pair(adding: !self.computers.isEmpty)
        })
        if !computers.isEmpty {
            buttons.append(.init(label: "Computers") { [weak self] in self?.showingComputers = true })
        }
        screen = .message(Message(title: f.title, body: f.body, buttons: buttons))
    }

    // MARK: Showing a computer

    func select(_ id: String) {
        currentID = id
        store.currentID = id
        shownChanged(id)
    }

    func switchTo(_ id: String) {
        showingComputers = false
        guard let c = computers.first(where: { $0.id == id }) else { return }
        Task { await open(c) }
    }

    /// Shows a computer's page. `launching`: the app just started, and when
    /// this computer doesn't answer but another paired one does, the app
    /// switches by itself and says so in one line.
    func open(_ c: Computer, launching: Bool = false, path: String? = nil,
              from file: StaticString = #fileID, line: UInt = #line) async {
        select(c.id)
        guard let secrets = store.secrets(for: c.id) else {
            screen = .message(Message(
                title: "This iPhone can't read its sign-in for \(c.name)",
                body: "Unlock this iPhone and try again. If it keeps happening, scan the computer's code again.",
                buttons: [.init(label: "Try again", primary: true) { [weak self] in
                    Task { await self?.open(c) }
                }]))
            return
        }
        Log.web.info("page: loading \(path.map { $0.contains("#") ? "with a fragment" : "a path" } ?? "the start", privacy: .public) (launching: \(launching, privacy: .public), from \(String(describing: file), privacy: .public):\(line, privacy: .public))")
        reach.stalledAt = nil  // loading afresh: no held page to put back
        pageLoading = true
        screen = .web
        do {
            let origin = try await verifiedOrigin(c)
            let fresh = computers.first { $0.id == c.id } ?? c
            shell.caps = .forShowing(speech: SpeechListener.available, follow: FollowController.available(for: fresh))
            try await shell.show(.init(
                origin: origin, cookieName: fresh.cookieName, credential: secrets.credential,
                allowed: allowedOrigins,
                computer: ["name": fresh.name, "computers": computers.count],
                path: path ?? "/m"))
            opened(fresh, at: origin)
        } catch let u as Unreached {
            if launching, u.state != .signedOut {
                for other in computers.reversed() where other.id != c.id {
                    if (try? await verifiedOrigin(other)) != nil {
                        reach.say("\(c.name) is not answering. Showing \(other.name).")
                        await open(other)
                        return
                    }
                }
            }
            showUnreachable(c, u.state)
        } catch {
            // The web view's own locks couldn't be set (content rules, cookie):
            // nothing loads, by design.
            pageLoading = false
            screen = .message(Message(
                title: "This iPhone couldn't open \(c.name)",
                body: "The app couldn't set up the page safely, so it loaded nothing. Try again.",
                buttons: [.init(label: "Try again", primary: true) { [weak self] in
                    Task { await self?.open(c) }
                }, .init(label: "Computers") { [weak self] in self?.showingComputers = true }]))
        }
    }

    /// The address to send this computer's credential to, proven first: the
    /// computer's identity must sign a hello for this host that lists it as
    /// one of its own https addresses (notes/iphone-spikes.md, "For the app").
    /// When none proves itself, throws `Unreached` with the reason the
    /// evidence gives (`Diagnosis`).
    func verifiedOrigin(_ c: Computer, silent: Origin? = nil) async throws -> Origin {
        var candidates = c.usableOrigins
        if candidates.isEmpty {
            // Learn https addresses from a signed hello at a known address.
            // Hello carries no credential, so any of them may be asked.
            await learnAddresses(c)
            candidates = computers.first { $0.id == c.id }?.usableOrigins ?? []
        }
        guard !candidates.isEmpty else { throw Unreached(state: .noHTTPS) }
        guard let keyText = c.identityKey, let key = Data(base64Encoded: keyText) else {
            // A computer with no identity: unpinned, https (or simulator loopback) only.
            return candidates[0]
        }
        var attempts: [Attempt] = []
        for origin in candidates {
            // An address that just went silent (the watch saw it) isn't asked again.
            if origin == silent { attempts.append(.unreachable); continue }
            let tag = c.id + "|" + origin.string
            if proven.contains(tag) { return origin }
            let nonce = HelloCheck.newNonce()
            do {
                // Short: a computer that is asleep never answers, and the
                // Can't reach screen is due 10 s after the last answer.
                let a = try await client.hello(origin: origin, nonce: nonce, timeout: Self.helloTimeout)
                if a.status == 404 {
                    attempts.append(.noHello(version: await remoteVersion(origin)))
                    continue
                }
                guard a.status == 200 else { attempts.append(.odd); continue }
                guard let signed = HelloCheck.verify(a.json, expectedHost: origin.hostHeader, nonce: nonce, identityKey: key)
                else { attempts.append(.notProven); continue }
                // The simulator's loopback is never in the computer's list.
                guard signed.contains(origin) || (origin.isLoopback && Computer.loopbackAllowed) else {
                    attempts.append(.notProven)
                    continue
                }
                if signed != c.httpsOrigins, var updated = computers.first(where: { $0.id == c.id }) {
                    updated.httpsOrigins = signed
                    try? store.update(updated)
                    computers = store.all()
                }
                proven.insert(tag)
                return origin
            } catch {
                attempts.append(Diagnosis.attempt(for: error))
            }
        }
        throw Unreached(state: Diagnosis.diagnose(origins: candidates, attempts: attempts,
                                                  network: reach.network.evidence) ?? .unsure)
    }

    private func learnAddresses(_ c: Computer) async {
        guard let keyText = c.identityKey, let key = Data(base64Encoded: keyText) else { return }
        for origin in [c.pairedOrigin] + c.plainOrigins {
            let nonce = HelloCheck.newNonce()
            guard let a = try? await client.hello(origin: origin, nonce: nonce), a.status == 200,
                  let signed = HelloCheck.verify(a.json, expectedHost: origin.hostHeader, nonce: nonce, identityKey: key),
                  !signed.isEmpty, var updated = computers.first(where: { $0.id == c.id })
            else { continue }
            updated.httpsOrigins = signed
            try? store.update(updated)
            computers = store.all()
            return
        }
    }

    // MARK: Signing out

    /// Signs this iPhone out of one computer: on the computer when it answers,
    /// and here always. Returns a line to show when the computer didn't answer.
    @discardableResult
    func signOut(_ c: Computer) async -> String? {
        let reached = await revoke(c)
        // Final: the relay registration is deleted (again until 200), and this
        // pairing never registers again (relay/CONTRACT.md §4.2).
        await relay.remove(c.id)
        forget(c.id)
        return reached ? nil
            : "Signed out on this iPhone. \(c.name) didn't answer, so sign this iPhone out there too, in Settings, Your phone."
    }

    /// Hands the sign-in back to the computer, over a proven address only.
    @discardableResult
    private func revoke(_ c: Computer) async -> Bool {
        guard let secrets = store.secrets(for: c.id),
              let origin = try? await verifiedOrigin(c),
              let a = try? await client.revoke(origin: origin, phoneID: c.phoneID, credential: secrets.credential)
        else { return false }
        return a.status == 200
    }

    /// Deletes one computer from this iPhone and, when it was showing, moves
    /// on to another (or to the scan screen).
    func forget(_ id: String, moveOn: Bool = true) {
        let wasCurrent = id == currentID
        store.remove(id: id)
        computers = store.all()
        forgetProof(id)
        reach.forget(id)
        forgetGlance(id)
        guard wasCurrent else { return }
        guard moveOn else {
            currentID = nil
            Task { await shell.clear() }
            return
        }
        if let next = computers.last {
            Task { await open(next) }
        } else {
            currentID = nil
            Task { await shell.clear() }
            showingComputers = false
            screen = .pair(adding: false)
        }
    }

    // MARK: The bridge's scanner

    func finishScan(_ text: String?) {
        scanning = false
        scanContinuation?.resume(returning: text)
        scanContinuation = nil
    }
}

extension AppModel: WebShellHost {
    func webShell(switchTo origin: Origin) {
        guard let c = computers.first(where: { $0.usableOrigins.contains(origin) }) else { return }
        Log.web.info("page: went to another paired address (same computer: \(c.id == self.currentID, privacy: .public))")
        Task { await open(c) }
    }

    func webShellOpenComputers() { showingComputers = true }

    func webShellScan() async -> String? {
        scanContinuation?.resume(returning: nil)
        return await withCheckedContinuation { cont in
            scanContinuation = cont
            scanning = true
        }
    }

    func webShellScanned(pairCode: String) {
        // After the scanner closes, so the pairing screen can show.
        Task { @MainActor in
            try? await Task.sleep(nanoseconds: 400_000_000)
            pair(pairCode, source: .scan)
        }
    }

    func webShellFinishedLoading() { pageLoading = false }

    func webShellFailed(_ error: Error) {
        guard let c = current, screen == .web else { pageLoading = false; return }
        Task {
            forgetProof(c.id)
            do {
                _ = try await verifiedOrigin(c)
                // The computer proves itself but its page didn't load.
                showUnreachable(c, .unsure)
            } catch let u as Unreached {
                showUnreachable(c, u.state)
            } catch {
                showUnreachable(c, .unsure)
            }
        }
    }

    func webShellUnauthorized() {
        guard let c = current, let secrets = store.secrets(for: c.id), let origin = shell.current else { return }
        Task {
            guard (try? await client.signedOut(origin: origin, credential: secrets.credential)) == true else { return }
            // Signed out from the computer: the sign-in is useless, delete it now.
            signedOutFromComputer(c)
        }
    }
}
