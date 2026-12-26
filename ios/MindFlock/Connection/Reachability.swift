import Foundation

/// Why a computer isn't showing, told apart by evidence (SPEC §11.1;
/// research/round-5-iphone.md §4.6). Each case names what the app saw; when
/// the evidence doesn't settle it, the answer is `unsure` and the screen says
/// the app can't tell.
enum ReachState: Equatable {
    /// Nothing answered at any address, and this iPhone's network is up
    /// (Tailscale is on, or the computer isn't reached through Tailscale).
    case cantReach
    /// Every address is a Tailscale one, every one failed, this iPhone has a
    /// working network, and no Tailscale address is on this iPhone.
    case tailscaleOff
    /// This iPhone has no network at all (the system says so, or every try
    /// failed with "not connected to the internet").
    case offline
    /// The computer said this iPhone was signed out (401, `signed_out`).
    case signedOut
    /// A MindFlock answered, but one older than this app: it can't prove who
    /// it is (no signed hello), so this iPhone won't send it a sign-in.
    case older(version: String?)
    /// Something answered that didn't prove it is this computer.
    case notProven
    /// Only plain-http addresses are known; the sign-in never goes there.
    case noHTTPS
    /// The evidence points two ways (a refused connection, a bad certificate,
    /// a server error, or no word from the system about Tailscale).
    case unsure
}

/// What one address did when the app tried it.
enum Attempt: Equatable {
    /// The computer's signed hello verified at this address.
    case proven
    /// It answered, but the signature or its address list didn't match.
    case notProven
    /// It answered `/api/mobile/hello` with 404: a MindFlock without it, or
    /// not a MindFlock. `version` is `/api/remote/hello`'s, when it gave one.
    case noHello(version: String?)
    /// No answer: timed out, host not found, connection lost.
    case unreachable
    /// The system said this iPhone is not connected to the internet.
    case offline
    /// An answer that is none of the above (TLS failure, 5xx, refused).
    case odd
}

/// What the app knows about this iPhone's own network.
struct NetworkEvidence: Equatable {
    /// The system's network path: true satisfied, false unsatisfied, nil not known yet.
    var pathUp: Bool?
    /// Whether a Tailscale address (100.64.0.0/10) is on one of this iPhone's
    /// interfaces: nil when the app couldn't read them.
    var tailnetUp: Bool?
}

enum Diagnosis {
    /// The state to show for one computer, from what each of its addresses
    /// did (`attempts`, one per address in `origins`, same order) and this
    /// iPhone's network. Pure, so every row of the table in docs/iphone.md is
    /// a unit test (`ReachabilityTests`).
    static func diagnose(origins: [Origin], attempts: [Attempt], network: NetworkEvidence) -> ReachState? {
        if attempts.contains(.proven) { return nil }
        if origins.isEmpty { return .noHTTPS }
        if network.pathUp == false { return .offline }
        if !attempts.isEmpty, attempts.allSatisfy({ $0 == .offline }) { return .offline }
        for a in attempts {
            if case .noHello(let version) = a {
                // `/api/remote/hello` answered as a MindFlock before 1.0.
                if let version, isOlder(version) { return .older(version: version) }
            }
        }
        if attempts.contains(.notProven) { return .notProven }
        let silent = attempts.allSatisfy { $0 == .unreachable || $0 == .offline }
        guard silent, !attempts.isEmpty else { return .unsure }
        let allTailnet = origins.allSatisfy(\.isTailnet)
        if allTailnet {
            switch (network.pathUp, network.tailnetUp) {
            case (true, false): return .tailscaleOff
            case (_, true): return .cantReach
            default: return .unsure  // no word on Tailscale, or on the network
            }
        }
        return network.pathUp == true ? .cantReach : .unsure
    }

    /// Whether a MindFlock version string is before 1.0 (`0.24.0`, `0.24`).
    /// Anything unreadable counts as not older: the app doesn't guess.
    static func isOlder(_ version: String) -> Bool {
        let head = version.split(whereSeparator: { !$0.isNumber && $0 != "." }).first.map(String.init) ?? ""
        guard let major = head.split(separator: ".").first.flatMap({ Int($0) }) else { return false }
        return major < 1
    }

    /// The `Attempt` for a failed call (`PairClient.Failure`).
    static func attempt(for error: Error) -> Attempt {
        switch error {
        case PairClient.Failure.offline: return .offline
        case PairClient.Failure.unreachable: return .unreachable
        default: return .odd
        }
    }
}

/// The words for each state. The computer's name and the last time it
/// answered come from the caller; copy follows research/round-5-iphone.md
/// §4.6 and docs/vocabulary.md.
struct ReachWords: Equatable {
    let title: String
    let body: String

    static func of(_ state: ReachState, name: String) -> ReachWords {
        switch state {
        case .cantReach:
            return .init(title: "Can't reach \(name).",
                         body: "It may be asleep, or this iPhone is off its network.")
        case .tailscaleOff:
            return .init(title: "This iPhone is not on your Tailscale network.",
                         body: "\(name) is reached through Tailscale. Open Tailscale on this iPhone, sign in with the same account and turn it on.")
        case .offline:
            return .init(title: "No internet connection.", body: "")
        case .signedOut:
            return .init(title: "This iPhone was signed out of \(name) from the computer.",
                         body: "Scan its code to connect again.")
        case .older(let version):
            let runs = version.map { "\(name) runs MindFlock \($0)." } ?? "\(name) runs an older MindFlock."
            return .init(title: runs,
                         body: "It can't prove to this iPhone who it is, so this iPhone won't sign in to it. Update MindFlock on \(name), then try again.")
        case .notProven:
            return .init(title: "This address didn't prove it is \(name).",
                         body: "This iPhone didn't send its sign-in there. Check you're on your own network, then try again.")
        case .noHTTPS:
            return .init(title: "\(name) isn't reachable over https yet.",
                         body: "Turn on Make reachable on your computer (Settings, Your computers) so this iPhone can reach it over https.")
        case .unsure:
            return .init(title: "Can't reach \(name).",
                         body: "This iPhone can't tell why: it may be asleep, off its network, or Tailscale may be off on this iPhone.")
        }
    }
}
