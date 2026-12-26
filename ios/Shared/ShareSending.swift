import Combine
import Foundation

/// Sends one shared text to a computer's Dispatch: the computer the app
/// shows, its sign-in from the shared Keychain group, only to an address
/// whose signed hello proves the computer (as every call of the app).
struct ShareSender {
    var store = ComputerStore(store: Shared.keychain)
    var client = PairClient(transport: URLSessionTransport.shared)
    var shown = ShownComputer()

    /// The server's own limit (backend/web/core/prompt_router.py `TEXT_MAX`).
    static let textMax = 20000

    func computers() -> [Computer] { store.all() }

    func defaultComputer(_ all: [Computer]) -> Computer? { shown.pick(from: all) }

    enum Result: Equatable {
        case sent(String)
        /// Not sent, or sent with a request id the computer answers once:
        /// sending again (the same request) is safe.
        case notSent(String)
        /// It may have arrived and a repeat could send it twice: no Send again.
        case unknown(String)

        var words: String {
            switch self {
            case .sent(let w), .notSent(let w), .unknown(let w): return w
            }
        }
    }

    func send(_ text: String, to c: Computer, requestID: String) async -> Result {
        guard c.canType else {
            return .notSent("This iPhone may only answer on \(c.name), so it can't send to Dispatch.")
        }
        guard let secrets = store.secrets(for: c.id) else {
            return .notSent("This iPhone couldn't read its sign-in for \(c.name). Unlock it, then try again.")
        }
        guard let origin = await client.provenOrigin(c) else {
            return .notSent("Couldn't reach \(c.name). Nothing was sent.")
        }
        switch await DispatchPost(client: client).send(text, requestID: requestID, origin: origin,
                                                       credential: secrets.credential) {
        case .sent: return .sent("Sent to Dispatch on \(c.name).")
        case .landedEarlier: return .sent("It had already reached \(c.name). It was not sent again.")
        case .lost(let canRepeat):
            return canRepeat
                ? .notSent("No word back from \(c.name). Sending again is safe: it goes once.")
                : .unknown("No word back from \(c.name), so this iPhone can't tell whether it arrived. Look at Dispatch on \(c.name).")
        case .notSent: return .notSent("Couldn't reach \(c.name). Nothing was sent.")
        case .refused(let words): return .notSent("\(c.name) didn't take it: \(words)")
        case .noDispatch:
            return .notSent("\(c.name) runs a MindFlock without Dispatch. Update it. Nothing was sent.")
        }
    }
}

@MainActor final class ShareModel: ObservableObject {
    @Published var shared = SharedText(text: "", skipped: 0)
    @Published var line = ""
    @Published var computers: [Computer] = []
    @Published var target: String?
    @Published var sending = false
    @Published var result: ShareSender.Result?
    var close: () -> Void = {}
    let sender: ShareSender
    /// One id for this text: Send again repeats the same request.
    private(set) var requestID = DispatchIDs.newRequestID()

    init(sender: ShareSender) { self.sender = sender }

    func load(_ s: SharedText) async {
        shared = s
        computers = sender.computers()
        target = sender.defaultComputer(computers)?.id
    }

    var targetComputer: Computer? { computers.first { $0.id == target } }

    /// What goes: the shared text, then the person's own line.
    var text: String {
        let own = line.trimmingCharacters(in: .whitespacesAndNewlines)
        let joined = own.isEmpty ? shared.text : (shared.text.isEmpty ? own : shared.text + "\n" + own)
        return String(joined.prefix(ShareSender.textMax))
    }

    var canSend: Bool {
        guard !sending, targetComputer != nil, !text.isEmpty else { return false }
        switch result {
        case .none, .notSent: return true
        case .sent, .unknown: return false
        }
    }

    func choose(_ id: String) {
        guard id != target else { return }
        target = id
        // Another computer: another request.
        requestID = DispatchIDs.newRequestID()
        result = nil
    }

    func send() async {
        guard canSend, let c = targetComputer else { return }
        sending = true
        defer { sending = false }
        result = await sender.send(text, to: c, requestID: requestID)
    }
}

/// What was shared, as one text (the share sheet reads it from the items).
struct SharedText: Equatable {
    let text: String
    /// Items that are not text or a link (a picture, a file): left out, and said.
    let skipped: Int

    /// Each part once; a part another one already holds is said once.
    static func join(_ raw: [String], skipped: Int = 0) -> SharedText {
        var parts: [String] = []
        for p in raw.map({ $0.trimmingCharacters(in: .whitespacesAndNewlines) }) where !p.isEmpty && !parts.contains(p) {
            parts.append(p)
        }
        parts = parts.enumerated().filter { i, p in
            !parts.enumerated().contains { k, q in k != i && q.contains(p) && q != p }
        }.map(\.element)
        return SharedText(text: String(parts.joined(separator: "\n").prefix(ShareSender.textMax)), skipped: skipped)
    }
}
