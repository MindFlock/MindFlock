import CryptoKit
import Foundation

/// The phone's side of the push key agreement at pairing, contract version 3
/// (relay/CONTRACT.md §2; reference `mindflock_relay/e2e.py` `phone_request`,
/// `phone_pair`; checked against `contract/vectors.toml` by
/// `PushPairingTests`).
///
/// The phone makes an X25519 key pair for the computer, sends its public key
/// and its phone uid with a proof keyed by the QR's push secret, checks the
/// computer's answer in the contract's order, and derives the pairing's lock
/// key and sender token with the push secret at the end of the HKDF info. The
/// pairing flow erases the push secret once the answer is handled, in every
/// row of §2.7, and lets go of the key pair in every row but 9.
struct PushPairing {
    static let contractVersion = 3
    static let contractField = "push_contract"
    static let noPushValue = "none"
    static let salt = Data("mindflock-push/v1".utf8)
    static let labelAEAD = Data("c2p aead key".utf8)
    static let labelSender = Data("relay sender token".utf8)
    static let labelPhoneKey = Data("mindflock-push/v2|phone key|".utf8)
    static let labelComputerKey = Data("mindflock-push/v2|computer key|".utf8)

    let privateKey: Curve25519.KeyAgreement.PrivateKey
    let phoneUID: Data
    private let secret: PushSecret

    init?(pushSecret: PushSecret, phoneUID: Data,
          privateKey: Curve25519.KeyAgreement.PrivateKey = .init()) {
        guard pushSecret.data?.count == 32, phoneUID.count == PhoneUID.length else { return nil }
        self.secret = pushSecret
        self.phoneUID = phoneUID
        self.privateKey = privateKey
    }

    var phonePublic: Data { privateKey.publicKey.rawRepresentation }

    /// What the pair request carries beside the ticket (§2.2, §2.6.2, §2.7):
    /// the phone uid (also sent without push), the key, its proof over the key
    /// and the uid, and the contract version.
    var requestFields: [String: Any] {
        let s = secret.data ?? Data()
        return [
            "phone_uid": phoneUID.hex,
            "push_public_key": phonePublic.hex,
            "push_key_proof": Self.mac(s, Self.labelPhoneKey + phonePublic + phoneUID).hex,
            Self.contractField: Self.contractVersion,
        ]
    }

    /// The phone's decision on one pair answer with status 200 (§2.7).
    enum Outcome: Equatable {
        /// Row 9: keys agreed.
        case push(PushKeys)
        /// Pair without push. `tellComputer`: the answer carried a key, so the
        /// computer may hold one the phone will not use; the phone owes it a
        /// "no push" word (rows 5 and a no-push answer with a key beside it).
        case noPush(NoPush, tellComputer: Bool)
        /// Row 8: refuse the whole pairing.
        case refuse
    }

    enum NoPush: Equatable {
        /// The answer's `push_contract` is missing or not 3; `shown` is its
        /// version ("2" for missing).
        case otherVersion(shown: String)
        /// `{"push_contract": 3, "push": "none"}`: the computer holds no
        /// secret for the code, or did not get this phone's version.
        case notSetUp
    }

    /// The checks of the pair answer, in the contract's order: (2) the
    /// version, (3) the no-push form, (4) the computer's key against the QR,
    /// then the derivation. Step (1), "did the phone send push fields", is
    /// the caller's: it holds a `PushPairing` only then.
    func accept(_ answer: [String: Any]) -> Outcome {
        let madeKey = answer["push_public_key"] != nil
        let theirs = answer[Self.contractField]
        let version = SealedNote.int(theirs)
        guard version == Self.contractVersion else {
            let shown = (theirs == nil || theirs is NSNull) ? "2" : version.map(String.init) ?? "unknown"
            return .noPush(.otherVersion(shown: shown), tellComputer: madeKey)
        }
        if answer["push"] as? String == Self.noPushValue {
            return .noPush(.notSetUp, tellComputer: madeKey)
        }
        guard let s = secret.data,
              let pubHex = answer["push_public_key"] as? String, PairLink.isHex(pubHex, count: 64),
              let proofHex = answer["push_key_proof"] as? String, PairLink.isHex(proofHex, count: 64),
              let computerPublic = Data(hex: pubHex), let proof = Data(hex: proofHex),
              HMAC<SHA256>.isValidAuthenticationCode(
                proof, authenticating: Self.labelComputerKey + computerPublic + phonePublic,
                using: SymmetricKey(data: s))
        else { return .refuse }
        guard let keys = derive(computerPublic: computerPublic) else { return .refuse }
        return .push(keys)
    }

    /// §2.4–§2.5: X25519 (an all-zero result refused), then HKDF-SHA256 with
    /// `info = label ‖ computer_public ‖ phone_public ‖ push_secret`.
    func derive(computerPublic: Data) -> PushKeys? {
        guard let s = secret.data,
              let peer = try? Curve25519.KeyAgreement.PublicKey(rawRepresentation: computerPublic),
              let shared = try? privateKey.sharedSecretFromKeyAgreement(with: peer)
        else { return nil }
        let allZero = shared.withUnsafeBytes { $0.allSatisfy { $0 == 0 } }
        guard !allZero else { return nil }
        let info = computerPublic + phonePublic + s
        func hkdf(_ label: Data) -> Data {
            shared.hkdfDerivedSymmetricKey(using: SHA256.self, salt: Self.salt,
                                           sharedInfo: label + info, outputByteCount: 32)
                .withUnsafeBytes { Data($0) }
        }
        return PushKeys(phonePrivate: privateKey.rawRepresentation, computerPublic: computerPublic,
                        aeadKey: hkdf(Self.labelAEAD), senderToken: hkdf(Self.labelSender).hex)
    }

    /// A JSON whole number (not a boolean, not a fraction).
    static func jsonInt(_ value: Any?) -> Int? { SealedNote.int(value) }

    static func mac(_ secret: Data, _ data: Data) -> Data {
        Data(HMAC<SHA256>.authenticationCode(for: data, using: SymmetricKey(data: secret)))
    }
}

/// The phone's own id (relay/CONTRACT.md §2.9): 16 bytes from a secure random
/// source, made the first time it is needed and kept in the Keychain (this
/// device only, after first unlock), so it survives a reinstall. Sent, as
/// `phone_uid`, only to a computer, in every pair request; never to the
/// relay, never logged.
enum PhoneUID {
    static let length = 16
    static let account = "phone"
    static func service(_ prefix: String) -> String { prefix + ".phone-uid" }

    /// The kept id, made now if there is none. Throws when the Keychain cannot
    /// be read (before the first unlock): then no new id is made, so the kept
    /// one is never replaced.
    static func get(store: SecretStore, prefix: String = Shared.appID) throws -> Data {
        if let kept = try store.read(service: service(prefix), account: account), kept.count == length {
            return kept
        }
        var bytes = [UInt8](repeating: 0, count: length)
        guard SecRandomCopyBytes(kSecRandomDefault, length, &bytes) == errSecSuccess else {
            throw KeychainError(status: errSecAllocate)
        }
        let made = Data(bytes)
        try store.write(made, service: service(prefix), account: account)
        return made
    }
}
