import CryptoKit
import SwiftUI
import XCTest
@testable import MindFlock

/// The summary the widgets and Siri show (`GET /api/mobile/summary`), the
/// words they say, and the Lock Screen policy (T-158).
final class SummaryTests: XCTestCase {
    var folder: URL!
    override func setUp() { folder = FileManager.default.temporaryDirectory.appendingPathComponent("glance-" + UUID().uuidString) }
    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    let full: [String: Any] = [
        "v": 1, "at": 1_800_000_000, "computer": ["name": "studio-laptop"], "count": 3,
        "counts": ["incoming": 2, "routes": 4, "needs": 3],
        "top": ["id": "c_9.0a1b2c3d", "kind": "k-permission", "headline": "Run npm install?"],
        "usage": "Claude 42%",
        "computers": [["name": "mac-mini", "state": "off"], ["name": "ci-box", "state": "no_access"],
                      ["name": "old", "state": "bogus"]],
    ]

    func testAFullSummary() throws {
        let s = try XCTUnwrap(FlockSummary.parse(full, computerID: "p1", fallbackName: "x"))
        XCTAssertEqual(s.computerName, "studio-laptop")
        XCTAssertEqual(s.at, Date(timeIntervalSince1970: 1_800_000_000))
        XCTAssertEqual(s.count, 3)
        XCTAssertEqual([s.incoming, s.onRoutes, s.needYou], [2, 4, 3])
        XCTAssertEqual(s.top?.id, "c_9.0a1b2c3d")
        XCTAssertEqual(s.top?.cardID, "c_9")
        XCTAssertEqual(s.usage, "Claude 42%")
        XCTAssertEqual(s.computers.map(\.state), ["off", "no_access", nil])
    }

    /// An empty part is not known, never zero.
    func testEmptyPartsAreNotKnown() throws {
        let s = try XCTUnwrap(FlockSummary.parse(["v": 1, "at": "2027-01-15T10:00:00Z", "counts": [:], "top": NSNull(),
                                                  "count": NSNull(), "usage": ""],
                                                 computerID: "p1", fallbackName: "studio-laptop"))
        XCTAssertNil(s.count)
        XCTAssertNil(s.incoming)
        XCTAssertNil(s.onRoutes)
        XCTAssertNil(s.needYou)
        XCTAssertNil(s.top)
        XCTAssertNil(s.usage)
        XCTAssertEqual(s.computerName, "studio-laptop")
        XCTAssertEqual(s.at, ISO8601DateFormatter().date(from: "2027-01-15T10:00:00Z"))
        XCTAssertEqual(GlanceWords.count(s.count), "–")
    }

    func testOnlyVersion1IsRead() {
        XCTAssertNil(FlockSummary.parse(["v": 2, "count": 1], computerID: "p", fallbackName: "x"))
        XCTAssertNil(FlockSummary.parse(["count": 1], computerID: "p", fallbackName: "x"))
        XCTAssertNil(FlockSummary.parse(nil, computerID: "p", fallbackName: "x"))
    }

    /// A newer push count for the shown computer is kept; it drops the parts
    /// the note does not carry when the count changed.
    func testThePushCountFollowsWithinOnePush() throws {
        let store = SummaryStore(folder: folder)
        let s = try XCTUnwrap(FlockSummary.parse(full, computerID: "p1", fallbackName: "x"))
        XCTAssertTrue(store.keep(s))
        XCTAssertFalse(store.heard(count: 5, from: "p2", at: s.at.addingTimeInterval(10)), "another computer")
        XCTAssertFalse(store.heard(count: 5, from: "p1", at: s.at.addingTimeInterval(-10)), "older than what is kept")
        XCTAssertTrue(store.heard(count: 4, from: "p1", at: s.at.addingTimeInterval(10)))
        let now = try XCTUnwrap(store.current)
        XCTAssertEqual(now.count, 4)
        XCTAssertEqual(now.needYou, 4)
        XCTAssertNil(now.top, "the old top card is not shown with a new count")
        XCTAssertNil(now.incoming)
        XCTAssertEqual(now.at, s.at.addingTimeInterval(10))
        // An older fetched summary never replaces a newer one of the same computer.
        XCTAssertFalse(store.keep(s))
        store.forget("p1")
        XCTAssertNil(store.current)
    }

    func testAsOfAlwaysSaysWhen() {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(identifier: "UTC")!
        let now = Date(timeIntervalSince1970: 1_800_000_000)
        XCTAssertTrue(GlanceWords.asOf(now.addingTimeInterval(-60), now: now, calendar: cal).hasPrefix("As of "))
        XCTAssertTrue(GlanceWords.asOf(now.addingTimeInterval(-86_400), now: now, calendar: cal).hasPrefix("As of yesterday "))
        XCTAssertFalse(GlanceWords.asOf(now.addingTimeInterval(-5 * 86_400), now: now, calendar: cal).contains(":"))
    }

    func testFreshness() throws {
        let s = try XCTUnwrap(FlockSummary.parse(full, computerID: "p1", fallbackName: "x"))
        XCTAssertTrue(s.isFresh(now: s.at.addingTimeInterval(299)))
        XCTAssertFalse(s.isFresh(now: s.at.addingTimeInterval(301)))
    }

    /// Nothing on the Lock Screen shows more than the person allowed.
    func testTheTopLineFollowsThePolicy() throws {
        let s = try XCTUnwrap(FlockSummary.parse(full, computerID: "p1", fallbackName: "x"))
        XCTAssertEqual(GlanceWords.topLine(s, policy: LockScreenPolicy()), "Run npm install?")
        let minimal = LockScreenPolicy(choice: .onlyNeedsYou, previews: .always)
        XCTAssertEqual(GlanceWords.topLine(s, policy: minimal), GlanceWords.openToSee)
        XCTAssertFalse(GlanceWords.inline(s, now: s.at).contains("npm"))
        var none = s
        none.count = 0
        XCTAssertEqual(GlanceWords.topLine(none, policy: LockScreenPolicy()), GlanceWords.nothingWaits)
        none.count = nil
        XCTAssertEqual(GlanceWords.topLine(none, policy: LockScreenPolicy()), GlanceWords.openToSee)
        XCTAssertTrue(GlanceWords.inline(none, now: s.at).contains("–"))
    }

    func testThePolicyIsTheStricterOfBoth() {
        XCTAssertTrue(LockScreenPolicy(choice: .sessionAndHeadline, previews: .always).showsNames)
        XCTAssertFalse(LockScreenPolicy(choice: .sessionAndHeadline, previews: .never).showsNames)
        XCTAssertFalse(LockScreenPolicy(choice: .onlyNeedsYou, previews: .always).showsNames)
        XCTAssertTrue(LockScreenPolicy(choice: .sessionAndHeadline, previews: .whenUnlocked).namesOnlyUnlocked)
        let store = LockScreenStore(folder: folder)
        XCTAssertEqual(store.policy, LockScreenPolicy())
        store.set(choice: .onlyNeedsYou)
        store.set(previews: .never)
        XCTAssertEqual(store.policy, LockScreenPolicy(choice: .onlyNeedsYou, previews: .never))
    }

    /// The person's choice also hides names on a notification; the buttons stay.
    func testANotificationHidesNamesWhenAsked() throws {
        let m = SealedNoteTests.message()
        let blob = try SealedNoteTests.seal(m, kind: "k-stop")
        let rec = PushPairingRecord(id: "p1", name: "studio-laptop", canType: true,
                                    keys: PushKeys(phonePrivate: Data(count: 32), computerPublic: Data(count: 32),
                                                   aeadKey: SealedNoteTests.aeadKey, senderToken: String(repeating: "a", count: 64)))
        let inbox = NoteInbox(folder: folder, clock: { Date(timeIntervalSince1970: SealedNoteTests.iat + 60) })
        let o = NoteOpener.open(["k": "k-stop", "c": blob], pairings: [rec], inbox: inbox,
                                policy: LockScreenPolicy(choice: .onlyNeedsYou, previews: .always))
        XCTAssertEqual(o.content.title, "MindFlock")
        XCTAssertEqual(o.content.body, "A session needs you")
        XCTAssertFalse(o.content.body.contains("Step 3"))
        XCTAssertEqual(o.content.actions.yes, "All good")
        // The badge is the count the widgets follow.
        let store = SummaryStore(folder: folder)
        store.keep(FlockSummary(computerID: "p1", computerName: "studio-laptop",
                                at: Date(timeIntervalSince1970: SealedNoteTests.iat - 60), count: 1))
        XCTAssertTrue(NoteOpener.keepCount(o, store: store))
        XCTAssertEqual(store.current?.count, 4)
    }

    func testAnswerIDs() {
        XCTAssertEqual(AnswerID.cardID("c_1.0a1b2c3d"), "c_1")
        XCTAssertTrue(AnswerID.sameCard("c_1.0a1b2c3d", "c_1"))
        XCTAssertTrue(AnswerID.sameCard("c_1.0a1b2c3d", "c_1.ffffffff"))
        XCTAssertFalse(AnswerID.sameCard("c_1.0a1b2c3d", "c_2"))
    }
}

/// The Live Activity's drawing rules (relay/CONTRACT.md §3.4; reference
/// `e2e.ActivityView`), with the contract's vectors and states sealed here.
final class ActivityMemoryTests: XCTestCase {
    var folder: URL!
    var now: TimeInterval = SealedNoteTests.iat + 60
    let aid = SealedNoteTests.activityID
    var pairings: [(id: String, key: Data)] { [(id: "other", key: Data(repeating: 7, count: 32)),
                                               (id: "p1", key: SealedNoteTests.aeadKey)] }

    override func setUp() { folder = FileManager.default.temporaryDirectory.appendingPathComponent("act-" + UUID().uuidString) }
    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    var memory: ActivityMemory { ActivityMemory(folder: folder, clock: { [unowned self] in Date(timeIntervalSince1970: self.now) }) }

    static func seal(_ m: [String: Any], aad: Data, key: Data = SealedNoteTests.aeadKey) throws -> String {
        let json = try JSONSerialization.data(withJSONObject: m, options: [.sortedKeys])
        var padded = Data([UInt8(json.count >> 8), UInt8(json.count & 0xff)]) + json
        let size = try XCTUnwrap([256, 512, 1024].first { $0 >= padded.count })
        padded += Data(count: size - padded.count)
        let box = try AES.GCM.seal(padded, using: SymmetricKey(data: key), authenticating: aad)
        return (Data([0x01]) + box.combined!).base64EncodedString()
    }

    func state(_ seq: Int, event: String = "update", aid: String? = nil, exp: Int? = nil,
               body: [String: Any] = ["step": "Run the tests", "n": 3, "of": 5, "state": "working",
                                      "dots": ["done", "done", "now", "todo", "todo"]]) throws -> String {
        let id = aid ?? self.aid
        let iat = Int(SealedNoteTests.iat)
        return try Self.seal(["v": 3, "mid": UUID().uuidString, "iat": iat, "exp": exp ?? iat + 28_800,
                              "aid": id, "event": event, "seq": seq, "state": body],
                             aad: SealedNote.aadActivityState(id))
    }

    func testTheVectorsDraw() throws {
        let v = try memory.draw(attributes: SealedNoteTests.attributesBlob, state: SealedNoteTests.stateBlob,
                                pairings: pairings).get()
        XCTAssertEqual(v.aid, aid)
        XCTAssertEqual(v.pairing, "p1")
        XCTAssertEqual(v.title, "Example session")
        XCTAssertEqual(v.step, "Example step")
        XCTAssertEqual(v.seq, 1)
    }

    /// The newest state wins; an older or equal one draws the newest.
    func testOnlyTheNewestStateIsDrawn() throws {
        let a = SealedNoteTests.attributesBlob
        XCTAssertEqual(try memory.draw(attributes: a, state: try state(2), pairings: pairings).get().seq, 2)
        let old = try state(1, body: ["step": "An older step"])
        let drawn = try memory.draw(attributes: a, state: old, pairings: pairings).get()
        XCTAssertEqual(drawn.seq, 2)
        XCTAssertEqual(drawn.step, "Run the tests")
        XCTAssertEqual(drawn.stepLine, "Step 3 of 5")
        XCTAssertEqual(drawn.dots.count, 5)
    }

    /// Once an end is opened it is always drawn: nothing brings it back.
    func testAnEndStays() throws {
        let a = SealedNoteTests.attributesBlob
        _ = try memory.draw(attributes: a, state: try state(3, event: "end", body: ["state": "done"]), pairings: pairings).get()
        let later = try memory.draw(attributes: a, state: try state(9), pairings: pairings).get()
        XCTAssertTrue(later.ended)
        XCTAssertTrue(memory.isReplay(aid: aid, instance: "ios-1"), "an activity for an ended id is ended at once")
    }

    func testEveryRefusal() throws {
        let a = SealedNoteTests.attributesBlob
        // Another activity's state, moved by the relay: does not open.
        let otherAID = String(repeating: "f", count: 32)
        let moved = try state(1, aid: otherAID)
        if case .failure(.state(.cannotOpen)) = memory.draw(attributes: a, state: moved, pairings: pairings) {} else {
            XCTFail("a state sealed for another activity must not open")
        }
        // No pairing's key.
        if case .failure(.cannotOpen) = memory.draw(attributes: a, state: try state(1), pairings: [pairings[0]]) {} else {
            XCTFail("wrong key")
        }
        // An expired state that would be the newest.
        if case .failure(.expired) = memory.draw(attributes: a, state: try state(1, exp: Int(now) - 1), pairings: pairings) {} else {
            XCTFail("expired")
        }
        // A bad event, a negative seq.
        let iat = Int(SealedNoteTests.iat)
        let badEvent = try Self.seal(["v": 3, "mid": "m", "iat": iat, "exp": iat + 100, "aid": aid, "event": "boom", "seq": 1],
                                     aad: SealedNote.aadActivityState(aid))
        if case .failure(.badEvent) = memory.draw(attributes: a, state: badEvent, pairings: pairings) {} else { XCTFail("event") }
        let badSeq = try Self.seal(["v": 3, "mid": "m", "iat": iat, "exp": iat + 100, "aid": aid, "event": "update", "seq": -1],
                                   aad: SealedNote.aadActivityState(aid))
        if case .failure(.badSeq) = memory.draw(attributes: a, state: badSeq, pairings: pairings) {} else { XCTFail("seq") }
        // From the future.
        now = SealedNoteTests.iat - 3600
        if case .failure(.attributes(.fromTheFuture)) = memory.draw(attributes: a, state: try state(1), pairings: pairings) {} else {
            XCTFail("future")
        }
    }

    /// An entry goes once its newest state has expired.
    func testEntriesArePrunedAfterTheirExp() throws {
        _ = try memory.draw(attributes: SealedNoteTests.attributesBlob, state: try state(1), pairings: pairings).get()
        XCTAssertNotNil(memory.entry(aid))
        now = SealedNoteTests.iat + 28_801
        memory.prune(now: Int(now))
        XCTAssertNil(memory.entry(aid))
    }

    /// Rule 5: a second iOS activity for an id already shown is a replay.
    func testAReplayedStartIsSpotted() throws {
        XCTAssertFalse(memory.isReplay(aid: aid, instance: "ios-1"), "nothing known yet")
        _ = try memory.draw(attributes: SealedNoteTests.attributesBlob, state: try state(0, event: "start"), pairings: pairings).get()
        XCTAssertFalse(memory.isReplay(aid: aid, instance: "ios-1"))
        XCTAssertFalse(memory.isReplay(aid: aid, instance: "ios-1"), "the same one again")
        XCTAssertTrue(memory.isReplay(aid: aid, instance: "ios-2"))
    }

    /// The Lock Screen view shows names only as far as allowed.
    func testTheLockScreenViewFollowsThePolicy() throws {
        let body: [String: Any] = ["step": "Ship it", "n": 4, "of": 5, "state": "needs_you", "headline": "Push to main?",
                                   "dots": ["done", "done", "done", "you", "todo"]]
        let v = try memory.draw(attributes: SealedNoteTests.attributesBlob, state: try state(1, body: body), pairings: pairings).get()
        let full = FollowLockView(view: v, policy: LockScreenPolicy(choice: .sessionAndHeadline, previews: .always))
        XCTAssertEqual(full.title, "Example session")
        XCTAssertEqual(full.stepLine, "Step 4 of 5 · Ship it")
        XCTAssertEqual(full.question, "Push to main?")
        let minimal = FollowLockView(view: v, policy: LockScreenPolicy(choice: .onlyNeedsYou, previews: .always))
        XCTAssertEqual(minimal.title, "A session you follow")
        XCTAssertEqual(minimal.stepLine, "Step 4 of 5")
        XCTAssertEqual(minimal.question, "A session needs you")
        let unopened = FollowLockView(view: nil, policy: LockScreenPolicy())
        XCTAssertEqual(unopened.title, "MindFlock")
        XCTAssertNil(unopened.question)
    }
}

/// Draws the widget and Lock Screen views to PNGs, light and dark, at the
/// default and a large text size, when `TEST_RUNNER_MF_SHOTS` names a folder
/// (for a person to look at; nothing is asserted about pixels).
@MainActor
final class GlanceShotTests: XCTestCase {
    func testDrawTheGlanceViews() throws {
        guard let dir = ProcessInfo.processInfo.environment["MF_SHOTS"] else { throw XCTSkip("set TEST_RUNNER_MF_SHOTS") }
        let folder = URL(fileURLWithPath: dir)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let now = Date()
        let fresh = FlockSummary(computerID: "p1", computerName: "studio-laptop", at: now.addingTimeInterval(-60), count: 3,
                                 incoming: 2, onRoutes: 4, needYou: 3,
                                 top: .init(id: "c_9.0a1b2c3d", kind: "k-permission", headline: "Run npm install in api-auth?"),
                                 usage: "Claude 42%",
                                 computers: [.init(name: "mac-mini", state: "off")])
        let old = FlockSummary(computerID: "p1", computerName: "studio-laptop", at: now.addingTimeInterval(-3 * 3600), count: 3)
        let unknown = FlockSummary(computerID: "p1", computerName: "studio-laptop", at: now.addingTimeInterval(-60), count: nil)
        let full = LockScreenPolicy()
        let minimal = LockScreenPolicy(choice: .onlyNeedsYou, previews: .always)
        let follow = FollowView(aid: String(repeating: "a", count: 32), pairing: "p1", event: "update", seq: 4, exp: 0,
                                title: "docs-refresh", step: "Run the tests", stepNumber: 3, stepCount: 5,
                                state: "needs_you", headline: "Push to main?", dots: ["done", "done", "you", "todo", "todo"])
        let shots: [(String, CGSize, AnyView)] = [
            ("small", CGSize(width: 170, height: 170), AnyView(NeedsYouSmallView(summary: fresh, policy: full, now: now))),
            ("small-old", CGSize(width: 170, height: 170), AnyView(NeedsYouSmallView(summary: old, policy: full, now: now))),
            ("small-unknown", CGSize(width: 170, height: 170), AnyView(NeedsYouSmallView(summary: unknown, policy: full, now: now))),
            ("small-none", CGSize(width: 170, height: 170), AnyView(NeedsYouSmallView(summary: nil, policy: full, now: now))),
            ("medium", CGSize(width: 364, height: 170), AnyView(FlockMediumView(summary: fresh, policy: full, now: now))),
            ("medium-minimal", CGSize(width: 364, height: 170), AnyView(FlockMediumView(summary: fresh, policy: minimal, now: now))),
            ("medium-old", CGSize(width: 364, height: 170), AnyView(FlockMediumView(summary: old, policy: full, now: now))),
            ("circular", CGSize(width: 76, height: 76), AnyView(NeedsYouCircularView(summary: fresh, now: now))),
            ("follow", CGSize(width: 364, height: 160), AnyView(FollowLockView(view: follow, policy: full))),
            ("follow-minimal", CGSize(width: 364, height: 160), AnyView(FollowLockView(view: follow, policy: minimal))),
        ]
        for (name, size, view) in shots {
            for scheme in [ColorScheme.light, .dark] {
                for (tag, type) in [("", DynamicTypeSize.large), ("-xxxl", .xxxLarge)] {
                    // The system's widget margins, which ImageRenderer does not add.
                    let pad: CGFloat = size.width < 100 ? 6 : 16
                    let framed = view.padding(pad).frame(width: size.width, height: size.height)
                        .background(Color("Background"))
                        .environment(\.colorScheme, scheme)
                        .environment(\.dynamicTypeSize, type)
                    let r = ImageRenderer(content: framed)
                    r.scale = 2
                    let png = try XCTUnwrap(r.uiImage?.pngData())
                    try png.write(to: folder.appendingPathComponent("\(name)-\(scheme == .dark ? "dark" : "light")\(tag).png"))
                }
            }
        }
    }
}

/// The two native screens T-158 adds, drawn in a real window (Forms do not
/// draw in ImageRenderer), when `TEST_RUNNER_MF_SHOTS` names a folder.
@MainActor
final class ScreenShotTests: XCTestCase {
    func draw<V: View>(_ view: V, _ name: String, scheme: UIUserInterfaceStyle, type: UIContentSizeCategory = .large) async throws {
        guard let dir = ProcessInfo.processInfo.environment["MF_SHOTS"] else { throw XCTSkip("set TEST_RUNNER_MF_SHOTS") }
        let folder = URL(fileURLWithPath: dir)
        try FileManager.default.createDirectory(at: folder, withIntermediateDirectories: true)
        let host = UIHostingController(rootView: view)
        let scene = try XCTUnwrap(UIApplication.shared.connectedScenes.first as? UIWindowScene)
        let window = UIWindow(windowScene: scene)
        window.frame = CGRect(x: 0, y: 0, width: 393, height: 852)
        window.overrideUserInterfaceStyle = scheme
        host.traitOverrides.preferredContentSizeCategory = type
        window.rootViewController = host
        window.makeKeyAndVisible()
        try await Task.sleep(nanoseconds: 600_000_000)
        let image = UIGraphicsImageRenderer(bounds: window.bounds).image { _ in
            window.drawHierarchy(in: window.bounds, afterScreenUpdates: true)
        }
        try XCTUnwrap(image.pngData()).write(to: folder.appendingPathComponent("\(name).png"))
        window.isHidden = true
    }

    func testDrawTheShareSheet() async throws {
        let net = FakeShareComputer()
        let store = ComputerStore(store: MemoryStore(), prefix: "t158", defaults: UserDefaults(suiteName: "t158-" + UUID().uuidString)!)
        try store.save(net.decisions.computer, secrets: ComputerSecrets(credential: "mfp_cred", push: nil))
        let shown = ShownComputer(folder: FileManager.default.temporaryDirectory.appendingPathComponent("shot-" + UUID().uuidString))
        let model = ShareModel(sender: ShareSender(store: store, client: PairClient(transport: net), shown: shown))
        await model.load(SharedText.join(["Flaky login test on CI", "https://github.com/example/app/issues/42"], skipped: 1))
        try await draw(ShareView(model: model), "share-light", scheme: .light)
        try await draw(ShareView(model: model), "share-dark", scheme: .dark)
        try await draw(ShareView(model: model), "share-xxxl", scheme: .light, type: .accessibilityLarge)
        net.dispatch.takesRequestIDs = true
        model.line = "Look at this before the release"
        await model.send()
        try await draw(ShareView(model: model), "share-sent", scheme: .light)
    }

    func testDrawTheLockScreenSetting() async throws {
        try await draw(NavigationStack { LockScreenSettingsView() }, "lock-screen-setting-light", scheme: .light)
        try await draw(NavigationStack { LockScreenSettingsView() }, "lock-screen-setting-dark", scheme: .dark)
    }
}
