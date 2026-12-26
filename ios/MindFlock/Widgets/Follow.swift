import ActivityKit
import Foundation
import WidgetKit

/// Following a session on the Lock Screen (SPEC §11.1 item 5): the page's
/// `mfshell.follow(session)` asks the computer (`POST /api/mobile/follow`),
/// which starts the Live Activity by push through the relay (relay/CONTRACT.md
/// §4.4). The app hands the relay each started activity's own push address,
/// ends a replayed start at once (§3.4 rule 5), and follows one session at a
/// time: a second Follow replaces the first.
@MainActor final class FollowController {
    struct Followed: Codable, Equatable {
        let session: String
        let pairing: String
        let activityID: String
    }

    let relay: PhoneRelay
    let client: PairClient
    let file: LockedFile<Followed>
    let memory: ActivityMemory
    /// Finds a proven address and the sign-in for a pairing (the app model's).
    var reach: ((String) async -> (Origin, String, Computer)?)?
    /// Waits before the one try again after 503 `busy` (tests record it).
    var sleep: (TimeInterval) async -> Void = { s in try? await Task.sleep(nanoseconds: UInt64(s * 1_000_000_000)) }
    private var watching = false
    private var watched: Set<String> = []

    init(relay: PhoneRelay, client: PairClient, folder: URL? = nil) {
        self.relay = relay
        self.client = client
        file = LockedFile(name: "followed.json", folder: folder)
        memory = ActivityMemory(folder: folder)
    }

    var followed: Followed? { file.read() }

    /// Follow works only where a computer can start the activity by push:
    /// iOS 17.2 or later, Live Activities allowed, and notifications set up
    /// for this computer.
    static func available(for c: Computer?) -> Bool {
        guard let c, case .ready = c.push else { return false }
        guard #available(iOS 17.2, *) else { return false }
        return ActivityAuthorizationInfo().areActivitiesEnabled
    }

    // MARK: Watching what iOS starts

    func start() {
        guard !watching else { return }
        watching = true
        if #available(iOS 17.2, *) {
            Task { [relay] in
                for await data in Activity<SessionActivityAttributes>.pushToStartTokenUpdates {
                    await relay.newStartToken(data.hex)
                }
            }
        }
        Task { [weak self] in
            for activity in Activity<SessionActivityAttributes>.activities { await self?.watch(activity) }
            for await activity in Activity<SessionActivityAttributes>.activityUpdates { await self?.watch(activity) }
        }
    }

    private func pairings() -> [(id: String, key: Data)] {
        PushPairingRecord.all(store: relay.store, prefix: relay.prefix).map { (id: $0.id, key: $0.keys.aeadKey) }
    }

    /// One Live Activity iOS shows: draw it once (the memory now knows its id),
    /// end it at once when it replays a start already shown, or one that has
    /// ended; else give the relay its push address.
    func watch(_ activity: Activity<SessionActivityAttributes>) async {
        guard !watched.contains(activity.id) else { return }
        watched.insert(activity.id)
        let drawn = memory.draw(attributes: activity.attributes.c, state: activity.content.state.c, pairings: pairings())
        guard case .success(let view) = drawn,
              !memory.isReplay(aid: view.aid, instance: activity.id)
        else {
            await activity.end(nil, dismissalPolicy: .immediate)
            return
        }
        Task { [relay] in
            for await data in activity.pushTokenUpdates {
                await relay.activityToken(view.pairing, activityID: view.aid, token: data.hex)
            }
        }
        Task { [weak self] in
            for await state in activity.activityStateUpdates where state == .dismissed || state == .ended {
                await self?.gone(view.aid, dismissed: state == .dismissed)
            }
        }
    }

    /// The person swiped the activity away: stop following on the computer too.
    private func gone(_ aid: String, dismissed: Bool) async {
        guard let f = followed, f.activityID == aid else { return }
        file.delete()
        if dismissed { _ = await tell(f.pairing, session: f.session, on: false).result }
    }

    // MARK: The page's calls

    /// `mfshell.follow(session)` on computer `pairing`.
    func follow(_ session: String, on pairing: String) async -> [String: Any] {
        if let f = followed {
            if f.session == session, f.pairing == pairing { return ["ok": true] }
            _ = await unfollow()
        }
        let told = await tell(pairing, session: session, on: true)
        switch told.result {
        case .success(let aid):
            file.write(Followed(session: session, pairing: pairing, activityID: aid))
            return ["ok": true]
        case .failure(let word):
            return Self.reply(word, name: told.name)
        }
    }

    /// `mfshell.unfollow()`: the computer stops, and the activity ends here.
    func unfollow() async -> [String: Any] {
        guard let f = followed else { return ["ok": true] }
        let told = await tell(f.pairing, session: f.session, on: false)
        file.delete()
        for a in Activity<SessionActivityAttributes>.activities where memory.entry(f.activityID)?.instance == a.id {
            await a.end(nil, dismissalPolicy: .immediate)
        }
        if case .failure(let word) = told.result, word != .noSession { return Self.reply(word, name: told.name) }
        return ["ok": true]
    }

    /// The computer signed out or was removed: nothing more of it shows.
    func forget(_ pairing: String) async {
        if followed?.pairing == pairing { file.delete() }
        // Its keys are gone already, so its activities no longer open: end
        // every activity that no remaining pairing opens.
        let keys = pairings()
        for a in Activity<SessionActivityAttributes>.activities {
            if case .success(let o) = ActivityMemory.openAttributes(a.attributes.c, pairings: keys), o.pairing != pairing {
                continue
            }
            await a.end(nil, dismissalPolicy: .immediate)
        }
    }

    /// The bridge's error words for follow (docs/ios-bridge.md "Errors").
    enum Word: String, Error, CaseIterable {
        case tooMany = "too_many"
        case noSession = "no_session"
        case unreachable
        case signedOut = "signed_out"
        /// An older MindFlock with no follow route.
        case unsupported
        /// The computer answered, but not with a follow it took.
        case notTaken = "not_taken"
        /// 409: another MindFlock server on that computer sends the notifications.
        case elsewhere
        /// 409: this iPhone was paired without notifications.
        case noPush = "no_push"
        /// 409: the computer's switch for the app's notifications is off.
        case pushOff = "push_off"
        /// 409: the relay has no Lock Screen start address of this iPhone yet.
        case noStartAddress = "no_start_address"
        /// 429.
        case rateLimited = "rate_limited"
        /// 502: the relay could not be reached or refused the start.
        case relay
        /// 503 `busy`, also after the one try again: nothing changed.
        case busy
    }

    /// The bridge's reply for a refused follow: the error word and one plain
    /// sentence the page can show as it is (`message`).
    static func reply(_ word: Word, name: String) -> [String: Any] {
        ["ok": false, "error": word.rawValue, "message": message(word, name: name)]
    }

    /// One plain sentence for each refusal; `name` is the computer's.
    static func message(_ word: Word, name: String) -> String {
        switch word {
        case .tooMany: return "This iPhone already follows 8 sessions on \(name). Stop following one first."
        case .noSession: return "\(name) has no session by that name any more."
        case .unreachable: return "Couldn't reach \(name). Nothing changed."
        case .signedOut: return "\(name) signed this iPhone out. Scan its code again to follow sessions."
        case .unsupported: return "\(name) can't put a session on the Lock Screen yet: update MindFlock on it."
        case .notTaken: return "\(name) didn't take it, so nothing is on the Lock Screen. Try again."
        case .elsewhere:
            return "Another MindFlock on \(name) sends its notifications, so this one can't put a session on the Lock Screen."
        case .noPush: return "This iPhone was paired with \(name) without notifications. Pair again with them on to follow sessions."
        case .pushOff: return "Notifications to the iPhone app are off on \(name). Turn them on there to follow sessions."
        case .noStartAddress: return "This iPhone hasn't given its Lock Screen address yet. Try again in a minute."
        case .rateLimited: return "\(name) had too many of these just now. Try again in a minute."
        case .relay: return "The push relay didn't take it from \(name), so nothing is on the Lock Screen. Try again later."
        case .busy: return "\(name) couldn't read its list of phones just now, so nothing changed. Try again."
        }
    }

    /// `POST /api/mobile/follow {"session", "on"}` → `{"ok": true, "activity_id"}`.
    /// A 503 `busy` is asked once more after its `Retry-After` (at most 10 s).
    func tell(_ pairing: String, session: String, on: Bool) async -> (result: Result<String, Word>, name: String) {
        guard let (origin, credential, computer) = await reach?(pairing),
              let url = origin.url(path: "/api/mobile/follow") else { return (.failure(.unreachable), "your computer") }
        let name = computer.name
        func ask() async -> (Result<String, Word>, PairClient.Answer?) {
            guard let a = try? await client.call("POST", url, json: ["session": session, "on": on], bearer: credential)
            else { return (.failure(.unreachable), nil) }
            return (Self.result(a, on: on), a)
        }
        let (first, answer) = await ask()
        var result = first
        if case .failure(.busy) = result, let answer {
            await sleep(min(10, AnswerSender.retryAfter(answer)))
            (result, _) = await ask()
        }
        return (result, name)
    }

    static func result(_ a: PairClient.Answer, on: Bool) -> Result<String, Word> {
        if a.signedOut { return .failure(.signedOut) }
        let code = (a.json?["code"] as? String) ?? a.error
        switch a.status {
        case 200:
            if !on { return .success("") }
            guard let aid = a.json?["activity_id"] as? String, ActivityMemory.isActivityID(aid) else {
                return .failure(.notTaken)
            }
            return .success(aid)
        // FastAPI's answer for a route it does not have: an older computer.
        case 404 where a.json?["detail"] as? String == "Not Found": return .failure(.unsupported)
        case 404: return .failure(.noSession)
        case 409:
            switch code {
            case "too_many": return .failure(.tooMany)
            case "elsewhere": return .failure(.elsewhere)
            case "no_push": return .failure(.noPush)
            case "push_off": return .failure(.pushOff)
            case "no_start_address": return .failure(.noStartAddress)
            default: return .failure(.notTaken)
            }
        case 429: return .failure(.rateLimited)
        case 502: return .failure(.relay)
        case 503 where code == "busy": return .failure(.busy)
        default: return .failure(.notTaken)
        }
    }
}
