import Security
import XCTest
@testable import MindFlock

/// The real iOS Keychain (in the simulator) and the computer store on top.
final class KeychainStoreTests: XCTestCase {
    let service = "ai.mindflock.app.tests." + UUID().uuidString
    let keychain = KeychainStore()

    override func tearDown() {
        for a in (try? keychain.accounts(service: service)) ?? [] {
            try? keychain.delete(service: service, account: a)
        }
    }

    func testWriteReadUpdateDelete() throws {
        XCTAssertNil(try keychain.read(service: service, account: "a"))
        try keychain.write(Data("one".utf8), service: service, account: "a")
        XCTAssertEqual(try keychain.read(service: service, account: "a"), Data("one".utf8))
        try keychain.write(Data("two".utf8), service: service, account: "a")
        XCTAssertEqual(try keychain.read(service: service, account: "a"), Data("two".utf8))
        try keychain.write(Data("b".utf8), service: service, account: "b")
        XCTAssertEqual(try keychain.accounts(service: service), ["a", "b"])
        try keychain.delete(service: service, account: "a")
        XCTAssertNil(try keychain.read(service: service, account: "a"))
        XCTAssertEqual(try keychain.accounts(service: service), ["b"])
        try keychain.delete(service: service, account: "never-there")
    }

    /// This device only, readable after the first unlock (so a notification
    /// action can answer while locked), never synchronised.
    func testItemsAreThisDeviceOnlyAfterFirstUnlock() throws {
        try keychain.write(Data("x".utf8), service: service, account: "p")
        XCTAssertEqual(keychain.accessibility(service: service, account: "p"),
                       kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly as String)
        // Updating keeps the class.
        try keychain.write(Data("y".utf8), service: service, account: "p")
        XCTAssertEqual(keychain.accessibility(service: service, account: "p"),
                       kSecAttrAccessibleAfterFirstUnlockThisDeviceOnly as String)
        // And it is not a synchronizable item: a query for those finds nothing.
        let q: [String: Any] = [kSecClass as String: kSecClassGenericPassword, kSecAttrService as String: service,
                                kSecAttrSynchronizable as String: kCFBooleanTrue as Any,
                                kSecReturnData as String: true]
        var out: AnyObject?
        XCTAssertEqual(SecItemCopyMatching(q as CFDictionary, &out), errSecItemNotFound)
    }

    func computer(_ id: String, at t: TimeInterval = 1) -> Computer {
        Computer(id: id, name: "studio-laptop", phoneID: "ph_" + id, phoneName: "iPhone",
                 pairedOrigin: Origin("https://studio-laptop.tail1234.ts.net")!,
                 httpsOrigins: [Origin("https://studio-laptop.tail1234.ts.net")!], plainOrigins: [],
                 fingerprint: "95a3ffd6e12dad10837598786e552c15", identityKey: nil, tlsKeySHA256: nil,
                 cookieName: "mf_auth_0123456789ab", canType: true, push: .off("why"),
                 pairedAt: Date(timeIntervalSince1970: t))
    }

    func store(_ s: SecretStore) -> ComputerStore {
        let d = UserDefaults(suiteName: service)!
        d.removePersistentDomain(forName: service)
        return ComputerStore(store: s, prefix: service, defaults: d)
    }

    func testTheComputerStoreInTheRealKeychain() throws {
        try roundTrip(store(keychain))
    }

    func testTheComputerStoreInMemory() throws {
        try roundTrip(store(MemoryStore()))
    }

    func roundTrip(_ s: ComputerStore) throws {
        XCTAssertEqual(s.all(), [])
        let keys = PushKeys(phonePrivate: Data(repeating: 1, count: 32), computerPublic: Data(repeating: 2, count: 32),
                            aeadKey: Data(repeating: 3, count: 32), senderToken: String(repeating: "ab", count: 32))
        try s.save(computer("b", at: 2), secrets: ComputerSecrets(credential: "cred-b", push: keys))
        try s.save(computer("a", at: 1), secrets: ComputerSecrets(credential: "cred-a", push: nil))
        XCTAssertEqual(s.all().map(\.id), ["a", "b"], "oldest pairing first")
        XCTAssertEqual(s.secrets(for: "a"), ComputerSecrets(credential: "cred-a", push: nil))
        XCTAssertEqual(s.secrets(for: "b")?.push, keys)
        var b = computer("b", at: 2)
        b.name = "renamed"
        try s.update(b)
        XCTAssertEqual(s.all().last?.name, "renamed")
        XCTAssertEqual(s.secrets(for: "b")?.credential, "cred-b", "updating the record keeps the secrets")
        s.currentID = "b"
        s.remove(id: "b")
        XCTAssertNil(s.secrets(for: "b"))
        XCTAssertEqual(s.all().map(\.id), ["a"])
        XCTAssertNil(s.currentID, "removing the computer showing forgets it")
        // A record whose credential is gone is dropped.
        try s.store.delete(service: s.prefix + ".credential", account: "a")
        XCTAssertEqual(s.all(), [])
        XCTAssertNil(try s.store.read(service: s.prefix + ".computer", account: "a"))
        // Saving without push keys deletes old ones.
        try s.save(computer("c"), secrets: ComputerSecrets(credential: "c", push: keys))
        try s.save(computer("c"), secrets: ComputerSecrets(credential: "c", push: nil))
        XCTAssertNil(s.secrets(for: "c")?.push)
    }

    func testTheRecordHoldsNothingSecret() throws {
        let mem = MemoryStore()
        let s = store(mem)
        try s.save(computer("a"), secrets: ComputerSecrets(credential: "very-secret-cred", push: nil))
        let record = String(decoding: try XCTUnwrap(mem.read(service: s.prefix + ".computer", account: "a")), as: UTF8.self)
        XCTAssertFalse(record.contains("very-secret-cred"))
    }

    func testSecretsNeverPrint() {
        let s = ComputerSecrets(credential: "very-secret-cred", push: nil)
        XCTAssertFalse("\(s)".contains("very-secret-cred"))
        XCTAssertFalse(String(reflecting: s).contains("very-secret-cred"))
    }
}
