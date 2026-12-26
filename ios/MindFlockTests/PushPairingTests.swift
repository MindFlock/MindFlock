import CryptoKit
import XCTest
@testable import MindFlock

/// The push key agreement against relay/CONTRACT.md version 3's fixed vectors
/// (`relay/contract/vectors.toml` on the relay branch), byte for byte.
final class PushPairingTests: XCTestCase {
    // contract/vectors.toml (contract_version = 3). Test keys only: each is
    // SHA-256 of a public label.
    let phonePrivate = "4d623ca3bddfd0413da998a2475bbbeddb7198eb0a03a0cae841e708ac8b1c57"
    let phonePublic = "5fab7b8526f4ecdfadb4ffeb42161a7ffd8fe257177bb9f8750abb20275e7759"
    let computerPrivate = "7cc65c242f0322fd7eee40e7804597d02f2501602814c7ed3d2b0deca02bfaf5"
    let computerPublic = "6c1d986f6180067bf0e07a10b9094295cb20916054d6c36af5115fd587ba2f60"
    let pushSecret = "8475fdc5150d575c54d3f971533bb73d682a0b85e43c3caff3aa6a2f4f79fa09"
    let phoneProof = "bec3024a816c7b0a656f9911317b91c415d6f2a7aa8698f519433c654b2a3bd2"
    let computerProof = "ee3dfca34cb2ad1cd1986ce8a5ad013865d27d28757c167231bbae29c021e1e1"
    let aeadKey = "adad4e9d98856549a2d4723989a2baaaa776d44e686083688d2819d667bae19c"
    let senderToken = "5a6ef2dbfbe9d4f823695295cb71cfeb828e61493211a3685e9667b65bfb787a"
    let senderTokenSHA = "b01d5ffa11852b4b572c4da8d84297cc840d238e9d6a6960a0dbbb46a4b25a6b"
    let blob = "AdAwnWnC+e4xq4xjchnTgfia6uH8m3LH5cNXoU2MIFXhKzLuQly1WcL/sVQ7le5c2hU6afvOV8J9W2fKlogGwooNTxU45qhSldOEZAJ8OYzAtex4aCTLbxGP0ZkUSolmJOCiCtvayF9Q0aoiQHV0fdgbsPZ6sjZ8wzhDoCyIxLohlf3g9Vjwl0Ug8TDgdt5Bwxgt1EctXnG7X+XUILr2kTzqq8CxlMdp+hT/F8gYiWh57pLfnuEt+n6KnDcJBk18PqGrgSb+c+X7E9WLPsYQFABbJ8sHwMJueUl+kmKg7pq3s/wEzHjJnHRzjg5HLdia3UMBpr9ixRKOBMvjlZcuHzvSj5zBMbd5zgGEpOSIUQ0fg6P1fltGkiWJDC1s"

    func vectorPairing() throws -> PushPairing {
        let key = try Curve25519.KeyAgreement.PrivateKey(rawRepresentation: XCTUnwrap(Data(hex: phonePrivate)))
        return try XCTUnwrap(PushPairing(pushSecret: XCTUnwrap(Data(hex: pushSecret)), privateKey: key))
    }

    var vectorAnswer: [String: Any] {
        ["push_public_key": computerPublic, "push_key_proof": computerProof, "push_contract": 3]
    }

    func testTheRequestFieldsMatchTheVector() throws {
        let fields = try vectorPairing().requestFields
        XCTAssertEqual(fields["push_public_key"] as? String, phonePublic)
        XCTAssertEqual(fields["push_key_proof"] as? String, phoneProof)
        XCTAssertEqual(fields["push_contract"] as? Int, 3)
        XCTAssertNil(fields["push_secret"], "the push secret never goes over any network")
        XCTAssertEqual(Set(fields.keys), ["push_public_key", "push_key_proof", "push_contract"])
    }

    func testTheAnswerChecksAndDerivesTheVectorKeys() throws {
        let keys = try vectorPairing().accept(vectorAnswer).get()
        XCTAssertEqual(keys.aeadKey.hex, aeadKey)
        XCTAssertEqual(keys.senderToken, senderToken)
        XCTAssertEqual(Data(SHA256.hash(data: Data(hex: keys.senderToken)!)).hex, senderTokenSHA)
        XCTAssertEqual(keys.computerPublic.hex, computerPublic)
        XCTAssertEqual(keys.phonePrivate.hex, phonePrivate)
        XCTAssertEqual(keys.pushID, String(senderTokenSHA.prefix(16)))
    }

    /// The derived lock key opens the vector's sealed note: the whole chain agrees.
    func testTheDerivedKeyOpensTheVectorNote() throws {
        let keys = try vectorPairing().accept(vectorAnswer).get()
        let raw = try XCTUnwrap(Data(base64Encoded: blob))
        XCTAssertEqual(raw.first, 0x01)
        let box = try AES.GCM.SealedBox(combined: raw.dropFirst())
        let padded = try AES.GCM.open(box, using: SymmetricKey(data: keys.aeadKey),
                                      authenticating: Data("mindflock-push/v2|notify|k-permission".utf8))
        let n = Int(padded[0]) << 8 | Int(padded[1])
        let json = String(decoding: padded[2..<(2 + n)], as: UTF8.self)
        XCTAssertTrue(json.hasPrefix("{\"v\":3,"), json)
    }

    func testAMissingOrOtherVersionSetsUpNoPush() throws {
        let p = try vectorPairing()
        var a = vectorAnswer
        a["push_contract"] = nil
        XCTAssertEqual(p.accept(a), .failure(.otherVersion(shown: "2")))
        a["push_contract"] = 2
        XCTAssertEqual(p.accept(a), .failure(.otherVersion(shown: "2")))
        a["push_contract"] = 4
        XCTAssertEqual(p.accept(a), .failure(.otherVersion(shown: "4")))
        a["push_contract"] = "3"
        XCTAssertEqual(p.accept(a), .failure(.otherVersion(shown: "unknown")))
        a["push_contract"] = true
        XCTAssertEqual(p.accept(a), .failure(.otherVersion(shown: "unknown")))
        a["push_contract"] = 3.0
        XCTAssertEqual(p.accept(a), .failure(.otherVersion(shown: "unknown")))
    }

    func testTheVersionIsCheckedBeforeTheProof() throws {
        var a = vectorAnswer
        a["push_contract"] = 2
        a["push_key_proof"] = String(repeating: "0", count: 64)
        XCTAssertEqual(try vectorPairing().accept(a), .failure(.otherVersion(shown: "2")))
    }

    func testAChangedKeyOrProofRefusesThePairing() throws {
        let p = try vectorPairing()
        var a = vectorAnswer
        a["push_key_proof"] = String(repeating: "0", count: 64)
        XCTAssertEqual(p.accept(a), .failure(.proofMismatch))
        a = vectorAnswer
        // Another computer key, with the real proof: the proof covers the key.
        a["push_public_key"] = Curve25519.KeyAgreement.PrivateKey().publicKey.rawRepresentation.hex
        XCTAssertEqual(p.accept(a), .failure(.proofMismatch))
        // A different phone key: the computer's proof covers what it received.
        let other = try XCTUnwrap(PushPairing(pushSecret: Data(hex: pushSecret)!))
        XCTAssertEqual(other.accept(vectorAnswer), .failure(.proofMismatch))
        // A different QR secret.
        let wrongSecret = try XCTUnwrap(PushPairing(pushSecret: Data(repeating: 7, count: 32),
                                                    privateKey: Curve25519.KeyAgreement.PrivateKey(rawRepresentation: Data(hex: phonePrivate)!)))
        XCTAssertEqual(wrongSecret.accept(vectorAnswer), .failure(.proofMismatch))
    }

    func testMalformedFields() throws {
        let p = try vectorPairing()
        for (k, v) in [("push_public_key", "short"), ("push_public_key", computerPublic.uppercased()),
                       ("push_key_proof", "zz")] {
            var a = vectorAnswer
            a[k] = v
            XCTAssertEqual(p.accept(a), .failure(.malformed), "\(k)=\(v)")
        }
    }

    func testALowOrderComputerKeyIsRefused() throws {
        // An all-zero public key gives an all-zero agreement.
        XCTAssertEqual(try vectorPairing().derive(computerPublic: Data(count: 32)), .failure(.agreementFailed))
    }

    func testOnlyA32ByteSecret() {
        XCTAssertNil(PushPairing(pushSecret: Data(count: 31)))
        XCTAssertNil(PushPairing(pushSecret: Data(count: 33)))
    }

    func testKeysNeverPrint() throws {
        let keys = try vectorPairing().accept(vectorAnswer).get()
        for text in ["\(keys)", String(reflecting: keys)] {
            XCTAssertFalse(text.contains(senderToken), text)
            XCTAssertFalse(text.contains(aeadKey), text)
        }
    }
}

/// The identity check against a hello signed by the server's own code
/// (`backend.web.core.mobile_pair.hello_message`, a fixed test key).
final class HelloCheckTests: XCTestCase {
    let pub = Data(base64Encoded: "xv0t0H0Buu6FA2f5SlL1wY3l/w6OTHhziyn9w1tJg/U=")!
    let host = "ethan-laptop.tail1234.ts.net"
    let nonce = "n0nce-for-the-t155-tests_0123456789"
    let origins = ["https://ethan-laptop.tail1234.ts.net"]
    let sig = "wh+tE4GZsjsQDoxyJrEFhND6E06JpbVlscA6SvyF6NWUQeTV1n/NrLVW5tGXN/yYm3sRjGJZ5Lbb/WLt6WfJBQ=="
    let sigLoopback = "oqoJ1Ht8WEQHPJjuW+bTgikSPt//lrEYh0VV3TZv5LfJXeTjuSwbk/QtaPe595TcfkHEgTaAKjBFXr3SjC+/Aw=="
    let messageHex = "6d6670686f6e652d68656c6c6f2d76320a657468616e2d6c6170746f702e7461696c313233342e74732e6e65740a6e306e63652d666f722d7468652d743135352d74657374735f303132333435363738390a310a33363a68747470733a2f2f657468616e2d6c6170746f702e7461696c313233342e74732e6e6574"

    var hello: [String: Any] {
        ["v": 2, "host": host, "nonce": nonce, "addresses": origins, "sig": sig,
         "identity": ["pub": pub.base64EncodedString()]]
    }

    func testTheSignedBytesMatchTheServer() {
        XCTAssertEqual(HelloCheck.message(host: host, nonce: nonce, https: origins).hex, messageHex)
    }

    func testTheFingerprintMatchesTheServer() {
        XCTAssertEqual(HelloCheck.fingerprint(of: pub), "95a3ffd6e12dad10837598786e552c15")
    }

    func testAValidHelloGivesItsSignedOrigins() {
        XCTAssertEqual(HelloCheck.verify(hello, expectedHost: host, nonce: nonce, identityKey: pub),
                       [Origin("https://ethan-laptop.tail1234.ts.net")!])
        XCTAssertEqual(HelloCheck.verify(hello, expectedHost: host.uppercased(), nonce: nonce, identityKey: pub)?.count, 1)
    }

    func testALoopbackHelloWithNoAddresses() {
        var h = hello
        h["addresses"] = [String]()
        h["sig"] = sigLoopback
        XCTAssertEqual(HelloCheck.verify(h, expectedHost: "127.0.0.1:8765", nonce: nonce, identityKey: pub), [])
    }

    func testEveryChangeBreaksIt() {
        let other = Curve25519.Signing.PrivateKey().publicKey.rawRepresentation
        XCTAssertNil(HelloCheck.verify(hello, expectedHost: "evil.tail1234.ts.net", nonce: nonce, identityKey: pub))
        XCTAssertNil(HelloCheck.verify(hello, expectedHost: host, nonce: nonce + "x", identityKey: pub))
        XCTAssertNil(HelloCheck.verify(hello, expectedHost: host, nonce: nonce, identityKey: other))
        var h = hello
        h["addresses"] = origins + ["https://evil.example"]
        XCTAssertNil(HelloCheck.verify(h, expectedHost: host, nonce: nonce, identityKey: pub), "an added origin")
        h["addresses"] = [String]()
        XCTAssertNil(HelloCheck.verify(h, expectedHost: host, nonce: nonce, identityKey: pub), "a dropped origin")
        h = hello
        h["v"] = 1
        XCTAssertNil(HelloCheck.verify(h, expectedHost: host, nonce: nonce, identityKey: pub), "v1")
        h = hello
        h["sig"] = "AAAA"
        XCTAssertNil(HelloCheck.verify(h, expectedHost: host, nonce: nonce, identityKey: pub))
        XCTAssertNil(HelloCheck.verify(nil, expectedHost: host, nonce: nonce, identityKey: pub))
    }

    func testNonces() {
        let a = HelloCheck.newNonce(), b = HelloCheck.newNonce()
        XCTAssertNotEqual(a, b)
        XCTAssertTrue((16...128).contains(a.count))
        XCTAssertTrue(a.unicodeScalars.allSatisfy { CharacterSet.alphanumerics.contains($0) || $0 == "-" || $0 == "_" })
    }
}
