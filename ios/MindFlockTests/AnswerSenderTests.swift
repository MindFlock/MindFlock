import CryptoKit
import UserNotifications
import XCTest
@testable import MindFlock

/// A computer taking answers from a notification
/// (`POST /api/mobile/cards/answer`, docs/ios-bridge.md) behind a hello signed
/// by its identity.
final class FakeDecisions: HTTPTransport {
    let identity = Curve25519.Signing.PrivateKey()
    let origin = Origin("https://studio-laptop.tail1234.ts.net")!
    var answerStatus = 200
    var answerJSON: [String: Any] = ["ok": true, "outcome": ""]
    var answerFails: URLError?
    var helloFails: URLError?
    /// Answers given in turn before `answerStatus`/`answerJSON`: status, body, headers.
    var answerQueue: [(Int, [String: Any], [String: String])] = []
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
        if !answerQueue.isEmpty {
            let (status, json, headers) = answerQueue.removeFirst()
            return (try JSONSerialization.data(withJSONObject: json),
                    HTTPURLResponse(url: url, statusCode: status, httpVersion: "HTTP/1.1", headerFields: headers)!)
        }
        return try FakeComputer.json(answerJSON, request, answerStatus)
    }

    var computer: Computer {
        let pub = identity.publicKey.rawRepresentation
        return Computer(id: "p-laptop", name: "studio-laptop", phoneID: "ph_1", phoneName: "iPhone", pairedOrigin: origin,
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

    let info = ["pairing": "p-laptop", "card": "c_1.0a1b2c3d", "kind": "k-stop", "computer": "studio-laptop",
                "yes": "yes", "yesLabel": "All good", "no": "no", "noLabel": "Not quite…", "session": "docs-refresh"]

    func yes() -> NotificationAnswer { NotificationAnswer(info: info, yes: true, reply: nil)! }
    func no(_ text: String) -> NotificationAnswer { NotificationAnswer(info: info, yes: false, reply: text)! }

    /// 'All good' from the notification: one POST to the answer route with
    /// the answer id as the note gave it, with the phone's own sign-in, to the
    /// address the computer just signed.
    func testYesGoesToTheAnswerRouteOnce() async throws {
        let out = await sender.answer(yes())
        XCTAssertEqual(out, .sent("Sent to studio-laptop: All good"))
        XCTAssertEqual(net.answers.count, 1)
        let (req, body) = try XCTUnwrap(net.answers.first)
        XCTAssertEqual(req.url?.absoluteString, "https://studio-laptop.tail1234.ts.net/api/mobile/cards/answer")
        XCTAssertEqual(req.httpMethod, "POST")
        XCTAssertEqual(req.value(forHTTPHeaderField: "Authorization"), "Bearer mfp_cred")
        XCTAssertEqual(body as NSDictionary, ["id": "c_1.0a1b2c3d", "kind": "k-stop", "answer": "yes"] as NSDictionary)
        // Pressed again (or iOS hands the action over again): nothing is sent.
        let again = await sender.answer(yes())
        XCTAssertEqual(again, .already("Sent to studio-laptop: All good"))
        XCTAssertFalse(again.wasSent)
        XCTAssertEqual(net.answers.count, 1)
    }

    /// 'Not quite…' sends `answer: "no"` and the typed note.
    func testNoSendsTheTypedNote() async throws {
        net.answerJSON["outcome"] = "Sent back to docs-refresh"
        let out = await sender.answer(no("Keep the old heading"))
        XCTAssertEqual(out, .sent("Sent back to docs-refresh"))
        let (req, body) = try XCTUnwrap(net.answers.first)
        XCTAssertEqual(req.url?.path, "/api/mobile/cards/answer")
        XCTAssertEqual(body as NSDictionary, ["id": "c_1.0a1b2c3d", "kind": "k-stop", "answer": "no",
                                              "note": "Keep the old heading"] as NSDictionary)
    }

    /// The card's own op words never reach the route: only yes or no.
    func testACustomOpStillSendsYesOrNo() async throws {
        var custom = info
        custom["yes"] = "ship"
        _ = await sender.answer(NotificationAnswer(info: custom, yes: true, reply: nil)!)
        XCTAssertEqual(net.answers.first?.1["answer"] as? String, "yes")
    }

    /// No kind, or no such button on the note: nothing to send.
    func testAnAnswerNeedsItsKindAndItsButton() {
        var noKind = info
        noKind["kind"] = nil
        XCTAssertNil(NotificationAnswer(info: noKind, yes: true, reply: nil))
        var noYes = info
        noYes["yes"] = nil
        XCTAssertNil(NotificationAnswer(info: noYes, yes: true, reply: nil))
    }

    /// A link into the app uses the card id: the answer id before its last dot.
    func testTheCardIDIsThePartBeforeTheDot() {
        XCTAssertEqual(yes().cardID, "c_1")
        XCTAssertEqual(NotificationAnswer.cardID(fromAnswerID: "d.x.0a1b2c3d"), "d.x")
        XCTAssertEqual(NotificationAnswer.cardID(fromAnswerID: "plain"), "plain")
    }

    func testAnEmptyNoteIsNotSent() async {
        let out = await sender.answer(no("  \n"))
        XCTAssertEqual(out, .notSent("Your note was empty, so nothing was sent."))
        XCTAssertTrue(net.answers.isEmpty)
    }

    /// The computer can't be reached: "Couldn't reach studio-laptop. Your
    /// answer was not sent." Never shown as sent, and it can be answered again.
    func testCouldNotReach() async {
        net.helloFails = URLError(.cannotConnectToHost)
        let out = await sender.answer(yes())
        XCTAssertEqual(out, .notSent("Couldn't reach studio-laptop. Your answer was not sent."))
        XCTAssertFalse(out.wasSent)
        XCTAssertTrue(net.answers.isEmpty)
        net.helloFails = nil
        net.answerFails = URLError(.cannotConnectToHost)
        do { let got = await sender.answer(yes()); XCTAssertEqual(got, .notSent("Couldn't reach studio-laptop. Your answer was not sent.")) }
        net.answerFails = nil
        do { let got = await sender.answer(yes()); XCTAssertEqual(got, .sent("Sent to studio-laptop: All good"), "not sent, so it may go now") }
    }

    /// No answer came back: it may have arrived, so it is neither called sent
    /// nor sent again.
    func testNoWordBackIsNeitherSentNorSentAgain() async {
        net.answerFails = URLError(.timedOut)
        let out = await sender.answer(yes())
        XCTAssertEqual(out, .unknown(AnswerOutcome.noWordBack("studio-laptop")))
        XCTAssertFalse(out.wasSent)
        net.answerFails = nil
        let again = await sender.answer(yes())
        XCTAssertEqual(again, .already(AnswerOutcome.noWordBack("studio-laptop")))
        XCTAssertEqual(net.answers.count, 1)
    }

    /// Every refusal the route names says why, and that nothing was sent; the
    /// answer may then be given again (in the app).
    func testTheComputersRefusalsAreNotSent() async {
        let cases: [(Int, [String: Any], String)] = [
            (404, ["error": "This question was already answered or has changed", "code": "gone"],
             AnswerOutcome.gone("studio-laptop")),
            (400, ["error": "A No needs a note", "code": "note_required"], AnswerOutcome.noteRequired("studio-laptop")),
            (400, ["error": "Open the card", "code": "not_plain"], AnswerOutcome.notPlain("studio-laptop")),
            (403, ["error": "This phone may only answer", "code": "answer_only"], AnswerOutcome.answerOnly("studio-laptop")),
            (403, ["error": "Not a phone", "code": "not_a_phone"], AnswerOutcome.notAPhone("studio-laptop")),
            (409, ["error": "The card is of another kind", "code": "kind"], AnswerOutcome.changedKind("studio-laptop")),
            (400, ["error": "Bad request", "code": "bad_request"],
             "studio-laptop didn't take this answer: Bad request. Your answer was not sent."),
            (401, ["error": "This iPhone was signed out", "signed_out": true], AnswerOutcome.signedOut("studio-laptop")),
            (404, ["detail": "Not Found"], AnswerOutcome.olderComputer("studio-laptop")),
            (405, ["detail": "Method Not Allowed"], AnswerOutcome.olderComputer("studio-laptop")),
        ]
        for (status, json, line) in cases {
            net.answerStatus = status
            net.answerJSON = json
            let got = await sender.answer(yes())
            XCTAssertEqual(got, .notSent(line), "\(status) \(json)")
        }
        XCTAssertEqual(net.answers.count, cases.count, "each tried once, as it was not sent")
    }

    /// An old computer without the route is told to update: the app never
    /// tries `/api/decisions` or any other route instead.
    func testThereIsNoFallbackRoute() async {
        net.answerStatus = 404
        net.answerJSON = ["detail": "Not Found"]
        _ = await sender.answer(yes())
        _ = await sender.answer(no("again"))
        XCTAssertEqual(Set(net.answers.map { $0.0.url!.path }), ["/api/mobile/cards/answer"])
    }

    /// A fault on the computer may come after it acted: never shown as sent,
    /// never sent again.
    func testAServerFaultIsUnknown() async {
        net.answerStatus = 500
        net.answerJSON = ["error": "internal"]
        let out = await sender.answer(yes())
        XCTAssertEqual(out, .unknown(AnswerOutcome.noWordBack("studio-laptop")))
        let again = await sender.answer(yes())
        XCTAssertEqual(again, .already(AnswerOutcome.noWordBack("studio-laptop")))
        XCTAssertEqual(net.answers.count, 1)
    }

    /// A newer asking of the same card has a new answer id: an answer kept
    /// for the old one does not stop it, and the old one stays answered.
    func testANewerQuestionIsItsOwnAnswer() async {
        _ = await sender.answer(yes())
        var newer = info
        newer["card"] = "c_1.ffee0011"
        let out = await sender.answer(NotificationAnswer(info: newer, yes: true, reply: nil)!)
        XCTAssertTrue(out.wasSent)
        XCTAssertEqual(net.answers.map { $0.1["id"] as? String }, ["c_1.0a1b2c3d", "c_1.ffee0011"])
    }

    /// A Keychain that can't be read yet (before the first unlock after a
    /// restart): not sent, and it says so.
    func testASignInThatCannotBeReadIsNotSent() async {
        let locked = ComputerStore(store: LockedAfterRecord(base: store.store), prefix: "t157",
                                   defaults: UserDefaults(suiteName: "t157-" + UUID().uuidString)!)
        let s = AnswerSender(store: locked, client: PairClient(transport: net), folder: folder)
        do { let got = await s.answer(yes()); XCTAssertEqual(got, .notSent(AnswerOutcome.noSignIn("studio-laptop"))) }
        XCTAssertTrue(net.answers.isEmpty)
    }

    /// A credential never goes to an address the computer did not sign.
    func testNoSignInToAnUnprovenAddress() async throws {
        var c = net.computer
        c.httpsOrigins = [Origin("https://elsewhere.example")!]
        try store.update(c)
        do { let got = await sender.answer(yes()); XCTAssertEqual(got, .notSent("Couldn't reach studio-laptop. Your answer was not sent.")) }
        XCTAssertTrue(net.answers.isEmpty)
    }

    /// The notification after an answer: the outcome, no buttons.
    func testTheOutcomeReplacesTheNotification() {
        let original = UNMutableNotificationContent()
        original.title = "docs-refresh"
        original.body = "Step 3 of 5 is done"
        original.categoryIdentifier = "k-stop.abc"
        let failed = NotificationHub.outcomeContent(.notSent(AnswerOutcome.couldNotReach("studio-laptop")),
                                                    original: original, info: info)
        XCTAssertEqual(failed.body, "Couldn't reach studio-laptop. Your answer was not sent.")
        XCTAssertEqual(failed.title, "docs-refresh")
        XCTAssertEqual(failed.categoryIdentifier, "", "no answer buttons on the outcome")
        XCTAssertEqual((failed.userInfo["mf"] as? [String: String])?["outcome"], "not-sent")
        let sent = NotificationHub.outcomeContent(.sent("PR #412 opened into main"), original: original, info: info)
        XCTAssertEqual(sent.body, "PR #412 opened into main")
        XCTAssertEqual((sent.userInfo["mf"] as? [String: String])?["outcome"], "sent")
        let unknown = NotificationHub.outcomeContent(.unknown(AnswerOutcome.noWordBack("studio-laptop")), original: original, info: info)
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
        return try! PairLink.parse("https://studio-laptop.tail1234.ts.net/pair#AbCdEfGhIjKlMnOpQrStUvWxYz012345.\(net.fingerprint).\(secret)",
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
