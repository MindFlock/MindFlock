import CryptoKit
import UserNotifications
import XCTest
@testable import MindFlock

/// A computer taking answers (`POST /api/decisions/{id}/{op}`, routes/decisions.py)
/// behind a hello signed by its identity.
final class FakeDecisions: HTTPTransport {
    let identity = Curve25519.Signing.PrivateKey()
    let origin = Origin("https://ethan-laptop.tail1234.ts.net")!
    var answerStatus = 200
    var answerJSON: [String: Any] = ["ok": true, "id": "c_1", "op": "yes", "steps": [], "effect": "", "outcome": ""]
    var answerFails: URLError?
    var helloFails: URLError?
    private(set) var answers: [(URLRequest, [String: Any])] = []

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let url = request.url!
        if url.path == "/api/mobile/hello" {
            if let helloFails { throw helloFails }
            let nonce = URLComponents(url: url, resolvingAgainstBaseURL: false)!.queryItems!.first { $0.name == "nonce" }!.value!
            let list = [origin.string]
            let sig = try identity.signature(for: HelloCheck.message(host: origin.hostHeader, nonce: nonce, https: list))
            return try FakeComputer.json(["v": 2, "nonce": nonce, "addresses": list, "sig": sig.base64EncodedString()], request, 200)
        }
        let body = (request.httpBody.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]) ?? [:]
        answers.append((request, body))
        if let answerFails { throw answerFails }
        return try FakeComputer.json(answerJSON, request, answerStatus)
    }

    var computer: Computer {
        let pub = identity.publicKey.rawRepresentation
        return Computer(id: "p-laptop", name: "ethan-laptop", phoneID: "ph_1", phoneName: "iPhone", pairedOrigin: origin,
                        httpsOrigins: [origin], plainOrigins: [], fingerprint: HelloCheck.fingerprint(of: pub),
                        identityKey: pub.base64EncodedString(), tlsKeySHA256: nil, cookieName: "mf_auth_0123456789ab",
                        canType: true, push: .ready, pairedAt: Date(timeIntervalSince1970: 1_800_000_000))
    }
}

/// An answer pressed on a notification reaches the computer once, and the
/// notification says what came of it, never "sent" when it did not arrive.
final class AnswerSenderTests: XCTestCase {
    var folder: URL!
    var net: FakeDecisions!
    var store: ComputerStore!
    var sender: AnswerSender!

    override func setUp() async throws {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent("answers-" + UUID().uuidString)
        net = FakeDecisions()
        store = ComputerStore(store: MemoryStore(), prefix: "t157", defaults: UserDefaults(suiteName: "t157-" + UUID().uuidString)!)
        try store.save(net.computer, secrets: ComputerSecrets(credential: "mfp_cred", push: nil))
        sender = AnswerSender(store: store, client: PairClient(transport: net), folder: folder)
        sender.allowLoopback = false
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    let info = ["pairing": "p-laptop", "card": "c_1", "kind": "k-stop", "computer": "ethan-laptop",
                "yes": "yes", "yesLabel": "All good", "no": "no", "noLabel": "Not quite…", "session": "docs-refresh"]

    func yes() -> NotificationAnswer { NotificationAnswer(info: info, yes: true, reply: nil)! }
    func no(_ text: String) -> NotificationAnswer { NotificationAnswer(info: info, yes: false, reply: text)! }

    /// 'All good' from the notification: one POST to the card's yes, with the
    /// phone's own sign-in, to the address the computer just signed.
    func testYesGoesToTheCardsYesOnce() async throws {
        let out = await sender.answer(yes())
        XCTAssertEqual(out, .sent("Sent to ethan-laptop: All good"))
        XCTAssertEqual(net.answers.count, 1)
        let (req, body) = try XCTUnwrap(net.answers.first)
        XCTAssertEqual(req.url?.absoluteString, "https://ethan-laptop.tail1234.ts.net/api/decisions/c_1/yes")
        XCTAssertEqual(req.httpMethod, "POST")
        XCTAssertEqual(req.value(forHTTPHeaderField: "Authorization"), "Bearer mfp_cred")
        XCTAssertTrue(body.isEmpty)
        // Pressed again (or iOS hands the action over again): nothing is sent.
        let again = await sender.answer(yes())
        XCTAssertEqual(again, .already("Sent to ethan-laptop: All good"))
        XCTAssertFalse(again.wasSent)
        XCTAssertEqual(net.answers.count, 1)
    }

    /// 'Not quite…' sends the typed note.
    func testNoSendsTheTypedNote() async throws {
        net.answerJSON["outcome"] = "Sent back to docs-refresh"
        let out = await sender.answer(no("Keep the old heading"))
        XCTAssertEqual(out, .sent("Sent back to docs-refresh"))
        let (req, body) = try XCTUnwrap(net.answers.first)
        XCTAssertEqual(req.url?.path, "/api/decisions/c_1/no")
        XCTAssertEqual(body["note"] as? String, "Keep the old heading")
    }

    func testAnEmptyNoteIsNotSent() async {
        let out = await sender.answer(no("  \n"))
        XCTAssertEqual(out, .notSent("Your note was empty, so nothing was sent."))
        XCTAssertTrue(net.answers.isEmpty)
    }

    /// The computer can't be reached: "Couldn't reach ethan-laptop. Your
    /// answer was not sent." Never shown as sent, and it can be answered again.
    func testCouldNotReach() async {
        net.helloFails = URLError(.cannotConnectToHost)
        let out = await sender.answer(yes())
        XCTAssertEqual(out, .notSent("Couldn't reach ethan-laptop. Your answer was not sent."))
        XCTAssertFalse(out.wasSent)
        XCTAssertTrue(net.answers.isEmpty)
        net.helloFails = nil
        net.answerFails = URLError(.cannotConnectToHost)
        do { let got = await sender.answer(yes()); XCTAssertEqual(got, .notSent("Couldn't reach ethan-laptop. Your answer was not sent.")) }
        net.answerFails = nil
        do { let got = await sender.answer(yes()); XCTAssertEqual(got, .sent("Sent to ethan-laptop: All good"), "not sent, so it may go now") }
    }

    /// No answer came back: it may have arrived, so it is neither called sent
    /// nor sent again.
    func testNoWordBackIsNeitherSentNorSentAgain() async {
        net.answerFails = URLError(.timedOut)
        let out = await sender.answer(yes())
        XCTAssertEqual(out, .unknown(AnswerOutcome.noWordBack("ethan-laptop")))
        XCTAssertFalse(out.wasSent)
        net.answerFails = nil
        let again = await sender.answer(yes())
        XCTAssertEqual(again, .already(AnswerOutcome.noWordBack("ethan-laptop")))
        XCTAssertEqual(net.answers.count, 1)
    }

    func testTheComputersRefusalsAreNotSent() async {
        net.answerStatus = 404; net.answerJSON = ["error": "gone", "code": "gone"]
        do { let got = await sender.answer(yes()); XCTAssertEqual(got, .notSent(AnswerOutcome.gone("ethan-laptop"))) }
        net.answerStatus = 400; net.answerJSON = ["error": "A No needs a note."]
        do {
            let got = await sender.answer(yes())
            XCTAssertEqual(got, .notSent("ethan-laptop didn't take this answer: A No needs a note. Your answer was not sent."))
        }
        net.answerStatus = 401; net.answerJSON = ["error": "This iPhone was signed out", "signed_out": true]
        do { let got = await sender.answer(yes()); XCTAssertEqual(got, .notSent(AnswerOutcome.signedOut("ethan-laptop"))) }
    }

    /// A Keychain that can't be read yet (before the first unlock after a
    /// restart): not sent, and it says so.
    func testASignInThatCannotBeReadIsNotSent() async {
        let locked = ComputerStore(store: LockedAfterRecord(base: store.store), prefix: "t157",
                                   defaults: UserDefaults(suiteName: "t157-" + UUID().uuidString)!)
        let s = AnswerSender(store: locked, client: PairClient(transport: net), folder: folder)
        do { let got = await s.answer(yes()); XCTAssertEqual(got, .notSent(AnswerOutcome.noSignIn("ethan-laptop"))) }
        XCTAssertTrue(net.answers.isEmpty)
    }

    /// A credential never goes to an address the computer did not sign.
    func testNoSignInToAnUnprovenAddress() async throws {
        var c = net.computer
        c.httpsOrigins = [Origin("https://elsewhere.example")!]
        try store.update(c)
        do { let got = await sender.answer(yes()); XCTAssertEqual(got, .notSent("Couldn't reach ethan-laptop. Your answer was not sent.")) }
        XCTAssertTrue(net.answers.isEmpty)
    }

    /// The notification after an answer: the outcome, no buttons.
    func testTheOutcomeReplacesTheNotification() {
        let original = UNMutableNotificationContent()
        original.title = "docs-refresh"
        original.body = "Step 3 of 5 is done"
        original.categoryIdentifier = "k-stop.abc"
        let failed = NotificationHub.outcomeContent(.notSent(AnswerOutcome.couldNotReach("ethan-laptop")),
                                                    original: original, info: info)
        XCTAssertEqual(failed.body, "Couldn't reach ethan-laptop. Your answer was not sent.")
        XCTAssertEqual(failed.title, "docs-refresh")
        XCTAssertEqual(failed.categoryIdentifier, "", "no answer buttons on the outcome")
        XCTAssertEqual((failed.userInfo["mf"] as? [String: String])?["outcome"], "not-sent")
        let sent = NotificationHub.outcomeContent(.sent("PR #412 opened into main"), original: original, info: info)
        XCTAssertEqual(sent.body, "PR #412 opened into main")
        XCTAssertEqual((sent.userInfo["mf"] as? [String: String])?["outcome"], "sent")
        let unknown = NotificationHub.outcomeContent(.unknown(AnswerOutcome.noWordBack("ethan-laptop")), original: original, info: info)
        XCTAssertFalse(unknown.body.contains("Sent"))
    }
}

/// Records readable, credentials not (as before the first unlock).
final class LockedAfterRecord: SecretStore {
    let base: SecretStore
    init(base: SecretStore) { self.base = base }
    func read(service: String, account: String) throws -> Data? {
        if service.hasSuffix(".credential") { throw KeychainError(status: errSecInteractionNotAllowed) }
        return try base.read(service: service, account: account)
    }
    func write(_ data: Data, service: String, account: String) throws { try base.write(data, service: service, account: account) }
    func delete(service: String, account: String) throws { try base.delete(service: service, account: account) }
    func accounts(service: String) throws -> [String] { try base.accounts(service: service) }
}

/// One pairing per computer (relay/CONTRACT.md §2.9): a new pairing retires
/// the older one only when the computer's signed hello proves it.
@MainActor
final class RetireTests: XCTestCase {
    var folder: URL!

    override func setUp() {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent("retire-" + UUID().uuidString)
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    func model(_ net: FakeComputer, _ relayNet: FakeRelay) -> AppModel {
        let defaults = UserDefaults(suiteName: "t157-" + UUID().uuidString)!
        let store = ComputerStore(store: MemoryStore(), prefix: "t157", defaults: defaults)
        let relay = PhoneRelay(base: URL(string: "https://relay.test")!, transport: relayNet, store: store.store,
                               prefix: "t157", folder: folder, env: "production")
        relay.retryInProcess = false
        let m = AppModel(store: store, client: PairClient(transport: net),
                         reach: ReachModel(network: FakeProbe(.init(pathUp: true, tailnetUp: true)),
                                           lastReached: LastReached(defaults: defaults),
                                           snapshots: SnapshotStore(folder: folder), outbox: HeldDispatch(folder: folder)),
                         lock: LockController(defaults: defaults, auth: FakeAuth()), relay: relay)
        return m
    }

    func scan(_ net: FakeComputer) -> PairLink {
        let secret = String(repeating: "5a", count: 32)
        net.pushSecret = Data(hex: secret)
        return try! PairLink.parse("https://ethan-laptop.tail1234.ts.net/pair#AbCdEfGhIjKlMnOpQrStUvWxYz012345.\(net.fingerprint).\(secret)",
                                   source: .scan).get()
    }

    func testANewPairingWhoseHelloProvesItRetiresTheOldOne() async throws {
        let net = FakeComputer()
        let relayNet = FakeRelay()
        let m = model(net, relayNet)
        await m.run(scan(net))
        let first = try XCTUnwrap(m.computers.first)
        let oldToken = try XCTUnwrap(m.store.secrets(for: first.id)?.push?.senderToken)
        await m.run(scan(net))
        XCTAssertEqual(m.computers.count, 1, "one pairing per computer")
        XCTAssertNotEqual(m.computers.first?.id, first.id)
        XCTAssertTrue(relayNet.calls.contains(.init(path: "/v1/unregister", token: oldToken, body: [:])),
                      "the old pairing unregisters with its old token")
        XCTAssertNil(m.relay.token(first.id), "and its token goes at 200")
        XCTAssertEqual(net.revokeCalls.count, 1, "the old sign-in is handed back")
    }

    func testWithoutProofBothPairingsStay() async throws {
        let net = FakeComputer()
        let relayNet = FakeRelay()
        let m = model(net, relayNet)
        await m.run(scan(net))
        net.hello = false   // no signed hello for the address: no proof
        await m.run(scan(net))
        XCTAssertEqual(m.computers.count, 2)
        XCTAssertFalse(relayNet.paths().contains("/v1/unregister"))
        // A hello that does not list the address proves nothing either.
        net.hello = true
        net.helloAddresses = ["https://another.tail1234.ts.net"]
        await m.run(scan(net))
        XCTAssertEqual(m.computers.count, 3)
        // A later pairing with the proof retires them all.
        net.helloAddresses = nil
        await m.run(scan(net))
        XCTAssertEqual(m.computers.count, 1)
    }

    /// The phone uid goes in every pair request, the same one each time.
    func testEveryPairRequestCarriesTheSamePhoneUID() async throws {
        let net = FakeComputer()
        let m = model(net, FakeRelay())
        await m.run(scan(net))
        await m.run(scan(net))
        let uids = net.pairCalls.compactMap { $0["phone_uid"] as? String }
        XCTAssertEqual(uids.count, 2)
        XCTAssertEqual(Set(uids).count, 1)
        XCTAssertEqual(try PhoneUID.get(store: m.store.store, prefix: "t157").hex, uids[0])
    }
}
