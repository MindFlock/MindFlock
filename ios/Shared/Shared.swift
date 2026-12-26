import Foundation

/// What the app and its notification service extension share (T-157). Both
/// compile this folder, so both name the same Keychain items and the same app
/// group files.
///
/// The ids come from each target's Info.plist (`MFAppBundleID`, set from
/// `MF_BUNDLE_ID` in Config/MindFlock.xcconfig), never from the running
/// bundle: the extension's own bundle id differs from the app's.
enum Shared {
    /// The app's bundle id: the prefix of every Keychain service name.
    static var appID: String {
        (Bundle.main.object(forInfoDictionaryKey: "MFAppBundleID") as? String)
            .flatMap { $0.isEmpty || $0.hasPrefix("$(") ? nil : $0 }
            ?? Bundle.main.bundleIdentifier ?? "MindFlock"
    }

    /// The app group (`group.<app id>`): the seen note ids, the relay's
    /// per-pairing state, the answers already sent (relay/CONTRACT.md §3.4,
    /// §4.1, §4.2). Also the Keychain access group both targets share
    /// (§2.1, §2.9): an app group id is a valid access group, and needs no
    /// team prefix.
    static var group: String { "group." + appID }

    /// The app group's folder, or nil when this build has no app group
    /// (an unsigned simulator build without the entitlement, a unit test).
    static var groupFolder: URL? {
        FileManager.default.containerURL(forSecurityApplicationGroupIdentifier: group)
    }

    /// Where shared files live: the app group's folder, else the app's own
    /// Application Support folder (then the extension cannot see them, and
    /// notes are opened only by the app).
    static func folder(_ override: URL? = nil) -> URL {
        let base = override ?? groupFolder
            ?? FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!
        let dir = base.appendingPathComponent("MindFlock", isDirectory: true)
        try? FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        return dir
    }

    /// The Keychain both targets read: the shared access group when this
    /// build may use it, else the app's default group.
    static var keychain: KeychainStore {
        KeychainStore(accessGroup: KeychainStore.groupUsable(group) ? group : nil)
    }
}

/// A JSON value in one shared file, read and written under an exclusive lock
/// (`flock`): the app and the extension are separate processes, and a
/// notification service extension starts afresh for every push.
struct LockedFile<Value: Codable> {
    let url: URL

    init(name: String, folder: URL? = nil) {
        url = Shared.folder(folder).appendingPathComponent(name)
    }

    private static var encoder: JSONEncoder {
        let e = JSONEncoder()
        e.outputFormatting = [.sortedKeys]
        e.dateEncodingStrategy = .secondsSince1970
        return e
    }

    private static var decoder: JSONDecoder {
        let d = JSONDecoder()
        d.dateDecodingStrategy = .secondsSince1970
        return d
    }

    /// Whether the file exists at all (a launch that finds none is a first
    /// launch, §2.9).
    var exists: Bool { FileManager.default.fileExists(atPath: url.path) }

    func read() -> Value? {
        withLock { readUnlocked() }
    }

    /// Reads, changes and writes back under one lock; returns what `change`
    /// returns. `change` sees nil when the file is missing or unreadable.
    @discardableResult
    func update<R>(_ change: (inout Value?) -> R) -> R {
        withLock {
            var value = readUnlocked()
            let out = change(&value)
            if let value, let data = try? Self.encoder.encode(value) {
                try? data.write(to: url, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
                var u = url
                var rv = URLResourceValues()
                rv.isExcludedFromBackup = true
                try? u.setResourceValues(rv)
            } else if value == nil {
                try? FileManager.default.removeItem(at: url)
            }
            return out
        }
    }

    func write(_ value: Value) { update { $0 = value } }
    func delete() { update { (v: inout Value?) in v = nil } }

    private func readUnlocked() -> Value? {
        guard let data = try? Data(contentsOf: url) else { return nil }
        return try? Self.decoder.decode(Value.self, from: data)
    }

    private func withLock<R>(_ body: () -> R) -> R {
        let lockPath = url.path + ".lock"
        let fd = open(lockPath, O_CREAT | O_RDWR, 0o600)
        guard fd >= 0 else { return body() }
        defer { close(fd) }
        flock(fd, LOCK_EX)
        defer { flock(fd, LOCK_UN) }
        return body()
    }
}
