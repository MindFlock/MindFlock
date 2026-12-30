import CryptoKit
import XCTest
@testable import MindFlock

/// A computer on the other end of `POST /api/mobile/pair`, answering as
/// backend/web/core/mobile_pair.py does, with the push fields of contract
/// version 3 decided as the reference `e2e.computer_pair` does (every row of
/// relay/CONTRACT.md §2.7), and a hello signed by its identity.
final class FakeComputer: HTTPTransport {
    var identity = Curve25519.Signing.PrivateKey()
    var status = 200
    var error: String?
    /// false: a computer without notifications (no push field ever).
    var push = true
    var pushContract: Any? = 3
    var tamperProof = false
    /// Answer `{"push_contract": 3, "push": "none"}`; with `noPushKey`, a key beside it.
    var answerNoPush = false
    var noPushKey = false
    var swapIdentity = false
    var failWith: URLError?
    var addresses = ["https://studio-laptop.tail1234.ts.net"]
    /// The secret the computer holds for the ticket; nil when it expired.
    var pushSecret: Data?
    /// false: the hello is not there (404).
    var hello = true
    /// The hello's signed addresses, when other than `addresses`.
    var helloAddresses: [String]?
    private(set) var requests: [(URLRequest, [String: Any])] = []
    private(set) var computerKey = Curve25519.KeyAgreement.PrivateKey()
    /// The phone uid of a row 9 pairing (the proof covering it was checked).
    private(set) var checkedUID: String?

    var fingerprint: String { HelloCheck.fingerprint(of: identity.publicKey.rawRepresentation) }

    func send(_ request: URLRequest) async throws -> (Data, HTTPURLResponse) {
        let body = (request.httpBody.flatMap { try? JSONSerialization.jsonObject(with: $0) } as? [String: Any]) ?? [:]
        requests.append((request, body))
        if let failWith { throw failWith }
        let path = request.url?.path ?? ""
        if path.hasSuffix("/revoke") { return try Self.json(["ok": true], request, 200) }
        if path == "/api/mobile/hello" {
            guard hello, let nonce = URLComponents(url: request.url!, resolvingAgainstBaseURL: false)?
                .queryItems?.first(where: { $0.name == "nonce" })?.value else { return try Self.json([:], request, 404) }
            let list = helloAddresses ?? addresses
            let host = Origin(url: request.url!)!.hostHeader
            let sig = try identity.signature(for: HelloCheck.message(host: host, nonce: nonce, https: list))
            return try Self.json(["v": 2, "nonce": nonce, "addresses": list, "sig": sig.base64EncodedString()], request, 200)
        }
        guard status == 200 else { return try Self.json(error.map { ["error": $0] } ?? [:], request, status) }
        // The push fields: e2e.computer_pair, in its order.
        var pushFields: [String: Any] = [:]
        let asked = ["push_public_key", "push_key_proof", "push_contract", "push"].contains { body[$0] != nil }
        let noPush: [String: Any] = ["push_contract": 3, "push": "none"]
        if push {
            if pushSecret == nil || answerNoPush {
                if asked { pushFields = noPush }
                if noPushKey { pushFields["push_public_key"] = computerKey.publicKey.rawRepresentation.hex }
            } else if asked {
                if SealedNote.int(body["push_contract"]) != 3 {
                    pushFields = noPush
                } else if let phoneHex = body["push_public_key"] as? String, let phonePub = Data(hex: phoneHex),
                          let uidHex = body["phone_uid"] as? String, PairLink.isHex(uidHex, count: 32),
                          let proofHex = body["push_key_proof"] as? String, let proof = Data(hex: proofHex),
                          proof == PushPairing.mac(pushSecret!, PushPairing.labelPhoneKey + phonePub + Data(hex: uidHex)!) {
                    let cpub = computerKey.publicKey.rawRepresentation
                    var cproof = PushPairing.mac(pushSecret!, PushPairing.labelComputerKey + cpub + phonePub)
                    if tamperProof { cproof[0] ^= 1 }
                    pushFields = ["push_public_key": cpub.hex, "push_key_proof": cproof.hex]
                    if let pushContract { pushFields["push_contract"] = pushContract }
                    checkedUID = uidHex
                } else {
                    // Row 7: refuse the whole pairing; no session, no credential.
                    return try Self.json(["error": "pair_refused"], request, 403)
                }
            }
        }
        let pub = (swapIdentity ? Curve25519.Signing.PrivateKey() : identity).publicKey.rawRepresentation
        var answer: [String: Any] = [
            "ok": true, "phone_id": "ph_123", "credential": "mfp_secret_credential_value",
            "phone": ["id": "ph_123", "name": "iPhone · MindFlock app", "kind": "app"],
            "cookie": ["name": "mf_auth_0123456789ab"],
            "computer": ["name": "studio-laptop"],
            "addresses": addresses,
            "plain_http": [["origin": "http://100.101.102.103:8765", "https": false, "credential": false]],
            "identity": ["alg": "ed25519", "pub": pub.base64EncodedString(), "fingerprint": HelloCheck.fingerprint(of: pub),
                         "tls_key": ["sha256": String(repeating: "ab", count: 32)]],
            "can_type": true,
        ]
        answer.merge(pushFields) { _, new in new }
        return try Self.json(answer, request, 200)
    }

    static func json(_ obj: [String: Any], _ r: URLRequest, _ status: Int) throws -> (Data, HTTPURLResponse) {
        (try JSONSerialization.data(withJSONObject: obj), response(r, status))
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
    let uid = Data(hex: "2a821e6198b0f933676f206dbd7ddae9")!
    var computer = FakeComputer()

    override func setUp() {
        computer = FakeComputer()
        computer.pushSecret = Data(hex: secretHex)
    }

    func flow() -> PairingFlow {
        PairingFlow(client: PairClient(transport: computer), deviceName: "iPhone", phoneUID: uid, makeID: { "id-1" },
                    now: { Date(timeIntervalSince1970: 1_800_000_000) })
    }

    func link(_ source: PairSource = .scan, fingerprint: String? = nil, secret: Bool = true,
              host: String = "https://studio-laptop.tail1234.ts.net") throws -> PairLink {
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
        XCTAssertEqual(c.name, "studio-laptop")
        XCTAssertEqual(c.phoneID, "ph_123")
        XCTAssertEqual(c.cookieName, "mf_auth_0123456789ab")
        XCTAssertEqual(c.httpsOrigins, [Origin("https://studio-laptop.tail1234.ts.net")!])
        XCTAssertEqual(c.plainOrigins, [Origin("http://100.101.102.103:8765")!])
        XCTAssertEqual(c.fingerprint, computer.fingerprint)
        XCTAssertEqual(c.push, .ready)
        XCTAssertNil(out.pushNote)
        XCTAssertEqual(out.secrets.credential, "mfp_secret_credential_value")
        let keys = try XCTUnwrap(out.secrets.push)
        XCTAssertEqual(keys.computerPublic, computer.computerKey.publicKey.rawRepresentation)
        XCTAssertEqual(keys.senderToken.count, 64)
        XCTAssertTrue(computer.revokeCalls.isEmpty)
        XCTAssertNil(out.noPushReason)
        // Row 9: the computer checked the proof over this phone's uid.
        XCTAssertEqual(computer.checkedUID, uid.hex)
    }

    func testTheRequestCarriesTheContractButNeverTheSecret() async throws {
        _ = try await run(link()).get()
        let body = try XCTUnwrap(computer.pairCalls.first)
        XCTAssertEqual(body["ticket"] as? String, ticket)
        XCTAssertEqual(body["mode"] as? String, "app")
        XCTAssertEqual(body["push_contract"] as? Int, 3)
        XCTAssertEqual((body["push_public_key"] as? String)?.count, 64)
        XCTAssertEqual((body["push_key_proof"] as? String)?.count, 64)
        XCTAssertEqual(body["phone_uid"] as? String, uid.hex)
        let raw = String(decoding: try XCTUnwrap(computer.requests.first?.0.httpBody), as: UTF8.self)
        XCTAssertFalse(raw.contains(secretHex), "the push secret never leaves the phone")
        XCTAssertNil(computer.requests.first?.0.value(forHTTPHeaderField: "Authorization"))
        XCTAssertEqual(computer.requests.first?.0.url?.absoluteString, "https://studio-laptop.tail1234.ts.net/api/mobile/pair")
    }

    func testAPastedLinkPairsWithoutPushFields() async throws {
        let out = try await run(link(.paste)).get()
        let body = try XCTUnwrap(computer.pairCalls.first)
        XCTAssertNil(body["push_public_key"])
        XCTAssertNil(body["push_contract"])
        XCTAssertEqual(body["phone_uid"] as? String, uid.hex, "the phone uid goes in every pair request")
        XCTAssertEqual(out.computer.push, .off(PairingFlow.noPushFromLink))
        XCTAssertNil(out.secrets.push)
    }

    /// The server in this branch's base (T-151, before contract 3): an
    /// answer with no push field to a request with push fields reads as the
    /// version message, with nothing to tell the computer (§2.7, after the table).
    func testAnOlderComputerPairsWithoutNotifications() async throws {
        computer.push = false
        let l = try link()
        let out = try await run(l).get()
        XCTAssertEqual(out.computer.push, .off(PairingFlow.otherVersionNote("2")))
        XCTAssertNil(out.secrets.push)
        XCTAssertNil(out.noPushReason)
        XCTAssertEqual(out.secrets.credential, "mfp_secret_credential_value")
        XCTAssertTrue(try XCTUnwrap(l.pushSecret).isErased)
    }

    /// Row 5: only the phone sees another version while the computer made a
    /// key: pair without push, the version message, and "no push" owed.
    func testRow5AVersion2ComputerPairsWithoutNotificationsAndIsToldNoPush() async throws {
        computer.pushContract = nil   // push fields, but no push_contract: version 2
        let out = try await run(link()).get()
        XCTAssertEqual(out.computer.push, .off(PairingFlow.otherVersionNote("2")))
        XCTAssertNil(out.secrets.push)
        XCTAssertEqual(out.noPushReason, .version)
        computer = FakeComputer(); computer.pushSecret = Data(hex: secretHex); computer.pushContract = 4
        let out4 = try await run(link()).get()
        XCTAssertEqual(out4.computer.push, .off(PairingFlow.otherVersionNote("4")))
        XCTAssertEqual(out4.noPushReason, .version)
    }

    /// Row 1: a pasted code has no secret; push fields in the answer are
    /// ignored before the version, and nothing is said about versions.
    func testRow1PushFieldsInTheAnswerAreIgnoredWithoutASecret() async throws {
        computer.pushContract = 4
        computer.answerNoPush = true
        computer.noPushKey = true
        let out = try await run(link(.paste)).get()
        XCTAssertEqual(out.computer.push, .off(PairingFlow.noPushFromLink))
        XCTAssertNil(out.noPushReason)
        XCTAssertNil(out.secrets.push)
    }

    /// Rows 2 and 4: the computer answers `{"push_contract": 3, "push": "none"}`
    /// (its ticket's secret expired, or it saw another version): pair without
    /// push, "not set up, pair again", nothing owed.
    func testRows2And4TheNoPushAnswer() async throws {
        computer.pushSecret = nil
        let l = try link()
        let out = try await run(l).get()
        XCTAssertEqual(out.computer.push, .off(PairingFlow.noPushNotSetUp))
        XCTAssertNil(out.secrets.push)
        XCTAssertNil(out.noPushReason)
        XCTAssertTrue(try XCTUnwrap(l.pushSecret).isErased)
        XCTAssertEqual(out.secrets.credential, "mfp_secret_credential_value", "the pairing itself goes ahead")
    }

    /// A no-push answer with a key beside it: "push" wins, and the phone
    /// tells the computer "no push" (it may hold a key).
    func testANoPushAnswerWithAKeyBesideItOwesNoPush() async throws {
        computer.answerNoPush = true
        computer.noPushKey = true
        let out = try await run(link()).get()
        XCTAssertEqual(out.computer.push, .off(PairingFlow.noPushNotSetUp))
        XCTAssertEqual(out.noPushReason, .noKey)
    }

    /// Row 7: HTTP 403 `{"error": "pair_refused"}` is read before any field:
    /// nothing is paired, there is no sign-in to hand back, the secret goes.
    func testRow7APairRefusedIsReadFirst() async throws {
        computer.pushSecret = Data(repeating: 9, count: 32)   // another QR's secret: the proof fails
        let l = try link()
        await expect(l, .pairRefused)
        XCTAssertTrue(computer.revokeCalls.isEmpty)
        XCTAssertTrue(try XCTUnwrap(l.pushSecret).isErased)
        // Exactly that body: another 403 is a refusal for T-151's own reasons.
        computer = FakeComputer(); computer.status = 403; computer.error = "not through another computer"
        await expect(try link(), .refused("not through another computer"))
    }

    /// The pairing fails with no answer at all: the secret goes too.
    func testTheSecretGoesWhenNothingAnswers() async throws {
        computer.failWith = URLError(.cannotConnectToHost)
        let l = try link()
        _ = await run(l)
        XCTAssertTrue(try XCTUnwrap(l.pushSecret).isErased)
        // A second try of the same code pairs without push and says why.
        computer.failWith = nil
        let out = try await run(l).get()
        XCTAssertEqual(out.computer.push, .off(PairingFlow.noPushNotSetUp))
        XCTAssertNil(computer.pairCalls.last?["push_public_key"])
    }

    func testAChangedComputerKeyRefusesThePairingAndHandsTheSignInBack() async throws {
        computer.tamperProof = true
        let l = try link()
        let r = await run(l)
        XCTAssertEqual(r.failure, .pushKeyMismatch)
        XCTAssertTrue(try XCTUnwrap(l.pushSecret).isErased)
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
        await expect(try link(), .unreachable(host: "studio-laptop.tail1234.ts.net", tailnet: true))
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
