import Foundation

/// The demo flock: a made-up computer with made-up sessions, bundled in the
/// app, so the app can be tried (and reviewed by Apple) with no computer and
/// no network. Nothing here reaches anything: this type has no client, no
/// address and no sign-in, and every answer only changes this in-memory copy,
/// which starts fresh each time the demo opens.
@MainActor final class DemoFlock: ObservableObject {
    struct Card: Identifiable, Equatable {
        let id: String
        let session: String
        let headline: String
        /// What Yes does, in the card's own words.
        let yes: String
        /// The fold: what the agent asks, as it would read on the computer.
        let detail: String
    }

    struct Session: Identifiable, Equatable {
        var id: String { title }
        let title: String
        var group: FlockSnapshot.Group
        var line: String
        let route: String
        var transcript: [String]
    }

    static let computerName = "Demo computer"

    @Published private(set) var cards: [Card]
    @Published private(set) var sessions: [Session]
    /// The last thing done, said once ("Done in the demo: nothing was sent.").
    @Published var effect: String?

    init() {
        cards = Self.startCards
        sessions = Self.startSessions
    }

    var snapshot: FlockSnapshot {
        let asking = Set(cards.map(\.session))
        let rows = sessions.map { s in
            FlockSnapshot.Row(title: s.title, group: s.group == .working ? .working : .quiet, line: s.line,
                              asks: asking.contains(s.title))
        }
        func rank(_ r: FlockSnapshot.Row) -> Int { (r.group == .working ? 0 : 2) + (r.needsYou ? 0 : 1) }
        return FlockSnapshot(
            computerID: "demo", computerName: Self.computerName, takenAt: Date(),
            needYou: cards.count, parts: cards.isEmpty ? "" : "\(cards.count) waiting",
            first: cards.first.map { "\($0.session): \($0.headline)" } ?? "",
            rows: rows.enumerated().sorted { (rank($0.element), $0.offset) < (rank($1.element), $1.offset) }
                .map(\.element))
    }

    var working: Int { snapshot.working.count }

    func session(_ title: String) -> Session? { sessions.first { $0.title == title } }

    /// Yes on a card: the card goes, its session carries on.
    func yes(_ card: Card) {
        cards.removeAll { $0.id == card.id }
        update(card.session) { s in
            s.group = .working
            s.line = "Carrying on after your Yes"
            s.transcript.append("› You said Yes: \(card.yes)")
        }
        effect = "Done in the demo: nothing was sent."
    }

    /// No with a note (a No always carries one).
    func no(_ card: Card, note: String) {
        let words = note.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty else { return }
        cards.removeAll { $0.id == card.id }
        update(card.session) { s in
            s.group = .working
            s.line = "Trying again with your note"
            s.transcript.append("› You said No: \(words)")
        }
        effect = "Done in the demo: your note went nowhere."
    }

    /// The Dispatch bar: in the demo the words become an idea in the list.
    func dispatch(_ text: String) {
        let words = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty else { return }
        sessions.append(Session(title: "idea-\(sessions.count + 1)", group: .quiet,
                                line: String(words.prefix(80)), route: "", transcript: ["› " + words]))
        effect = "Kept in the demo. With your computer, Dispatch sends it to an agent."
    }

    func tell(_ title: String, _ text: String) {
        let words = text.trimmingCharacters(in: .whitespacesAndNewlines)
        guard !words.isEmpty else { return }
        update(title) { $0.transcript.append("› " + words) }
        effect = "Kept in the demo: no agent heard it."
    }

    private func update(_ title: String, _ change: (inout Session) -> Void) {
        guard let i = sessions.firstIndex(where: { $0.title == title }) else { return }
        change(&sessions[i])
    }

    // MARK: The bundled flock

    static let startCards: [Card] = [
        Card(id: "c1", session: "docs-refresh", headline: "Wants to run git push",
             yes: "push the docs branch",
             detail: "git push origin docs-refresh\n\nPushes 3 commits: a new Getting started page, fixed links in the API guide, and a spelling pass."),
        Card(id: "c2", session: "billing-export", headline: "Ready to check: amounts keep two decimals",
             yes: "mark it checked and move on to the next stop",
             detail: "All 2 checks passed.\nChanged export_csv.py and test_export.py."),
        Card(id: "c3", session: "flaky-tests", headline: "Which test should it fix first?",
             yes: "start with test_login_timeout",
             detail: "Three tests failed twice this week: test_login_timeout, test_upload_retry, test_cache_warm."),
    ]

    static let startSessions: [Session] = [
        Session(title: "docs-refresh", group: .needs, line: "Rewrite the Getting started page",
                route: "Docs review · stop 2 of 4: Push",
                transcript: ["Reading docs/getting-started.md", "Rewrote the install steps", "Fixed 6 broken links",
                             "Wants to run: git push origin docs-refresh"]),
        Session(title: "billing-export", group: .needs, line: "CSV export keeps two decimals",
                route: "Fix and check · stop 3 of 5: Check",
                transcript: ["Found the rounding in export_csv.py", "Added a test for 0.005", "All 2 checks passed"]),
        Session(title: "flaky-tests", group: .needs, line: "Find why three tests fail at random",
                route: "", transcript: ["Ran the suite 20 times", "Three tests failed at least twice"]),
        Session(title: "search-index", group: .working, line: "Rebuild the search index nightly",
                route: "Build · stop 1 of 3: Write",
                transcript: ["Writing the nightly job", "Added a lock so two runs never overlap"]),
        Session(title: "landing-copy", group: .working, line: "Shorter headline for the home page",
                route: "", transcript: ["Drafted five headlines", "Checking each fits on one line"]),
        Session(title: "release-notes", group: .quiet, line: "Notes for version 2.3 are ready",
                route: "", transcript: ["Collected 14 changes", "Wrote the notes", "Done"]),
    ]
}
