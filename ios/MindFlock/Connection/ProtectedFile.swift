import Foundation

/// A small JSON file in the app's own Application Support folder with iOS
/// file protection (readable after the first unlock, so a held message can go
/// while the phone is locked). Holds the last-seen view and held Dispatch text
/// (research/round-5-iphone.md §5.6): never a sign-in, a key or terminal text.
/// Excluded from backups.
struct ProtectedFile<Value: Codable> {
    let url: URL

    init(name: String, folder: URL? = nil) {
        let base = folder ?? (FileManager.default.urls(for: .applicationSupportDirectory, in: .userDomainMask).first!)
            .appendingPathComponent("MindFlock", isDirectory: true)
        url = base.appendingPathComponent(name)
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

    func read() -> Value? {
        guard let data = try? Data(contentsOf: url) else { return nil }
        return try? Self.decoder.decode(Value.self, from: data)
    }

    /// Writes the whole file at once (a crash leaves the old file or the new
    /// one, never half of either).
    func write(_ value: Value) throws {
        let dir = url.deletingLastPathComponent()
        try FileManager.default.createDirectory(at: dir, withIntermediateDirectories: true)
        var d = dir
        var rv = URLResourceValues()
        rv.isExcludedFromBackup = true
        try? d.setResourceValues(rv)
        let data = try Self.encoder.encode(value)
        try data.write(to: url, options: [.atomic, .completeFileProtectionUntilFirstUserAuthentication])
    }

    func delete() { try? FileManager.default.removeItem(at: url) }
}
