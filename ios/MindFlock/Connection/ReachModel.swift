import Foundation

/// What the Can't reach screen and the held-text line show, and the stores
/// behind them. `AppModel` drives it (AppModel+Reach.swift).
@MainActor final class ReachModel: ObservableObject {
    /// Why the computer on the Can't reach screen isn't showing.
    @Published var state: ReachState = .cantReach
    /// Another paired computer that answered just now ("Use mac-mini").
    @Published var alternative: Computer?
    /// One line over the page, for a few seconds ("studio-laptop is not
    /// answering. Showing mac-mini.").
    @Published var notice: String?
    @Published var showingLastSeen = false
    /// A try is under way (the Try again button waits).
    @Published var trying = false
    @Published private(set) var held: [HeldText] = []
    /// A held text about to go, with the 5-second Undo.
    @Published var countdown: Countdown?
    /// A held text only the person can move on (old, unsure or refused).
    @Published var asking: HeldText?

    struct Countdown: Equatable {
        let item: HeldText
        let until: Date
        let computerName: String
    }

    let network: NetworkProbe
    let lastReached: LastReached
    let snapshots: SnapshotStore
    let outbox: HeldDispatch

    /// When the computer showing last answered the liveness check.
    var lastAnswer: Date?
    /// The last liveness check got no answer: the next one comes sooner.
    var lastPingFailed = false
    var lastSnapshot: Date?
    var lastRetry: Date?
    /// When the native screen took over from a page the app still holds
    /// (a stall), so that page can be put back (`StallPolicy`).
    var stalledAt: Date?
    /// The page a notification or widget asked for during the stall, for
    /// that computer: applied once the page is back.
    var heldPath: (computer: String, path: String)?
    /// Computers whose held text is being sent now (one pass at a time).
    var flushing: Set<String> = []
    var undone: Set<UUID> = []
    var noticeTask: Task<Void, Never>?

    /// Seconds without an answer before the native screen takes over from
    /// the page (research/round-5-iphone.md §4.6, "Lost connection").
    static let takeoverAfter: TimeInterval = 10
    static let pingEvery: TimeInterval = 5
    static let pingAgain: TimeInterval = 1
    static let pingTimeout: TimeInterval = 3
    static let retryEvery: TimeInterval = 10
    static let snapshotEvery: TimeInterval = 30
    static let undoSeconds: TimeInterval = 5

    init(network: NetworkProbe? = nil, lastReached: LastReached = LastReached(),
         snapshots: SnapshotStore = SnapshotStore(), outbox: HeldDispatch = HeldDispatch()) {
        self.network = network ?? NetworkWatch()
        self.lastReached = lastReached
        self.snapshots = snapshots
        self.outbox = outbox
        refreshHeld()
    }

    func refreshHeld() { held = outbox.items }

    func heldItems(for computerID: String) -> [HeldText] { held.filter { $0.computerID == computerID } }

    func say(_ line: String, for seconds: Double = 6) {
        notice = line
        noticeTask?.cancel()
        noticeTask = Task { [weak self] in
            try? await Task.sleep(nanoseconds: UInt64(seconds * 1_000_000_000))
            if !Task.isCancelled { self?.notice = nil }
        }
    }

    /// "Last reached 2:14 pm." or nil when it never answered.
    func lastReachedLine(_ computerID: String, now: Date = Date()) -> String? {
        lastReached.at(computerID).map { "Last reached \(LastReached.words($0, now: now))." }
    }

    func forget(_ computerID: String) {
        lastReached.remove(computerID)
        snapshots.remove(computerID: computerID)
        outbox.removeAll(for: computerID)
        refreshHeld()
    }
}
