import Foundation
import UserNotifications
import WidgetKit

/// The app model's side of T-158: the summary the widgets draw, the
/// computer they and Siri act on, the Lock Screen policy, links, the Live
/// Activity, dictation and text waiting for the Dispatch box.
extension AppModel {
    func startGlance() {
        follow.start()
        if let id = currentID { ShownComputer().set(id) }
        Task { await updatePreviews() }
        NotificationCenter.default.addObserver(forName: LinkInbox.notification, object: nil, queue: .main) { [weak self] _ in
            Task { @MainActor in if let url = LinkInbox.take() { self?.handle(url: url) } }
        }
        if let url = LinkInbox.take() { handle(url: url) }
    }

    /// The computer showing changed: widgets, the share sheet and Siri follow.
    func shownChanged(_ id: String) {
        guard ShownComputer().id != id else { return }
        ShownComputer().set(id)
        WidgetCenter.shared.reloadAllTimelines()
    }

    /// A computer was signed out or removed: its numbers and its Live
    /// Activity go, and nothing waits for its Dispatch box.
    func forgetGlance(_ id: String) {
        SummaryStore().forget(id)
        _ = sharedInbox.take(for: id)
        if ShownComputer().id == id { ShownComputer().set(currentID == id ? nil : currentID) }
        WidgetCenter.shared.reloadAllTimelines()
        Task { await follow.forget(id) }
    }

    // MARK: The summary

    /// `GET /api/mobile/summary` over the proven address with this phone's
    /// sign-in, kept for the widgets (and reloads them when it is new).
    func refreshSummary(_ c: Computer, _ origin: Origin) async {
        guard let secrets = store.secrets(for: c.id), let url = origin.url(path: "/api/mobile/summary"),
              let a = try? await client.call("GET", url, bearer: secrets.credential), a.status == 200,
              let s = FlockSummary.parse(a.json, computerID: c.id, fallbackName: c.name)
        else { return }
        if SummaryStore().keep(s) { WidgetCenter.shared.reloadAllTimelines() }
    }

    /// iOS's Show Previews for MindFlock, kept for the widgets and the Live
    /// Activity: each time the app comes to the front (the person may have
    /// changed it in Settings).
    func updatePreviews() async {
        let settings = await UNUserNotificationCenter.current().notificationSettings()
        let p: LockScreenPolicy.Previews
        switch settings.showPreviewsSetting {
        case .always: p = .always
        case .never: p = .never
        default: p = .whenUnlocked
        }
        let store = LockScreenStore()
        guard store.policy.previews != p else { return }
        store.set(previews: p)
        WidgetCenter.shared.reloadAllTimelines()
    }

    // MARK: Links

    /// Carries out a session, Needs you or Dispatch link, already unlocked:
    /// switch to its computer if it names one, then open the page, or put
    /// the text in the Dispatch box. Never sends.
    func openLink(_ link: AppLink) {
        guard let c = link.computer.flatMap({ id in computers.first { $0.id == id } }) ?? current else { return }
        if case .dispatch(let text, _) = link {
            sharedInbox.add(text, for: c.id)
            if c.id == currentID, screen == .web, shell.current != nil {
                shell.emit(type: "share", payload: ["count": sharedInbox.count(for: c.id)])
            } else {
                Task { await open(c) }
            }
            return
        }
        // That computer stalled with its page held: keep the address until
        // the page is back (resumeHeldPage applies it in place).
        if c.id == currentID, case .unreachable(let id) = screen, id == c.id, reach.stalledAt != nil,
           let path = link.pagePath {
            reach.heldPath = (c.id, path)
            Log.web.info("opening: held until the computer answers again")
            return
        }
        // Already showing that computer's page: a card or project link moves
        // it in place, so the card opens over Home rather than under it.
        if c.id == currentID, screen == .web, !pageLoading, let path = link.pagePath, shell.moveInPlace(to: path) {
            Log.web.info("opening: moved the page showing in place")
            return
        }
        Log.web.info("opening: loads (same computer: \(c.id == self.currentID, privacy: .public), web: \(self.screen == .web, privacy: .public), loading: \(self.pageLoading, privacy: .public), web view loading: \(self.shell.webView.isLoading, privacy: .public))")
        Task { await open(c, path: link.pagePath) }
    }

    /// A proven address, the sign-in and the computer, for a native call.
    func reachFor(_ id: String) async -> (Origin, String, Computer)? {
        guard let c = computers.first(where: { $0.id == id }), let secrets = store.secrets(for: id),
              let origin = try? await verifiedOrigin(c) else { return nil }
        return (origin, secrets.credential, c)
    }

    // MARK: The bridge's T-158 calls

    func webShellFollow(_ session: String) async -> [String: Any] {
        guard let c = current, FollowController.available(for: c) else {
            return ["ok": false, "error": Bridge.Refusal.unsupported.rawValue]
        }
        return await follow.follow(session, on: c.id)
    }

    func webShellUnfollow() async -> [String: Any] { await follow.unfollow() }

    func webShellTakeShared() -> [String: Any] {
        guard let c = current else { return ["ok": true, "items": []] }
        return ["ok": true, "items": sharedInbox.take(for: c.id)]
    }

    func webShellSpeechStart(lang: String?) async -> [String: Any] { await speech.start(lang: lang) }

    func webShellSpeechStop() -> [String: Any] { speech.stop() }
}
