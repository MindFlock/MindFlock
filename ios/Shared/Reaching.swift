import Foundation

/// Reaching a paired computer from any of the app's processes (the app, the
/// widgets, the share sheet): which computer the app shows, and the address
/// its sign-in may go to.
extension PairClient {
    /// The first usable address whose computer signs a hello listing it
    /// (notes/iphone-spikes.md, "For the app"), or nil. The sign-in goes only
    /// to an address this returns.
    func provenOrigin(_ c: Computer, allowLoopback: Bool = Computer.loopbackAllowed,
                      timeout: TimeInterval = 5) async -> Origin? {
        let candidates = Computer.usable(https: c.httpsOrigins, paired: c.pairedOrigin, allowLoopback: allowLoopback)
        guard let keyText = c.identityKey, let key = Data(base64Encoded: keyText) else { return candidates.first }
        for origin in candidates {
            let nonce = HelloCheck.newNonce()
            guard let h = try? await hello(origin: origin, nonce: nonce, timeout: timeout), h.status == 200,
                  let signed = HelloCheck.verify(h.json, expectedHost: origin.hostHeader, nonce: nonce, identityKey: key),
                  signed.contains(origin) || (origin.isLoopback && allowLoopback)
            else { continue }
            return origin
        }
        return nil
    }
}

/// Which computer the app shows, in the app group, so a widget, the share
/// sheet and Siri act on the same one. Not secret: the app's own id for it.
struct ShownComputer {
    let file: LockedFile<[String: String]>

    init(folder: URL? = nil) { file = LockedFile(name: "shown.json", folder: folder) }

    var id: String? { file.read()?["id"] }

    func set(_ id: String?) {
        file.update { (m: inout [String: String]?) in m = id.map { ["id": $0] } }
    }

    /// The computer to act on: the one shown, else the newest paired.
    func pick(from computers: [Computer]) -> Computer? {
        if let id, let c = computers.first(where: { $0.id == id }) { return c }
        return computers.last
    }
}

/// One text to a computer's Dispatch from outside the page (the share sheet,
/// Siri), with the same rule as held text (docs/iphone.md "Held text"): when
/// `GET /api/dispatch` says `request_ids: true` the text carries its own
/// `request_id`, and after a lost answer the same request goes again, which
/// the computer answers once. A computer that does not say it gets the text
/// once, with no repeat.
struct DispatchPost {
    let client: PairClient

    enum Outcome: Equatable {
        /// It reached the computer now.
        case sent(batchID: String?)
        /// An earlier send of the same request had reached it; nothing went now.
        case landedEarlier
        /// The answer was lost after sending. `canRepeat`: the computer takes
        /// request ids, so sending the same request again is safe.
        case lost(canRepeat: Bool)
        /// Nothing answered; nothing was sent.
        case notSent
        /// The computer refused it, in its words.
        case refused(String)
        /// The computer's MindFlock has no Dispatch.
        case noDispatch
    }

    /// Sends `text` with `requestID` (made once per text by the caller and
    /// kept for a repeat).
    func send(_ text: String, requestID: String, origin: Origin, credential: String) async -> Outcome {
        guard let url = origin.url(path: "/api/dispatch") else { return .notSent }
        let takesIDs: Bool
        switch try? await client.call("GET", url, bearer: credential) {
        case .none: return .notSent
        case .some(let a) where a.status == 200:
            guard a.json?["batches"] is [Any] else { return .noDispatch }
            takesIDs = a.json?["request_ids"] as? Bool == true
        case .some(let a) where a.status == 404 || a.status == 405: return .noDispatch
        case .some(let a) where a.status == 401 || a.status == 403:
            return .refused(Self.sentence(a.error) ?? "This iPhone may not send Dispatch messages to this computer.")
        case .some: return .notSent
        }
        var body: [String: Any] = ["text": text]
        if takesIDs, DispatchIDs.isRequestID(requestID) { body["request_id"] = requestID }
        let a: PairClient.Answer
        do {
            a = try await client.call("POST", url, json: body, bearer: credential, sayNoReply: true)
        } catch PairClient.Failure.noReply {
            return .lost(canRepeat: body["request_id"] != nil)
        } catch {
            return .notSent
        }
        switch a.status {
        case 200:
            if a.json?["replayed"] as? Bool == true { return .landedEarlier }
            return .sent(batchID: DispatchIDs.batchID(a.json))
        case 400, 401, 403, 404, 413, 422:
            return .refused(Self.sentence(a.error) ?? "The computer refused this message.")
        default:
            // A fault after reading it may have kept it.
            return .lost(canRepeat: body["request_id"] != nil)
        }
    }

    static func sentence(_ s: String?) -> String? {
        guard let s, !s.isEmpty else { return nil }
        let t = s.prefix(1).uppercased() + s.dropFirst()
        return t.hasSuffix(".") ? t : t + "."
    }
}

/// The ids of `POST /api/dispatch` (docs/web-api.md).
enum DispatchIDs {
    /// A sender's own random id for one message.
    static func newRequestID() -> String { UUID().uuidString.lowercased() }

    /// Whether `id` is one `POST /api/dispatch` takes as `request_id`: 8 to
    /// 64 letters, digits or `-`.
    static func isRequestID(_ id: String) -> Bool {
        (8...64).contains(id.count) && id.allSatisfy { $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "-") }
    }

    /// The message's id in an answer: `batch.id`, else `batch_id` (a replay
    /// of a message whose batch was cleared since).
    static func batchID(_ json: [String: Any]?) -> String? {
        ((json?["batch"] as? [String: Any])?["id"] as? String) ?? (json?["batch_id"] as? String)
    }
}

/// An answer id (`<card id>.<8 hex>`, docs/ios-bridge.md "Answering from a
/// notification") names one asking of a card. A link into the app, and a
/// match against the cards a computer lists, use the card id: the part
/// before the last dot.
enum AnswerID {
    static func cardID(_ id: String) -> String {
        guard let dot = id.lastIndex(of: "."), dot > id.startIndex else { return id }
        return String(id[..<dot])
    }

    /// Whether two ids name the same card (either may be an answer id).
    static func sameCard(_ a: String, _ b: String) -> Bool { a == b || cardID(a) == cardID(b) }
}
