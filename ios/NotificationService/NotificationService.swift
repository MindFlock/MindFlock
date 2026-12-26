import UserNotifications
import WidgetKit

/// Opens each sealed note the relay delivers (relay/CONTRACT.md §3) and shows
/// the card with its own answers. iOS starts this extension afresh for every
/// push with `mutable-content`; it reads the push keys from the Keychain
/// group it shares with the app (readable after the first unlock, so also
/// while the phone is locked) and the seen note ids from the app group.
///
/// A note that cannot be opened, or fails a check, says only that an agent
/// needs you, with no answer on it.
final class NotificationService: UNNotificationServiceExtension {
    private var handler: ((UNNotificationContent) -> Void)?
    private var best: UNMutableNotificationContent?

    override func didReceive(_ request: UNNotificationRequest,
                             withContentHandler contentHandler: @escaping (UNNotificationContent) -> Void) {
        handler = contentHandler
        let out = (request.content.mutableCopy() as? UNMutableNotificationContent) ?? UNMutableNotificationContent()
        // Until the note is open, the fallback is what shows if time runs out.
        NoteCategories.apply(.fallback, to: out)
        best = out
        let opened = NoteOpener.open(request.content.userInfo,
                                     pairings: PushPairingRecord.all(store: Shared.keychain),
                                     inbox: NoteInbox(), policy: LockScreenStore().policy)
        // The widgets' count follows the note's badge (T-158).
        if NoteOpener.keepCount(opened) { WidgetCenter.shared.reloadAllTimelines() }
        Task {
            await NoteCategories.ensure(opened.content)
            // A quiet note (§3.3) takes the place of the same card's
            // notification, with no sound and so no vibration.
            if opened.content.quiet { await NoteCategories.removeReplaced(by: opened.content) }
            let shown = UNMutableNotificationContent()
            shown.sound = opened.content.quiet ? nil : request.content.sound
            NoteCategories.apply(opened.content, to: shown)
            self.finish(shown)
        }
    }

    override func serviceExtensionTimeWillExpire() {
        if let best { finish(best) }
    }

    private func finish(_ content: UNNotificationContent) {
        guard let h = handler else { return }
        handler = nil
        h(content)
    }
}
