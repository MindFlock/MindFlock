import XCTest
@testable import MindFlock

/// A computer's Dispatch, as backend/web/routes/dispatch.py answers it:
/// `GET /api/dispatch` lists the last 50 messages, `POST /api/dispatch`
/// keeps one and answers `{batch}`. With `takesRequestIDs` the list says
/// `request_ids: true` and a repeated `request_id` is answered with what it
/// became (`{batch, batch_id, replayed: true}`) and nothing is kept; without,
/// a repeat is a second message (an older computer).
final class FakeDispatch: HTTPTransport {
    struct Batch { let id: String; let text: String }
    var batches: [Batch] = []
    var takesRequestIDs = false
    /// request_id → the batch it became.
    private(set) var seenIDs: [String: String] = [:]
    /// The request ids each POST carried (nil: none).
    private(set) var postIDs: [String?] = []
    /// Messages actually kept (a replay keeps none).
    private(set) var kept = 0
    /// Keep the message, then lose the answer (the app killed, the network gone).
    var loseAnswerAfterKeeping = false
    /// Nothing answers at all.
    var down = false
    var postStatus = 200
    var listStatus = 200
    private(set) var posts: [String] = []
    private(set) var paths: [String] = []
    private var n = 0

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        paths.append((request.httpMethod ?? "") + " " + (request.url?.path ?? ""))
        XCTAssertEqual(request.value(forHTTPHeaderField: "Authorization"), "Bearer mfp_cred")
        if down { throw URLError(.timedOut) }
        switch (request.httpMethod, request.url?.path) {
        case ("GET", "/api/dispatch"):
            var body: [String: Any] = listStatus == 200
                ? ["batches": batches.map { ["id": $0.id, "text": $0.text, "at": 1.0] }] : ["error": "nope"]
            if takesRequestIDs, listStatus == 200 { body["request_ids"] = true }
            return try Self.answer(request, listStatus, body)
        case ("POST", "/api/dispatch"):
            let json = try JSONSerialization.jsonObject(with: request.httpBody ?? Data()) as? [String: Any]
            let text = (json?["text"] as? String) ?? ""
            posts.append(text)
            let rid = json?["request_id"] as? String
            postIDs.append(rid)
            guard postStatus == 200 else { return try Self.answer(request, postStatus, ["error": "empty message"]) }
            if takesRequestIDs, let rid, let earlier = seenIDs[rid] {
                let batch: Any = batches.first { $0.id == earlier }.map { ["id": $0.id, "text": $0.text] } ?? NSNull()
                if loseAnswerAfterKeeping { throw URLError(.networkConnectionLost) }
                return try Self.answer(request, 200, ["batch": batch, "batch_id": earlier, "replayed": true])
            }
            kept += 1
            n += 1
            let b = Batch(id: "b\(n)", text: text)
            batches.append(b)
            batches = Array(batches.suffix(50))
            if takesRequestIDs, let rid { seenIDs[rid] = b.id }
            if loseAnswerAfterKeeping { throw URLError(.networkConnectionLost) }
            return try Self.answer(request, 200, ["batch": ["id": b.id, "text": text]])
        default:
            return try Self.answer(request, 404, [:])
        }
    }

    static func answer(_ r: URLRequest, _ status: Int, _ body: [String: Any]) throws -> (Data, HTTPURLResponse) {
        (try JSONSerialization.data(withJSONObject: body),
         HTTPURLResponse(url: r.url!, statusCode: status, httpVersion: "HTTP/1.1", headerFields: nil)!)
    }
}

final class HeldDispatchTests: XCTestCase {
    let origin = Origin("https://studio-laptop.tail1234.ts.net")!
    var folder: URL!

    override func setUp() {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent("held-" + UUID().uuidString)
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    func sender(_ fake: FakeDispatch) -> DispatchSender { DispatchSender(client: PairClient(transport: fake)) }

    func testHeldTextIsSentOnceWhenTheComputerIsBack() async {
        let fake = FakeDispatch()
        let store = HeldDispatch(folder: folder)
        let item = store.hold("  update the changelog  ", for: "c1")!
        XCTAssertEqual(item.text, "update the changelog")
        let out = await sender(fake).deliver(item, to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(out, .sent(batchID: "b1"))
        XCTAssertEqual(fake.posts, ["update the changelog"])
        XCTAssertTrue(store.items.isEmpty)
        // Flushing again sends nothing: the text left the phone.
        for i in store.items(for: "c1") { _ = await sender(fake).deliver(i, to: origin, credential: "mfp_cred", store: store) }
        XCTAssertEqual(fake.posts.count, 1)
    }

    /// The app is killed between the send and its answer: the message landed,
    /// the phone never heard. The next launch finds it and sends nothing.
    func testKilledBetweenSendAndAnswerIsNeverSentTwice() async {
        let fake = FakeDispatch()
        fake.batches = [.init(id: "b0", text: "older message")]
        var store = HeldDispatch(folder: folder)
        let item = store.hold("ship the docs", for: "c1")!
        fake.loseAnswerAfterKeeping = true
        let first = await sender(fake).deliver(item, to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(first, .notSent)
        XCTAssertEqual(fake.posts.count, 1)
        // A fresh launch: everything is read back from the file.
        store = HeldDispatch(folder: folder)
        guard let again = store.items.first, case .sending(let before) = again.phase else {
            return XCTFail("the send must be on disk before it is made")
        }
        XCTAssertEqual(before, ["b0"])
        fake.loseAnswerAfterKeeping = false
        let second = await sender(fake).deliver(again, to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(second, .landedEarlier(batchID: "b1"))
        XCTAssertEqual(fake.posts.count, 1, "never sent twice")
        XCTAssertTrue(store.items.isEmpty)
    }

    /// The connection dropped before the message reached the computer: the
    /// next try sees it isn't there and sends it, once.
    func testLostBeforeLandingIsSentOnTheNextTry() async {
        let fake = FakeDispatch()
        let store = HeldDispatch(folder: folder)
        let item = store.hold("ship the docs", for: "c1")!
        store.set(item.id, .sending(before: []))  // the kill came before the POST left
        let out = await sender(fake).deliver(store.items[0], to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(out, .sent(batchID: "b1"))
        XCTAssertEqual(fake.posts, ["ship the docs"])
    }

    /// Fifty newer messages pushed the old ones out: the app can't tell, so it
    /// asks the person instead of sending again.
    func testRolledOverListMakesItUnsureNotASecondSend() async {
        let fake = FakeDispatch()
        let store = HeldDispatch(folder: folder)
        let item = store.hold("ship the docs", for: "c1")!
        store.set(item.id, .sending(before: ["gone1"]))
        fake.batches = (1...50).map { .init(id: "x\($0)", text: "other \($0)") }
        let out = await sender(fake).deliver(store.items[0], to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(out, .unsure)
        XCTAssertEqual(store.items[0].phase, .unsure)
        XCTAssertTrue(fake.posts.isEmpty)
        // An unsure text is never sent by itself.
        let later = await sender(fake).deliver(store.items[0], to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(later, .unsure)
        XCTAssertTrue(fake.posts.isEmpty)
        // Only the person's Send again sends it.
        let chosen = await sender(fake).sendAgain(store.items[0], to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(chosen, .sent(batchID: "b1"))
        XCTAssertEqual(fake.posts, ["ship the docs"])
    }

    /// Two held texts with the same words: a lost answer is never matched to
    /// the message the other one became.
    func testTheSameWordsTwiceAreTwoMessages() async {
        let fake = FakeDispatch()
        let store = HeldDispatch(folder: folder)
        let a = store.hold("run the tests", for: "c1")!
        let b = store.hold("run the tests", for: "c1")!
        store.set(b.id, .sending(before: []))
        _ = await sender(fake).deliver(a, to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(fake.posts.count, 1)
        let out = await sender(fake).deliver(store.items[0], to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(out, .sent(batchID: "b2"))
        XCTAssertEqual(fake.posts.count, 2)
    }

    func testAServerErrorIsCheckedBeforeAnyResend() async {
        let fake = FakeDispatch()
        let store = HeldDispatch(folder: folder)
        let item = store.hold("ship it", for: "c1")!
        fake.postStatus = 502
        let out = await sender(fake).deliver(item, to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(out, .notSent)
        guard case .sending = store.items[0].phase else { return XCTFail("a 5xx may have kept it") }
    }

    func testNoAnswerKeepsItHeld() async {
        let fake = FakeDispatch()
        fake.down = true
        let store = HeldDispatch(folder: folder)
        let item = store.hold("ship it", for: "c1")!
        let out = await sender(fake).deliver(item, to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(out, .notSent)
        XCTAssertEqual(store.items[0].phase, .held, "nothing was sent, so nothing to check")
        XCTAssertTrue(fake.posts.isEmpty)
    }

    func testARefusalIsKeptWithItsWords() async {
        let fake = FakeDispatch()
        fake.postStatus = 400
        let store = HeldDispatch(folder: folder)
        let item = store.hold("x", for: "c1")!
        let out = await sender(fake).deliver(item, to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(out, .refused("Empty message."))
        XCTAssertEqual(store.items[0].phase, .refused("Empty message."))
    }

    func testAComputerWithoutDispatchKeepsItHeld() async {
        let fake = FakeDispatch()
        fake.listStatus = 404
        let store = HeldDispatch(folder: folder)
        let item = store.hold("x", for: "c1")!
        let out = await sender(fake).deliver(item, to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(out, .noDispatch)
        XCTAssertEqual(store.items[0].phase, .held)
        XCTAssertTrue(fake.posts.isEmpty)
    }

    /// Held text only ever goes to Dispatch: no call the sender makes can
    /// answer a card (a Yes is never queued).
    func testOnlyDispatchIsEverCalled() async {
        let fake = FakeDispatch()
        let store = HeldDispatch(folder: folder)
        for t in ["yes", "Yes", "approve"] { store.hold(t, for: "c1") }
        for i in store.items { _ = await sender(fake).deliver(i, to: origin, credential: "mfp_cred", store: store) }
        XCTAssertFalse(fake.paths.isEmpty)
        XCTAssertTrue(fake.paths.allSatisfy { $0 == "GET /api/dispatch" || $0 == "POST /api/dispatch" }, "\(fake.paths)")
    }

    // MARK: A computer that takes request ids

    /// The text goes with its own request id, written down before the send.
    func testTheTextCarriesItsOwnRequestID() async throws {
        let fake = FakeDispatch()
        fake.takesRequestIDs = true
        let store = HeldDispatch(folder: folder)
        let item = store.hold("update the changelog", for: "c1")!
        let rid = try XCTUnwrap(item.requestID)
        XCTAssertTrue(HeldText.isRequestID(rid))
        let out = await sender(fake).deliver(item, to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(out, .sent(batchID: "b1"))
        XCTAssertEqual(fake.postIDs, [rid])
        XCTAssertTrue(store.items.isEmpty)
    }

    /// Killed between the send and its answer: the next launch simply sends
    /// the same request again, and the computer answers it once.
    func testALostAnswerIsTheSameRequestAgain() async throws {
        let fake = FakeDispatch()
        fake.takesRequestIDs = true
        var store = HeldDispatch(folder: folder)
        let item = store.hold("ship the docs", for: "c1")!
        fake.loseAnswerAfterKeeping = true
        let first = await sender(fake).deliver(item, to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(first, .notSent)
        store = HeldDispatch(folder: folder)
        let again = try XCTUnwrap(store.items.first)
        XCTAssertEqual(again.phase, .sendingWithID, "on disk before the send was made")
        XCTAssertEqual(again.requestID, item.requestID)
        fake.loseAnswerAfterKeeping = false
        let second = await sender(fake).deliver(again, to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(second, .landedEarlier(batchID: "b1"))
        XCTAssertEqual(fake.kept, 1, "never kept twice")
        XCTAssertEqual(fake.postIDs, [item.requestID, item.requestID])
        XCTAssertTrue(store.items.isEmpty)
    }

    /// The answer was lost before the computer kept it: the repeat is the
    /// first that lands, and is called sent.
    func testARepeatThatLandsFirstIsSent() async {
        let fake = FakeDispatch()
        fake.takesRequestIDs = true
        let store = HeldDispatch(folder: folder)
        let item = store.hold("ship the docs", for: "c1")!
        store.set(item.id, .sendingWithID)
        let out = await sender(fake).deliver(store.items[0], to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(out, .sent(batchID: "b1"))
        XCTAssertEqual(fake.kept, 1)
    }

    /// The history was cleared since: the replay names the message by
    /// `batch_id` with `batch` null. Landed, nothing sent.
    func testAReplayAfterTheListWasCleared() async {
        let fake = FakeDispatch()
        fake.takesRequestIDs = true
        let store = HeldDispatch(folder: folder)
        let item = store.hold("ship the docs", for: "c1")!
        fake.loseAnswerAfterKeeping = true
        _ = await sender(fake).deliver(item, to: origin, credential: "mfp_cred", store: store)
        fake.loseAnswerAfterKeeping = false
        fake.batches = []
        let out = await sender(fake).deliver(store.items[0], to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(out, .landedEarlier(batchID: "b1"))
        XCTAssertEqual(fake.kept, 1)
    }

    /// A computer that no longer says it takes request ids could send a
    /// repeat twice: the person decides, nothing is sent.
    func testNoRepeatToAComputerThatStoppedSayingIt() async {
        let fake = FakeDispatch()
        let store = HeldDispatch(folder: folder)
        let item = store.hold("ship the docs", for: "c1")!
        store.set(item.id, .sendingWithID)
        let out = await sender(fake).deliver(store.items[0], to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(out, .unsure)
        XCTAssertTrue(fake.posts.isEmpty)
        // Not answering at all keeps it as it was, for the next try.
        let down = FakeDispatch()
        down.down = true
        store.set(item.id, .sendingWithID)
        let later = await sender(down).deliver(store.items[0], to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(later, .notSent)
        XCTAssertEqual(store.items[0].phase, .sendingWithID)
    }

    /// Matching against the list stays only for a computer that does not say
    /// it takes request ids: no request id goes to it.
    func testAnOlderComputerGetsNoRequestID() async {
        let fake = FakeDispatch()
        let store = HeldDispatch(folder: folder)
        let item = store.hold("ship the docs", for: "c1")!
        fake.loseAnswerAfterKeeping = true
        _ = await sender(fake).deliver(item, to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(fake.postIDs, [nil])
        guard case .sending = store.items[0].phase else { return XCTFail("the list way") }
    }

    /// A held file from before request ids still decodes, and its text goes
    /// the list way even to a computer that takes ids.
    func testAFileFromBeforeRequestIDs() async throws {
        let old = """
        {"claimed":[],"items":[{"computerID":"c1","id":"\(UUID().uuidString)","phase":{"held":{}},        "text":"ship it","writtenAt":1800000000}]}
        """
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        try Data(old.utf8).write(to: folder.appendingPathComponent("held-dispatch.json"))
        let store = HeldDispatch(folder: folder)
        let item = try XCTUnwrap(store.items.first)
        XCTAssertNil(item.requestID)
        let fake = FakeDispatch()
        fake.takesRequestIDs = true
        let out = await sender(fake).deliver(item, to: origin, credential: "mfp_cred", store: store)
        XCTAssertEqual(out, .sent(batchID: "b1"))
        XCTAssertEqual(fake.postIDs, [nil])
    }

    func testRequestIDRules() {
        XCTAssertTrue(HeldText.isRequestID(HeldText.newRequestID()))
        XCTAssertFalse(HeldText.isRequestID("short"))
        XCTAssertFalse(HeldText.isRequestID(String(repeating: "a", count: 65)))
        XCTAssertFalse(HeldText.isRequestID("has space here"))
        XCTAssertFalse(HeldText.isRequestID("ünïcödé-letters"))
    }

    func testStaleAfterAnHour() {
        let store = HeldDispatch(folder: folder)
        let t0 = Date(timeIntervalSince1970: 1_000_000)
        let item = store.hold("x", for: "c1", now: t0)!
        XCTAssertFalse(item.isStale(now: t0.addingTimeInterval(3599)))
        XCTAssertTrue(item.isStale(now: t0.addingTimeInterval(3601)))
    }

    func testEmptyTextIsNotHeldAndSigningOutDropsIt() {
        let store = HeldDispatch(folder: folder)
        XCTAssertNil(store.hold("   \n", for: "c1"))
        store.hold("a", for: "c1")
        store.hold("b", for: "c2")
        store.removeAll(for: "c1")
        XCTAssertEqual(HeldDispatch(folder: folder).items.map(\.text), ["b"])
    }

    func testTheFileIsProtectedAndNotBackedUp() throws {
        let store = HeldDispatch(folder: folder)
        store.hold("a", for: "c1")
        let url = folder.appendingPathComponent("held-dispatch.json")
        let attrs = try FileManager.default.attributesOfItem(atPath: url.path)
        #if targetEnvironment(simulator)
        // The simulator has no data protection and reports none; a real
        // iPhone must say "until first unlock" (docs/iphone.md, what only a
        // real iPhone can check).
        let p = attrs[.protectionKey] as? FileProtectionType
        XCTAssertTrue(p == nil || p == .completeUntilFirstUserAuthentication)
        #else
        XCTAssertEqual(attrs[.protectionKey] as? FileProtectionType, .completeUntilFirstUserAuthentication)
        #endif
        XCTAssertEqual(try folder.resourceValues(forKeys: [.isExcludedFromBackupKey]).isExcludedFromBackup, true)
    }

    func testMatchRules() {
        let item = HeldText(id: UUID(), computerID: "c", text: "t", writtenAt: Date(), phase: .held)
        let list: [[String: Any]] = [["id": "a", "text": "t"], ["id": "b", "text": "t"]]
        XCTAssertEqual(DispatchSender.match(item, before: ["a"], batches: list, claimed: []), .yes("b"))
        XCTAssertEqual(DispatchSender.match(item, before: ["a"], batches: list, claimed: ["b"]), .no)
        XCTAssertEqual(DispatchSender.match(item, before: ["a", "z"], batches: list, claimed: ["b"]), .cantTell)
        XCTAssertEqual(DispatchSender.match(item, before: [], batches: [], claimed: []), .no)
    }
}
