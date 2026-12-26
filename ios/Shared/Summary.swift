import Foundation

/// What the widgets and Siri show: the computer's one small summary
/// (`GET /api/mobile/summary`, docs/ios-bridge.md "Widgets, the Live
/// Activity, sharing and Siri"), kept in the app group so the widgets'
/// process reads what the app or the notification service last heard.
///
/// A part the computer left empty is **not known**, never zero: it is nil
/// here and drawn as "–". Every summary keeps the time its numbers are from,
/// so nothing shows an old number as now.
struct FlockSummary: Codable, Equatable {
    struct Top: Codable, Equatable {
        /// The answer id (`<card id>.<8 hex>`); a link uses the part before the dot.
        let id: String
        let kind: String
        let headline: String

        var cardID: String { AnswerID.cardID(id) }
    }

    struct Other: Codable, Equatable {
        let name: String
        /// `on`, `off` or `no_access`; nil when the computer left it empty.
        let state: String?
    }

    /// The app's id for the computer this summary is from.
    var computerID: String
    var computerName: String
    /// When the computer says these numbers are from.
    var at: Date
    /// How many need you; nil: not known.
    var count: Int?
    /// The three loop numbers (incoming › on routes › need you); nil: not known.
    var incoming: Int?
    var onRoutes: Int?
    var needYou: Int?
    /// The card on top of Needs you; nil when none, or not known.
    var top: Top?
    /// The usage line ("Claude 42%"); nil: not known.
    var usage: String?
    var computers: [Other] = []

    /// The summary's version this build reads.
    static let version = 1

    /// Reads one answer of `GET /api/mobile/summary`. `computerID`: whose
    /// answer it is. nil when it is not a version 1 summary.
    static func parse(_ json: [String: Any]?, computerID: String, fallbackName: String,
                      now: Date = Date()) -> FlockSummary? {
        guard let json, SealedNote.int(json["v"]) == version else { return nil }
        let counts = json["counts"] as? [String: Any] ?? [:]
        func n(_ v: Any?) -> Int? { SealedNote.int(v).flatMap { $0 >= 0 ? $0 : nil } }
        func first(_ keys: [String]) -> Int? { keys.lazy.compactMap { n(counts[$0]) }.first }
        let name = ((json["computer"] as? [String: Any])?["name"] as? String).flatMap { $0.isEmpty ? nil : $0 }
        var top: Top?
        if let t = json["top"] as? [String: Any], let id = t["id"] as? String, !id.isEmpty {
            top = Top(id: id, kind: t["kind"] as? String ?? "",
                      headline: (t["headline"] as? String ?? "").trimmingCharacters(in: .whitespacesAndNewlines))
        }
        let usage: String? = {
            let raw = (json["usage"] as? String) ?? ((json["usage"] as? [String: Any])?["text"] as? String)
            let t = raw?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            return t.isEmpty ? nil : t
        }()
        let others = (json["computers"] as? [[String: Any]] ?? []).compactMap { c -> Other? in
            guard let name = c["name"] as? String, !name.isEmpty else { return nil }
            let state = (c["state"] as? String).flatMap { ["on", "off", "no_access"].contains($0) ? $0 : nil }
            return Other(name: name, state: state)
        }
        return FlockSummary(
            computerID: computerID, computerName: name ?? fallbackName,
            at: Self.date(json["at"]) ?? now,
            count: n(json["count"]),
            incoming: first(["incoming"]),
            onRoutes: first(["routes", "on_routes", "flying"]),
            needYou: first(["needs", "need_you", "needs_you"]) ?? n(json["count"]),
            top: top, usage: usage, computers: others)
    }

    /// `at` as UNIX seconds or an ISO 8601 time.
    static func date(_ v: Any?) -> Date? {
        if let s = SealedNote.int(v) { return Date(timeIntervalSince1970: TimeInterval(s)) }
        if let d = v as? Double { return Date(timeIntervalSince1970: d) }
        guard let s = v as? String else { return nil }
        let f = ISO8601DateFormatter()
        f.formatOptions = [.withInternetDateTime, .withFractionalSeconds]
        if let d = f.date(from: s) { return d }
        f.formatOptions = [.withInternetDateTime]
        return f.date(from: s)
    }

    /// Numbers this old or newer are drawn as now; older ones say their time.
    static let freshFor: TimeInterval = 5 * 60

    func isFresh(now: Date) -> Bool { now.timeIntervalSince(at) <= Self.freshFor }
}

/// The summary the widgets draw, in the app group. The app writes each one
/// it fetches; the notification service writes the count a note carries
/// (its badge, SPEC §6.4: the one count), so the widget's number follows
/// the page's within one push.
struct SummaryStore {
    let file: LockedFile<FlockSummary>

    init(folder: URL? = nil) { file = LockedFile(name: "summary.json", folder: folder) }

    var current: FlockSummary? { file.read() }

    /// A summary fetched from the computer: kept unless one already kept for
    /// the same computer is newer.
    @discardableResult
    func keep(_ s: FlockSummary) -> Bool {
        file.update { (old: inout FlockSummary?) -> Bool in
            if let o = old, o.computerID == s.computerID, o.at > s.at { return false }
            old = s
            return true
        }
    }

    /// A note from `computerID` made at `at` said the count is `count`. Only
    /// a newer count for the computer the widget shows is kept; a changed
    /// count drops the top card and the loop numbers, which the note does
    /// not carry (they show as not known until the app next fetches).
    @discardableResult
    func heard(count: Int, from computerID: String, at: Date) -> Bool {
        file.update { (old: inout FlockSummary?) -> Bool in
            guard var s = old, s.computerID == computerID, at >= s.at else { return false }
            if s.count != count {
                s.top = nil
                s.incoming = nil
                s.onRoutes = nil
            }
            s.count = count
            s.needYou = count
            s.at = at
            old = s
            return true
        }
    }

    /// The computer was signed out or removed: its numbers go.
    func forget(_ computerID: String) {
        file.update { (old: inout FlockSummary?) in if old?.computerID == computerID { old = nil } }
    }
}
