import Foundation

/// The app model's side of notifications (T-157): the first launch after an
/// install, hearing the relay switch and `signed_out` in every answer, and
/// telling a computer what the relay said.
extension AppModel {
    /// The computer's own API for the phone's word (relay/CONTRACT.md §2.7,
    /// §4.1: "through the computer's own API (T-153)"), written down in
    /// docs/ios-bridge.md "What the app tells the computer". Each goes with
    /// the phone's sign-in as `Bearer`; 200 means the computer has it.
    ///
    /// - after each relay register answered 200:
    ///   `POST /api/mobile/push/registered {"proven": bool}`
    /// - when the phone will not take push for this pairing:
    ///   `POST /api/mobile/push/none {"reason": "version" | "no_key"}`
    static func wordPath(_ word: ComputerWord) -> String {
        switch word {
        case .registered: return "/api/mobile/push/registered"
        case .noPush: return "/api/mobile/push/none"
        }
    }

    static func wordBody(_ word: ComputerWord) -> [String: Any] {
        switch word {
        case .registered(let proven): return ["proven": proven]
        case .noPush(let why): return ["reason": why.rawValue]
        }
    }

    /// What one answer to a word means. 409 with code `no_push`: this
    /// pairing has no push on that computer, so stop telling it.
    static func wordResult(_ a: PairClient.Answer) -> WordResult {
        if a.signedOut { return .signedOut }
        if a.status == 200 { return .told }
        if a.status == 409, (a.json?["code"] as? String ?? a.error) == "no_push" { return .noPushHere }
        return .notTold
    }

    /// A launch that finds no app-group state deletes every pairing and push
    /// key the Keychain kept from an earlier install, but keeps the phone uid
    /// (relay/CONTRACT.md §2.9).
    func firstLaunchCheck() {
        let marker = relay.installMarker
        guard !marker.exists else { return }
        store.wipeForFirstLaunch()
        relay.wipeKeptTokens()
        marker.write(["v": 1])
    }

    func attachNotifications() {
        let hub = NotificationHub.shared
        hub.relay = relay
        hub.openPairing = { [weak self] id in
            Task { @MainActor in self?.openFromNotification(id) }
        }
        if let id = hub.takePendingOpen() { openFromNotification(id) }
        PairClient.heard = { [weak self] url, answer in
            Task { @MainActor in self?.heard(url, answer) }
        }
    }

    /// Every answer to a call with this phone's sign-in carries the relay
    /// switch, and may say this phone was signed out (§2.8, §6.4).
    func heard(_ url: URL, _ answer: PairClient.Answer) {
        guard let origin = Origin(url: url),
              let c = computers.first(where: { $0.usableOrigins.contains(origin) || $0.pairedOrigin == origin })
        else { return }
        if answer.signedOut {
            signedOutFromComputer(c)
            return
        }
        if let on = answer.relaySwitch {
            Task { [relay] in await relay.heardSwitch(c.id, on: on) }
        }
    }

    func openFromNotification(_ id: String) {
        guard computers.contains(where: { $0.id == id }) else { return }
        if id != currentID { switchTo(id) }
    }

    /// Tells one computer a word over a proven address with its sign-in.
    func tellComputer(_ id: String, _ word: ComputerWord) async -> WordResult {
        guard let c = computers.first(where: { $0.id == id }) ?? store.all().first(where: { $0.id == id }),
              let secrets = store.secrets(for: id),
              let origin = try? await verifiedOrigin(c),
              let url = origin.url(path: Self.wordPath(word)),
              let a = try? await client.call("POST", url, json: Self.wordBody(word), bearer: secrets.credential)
        else { return .notTold }
        return Self.wordResult(a)
    }
}
