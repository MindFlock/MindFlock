import Foundation

/// Dispatch text written while a computer can't be reached, held on this
/// iPhone until it answers (SPEC §11.1 item 4). Only Dispatch text is ever
/// held: there is no way to hold a Yes, a No or any answer to a card, because
/// this type carries nothing but words for `POST /api/dispatch`.
struct HeldText: Codable, Equatable, Identifiable {
    enum Phase: Codable, Equatable {
        /// Waiting for the computer.
        case held
        /// The send was started and its answer never came back (the app was
        /// killed, the network dropped). `before`: the message ids the
        /// computer listed just before the send, so the app can tell whether
        /// this one landed without sending it again. Only for a computer that
        /// does not take a request id.
        case sending(before: [String])
        /// Sent with this text's own `request_id` (the computer said it takes
        /// them) and the answer never came back: the next try sends the same
        /// request again, and the computer answers it without sending twice.
        case sendingWithID
        /// The app can't tell whether it landed. Only the person sends it again.
        case unsure
        /// The computer said no, in its words. Kept until the person discards it.
        case refused(String)
    }

    let id: UUID
    let computerID: String
    /// As the server keeps it: trimmed, at most `HeldDispatch.textMax` characters.
    let text: String
    let writtenAt: Date
    var phase: Phase
    /// This text's own id for `POST /api/dispatch` (`request_id`, 8 to 64
    /// letters, digits or `-`), made when it is held and never changed, so a
    /// repeat is the same request. nil only in a file from before request ids.
    var requestID: String?

    init(id: UUID, computerID: String, text: String, writtenAt: Date, phase: Phase,
         requestID: String? = HeldText.newRequestID()) {
        self.id = id
        self.computerID = computerID
        self.text = text
        self.writtenAt = writtenAt
        self.phase = phase
        self.requestID = requestID
    }

    static func newRequestID() -> String { UUID().uuidString.lowercased() }

    /// Whether `id` is one `POST /api/dispatch` takes as `request_id`.
    static func isRequestID(_ id: String) -> Bool {
        (8...64).contains(id.count) && id.allSatisfy { $0.isASCII && ($0.isLetter || $0.isNumber || $0 == "-") }
    }

    /// Written more than an hour ago: the app asks "Still send this?" first.
    func isStale(now: Date) -> Bool { now.timeIntervalSince(writtenAt) > HeldDispatch.staleAfter }
}

/// The held texts of every computer, in one protected file, written before
/// each step that matters so a kill at any point leaves a state the next
/// launch can finish without a second send.
final class HeldDispatch {
    struct Stored: Codable {
        var items: [HeldText] = []
        /// Message ids this iPhone's sends became (newest last), so a lost
        /// answer is never matched to a message another held text became.
        var claimed: [String] = []
    }

    /// The server's own limit (backend/web/core/prompt_router.py `TEXT_MAX`).
    static let textMax = 20000
    static let staleAfter: TimeInterval = 3600
    static let claimedMax = 100

    private let file: ProtectedFile<Stored>
    private(set) var stored: Stored

    init(folder: URL? = nil) {
        file = ProtectedFile(name: "held-dispatch.json", folder: folder)
        stored = file.read() ?? Stored()
    }

    var items: [HeldText] { stored.items }

    func items(for computerID: String) -> [HeldText] { stored.items.filter { $0.computerID == computerID } }

    static func normalise(_ text: String) -> String {
        String(text.trimmingCharacters(in: .whitespacesAndNewlines).prefix(textMax))
    }

    @discardableResult
    func hold(_ text: String, for computerID: String, now: Date = Date()) -> HeldText? {
        let t = Self.normalise(text)
        guard !t.isEmpty else { return nil }
        let item = HeldText(id: UUID(), computerID: computerID, text: t, writtenAt: now, phase: .held)
        stored.items.append(item)
        save()
        return item
    }

    func discard(_ id: UUID) {
        stored.items.removeAll { $0.id == id }
        save()
    }

    func set(_ id: UUID, _ phase: HeldText.Phase) {
        guard let i = stored.items.firstIndex(where: { $0.id == id }) else { return }
        stored.items[i].phase = phase
        save()
    }

    /// The text reached the computer as message `batchID`: it leaves the
    /// phone, and the id is remembered so nothing else is matched to it.
    func sent(_ id: UUID, as batchID: String?) {
        stored.items.removeAll { $0.id == id }
        if let batchID, !stored.claimed.contains(batchID) {
            stored.claimed.append(batchID)
            stored.claimed = Array(stored.claimed.suffix(Self.claimedMax))
        }
        save()
    }

    /// Signing a computer out drops what was held for it.
    func removeAll(for computerID: String) {
        stored.items.removeAll { $0.computerID == computerID }
        save()
    }

    private func save() {
        if stored.items.isEmpty && stored.claimed.isEmpty { file.delete(); return }
        try? file.write(stored)
    }
}

/// Sends held text over a proven address with the phone's sign-in, and
/// finishes a send whose answer was lost.
///
/// "Sent once, never twice" (docs/iphone.md "Held text"; docs/web-api.md,
/// `POST /api/dispatch`): before each send the app lists the computer's
/// messages (`GET /api/dispatch`).
///
/// - When the list says `request_ids: true`, the text goes with its own
///   `request_id`; after a lost answer the app simply sends the same request
///   again, and the computer answers it with what it became the first time
///   (`replayed: true`) without sending anything.
/// - Only a computer that does not say so gets the older way: the app writes
///   the ids it listed down with the text, then sends; when an answer is lost
///   the next try lists again: a new message with the same text means it
///   landed (done, nothing sent); the old ids all still there and no new match
///   means it didn't (sent now); anything else means the app can't tell, and
///   the person decides.
struct DispatchSender {
    let client: PairClient

    enum Outcome: Equatable {
        /// It reached the computer now (`batchID` when the answer named one).
        case sent(batchID: String?)
        /// An earlier send had reached it; nothing was sent this time.
        case landedEarlier(batchID: String)
        /// Not sent; still held (the computer didn't answer, or this send's
        /// answer was lost: the next try finds out which).
        case notSent
        /// The app can't tell whether it landed; the person decides.
        case unsure
        /// The computer refused it, with its words.
        case refused(String)
        /// The computer's MindFlock has no Dispatch: held until it is updated.
        case noDispatch
    }

    /// Sends one held text, or finishes one whose answer was lost. Writes
    /// each step to `store` before taking it.
    func deliver(_ item: HeldText, to origin: Origin, credential: String, store: HeldDispatch) async -> Outcome {
        switch item.phase {
        case .refused, .unsure:
            return .unsure  // only the person moves these (`sendAgain`)
        case .sendingWithID:
            // The same request again. The computer must still take request
            // ids (it said so before the first send); if it no longer says
            // so, a repeat could send twice, so the person decides.
            switch await list(origin: origin, credential: credential) {
            case .noAnswer: return .notSent
            case .batches(_, let takesIDs) where takesIDs:
                return await post(item, origin: origin, credential: credential, store: store, repeating: true)
            case .batches, .noDispatch, .refused:
                store.set(item.id, .unsure)
                return .unsure
            }
        case .sending(let before):
            let found = await landed(item, before: before, origin: origin, credential: credential, store: store)
            switch found {
            case .yes(let id):
                store.sent(item.id, as: id)
                return .landedEarlier(batchID: id)
            case .no:
                store.set(item.id, .held)
                return await send(item, origin: origin, credential: credential, store: store)
            case .cantTell:
                store.set(item.id, .unsure)
                return .unsure
            case .noAnswer:
                return .notSent
            case .noDispatch:
                store.set(item.id, .unsure)
                return .unsure
            }
        case .held:
            return await send(item, origin: origin, credential: credential, store: store)
        }
    }

    /// The person chose to send an unsure or refused text again: it goes as new.
    func sendAgain(_ item: HeldText, to origin: Origin, credential: String, store: HeldDispatch) async -> Outcome {
        store.set(item.id, .held)
        var fresh = item
        fresh.phase = .held
        return await send(fresh, origin: origin, credential: credential, store: store)
    }

    private func send(_ item: HeldText, origin: Origin, credential: String, store: HeldDispatch) async -> Outcome {
        let listed: [[String: Any]]
        let takesIDs: Bool
        switch await list(origin: origin, credential: credential) {
        case .batches(let b, let ids): listed = b; takesIDs = ids
        case .noAnswer: return .notSent
        case .noDispatch: return .noDispatch
        case .refused(let words):
            store.set(item.id, .refused(words))
            return .refused(words)
        }
        if takesIDs, let rid = item.requestID, HeldText.isRequestID(rid) {
            // Written down before the send: a kill from here on repeats the
            // same request, which the computer answers once.
            store.set(item.id, .sendingWithID)
            return await post(item, origin: origin, credential: credential, store: store, repeating: false)
        }
        let before = listed.compactMap { $0["id"] as? String }
        // Written down before the send: a kill from here on is finished by
        // `landed`, never by a blind second send.
        store.set(item.id, .sending(before: before))
        return await post(item, origin: origin, credential: credential, store: store, repeating: false,
                          withID: false)
    }

    /// One `POST /api/dispatch`. `withID`: with the text's `request_id`.
    /// `repeating`: an earlier send of the same request lost its answer
    /// (said for the reader; the computer tells a repeat by its id).
    private func post(_ item: HeldText, origin: Origin, credential: String, store: HeldDispatch,
                      repeating: Bool, withID: Bool = true) async -> Outcome {
        _ = repeating
        guard let url = origin.url(path: "/api/dispatch") else { return .notSent }
        var body: [String: Any] = ["text": item.text]
        if withID, let rid = item.requestID { body["request_id"] = rid }
        let answer: PairClient.Answer
        do {
            answer = try await client.call("POST", url, json: body, bearer: credential)
        } catch {
            return .notSent  // the phase stays: the next try finds out, or repeats
        }
        switch answer.status {
        case 200:
            let id = Self.batchID(answer.json)
            store.sent(item.id, as: id)
            if answer.json?["replayed"] as? Bool == true {
                // The computer had it from the earlier send: nothing went now.
                return .landedEarlier(batchID: id ?? "")
            }
            // On a repeat, a plain answer means the first send never landed.
            return .sent(batchID: id)
        case 400, 401, 403, 404, 413, 422:
            // A plain refusal: nothing was kept on the computer.
            let words = answer.error.map { "\($0.prefix(1).uppercased())\($0.dropFirst())." }
                ?? "The computer refused this message."
            store.set(item.id, .refused(words))
            return .refused(words)
        default:
            // A 5xx may come after the message was kept: find out next time.
            return .notSent
        }
    }

    /// The message's id in an answer: `batch.id`, else `batch_id` (a replay
    /// of a message whose batch was cleared since).
    static func batchID(_ json: [String: Any]?) -> String? {
        ((json?["batch"] as? [String: Any])?["id"] as? String) ?? (json?["batch_id"] as? String)
    }

    enum Landed: Equatable { case yes(String), no, cantTell, noAnswer, noDispatch }

    /// Whether a send whose answer was lost reached the computer.
    func landed(_ item: HeldText, before: [String], origin: Origin, credential: String,
                store: HeldDispatch) async -> Landed {
        switch await list(origin: origin, credential: credential) {
        case .noAnswer: return .noAnswer
        case .noDispatch: return .noDispatch
        case .refused: return .cantTell
        case .batches(let batches, _):
            return Self.match(item, before: before, batches: batches, claimed: store.stored.claimed)
        }
    }

    /// Pure: did a lost send land, given what the computer lists now?
    static func match(_ item: HeldText, before: [String], batches: [[String: Any]], claimed: [String]) -> Landed {
        let ids = batches.compactMap { $0["id"] as? String }
        let old = Set(before)
        let claimedSet = Set(claimed)
        if let hit = batches.first(where: { b in
            guard let id = b["id"] as? String else { return false }
            return !old.contains(id) && !claimedSet.contains(id) && (b["text"] as? String) == item.text
        }), let id = hit["id"] as? String {
            return .yes(id)
        }
        // The computer keeps its last 50 messages, dropping the oldest. If
        // any id seen before the send is gone, the list rolled over (or was
        // cleared) since, and this one may have gone with them: the app
        // can't tell. With nothing seen before, a full list says the same.
        // Otherwise every older message is still there, so this newer one
        // would be too: it didn't land.
        let rolled = !old.isSubset(of: Set(ids))
        let full = old.isEmpty && ids.count >= 50
        return (rolled || full) ? .cantTell : .no
    }

    /// `takesIDs`: the list said `request_ids: true`.
    enum Listed { case batches([[String: Any]], takesIDs: Bool), noAnswer, noDispatch, refused(String) }

    private func list(origin: Origin, credential: String) async -> Listed {
        guard let url = origin.url(path: "/api/dispatch") else { return .noAnswer }
        guard let a = try? await client.call("GET", url, bearer: credential) else { return .noAnswer }
        switch a.status {
        case 200:
            guard let b = a.json?["batches"] as? [[String: Any]] else { return .noDispatch }
            return .batches(b, takesIDs: a.json?["request_ids"] as? Bool == true)
        case 404, 405: return .noDispatch
        case 401, 403:
            return .refused(a.error.map { "\($0.prefix(1).uppercased())\($0.dropFirst())." }
                ?? "This iPhone may not send Dispatch messages to this computer.")
        default: return .noAnswer
        }
    }
}
