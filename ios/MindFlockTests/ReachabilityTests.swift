import XCTest
@testable import MindFlock

/// Every state of docs/iphone.md "When something is wrong" is told apart by
/// evidence, and "can't tell" is its own answer.
final class ReachabilityTests: XCTestCase {
    let tail = Origin("https://studio-laptop.tail1234.ts.net")!
    let tail2 = Origin("https://100.101.102.103")!
    let lan = Origin("https://mac.example.com")!

    func d(_ origins: [Origin], _ attempts: [Attempt], path: Bool?, tailnet: Bool?) -> ReachState? {
        Diagnosis.diagnose(origins: origins, attempts: attempts, network: .init(pathUp: path, tailnetUp: tailnet))
    }

    func testProvenIsReached() {
        XCTAssertNil(d([tail, lan], [.unreachable, .proven], path: true, tailnet: false))
    }

    func testNoNetworkIsOffline() {
        XCTAssertEqual(d([tail], [.unreachable], path: false, tailnet: nil), .offline)
        XCTAssertEqual(d([tail, lan], [.offline, .offline], path: nil, tailnet: nil), .offline)
    }

    func testTailscaleOffNeedsAllThreeFacts() {
        // Every address a tailnet one, all silent, network up, no tailnet address here.
        XCTAssertEqual(d([tail, tail2], [.unreachable, .unreachable], path: true, tailnet: false), .tailscaleOff)
        // Tailscale is on: the computer itself is away.
        XCTAssertEqual(d([tail, tail2], [.unreachable, .unreachable], path: true, tailnet: true), .cantReach)
        // No word on the interfaces: the app says it can't tell.
        XCTAssertEqual(d([tail], [.unreachable], path: true, tailnet: nil), .unsure)
        // No word on the network either.
        XCTAssertEqual(d([tail], [.unreachable], path: nil, tailnet: false), .unsure)
    }

    func testANonTailnetAddressIsCantReach() {
        XCTAssertEqual(d([tail, lan], [.unreachable, .unreachable], path: true, tailnet: false), .cantReach)
        XCTAssertEqual(d([lan], [.unreachable], path: nil, tailnet: nil), .unsure)
    }

    func testOlderMindFlockByItsVersion() {
        XCTAssertEqual(d([tail], [.noHello(version: "0.24.0")], path: true, tailnet: true), .older(version: "0.24.0"))
        // A 404 from something that isn't a MindFlock (no version) is not "older".
        XCTAssertEqual(d([tail], [.noHello(version: nil)], path: true, tailnet: true), .unsure)
        XCTAssertEqual(d([tail], [.noHello(version: "1.2.0")], path: true, tailnet: true), .unsure)
    }

    func testNotProvenAndOddAnswers() {
        XCTAssertEqual(d([tail], [.notProven], path: true, tailnet: true), .notProven)
        XCTAssertEqual(d([tail, lan], [.odd, .unreachable], path: true, tailnet: true), .unsure)
    }

    func testNoHTTPSAddress() {
        XCTAssertEqual(d([], [], path: true, tailnet: true), .noHTTPS)
    }

    func testVersionReading() {
        XCTAssertTrue(Diagnosis.isOlder("0.24.0"))
        XCTAssertTrue(Diagnosis.isOlder("0.9"))
        XCTAssertFalse(Diagnosis.isOlder("1.0.0"))
        XCTAssertFalse(Diagnosis.isOlder("1.0.0rc1"))
        XCTAssertFalse(Diagnosis.isOlder("dev"))
    }

    func testFailuresMapToAttempts() {
        XCTAssertEqual(Diagnosis.attempt(for: PairClient.Failure.offline), .offline)
        XCTAssertEqual(Diagnosis.attempt(for: PairClient.Failure.unreachable), .unreachable)
        XCTAssertEqual(Diagnosis.attempt(for: PairClient.Failure.insecureBlocked), .odd)
    }

    func testEachStateHasItsOwnWords() {
        let states: [ReachState] = [.cantReach, .tailscaleOff, .offline, .signedOut, .older(version: "0.24"),
                                    .notProven, .noHTTPS, .unsure]
        let titles = states.map { ReachWords.of($0, name: "studio-laptop").title + ReachWords.of($0, name: "studio-laptop").body }
        XCTAssertEqual(Set(titles).count, states.count)
        XCTAssertEqual(ReachWords.of(.cantReach, name: "studio-laptop").title, "Can't reach studio-laptop.")
        XCTAssertEqual(ReachWords.of(.older(version: "0.24"), name: "studio-laptop").title, "studio-laptop runs MindFlock 0.24.")
        XCTAssertTrue(ReachWords.of(.unsure, name: "x").body.contains("can't tell"))
    }

    func testTailnetAddressRange() {
        XCTAssertTrue(NetworkWatch.isTailnet([100, 64, 0, 1]))
        XCTAssertTrue(NetworkWatch.isTailnet([100, 127, 255, 254]))
        XCTAssertFalse(NetworkWatch.isTailnet([100, 128, 0, 1]))
        XCTAssertFalse(NetworkWatch.isTailnet([192, 168, 1, 2]))
        XCTAssertNotNil(NetworkWatch.tailnetAddressPresent())
    }

    func testLastReachedWords() {
        var cal = Calendar(identifier: .gregorian)
        cal.timeZone = TimeZone(identifier: "UTC")!
        let now = Date(timeIntervalSince1970: 1_766_000_000)  // 2025-12-17 19:33 UTC
        let earlier = now.addingTimeInterval(-3600)
        XCTAssertEqual(LastReached.words(earlier, now: now, calendar: cal), "6:33 pm")
        XCTAssertEqual(LastReached.words(now.addingTimeInterval(-86400), now: now, calendar: cal), "yesterday 7:33 pm")
        XCTAssertEqual(LastReached.words(now.addingTimeInterval(-86400 * 5), now: now, calendar: cal), "Dec 12, 7:33 pm")
        let lr = LastReached(defaults: UserDefaults(suiteName: "t156-" + UUID().uuidString)!)
        XCTAssertNil(lr.at("c1"))
        lr.mark("c1", at: earlier)
        XCTAssertEqual(lr.at("c1")?.timeIntervalSince1970, earlier.timeIntervalSince1970)
        lr.remove("c1")
        XCTAssertNil(lr.at("c1"))
    }
}

/// The last-seen view keeps names, states, counts and headlines, nothing else.
final class SnapshotTests: XCTestCase {
    let instances: [[String: Any]] = [
        ["title": "quiet-one", "activity": "idle", "task_headline": "Done with the notes",
         "last_turn": "SECRET TERMINAL TEXT", "last_prompt_full": "SECRET PROMPT"],
        ["title": "busy", "activity": "working", "task_headline": "Rebuilding the index"],
        ["title": "docs-refresh", "activity": "waiting", "task_headline": "Rewrite\nGetting started"],
        ["title": "mac-mini::other", "activity": "working"],
        ["title": "guest-locked", "activity": "idle", "locked": true],
    ]
    /// As GET /api/decisions answers (read from a real server: `session` is an object).
    let decisions: [String: Any] = ["count": 1, "parts": "1 waiting",
                                    "cards": [["session": ["title": "docs-refresh", "agent": "claude"],
                                               "headline": "Wants to run git push",
                                               "yes": ["label": "Sure, just this once", "op": "yes"],
                                               "no": ["label": "No thanks…", "op": "no"]]]]

    func testFromTheComputersAnswers() throws {
        let s = try XCTUnwrap(FlockSnapshot.from(instances: instances, decisions: decisions, computerID: "c1",
                                                 computerName: "studio-laptop", at: Date()))
        // As on the page: Working, then Quiet; whoever needs you first in each.
        XCTAssertEqual(s.rows.map(\.title), ["busy", "docs-refresh", "quiet-one"])
        XCTAssertEqual(s.rows.map(\.group), [.working, .quiet, .quiet])
        XCTAssertEqual(s.needs.map(\.title), ["docs-refresh"])
        XCTAssertEqual(s.rows[1].line, "Rewrite Getting started")
        XCTAssertEqual(s.needYou, 1)
        XCTAssertEqual(s.first, "docs-refresh: Wants to run git push")
        let json = String(decoding: try JSONEncoder().encode(s), as: UTF8.self)
        XCTAssertFalse(json.contains("SECRET"), "no terminal text or prompt is ever kept")
        XCTAssertFalse(json.contains("mac-mini"))
    }

    func testNotAListIsNoSnapshot() {
        XCTAssertNil(FlockSnapshot.from(instances: ["error": "x"], decisions: nil, computerID: "c", computerName: "n", at: Date()))
    }

    func testStoreKeepsOnePerComputerAndForgets() throws {
        let folder = FileManager.default.temporaryDirectory.appendingPathComponent("snap-" + UUID().uuidString)
        defer { try? FileManager.default.removeItem(at: folder) }
        let store = SnapshotStore(folder: folder)
        let s = try XCTUnwrap(FlockSnapshot.from(instances: instances, decisions: decisions, computerID: "c1",
                                                 computerName: "studio-laptop", at: Date(timeIntervalSince1970: 100)))
        store.save(s)
        XCTAssertEqual(SnapshotStore(folder: folder).snapshot(for: "c1"), s)
        store.remove(computerID: "c1")
        XCTAssertNil(store.snapshot(for: "c1"))
    }

    func testNotificationPreviewFromTheTopCard() {
        XCTAssertEqual(NotificationPreview.from(decisions: decisions),
                       NotificationPreview(session: "docs-refresh", headline: "Wants to run git push",
                                           yes: "Sure, just this once", no: "No thanks…", sample: false))
        XCTAssertNil(NotificationPreview.from(decisions: ["count": 0, "cards": []]))
        XCTAssertTrue(NotificationPreview.example.sample)
    }
}
