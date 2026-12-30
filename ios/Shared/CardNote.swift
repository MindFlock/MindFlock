import CryptoKit
import Foundation

/// The card inside an opened notification (relay/CONTRACT.md §3.3: "the card
/// as T-153 defines it: id, session, computer, headline, Look at, button
/// words, `outward`, `careful`"). Read leniently, in the shape of a decision
/// card (`GET /api/decisions`, docs/web-api.md "Decisions"): a field may be a
/// plain string or the card's object form. Holds nothing secret.
struct CardNote: Equatable {
    /// The card kind, `k-…` (the push's `k`, which the note repeats).
    let kind: String
    let id: String
    let session: String?
    let computer: String?
    let headline: String
    let lookAt: String?
    let yes: Button?
    let no: Button?
    /// Yes sends work out of the computer (a push, a PR, a merge).
    let outward: Bool
    /// Yes spends money or is otherwise only ever a deliberate press.
    let careful: Bool
    /// A choice card with three answers or more: no answer buttons.
    let isChoice: Bool
    let badge: Int?
    let thread: String?
    /// `quiet: true` in the note (§3.3): shown without a sound or vibration,
    /// in place of a notification of the same card.
    let quiet: Bool
    /// The computer's test notification (`push_sender.test_now`): a
    /// `k-followup` card with `test: true` and an empty id. Nothing to answer:
    /// no buttons, and a tap opens the app.
    let isTest: Bool

    struct Button: Equatable {
        let label: String
        let op: String
        /// For No: the note is required (it opens the reply field).
        var noteRequired = false
    }

    /// The alert kinds of §4.3 the phone answers from a notification, one
    /// category each (Yes / No). The server's answer list
    /// (`card_answer.RELAY_KINDS`) is this list.
    static let alertKinds = ["k-permission", "k-question", "k-review", "k-paused", "k-stop", "k-failed",
                             "k-plan", "k-ship", "k-followup", "k-account", "k-move"]

    /// Relay kinds the relay delivers and the phone decrypts, but that only
    /// open: their note shows its headline and "Open in MindFlock", never an
    /// answer. A finish line asks to agree what "done" means: that wants the
    /// whole page (its points), not a long-press (w156).
    static let openOnlyKinds = ["k-finish"]

    /// Whether a push's `k` is a card kind the phone opens: one of
    /// `alertKinds`, an `openOnlyKinds` kind (`k-finish`), or a kind this
    /// build doesn't know yet (`k-something-new`) in the same spelling. The kind is in the note's AAD (§3.2), so an
    /// unknown one is as authentic as a known one; it is shown with its
    /// headline and "Open in MindFlock", never with an answer.
    static func isCardKind(_ kind: String) -> Bool {
        if alertKinds.contains(kind) { return true }
        guard kind.hasPrefix("k-"), (3...40).contains(kind.count) else { return false }
        return kind.dropFirst(2).allSatisfy { ("a"..."z").contains($0) || ("0"..."9").contains($0) || $0 == "-" || $0 == "_" }
    }

    /// A kind this build knows how to answer. Any other card only opens.
    var isKnownKind: Bool { Self.alertKinds.contains(kind) }

    init?(message m: [String: Any]) {
        guard let kind = m["kind"] as? String, let card = m["card"] as? [String: Any],
              let id = card["id"] as? String
        else { return nil }
        let isTest = kind == "k-followup" && (card["test"] as? Bool) == true
        // An empty id is only the test card (a `clear` with one is a proving clear).
        guard !id.isEmpty || isTest else { return nil }
        self.isTest = isTest
        quiet = (m["quiet"] as? Bool) == true
        func text(_ v: Any?, _ key: String) -> String? {
            let s = (v as? String) ?? ((v as? [String: Any])?[key] as? String)
            return s.flatMap { $0.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? nil : $0 }
        }
        self.kind = kind
        self.id = id
        session = text(card["session"], "title")
        computer = text(card["computer"], "name")
        headline = text(card["headline"], "text") ?? ""
        lookAt = text(card["look_at"], "text")
        let yesObj = card["yes"] as? [String: Any]
        let noObj = card["no"] as? [String: Any]
        // A kind this build doesn't know is never answered from the
        // notification (the computer would refuse it: `RELAY_KINDS`).
        let answerable = !isTest && Self.alertKinds.contains(kind)
        yes = !answerable ? nil : text(card["yes"], "label").map { Button(label: $0, op: yesObj?["op"] as? String ?? "yes") }
        no = !answerable ? nil : text(card["no"], "label").map { label in
            Button(label: label, op: noObj?["op"] as? String ?? "no",
                   noteRequired: (noObj?["note_required"] as? Bool) ?? label.hasSuffix("…"))
        }
        outward = (card["outward"] as? Bool) == true || (yesObj?["outward"] as? Bool) == true
        careful = (card["careful"] as? Bool) == true || (yesObj?["careful"] as? Bool) == true
        let choice = card["choice"]
        let options = ((choice as? [String: Any])?["options"] as? [Any]) ?? (choice as? [Any])
        isChoice = (options?.count ?? 0) >= 3 || (choice is [String: Any] && options == nil)
        badge = SealedNote.int(m["badge"])
        thread = m["thread"] as? String
    }
}

/// What the notification offers for one card (research/round-5-iphone.md §3
/// item 2): Yes is a button with the card's own words; a No that goes back
/// to an agent is a reply field with the card's No words (a No always carries
/// a note); MindFlock's own questions have two plain buttons; a choice card
/// has none (tapping opens it).
struct CardActions: Equatable {
    var yes: String?
    var no: String?
    /// No opens a reply field on the notification.
    var noIsReply = false
    /// Yes asks for Face ID (the phone unlocked) before it runs: a
    /// permission, a ship, work that leaves the computer, or money.
    var yesNeedsUnlock = false
    /// A card of a kind this build doesn't know: one "Open in MindFlock"
    /// button that opens the card in the app, no answer.
    var opens = false

    static let yesID = "mf.yes"
    static let noID = "mf.no"
    static let sendWord = "Send"
    static let replyPlaceholder = "Tell the agent what to change"
    static let openID = "mf.open"
    static let openWord = "Open in MindFlock"
    /// The one category of every card that only opens.
    static let openCategory = "mf.open"

    init(yes: String? = nil, no: String? = nil, noIsReply: Bool = false, yesNeedsUnlock: Bool = false,
         opens: Bool = false) {
        self.yes = yes
        self.no = no
        self.noIsReply = noIsReply
        self.yesNeedsUnlock = yesNeedsUnlock
        self.opens = opens
    }

    /// `canType`: false for an answer-only phone, which never gets a reply
    /// field (its No goes with the computer's fixed note).
    init(card: CardNote, canType: Bool) {
        guard card.isKnownKind || card.isTest else { opens = true; return }
        guard !card.isChoice else { return }
        yes = card.yes?.label
        if let no = card.no {
            self.no = no.label
            noIsReply = no.noteRequired && canType
        }
        yesNeedsUnlock = card.yes != nil
            && (card.kind == "k-permission" || card.kind == "k-ship" || card.outward || card.careful)
    }

    /// No answer on it (an open-only card answers nothing either).
    var isEmpty: Bool { yes == nil && no == nil }

    /// The category this set of buttons is registered under: the bare kind
    /// for none (the category of §4.3, which carries no answer), else the kind
    /// and a short hash of the words and options, so every word set (Plain,
    /// Friendly, Casual) gets its own.
    func category(kind: String) -> String {
        if opens { return Self.openCategory }
        guard !isEmpty else { return kind }
        let key = [yes ?? "", no ?? "", noIsReply ? "r" : "b", yesNeedsUnlock ? "u" : "-"].joined(separator: "\u{1f}")
        let h = Data(SHA256.hash(data: Data(key.utf8))).prefix(5).hex
        return "\(kind).\(h)"
    }
}

/// The notification for one opened note, or the one that says only that an
/// agent needs you.
struct NoteContent: Equatable {
    var title: String
    var subtitle: String
    var body: String
    var category: String
    var thread: String?
    var badge: Int?
    var actions: CardActions
    /// Shown without a sound or vibration, replacing a notification of the
    /// same card (§3.3 `quiet`).
    var quiet = false
    /// `userInfo["mf"]`: what an answer needs. Never a key, a token or the
    /// sign-in: those stay in the Keychain.
    var info: [String: String]

    static let fallbackTitle = "MindFlock"
    static let fallbackBody = "An agent needs you"

    /// The note could not be opened or failed a check (§3.4): no session, no
    /// headline, no buttons.
    static let fallback = NoteContent(title: fallbackTitle, subtitle: "", body: fallbackBody, category: "",
                                      thread: nil, badge: nil, actions: CardActions(), info: [:])

    init(title: String, subtitle: String, body: String, category: String, thread: String?, badge: Int?,
         actions: CardActions, info: [String: String]) {
        self.title = title
        self.subtitle = subtitle
        self.body = body
        self.category = category
        self.thread = thread
        self.badge = badge
        self.actions = actions
        self.info = info
    }

    /// The person's Lock Screen choice is "Only “A session needs you”": no
    /// session, headline or Look at line; the buttons stay.
    mutating func hideNames() {
        title = Self.fallbackTitle
        subtitle = ""
        body = LockScreenPolicy.hiddenLine
        thread = nil
    }

    /// `pairing`: the app's id for the computer whose key opened the note;
    /// `computerName` its name here; `several`: more than one computer is
    /// paired, so the computer is named.
    init(card: CardNote, pairing: String, computerName: String, canType: Bool, several: Bool) {
        let actions = CardActions(card: card, canType: canType)
        title = card.session ?? Self.fallbackTitle
        subtitle = several ? computerName : ""
        let head = card.headline.isEmpty ? Self.fallbackBody : card.headline
        body = card.lookAt.map { head + "\nLook at: " + $0 } ?? head
        category = actions.category(kind: card.kind)
        thread = card.thread
        badge = card.badge
        self.actions = actions
        quiet = card.quiet
        if card.isTest {
            // No card id: nothing to answer, nothing to clear; a tap opens the app.
            self.info = ["pairing": pairing, "computer": computerName, "test": "1"]
            return
        }
        var info = ["pairing": pairing, "card": card.id, "kind": card.kind, "computer": computerName]
        if let yes = card.yes, actions.yes != nil { info["yes"] = yes.op; info["yesLabel"] = yes.label }
        if let no = card.no, actions.no != nil { info["no"] = no.op; info["noLabel"] = no.label }
        if let s = card.session { info["session"] = s }
        self.info = info
    }

    /// Whether a delivered notification (its `userInfo["mf"]`) shows the same
    /// card from the same computer as this one, so this quiet one takes its
    /// place.
    func replaces(_ other: [String: String]) -> Bool {
        guard quiet, let pairing = info["pairing"], let card = info["card"], !card.isEmpty,
              other["pairing"] == pairing, let theirs = other["card"], !theirs.isEmpty
        else { return false }
        return AnswerID.sameCard(theirs, card)
    }
}
