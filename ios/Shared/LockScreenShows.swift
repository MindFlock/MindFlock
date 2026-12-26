import Foundation

/// How much MindFlock shows on the Lock Screen (research/round-5-iphone.md
/// §4.7, "Lock Screen shows"): the person's choice in the app, and iOS's own
/// Show Previews for MindFlock's notifications. The stricter wins, for the
/// widgets, the Live Activity and notifications alike.
struct LockScreenPolicy: Codable, Equatable {
    enum Choice: String, Codable, CaseIterable {
        /// Session names and headlines.
        case sessionAndHeadline = "session_and_headline"
        /// Only "A session needs you" and numbers: no names, no headlines.
        case onlyNeedsYou = "only_needs_you"

        var title: String {
            switch self {
            case .sessionAndHeadline: return "Session and headline"
            case .onlyNeedsYou: return "Only “A session needs you”"
            }
        }
    }

    /// iOS's Show Previews for MindFlock (Settings › Notifications).
    enum Previews: String, Codable {
        case always, whenUnlocked = "when_unlocked", never
    }

    var choice: Choice = .sessionAndHeadline
    var previews: Previews = .whenUnlocked

    /// Names and headlines may show at all.
    var showsNames: Bool { choice == .sessionAndHeadline && previews != .never }

    /// Names and headlines show only while the iPhone is unlocked (drawn
    /// privacy-sensitive, which iOS hides on a locked phone).
    var namesOnlyUnlocked: Bool { previews != .always }

    /// The words standing in for a hidden name or headline.
    static let hiddenLine = "A session needs you"
    static let hiddenFollow = "A session you follow"
}

/// The policy, in the app group: the app writes it (the choice when the
/// person changes it, Show Previews each time it comes to the front); the
/// widgets and the notification service read it.
struct LockScreenStore {
    let file: LockedFile<LockScreenPolicy>

    init(folder: URL? = nil) { file = LockedFile(name: "lock-screen.json", folder: folder) }

    /// Read on every draw. A missing file is the default: names and
    /// headlines, hidden while locked.
    var policy: LockScreenPolicy { file.read() ?? LockScreenPolicy() }

    func set(choice: LockScreenPolicy.Choice) { file.update { (p: inout LockScreenPolicy?) in
        var v = p ?? LockScreenPolicy(); v.choice = choice; p = v } }

    func set(previews: LockScreenPolicy.Previews) { file.update { (p: inout LockScreenPolicy?) in
        var v = p ?? LockScreenPolicy(); v.previews = previews; p = v } }
}
