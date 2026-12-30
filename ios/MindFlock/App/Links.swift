import Foundation

/// The `mindflock://` links (research/round-5-iphone.md §3 item 11). Widgets,
/// the Live Activity, Siri and other apps open the app through them.
///
/// **A link never answers, sends or pairs by itself.** It opens a screen
/// where the person presses: a session's page, Needs you, the Dispatch box
/// with the text in it (not sent), the pairing confirmation, Computers.
enum AppLink: Equatable {
    /// `mindflock://session/<name>[?computer=<id>]`: that session's page.
    case session(String, computer: String?)
    /// `mindflock://needs-you[/<card id>][?computer=<id>]`: Needs you. A card
    /// id is the answer id's part before the dot; the app takes it either way.
    case needsYou(card: String?, computer: String?)
    /// `mindflock://dispatch?text=…[&computer=<id>]`: the Dispatch box with the
    /// text in it. It is never sent from the link.
    case dispatch(text: String, computer: String?)
    /// `mindflock://pair#…`: the confirm screen (`AppModel.handle`).
    case pair
    /// `mindflock://computers`: the Computers sheet.
    case computers
    /// `mindflock://home[?computer=<id>]`: Home, the phone page's first
    /// screen (`/m` with nothing after it: a fragment would keep Home shut).
    case home(computer: String?)
    /// `mindflock://projects/<id>[?computer=<id>]`: one project's page,
    /// `/m#projects/<id>`.
    case project(String, computer: String?)

    /// The longest text a link may put in the box (the server's own limit).
    static let textMax = 20000

    static func parse(_ url: URL) -> AppLink? {
        guard url.scheme?.lowercased() == "mindflock",
              let parts = URLComponents(url: url, resolvingAgainstBaseURL: false)
        else { return nil }
        let query = parts.queryItems ?? []
        func q(_ name: String) -> String? {
            query.first { $0.name == name }?.value.flatMap { $0.isEmpty ? nil : $0 }
        }
        let rest = parts.path.split(separator: "/", omittingEmptySubsequences: true).map(String.init)
        let computer = q("computer")
        switch parts.host?.lowercased() {
        case "session":
            guard let name = rest.first, rest.count == 1, name.count <= 200 else { return nil }
            return .session(name, computer: computer)
        case "needs-you":
            guard rest.count <= 1 else { return nil }
            return .needsYou(card: rest.first.map(AnswerID.cardID), computer: computer)
        case "dispatch":
            let text = (q("text") ?? "").trimmingCharacters(in: .whitespacesAndNewlines)
            guard !text.isEmpty else { return nil }
            return .dispatch(text: String(text.prefix(textMax)), computer: computer)
        case "pair": return .pair
        case "computers": return .computers
        case "home":
            guard rest.isEmpty else { return nil }
            return .home(computer: computer)
        case "projects", "project":
            guard let id = rest.first, rest.count == 1, id.count <= 200 else { return nil }
            return .project(id, computer: computer)
        default: return nil
        }
    }

    /// The page to open for a link, on the computer's own `/m`: a session by
    /// `?s=` (the page's own deep link), Needs you as `/m` with the card in
    /// the fragment. nil for a link that opens no page.
    var pagePath: String? {
        switch self {
        case .session(let name, _):
            var c = URLComponents()
            c.path = "/m"
            c.queryItems = [URLQueryItem(name: "s", value: name)]
            return c.string
        case .needsYou(let card, _):
            guard let card, let enc = card.addingPercentEncoding(withAllowedCharacters: .urlFragmentAllowed) else {
                return "/m"
            }
            return "/m#card=" + enc
        case .home:
            return "/m"
        case .project(let id, _):
            guard let enc = id.addingPercentEncoding(withAllowedCharacters: .urlPathAllowed.subtracting(["/", "?", "#"]))
            else { return "/m" }
            return "/m#projects/" + enc
        default:
            return nil
        }
    }

    var computer: String? {
        switch self {
        case .session(_, let c), .needsYou(_, let c), .dispatch(_, let c), .home(let c), .project(_, let c): return c
        case .pair, .computers: return nil
        }
    }
}

/// A link an App Intent asked for (Open session), handed to the app model
/// once it runs.
@MainActor enum LinkInbox {
    static let notification = Notification.Name("MindFlockLink")
    private static var pending: URL?

    static func post(_ url: URL) {
        pending = url
        NotificationCenter.default.post(name: notification, object: url)
    }

    static func take() -> URL? { defer { pending = nil }; return pending }
}
