import Foundation
import UserNotifications

/// One paired computer as the notification code sees it: its name, whether
/// this phone may type to it, and its push keys. Read from the Keychain items
/// `ComputerStore` writes (`<app id>.computer`, `<app id>.push`).
struct PushPairingRecord {
    let id: String
    let name: String
    let canType: Bool
    let keys: PushKeys

    /// The few fields of the `Computer` record the extension needs.
    private struct Head: Decodable {
        let id: String
        let name: String
        let canType: Bool?
    }

    static func all(store: SecretStore, prefix: String = Shared.appID) -> [PushPairingRecord] {
        let ids = (try? store.accounts(service: prefix + ".push")) ?? []
        return ids.compactMap { id in
            guard let p = try? store.read(service: prefix + ".push", account: id),
                  let keys = try? JSONDecoder().decode(PushKeys.self, from: p),
                  let c = try? store.read(service: prefix + ".computer", account: id),
                  let head = try? JSONDecoder().decode(Head.self, from: c)
            else { return nil }
            return PushPairingRecord(id: head.id, name: head.name, canType: head.canType ?? true, keys: keys)
        }
    }
}

/// From the push as it arrives (`{"aps": …, "k": kind, "c": blob}`, the
/// relay's `/v1/send`) to what the phone shows.
enum NoteOpener {
    struct Opened {
        let content: NoteContent
        let card: CardNote?
        /// The pairing whose key opened it.
        let pairing: String?
        /// When the computer made it (`iat`), for the widgets' count.
        var at: Date?
    }

    /// The note is tried with each pairing's lock key (the push does not say
    /// which computer sent it; AES-GCM tells a wrong key from the right one).
    /// Anything that fails gives the fallback, which says only that an agent
    /// needs you.
    static func open(_ userInfo: [AnyHashable: Any], pairings: [PushPairingRecord], inbox: NoteInbox,
                     policy: LockScreenPolicy = LockScreenPolicy()) -> Opened {
        let none = Opened(content: .fallback, card: nil, pairing: nil)
        guard let kind = userInfo["k"] as? String, let blob = userInfo["c"] as? String,
              kind == "clear" || CardNote.isCardKind(kind)
        else { return none }
        for p in pairings {
            switch inbox.openNotify(kind: kind, blob: blob, key: p.keys.aeadKey) {
            case .failure(.cannotOpen):
                continue  // another computer's note
            case .failure:
                return none  // opened, but refused (§3.4): never try another key
            case .success(let m):
                let at = SealedNote.int(m["iat"]).map { Date(timeIntervalSince1970: TimeInterval($0)) }
                guard let card = CardNote(message: m) else {
                    // `clear` with an empty id (a proving clear): nothing to show.
                    return Opened(content: .fallback, card: nil, pairing: p.id, at: at)
                }
                var content = NoteContent(card: card, pairing: p.id, computerName: p.name,
                                          canType: p.canType, several: pairings.count > 1)
                if policy.choice == .onlyNeedsYou { content.hideNames() }
                return Opened(content: content, card: card, pairing: p.id, at: at)
            }
        }
        return none
    }
}

extension NoteOpener {
    /// A note's badge is the one count (SPEC §6.4): the widgets follow it
    /// within one push. True when the kept summary changed.
    @discardableResult
    static func keepCount(_ opened: Opened, store: SummaryStore = SummaryStore()) -> Bool {
        guard let badge = opened.card?.badge, let pairing = opened.pairing, let at = opened.at else { return false }
        return store.heard(count: badge, from: pairing, at: at)
    }
}

/// The notification categories (relay/CONTRACT.md §4.3: one per card kind,
/// with that id; the app registers them). A kind's own category carries no
/// answer (a note that could not be opened must not offer one); each set of
/// the card's own button words gets a category of its own
/// (`CardActions.category`), registered when first seen and remembered in
/// the app group so the app registers it again at every launch.
enum NoteCategories {
    static let known = LockedFile<[String: StoredActions]>(name: "categories.json")

    struct StoredActions: Codable, Equatable {
        var yes: String?
        var no: String?
        var reply: Bool
        var unlock: Bool
    }

    static func category(id: String, actions a: CardActions) -> UNNotificationCategory {
        var list: [UNNotificationAction] = []
        if a.opens {
            list.append(UNNotificationAction(identifier: CardActions.openID, title: CardActions.openWord,
                                             options: [.foreground]))
        }
        if let yes = a.yes {
            // `.authenticationRequired`: on a locked phone iOS asks for Face ID
            // (or the passcode) before the action runs.
            list.append(UNNotificationAction(identifier: CardActions.yesID, title: yes,
                                             options: a.yesNeedsUnlock ? [.authenticationRequired] : []))
        }
        if let no = a.no {
            if a.noIsReply {
                list.append(UNTextInputNotificationAction(identifier: CardActions.noID, title: no, options: [],
                                                          textInputButtonTitle: CardActions.sendWord,
                                                          textInputPlaceholder: CardActions.replyPlaceholder))
            } else {
                list.append(UNNotificationAction(identifier: CardActions.noID, title: no, options: []))
            }
        }
        return UNNotificationCategory(identifier: id, actions: list, intentIdentifiers: [],
                                      options: [.customDismissAction])
    }

    /// Every kind's bare category plus every word set seen before.
    static func all(folder: URL? = nil) -> Set<UNNotificationCategory> {
        var out = Set(CardNote.alertKinds.map { category(id: $0, actions: CardActions()) })
        out.insert(category(id: CardActions.openCategory, actions: CardActions(opens: true)))
        let stored = folder.map { LockedFile<[String: StoredActions]>(name: "categories.json", folder: $0) } ?? known
        for (id, s) in stored.read() ?? [:] {
            out.insert(category(id: id, actions: CardActions(yes: s.yes, no: s.no, noIsReply: s.reply,
                                                             yesNeedsUnlock: s.unlock)))
        }
        return out
    }

    /// Makes sure `content`'s category is registered before it is shown.
    static func ensure(_ content: NoteContent, center: UNUserNotificationCenter = .current()) async {
        if content.actions.opens {
            // One fixed category, nothing to remember: registered here when
            // the app has not run since it was installed.
            let current = await center.notificationCategories()
            guard !current.contains(where: { $0.identifier == CardActions.openCategory }) else { return }
            center.setNotificationCategories(current.union([category(id: CardActions.openCategory, actions: content.actions)]))
            _ = await center.notificationCategories()
            return
        }
        guard !content.actions.isEmpty else { return }
        let a = content.actions
        let stored = StoredActions(yes: a.yes, no: a.no, reply: a.noIsReply, unlock: a.yesNeedsUnlock)
        let isNew = known.update { (m: inout [String: StoredActions]?) -> Bool in
            var map = m ?? [:]
            defer { m = map }
            if map[content.category] == stored { return false }
            map[content.category] = stored
            return true
        }
        let current = await center.notificationCategories()
        if !isNew, current.contains(where: { $0.identifier == content.category }) { return }
        var next = current.filter { $0.identifier != content.category }
        next.insert(category(id: content.category, actions: a))
        center.setNotificationCategories(next)
        // Reading them back waits until iOS has them, so the buttons are there
        // when the notification shows.
        _ = await center.notificationCategories()
    }

    /// Removes the delivered notifications a quiet note takes the place of:
    /// the same card from the same computer (`NoteContent.replaces`).
    static func removeReplaced(by c: NoteContent, center: UNUserNotificationCenter = .current()) async {
        let delivered = await center.deliveredNotifications()
        let ids = replacedIDs(by: c, delivered: delivered.map {
            ($0.request.identifier, $0.request.content.userInfo["mf"] as? [String: String] ?? [:])
        })
        if !ids.isEmpty { center.removeDeliveredNotifications(withIdentifiers: ids) }
    }

    /// The identifiers of `delivered` (identifier, `userInfo["mf"]`) that `c` replaces.
    static func replacedIDs(by c: NoteContent, delivered: [(String, [String: String])]) -> [String] {
        delivered.filter { c.replaces($0.1) }.map(\.0)
    }

    /// The notification as iOS shows it.
    static func apply(_ c: NoteContent, to out: UNMutableNotificationContent) {
        out.title = c.title
        out.subtitle = c.subtitle
        out.body = c.body
        out.categoryIdentifier = c.category
        out.threadIdentifier = c.thread ?? ""
        if let badge = c.badge { out.badge = NSNumber(value: badge) }
        // Nothing of the push stays: no blob, no kind; only what an answer needs.
        out.userInfo = c.info.isEmpty ? [:] : ["mf": c.info]
    }
}
