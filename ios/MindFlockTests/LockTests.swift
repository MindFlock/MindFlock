import XCTest
@testable import MindFlock

@MainActor final class FakeAuth: Authenticator {
    var avail: LockAvailability = .biometrics("Face ID")
    var answer = true
    private(set) var asked = 0
    func availability() -> LockAvailability { avail }
    func authenticate(reason: String) async -> Bool { asked += 1; return answer }
}

@MainActor final class LockTests: XCTestCase {
    var defaults: UserDefaults!
    var auth: FakeAuth!

    override func setUp() async throws {
        defaults = UserDefaults(suiteName: "t156-lock-" + UUID().uuidString)
        auth = FakeAuth()
    }

    func lock(paired: Bool = true) -> LockController {
        let l = LockController(defaults: defaults, auth: auth)
        l.hasComputers = { paired }
        return l
    }

    func settle() async { for _ in 0..<5 { await Task.yield() } }

    func testPolicy() {
        let now = Date(timeIntervalSince1970: 10_000)
        XCTAssertTrue(LockPolicy.needsUnlock(.opening, away: now, now: now))
        XCTAssertFalse(LockPolicy.needsUnlock(.never, away: nil, now: now))
        XCTAssertFalse(LockPolicy.needsUnlock(.after5, away: now.addingTimeInterval(-120), now: now))
        XCTAssertTrue(LockPolicy.needsUnlock(.after5, away: now.addingTimeInterval(-301), now: now))
        XCTAssertTrue(LockPolicy.needsUnlock(.after5, away: nil, now: now))
        XCTAssertTrue(LockPolicy.needsUnlock(.after5, away: now.addingTimeInterval(60), now: now), "a clock set back locks")
        XCTAssertTrue(LockPolicy.covers(.after5))
        XCTAssertFalse(LockPolicy.covers(.never))
    }

    func testOnByDefaultAndTheTimingIsKept() {
        let l = lock()
        XCTAssertEqual(l.timing, .opening)
        l.timing = .after5
        XCTAssertEqual(lock().timing, .after5)
    }

    /// Starting with a computer paired: locked, and the page isn't opened
    /// until Face ID says yes.
    func testLaunchLocksAndOpensOnlyAfterUnlock() async {
        auth.answer = false
        let l = lock()
        var opened = 0
        l.launched { opened += 1 }
        XCTAssertTrue(l.locked)
        await settle()
        XCTAssertEqual(auth.asked, 1)
        XCTAssertTrue(l.locked)
        XCTAssertTrue(l.failed)
        XCTAssertEqual(opened, 0, "nothing of the computer before unlocking")
        auth.answer = true
        await l.unlock()
        XCTAssertFalse(l.locked)
        XCTAssertEqual(opened, 1)
    }

    func testNothingPairedOrTheDemoIsNeverLocked() async {
        let l = lock(paired: false)
        var opened = 0
        l.launched { opened += 1 }
        XCTAssertFalse(l.locked)
        XCTAssertEqual(opened, 1)
        l.resigned()
        XCTAssertFalse(l.covered)
    }

    func testNeverDoesNotLockOrCover() {
        defaults.set(LockTiming.never.rawValue, forKey: LockController.timingKey)
        let l = lock()
        var opened = false
        l.launched { opened = true }
        XCTAssertFalse(l.locked)
        XCTAssertTrue(opened)
        l.resigned()
        XCTAssertFalse(l.covered)
    }

    /// The app switcher: covered the moment the app leaves the front, and
    /// uncovered after a mere glance (Control Center) without a lock.
    func testCoverOnLeavingAndOnlyACoverForAGlance() async {
        let l = lock()
        l.launched {}
        await settle()
        XCTAssertFalse(l.locked)
        var changes = 0
        l.onChange = { changes += 1 }
        l.resigned()
        XCTAssertTrue(l.covered)
        XCTAssertEqual(changes, 1, "the cover goes up synchronously")
        l.becameActive()
        XCTAssertFalse(l.covered)
        XCTAssertFalse(l.locked)
    }

    func testReturningFromTheBackgroundLocks() async {
        let l = lock()
        l.launched {}
        await settle()
        l.resigned()
        l.enteredBackground()
        XCTAssertTrue(l.covered)
        l.becameActive()
        XCTAssertTrue(l.locked)
        await settle()
        XCTAssertEqual(auth.asked, 2)
        XCTAssertFalse(l.locked)
    }

    func testAfterFiveMinutesOnlyAfterFiveMinutes() async {
        defaults.set(LockTiming.after5.rawValue, forKey: LockController.timingKey)
        let l = lock()
        let t0 = Date()
        l.enteredBackground(now: t0)
        l.becameActive(now: t0.addingTimeInterval(60))
        XCTAssertFalse(l.locked)
        XCTAssertFalse(l.covered)
        l.enteredBackground(now: t0)
        l.becameActive(now: t0.addingTimeInterval(400))
        XCTAssertTrue(l.locked)
    }

    func testNoPasscodeMeansNoLock() async {
        auth.avail = .none
        let l = lock()
        var opened = false
        l.launched { opened = true }
        XCTAssertFalse(l.locked)
        XCTAssertTrue(opened)
        XCTAssertEqual(auth.asked, 0)
    }
}

/// The demo flock: bundled, marked, and it reaches nothing.
@MainActor final class DemoTests: XCTestCase {
    func testTheDemoIsMarkedAndStartsFresh() {
        let f = DemoFlock()
        XCTAssertEqual(f.snapshot.computerName, "Demo computer")
        XCTAssertEqual(f.snapshot.needYou, 3)
        XCTAssertEqual(f.snapshot.needs.count, 3)
        f.yes(f.cards[0])
        XCTAssertEqual(DemoFlock().cards.count, 3, "each open starts fresh")
    }

    func testYesAndNoChangeOnlyTheCopy() {
        let f = DemoFlock()
        let card = f.cards[0]
        f.no(card, note: "  ")
        XCTAssertEqual(f.cards.count, 3, "a No always carries a note")
        f.no(card, note: "Not on Fridays")
        XCTAssertEqual(f.cards.count, 2)
        XCTAssertEqual(f.effect, "Done in the demo: your note went nowhere.")
        f.yes(f.cards[0])
        XCTAssertEqual(f.cards.count, 1)
        XCTAssertTrue(f.effect?.contains("nothing was sent") == true)
        f.dispatch("tidy the readme")
        XCTAssertTrue(f.sessions.contains { $0.line == "tidy the readme" })
    }

    /// Opening the demo pairs nothing and stores nothing.
    func testOpeningTheDemoTouchesNoComputer() {
        let model = AppModel(store: ComputerStore(store: MemorySecrets(), prefix: "t156-" + UUID().uuidString,
                                                  defaults: UserDefaults(suiteName: "t156-" + UUID().uuidString)!),
                             client: PairClient(transport: NoNetwork()))
        model.openDemo()
        XCTAssertEqual(model.screen, .demo)
        XCTAssertTrue(model.computers.isEmpty)
        XCTAssertTrue(model.allowedOrigins.isEmpty, "the web view's allow-list is unchanged by the demo")
        model.leaveDemo()
        XCTAssertEqual(model.screen, .pair(adding: false))
    }
}

/// A Keychain in memory, for tests that build an `AppModel`.
final class MemorySecrets: SecretStore {
    var items: [String: Data] = [:]
    func read(service: String, account: String) throws -> Data? { items[service + "|" + account] }
    func write(_ data: Data, service: String, account: String) throws { items[service + "|" + account] = data }
    func delete(service: String, account: String) throws { items[service + "|" + account] = nil }
    func accounts(service: String) throws -> [String] {
        items.keys.filter { $0.hasPrefix(service + "|") }.map { String($0.dropFirst(service.count + 1)) }.sorted()
    }
}

/// Fails every request: proves a path makes none.
final class NoNetwork: HTTPTransport {
    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        XCTFail("no request expected: \(request.url?.absoluteString ?? "")")
        throw URLError(.notConnectedToInternet)
    }
}
