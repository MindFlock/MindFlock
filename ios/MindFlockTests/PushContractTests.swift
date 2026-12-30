import XCTest
@testable import MindFlock

/// The app against the computer's side of notifications (PR #600): a quiet
/// note, the test notification, `busy` on the answer route, and every refusal
/// of the follow route, each with its own plain sentence. Stand-ins only: no
/// relay, no Apple service.
final class QuietAndTestNoteTests: XCTestCase {
    var folder: URL!

    override func setUp() {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent("contract-" + UUID().uuidString)
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    func inbox() -> NoteInbox {
        NoteInbox(folder: folder, clock: { Date(timeIntervalSince1970: SealedNoteTests.iat + 60) })
    }

    func record(_ id: String = "p-laptop", _ name: String = "studio-laptop") -> PushPairingRecord {
        PushPairingRecord(id: id, name: name, canType: true,
                          keys: PushKeys(phonePrivate: Data(count: 32), computerPublic: Data(count: 32),
                                         aeadKey: SealedNoteTests.aeadKey, senderToken: String(repeating: "a", count: 64)))
    }

    func open(_ message: [String: Any], kind: String) throws -> NoteOpener.Opened {
        let push: [AnyHashable: Any] = ["k": kind, "c": try SealedNoteTests.seal(message, kind: kind)]
        return NoteOpener.open(push, pairings: [record()], inbox: inbox())
    }

    /// `quiet: true`: shown as any card, without a sound, in place of the same
    /// card's notification from the same computer.
    func testAQuietNoteReplacesTheSameCardWithoutASound() throws {
        var m = SealedNoteTests.message(card: ["id": "c_1.0a1b2c3d", "headline": "Step 3 of 5 is done",
                                               "yes": ["label": "All good", "op": "yes"]])
        m["quiet"] = true
        let o = try open(m, kind: "k-stop")
        XCTAssertTrue(o.content.quiet)
        XCTAssertEqual(o.content.body, "Step 3 of 5 is done", "otherwise as any card")
        XCTAssertEqual(o.content.actions.yes, "All good")

        let delivered: [(String, [String: String])] = [
            ("a", ["pairing": "p-laptop", "card": "c_1.0a1b2c3d"]),  // the same answer id
            ("b", ["pairing": "p-laptop", "card": "c_1.99999999"]),  // the same card, asked under another stamp
            ("c", ["pairing": "p-laptop", "card": "c_2.0a1b2c3d"]),  // another card
            ("d", ["pairing": "p-other", "card": "c_1.0a1b2c3d"]),   // another computer
            ("e", ["pairing": "p-laptop"]),                          // the test notification: no card
        ]
        XCTAssertEqual(NoteCategories.replacedIDs(by: o.content, delivered: delivered), ["a", "b"])

        // Without `quiet` (or with anything but true) nothing is replaced and the sound stays.
        for q in [nil, false, "true"] as [Any?] {
            var loud = SealedNoteTests.message(card: ["id": "c_1.0a1b2c3d", "headline": "Step 3 of 5 is done"])
            loud["quiet"] = q
            let l = try open(loud, kind: "k-stop")
            XCTAssertFalse(l.content.quiet)
            XCTAssertTrue(NoteCategories.replacedIDs(by: l.content, delivered: delivered).isEmpty)
        }
    }

    /// The test notification: `k-followup`, `test: true`, an empty id. Its
    /// headline shows, with no answer buttons, and a tap opens the app (the
    /// computer, no card).
    func testTheTestNotificationHasNoButtonsAndOpensTheApp() throws {
        let card: [String: Any] = ["id": "", "test": true, "computer": "studio-laptop",
                                   "headline": "A test notification from studio-laptop. Nothing to answer.",
                                   "yes": ["label": "All good", "op": "yes"]]
        let o = try open(SealedNoteTests.message(kind: "k-followup", card: card), kind: "k-followup")
        XCTAssertEqual(o.card?.isTest, true)
        XCTAssertEqual(o.content.body, "A test notification from studio-laptop. Nothing to answer.")
        XCTAssertTrue(o.content.actions.isEmpty, "no answer buttons, even if the card had some")
        XCTAssertEqual(o.content.category, "k-followup", "the kind's own category carries no answer")
        XCTAssertEqual(o.content.info["pairing"], "p-laptop", "a tap opens this computer in the app")
        XCTAssertNil(o.content.info["card"], "no card to open or answer")
        XCTAssertNil(NotificationAnswer(info: o.content.info, yes: true, reply: nil))

        // An empty id is the test card only: on another kind, or without `test`, nothing shows of it.
        for (kind, test) in [("k-stop", true), ("k-followup", false)] {
            var c = card
            c["test"] = test
            let other = try open(SealedNoteTests.message(kind: kind, card: c), kind: kind)
            XCTAssertNil(other.card)
            XCTAssertEqual(other.content, .fallback)
        }
    }
}

/// `POST /api/mobile/cards/answer` answering 503 `busy`, and the plain
/// sentence of each refusal.
final class BusyAnswerTests: XCTestCase {
    var folder: URL!
    var net: FakeDecisions!
    var sender: AnswerSender!
    var slept: [TimeInterval] = []

    override func setUp() async throws {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent("busy-" + UUID().uuidString)
        net = FakeDecisions()
        let store = ComputerStore(store: MemoryStore(), prefix: "t600",
                                  defaults: UserDefaults(suiteName: "t600-" + UUID().uuidString)!)
        try store.save(net.computer, secrets: ComputerSecrets(credential: "mfp_cred", push: nil))
        sender = AnswerSender(store: store, client: PairClient(transport: net), folder: folder)
        sender.allowLoopback = false
        slept = []
        sender.sleep = { [weak self] s in self?.slept.append(s) }
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    let info = ["pairing": "p-laptop", "card": "c_1.0a1b2c3d", "kind": "k-stop", "computer": "studio-laptop",
                "yes": "yes", "yesLabel": "All good"]
    var yes: NotificationAnswer { NotificationAnswer(info: info, yes: true, reply: nil)! }
    let busy: (Int, [String: Any], [String: String]) = (503, ["code": "busy"], ["Retry-After": "5"])

    /// Busy, then taken: tried once more after the computer's wait.
    func testBusyIsTriedOnceMoreAfterItsWait() async {
        net.answerQueue = [busy]
        let out = await sender.answer(yes)
        XCTAssertEqual(out, .sent("Sent to studio-laptop: All good"))
        XCTAssertEqual(net.answers.count, 2)
        XCTAssertEqual(slept, [5])
    }

    /// Busy twice: said plainly that nothing was done, never "sent" or
    /// "maybe"; the card can be answered again.
    func testBusyTwiceSaysNothingWasDone() async {
        net.answerQueue = [busy, busy]
        let out = await sender.answer(yes)
        XCTAssertEqual(out, .notSent(AnswerOutcome.busy("studio-laptop")))
        XCTAssertTrue(out.line.contains("nothing was done"))
        XCTAssertEqual(net.answers.count, 2, "only one try again")
        // Nothing was done, so a second press goes.
        let again = await sender.answer(yes)
        XCTAssertEqual(again, .sent("Sent to studio-laptop: All good"))
        XCTAssertEqual(net.answers.count, 3)
    }

    /// A wait that doesn't fit in the time iOS gives: no try again.
    func testAWaitTooLongForIOSIsNotTried() async {
        net.answerQueue = [(503, ["code": "busy"], ["Retry-After": "30"])]
        let out = await sender.answer(yes)
        XCTAssertEqual(out, .notSent(AnswerOutcome.busy("studio-laptop")))
        XCTAssertEqual(net.answers.count, 1)
        XCTAssertTrue(slept.isEmpty)
        // Time already spent counts: 25 s gone leaves no room after a 5 s wait.
        var t = Date(timeIntervalSince1970: 1_800_000_000)
        sender.clock = { defer { t += 25 }; return t }
        net.answerQueue = [busy]
        let late = await sender.answer(NotificationAnswer(info: info.merging(["card": "c_9.0a1b2c3d"]) { $1 },
                                                          yes: true, reply: nil)!)
        XCTAssertEqual(late, .notSent(AnswerOutcome.busy("studio-laptop")))
        XCTAssertEqual(net.answers.count, 2)
    }

    /// No Retry-After: the computer's own 5 s.
    func testAMissingRetryAfterWaitsFiveSeconds() async {
        net.answerQueue = [(503, ["code": "busy"], [:])]
        _ = await sender.answer(yes)
        XCTAssertEqual(slept, [5])
    }

    /// Each refusal of the answer route has its own plain sentence, says the
    /// answer was not sent, and never says it was.
    func testEveryRefusalHasItsPlainSentence() {
        let a = yes
        let cases: [(Int, String, String)] = [
            (404, "gone", AnswerOutcome.gone("studio-laptop")),
            (400, "not_plain", AnswerOutcome.notPlain("studio-laptop")),
            (409, "kind", AnswerOutcome.changedKind("studio-laptop")),
            (400, "note_required", AnswerOutcome.noteRequired("studio-laptop")),
            (403, "answer_only", AnswerOutcome.answerOnly("studio-laptop")),
            (503, "busy", AnswerOutcome.busy("studio-laptop")),
        ]
        var lines = Set<String>()
        for (status, code, line) in cases {
            let out = AnswerSender.outcome(PairClient.Answer(status: status, json: ["code": code]), a, name: "studio-laptop")
            XCTAssertEqual(out, .notSent(line), code)
            XCTAssertFalse(out.wasSent, code)
            XCTAssertTrue(line.contains("not sent") || line.contains("nothing was done"), code)
            XCTAssertTrue(line.contains("studio-laptop"), code)
            lines.insert(line)
        }
        XCTAssertEqual(lines.count, cases.count, "one sentence each")
    }
}

/// A follow transport: the hello the reach closure stands in for is skipped;
/// each call to `/api/mobile/follow` takes the next answer.
final class FollowStandIn: HTTPTransport {
    var queue: [(Int, [String: Any], [String: String])] = []
    private(set) var calls: [[String: Any]] = []

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        calls.append((request.httpBody.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]) ?? [:])
        let (status, json, headers) = queue.isEmpty ? (200, ["ok": true], [:]) : queue.removeFirst()
        return (try JSONSerialization.data(withJSONObject: json),
                HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: "HTTP/1.1", headerFields: headers)!)
    }
}

/// `POST /api/mobile/follow`'s refusals, each with one plain sentence, and
/// `busy` asked once more.
@MainActor
final class FollowRefusalTests: XCTestCase {
    func answer(_ status: Int, _ json: [String: Any]) -> PairClient.Answer { PairClient.Answer(status: status, json: json) }

    func testEveryRefusalHasItsWord() {
        let cases: [(Int, [String: Any], FollowController.Word)] = [
            (409, ["code": "elsewhere"], .elsewhere),
            (409, ["code": "too_many"], .tooMany),
            (409, ["code": "no_push"], .noPush),
            (409, ["code": "push_off"], .pushOff),
            (409, ["code": "no_start_address"], .noStartAddress),
            (409, ["code": "something_new"], .notTaken),
            (429, ["code": "rate_limited"], .rateLimited),
            (502, ["code": "relay"], .relay),
            (503, ["code": "busy"], .busy),
            (404, ["code": "not_found"], .noSession),
        ]
        for (status, json, word) in cases {
            XCTAssertEqual(FollowController.result(answer(status, json), on: true), .failure(word), "\(status) \(json)")
        }
        XCTAssertEqual(FollowController.result(answer(503, ["code": "busy"]), on: false), .failure(.busy))
    }

    /// One sentence per word, each its own, each naming the computer where
    /// the computer is what refused.
    func testEveryWordHasOnePlainSentence() {
        var seen = Set<String>()
        for w in FollowController.Word.allCases {
            let line = FollowController.message(w, name: "studio-laptop")
            XCTAssertFalse(line.isEmpty, w.rawValue)
            XCTAssertTrue(line.hasSuffix("."), w.rawValue)
            XCTAssertFalse(line.contains("\n"), w.rawValue)
            if w != .noStartAddress { XCTAssertTrue(line.contains("studio-laptop"), w.rawValue) }
            seen.insert(line)
            let reply = FollowController.reply(w, name: "studio-laptop")
            XCTAssertEqual(reply["ok"] as? Bool, false)
            XCTAssertEqual(reply["error"] as? String, w.rawValue)
            XCTAssertEqual(reply["message"] as? String, line)
        }
        XCTAssertEqual(seen.count, FollowController.Word.allCases.count)
    }

    func controller(_ net: FollowStandIn) -> (FollowController, [TimeInterval]) {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("follow-" + UUID().uuidString)
        let f = FollowController(relay: PhoneRelay(store: MemoryStore(), prefix: "t600"),
                                 client: PairClient(transport: net), folder: folder)
        let computer = FakeDecisions().computer
        f.reach = { _ in (computer.httpsOrigins[0], "mfp_cred", computer) }
        return (f, [])
    }

    /// 503 `busy` is asked once more after its Retry-After; twice busy gives
    /// the page the word and its sentence.
    func testBusyIsAskedOnceMore() async {
        let net = FollowStandIn()
        let (f, _) = controller(net)
        var slept: [TimeInterval] = []
        f.sleep = { slept.append($0) }
        net.queue = [(503, ["code": "busy"], ["Retry-After": "5"]),
                     (200, ["ok": true, "activity_id": String(repeating: "b", count: 32)], [:])]
        let told = await f.tell("p-laptop", session: "docs-refresh", on: true)
        XCTAssertEqual(try? told.result.get(), String(repeating: "b", count: 32))
        XCTAssertEqual(net.calls.count, 2)
        XCTAssertEqual(slept, [5])

        net.queue = [(503, ["code": "busy"], ["Retry-After": "60"]), (503, ["code": "busy"], [:])]
        let busy = await f.tell("p-laptop", session: "docs-refresh", on: true)
        XCTAssertEqual(busy.result, .failure(.busy))
        XCTAssertEqual(busy.name, "studio-laptop")
        XCTAssertEqual(net.calls.count, 4, "only one try again")
        XCTAssertEqual(slept, [5, 10], "a long Retry-After waits at most 10 s")
    }
}
