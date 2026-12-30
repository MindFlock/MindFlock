import CryptoKit
import XCTest
@testable import MindFlock

/// The push key agreement against relay/CONTRACT.md version 3's fixed vectors
/// (`relay/contract/vectors.toml`, fourth amendment: the phone uid in the
/// phone's proof), byte for byte, and the phone's checks of the pair answer in
/// the order of §2.7.
final class PushPairingTests: XCTestCase {
    // contract/vectors.toml (contract_version = 3). Test keys only: each is
    // SHA-256 of a public label.
    let phonePrivate = "4d623ca3bddfd0413da998a2475bbbeddb7198eb0a03a0cae841e708ac8b1c57"
    let phonePublic = "5fab7b8526f4ecdfadb4ffeb42161a7ffd8fe257177bb9f8750abb20275e7759"
    let computerPrivate = "7cc65c242f0322fd7eee40e7804597d02f2501602814c7ed3d2b0deca02bfaf5"
    let computerPublic = "6c1d986f6180067bf0e07a10b9094295cb20916054d6c36af5115fd587ba2f60"
    let sharedSecret = "607bff11d8c2b6f45045bf5e8604d79bf52acb901d32278248b390fe3fc3ab30"
    let pushSecret = "8475fdc5150d575c54d3f971533bb73d682a0b85e43c3caff3aa6a2f4f79fa09"
    let phoneUID = "2a821e6198b0f933676f206dbd7ddae9"
    let phoneProof = "a2c5276ba52b9c220609b721fdef2f732599c8ce8db1bf3f1fbc2d385ff1edd5"
    let computerProof = "ee3dfca34cb2ad1cd1986ce8a5ad013865d27d28757c167231bbae29c021e1e1"
    let hkdfInfoAEAD = "6332702061656164206b65796c1d986f6180067bf0e07a10b9094295cb20916054d6c36af5115fd587ba2f605fab7b8526f4ecdfadb4ffeb42161a7ffd8fe257177bb9f8750abb20275e77598475fdc5150d575c54d3f971533bb73d682a0b85e43c3caff3aa6a2f4f79fa09"
    let aeadKey = "adad4e9d98856549a2d4723989a2baaaa776d44e686083688d2819d667bae19c"
    let senderToken = "5a6ef2dbfbe9d4f823695295cb71cfeb828e61493211a3685e9667b65bfb787a"
    let senderTokenSHA = "b01d5ffa11852b4b572c4da8d84297cc840d238e9d6a6960a0dbbb46a4b25a6b"
    let pairRequestJSON = "{\"phone_uid\":\"2a821e6198b0f933676f206dbd7ddae9\",\"push_public_key\":\"5fab7b8526f4ecdfadb4ffeb42161a7ffd8fe257177bb9f8750abb20275e7759\",\"push_key_proof\":\"a2c5276ba52b9c220609b721fdef2f732599c8ce8db1bf3f1fbc2d385ff1edd5\",\"push_contract\":3}"
    let pairResponseJSON = "{\"push_public_key\":\"6c1d986f6180067bf0e07a10b9094295cb20916054d6c36af5115fd587ba2f60\",\"push_key_proof\":\"ee3dfca34cb2ad1cd1986ce8a5ad013865d27d28757c167231bbae29c021e1e1\",\"push_contract\":3}"

    func secret(_ hex: String? = nil) throws -> PushSecret {
        try XCTUnwrap(PushSecret(XCTUnwrap(Data(hex: hex ?? pushSecret))))
    }

    func vectorPairing(secret s: PushSecret? = nil) throws -> PushPairing {
        let key = try Curve25519.KeyAgreement.PrivateKey(rawRepresentation: XCTUnwrap(Data(hex: phonePrivate)))
        return try XCTUnwrap(PushPairing(pushSecret: s ?? secret(), phoneUID: XCTUnwrap(Data(hex: phoneUID)),
                                         privateKey: key))
    }

    var vectorAnswer: [String: Any] {
        try! JSONSerialization.jsonObject(with: Data(pairResponseJSON.utf8)) as! [String: Any]
    }

    func keys(_ o: PushPairing.Outcome) -> PushKeys? { if case .push(let k) = o { return k }; return nil }

    func testTheRequestFieldsAreTheVectorRequest() throws {
        let fields = try vectorPairing().requestFields
        let want = try XCTUnwrap(JSONSerialization.jsonObject(with: Data(pairRequestJSON.utf8)) as? [String: Any])
        XCTAssertEqual(fields as NSDictionary, want as NSDictionary)
        XCTAssertEqual(fields["push_key_proof"] as? String, phoneProof)
        XCTAssertEqual(fields["phone_uid"] as? String, phoneUID, "the phone uid is in every request with push")
        XCTAssertNil(fields["push_secret"], "the push secret never goes over any network")
    }

    /// §2.6.2: the proof covers the phone key and the phone uid, in that order.
    func testThePhoneProofCoversTheKeyAndTheUID() throws {
        let p = try vectorPairing()
        let s = try XCTUnwrap(Data(hex: pushSecret))
        let byHand = PushPairing.mac(s, Data("mindflock-push/v2|phone key|".utf8) + Data(hex: phonePublic)! + Data(hex: phoneUID)!)
        XCTAssertEqual(byHand.hex, phoneProof)
        var otherUID = try XCTUnwrap(Data(hex: phoneUID)); otherUID[0] ^= 1
        let q = try XCTUnwrap(PushPairing(pushSecret: secret(), phoneUID: otherUID, privateKey: p.privateKey))
        XCTAssertNotEqual(q.requestFields["push_key_proof"] as? String, phoneProof)
    }

    func testTheAnswerChecksAndDerivesTheVectorKeys() throws {
        let k = try XCTUnwrap(keys(vectorPairing().accept(vectorAnswer)))
        XCTAssertEqual(k.aeadKey.hex, aeadKey)
        XCTAssertEqual(k.senderToken, senderToken)
        XCTAssertEqual(Data(SHA256.hash(data: Data(hex: k.senderToken)!)).hex, senderTokenSHA)
        XCTAssertEqual(k.computerPublic.hex, computerPublic)
        XCTAssertEqual(k.phonePrivate.hex, phonePrivate)
        XCTAssertEqual(k.pushID, String(senderTokenSHA.prefix(16)))
    }

    /// §2.5: the HKDF info is label ‖ computer public ‖ phone public ‖ push
    /// secret, and the shared secret is the vector's.
    func testTheKeyDerivationTakesThePushSecretLast() throws {
        let phone = try Curve25519.KeyAgreement.PrivateKey(rawRepresentation: XCTUnwrap(Data(hex: phonePrivate)))
        let computer = try Curve25519.KeyAgreement.PublicKey(rawRepresentation: XCTUnwrap(Data(hex: computerPublic)))
        let shared = try phone.sharedSecretFromKeyAgreement(with: computer)
        XCTAssertEqual(shared.withUnsafeBytes { Data($0) }.hex, sharedSecret)
        let info = Data("c2p aead key".utf8) + Data(hex: computerPublic)! + Data(hex: phonePublic)! + Data(hex: pushSecret)!
        XCTAssertEqual(info.hex, hkdfInfoAEAD)
        let k = shared.hkdfDerivedSymmetricKey(using: SHA256.self, salt: Data("mindflock-push/v1".utf8),
                                               sharedInfo: info, outputByteCount: 32)
        XCTAssertEqual(k.withUnsafeBytes { Data($0) }.hex, aeadKey)
        // Without the secret (a version 2 derivation) the keys differ: a
        // pairing that skipped the checks fails closed.
        let v2 = shared.hkdfDerivedSymmetricKey(using: SHA256.self, salt: Data("mindflock-push/v1".utf8),
                                                sharedInfo: Data(info.dropLast(32)), outputByteCount: 32)
        XCTAssertNotEqual(v2.withUnsafeBytes { Data($0) }.hex, aeadKey)
    }

    /// The derived lock key opens the vector's sealed note: the whole chain agrees.
    func testTheDerivedKeyOpensTheVectorNote() throws {
        let k = try XCTUnwrap(keys(vectorPairing().accept(vectorAnswer)))
        let m = try SealedNote.open(SealedNoteTests.blob, key: k.aeadKey, aad: SealedNote.aadNotify("k-permission")).get()
        XCTAssertEqual(m["v"] as? Int, 3)
    }

    /// §2.7 step (2): a missing or other version means pair without push; the
    /// phone owes the computer "no push" only when the answer carries a key.
    func testAMissingOrOtherVersionSetsUpNoPush() throws {
        let p = try vectorPairing()
        var a = vectorAnswer
        a["push_contract"] = nil
        XCTAssertEqual(p.accept(a), .noPush(.otherVersion(shown: "2"), tellComputer: true))
        for (v, shown) in [(2, "2"), (4, "4")] as [(Any, String)] {
            a["push_contract"] = v
            XCTAssertEqual(p.accept(a), .noPush(.otherVersion(shown: shown), tellComputer: true))
        }
        for v in ["3", true, 3.0] as [Any] {
            a["push_contract"] = v
            XCTAssertEqual(p.accept(a), .noPush(.otherVersion(shown: "unknown"), tellComputer: true), "\(v)")
        }
        // No push field at all (a computer older than version 3): the version
        // message, and nothing to tell the computer (it made no key).
        XCTAssertEqual(p.accept([:]), .noPush(.otherVersion(shown: "2"), tellComputer: false))
    }

    func testTheVersionIsCheckedBeforeTheProof() throws {
        var a = vectorAnswer
        a["push_contract"] = 2
        a["push_key_proof"] = String(repeating: "0", count: 64)
        XCTAssertEqual(try vectorPairing().accept(a), .noPush(.otherVersion(shown: "2"), tellComputer: true))
    }

    /// §2.7 step (3): `{"push_contract": 3, "push": "none"}` is "pair without
    /// push", never a forged pairing; it wins over a key beside it, and then
    /// the phone tells the computer "no push".
    func testTheNoPushAnswer() throws {
        let p = try vectorPairing()
        XCTAssertEqual(p.accept(["push_contract": 3, "push": "none"]), .noPush(.notSetUp, tellComputer: false))
        var a = vectorAnswer
        a["push"] = "none"
        XCTAssertEqual(p.accept(a), .noPush(.notSetUp, tellComputer: true))
        a["push_key_proof"] = String(repeating: "0", count: 64)
        XCTAssertEqual(p.accept(a), .noPush(.notSetUp, tellComputer: true), "no-push wins over a bad proof")
    }

    /// §2.7 step (4), row 8: a key or proof that does not match the QR refuses
    /// the whole pairing.
    func testAChangedKeyOrProofRefusesThePairing() throws {
        let p = try vectorPairing()
        var a = vectorAnswer
        a["push_key_proof"] = String(repeating: "0", count: 64)
        XCTAssertEqual(p.accept(a), .refuse)
        a = vectorAnswer
        // Another computer key, with the real proof: the proof covers the key.
        a["push_public_key"] = Curve25519.KeyAgreement.PrivateKey().publicKey.rawRepresentation.hex
        XCTAssertEqual(p.accept(a), .refuse)
        // A different phone key: the computer's proof covers what it received.
        let other = try XCTUnwrap(PushPairing(pushSecret: secret(), phoneUID: Data(hex: phoneUID)!))
        XCTAssertEqual(other.accept(vectorAnswer), .refuse)
        // A different QR secret.
        XCTAssertEqual(try vectorPairing(secret: secret(String(repeating: "07", count: 32))).accept(vectorAnswer), .refuse)
        // No key or proof at all beside push_contract 3.
        XCTAssertEqual(p.accept(["push_contract": 3]), .refuse)
    }

    func testMalformedFieldsRefuse() throws {
        let p = try vectorPairing()
        for (k, v) in [("push_public_key", "short"), ("push_public_key", computerPublic.uppercased()),
                       ("push_key_proof", "zz")] {
            var a = vectorAnswer
            a[k] = v
            XCTAssertEqual(p.accept(a), .refuse, "\(k)=\(v)")
        }
    }

    func testALowOrderComputerKeyIsRefused() throws {
        // An all-zero public key gives an all-zero agreement.
        XCTAssertNil(try vectorPairing().derive(computerPublic: Data(count: 32)))
    }

    func testOnlyA32ByteSecretAndA16ByteUID() throws {
        XCTAssertNil(PushSecret(Data(count: 31)))
        XCTAssertNil(PushSecret(Data(count: 33)))
        XCTAssertNil(PushPairing(pushSecret: try secret(), phoneUID: Data(count: 15)))
    }

    /// §2.6.1: once erased, the secret is gone from every holder, and a
    /// pairing can no longer check or derive with it.
    func testAnErasedSecretIsGone() throws {
        let s = try secret()
        let p = try vectorPairing(secret: s)
        s.erase()
        XCTAssertTrue(s.isErased)
        XCTAssertNil(s.data)
        XCTAssertEqual(p.accept(vectorAnswer), .refuse)
        XCTAssertFalse("\(s)".contains(pushSecret))
    }

    func testKeysNeverPrint() throws {
        let k = try XCTUnwrap(keys(vectorPairing().accept(vectorAnswer)))
        for text in ["\(k)", String(reflecting: k)] {
            XCTAssertFalse(text.contains(senderToken), text)
            XCTAssertFalse(text.contains(aeadKey), text)
        }
    }

    /// §2.9: one phone uid, made once and kept in the Keychain; a Keychain
    /// that cannot be read never makes a new one.
    func testThePhoneUIDIsMadeOnceAndKept() throws {
        let store = MemoryStore()
        let a = try PhoneUID.get(store: store, prefix: "t157")
        XCTAssertEqual(a.count, 16)
        XCTAssertEqual(try PhoneUID.get(store: store, prefix: "t157"), a)
        XCTAssertNotEqual(try PhoneUID.get(store: MemoryStore(), prefix: "t157"), a, "random, not derived")
        XCTAssertThrowsError(try PhoneUID.get(store: LockedKeychain(), prefix: "t157"))
    }
}

/// A Keychain before the first unlock: every read and write fails.
final class LockedKeychain: SecretStore {
    func read(service: String, account: String) throws -> Data? { throw KeychainError(status: errSecInteractionNotAllowed) }
    func write(_ data: Data, service: String, account: String) throws { throw KeychainError(status: errSecInteractionNotAllowed) }
    func delete(service: String, account: String) throws { throw KeychainError(status: errSecInteractionNotAllowed) }
    func accounts(service: String) throws -> [String] { throw KeychainError(status: errSecInteractionNotAllowed) }
}

/// The identity check against a hello signed by the server's own code
/// (`backend.web.core.mobile_pair.hello_message`, a fixed test key).
final class HelloCheckTests: XCTestCase {
    let pub = Data(base64Encoded: "xv0t0H0Buu6FA2f5SlL1wY3l/w6OTHhziyn9w1tJg/U=")!
    let host = "studio-laptop.tail1234.ts.net"
    let nonce = "n0nce-for-the-t155-tests_0123456789"
    let origins = ["https://studio-laptop.tail1234.ts.net"]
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
                       [Origin("https://studio-laptop.tail1234.ts.net")!])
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
