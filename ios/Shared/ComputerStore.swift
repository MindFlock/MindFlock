import Foundation

/// The paired computers, all in the Keychain (this device only). Three items
/// per computer, keyed by its id:
/// - `<prefix>.computer`: the `Computer` record as JSON (nothing secret, but
///   kept with the rest so a backup restored on another phone brings back
///   neither half);
/// - `<prefix>.credential`: the phone credential;
/// - `<prefix>.push`: the push keys, when notifications were set up.
///
/// Which computer is showing is not secret and lives in `UserDefaults`.
final class ComputerStore {
    let store: SecretStore
    let prefix: String
    private let defaults: UserDefaults
    private let currentKey: String

    init(store: SecretStore, prefix: String = Shared.appID,
         defaults: UserDefaults = .standard) {
        self.store = store
        self.prefix = prefix
        self.defaults = defaults
        self.currentKey = prefix + ".current"
    }

    private var computerService: String { prefix + ".computer" }
    private var credentialService: String { prefix + ".credential" }
    private var pushService: String { prefix + ".push" }

    private static let encoder: JSONEncoder = {
        let e = JSONEncoder()
        e.outputFormatting = [.sortedKeys]
        e.dateEncodingStrategy = .secondsSince1970
        return e
    }()

    private static let decoder: JSONDecoder = {
        let d = JSONDecoder()
        d.dateDecodingStrategy = .secondsSince1970
        return d
    }()

    /// Every computer whose record and credential are both present, oldest
    /// pairing first. A record without its credential is removed.
    func all() -> [Computer] {
        let ids = (try? store.accounts(service: computerService)) ?? []
        var out: [Computer] = []
        for id in ids {
            guard let data = try? store.read(service: computerService, account: id),
                  let c = try? Self.decoder.decode(Computer.self, from: data)
            else { continue }
            // Only a credential that is certainly gone drops the record: a
            // Keychain that can't be read yet (before the first unlock after a
            // restart) throws, and the computer is kept.
            do {
                if try store.read(service: credentialService, account: id) == nil {
                    remove(id: id)
                    continue
                }
            } catch {}
            out.append(c)
        }
        return out.sorted { $0.pairedAt < $1.pairedAt }
    }

    func secrets(for id: String) -> ComputerSecrets? {
        guard let raw = try? store.read(service: credentialService, account: id),
              let credential = String(data: raw, encoding: .utf8), !credential.isEmpty
        else { return nil }
        var push: PushKeys?
        if let p = try? store.read(service: pushService, account: id) {
            push = try? Self.decoder.decode(PushKeys.self, from: p)
        }
        return ComputerSecrets(credential: credential, push: push)
    }

    /// Saves a pairing: the secrets first, so a record never exists without them.
    func save(_ computer: Computer, secrets: ComputerSecrets) throws {
        try store.write(Data(secrets.credential.utf8), service: credentialService, account: computer.id)
        if let push = secrets.push {
            try store.write(try Self.encoder.encode(push), service: pushService, account: computer.id)
        } else {
            try store.delete(service: pushService, account: computer.id)
        }
        try update(computer)
    }

    /// Rewrites the record only (new addresses, a new name).
    func update(_ computer: Computer) throws {
        try store.write(try Self.encoder.encode(computer), service: computerService, account: computer.id)
    }

    /// Deletes everything this phone holds for one computer.
    func remove(id: String) {
        try? store.delete(service: credentialService, account: id)
        try? store.delete(service: pushService, account: id)
        try? store.delete(service: computerService, account: id)
        if currentID == id { currentID = nil }
    }

    /// A launch that finds no app-group state (a new install, or a reinstall:
    /// iOS keeps Keychain items and deletes the app group) deletes every
    /// pairing and push key left in the Keychain, but keeps the phone uid
    /// (relay/CONTRACT.md §2.9, `e2e.phone_first_launch`). No unregister is
    /// sent for them: the computer replaces the old pairing at the next one.
    func wipeForFirstLaunch() {
        for service in [computerService, credentialService, pushService] {
            for id in (try? store.accounts(service: service)) ?? [] {
                try? store.delete(service: service, account: id)
            }
        }
        currentID = nil
    }

    var currentID: String? {
        get { defaults.string(forKey: currentKey) }
        set { defaults.set(newValue, forKey: currentKey) }
    }
}
