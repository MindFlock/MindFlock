import ActivityKit
import Foundation

/// The Live Activity of a session the person follows (SPEC §11.1 item 5).
/// Its attributes and each state are one sealed note each, `{c}`, opened while
/// drawing with the pairing's key (relay/CONTRACT.md §3.2–§3.4, §4.4). The
/// type's name is what the relay puts in a start push's `attributes-type`
/// (`relay/mindflock_relay/config.py`, `activity_attributes_type`): it must
/// stay `SessionActivityAttributes`.
struct SessionActivityAttributes: ActivityAttributes {
    struct ContentState: Codable, Hashable {
        var c: String
    }

    var c: String
}

/// One state as the phone draws it: what the computer sealed, read leniently
/// (docs/ios-bridge.md "The Live Activity").
struct FollowView: Codable, Equatable {
    /// The activity id (32 hex), from the sealed attributes.
    let aid: String
    /// The pairing whose key opened it.
    let pairing: String
    let event: String
    let seq: Int
    let exp: Int
    /// The session's title (attributes `title`).
    let title: String?
    /// The route's step line (state `step`), its number and how many.
    let step: String?
    let stepNumber: Int?
    let stepCount: Int?
    /// `working`, `needs_you`, `done`, `failed`, `stopped`, … (state `state`).
    let state: String?
    /// The question, when it needs you (state `headline`).
    let headline: String?
    /// One word per route step: `done`, `now`, `todo`, `failed`, `you`.
    let dots: [String]

    var ended: Bool { event == "end" }
    var needsYou: Bool { state == "needs_you" || state == "waiting" || dots.contains("you") }
    var failed: Bool { state == "failed" || dots.contains("failed") }

    /// "Step 3 of 5", or nil.
    var stepLine: String? {
        guard let n = stepNumber, let of = stepCount, n >= 1, of >= n else { return nil }
        return "Step \(n) of \(of)"
    }

    static func read(attributes a: [String: Any], state m: [String: Any], pairing: String) -> FollowView? {
        guard let aid = a["aid"] as? String, let event = m["event"] as? String,
              let seq = SealedNote.int(m["seq"]), let exp = SealedNote.int(m["exp"]) else { return nil }
        let st = m["state"] as? [String: Any] ?? [:]
        func text(_ v: Any?) -> String? {
            let s = (v as? String) ?? ((v as? [String: Any])?["text"] as? String)
            let t = s?.trimmingCharacters(in: .whitespacesAndNewlines) ?? ""
            return t.isEmpty ? nil : t
        }
        let stepObj = st["step"] as? [String: Any]
        return FollowView(
            aid: aid, pairing: pairing, event: event, seq: seq, exp: exp,
            title: text(a["title"]) ?? text(a["session"]),
            step: text(st["step"]),
            stepNumber: SealedNote.int(st["n"]) ?? SealedNote.int(stepObj?["n"]),
            stepCount: SealedNote.int(st["of"]) ?? SealedNote.int(stepObj?["of"]),
            state: (st["state"] as? String)?.lowercased(),
            headline: text(st["headline"]),
            dots: (st["dots"] as? [Any] ?? []).compactMap { ($0 as? String)?.lowercased() }.prefix(12).map { $0 })
    }
}

/// What the phone remembers of each Live Activity (relay/CONTRACT.md §3.4;
/// reference `e2e.ActivityView`): per activity id, the newest state opened
/// (highest `seq`) and its `exp`, in the app group so the widgets' process
/// and the app's share it. Order, not a seen-id rule: the widget opens the
/// same blobs on every redraw.
struct ActivityMemory {
    struct Entry: Codable, Equatable {
        var seq: Int
        var exp: Int
        var view: FollowView
        /// iOS's own id of the first Live Activity seen with this id (the
        /// app's: a second one is a replayed start, rule 5).
        var instance: String?
    }

    let file: LockedFile<[String: Entry]>
    var clock: () -> Date

    init(folder: URL? = nil, clock: @escaping () -> Date = Date.init) {
        file = LockedFile(name: "activities.json", folder: folder)
        self.clock = clock
    }

    enum Refusal: Error, Equatable {
        case cannotOpen
        case attributes(SealedNote.Failure)
        case noActivityID
        case state(SealedNote.Failure)
        case otherActivity
        case badEvent
        case badSeq
        case expired
    }

    static let events: Set<String> = ["start", "update", "end"]

    static func isActivityID(_ s: String) -> Bool {
        s.count == 32 && s.allSatisfy { ("0"..."9").contains($0) || ("a"..."f").contains($0) }
    }

    /// Opens the attributes with each pairing's key: the activity id and the
    /// pairing it belongs to.
    static func openAttributes(_ blob: String, pairings: [(id: String, key: Data)])
        -> Result<(pairing: String, key: Data, json: [String: Any]), Refusal> {
        for p in pairings {
            switch SealedNote.open(blob, key: p.key, aad: SealedNote.aadActivityAttributes) {
            case .failure(.cannotOpen): continue
            case .failure(let f): return .failure(.attributes(f))
            case .success(let json): return .success((p.id, p.key, json))
            }
        }
        return .failure(.cannotOpen)
    }

    /// Every check of §3.4 on one draw; the state to draw, or why not.
    func draw(attributes: String, state: String, pairings: [(id: String, key: Data)]) -> Result<FollowView, Refusal> {
        let now = Int(clock().timeIntervalSince1970)
        prune(now: now)
        let opened: (pairing: String, key: Data, json: [String: Any])
        switch Self.openAttributes(attributes, pairings: pairings) {
        case .failure(let r): return .failure(r)
        case .success(let o): opened = o
        }
        let a = opened.json
        guard let aid = a["aid"] as? String, Self.isActivityID(aid) else { return .failure(.noActivityID) }
        let known = file.read()?[aid]
        // 1. The attributes' own lifetime counts the first time only.
        if let f = SealedNote.checkCommon(a, now: now, fresh: known == nil) { return .failure(.attributes(f)) }
        // 2. The state, sealed for this activity.
        let m: [String: Any]
        switch SealedNote.open(state, key: opened.key, aad: SealedNote.aadActivityState(aid)) {
        case .failure(let f): return .failure(.state(f))
        case .success(let json): m = json
        }
        if let f = SealedNote.checkCommon(m, now: now, fresh: false) { return .failure(.state(f)) }
        guard m["aid"] as? String == aid else { return .failure(.otherActivity) }
        guard let event = m["event"] as? String, Self.events.contains(event) else { return .failure(.badEvent) }
        guard let seq = SealedNote.int(m["seq"]), seq >= 0 else { return .failure(.badSeq) }
        // 3. The newest wins; an end, once opened, always.
        return file.update { (all: inout [String: Entry]?) -> Result<FollowView, Refusal> in
            var map = all ?? [:]
            defer { all = map }
            if let k = map[aid], seq <= k.seq || k.view.ended { return .success(k.view) }
            guard let exp = SealedNote.int(m["exp"]), exp >= now else { return .failure(.expired) }
            guard let view = FollowView.read(attributes: a, state: m, pairing: opened.pairing) else {
                return .failure(.badSeq)
            }
            map[aid] = Entry(seq: seq, exp: exp, view: view, instance: map[aid]?.instance)
            return .success(view)
        }
    }

    /// 4. An activity whose newest state has expired is forgotten.
    func prune(now: Int) {
        file.update { (all: inout [String: Entry]?) in
            guard let map = all else { return }
            let kept = map.filter { $0.value.exp >= now }
            if kept.count != map.count { all = kept }
        }
    }

    func entry(_ aid: String) -> Entry? { file.read()?[aid] }

    /// 5. The app saw iOS show a Live Activity started by push for `aid`, as
    /// iOS's activity `instance`. True when it must be ended at once: a
    /// second activity for an id already shown (a replayed start), or one
    /// for an activity that has ended.
    func isReplay(aid: String, instance: String) -> Bool {
        file.update { (all: inout [String: Entry]?) -> Bool in
            guard var map = all, var e = map[aid] else { return false }
            if e.view.ended { return true }
            if let first = e.instance { return first != instance }
            e.instance = instance
            map[aid] = e
            all = map
            return false
        }
    }
}
