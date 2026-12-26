import UIKit
import UserNotifications

/// The app's side of notifications (T-157): the categories, the answer
/// pressed on a notification, the background `clear`, and Apple's push
/// address for the relay. Set up in `application(_:didFinishLaunching…)`, so
/// an answer pressed on a locked phone, which launches the app in the
/// background with no screen, is handled before anything else runs.
final class NotificationHub: NSObject, UNUserNotificationCenterDelegate {
    static let shared = NotificationHub()

    let store: ComputerStore
    let client: PairClient
    let sender: AnswerSender
    let inbox: NoteInbox
    /// The relay client; the app model attaches its own (with the word to the
    /// computer) once it starts.
    var relay: PhoneRelay
    /// Opens the computer a tapped notification came from.
    var openPairing: ((String) -> Void)?
    private var pendingOpen: String?

    static let openNotification = Notification.Name("MindFlockOpenPairing")

    init(store: ComputerStore = ComputerStore(store: Shared.keychain),
         client: PairClient = PairClient(transport: URLSessionTransport.shared)) {
        self.store = store
        self.client = client
        self.sender = AnswerSender(store: store, client: client)
        self.inbox = NoteInbox()
        self.relay = PhoneRelay(store: store.store, prefix: store.prefix)
    }

    /// At launch: the delegate first (iOS hands an action over only to a
    /// delegate set before launching ends), then the categories.
    func start(center: UNUserNotificationCenter = .current()) {
        center.delegate = self
        center.setNotificationCategories(NoteCategories.all())
    }

    /// Asks Apple for this app's push address when notifications are allowed
    /// (at every launch, as Apple asks: the address may change).
    func registerIfAllowed() async {
        let status = await UNUserNotificationCenter.current().notificationSettings().authorizationStatus
        guard status == .authorized || status == .provisional || status == .ephemeral else { return }
        await MainActor.run { UIApplication.shared.registerForRemoteNotifications() }
    }

    func deviceToken(_ token: Data) {
        Task { await relay.newDeviceToken(token.hex) }
    }

    // MARK: Answers

    func userNotificationCenter(_ center: UNUserNotificationCenter, didReceive response: UNNotificationResponse,
                                withCompletionHandler completionHandler: @escaping () -> Void) {
        let content = response.notification.request.content
        let info = content.userInfo["mf"] as? [String: String] ?? [:]
        switch response.actionIdentifier {
        case CardActions.yesID, CardActions.noID:
            let reply = (response as? UNTextInputNotificationResponse)?.userText
            guard let answer = NotificationAnswer(info: info, yes: response.actionIdentifier == CardActions.yesID,
                                                  reply: reply)
            else { completionHandler(); return }
            let id = response.notification.request.identifier
            Task {
                // The call finishes before iOS is told the action is done
                // (spike 2), and the notification says what came of it.
                let outcome = await sender.answer(answer)
                await show(outcome, replacing: id, original: content, info: info, center: center)
                completionHandler()
            }
        case UNNotificationDefaultActionIdentifier:
            if let pairing = info["pairing"] { open(pairing) }
            completionHandler()
        default:
            completionHandler()
        }
    }

    /// Replaces the notification with what came of the answer. It carries no
    /// answer buttons: a failed answer is answered again in the app.
    func show(_ outcome: AnswerOutcome, replacing id: String, original: UNNotificationContent,
              info: [String: String], center: UNUserNotificationCenter) async {
        let c = Self.outcomeContent(outcome, original: original, info: info)
        try? await center.add(UNNotificationRequest(identifier: id, content: c, trigger: nil))
    }

    static func outcomeContent(_ outcome: AnswerOutcome, original: UNNotificationContent,
                               info: [String: String]) -> UNMutableNotificationContent {
        let c = UNMutableNotificationContent()
        c.title = original.title
        c.subtitle = original.subtitle
        c.body = outcome.line
        c.threadIdentifier = original.threadIdentifier
        c.categoryIdentifier = ""
        var kept: [String: String] = [:]
        for k in ["pairing", "card", "computer", "session"] { kept[k] = info[k] }
        kept["outcome"] = outcome.wasSent ? "sent" : "not-sent"
        c.userInfo = ["mf": kept]
        if !outcome.wasSent { c.sound = .default }
        return c
    }

    func userNotificationCenter(_ center: UNUserNotificationCenter, willPresent notification: UNNotification,
                                withCompletionHandler completionHandler: @escaping (UNNotificationPresentationOptions) -> Void) {
        completionHandler([.banner, .list, .sound, .badge])
    }

    private func open(_ pairing: String) {
        if let openPairing { openPairing(pairing) } else { pendingOpen = pairing }
    }

    /// A tap that launched the app before the app model was ready.
    func takePendingOpen() -> String? { defer { pendingOpen = nil }; return pendingOpen }

    // MARK: Background `clear` (relay/CONTRACT.md §4.5)

    /// A background push: a `clear` names a card answered elsewhere, whose
    /// notification goes. Best effort; the app also prunes when it next
    /// fetches the cards (`prune`).
    func background(_ userInfo: [AnyHashable: Any], center: UNUserNotificationCenter = .current()) async -> Bool {
        guard userInfo["k"] as? String == "clear" else { return false }
        let opened = NoteOpener.open(userInfo, pairings: PushPairingRecord.all(store: store.store, prefix: store.prefix),
                                     inbox: inbox)
        guard let card = opened.card, let pairing = opened.pairing else { return opened.pairing != nil }
        await remove(center: center) { info in info["pairing"] == pairing && info["card"] == card.id }
        return true
    }

    /// Removes this computer's delivered notifications whose card is no longer
    /// waiting (the app just fetched the cards).
    func prune(pairing: String, waiting: Set<String>, center: UNUserNotificationCenter = .current()) async {
        await remove(center: center) { info in
            info["pairing"] == pairing && info["card"].map { !waiting.contains($0) } == true
        }
    }

    private func remove(center: UNUserNotificationCenter, where match: ([String: String]) -> Bool) async {
        let delivered = await center.deliveredNotifications()
        let ids = delivered.filter { n in
            (n.request.content.userInfo["mf"] as? [String: String]).map(match) ?? false
        }.map(\.request.identifier)
        if !ids.isEmpty { center.removeDeliveredNotifications(withIdentifiers: ids) }
    }
}
