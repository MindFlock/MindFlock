import Foundation

/// Where a pairing code came from. Only a code the app's own scanner read
/// may set up notifications (relay/CONTRACT.md §2.6.6): a pasted or opened
/// link has no push secret, even when its text carries one.
enum PairSource: Equatable {
    case scan
    case paste
    case link
}

/// A pairing code, read from the QR on Settings › Your phone.
///
/// Forms accepted (docs/iphone.md, "The pairing code"):
/// - `https://<host>/pair#<ticket>[.<fingerprint>[.<push secret>]]` (the QR;
///   `http://` when the computer has no https yet)
/// - `mindflock://pair?origin=<origin>#<ticket>[.<fingerprint>]` (the
///   computer's `/pair` page handing the code to the app)
///
/// The ticket and the push secret are secrets: `description` never shows them,
/// and nothing logs a `PairLink`.
struct PairLink: Equatable, CustomStringConvertible, CustomDebugStringConvertible {
    let origin: Origin
    let ticket: String
    /// The computer's identity fingerprint, 32 lowercase hex (sha256 of its
    /// Ed25519 key, first 16 bytes). nil when the computer had no identity.
    let fingerprint: String?
    /// The QR's 32-byte push secret; only ever set for `.scan`.
    let pushSecret: Data?
    let source: PairSource

    var description: String { "PairLink(\(origin.host), source: \(source), redacted)" }
    var debugDescription: String { description }

    enum Failure: Error, Equatable {
        /// Not a MindFlock pairing code at all.
        case notALink
        /// An old link that signs in with the shared access token.
        case sharedToken
        /// A pairing link whose code is missing or malformed.
        case badCode
    }

    static func parse(_ text: String, source: PairSource) -> Result<PairLink, Failure> {
        let trimmed = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !trimmed.isEmpty, !trimmed.contains(" "), let url = URL(string: trimmed),
              let c = URLComponents(url: url, resolvingAgainstBaseURL: false),
              let scheme = c.scheme?.lowercased()
        else { return .failure(.notALink) }

        if scheme == "mindflock" {
            guard c.host?.lowercased() == "pair",
                  let raw = c.queryItems?.first(where: { $0.name == "origin" })?.value,
                  let origin = Origin(raw)
            else { return .failure(.notALink) }
            return code(c.percentEncodedFragment, origin: origin, source: source)
        }

        guard scheme == "http" || scheme == "https", let origin = Origin(url: url) else {
            return .failure(.notALink)
        }
        if c.queryItems?.contains(where: { $0.name == "token" }) == true
            || (c.fragment ?? "").contains("token=") {
            return .failure(.sharedToken)
        }
        let path = c.path.hasSuffix("/") ? String(c.path.dropLast()) : c.path
        guard path.hasSuffix("/pair") else { return .failure(.notALink) }
        return code(c.percentEncodedFragment, origin: origin, source: source)
    }

    private static func code(_ fragment: String?, origin: Origin, source: PairSource) -> Result<PairLink, Failure> {
        guard let fragment, !fragment.isEmpty else { return .failure(.badCode) }
        let frag = fragment.removingPercentEncoding ?? fragment
        let parts = frag.split(separator: ".", omittingEmptySubsequences: false).map(String.init)
        guard (1...3).contains(parts.count), isTicket(parts[0]) else { return .failure(.badCode) }
        var fingerprint: String?
        var secret: Data?
        if parts.count >= 2 {
            guard isHex(parts[1], count: 32) else { return .failure(.badCode) }
            fingerprint = parts[1]
        }
        if parts.count == 3 {
            guard isHex(parts[2], count: 64), let bytes = Data(hex: parts[2]) else { return .failure(.badCode) }
            secret = bytes
        }
        return .success(PairLink(origin: origin, ticket: parts[0], fingerprint: fingerprint,
                                 pushSecret: source == .scan ? secret : nil, source: source))
    }

    /// The server's ticket form: 16 to 128 URL-safe characters.
    static func isTicket(_ s: String) -> Bool {
        (16...128).contains(s.count) && s.unicodeScalars.allSatisfy {
            CharacterSet.alphanumerics.contains($0) && $0.isASCII || $0 == "-" || $0 == "_"
        }
    }

    static func isHex(_ s: String, count: Int) -> Bool {
        s.count == count && s.unicodeScalars.allSatisfy { ("0"..."9").contains($0) || ("a"..."f").contains($0) }
    }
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
