import CryptoKit
import Foundation

/// The phone's side of the push key agreement at pairing, contract version 3
/// (relay/CONTRACT.md §2; reference `mindflock_relay/e2e.py`; checked against
/// `contract/vectors.toml` by `PushPairingTests`).
///
/// The phone makes an X25519 key pair for the computer, sends its public key
/// with a proof keyed by the QR's push secret, checks the computer's key and
/// proof in the answer, and derives the pairing's lock key and sender token.
/// The push secret is dropped as soon as the keys are derived (or the checks
/// fail): `PushPairing` is a value the pairing flow lets go of.
struct PushPairing {
    static let contractVersion = 3
    static let contractField = "push_contract"
    static let salt = Data("mindflock-push/v1".utf8)
    static let labelAEAD = Data("c2p aead key".utf8)
    static let labelSender = Data("relay sender token".utf8)
    static let labelPhoneKey = Data("mindflock-push/v2|phone key|".utf8)
    static let labelComputerKey = Data("mindflock-push/v2|computer key|".utf8)

    let privateKey: Curve25519.KeyAgreement.PrivateKey
    private let secret: Data

    init?(pushSecret: Data, privateKey: Curve25519.KeyAgreement.PrivateKey = .init()) {
        guard pushSecret.count == 32 else { return nil }
        self.secret = pushSecret
        self.privateKey = privateKey
    }

    var phonePublic: Data { privateKey.publicKey.rawRepresentation }

    /// What the pair request carries (§2.2, §2.6.2, §2.7).
    var requestFields: [String: Any] {
        [
            "push_public_key": phonePublic.hex,
            "push_key_proof": Self.mac(secret, Self.labelPhoneKey + phonePublic).hex,
            Self.contractField: Self.contractVersion,
        ]
    }

    enum Failure: Error, Equatable {
        /// The computer speaks another contract version (or none: version 2).
        /// Pairing goes ahead without notifications; `shown` is its version.
        case otherVersion(shown: String)
        /// A key or proof that is not 64 lowercase hex.
        case malformed
        /// The computer's key does not match the QR: refuse the whole pairing.
        case proofMismatch
        /// An all-zero (low-order) agreement.
        case agreementFailed
    }

    /// The phone's checks of the pair answer, in the contract's order: the
    /// version, then the computer's key against the QR, then derivation.
    func accept(_ answer: [String: Any]) -> Result<PushKeys, Failure> {
        let theirs = answer[Self.contractField]
        let version = Self.jsonInt(theirs)
        guard version == Self.contractVersion else {
            let shown = (theirs == nil || theirs is NSNull) ? "2" : version.map(String.init) ?? "unknown"
            return .failure(.otherVersion(shown: shown))
        }
        guard let pubHex = answer["push_public_key"] as? String, PairLink.isHex(pubHex, count: 64),
              let proofHex = answer["push_key_proof"] as? String, PairLink.isHex(proofHex, count: 64),
              let computerPublic = Data(hex: pubHex), let proof = Data(hex: proofHex)
        else { return .failure(.malformed) }
        let key = SymmetricKey(data: secret)
        guard HMAC<SHA256>.isValidAuthenticationCode(
            proof, authenticating: Self.labelComputerKey + computerPublic + phonePublic, using: key)
        else { return .failure(.proofMismatch) }
        return derive(computerPublic: computerPublic)
    }

    func derive(computerPublic: Data) -> Result<PushKeys, Failure> {
        guard let peer = try? Curve25519.KeyAgreement.PublicKey(rawRepresentation: computerPublic),
              let shared = try? privateKey.sharedSecretFromKeyAgreement(with: peer)
        else { return .failure(.agreementFailed) }
        let allZero = shared.withUnsafeBytes { $0.allSatisfy { $0 == 0 } }
        guard !allZero else { return .failure(.agreementFailed) }
        let info = computerPublic + phonePublic + secret
        func hkdf(_ label: Data) -> Data {
            shared.hkdfDerivedSymmetricKey(using: SHA256.self, salt: Self.salt,
                                           sharedInfo: label + info, outputByteCount: 32)
                .withUnsafeBytes { Data($0) }
        }
        return .success(PushKeys(phonePrivate: privateKey.rawRepresentation,
                                 computerPublic: computerPublic,
                                 aeadKey: hkdf(Self.labelAEAD),
                                 senderToken: hkdf(Self.labelSender).hex))
    }

    /// A JSON whole number (not a boolean, not a fraction), as the contract
    /// asks of `push_contract`.
    static func jsonInt(_ value: Any?) -> Int? {
        guard let n = value as? NSNumber, CFGetTypeID(n) != CFBooleanGetTypeID(),
              !CFNumberIsFloatType(n) else { return nil }
        return n.intValue
    }

    static func mac(_ secret: Data, _ data: Data) -> Data {
        Data(HMAC<SHA256>.authenticationCode(for: data, using: SymmetricKey(data: secret)))
    }
}

/// One pairing's push keys, kept in the Keychain (this device only) for the
/// notification code (T-157). Never logged: its descriptions are redacted.
struct PushKeys: Codable, Equatable, CustomStringConvertible, CustomDebugStringConvertible {
    let phonePrivate: Data
    let computerPublic: Data
    let aeadKey: Data
    /// 64 lowercase hex, the relay's Bearer.
    let senderToken: String

    /// The "push id" Settings › About shows (CONTRACT.md §4.7): the first 16
    /// hex characters of SHA-256 of the sender token's bytes.
    var pushID: String {
        guard let raw = Data(hex: senderToken) else { return "" }
        return String(Data(SHA256.hash(data: raw)).hex.prefix(16))
    }

    var description: String { "PushKeys(redacted)" }
    var debugDescription: String { description }
}
