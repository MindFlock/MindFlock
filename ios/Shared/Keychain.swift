import Foundation
import Security

/// Where the app keeps what it must not lose or leak. One protocol so the
/// pairing logic is tested against memory and the real Keychain alike.
protocol SecretStore {
    func read(service: String, account: String) throws -> Data?
    func write(_ data: Data, service: String, account: String) throws
    func delete(service: String, account: String) throws
    func accounts(service: String) throws -> [String]
}

struct KeychainError: Error, Equatable, CustomStringConvertible {
    let status: OSStatus
    var description: String { "Keychain error \(status)" }
}

/// The iOS Keychain, as generic passwords that are:
/// - **this device only** (`…ThisDeviceOnly`): never in iCloud Keychain, never
///   restored onto another phone from a backup;
/// - readable **after the first unlock** until restart, so a notification
///   action can answer while the phone is locked (notes/iphone-spikes.md,
///   spike 2);
/// - never synchronizable.
///
/// `accessGroup` is the app group both the app and its notification service
/// extension hold (`Shared.keychain`, T-157), so the extension reads the push
/// keys while the phone is locked (relay/CONTRACT.md §2.1). nil is the app's
/// default group (a build without the entitlement).
struct KeychainStore: SecretStore {
    var accessGroup: String?

    /// Whether this build may keep items in `group`: a test item is written
    /// and deleted (an unsigned build without the entitlement gets
    /// `errSecMissingEntitlement`).
    static func groupUsable(_ group: String) -> Bool {
        if let known = probed[group] { return known }
        let store = KeychainStore(accessGroup: group)
        let ok = (try? store.write(Data([1]), service: "MindFlock.probe", account: "probe")) != nil
        try? store.delete(service: "MindFlock.probe", account: "probe")
        probed[group] = ok
        return ok
    }
    nonisolated(unsafe) private static var probed: [String: Bool] = [:]

    static let accessible = kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly

    private func base(service: String, account: String?) -> [String: Any] {
        var q: [String: Any] = [
            kSecClass as String: kSecClassGenericPassword,
            kSecAttrService as String: service,
            kSecAttrSynchronizable as String: kCFBooleanFalse as Any,
            kSecUseDataProtectionKeychain as String: true,
        ]
        if let account { q[kSecAttrAccount as String] = account }
        if let accessGroup { q[kSecAttrAccessGroup as String] = accessGroup }
        return q
    }

    func read(service: String, account: String) throws -> Data? {
        var q = base(service: service, account: account)
        q[kSecReturnData as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: AnyObject?
        let status = SecItemCopyMatching(q as CFDictionary, &out)
        if status == errSecItemNotFound { return nil }
        guard status == errSecSuccess else { throw KeychainError(status: status) }
        return out as? Data
    }

    func write(_ data: Data, service: String, account: String) throws {
        let q = base(service: service, account: account)
        let update: [String: Any] = [
            kSecValueData as String: data,
            kSecAttrAccessible as String: Self.accessible,
        ]
        var status = SecItemUpdate(q as CFDictionary, update as CFDictionary)
        if status == errSecItemNotFound {
            var add = q
            add.merge(update) { _, new in new }
            status = SecItemAdd(add as CFDictionary, nil)
        }
        guard status == errSecSuccess else { throw KeychainError(status: status) }
    }

    func delete(service: String, account: String) throws {
        let status = SecItemDelete(base(service: service, account: account) as CFDictionary)
        guard status == errSecSuccess || status == errSecItemNotFound else { throw KeychainError(status: status) }
    }

    func accounts(service: String) throws -> [String] {
        var q = base(service: service, account: nil)
        q[kSecReturnAttributes as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitAll
        var out: AnyObject?
        let status = SecItemCopyMatching(q as CFDictionary, &out)
        if status == errSecItemNotFound { return [] }
        guard status == errSecSuccess else { throw KeychainError(status: status) }
        let items = out as? [[String: Any]] ?? []
        return items.compactMap { $0[kSecAttrAccount as String] as? String }.sorted()
    }

    /// The protection class an item was stored with (for the tests).
    func accessibility(service: String, account: String) -> String? {
        var q = base(service: service, account: account)
        q[kSecReturnAttributes as String] = true
        q[kSecMatchLimit as String] = kSecMatchLimitOne
        var out: AnyObject?
        guard SecItemCopyMatching(q as CFDictionary, &out) == errSecSuccess,
              let attrs = out as? [String: Any] else { return nil }
        return attrs[kSecAttrAccessible as String] as? String
    }
}

/// An in-memory store for tests and previews.
final class MemoryStore: SecretStore {
    private var items: [String: Data] = [:]
    private func key(_ s: String, _ a: String) -> String { s + "\u{0}" + a }
    func read(service: String, account: String) throws -> Data? { items[key(service, account)] }
    func write(_ data: Data, service: String, account: String) throws { items[key(service, account)] = data }
    func delete(service: String, account: String) throws { items[key(service, account)] = nil }
    func accounts(service: String) throws -> [String] {
        items.keys.compactMap { k in
            let parts = k.split(separator: "\u{0}", maxSplits: 1).map(String.init)
            return parts.count == 2 && parts[0] == service ? parts[1] : nil
        }.sorted()
    }
}
