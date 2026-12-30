import Foundation

/// A web origin: scheme, host and port, normalised so two spellings of the
/// same place compare equal (`HTTPS://Mac.ts.net:443` == `https://mac.ts.net`).
/// Only `http` and `https` are origins here; everything else is refused.
struct Origin: Hashable, Codable, CustomStringConvertible {
    let scheme: String
    let host: String
    /// nil for the scheme's default port.
    let port: Int?

    init?(scheme: String, host: String, port: Int?) {
        let s = scheme.lowercased()
        guard s == "http" || s == "https" else { return nil }
        var h = host.lowercased()
        if h.hasPrefix("["), h.hasSuffix("]") { h = String(h.dropFirst().dropLast()) }
        guard !h.isEmpty, !h.contains("/"), !h.contains("@"), !h.contains(" ") else { return nil }
        if let p = port, !(1...65535).contains(p) { return nil }
        self.scheme = s
        self.host = h
        self.port = (port == Origin.defaultPort(s)) ? nil : port
    }

    /// The origin a URL belongs to (its path, query and fragment ignored), or
    /// nil for any URL that is not plain http(s) or that carries a user name.
    init?(url: URL) {
        guard let c = URLComponents(url: url, resolvingAgainstBaseURL: false) else { return nil }
        guard c.user == nil, c.password == nil, let scheme = c.scheme, let host = c.host else { return nil }
        self.init(scheme: scheme, host: host, port: c.port)
    }

    /// An origin written as text: `https://name.ts.net` or `http://127.0.0.1:8765`.
    /// A path other than `/`, a query or a fragment means it is not an origin.
    init?(_ text: String) {
        guard let url = URL(string: text.trimmingCharacters(in: .whitespaces)),
              let c = URLComponents(url: url, resolvingAgainstBaseURL: false),
              c.path.isEmpty || c.path == "/", c.query == nil, c.fragment == nil
        else { return nil }
        self.init(url: url)
    }

    static func defaultPort(_ scheme: String) -> Int { scheme == "https" ? 443 : 80 }

    var isHTTPS: Bool { scheme == "https" }

    /// The host as it appears in a URL (IPv6 in brackets).
    var urlHost: String { host.contains(":") ? "[\(host)]" : host }

    /// `scheme://host[:port]`, the form `window.location.origin` gives.
    var string: String {
        port.map { "\(scheme)://\(urlHost):\($0)" } ?? "\(scheme)://\(urlHost)"
    }

    /// What a client sends as `Host` (and what the hello signature covers).
    var hostHeader: String { port.map { "\(urlHost):\($0)" } ?? urlHost }

    var description: String { string }

    /// The phone itself: nothing here leaves the device.
    var isLoopback: Bool {
        if host == "localhost" || host == "::1" { return true }
        let parts = host.split(separator: ".")
        return parts.count == 4 && parts.first == "127" && parts.allSatisfy { UInt8($0) != nil }
    }

    /// A Tailscale name (`*.ts.net`) or address (100.64.0.0/10): reached only
    /// with Tailscale on, which the "can't reach" words explain.
    var isTailnet: Bool {
        if host.hasSuffix(".ts.net") { return true }
        let parts = host.split(separator: ".").compactMap { UInt8($0) }
        return parts.count == 4 && parts[0] == 100 && (64...127).contains(parts[1])
    }

    func url(path: String) -> URL? { URL(string: string + path) }
}

/// The origins the web view may load: those of paired computers, nothing else.
struct AllowList: Equatable {
    let origins: Set<Origin>

    init(_ origins: some Sequence<Origin>) { self.origins = Set(origins) }

    func contains(_ url: URL?) -> Bool {
        guard let url, let o = Origin(url: url) else { return false }
        return origins.contains(o)
    }

    func contains(_ origin: Origin?) -> Bool { origin.map(origins.contains) ?? false }
}

/// What to do with one navigation. Pure, so the rules are unit tested
/// (`OriginPolicyTests`) and the web view only carries them out.
enum NavigationDecision: Equatable {
    case allow
    /// A link the person tapped to somewhere else: Safari opens it, never the app.
    case openInSafari(URL)
    /// A paired computer other than the one showing: the app switches to it
    /// itself (its own identity check and sign-in), never the page.
    case switchComputer(Origin)
    case refuse
}

enum NavigationPolicy {
    /// - Parameters:
    ///   - url: where the navigation (or redirect, or new window) goes.
    ///   - isMainFrame: the page itself rather than a frame inside it.
    ///   - userTapped: the person tapped a link (WebKit's `.linkActivated`).
    ///   - current: the computer the web view is showing.
    ///   - allow: every paired computer's origins.
    ///   - backForward: the back swipe (or forward), WebKit's `.backForward`:
    ///     it stays on the computer showing. A page of another computer
    ///     earlier in the history is never switched to by a swipe.
    static func decide(url: URL?, isMainFrame: Bool, userTapped: Bool,
                       current: Origin?, allow: AllowList, backForward: Bool = false) -> NavigationDecision {
        guard let url, let scheme = url.scheme?.lowercased() else { return .refuse }
        if scheme == "about" {
            // A frame's empty document loads nothing from any network.
            let s = url.absoluteString.lowercased()
            return (!isMainFrame && (s == "about:blank" || s == "about:srcdoc")) ? .allow : .refuse
        }
        guard scheme == "http" || scheme == "https", let origin = Origin(url: url) else {
            // Custom schemes (mindflock:, tel:, mailto:, javascript:, data:,
            // blob:, file:) never load in the web view.
            return .refuse
        }
        if origin == current { return .allow }
        if backForward { return .refuse }
        if allow.contains(origin) {
            return isMainFrame ? .switchComputer(origin) : .refuse
        }
        return (isMainFrame && userTapped) ? .openInSafari(url) : .refuse
    }

    /// The check on a response: a main-frame answer must come from the
    /// computer showing (a redirect that slipped through ends here).
    static func acceptsResponse(url: URL?, isMainFrame: Bool, current: Origin?) -> Bool {
        guard let url else { return false }
        if !isMainFrame {
            // Frames: only a paired computer's own origin, or an empty frame.
            let s = url.absoluteString.lowercased()
            return Origin(url: url) == current || s == "about:blank" || s == "about:srcdoc"
        }
        return Origin(url: url) == current
    }
}

/// A WebKit content rule list that blocks every request (scripts, images,
/// fetch, WebSockets, frames) to any origin not on the list: the allow-list
/// holds for what a page loads, not only where it navigates.
enum ContentRules {
    static let identifier = "mindflock.paired-origins"

    static func json(for allow: AllowList) -> String {
        var rules: [[String: Any]] = [
            ["trigger": ["url-filter": ".*"], "action": ["type": "block"]],
            // Bytes the page already holds: no network, no origin.
            ["trigger": ["url-filter": "^data:"], "action": ["type": "ignore-previous-rules"]],
            ["trigger": ["url-filter": "^blob:"], "action": ["type": "ignore-previous-rules"]],
        ]
        for o in allow.origins.sorted(by: { $0.string < $1.string }) {
            for filter in filters(for: o) {
                rules.append(["trigger": ["url-filter": filter], "action": ["type": "ignore-previous-rules"]])
            }
        }
        let data = (try? JSONSerialization.data(withJSONObject: rules, options: [.sortedKeys])) ?? Data("[]".utf8)
        return String(decoding: data, as: UTF8.self)
    }

    /// One anchored filter per way the origin can be written in a request URL
    /// (http(s) and its WebSocket twin; default port written or not).
    static func filters(for o: Origin) -> [String] {
        let ws = o.isHTTPS ? "wss" : "ws"
        let host = escape(o.urlHost)
        var ports: [String] = []
        if let p = o.port { ports = [":\(p)"] } else { ports = ["", ":\(Origin.defaultPort(o.scheme))"] }
        var out: [String] = []
        for scheme in [o.scheme, ws] {
            for port in ports { out.append("^\(scheme)://\(host)\(port)/") }
        }
        return out
    }

    /// Escapes the characters WebKit's url-filter reads as regex syntax.
    static func escape(_ s: String) -> String {
        let special = Set(".*+?^$|()[]{}\\")
        return s.map { special.contains($0) ? "\\\($0)" : String($0) }.joined()
    }
}
