import Foundation

/// Where a pairing code came from. Only a code read from the QR may set up
/// notifications (relay/CONTRACT.md §2.6.6): the app's own scanner, or the
/// computer's `/pair` page handing the Camera's scan to the app as
/// `mindflock://pair` over https (§2.6.1, "The /pair page"). A pasted link,
/// or any other link, has no push secret, even when its text carries one.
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
/// - `mindflock://pair?origin=<origin>#<ticket>[.<fingerprint>[.<push secret>]]`
///   (the computer's `/pair` page handing the code to the app; the push
///   secret is kept only when `origin` is https)
///
/// The fragment's third part (relay/CONTRACT.md §2.6.1): absent is "pair
/// without push"; anything but 64 lowercase hex after a fingerprint is not a
/// pairing code at all, and nothing is paired.
///
/// The ticket and the push secret are secrets: `description` never shows them,
/// and nothing logs a `PairLink`.
struct PairLink: Equatable, CustomStringConvertible, CustomDebugStringConvertible {
    let origin: Origin
    let ticket: String
    /// The computer's identity fingerprint, 32 lowercase hex (sha256 of its
    /// Ed25519 key, first 16 bytes). nil when the computer had no identity.
    let fingerprint: String?
    /// The QR's 32-byte push secret: set only for a code read from the QR
    /// (`PairSource`), and erased once the pairing has used it (§2.6.1).
    let pushSecret: PushSecret?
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
            // The /pair page only hands over a secret it got over TLS that ends
            // on the computer (D52): never from a plain-http origin.
            let fromQR = source == .scan || (source == .link && origin.isHTTPS)
            return code(c.percentEncodedFragment, origin: origin, source: source, keepSecret: fromQR)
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
        return code(c.percentEncodedFragment, origin: origin, source: source, keepSecret: source == .scan)
    }

    private static func code(_ fragment: String?, origin: Origin, source: PairSource,
                             keepSecret: Bool) -> Result<PairLink, Failure> {
        guard let fragment, !fragment.isEmpty else { return .failure(.badCode) }
        let frag = fragment.removingPercentEncoding ?? fragment
        let parts = frag.split(separator: ".", omittingEmptySubsequences: false).map(String.init)
        guard (1...3).contains(parts.count), isTicket(parts[0]) else { return .failure(.badCode) }
        var fingerprint: String?
        var secret: PushSecret?
        if parts.count >= 2 {
            guard isHex(parts[1], count: 32) else { return .failure(.badCode) }
            fingerprint = parts[1]
        }
        if parts.count == 3 {
            guard isHex(parts[2], count: 64), let bytes = Data(hex: parts[2]),
                  let s = PushSecret(bytes) else { return .failure(.badCode) }
            secret = keepSecret ? s : nil
        }
        return .success(PairLink(origin: origin, ticket: parts[0], fingerprint: fingerprint,
                                 pushSecret: secret, source: source))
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

/// The QR's push secret (relay/CONTRACT.md §2.6.1): 32 bytes, kept only in
/// memory, and erased by the pairing once it has checked the computer's proof
/// and derived the keys, or when the pairing fails, in every row of §2.7. One
/// object, shared by every copy of the `PairLink`, so erasing it erases it
/// everywhere. Never printed.
final class PushSecret: Equatable, CustomStringConvertible, CustomDebugStringConvertible {
    private var bytes: [UInt8]
    private(set) var isErased = false

    init?(_ data: Data) {
        guard data.count == 32 else { return nil }
        bytes = [UInt8](data)
    }

    /// The bytes, or nil once erased.
    var data: Data? { isErased ? nil : Data(bytes) }

    /// Overwrites the bytes with zeros and forgets them.
    func erase() {
        for i in bytes.indices { bytes[i] = 0 }
        bytes.removeAll()
        isErased = true
    }

    deinit { erase() }

    static func == (a: PushSecret, b: PushSecret) -> Bool { a === b || (a.data != nil && a.data == b.data) }
    var description: String { "PushSecret(redacted)" }
    var debugDescription: String { description }
}
