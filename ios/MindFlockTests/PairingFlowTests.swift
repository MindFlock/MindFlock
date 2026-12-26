import CryptoKit
import XCTest
@testable import MindFlock

/// A computer on the other end of `POST /api/mobile/pair`, answering as
/// backend/web/core/mobile_pair.py does (and, with `push`, as T-151 does once
/// it speaks contract version 3).
final class FakeComputer: HTTPTransport {
    var identity = Curve25519.Signing.PrivateKey()
    var status = 200
    var error: String?
    var push = true
    var pushContract: Any? = 3
    var tamperProof = false
    var swapIdentity = false
    var failWith: URLError?
    var addresses = ["https://ethan-laptop.tail1234.ts.net"]
    var pushSecret: Data?
    private(set) var requests: [(URLRequest, [String: Any])] = []
    private(set) var computerKey = Curve25519.KeyAgreement.PrivateKey()

    var fingerprint: String { HelloCheck.fingerprint(of: identity.publicKey.rawRepresentation) }

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let body = (request.httpBody.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]) ?? [:]
        requests.append((request, body))
        if let failWith { throw failWith }
        var answer: [String: Any]
        if request.url?.path.hasSuffix("/revoke") == true {
            answer = ["ok": true]
            return (try JSONSerialization.data(withJSONObject: answer), Self.response(request, 200))
        }
        guard status == 200 else {
            answer = error.map { ["error": $0] } ?? [:]
            return (try JSONSerialization.data(withJSONObject: answer), Self.response(request, status))
        }
        let pub = (swapIdentity ? Curve25519.Signing.PrivateKey() : identity).publicKey.rawRepresentation
        answer = [
            "ok": true, "phone_id": "ph_123", "credential": "mfp_secret_credential_value",
            "phone": ["id": "ph_123", "name": "iPhone · MindFlock app", "kind": "app"],
            "cookie": ["name": "mf_auth_0123456789ab"],
            "computer": ["name": "ethan-laptop"],
            "addresses": addresses,
            "plain_http": [["origin": "http://100.101.102.103:8765", "https": false, "credential": false]],
            "identity": ["alg": "ed25519", "pub": pub.base64EncodedString(), "fingerprint": HelloCheck.fingerprint(of: pub),
                         "tls_key": ["sha256": String(repeating: "ab", count: 32)]],
            "can_type": true,
        ]
        if push, let phoneHex = body["push_public_key"] as? String, let phonePub = Data(hex: phoneHex),
           let secret = pushSecret {
            let cpub = computerKey.publicKey.rawRepresentation
            var proof = PushPairing.mac(secret, PushPairing.labelComputerKey + cpub + phonePub)
            if tamperProof { proof[0] ^= 1 }
            answer["push_public_key"] = cpub.hex
            answer["push_key_proof"] = proof.hex
            if let pushContract { answer["push_contract"] = pushContract }
        }
        return (try JSONSerialization.data(withJSONObject: answer), Self.response(request, 200))
    }

    static func response(_ r: URLRequest, _ status: Int) -> HTTPURLResponse {
        HTTPURLResponse(url: r.url!, statusCode: status, httpVersion: "HTTP/1.1", headerFields: nil)!
    }

    var pairCalls: [[String: Any]] { requests.filter { $0.0.url?.path == "/api/mobile/pair" }.map(\.1) }
    var revokeCalls: [URLRequest] { requests.map(\.0).filter { $0.url?.path.hasSuffix("/revoke") == true } }
}

final class PairingFlowTests: XCTestCase {
    let ticket = "AbCdEfGhIjKlMnOpQrStUvWxYz012345"
    let secretHex = "8475fdc5150d575c54d3f971533bb73d682a0b85e43c3caff3aa6a2f4f79fa09"
    var computer = FakeComputer()

    override func setUp() {
        computer = FakeComputer()
        computer.pushSecret = Data(hex: secretHex)
    }

    func flow() -> PairingFlow {
        PairingFlow(client: PairClient(transport: computer), deviceName: "iPhone", makeID: { "id-1" },
                    now: { Date(timeIntervalSince1970: 1_800_000_000) })
    }

    func link(_ source: PairSource = .scan, fingerprint: String? = nil, secret: Bool = true,
              host: String = "https://ethan-laptop.tail1234.ts.net") throws -> PairLink {
        var frag = ticket + "." + (fingerprint ?? computer.fingerprint)
        if secret { frag += "." + secretHex }
        return try PairLink.parse("\(host)/pair#\(frag)", source: source).get()
    }

    func run(_ l: PairLink) async -> Result<PairOutcome, PairFailure> {
        do { return .success(try await flow().run(l)) }
        catch let f as PairFailure { return .failure(f) }
        catch { XCTFail("\(error)"); return .failure(.badAnswer) }
    }

    func expect(_ l: PairLink, _ want: PairFailure, line: UInt = #line) async {
        let got = await run(l).failure
        XCTAssertEqual(got, want, line: line)
    }

    func testAScanPairsWithNotifications() async throws {
        let out = try await run(link()).get()
        let c = out.computer
        XCTAssertEqual(c.name, "ethan-laptop")
        XCTAssertEqual(c.phoneID, "ph_123")
        XCTAssertEqual(c.cookieName, "mf_auth_0123456789ab")
        XCTAssertEqual(c.httpsOrigins, [Origin("https://ethan-laptop.tail1234.ts.net")!])
        XCTAssertEqual(c.plainOrigins, [Origin("http://100.101.102.103:8765")!])
        XCTAssertEqual(c.fingerprint, computer.fingerprint)
        XCTAssertEqual(c.push, .ready)
        XCTAssertNil(out.pushNote)
        XCTAssertEqual(out.secrets.credential, "mfp_secret_credential_value")
        let keys = try XCTUnwrap(out.secrets.push)
        XCTAssertEqual(keys.computerPublic, computer.computerKey.publicKey.rawRepresentation)
        XCTAssertEqual(keys.senderToken.count, 64)
        XCTAssertTrue(computer.revokeCalls.isEmpty)
    }

    func testTheRequestCarriesTheContractButNeverTheSecret() async throws {
        _ = try await run(link()).get()
        let body = try XCTUnwrap(computer.pairCalls.first)
        XCTAssertEqual(body["ticket"] as? String, ticket)
        XCTAssertEqual(body["mode"] as? String, "app")
        XCTAssertEqual(body["push_contract"] as? Int, 3)
        XCTAssertEqual((body["push_public_key"] as? String)?.count, 64)
        XCTAssertEqual((body["push_key_proof"] as? String)?.count, 64)
        let raw = String(decoding: try XCTUnwrap(computer.requests.first?.0.httpBody), as: UTF8.self)
        XCTAssertFalse(raw.contains(secretHex), "the push secret never leaves the phone")
        XCTAssertNil(computer.requests.first?.0.value(forHTTPHeaderField: "Authorization"))
        XCTAssertEqual(computer.requests.first?.0.url?.absoluteString, "https://ethan-laptop.tail1234.ts.net/api/mobile/pair")
    }

    func testAPastedLinkPairsWithoutPushFields() async throws {
        let out = try await run(link(.paste)).get()
        let body = try XCTUnwrap(computer.pairCalls.first)
        XCTAssertNil(body["push_public_key"])
        XCTAssertNil(body["push_contract"])
        XCTAssertEqual(out.computer.push, .off(PairingFlow.noPushFromLink))
        XCTAssertNil(out.secrets.push)
    }

    /// The server in this branch's base (T-151, before contract 3): pairing
    /// works, without notifications, and says so.
    func testAnOlderComputerPairsWithoutNotifications() async throws {
        computer.push = false
        let out = try await run(link()).get()
        XCTAssertEqual(out.computer.push, .off(PairingFlow.noPushOlderComputer))
        XCTAssertNil(out.secrets.push)
        XCTAssertEqual(out.secrets.credential, "mfp_secret_credential_value")
    }

    func testAVersion2ComputerPairsWithoutNotificationsAndSaysWhy() async throws {
        computer.pushContract = nil   // push fields, but no push_contract: version 2
        let out = try await run(link()).get()
        XCTAssertEqual(out.computer.push, .off(PairingFlow.otherVersionNote("2")))
        XCTAssertNil(out.secrets.push)
        computer = FakeComputer(); computer.pushSecret = Data(hex: secretHex); computer.pushContract = 4
        let out4 = try await run(link()).get()
        XCTAssertEqual(out4.computer.push, .off(PairingFlow.otherVersionNote("4")))
    }

    func testAChangedComputerKeyRefusesThePairingAndHandsTheSignInBack() async throws {
        computer.tamperProof = true
        let r = await run(try link())
        XCTAssertEqual(r.failure, .pushKeyMismatch)
        XCTAssertEqual(computer.revokeCalls.count, 1)
        let revoke = try XCTUnwrap(computer.revokeCalls.first)
        XCTAssertEqual(revoke.url?.path, "/api/mobile/phones/ph_123/revoke")
        XCTAssertEqual(revoke.value(forHTTPHeaderField: "Authorization"), "Bearer mfp_secret_credential_value")
    }

    func testAnotherComputersIdentityIsRefused() async throws {
        computer.swapIdentity = true
        await expect(try link(), .wrongComputer)
        XCTAssertEqual(computer.revokeCalls.count, 1)
        computer = FakeComputer(); computer.pushSecret = Data(hex: secretHex)
        await expect(try link(fingerprint: String(repeating: "0", count: 32)), .wrongComputer)
    }

    func testServerAnswers() async throws {
        computer.status = 410; computer.error = "spent words"
        await expect(try link(), .spent("spent words"))
        computer.error = nil
        await expect(try link(), .spent(PairingFlow.spentLine))
        computer.status = 409; computer.error = "off words"
        await expect(try link(), .pairingOff("off words"))
        computer.status = 429
        await expect(try link(), .tooMany)
        computer.status = 403; computer.error = "not through another computer"
        await expect(try link(), .refused("not through another computer"))
        computer.status = 400
        await expect(try link(), .badAnswer)
    }

    func testNetworkFailuresSayWhichCase() async throws {
        computer.failWith = URLError(.cannotConnectToHost)
        await expect(try link(), .unreachable(host: "ethan-laptop.tail1234.ts.net", tailnet: true))
        await expect(try link(host: "http://studio.local:8765"), .unreachable(host: "studio.local", tailnet: false))
        computer.failWith = URLError(.appTransportSecurityRequiresSecureConnection)
        await expect(try link(host: "http://100.101.102.103:8765"), .insecureBlocked(host: "100.101.102.103"))
        computer.failWith = URLError(.notConnectedToInternet)
        await expect(try link(), .offline)
        XCTAssertTrue(PairFailure.unreachable(host: "x", tailnet: true).canTryAgain)
        XCTAssertFalse(PairFailure.spent("").canTryAgain)
    }

    func testCookieNameFallsBackToTheServersRule() {
        // mf_auth_ + sha256(credential)[:12], as auth.cookie_name_for.
        XCTAssertEqual(PairingFlow.cookieName([:], credential: "abc"), "mf_auth_ba7816bf8f01")
        XCTAssertEqual(PairingFlow.cookieName(["cookie": ["name": "mf_auth_; evil"]], credential: "abc"), "mf_auth_ba7816bf8f01")
    }

    func testOnlyHTTPSAddressesAreUsableExceptSimulatorLoopback() {
        let paired = Origin("http://127.0.0.1:8765")!
        let https = [Origin("https://a.ts.net")!, Origin("http://b.ts.net:1")!]
        XCTAssertEqual(Computer.usable(https: https, paired: paired, allowLoopback: false), [Origin("https://a.ts.net")!])
        XCTAssertEqual(Computer.usable(https: https, paired: paired, allowLoopback: true), [Origin("https://a.ts.net")!, paired])
        XCTAssertEqual(Computer.usable(https: [], paired: Origin("http://100.1.2.3:8765")!, allowLoopback: true), [])
    }
}

extension Result {
    var failure: Failure? { if case .failure(let f) = self { return f }; return nil }
}
