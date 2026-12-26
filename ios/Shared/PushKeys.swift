import CryptoKit
import Foundation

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

extension Data {
    /// Lowercase or uppercase hex to bytes; nil for anything else.
    init?(hex: String) {
        guard hex.count % 2 == 0 else { return nil }
        var out = Data(capacity: hex.count / 2)
        var i = hex.startIndex
        while i < hex.endIndex {
            let j = hex.index(i, offsetBy: 2)
            guard let b = UInt8(hex[i..<j], radix: 16) else { return nil }
            out.append(b)
            i = j
        }
        self = out
    }

    var hex: String { map { String(format: "%02x", $0) }.joined() }
}
