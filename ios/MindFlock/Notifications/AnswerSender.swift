import Foundation

/// One answer pressed on a notification.
struct NotificationAnswer: Equatable {
    /// The app's id for the computer (`userInfo["mf"]["pairing"]`).
    let pairing: String
    /// The answer id from the note (`<card id>.<8 hex>`), sent back as it
    /// came: it names this one asking of the card, so an old Yes can never
    /// answer a newer question.
    let card: String
    /// The card kind from the note (`k-…`).
    let kind: String
    /// `yes` or `no`: which of the card's two answers was pressed.
    let answer: String
    /// The words on the button, for the outcome line.
    let label: String
    /// The reply typed on the notification (No that carries a note); nil
    /// for a plain button.
    var note: String?
    /// The computer's name as the notification shows it (used when the
    /// pairing can no longer be read).
    var computerName: String

    /// From a notification's `userInfo["mf"]` and the button pressed. nil
    /// unless the note offered that button.
    init?(info: [String: String], yes: Bool, reply: String?) {
        guard let pairing = info["pairing"], let card = info["card"], !card.isEmpty,
              let kind = info["kind"], !kind.isEmpty,
              let op = yes ? info["yes"] : info["no"] else { return nil }
        self.pairing = pairing
        self.card = card
        self.kind = kind
        answer = yes ? "yes" : "no"
        label = (yes ? info["yesLabel"] : info["noLabel"]) ?? op
        note = yes ? nil : reply
        computerName = info["computer"] ?? "your computer"
    }

    init(pairing: String, card: String, kind: String, yes: Bool, label: String, note: String? = nil,
         computerName: String) {
        self.pairing = pairing
        self.card = card
        self.kind = kind
        answer = yes ? "yes" : "no"
        self.label = label
        self.note = note
        self.computerName = computerName
    }

    /// The card's own id, for a link into the app: the answer id up to its
    /// last dot (docs/ios-bridge.md "Answering from a notification").
    var cardID: String { Self.cardID(fromAnswerID: card) }

    static func cardID(fromAnswerID id: String) -> String {
        guard let dot = id.lastIndex(of: "."), dot > id.startIndex else { return id }
        return String(id[..<dot])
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
    static func noteRequired(_ name: String) -> String {
        "\(name) needs a note with this answer. Answer it in MindFlock. Your answer was not sent."
    }
    static func notPlain(_ name: String) -> String {
        "This question on \(name) needs more than a button. Open it in MindFlock. Your answer was not sent."
    }
    static func answerOnly(_ name: String) -> String {
        "This iPhone may only answer on \(name), so it can't send a note. Your answer was not sent."
    }
    static func notAPhone(_ name: String) -> String {
        "\(name) didn't take this answer as one from this iPhone. Scan its code again. Your answer was not sent."
    }
    static func changedKind(_ name: String) -> String {
        "The question changed on \(name). Open MindFlock to see it. Your answer was not sent."
    }
    static func olderComputer(_ name: String) -> String {
        "\(name) can't take answers from a notification yet: update MindFlock on it. Your answer was not sent."
    }
    static func refused(_ name: String, _ why: String?) -> String {
        let reason = why.map { ": \($0.hasSuffix(".") ? String($0.dropLast()) : $0)" } ?? ""
        return "\(name) didn't take this answer\(reason). Your answer was not sent."
    }
}

/// Sends an answer from a notification straight to the computer that sent the
/// card, never through the relay (relay/CONTRACT.md §5):
/// `POST /api/mobile/cards/answer {"id", "kind", "answer": "yes" | "no",
/// "note"?}` with the phone's own sign-in as `Bearer`. `id` is the answer id
/// from the note, unchanged, so the computer refuses (404 `gone`) an answer
/// to a question that has since changed: an old Yes never approves a newer
/// question. There is no other route and no fallback to one. The sign-in goes
/// only to an https address the computer's identity has just signed in a
/// hello.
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
        guard let url = origin.url(path: Self.path) else { return .notSent(AnswerOutcome.couldNotReach(c.name)) }
        let answer: PairClient.Answer
        do {
            answer = try await client.call("POST", url, json: Self.body(a), bearer: secrets.credential,
                                           timeout: answerTimeout, sayNoReply: true)
        } catch PairClient.Failure.noReply {
            return .unknown(AnswerOutcome.noWordBack(c.name))
        } catch {
            return .notSent(AnswerOutcome.couldNotReach(c.name))
        }
        return Self.outcome(answer, a, name: c.name)
    }

    /// The one route an answer from a notification goes to.
    static let path = "/api/mobile/cards/answer"

    static func body(_ a: NotificationAnswer) -> [String: Any] {
        var body: [String: Any] = ["id": a.card, "kind": a.kind, "answer": a.answer]
        if let note = a.note { body["note"] = note }
        return body
    }

    /// What one answer from the computer means (docs/ios-bridge.md
    /// "Answering from a notification").
    static func outcome(_ answer: PairClient.Answer, _ a: NotificationAnswer, name: String) -> AnswerOutcome {
        let code = (answer.json?["code"] as? String) ?? answer.error
        if answer.status == 200, answer.json?["ok"] as? Bool == true {
            let detail = (answer.json?["outcome"] as? String)?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            return .sent(detail.isEmpty ? AnswerOutcome.sentLine(name, a) : detail)
        }
        if answer.signedOut { return .notSent(AnswerOutcome.signedOut(name)) }
        switch (answer.status, code) {
        case (400, "note_required"): return .notSent(AnswerOutcome.noteRequired(name))
        case (400, "not_plain"): return .notSent(AnswerOutcome.notPlain(name))
        case (403, "answer_only"): return .notSent(AnswerOutcome.answerOnly(name))
        case (403, "not_a_phone"): return .notSent(AnswerOutcome.notAPhone(name))
        case (404, "gone"): return .notSent(AnswerOutcome.gone(name))
        case (409, "kind"): return .notSent(AnswerOutcome.changedKind(name))
        case (404, nil), (405, _):
            // No such route: a computer older than this one. Never another route.
            return .notSent(AnswerOutcome.olderComputer(name))
        default: break
        }
        if (200..<300).contains(answer.status) {
            // A 2xx that does not say ok: it may or may not have been done.
            return .unknown(AnswerOutcome.noWordBack(name))
        }
        if (500..<600).contains(answer.status) {
            // A fault on the computer after it read the answer may have done it.
            return .unknown(AnswerOutcome.noWordBack(name))
        }
        return .notSent(AnswerOutcome.refused(name, answer.error))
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
