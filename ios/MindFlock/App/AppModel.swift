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
        case web
        case message(Message)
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
    /// Computer id + origin pairs whose hello was verified since launch.
    private var proven: Set<String> = []
    private var scanContinuation: CheckedContinuation<String?, Never>?

    init(store: ComputerStore = ComputerStore(store: KeychainStore()),
         client: PairClient = PairClient(transport: URLSessionTransport.shared)) {
        self.store = store
        self.client = client
        self.shell = WebShell()
        shell.host = self
    }

    var current: Computer? { computers.first { $0.id == currentID } }

    var allowedOrigins: [Origin] { computers.flatMap(\.usableOrigins) }

    private var started = false

    func start() {
        guard !started else { return }
        started = true
        computers = store.all()
        currentID = store.currentID.flatMap { id in computers.contains { $0.id == id } ? id : nil }
            ?? computers.last?.id
        if let c = current {
            Task { await open(c) }
        } else {
            screen = .pair(adding: false)
        }
        simulatorArguments()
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

    func handle(url: URL) {
        guard url.scheme?.lowercased() == "mindflock" else { return }
        switch url.host?.lowercased() {
        case "pair":
            // A link always asks first (research/round-5-iphone.md §3 item 11).
            switch PairLink.parse(url.absoluteString, source: .link) {
            case .success(let link): linkToConfirm = LinkToConfirm(link: link)
            case .failure(let f): show(PairFailure.from(f))
            }
        case "computers":
            if !computers.isEmpty { showingComputers = true }
        default:
            break  // session, needs-you, dispatch: T-158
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
        let flow = PairingFlow(client: client, deviceName: UIDevice.current.name)
        do {
            let outcome = try await flow.run(link)
            await replaceEarlierPairings(of: outcome.computer)
            try store.save(outcome.computer, secrets: outcome.secrets)
            computers = store.all()
            select(outcome.computer.id)
            Log.pairing.info("paired with \(outcome.computer.name, privacy: .private)")
            if let note = outcome.pushNote {
                // Say once what is off, then carry on to Needs you by itself.
                screen = .connected(name: outcome.computer.name, note: note)
                let id = outcome.computer.id
                Task {
                    try? await Task.sleep(nanoseconds: 4_000_000_000)
                    if case .connected = screen, currentID == id, let c = current { await open(c) }
                }
            } else {
                await open(outcome.computer)
            }
        } catch let f as PairFailure {
            show(f, link: link)
        } catch {
            show(PairFailure.badAnswer, link: link)
        }
    }

    /// One pairing per computer: a new scan of the same computer replaces the
    /// old one, whose sign-in is handed back.
    private func replaceEarlierPairings(of new: Computer) async {
        for old in computers where Self.sameComputer(old, new) {
            await revoke(old)
            store.remove(id: old.id)
        }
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

    enum OpenFailure: Error {
        case noHTTPS
        case notProven
        case unreachable
    }

    func select(_ id: String) {
        currentID = id
        store.currentID = id
    }

    func switchTo(_ id: String) {
        showingComputers = false
        guard let c = computers.first(where: { $0.id == id }) else { return }
        Task { await open(c) }
    }

    func open(_ c: Computer) async {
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
        pageLoading = true
        screen = .web
        do {
            let origin = try await verifiedOrigin(c)
            let fresh = computers.first { $0.id == c.id } ?? c
            try await shell.show(.init(
                origin: origin, cookieName: fresh.cookieName, credential: secrets.credential,
                allowed: allowedOrigins,
                computer: ["name": fresh.name, "computers": computers.count]))
        } catch {
            pageLoading = false
            screen = .message(openMessage(error, c))
        }
    }

    private func openMessage(_ error: Error, _ c: Computer) -> Message {
        let tryAgain = Message.Button(label: "Try again", primary: true) { [weak self] in
            Task { await self?.open(c) }
        }
        let others = Message.Button(label: "Computers") { [weak self] in self?.showingComputers = true }
        switch error {
        case OpenFailure.noHTTPS:
            return Message(title: "\(c.name) isn't reachable over https yet",
                           body: "Turn on Make reachable on your computer (Settings, Your computers) so this iPhone can reach it over https.",
                           buttons: [tryAgain, others])
        case OpenFailure.notProven:
            return Message(title: "This address didn't prove it is \(c.name)",
                           body: "This iPhone didn't send its sign-in there. Check you're on your own network, then try again.",
                           buttons: [tryAgain, others])
        default:
            return Message(title: "Can't reach \(c.name)",
                           body: c.usableOrigins.contains(where: \.isTailnet)
                               ? "It may be asleep, or this iPhone is off its network. Away from home this iPhone needs Tailscale, signed in to the same account."
                               : "It may be asleep, or this iPhone is off its network.",
                           buttons: [tryAgain, others])
        }
    }

    /// The address to send this computer's credential to, proven first: the
    /// computer's identity must sign a hello for this host that lists it as
    /// one of its own https addresses (notes/iphone-spikes.md, "For the app").
    func verifiedOrigin(_ c: Computer) async throws -> Origin {
        var candidates = c.usableOrigins
        if candidates.isEmpty {
            // Learn https addresses from a signed hello at a known address.
            // Hello carries no credential, so any of them may be asked.
            await learnAddresses(c)
            candidates = computers.first { $0.id == c.id }?.usableOrigins ?? []
        }
        guard !candidates.isEmpty else { throw OpenFailure.noHTTPS }
        guard let keyText = c.identityKey, let key = Data(base64Encoded: keyText) else {
            // A computer with no identity: unpinned, https (or simulator loopback) only.
            return candidates[0]
        }
        var lastError: Error = OpenFailure.unreachable
        for origin in candidates {
            let tag = c.id + "|" + origin.string
            if proven.contains(tag) { return origin }
            let nonce = HelloCheck.newNonce()
            do {
                let a = try await client.hello(origin: origin, nonce: nonce)
                guard a.status == 200,
                      let signed = HelloCheck.verify(a.json, expectedHost: origin.hostHeader, nonce: nonce, identityKey: key)
                else { lastError = OpenFailure.notProven; continue }
                // The simulator's loopback is never in the computer's list.
                guard signed.contains(origin) || (origin.isLoopback && Computer.loopbackAllowed) else {
                    lastError = OpenFailure.notProven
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
                lastError = OpenFailure.unreachable
            }
        }
        throw lastError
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
    private func forget(_ id: String, moveOn: Bool = true) {
        let wasCurrent = id == currentID
        store.remove(id: id)
        computers = store.all()
        proven = proven.filter { !$0.hasPrefix(id + "|") }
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
        pageLoading = false
        guard let c = current, screen == .web else { return }
        screen = .message(openMessage(OpenFailure.unreachable, c))
    }

    func webShellUnauthorized() {
        guard let c = current, let secrets = store.secrets(for: c.id), let origin = shell.current else { return }
        Task {
            guard (try? await client.signedOut(origin: origin, credential: secrets.credential)) == true else { return }
            // Signed out from the computer: the sign-in is useless, delete it now.
            let name = c.name
            forget(c.id, moveOn: false)
            var buttons: [Message.Button] = [.init(label: "Scan a code", primary: true) { [weak self] in
                guard let self else { return }
                self.screen = .pair(adding: !self.computers.isEmpty)
            }]
            if !computers.isEmpty {
                buttons.append(.init(label: "Computers") { [weak self] in self?.showingComputers = true })
            }
            screen = .message(Message(
                title: "This iPhone was signed out of \(name) from the computer",
                body: "Scan its code to connect again.", buttons: buttons))
        }
    }
}
