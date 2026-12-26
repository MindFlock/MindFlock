import Foundation

/// One answer pressed on a notification.
struct NotificationAnswer: Equatable {
    /// The app's id for the computer (`userInfo["mf"]["pairing"]`).
    let pairing: String
    let card: String
    /// The card's op for the button (`yes`, `no`, or the card's own).
    let op: String
    /// The words on the button, for the outcome line.
    let label: String
    /// The reply typed on the notification (No that carries a note); nil
    /// for a plain button.
    var note: String?
    /// The computer's name as the notification shows it (used when the
    /// pairing can no longer be read).
    var computerName: String

    /// From a notification's `userInfo["mf"]` and the button pressed.
    init?(info: [String: String], yes: Bool, reply: String?) {
        guard let pairing = info["pairing"], let card = info["card"],
              let op = yes ? info["yes"] : info["no"] else { return nil }
        self.pairing = pairing
        self.card = card
        self.op = op
        label = (yes ? info["yesLabel"] : info["noLabel"]) ?? op
        note = yes ? nil : reply
        computerName = info["computer"] ?? "your computer"
    }

    init(pairing: String, card: String, op: String, label: String, note: String? = nil, computerName: String) {
        self.pairing = pairing
        self.card = card
        self.op = op
        self.label = label
        self.note = note
        self.computerName = computerName
    }
}

/// What came of an answer, in the words the notification shows. An answer is
/// shown as sent only when the computer said it took it.
enum AnswerOutcome: Equatable {
    /// The computer took it; the line says what happened.
    case sent(String)
    /// Certainly not sent (the computer was not reached, or refused it).
    case notSent(String)
    /// It may have arrived: no answer came back.
    case unknown(String)
    /// This card was already answered from this iPhone: nothing was sent now.
    case already(String)

    var line: String {
        switch self {
        case .sent(let s), .notSent(let s), .unknown(let s), .already(let s): return s
        }
    }

    var wasSent: Bool { if case .sent = self { return true }; return false }

    static func couldNotReach(_ name: String) -> String { "Couldn't reach \(name). Your answer was not sent." }
    static func noWordBack(_ name: String) -> String {
        "No word back from \(name), so this iPhone can't tell whether your answer arrived. Open MindFlock to check."
    }
    static func sentLine(_ name: String, _ a: NotificationAnswer) -> String {
        a.note == nil ? "Sent to \(name): \(a.label)" : "Sent to \(name): \(a.label) with your note"
    }
    static let emptyNote = "Your note was empty, so nothing was sent."
    static func gone(_ name: String) -> String {
        "\(name) has no such question any more: it was answered somewhere else, or it changed. Your answer was not sent."
    }
    static func signedOut(_ name: String) -> String { "This iPhone was signed out of \(name). Your answer was not sent." }
    static func noSignIn(_ name: String) -> String {
        "This iPhone couldn't read its sign-in for \(name). Unlock it once, then answer in MindFlock. Your answer was not sent."
    }
    static func refused(_ name: String, _ why: String?) -> String {
        let reason = why.map { ": \($0.hasSuffix(".") ? String($0.dropLast()) : $0)" } ?? ""
        return "\(name) didn't take this answer\(reason). Your answer was not sent."
    }
}

/// Sends an answer from a notification straight to the computer that sent the
/// card (`POST /api/decisions/{id}/{op}` with `{note?}` and the phone's own
/// sign-in as `Bearer`; notes/iphone-spikes.md spike 2), never through the
/// relay (relay/CONTRACT.md §5). The sign-in goes only to an https address
/// the computer's identity has just signed in a hello.
///
/// **Once:** each card's answer is written down in the app group before it
/// goes, so a second press, or iOS handing the same action over again, sends
/// nothing; only a send that certainly did not arrive is crossed out again.
final class AnswerSender {
    let store: ComputerStore
    let client: PairClient
    let ledger: LockedFile<[String: Entry]>
    var clock: () -> Date
    var allowLoopback = Computer.loopbackAllowed
    /// How long the hello and the answer each get. Together well under the
    /// time iOS gives an action (spike 2: plan for under 30 s).
    var helloTimeout: TimeInterval = 5
    var answerTimeout: TimeInterval = 15

    struct Entry: Codable, Equatable {
        enum State: String, Codable { case sending, sent, unknown }
        var state: State
        var line: String
        var at: Date
    }

    init(store: ComputerStore, client: PairClient, folder: URL? = nil, clock: @escaping () -> Date = Date.init) {
        self.store = store
        self.client = client
        self.ledger = LockedFile(name: "answers.json", folder: folder)
        self.clock = clock
    }

    static func ledgerKey(_ a: NotificationAnswer) -> String { a.pairing + "|" + a.card }

    func answer(_ a: NotificationAnswer) async -> AnswerOutcome {
        if a.note != nil, (a.note ?? "").trimmingCharacters(in: .whitespacesAndNewlines).isEmpty {
            return .notSent(AnswerOutcome.emptyNote)
        }
        let key = Self.ledgerKey(a)
        let now = clock()
        // Check and claim under one lock: only one press of this card goes.
        let earlier = ledger.update { (m: inout [String: Entry]?) -> Entry? in
            var map = (m ?? [:]).filter { now.timeIntervalSince($0.value.at) < 86_400 }
            defer { m = map }
            if let e = map[key] { return e }
            map[key] = Entry(state: .sending, line: AnswerOutcome.noWordBack(a.computerName), at: now)
            return nil
        }
        if let earlier {
            return .already(earlier.state == .sent ? earlier.line : AnswerOutcome.noWordBack(a.computerName))
        }
        let outcome = await send(a)
        ledger.update { (m: inout [String: Entry]?) in
            var map = m ?? [:]
            switch outcome {
            case .sent(let line): map[key] = Entry(state: .sent, line: line, at: now)
            case .unknown(let line): map[key] = Entry(state: .unknown, line: line, at: now)
            case .notSent, .already: map[key] = nil
            }
            m = map
        }
        return outcome
    }

    private func send(_ a: NotificationAnswer) async -> AnswerOutcome {
        guard let c = store.all().first(where: { $0.id == a.pairing }) else {
            return .notSent(AnswerOutcome.couldNotReach(a.computerName))
        }
        guard let secrets = store.secrets(for: c.id) else { return .notSent(AnswerOutcome.noSignIn(c.name)) }
        guard let origin = await provenOrigin(c) else { return .notSent(AnswerOutcome.couldNotReach(c.name)) }
        let id = a.card.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed.subtracting(["/"])) ?? ""
        let op = a.op.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed.subtracting(["/"])) ?? ""
        guard let url = origin.url(path: "/api/decisions/\(id)/\(op)") else {
            return .notSent(AnswerOutcome.couldNotReach(c.name))
        }
        var body: [String: Any] = [:]
        if let note = a.note { body["note"] = note }
        let answer: PairClient.Answer
        do {
            answer = try await client.call("POST", url, json: body, bearer: secrets.credential,
                                           timeout: answerTimeout, sayNoReply: true)
        } catch PairClient.Failure.noReply {
            return .unknown(AnswerOutcome.noWordBack(c.name))
        } catch {
            return .notSent(AnswerOutcome.couldNotReach(c.name))
        }
        if (200..<300).contains(answer.status), answer.json?["ok"] as? Bool == true {
            let detail = (answer.json?["outcome"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            return .sent(detail.isEmpty ? AnswerOutcome.sentLine(c.name, a) : detail)
        }
        if answer.signedOut { return .notSent(AnswerOutcome.signedOut(c.name)) }
        if answer.status == 404, answer.json?["code"] as? String == "gone" {
            return .notSent(AnswerOutcome.gone(c.name))
        }
        if (200..<300).contains(answer.status) {
            // A 2xx that does not say ok: it may or may not have been done.
            return .unknown(AnswerOutcome.noWordBack(c.name))
        }
        return .notSent(AnswerOutcome.refused(c.name, answer.error))
    }

    /// The first usable address whose computer signs a hello listing it
    /// (notes/iphone-spikes.md, "For the app"), or nil.
    func provenOrigin(_ c: Computer) async -> Origin? {
        let candidates = Computer.usable(https: c.httpsOrigins, paired: c.pairedOrigin, allowLoopback: allowLoopback)
        guard let keyText = c.identityKey, let key = Data(base64Encoded: keyText) else { return candidates.first }
        for origin in candidates {
            let nonce = HelloCheck.newNonce()
            guard let h = try? await client.hello(origin: origin, nonce: nonce, timeout: helloTimeout), h.status == 200,
                  let signed = HelloCheck.verify(h.json, expectedHost: origin.hostHeader, nonce: nonce, identityKey: key),
                  signed.contains(origin) || (origin.isLoopback && allowLoopback)
            else { continue }
            return origin
        }
        return nil
    }
}
