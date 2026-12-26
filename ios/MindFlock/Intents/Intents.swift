import AppIntents
import Foundation
import WidgetKit

/// Siri and Shortcuts (SPEC §11.1 item 6; research/round-5-iphone.md §3
/// item 8): **Tell my agents** (text to Dispatch, asked before it sends),
/// **What needs me?** (the count and, as far as the person allowed, the top
/// question) and **Open session** (opens its page; nothing is sent). Each
/// acts on the computer the app shows, over a proven address with that
/// computer's own sign-in.
enum IntentSupport {
    static var store: ComputerStore { ComputerStore(store: Shared.keychain) }
    static var client: PairClient { PairClient(transport: URLSessionTransport.shared) }

    static func computer() -> Computer? { ShownComputer().pick(from: store.all()) }

    static let noComputer = "Connect a computer in MindFlock first: open the app and scan the code on your computer."

    /// Sends `text` to Dispatch with its own request id; a lost answer goes
    /// once more as the same request, which the computer answers once.
    static func tell(_ text: String, to c: Computer) async -> String {
        guard c.canType else { return "This iPhone may only answer on \(c.name), so it can't send to Dispatch." }
        guard let secrets = store.secrets(for: c.id) else {
            return "This iPhone couldn't read its sign-in for \(c.name). Unlock it, then try again."
        }
        guard let origin = await client.provenOrigin(c) else { return "Couldn't reach \(c.name). Nothing was sent." }
        let post = DispatchPost(client: client)
        let id = DispatchIDs.newRequestID()
        var out = await post.send(text, requestID: id, origin: origin, credential: secrets.credential)
        if case .lost(true) = out {
            out = await post.send(text, requestID: id, origin: origin, credential: secrets.credential)
        }
        switch out {
        case .sent: return "Sent to Dispatch on \(c.name)."
        case .landedEarlier: return "Sent to Dispatch on \(c.name)."
        case .lost: return "No word back from \(c.name), so I can't tell whether it arrived. Look at Dispatch on \(c.name)."
        case .notSent: return "Couldn't reach \(c.name). Nothing was sent."
        case .refused(let words): return "\(c.name) didn't take it: \(words)"
        case .noDispatch: return "\(c.name) runs a MindFlock without Dispatch. Update it. Nothing was sent."
        }
    }

    /// A fresh summary from the computer, kept for the widgets too; else the
    /// last one kept, said with its time.
    static func whatNeedsMe(_ c: Computer) async -> String {
        let policy = LockScreenStore().policy
        if let secrets = store.secrets(for: c.id), let origin = await client.provenOrigin(c),
           let url = origin.url(path: "/api/mobile/summary"),
           let a = try? await client.call("GET", url, bearer: secrets.credential), a.status == 200,
           let s = FlockSummary.parse(a.json, computerID: c.id, fallbackName: c.name) {
            if SummaryStore().keep(s) { WidgetCenter.shared.reloadAllTimelines() }
            return say(s, policy: policy, now: Date(), fresh: true)
        }
        if let s = SummaryStore().current, s.computerID == c.id {
            return "Couldn't reach \(c.name). " + say(s, policy: policy, now: Date(), fresh: false)
        }
        return "Couldn't reach \(c.name), and this iPhone has nothing from it yet."
    }

    /// The sentence Siri says. A count not known is said so, never as zero;
    /// an old count says its time.
    static func say(_ s: FlockSummary, policy: LockScreenPolicy, now: Date, fresh: Bool) -> String {
        let when = fresh ? "" : GlanceWords.asOf(s.at, now: now) + ", "
        guard let n = s.count else { return "\(when)\(s.computerName) didn't say how many need you." }
        if n == 0 { return fresh ? "Nothing needs you on \(s.computerName)." : "\(when)nothing needed you on \(s.computerName)." }
        let verb = fresh ? (n == 1 ? "needs" : "need") : "needed"
        var line = "\(when)\(n) \(verb) you on \(s.computerName)."
        if fresh, policy.showsNames, let top = s.top, !top.headline.isEmpty { line += " On top: \(top.headline)" }
        return line
    }
}

struct TellMyAgentsIntent: AppIntent {
    static let title: LocalizedStringResource = "Tell my agents"
    static let description = IntentDescription("Sends what you say to Dispatch on the computer MindFlock shows. It asks before it sends.")

    @Parameter(title: "What to tell them", requestValueDialog: "What should I tell your agents?")
    var text: String

    static var parameterSummary: some ParameterSummary { Summary("Tell my agents \(\.$text)") }

    func perform() async throws -> some IntentResult & ProvidesDialog {
        let words = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard let c = IntentSupport.computer() else { return .result(dialog: "\(IntentSupport.noComputer)") }
        guard !words.isEmpty else { return .result(dialog: "There was nothing to send.") }
        let ask: IntentDialog = "Send “\(words)” to Dispatch on \(c.name)?"
        if #available(iOS 18.0, *) {
            try await requestConfirmation(actionName: .send, dialog: ask)
        } else {
            // iOS 17 has no non-deprecated intent-level confirmation with a
            // dialog; the parameter's own confirmation asks the same question.
            guard try await $text.requestConfirmation(for: text, dialog: ask) else {
                return .result(dialog: "Not sent.")
            }
        }
        let line = await IntentSupport.tell(String(words.prefix(AppLink.textMax)), to: c)
        return .result(dialog: "\(line)")
    }
}

struct WhatNeedsMeIntent: AppIntent {
    static let title: LocalizedStringResource = "What needs me?"
    static let description = IntentDescription("Says how many need you on the computer MindFlock shows, and the question on top when your Lock Screen setting allows it.")

    func perform() async throws -> some IntentResult & ProvidesDialog {
        guard let c = IntentSupport.computer() else { return .result(dialog: "\(IntentSupport.noComputer)") }
        return .result(dialog: "\(await IntentSupport.whatNeedsMe(c))")
    }
}

struct OpenSessionIntent: AppIntent {
    static let title: LocalizedStringResource = "Open session"
    static let description = IntentDescription("Opens a session's page in MindFlock. Nothing is sent.")
    static let openAppWhenRun = true

    @Parameter(title: "Session", requestValueDialog: "Which session?")
    var name: String

    @MainActor
    func perform() async throws -> some IntentResult {
        var c = URLComponents()
        c.scheme = "mindflock"
        c.host = "session"
        c.path = "/" + name.trimmingCharacters(in: .whitespacesAndNewlines)
        if let url = c.url { LinkInbox.post(url) }
        return .result()
    }
}

struct MindFlockShortcuts: AppShortcutsProvider {
    static var appShortcuts: [AppShortcut] {
        AppShortcut(intent: TellMyAgentsIntent(), phrases: ["Tell my agents with \(.applicationName)",
                                                            "Tell \(.applicationName) something"],
                    shortTitle: "Tell my agents", systemImageName: "text.bubble")
        AppShortcut(intent: WhatNeedsMeIntent(), phrases: ["What needs me in \(.applicationName)",
                                                           "What needs me in \(.applicationName)?"],
                    shortTitle: "What needs me?", systemImageName: "exclamationmark.bubble")
        AppShortcut(intent: OpenSessionIntent(), phrases: ["Open a session in \(.applicationName)"],
                    shortTitle: "Open session", systemImageName: "rectangle.portrait.and.arrow.right")
    }
}
