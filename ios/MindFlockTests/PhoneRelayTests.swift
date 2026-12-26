import XCTest
@testable import MindFlock

/// A push relay answering `/v1/register` and `/v1/unregister` as
/// relay/mindflock_relay/app.py does, with answers a test can set.
final class FakeRelay: HTTPTransport {
    struct Call: Equatable { let path: String; let token: String; let body: [String: String] }
    var registerStatus = 200
    var proven: Bool? = false
    var registerError: String?
    var unregisterStatus = 200
    var retryAfter: String?
    var down = false
    var calls: [Call] = []

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let token = String((request.value(forHTTPHeaderField: "Authorization") ?? "").dropFirst("Bearer ".count))
        let body = (request.httpBody.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: String]) ?? [:]
        calls.append(Call(path: request.url!.path, token: token, body: body))
        if down { throw URLError(.cannotConnectToHost) }
        var status = 200
        var json: [String: Any] = ["ok": true]
        if request.url!.path == "/v1/register" {
            status = registerStatus
            if status == 200, let proven { json["proven"] = proven }
            if status != 200 { json = ["error": registerError ?? "rate_limited"] }
        } else if request.url!.path == "/v1/unregister" {
            status = unregisterStatus
            if status != 200 { json = ["error": "rate_limited"] }
        }
        var headers: [String: String] = [:]
        if let retryAfter, status != 200 { headers["Retry-After"] = retryAfter }
        return (try JSONSerialization.data(withJSONObject: json),
                HTTPURLResponse(url: request.url!, statusCode: status, httpVersion: "HTTP/1.1", headerFields: headers)!)
    }

    func paths() -> [String] { calls.map(\.path) }
}

/// The phone's side of the relay (relay/CONTRACT.md §4.1, §4.2, §2.8, §2.9,
/// §6.4; reference `client.PhoneClient` and `tests/unit/relay`).
final class PhoneRelayTests: XCTestCase {
    var folder: URL!
    var store: MemoryStore!
    var relay: FakeRelay!
    var phone: PhoneRelay!
    var words: [(String, ComputerWord)] = []
    var wordAnswer: WordResult = .told
    var now = Date(timeIntervalSince1970: 1_800_000_000)
    let tokenA = String(repeating: "a", count: 64)
    let tokenB = String(repeating: "b", count: 64)

    override func setUp() {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent("relay-" + UUID().uuidString)
        store = MemoryStore()
        relay = FakeRelay()
        words = []
        wordAnswer = .told
        phone = makePhone()
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    func makePhone() -> PhoneRelay {
        let p = PhoneRelay(base: URL(string: "https://relay.test")!, transport: relay, store: store, prefix: "t157",
                           folder: folder, env: "production", clock: { [unowned self] in self.now })
        p.retryInProcess = false
        p.tell = { [unowned self] id, w in self.words.append((id, w)); return self.wordAnswer }
        return p
    }

    func pair(_ id: String, token: String) throws {
        let keys = PushKeys(phonePrivate: Data(count: 32), computerPublic: Data(count: 32), aeadKey: Data(count: 32),
                            senderToken: token)
        try store.write(try JSONEncoder().encode(keys), service: "t157.push", account: id)
    }

    func told() -> [ComputerWord] { words.map(\.1) }

    // MARK: §4.1

    func testNoRegisterWithoutAppleAddress() async throws {
        try pair("A", token: tokenA)
        await phone.launch()
        XCTAssertTrue(relay.calls.isEmpty)
    }

    func testARegisterAnswered200TellsTheComputerProven() async throws {
        try pair("A", token: tokenA)
        relay.proven = false
        await phone.newDeviceToken("ab12")
        XCTAssertEqual(relay.calls, [.init(path: "/v1/register", token: tokenA,
                                           body: ["env": "production", "device_token": "ab12"])])
        XCTAssertEqual(told(), [.registered(proven: false)])
        relay.proven = true
        await phone.launch()
        XCTAssertEqual(told().last, .registered(proven: true))
        XCTAssertNil(phone.state("A").owedTell)
        // An answer without `proven`: prove it, to be safe.
        relay.proven = nil
        await phone.register("A")
        XCTAssertEqual(told().last, .registered(proven: false))
    }

    func testAWordNotHeardIsToldAtTheNextContactAndALaterRegisterReplacesIt() async throws {
        try pair("A", token: tokenA)
        wordAnswer = .notTold
        relay.proven = false
        await phone.newDeviceToken("ab12")
        XCTAssertEqual(phone.state("A").owedTell, false)
        // A relaunch: the word is still owed (it is in the app group).
        phone = makePhone()
        relay.proven = true
        await phone.register("A")
        XCTAssertEqual(phone.state("A").owedTell, true, "the latest register's word replaces the owed one")
        wordAnswer = .told
        await phone.contactComputer("A")
        XCTAssertEqual(told().last, .registered(proven: true))
        XCTAssertNil(phone.state("A").owedTell)
    }

    func testTooManyPairingsIsKeptToTell() async throws {
        try pair("A", token: tokenA)
        relay.registerStatus = 409; relay.registerError = "too_many_pairings"
        await phone.newDeviceToken("ab12")
        XCTAssertTrue(phone.state("A").tooManyPairings)
        XCTAssertTrue(told().isEmpty)
    }

    // MARK: §6.4 and §4.2: the switch

    func testTheSwitchOffUnregistersAndOnRegistersAgain() async throws {
        try pair("A", token: tokenA)
        await phone.newDeviceToken("ab12")
        relay.calls.removeAll()
        _ = await phone.heardSwitch("A", on: true)
        XCTAssertEqual(relay.paths(), [], "no difference from what was acted on: nothing")
        await phone.heardSwitch("A", on: false)
        XCTAssertEqual(relay.paths(), ["/v1/unregister"])
        XCTAssertTrue(phone.state("A").off)
        await phone.launch()
        XCTAssertEqual(relay.paths(), ["/v1/unregister"], "no relay call for it while off")
        await phone.heardSwitch("A", on: false)
        XCTAssertEqual(relay.paths(), ["/v1/unregister"])
        await phone.heardSwitch("A", on: true)
        XCTAssertEqual(relay.paths(), ["/v1/unregister", "/v1/register"])
        XCTAssertFalse(phone.state("A").off)
    }

    func testAnUnregisterIsCalledAgainUntil200AndSwitchingOnCancelsIt() async throws {
        try pair("A", token: tokenA)
        await phone.newDeviceToken("ab12")
        relay.unregisterStatus = 429; relay.retryAfter = "60"
        await phone.heardSwitch("A", on: false)
        XCTAssertTrue(phone.state("A").unregisterOwed)
        // Before Retry-After: no call.
        await phone.unregister("A")
        XCTAssertEqual(relay.paths().filter { $0 == "/v1/unregister" }.count, 1)
        // After it: again.
        now += 61
        await phone.unregister("A")
        XCTAssertEqual(relay.paths().filter { $0 == "/v1/unregister" }.count, 2)
        // While owed, the pairing does not register.
        do { let got = await phone.register("A"); XCTAssertEqual(got, 0) }
        // The computer reports on again: the owed unregister is cancelled.
        await phone.heardSwitch("A", on: true)
        XCTAssertFalse(phone.state("A").unregisterOwed)
        XCTAssertEqual(relay.paths().last, "/v1/register")
    }

    func testTheNextLaunchCallsAnOwedUnregisterWhateverRetryAfterSaid() async throws {
        try pair("A", token: tokenA)
        await phone.newDeviceToken("ab12")
        relay.unregisterStatus = 503; relay.retryAfter = "3600"
        await phone.heardSwitch("A", on: false)
        relay.unregisterStatus = 200
        phone = makePhone()
        await phone.launch()
        XCTAssertFalse(phone.state("A").unregisterOwed)
        XCTAssertEqual(relay.paths().filter { $0 == "/v1/unregister" }.count, 2)
    }

    // MARK: Removing, retiring, signed out (§2.8, §2.9, §4.2)

    func testRemovingIsFinal() async throws {
        try pair("A", token: tokenA)
        await phone.newDeviceToken("ab12")
        relay.unregisterStatus = 429
        await phone.remove("A")
        XCTAssertNil(try store.read(service: "t157.push", account: "A"), "its keys go at once")
        XCTAssertEqual(phone.token("A"), tokenA, "the token is kept for the unregister alone")
        // Switching on never registers a removed computer.
        do { let got = await phone.heardSwitch("A", on: false); XCTAssertEqual(got, 0) }
        do { let got = await phone.register("A"); XCTAssertEqual(got, 0) }
        relay.unregisterStatus = 200
        await phone.launch()
        XCTAssertEqual(relay.calls.last, .init(path: "/v1/unregister", token: tokenA, body: [:]))
        XCTAssertNil(phone.token("A"), "the token goes at 200")
        XCTAssertEqual(phone.state("A"), RelayPairingState())
        let before = relay.calls.count
        await phone.launch()
        XCTAssertEqual(relay.calls.count, before, "nothing left to call")
    }

    func testARetiredPairingUnregistersWithItsOldTokenUntil200() async throws {
        try pair("old", token: tokenA)
        try pair("new", token: tokenB)
        await phone.newDeviceToken("ab12")
        relay.calls.removeAll()
        relay.unregisterStatus = 500
        await phone.retire("old")
        XCTAssertEqual(relay.calls, [.init(path: "/v1/unregister", token: tokenA, body: [:])])
        XCTAssertTrue(phone.state("old").retired)
        relay.unregisterStatus = 200
        relay.calls.removeAll()
        await phone.launch()
        XCTAssertTrue(relay.calls.contains(.init(path: "/v1/unregister", token: tokenA, body: [:])))
        XCTAssertFalse(relay.calls.contains { $0.token == tokenA && $0.path == "/v1/register" }, "never registered again")
        XCTAssertNil(phone.token("old"))
        XCTAssertEqual(phone.token("new"), tokenB)
    }

    func testSignedOutDropsEverythingWithNoCall() async throws {
        try pair("A", token: tokenA)
        wordAnswer = .notTold
        await phone.newDeviceToken("ab12")
        phone.owesNoPush("A", reason: .version)
        relay.calls.removeAll()
        var dropped: [String] = []
        phone.onSignedOut = { dropped.append($0) }
        wordAnswer = .signedOut
        await phone.contactComputer("A")
        XCTAssertEqual(dropped, ["A"])
        XCTAssertTrue(relay.calls.isEmpty, "the computer unregistered it itself")
        XCTAssertNil(phone.token("A"))
        XCTAssertEqual(phone.state("A"), RelayPairingState())
        await phone.launch()
        XCTAssertTrue(relay.calls.isEmpty)
    }

    func testSignedOutAlsoEndsAnOwedUnregister() async throws {
        try pair("A", token: tokenA)
        await phone.newDeviceToken("ab12")
        relay.unregisterStatus = 429
        await phone.remove("A")
        phone.signedOut("A")
        relay.calls.removeAll()
        await phone.launch()
        XCTAssertTrue(relay.calls.isEmpty)
    }

    // MARK: §2.7: "no push"

    func testNoPushIsOwedUntilTheComputerHasIt() async throws {
        phone.owesNoPush("A", reason: .version)
        wordAnswer = .notTold
        await phone.contactComputer("A")
        XCTAssertTrue(phone.state("A").owedNoPush)
        wordAnswer = .told
        await phone.contactComputer("A")
        XCTAssertFalse(phone.state("A").owedNoPush)
        XCTAssertEqual(told(), [.noPush(.version), .noPush(.version)])
    }

    /// The reason is kept with the owed word, across a relaunch.
    func testTheNoPushReasonIsKeptUntilTold() async throws {
        phone.owesNoPush("A", reason: .noKey)
        wordAnswer = .notTold
        await phone.contactComputer("A")
        phone = makePhone()
        wordAnswer = .told
        await phone.contactComputer("A")
        XCTAssertEqual(told(), [.noPush(.noKey), .noPush(.noKey)])
        XCTAssertNil(phone.state("A").noPushReason)
    }

    /// 409 `no_push`: the computer keeps no push for this pairing; the phone
    /// stops telling it (both words), and does not count it as signed out.
    func testNoPushHereStopsTelling() async throws {
        try pair("A", token: tokenA)
        wordAnswer = .noPushHere
        await phone.newDeviceToken("ab12")
        XCTAssertEqual(told(), [.registered(proven: false)])
        XCTAssertNil(phone.state("A").owedTell)
        await phone.contactComputer("A")
        XCTAssertEqual(told().count, 1, "nothing owed any more")
        phone.owesNoPush("A", reason: .noKey)
        await phone.contactComputer("A")
        XCTAssertFalse(phone.state("A").owedNoPush)
        XCTAssertNotNil(phone.token("A"), "the pairing stays")
    }

    // MARK: §2.9: a reinstall

    func testAFirstLaunchDeletesLeftoverKeysButKeepsThePhoneUID() async throws {
        let computers = ComputerStore(store: store, prefix: "t157", defaults: UserDefaults(suiteName: "t157-" + UUID().uuidString)!)
        let uid = try PhoneUID.get(store: store, prefix: "t157")
        try pair("A", token: tokenA)
        try store.write(Data("cred".utf8), service: "t157.credential", account: "A")
        try store.write(Data("{}".utf8), service: "t157.computer", account: "A")
        try store.write(Data(tokenB.utf8), service: "t157.relay-token", account: "B")
        XCTAssertFalse(phone.installMarker.exists)
        computers.wipeForFirstLaunch()
        phone.wipeKeptTokens()
        for service in ["t157.push", "t157.credential", "t157.computer", "t157.relay-token"] {
            XCTAssertEqual(try store.accounts(service: service), [], service)
        }
        XCTAssertEqual(try PhoneUID.get(store: store, prefix: "t157"), uid)
        await phone.newDeviceToken("ab12")
        XCTAssertTrue(relay.calls.isEmpty, "no unregister for what was deleted")
    }
}

/// The computer's side of the word and the switch, as the app reads them
/// (docs/ios-bridge.md "What the app tells the computer").
@MainActor
final class ComputerWordTests: XCTestCase {
    func answer(_ status: Int, _ json: [String: Any]? = nil, headers: [String: String] = [:]) -> PairClient.Answer {
        PairClient.Answer(status: status, json: json, headers: headers)
    }

    func testTheWordsGoToTheirOwnRoutes() {
        XCTAssertEqual(AppModel.wordPath(.registered(proven: true)), "/api/mobile/push/registered")
        XCTAssertEqual(AppModel.wordBody(.registered(proven: false)) as NSDictionary, ["proven": false] as NSDictionary)
        XCTAssertEqual(AppModel.wordPath(.noPush(.version)), "/api/mobile/push/none")
        XCTAssertEqual(AppModel.wordBody(.noPush(.version)) as NSDictionary, ["reason": "version"] as NSDictionary)
        XCTAssertEqual(AppModel.wordBody(.noPush(.noKey)) as NSDictionary, ["reason": "no_key"] as NSDictionary)
    }

    func testWhatAnAnswerToAWordMeans() {
        XCTAssertEqual(AppModel.wordResult(answer(200, ["ok": true])), .told)
        XCTAssertEqual(AppModel.wordResult(answer(409, ["error": "No push here", "code": "no_push"])), .noPushHere)
        XCTAssertEqual(AppModel.wordResult(answer(409, ["error": "no_push"])), .noPushHere)
        XCTAssertEqual(AppModel.wordResult(answer(409, ["code": "other"])), .notTold)
        XCTAssertEqual(AppModel.wordResult(answer(404, nil)), .notTold, "an older computer: said again next launch")
        XCTAssertEqual(AppModel.wordResult(answer(500, nil)), .notTold)
        XCTAssertEqual(AppModel.wordResult(answer(401, ["signed_out": true])), .signedOut)
    }

    /// Only the `X-MindFlock-Push` header carries the switch; a JSON field
    /// never does, and a missing header is "not known", never off.
    func testTheSwitchIsTheHeaderOnly() {
        XCTAssertEqual(answer(200, headers: ["x-mindflock-push": "on"]).relaySwitch, true)
        XCTAssertEqual(answer(200, headers: ["x-mindflock-push": "off"]).relaySwitch, false)
        XCTAssertEqual(answer(200, headers: ["x-mindflock-push": " Off "]).relaySwitch, false)
        XCTAssertNil(answer(200).relaySwitch)
        XCTAssertNil(answer(200, ["relay": "off", "push": "off"]).relaySwitch)
        XCTAssertNil(answer(200, headers: ["x-mindflock-relay": "off"]).relaySwitch)
        XCTAssertNil(answer(200, headers: ["x-mindflock-push": "maybe"]).relaySwitch)
    }
}
