import CryptoKit
import Foundation

/// Opening a sealed note from the computer (relay/CONTRACT.md §3; reference
/// `mindflock_relay/e2e.py` `open_sealed`, `PhoneInbox`; checked against
/// `contract/vectors.toml` by `SealedNoteTests`).
///
/// ```
/// blob   = 0x01 ‖ nonce (12) ‖ AES-256-GCM(aead_key, nonce, padded, aad) ‖ tag (16)
/// padded = uint16 big-endian length ‖ the JSON (UTF-8) ‖ zero bytes
/// ```
enum SealedNote {
    static let version = 3
    static let versionByte: UInt8 = 0x01
    /// How far in the future a note's `iat` may be (5 minutes).
    static let clockSkew = 300

    enum Failure: Error, Equatable {
        case notABlob
        /// Wrong key, wrong AAD (moved to another kind), or changed on the way.
        case cannotOpen
        case badPadding
        case notJSON
        case otherVersion
        case missingFields
        case fromTheFuture
        case expired
        case seenBefore
        case otherKind
    }

    /// §3.2: the AAD of a notification of card kind `kind`.
    static func aadNotify(_ kind: String) -> Data { Data("mindflock-push/v2|notify|\(kind)".utf8) }
    static func aadActivityState(_ activityID: String) -> Data {
        Data("mindflock-push/v2|activity-state|\(activityID)".utf8)
    }
    static let aadActivityAttributes = Data("mindflock-push/v2|activity-attributes".utf8)

    /// Unlocks one blob; the JSON object inside, or why not.
    static func open(_ text: String, key: Data, aad: Data) -> Result<[String: Any], Failure> {
        guard let raw = Data(base64Encoded: text), raw.first == versionByte, raw.count >= 1 + 12 + 16 + 2
        else { return .failure(.notABlob) }
        let padded: Data
        do {
            let box = try AES.GCM.SealedBox(combined: raw.dropFirst())
            padded = try AES.GCM.open(box, using: SymmetricKey(data: key), authenticating: aad)
        } catch {
            return .failure(.cannotOpen)
        }
        let bytes = [UInt8](padded)
        guard bytes.count >= 2 else { return .failure(.badPadding) }
        let n = Int(bytes[0]) << 8 | Int(bytes[1])
        guard 2 + n <= bytes.count, bytes[(2 + n)...].allSatisfy({ $0 == 0 }) else { return .failure(.badPadding) }
        guard let obj = try? JSONSerialization.jsonObject(with: Data(bytes[2..<(2 + n)])),
              let json = obj as? [String: Any]
        else { return .failure(.notJSON) }
        return .success(json)
    }

    /// A JSON whole number (not a boolean, not a fraction).
    static func int(_ value: Any?) -> Int? {
        guard let n = value as? NSNumber, CFGetTypeID(n) != CFBooleanGetTypeID(),
              !CFNumberIsFloatType(n) else { return nil }
        return n.intValue
    }

    /// The fields every message carries (§3.3), and the times (§3.4).
    static func checkCommon(_ m: [String: Any], now: Int, fresh: Bool = true) -> Failure? {
        guard int(m["v"]) == version else { return .otherVersion }
        guard m["mid"] is String, let iat = int(m["iat"]), let exp = int(m["exp"]) else { return .missingFields }
        if iat > now + clockSkew { return .fromTheFuture }
        if fresh, exp < now { return .expired }
        return nil
    }
}

/// The notes the phone has opened: each note's `mid` until its `exp`, in the
/// app group, so the extension (a new process for each push) and the app
/// refuse a replay (§3.4).
struct NoteInbox {
    let seen: LockedFile<[String: Int]>
    var clock: () -> Date = Date.init

    init(folder: URL? = nil, clock: @escaping () -> Date = Date.init) {
        seen = LockedFile(name: "seen-notes.json", folder: folder)
        self.clock = clock
    }

    /// Opens a notification of kind `kind` with `key` and makes every check
    /// of §3.4; a note that passes is remembered as seen.
    func openNotify(kind: String, blob: String, key: Data) -> Result<[String: Any], SealedNote.Failure> {
        switch SealedNote.open(blob, key: key, aad: SealedNote.aadNotify(kind)) {
        case .failure(let f): return .failure(f)
        case .success(let m):
            guard m["kind"] as? String == kind else { return .failure(.otherKind) }
            return accept(m)
        }
    }

    func accept(_ m: [String: Any]) -> Result<[String: Any], SealedNote.Failure> {
        let now = Int(clock().timeIntervalSince1970)
        if let f = SealedNote.checkCommon(m, now: now) { return .failure(f) }
        let mid = m["mid"] as! String
        let exp = SealedNote.int(m["exp"])!
        return seen.update { (ids: inout [String: Int]?) -> Result<[String: Any], SealedNote.Failure> in
            var known = (ids ?? [:]).filter { $0.value >= now }
            defer { ids = known }
            if known[mid] != nil { return .failure(.seenBefore) }
            known[mid] = exp
            return .success(m)
        }
    }
}
