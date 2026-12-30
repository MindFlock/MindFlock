import XCTest
@testable import MindFlock

/// `mindflock://` links: none answers, sends or pairs by itself (T-158).
final class LinkTests: XCTestCase {
    func link(_ s: String) -> AppLink? { AppLink.parse(URL(string: s)!) }

    func testTheRoutes() {
        XCTAssertEqual(link("mindflock://session/docs-refresh"), .session("docs-refresh", computer: nil))
        XCTAssertEqual(link("mindflock://session/docs%20refresh?computer=p1"), .session("docs refresh", computer: "p1"))
        XCTAssertEqual(link("mindflock://needs-you"), .needsYou(card: nil, computer: nil))
        XCTAssertEqual(link("mindflock://needs-you/c_9.0a1b2c3d?computer=p1"), .needsYou(card: "c_9", computer: "p1"),
                       "an answer id becomes the card id")
        XCTAssertEqual(link("mindflock://dispatch?text=update%20the%20changelog"),
                       .dispatch(text: "update the changelog", computer: nil))
        XCTAssertEqual(link("mindflock://computers"), .computers)
        XCTAssertEqual(link("mindflock://pair#abc.def"), .pair)
        XCTAssertNil(link("mindflock://dispatch"), "nothing to put in the box")
        XCTAssertNil(link("mindflock://session"))
        XCTAssertNil(link("mindflock://session/a/b"))
        XCTAssertNil(link("mindflock://answer/c_1?yes=1"), "there is no answering link")
        XCTAssertNil(link("mindflock://send?text=x"), "there is no sending link")
        XCTAssertNil(link("https://example.com/session/x"))
    }

    func testThePagesTheyOpen() {
        XCTAssertEqual(AppLink.session("docs refresh", computer: nil).pagePath, "/m?s=docs%20refresh")
        XCTAssertEqual(AppLink.needsYou(card: nil, computer: nil).pagePath, "/m")
        XCTAssertEqual(AppLink.needsYou(card: "c_9", computer: nil).pagePath, "/m#card=c_9")
        XCTAssertNil(AppLink.dispatch(text: "x", computer: nil).pagePath, "Dispatch text goes to the box, not a page")
    }

    func testTheInboxGivesTextOnce() async {
        await MainActor.run {
            let inbox = SharedInbox()
            inbox.add("one", for: "p1")
            inbox.add("two", for: "p2")
            XCTAssertEqual(inbox.count(for: "p1"), 1)
            XCTAssertEqual(inbox.take(for: "p1"), ["one"])
            XCTAssertEqual(inbox.take(for: "p1"), [])
            XCTAssertEqual(inbox.take(for: "p2"), ["two"])
        }
    }

    /// A Dispatch link only fills the box: no request reaches the computer.
    @MainActor
    func testADispatchLinkNeverSends() async throws {
        let net = FakeComputer()
        let defaults = UserDefaults(suiteName: "t158-" + UUID().uuidString)!
        let store = ComputerStore(store: MemoryStore(), prefix: "t158", defaults: defaults)
        try store.save(FakeDecisions().computer, secrets: ComputerSecrets(credential: "mfp_cred", push: nil))
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("link-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let relay = PhoneRelay(base: URL(string: "https://relay.test")!, transport: FakeRelay(), store: store.store,
                               prefix: "t158", folder: folder, env: "production")
        let m = AppModel(store: store, client: PairClient(transport: net),
                         reach: ReachModel(network: FakeProbe(.init(pathUp: true, tailnetUp: true)),
                                           lastReached: LastReached(defaults: defaults),
                                           snapshots: SnapshotStore(folder: folder), outbox: HeldDispatch(folder: folder)),
                         lock: LockController(defaults: defaults, auth: FakeAuth()), relay: relay)
        m.reloadComputers()
        m.select("p-laptop")
        m.openLink(.dispatch(text: "update the changelog", computer: nil))
        XCTAssertEqual(m.sharedInbox.count(for: "p-laptop"), 1)
        try await Task.sleep(nanoseconds: 300_000_000)
        XCTAssertFalse(net.requests.contains { $0.0.url?.path == "/api/dispatch" }, "a link never sends")
        XCTAssertEqual(m.webShellTakeShared()["items"] as? [String], ["update the changelog"])
    }
}

/// One text to Dispatch from the share sheet or Siri: its own request id
/// when the computer takes them, and only then a repeat (T-158).
final class DispatchPostTests: XCTestCase {
    let origin = Origin("https://studio-laptop.tail1234.ts.net")!

    func testItCarriesItsRequestIDAndARepeatGoesOnce() async {
        let fake = FakeDispatch()
        fake.takesRequestIDs = true
        let post = DispatchPost(client: PairClient(transport: fake))
        let id = DispatchIDs.newRequestID()
        fake.loseAnswerAfterKeeping = true
        let first = await post.send("ship it", requestID: id, origin: origin, credential: "mfp_cred")
        XCTAssertEqual(first, .lost(canRepeat: true))
        fake.loseAnswerAfterKeeping = false
        let again = await post.send("ship it", requestID: id, origin: origin, credential: "mfp_cred")
        XCTAssertEqual(again, .landedEarlier)
        XCTAssertEqual(fake.kept, 1)
        XCTAssertEqual(fake.postIDs, [id, id])
    }

    func testAnOlderComputerGetsNoIDAndNoRepeat() async {
        let fake = FakeDispatch()
        let post = DispatchPost(client: PairClient(transport: fake))
        fake.loseAnswerAfterKeeping = true
        let out = await post.send("ship it", requestID: DispatchIDs.newRequestID(), origin: origin, credential: "mfp_cred")
        XCTAssertEqual(out, .lost(canRepeat: false))
        XCTAssertEqual(fake.postIDs, [nil])
    }

    func testRefusalsAndNoDispatch() async {
        let fake = FakeDispatch()
        fake.postStatus = 400
        let post = DispatchPost(client: PairClient(transport: fake))
        let out = await post.send("x", requestID: DispatchIDs.newRequestID(), origin: origin, credential: "mfp_cred")
        XCTAssertEqual(out, .refused("Empty message."))
        let none = FakeDispatch()
        none.listStatus = 404
        let out2 = await DispatchPost(client: PairClient(transport: none))
            .send("x", requestID: DispatchIDs.newRequestID(), origin: origin, credential: "mfp_cred")
        XCTAssertEqual(out2, .noDispatch)
        let down = FakeDispatch()
        down.down = true
        let out3 = await DispatchPost(client: PairClient(transport: down))
            .send("x", requestID: DispatchIDs.newRequestID(), origin: origin, credential: "mfp_cred")
        XCTAssertEqual(out3, .notSent)
    }
}

/// The share sheet: where it goes, what goes, and one press (T-158).
@MainActor
final class ShareTests: XCTestCase {
    func testTheSharedPartsBecomeOneText() {
        XCTAssertEqual(SharedText.join(["Read this", "https://example.com/a", "  ", "https://example.com/a"]).text,
                       "Read this\nhttps://example.com/a")
        XCTAssertEqual(SharedText.join(["Title", "Title and more"]).text, "Title and more")
        XCTAssertEqual(SharedText.join([String(repeating: "x", count: 30_000)]).text.count, 20_000)
    }

    func sender(_ net: FakeShareComputer, canType: Bool = true) throws -> ShareSender {
        let store = ComputerStore(store: MemoryStore(), prefix: "t158", defaults: UserDefaults(suiteName: "t158-" + UUID().uuidString)!)
        var c = net.decisions.computer
        c.canType = canType
        try store.save(c, secrets: ComputerSecrets(credential: "mfp_cred", push: nil))
        let shown = ShownComputer(folder: FileManager.default.temporaryDirectory.appendingPathComponent("share-" + UUID().uuidString))
        return ShareSender(store: store, client: PairClient(transport: net), shown: shown)
    }

    func testItSendsToTheShownComputersDispatchOnce() async throws {
        let net = FakeShareComputer()
        net.dispatch.takesRequestIDs = true
        let model = ShareModel(sender: try sender(net))
        await model.load(SharedText.join(["https://example.com/bug/42"]))
        XCTAssertEqual(model.targetComputer?.name, "studio-laptop", "it shows where it goes")
        model.line = "Look at this"
        XCTAssertEqual(model.text, "https://example.com/bug/42\nLook at this")
        XCTAssertTrue(model.canSend)
        await model.send()
        XCTAssertEqual(model.result, .sent("Sent to Dispatch on studio-laptop."))
        XCTAssertFalse(model.canSend, "sent: no second send")
        XCTAssertEqual(net.dispatch.posts, ["https://example.com/bug/42\nLook at this"])
        XCTAssertEqual(net.dispatch.postIDs, [model.requestID])
    }

    func testALostAnswerRepeatsTheSameRequest() async throws {
        let net = FakeShareComputer()
        net.dispatch.takesRequestIDs = true
        net.dispatch.loseAnswerAfterKeeping = true
        let model = ShareModel(sender: try sender(net))
        await model.load(SharedText.join(["ship it"]))
        await model.send()
        XCTAssertEqual(model.result, .notSent("No word back from studio-laptop. Sending again is safe: it goes once."))
        XCTAssertTrue(model.canSend)
        net.dispatch.loseAnswerAfterKeeping = false
        await model.send()
        XCTAssertEqual(model.result, .sent("It had already reached studio-laptop. It was not sent again."))
        XCTAssertEqual(net.dispatch.kept, 1)
    }

    func testWithoutRequestIDsALostAnswerIsNotSentAgain() async throws {
        let net = FakeShareComputer()
        net.dispatch.loseAnswerAfterKeeping = true
        let model = ShareModel(sender: try sender(net))
        await model.load(SharedText.join(["ship it"]))
        await model.send()
        guard case .unknown = model.result else { return XCTFail("not known") }
        XCTAssertFalse(model.canSend)
    }

    func testAnAnswerOnlyPhoneDoesNotSend() async throws {
        let net = FakeShareComputer()
        let model = ShareModel(sender: try sender(net, canType: false))
        await model.load(SharedText.join(["ship it"]))
        await model.send()
        XCTAssertEqual(model.result, .notSent("This iPhone may only answer on studio-laptop, so it can't send to Dispatch."))
        XCTAssertTrue(net.dispatch.posts.isEmpty)
    }
}

/// A computer that proves itself (`FakeDecisions`) and has Dispatch (`FakeDispatch`).
final class FakeShareComputer: HTTPTransport {
    let decisions = FakeDecisions()
    let dispatch = FakeDispatch()
    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        if request.url?.path == "/api/mobile/hello" { return try await decisions.send(request) }
        return try await dispatch.send(request)
    }
}

/// Following a session: the computer's answers, one at a time (T-158).
@MainActor
final class FollowTests: XCTestCase {
    func answer(_ status: Int, _ json: [String: Any]) -> PairClient.Answer { PairClient.Answer(status: status, json: json) }

    func testTheComputersAnswers() {
        let aid = String(repeating: "a", count: 32)
        XCTAssertEqual(try? FollowController.result(answer(200, ["ok": true, "activity_id": aid]), on: true).get(), aid)
        XCTAssertEqual(FollowController.result(answer(200, ["ok": true]), on: true), .failure(.notTaken))
        XCTAssertEqual(FollowController.result(answer(404, ["detail": "Not Found"]), on: true), .failure(.unsupported),
                       "an older computer without the route")
        XCTAssertEqual(FollowController.result(answer(500, [:]), on: true), .failure(.notTaken))
        XCTAssertEqual(try? FollowController.result(answer(200, ["ok": true]), on: false).get(), "")
        XCTAssertEqual(FollowController.result(answer(409, ["error": "Too many", "code": "too_many"]), on: true), .failure(.tooMany))
        XCTAssertEqual(FollowController.result(answer(404, ["error": "No such session"]), on: true), .failure(.noSession))
        XCTAssertEqual(FollowController.result(answer(401, ["signed_out": true]), on: true), .failure(.signedOut))
    }

    func testOneSessionAtATime() async throws {
        let net = FakeFollow()
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("follow-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let relay = PhoneRelay(base: URL(string: "https://relay.test")!, transport: FakeRelay(), store: MemoryStore(),
                               prefix: "t158", folder: folder, env: "production")
        let f = FollowController(relay: relay, client: PairClient(transport: net), folder: folder)
        let origin = Origin("https://studio-laptop.tail1234.ts.net")!
        f.reach = { _ in (origin, "mfp_cred", FakeDecisions().computer) }
        let r1 = await f.follow("docs-refresh", on: "p1")
        XCTAssertEqual(r1["ok"] as? Bool, true)
        XCTAssertEqual(f.followed?.session, "docs-refresh")
        let r2 = await f.follow("api-auth", on: "p1")
        XCTAssertEqual(r2["ok"] as? Bool, true)
        XCTAssertEqual(net.bodies.map { "\($0["session"]!) \($0["on"]!)" },
                       ["docs-refresh 1", "docs-refresh 0", "api-auth 1"], "a second Follow replaces the first")
        XCTAssertEqual(net.auth, ["Bearer mfp_cred"])
        net.next = (409, ["error": "Too many", "code": "too_many"])
        _ = await f.unfollow()
        let r3 = await f.follow("third", on: "p1")
        XCTAssertEqual(r3["error"] as? String, "too_many")
        XCTAssertNil(f.followed)
    }
}

final class FakeFollow: HTTPTransport {
    var bodies: [[String: Any]] = []
    var auth: Set<String> = []
    var next: (Int, [String: Any])?
    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        XCTAssertEqual(request.url?.path, "/api/mobile/follow")
        let body = (request.httpBody.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]) ?? [:]
        bodies.append(body)
        auth.insert(request.value(forHTTPHeaderField: "Authorization") ?? "")
        let on = body["on"] as? Bool ?? false
        var (status, json) = (200, ["ok": true, "activity_id": String(repeating: "b", count: 32)] as [String: Any])
        if on, let n = next { (status, json) = n }
        return (try JSONSerialization.data(withJSONObject: json),
                HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: "HTTP/1.1", headerFields: nil)!)
    }
}

/// What Siri says (T-158).
final class IntentWordsTests: XCTestCase {
    func testWhatNeedsMeSays() {
        let at = Date(timeIntervalSince1970: 1_800_000_000)
        var s = FlockSummary(computerID: "p1", computerName: "studio-laptop", at: at, count: 3,
                             top: .init(id: "c.0a1b2c3d", kind: "k-permission", headline: "Run npm install?"))
        XCTAssertEqual(IntentSupport.say(s, policy: LockScreenPolicy(), now: at, fresh: true),
                       "3 need you on studio-laptop. On top: Run npm install?")
        XCTAssertEqual(IntentSupport.say(s, policy: LockScreenPolicy(choice: .onlyNeedsYou, previews: .always), now: at, fresh: true),
                       "3 need you on studio-laptop.")
        XCTAssertTrue(IntentSupport.say(s, policy: LockScreenPolicy(), now: at.addingTimeInterval(600), fresh: false)
            .hasPrefix("As of "), "an old count says its time")
        s.count = nil
        XCTAssertEqual(IntentSupport.say(s, policy: LockScreenPolicy(), now: at, fresh: true),
                       "studio-laptop didn't say how many need you.", "a computer's name keeps its own case")
        s.count = 0
        XCTAssertEqual(IntentSupport.say(s, policy: LockScreenPolicy(), now: at, fresh: true), "Nothing needs you on studio-laptop.")
    }
}
