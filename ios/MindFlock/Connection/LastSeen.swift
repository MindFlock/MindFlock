import Foundation

/// The home as it last was: what the Can't reach screen shows read-only
/// ("Look at how things were at 2:14 pm"), and what the demo flock is drawn
/// from. Holds only what research/round-5-iphone.md §5.6 allows: session
/// names, states, counts and headlines. Never terminal output, a reply, a
/// prompt, a diff or code.
struct FlockSnapshot: Codable, Equatable {
    enum Group: String, Codable { case needs, working, quiet }

    struct Row: Codable, Equatable, Identifiable {
        var id: String { title }
        let title: String
        /// Working or quiet, from what the agent is doing.
        let group: Group
        /// The task line under the title (the session's headline), or "".
        let line: String
        /// A card of this session waits on the person (its icon says so; the
        /// row stays in its Working or Quiet list, as on the page).
        var asks: Bool? = nil

        var needsYou: Bool { asks == true || group == .needs }
    }

    let computerID: String
    let computerName: String
    let takenAt: Date
    /// The server's one Needs you count (`GET /api/decisions` `count`).
    let needYou: Int?
    /// Its groups in the server's words ("5 waiting · 3 stopped").
    let parts: String
    /// The first card's headline ("docs-refresh: wants to run git push").
    let first: String
    let rows: [Row]

    var needs: [Row] { rows.filter(\.needsYou) }
    // As the phone home (mobile-flock.js group): a session that needs you is
    // in the Needs you block only, never under Working or Quiet.
    var working: [Row] { rows.filter { $0.group == .working && !$0.needsYou } }
    var quiet: [Row] { rows.filter { $0.group != .working && !$0.needsYou } }

    /// Longest a headline is kept.
    static let lineMax = 160
    /// Most rows kept.
    static let rowsMax = 60

    /// Builds a snapshot from the computer's own answers: `GET /api/instances`
    /// (a list) and `GET /api/decisions` (`{count, parts, cards}`). Rows of
    /// other devices (`<device>::<title>`) are left out: they are that
    /// device's, and the phone shows its own computer.
    static func from(instances: Any?, decisions: [String: Any]?, computerID: String,
                     computerName: String, at now: Date) -> FlockSnapshot? {
        guard let list = instances as? [[String: Any]] else { return nil }
        let cards = (decisions?["cards"] as? [[String: Any]]) ?? []
        let asking = Set(cards.compactMap(cardSession))
        var rows: [Row] = []
        for inst in list {
            guard let title = inst["title"] as? String, !title.isEmpty, !title.contains("::"),
                  (inst["locked"] as? Bool) != true
            else { continue }
            let activity = (inst["activity"] as? String) ?? ""
            let group: Group = (activity == "working" || activity == "sending") ? .working : .quiet
            let line = ((inst["task_headline"] as? String) ?? (inst["task"] as? String) ?? "")
            rows.append(Row(title: String(title.prefix(120)), group: group, line: clip(line),
                            asks: asking.contains(title)))
            if rows.count >= rowsMax { break }
        }
        // Working first, then quiet; in each, the ones that need you first.
        func rank(_ r: Row) -> Int { (r.group == .working ? 0 : 2) + (r.needsYou ? 0 : 1) }
        rows = rows.enumerated().sorted { (rank($0.element), $0.offset) < (rank($1.element), $1.offset) }
            .map(\.element)
        let count = decisions.flatMap { PushPairing.jsonInt($0["count"]) }
        let first = cards.first.map { c -> String in
            let s = cardSession(c) ?? ""
            let h = (c["headline"] as? String) ?? ""
            return clip(s.isEmpty ? h : (h.isEmpty ? s : "\(s): \(h)"))
        } ?? ""
        return FlockSnapshot(computerID: computerID, computerName: computerName, takenAt: now,
                             needYou: count, parts: clip((decisions?["parts"] as? String) ?? ""),
                             first: first, rows: rows)
    }

    /// A card's session title: `session` is `{title, …}` (GET /api/decisions);
    /// a plain string is read too.
    static func cardSession(_ card: [String: Any]) -> String? {
        if let s = card["session"] as? [String: Any] { return s["title"] as? String }
        return (card["session"] as? String) ?? (card["subject"] as? String)
    }

    static func clip(_ s: String) -> String {
        let one = s.replacingOccurrences(of: "\n", with: " ").trimmingCharacters(in: .whitespaces)
        return one.count > lineMax ? String(one.prefix(lineMax - 1)) + "…" : one
    }
}

/// One snapshot per computer, in a protected file.
final class SnapshotStore {
    private let file: ProtectedFile<[String: FlockSnapshot]>

    init(folder: URL? = nil) { file = ProtectedFile(name: "last-seen.json", folder: folder) }

    func snapshot(for computerID: String) -> FlockSnapshot? { file.read()?[computerID] }

    func save(_ s: FlockSnapshot) {
        var all = file.read() ?? [:]
        all[s.computerID] = s
        try? file.write(all)
    }

    /// Signing a computer out deletes what this iPhone saw of it.
    func remove(computerID: String) {
        guard var all = file.read() else { return }
        all[computerID] = nil
        if all.isEmpty { file.delete() } else { try? file.write(all) }
    }
}

/// When each computer last answered (not secret: a time per computer id).
final class LastReached {
    private let defaults: UserDefaults
    private let key: String

    init(defaults: UserDefaults = .standard, key: String = "MindFlock.lastReached") {
        self.defaults = defaults
        self.key = key
    }

    func at(_ computerID: String) -> Date? {
        (defaults.dictionary(forKey: key)?[computerID] as? Double).map(Date.init(timeIntervalSince1970:))
    }

    func mark(_ computerID: String, at date: Date = Date()) {
        var all = defaults.dictionary(forKey: key) ?? [:]
        all[computerID] = date.timeIntervalSince1970
        defaults.set(all, forKey: key)
    }

    func remove(_ computerID: String) {
        var all = defaults.dictionary(forKey: key) ?? [:]
        all[computerID] = nil
        defaults.set(all, forKey: key)
    }

    /// "2:14 pm" today, "yesterday 2:14 pm", or "Dec 3, 2:14 pm".
    static func words(_ date: Date, now: Date = Date(), calendar: Calendar = .current,
                      locale: Locale = Locale(identifier: "en_US")) -> String {
        let time = DateFormatter()
        time.locale = locale
        time.calendar = calendar
        time.timeZone = calendar.timeZone
        time.dateFormat = "h:mm a"
        time.amSymbol = "am"
        time.pmSymbol = "pm"
        let t = time.string(from: date)
        if calendar.isDate(date, inSameDayAs: now) { return t }
        if let y = calendar.date(byAdding: .day, value: -1, to: now), calendar.isDate(date, inSameDayAs: y) {
            return "yesterday \(t)"
        }
        let day = DateFormatter()
        day.locale = locale
        day.calendar = calendar
        day.timeZone = calendar.timeZone
        day.dateFormat = "MMM d"
        return "\(day.string(from: date)), \(t)"
    }
}
