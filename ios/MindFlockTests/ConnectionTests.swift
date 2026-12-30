import CryptoKit
import XCTest
@testable import MindFlock

/// Several computers on the other end, each up, down or old, answering the
/// signed hello as backend/web/core/mobile_pair.py does.
final class FakeComputers: HTTPTransport {
    enum Kind { case down, signs, old(String) }
    var kinds: [String: Kind] = [:]
    var identities: [String: Curve25519.Signing.PrivateKey] = [:]
    private(set) var hosts: [String] = []

    func key(_ host: String) -> Curve25519.Signing.PrivateKey {
        if let k = identities[host] { return k }
        let k = Curve25519.Signing.PrivateKey()
        identities[host] = k
        return k
    }

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let url = request.url!
        let host = url.host!
        hosts.append(host)
        XCTAssertNil(request.value(forHTTPHeaderField: "Authorization"), "a hello carries no sign-in")
        switch kinds[host] ?? .down {
        case .down:
            throw URLError(.timedOut)
        case .old(let version):
            if url.path == "/api/remote/hello" {
                return try FakeDispatch.answer(request, 200, ["app": "mindflock", "version": version])
            }
            return try FakeDispatch.answer(request, 404, ["detail": "Not Found"])
        case .signs:
            let nonce = URLComponents(url: url, resolvingAgainstBaseURL: false)?.queryItems?.first { $0.name == "nonce" }?.value ?? ""
            let origin = Origin(url: url)!
            let addresses = origin.isHTTPS ? [origin.string] : []
            let sig = try key(host).signature(for: HelloCheck.message(host: origin.hostHeader, nonce: nonce, https: addresses))
            return try FakeDispatch.answer(request, 200, ["v": 2, "nonce": nonce, "addresses": addresses,
                                                          "sig": sig.base64EncodedString()])
        }
    }
}

@MainActor final class FakeProbe: NetworkProbe {
    var evidence: NetworkEvidence
    var onChange: (() -> Void)?
    init(_ e: NetworkEvidence) { evidence = e }
}

@MainActor final class ConnectionTests: XCTestCase {
    var folder: URL!
    var net: FakeComputers!
    var probe: FakeProbe!
    var model: AppModel!

    override func setUp() async throws {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent("conn-" + UUID().uuidString)
        net = FakeComputers()
        probe = FakeProbe(.init(pathUp: true, tailnetUp: true))
        let defaults = UserDefaults(suiteName: "t156-conn-" + UUID().uuidString)!
        let reach = ReachModel(network: probe, lastReached: LastReached(defaults: defaults),
                               snapshots: SnapshotStore(folder: folder), outbox: HeldDispatch(folder: folder))
        model = AppModel(store: ComputerStore(store: MemorySecrets(), prefix: "t156", defaults: defaults),
                         client: PairClient(transport: net), reach: reach,
                         lock: LockController(defaults: defaults, auth: FakeAuth()))
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    @discardableResult
    func pair(_ name: String, _ origin: String, at t: Double) throws -> Computer {
        let o = Origin(origin)!
        let pub = net.key(o.host).publicKey.rawRepresentation
        let c = Computer(id: UUID().uuidString, name: name, phoneID: "ph_" + name, phoneName: "iPhone",
                         pairedOrigin: o, httpsOrigins: o.isHTTPS ? [o] : [], plainOrigins: [],
                         fingerprint: HelloCheck.fingerprint(of: pub), identityKey: pub.base64EncodedString(),
                         tlsKeySHA256: nil, cookieName: "mf_auth_0123456789ab", canType: true,
                         push: .off("test"), pairedAt: Date(timeIntervalSince1970: t))
        try model.store.save(c, secrets: ComputerSecrets(credential: "mfp_cred", push: nil))
        return c
    }

    func reload() {
        // What start() does, without the lock and the watch.
        model.reloadComputers()
    }

    func waitFor(_ what: String, _ cond: @escaping () -> Bool) async {
        var n = 0
        while !cond(), n < 100 {
            try? await Task.sleep(nanoseconds: 20_000_000)
            n += 1
        }
        let ok = cond()
        XCTAssertTrue(ok, what)
    }

    /// The acceptance line: with the computer asleep the app says "Can't
    /// reach studio-laptop", and offers another paired computer that answers.
    func testAsleepComputerOffersOneThatAnswers() async throws {
        let laptop = try pair("studio-laptop", "https://studio-laptop.tail1234.ts.net", at: 1)
        let mini = try pair("mac-mini", "https://mac-mini.tail1234.ts.net", at: 2)
        net.kinds["mac-mini.tail1234.ts.net"] = .signs
        reload()
        model.reach.lastReached.mark(laptop.id, at: Date())
        await model.open(laptop)
        XCTAssertEqual(model.screen, .unreachable(computerID: laptop.id))
        XCTAssertEqual(model.reach.state, .cantReach)
        XCTAssertEqual(ReachWords.of(model.reach.state, name: laptop.name).title, "Can't reach studio-laptop.")
        XCTAssertNotNil(model.reach.lastReachedLine(laptop.id))
        let m = model!
        await waitFor("Use mac-mini is offered") { m.reach.alternative?.id == mini.id }
    }

    func testNoAlternativeWhenNoneAnswers() async throws {
        let laptop = try pair("studio-laptop", "https://studio-laptop.tail1234.ts.net", at: 1)
        try pair("mac-mini", "https://mac-mini.tail1234.ts.net", at: 2)
        reload()
        await model.open(laptop)
        try? await Task.sleep(nanoseconds: 300_000_000)
        XCTAssertNil(model.reach.alternative)
    }

    func testTailscaleOffIsToldApart() async throws {
        probe.evidence = .init(pathUp: true, tailnetUp: false)
        let laptop = try pair("studio-laptop", "https://studio-laptop.tail1234.ts.net", at: 1)
        reload()
        await model.open(laptop)
        XCTAssertEqual(model.reach.state, .tailscaleOff)
    }

    func testNoInternetIsToldApart() async throws {
        probe.evidence = .init(pathUp: false, tailnetUp: nil)
        let laptop = try pair("studio-laptop", "https://studio-laptop.tail1234.ts.net", at: 1)
        reload()
        await model.open(laptop)
        XCTAssertEqual(model.reach.state, .offline)
    }

    func testOlderMindFlockIsToldApartAndGetsNoSignIn() async throws {
        let laptop = try pair("studio-laptop", "https://studio-laptop.tail1234.ts.net", at: 1)
        net.kinds["studio-laptop.tail1234.ts.net"] = .old("0.24.0")
        reload()
        await model.open(laptop)
        XCTAssertEqual(model.reach.state, .older(version: "0.24.0"))
        XCTAssertNil(model.shell.current, "nothing loaded, no sign-in handed over")
    }

    /// The page was showing and the computer went quiet: the native screen
    /// takes over with the reason.
    func testTakeOverAfterSilence() async throws {
        let laptop = try pair("studio-laptop", "https://studio-laptop.tail1234.ts.net", at: 1)
        reload()
        model.select(laptop.id)
        model.screen = .web
        await model.takeOver(laptop)
        XCTAssertEqual(model.screen, .unreachable(computerID: laptop.id))
    }

    /// Signed out from the computer: its sign-in, its held text and its
    /// last-seen view are all deleted.
    func testSignedOutDeletesEverythingKeptForIt() async throws {
        let laptop = try pair("studio-laptop", "https://studio-laptop.tail1234.ts.net", at: 1)
        reload()
        model.hold("ship it", for: laptop)
        model.reach.snapshots.save(FlockSnapshot(computerID: laptop.id, computerName: laptop.name, takenAt: Date(),
                                                 needYou: 0, parts: "", first: "", rows: []))
        model.signedOutFromComputer(laptop)
        XCTAssertTrue(model.computers.isEmpty)
        XCTAssertTrue(model.reach.held.isEmpty)
        XCTAssertNil(model.reach.snapshots.snapshot(for: laptop.id))
        XCTAssertNil(model.store.secrets(for: laptop.id))
        guard case .message(let m) = model.screen else { return XCTFail("\(model.screen)") }
        XCTAssertEqual(m.title, "This iPhone was signed out of studio-laptop from the computer.")
    }

    /// Text written while unreachable is held on this iPhone for that computer.
    func testHeldTextWaitsForItsComputer() async throws {
        let laptop = try pair("studio-laptop", "https://studio-laptop.tail1234.ts.net", at: 1)
        reload()
        await model.open(laptop)
        model.hold("update the changelog", for: laptop)
        XCTAssertEqual(model.reach.heldItems(for: laptop.id).map(\.text), ["update the changelog"])
        XCTAssertEqual(HeldRow.status(model.reach.held[0], laptop.name), "Held · goes when studio-laptop is back")
    }
}
