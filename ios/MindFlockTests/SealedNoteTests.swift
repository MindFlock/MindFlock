import CryptoKit
import UserNotifications
import XCTest
@testable import MindFlock

/// Opening sealed notes (relay/CONTRACT.md §3) against `contract/vectors.toml`,
/// the phone's checks of §3.4, and what the notification shows.
final class SealedNoteTests: XCTestCase {
    // contract/vectors.toml
    static let aeadKey = Data(hex: "adad4e9d98856549a2d4723989a2baaaa776d44e686083688d2819d667bae19c")!
    static let blob = "AdAwnWnC+e4xq4xjchnTgfia6uH8m3LH5cNXoU2MIFXhKzLuQly1WcL/sVQ7le5c2hU6afvOV8J9W2fKlogGwooNTxU45qhSldOEZAJ8OYzAtex4aCTLbxGP0ZkUSolmJOCiCtvayF9Q0aoiQHV0fdgbsPZ6sjZ8wzhDoCyIxLohlf3g9Vjwl0Ug8TDgdt5Bwxgt1EctXnG7X+XUILr2kTzqq8CxlMdp+hT/F8gYiWh57pLfnuEt+n6KnDcJBk18PqGrgSb+c+X7E9WLPsYQFABbJ8sHwMJueUl+kmKg7pq3s/wEzHjJnHRzjg5HLdia3UMBpr9ixRKOBMvjlZcuHzvSj5zBMbd5zgGEpOSIUQ0fg6P1fltGkiWJDC1s"
    static let messageJSON = "{\"v\":3,\"mid\":\"00112233445566778899aabbccddeeff\",\"iat\":1767225600,\"exp\":1767312000,\"kind\":\"k-permission\",\"card\":{\"id\":\"c_example\",\"headline\":\"Example headline\"}}"
    static let stateBlob = "AW4dp77I5wsOZpS8nHIhHQR/prfnrfJJgNXEKeOx8WhBBZUCGtbEDUulTGT8hlJaWzDUlpqJ215ZcpDLvXd2JQ4DS412Lf/hNyv1SLbMWFIXe7jc2sjCDgguFjL6BBMULxBj6iP7i/5o/uymQ3cyFy6ykmbvhf2Q1M1mm6xF8im9OsKOMxup5nqAsDtLcQH5aAsr4SlBYvVTuolzCm6Qg5CVrsHB4KBxx0EirZZwx5TxilBxiFUxTsv/8WoQeoLHpFem/TmPvLgpChTUYSAcR6tvVIKgmGDxmIqqxBPhE22g/FXQVyIVQm8Tg4PEuuON5J+AGOqOPct/mKvrkCQUtddZkgGh5acHZh4ztjScR0HHPNDA7hVex280QHXl"
    static let attributesBlob = "AQyR2HCkIPlFrujqdl2TfWu2i+svOi5UORKhBSeb2RLUJ1Gco4Sq6yHM1W/uqjIfxx1cYFRUDqvn7azA/xWQD/dN1lKyhPKFm4OUUosmiEHAsFEqZkP+Yfsd60OPOlIJzrsFz/9MXy4iRx+D8uw2Uf4mFbs5VbCngP0Ia6INbskb2dtKktrtBWql3NhE36l8pnWqCss7byR7A+eFR+qtUKCqOfLXxuw4ACG50S5V1tbOYF7rL0HS/1yIbXKrvsQr2qxtQuTgTJDBQdX2QqMcJVctLlfUbJh0u0lAgpjQPd062t9naoFdrPOow/+eOBlFmrb0Xblcxi0WM9Oq+008LkprXzak2qNFJjq8bc+8BwySgqKzJHW9p4ulbG9n"
    static let activityID = "0123456789abcdef0123456789abcdef"
    /// iat of the vector messages.
    static let iat: TimeInterval = 1_767_225_600

    var folder: URL!

    override func setUp() {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent("notes-" + UUID().uuidString)
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    func inbox(at t: TimeInterval = SealedNoteTests.iat + 60) -> NoteInbox {
        NoteInbox(folder: folder, clock: { Date(timeIntervalSince1970: t) })
    }

    /// Seals like `e2e.seal`, for messages the vectors don't have.
    static func seal(_ message: [String: Any], kind: String, key: Data = aeadKey) throws -> String {
        let json = try JSONSerialization.data(withJSONObject: message, options: [.sortedKeys])
        var padded = Data([UInt8(json.count >> 8), UInt8(json.count & 0xff)]) + json
        // The smallest of the notification sizes that fits (§3.1).
        let size = try XCTUnwrap([256, 512, 1024, 2048].first { $0 >= padded.count })
        padded += Data(count: size - padded.count)
        let box = try AES.GCM.seal(padded, using: SymmetricKey(data: key), authenticating: SealedNote.aadNotify(kind))
        return (Data([0x01]) + box.combined!).base64EncodedString()
    }

    static func message(kind: String = "k-stop", mid: String = UUID().uuidString, iat: TimeInterval = iat,
                        card: [String: Any]? = nil) -> [String: Any] {
        ["v": 3, "mid": mid, "iat": Int(iat), "exp": Int(iat) + 86_400, "kind": kind,
         "card": card ?? ["id": "c_1", "session": ["title": "docs-refresh"], "headline": "Step 3 of 5 is done",
                          "look_at": ["text": "README.md"],
                          "yes": ["label": "All good", "op": "yes"],
                          "no": ["label": "Not quite…", "op": "no", "note_required": true]],
         "badge": 4, "thread": "docs-refresh"]
    }

    // MARK: The vectors

    func testTheVectorNoteOpensToItsMessage() throws {
        let m = try SealedNote.open(Self.blob, key: Self.aeadKey, aad: SealedNote.aadNotify("k-permission")).get()
        let want = try JSONSerialization.jsonObject(with: Data(Self.messageJSON.utf8)) as! [String: Any]
        XCTAssertEqual(m as NSDictionary, want as NSDictionary)
    }

    /// §3.2: a relay that moves a blob to another kind makes it fail to open.
    func testTheAADBindsTheKind() {
        XCTAssertEqual(SealedNote.open(Self.blob, key: Self.aeadKey, aad: SealedNote.aadNotify("k-stop")).failure, .cannotOpen)
        var wrong = Self.aeadKey; wrong[0] ^= 1
        XCTAssertEqual(SealedNote.open(Self.blob, key: wrong, aad: SealedNote.aadNotify("k-permission")).failure, .cannotOpen)
        XCTAssertEqual(SealedNote.open("not base64!", key: Self.aeadKey, aad: Data()).failure, .notABlob)
        var raw = Data(base64Encoded: Self.blob)!; raw[0] = 0x02
        XCTAssertEqual(SealedNote.open(raw.base64EncodedString(), key: Self.aeadKey,
                                       aad: SealedNote.aadNotify("k-permission")).failure, .notABlob)
    }

    /// The Live Activity vectors open with their own AADs (T-158 draws them;
    /// the opener is the same).
    func testTheActivityVectorsOpen() throws {
        let state = try SealedNote.open(Self.stateBlob, key: Self.aeadKey,
                                        aad: SealedNote.aadActivityState(Self.activityID)).get()
        XCTAssertEqual(state["seq"] as? Int, 1)
        XCTAssertNil(SealedNote.checkCommon(state, now: Int(Self.iat)))
        let attrs = try SealedNote.open(Self.attributesBlob, key: Self.aeadKey, aad: SealedNote.aadActivityAttributes).get()
        XCTAssertEqual(attrs["aid"] as? String, Self.activityID)
        XCTAssertEqual(SealedNote.open(Self.stateBlob, key: Self.aeadKey,
                                       aad: SealedNote.aadActivityState(String(repeating: "f", count: 32))).failure, .cannotOpen)
    }

    // MARK: §3.4

    func testTheVectorNotePassesTheChecksOnce() {
        let box = inbox()
        XCTAssertNotNil(try? box.openNotify(kind: "k-permission", blob: Self.blob, key: Self.aeadKey).get())
        XCTAssertEqual(box.openNotify(kind: "k-permission", blob: Self.blob, key: Self.aeadKey).failure, .seenBefore)
        // A new process (the extension starts afresh for every push) still knows it.
        XCTAssertEqual(inbox().openNotify(kind: "k-permission", blob: Self.blob, key: Self.aeadKey).failure, .seenBefore)
    }

    func testEveryCheck() throws {
        let box = inbox()
        func check(_ m: [String: Any], kind: String = "k-stop") throws -> SealedNote.Failure? {
            box.openNotify(kind: kind, blob: try Self.seal(m, kind: kind), key: Self.aeadKey).failure
        }
        for v in [2, 4, "3", true] as [Any] {
            var m = Self.message(); m["v"] = v
            XCTAssertEqual(try check(m), .otherVersion, "v=\(v)")
        }
        var m = Self.message(); m["mid"] = nil
        XCTAssertEqual(try check(m), .missingFields)
        XCTAssertEqual(try check(Self.message(iat: Self.iat + 60 + 301)), .fromTheFuture)
        XCTAssertNil(try check(Self.message(iat: Self.iat + 60 + 299)))
        m = Self.message(); m["exp"] = Int(Self.iat)
        XCTAssertEqual(try check(m), .expired)
        // kind must equal the push's k (sealed for k-stop, inside says k-review).
        XCTAssertEqual(try check(Self.message(kind: "k-review"), kind: "k-stop"), .otherKind)
    }

    func testSeenIdsAreForgottenAfterTheirExp() throws {
        let blob = try Self.seal(Self.message(mid: "m1"), kind: "k-stop")
        XCTAssertNotNil(try? inbox().openNotify(kind: "k-stop", blob: blob, key: Self.aeadKey).get())
        let ids = LockedFile<[String: Int]>(name: "seen-notes.json", folder: folder)
        XCTAssertEqual(ids.read()?.keys.sorted(), ["m1"])
        let other = try Self.seal(Self.message(mid: "m2", iat: Self.iat + 90_000), kind: "k-stop")
        _ = inbox(at: Self.iat + 90_060).openNotify(kind: "k-stop", blob: other, key: Self.aeadKey)
        XCTAssertEqual(ids.read()?.keys.sorted(), ["m2"], "m1's exp has passed")
    }

    // MARK: What the notification shows

    func record(_ id: String, _ name: String, key: Data = SealedNoteTests.aeadKey, canType: Bool = true) -> PushPairingRecord {
        PushPairingRecord(id: id, name: name, canType: canType,
                          keys: PushKeys(phonePrivate: Data(count: 32), computerPublic: Data(count: 32), aeadKey: key,
                                         senderToken: String(repeating: "a", count: 64)))
    }

    /// The note is tried with each pairing's key; the one that opens it names
    /// the computer.
    func testTheRightComputersKeyOpensIt() throws {
        let other = record("p-other", "mac-mini", key: Data(repeating: 3, count: 32))
        let mine = record("p-laptop", "studio-laptop")
        let push: [AnyHashable: Any] = ["aps": ["alert": ["title": "MindFlock", "body": "A session needs you"]],
                                        "k": "k-stop", "c": try Self.seal(Self.message(), kind: "k-stop")]
        let o = NoteOpener.open(push, pairings: [other, mine], inbox: inbox())
        XCTAssertEqual(o.pairing, "p-laptop")
        XCTAssertEqual(o.content.title, "docs-refresh")
        XCTAssertEqual(o.content.subtitle, "studio-laptop", "several computers: it says which")
        XCTAssertEqual(o.content.body, "Step 3 of 5 is done\nLook at: README.md")
        XCTAssertEqual(o.content.badge, 4)
        XCTAssertEqual(o.content.thread, "docs-refresh")
        XCTAssertEqual(o.content.actions, CardActions(yes: "All good", no: "Not quite…", noIsReply: true, yesNeedsUnlock: false))
        XCTAssertEqual(o.content.info["pairing"], "p-laptop")
        XCTAssertEqual(o.content.info["card"], "c_1")
        XCTAssertTrue(o.content.category.hasPrefix("k-stop."))
    }

    /// A note that cannot be opened says only that an agent needs you: no
    /// session, no headline, no buttons, nothing of the push kept.
    func testANoteThatCannotBeOpenedSaysOnlyThatAnAgentNeedsYou() throws {
        let stranger = record("p-x", "x", key: Data(repeating: 5, count: 32))
        let sealed = try Self.seal(Self.message(), kind: "k-stop")
        for push in [["k": "k-stop", "c": sealed], ["k": "k-stop", "c": "garbage"], ["k": "k-nope", "c": sealed],
                     ["c": sealed]] as [[AnyHashable: Any]] {
            let o = NoteOpener.open(push, pairings: [stranger], inbox: inbox())
            XCTAssertEqual(o.content, .fallback)
            XCTAssertEqual(o.content.body, "An agent needs you")
            XCTAssertEqual(o.content.category, "")
            XCTAssertTrue(o.content.info.isEmpty)
        }
        // Opened, but refused by a check (a replay): the fallback too.
        let mine = record("p-laptop", "studio-laptop")
        let push: [AnyHashable: Any] = ["k": "k-stop", "c": sealed]
        let box = inbox()
        XCTAssertEqual(NoteOpener.open(push, pairings: [mine], inbox: box).content.title, "docs-refresh")
        XCTAssertEqual(NoteOpener.open(push, pairings: [mine], inbox: box).content, .fallback)
    }

    /// The shown notification carries no secret and none of the push's blob.
    func testTheNotificationCarriesNoSecret() throws {
        let mine = record("p-laptop", "studio-laptop")
        let push: [AnyHashable: Any] = ["k": "k-stop", "c": try Self.seal(Self.message(), kind: "k-stop")]
        let o = NoteOpener.open(push, pairings: [mine], inbox: inbox())
        let out = UNMutableNotificationContent()
        out.userInfo = push
        NoteCategories.apply(o.content, to: out)
        XCTAssertNil(out.userInfo["c"])
        XCTAssertNil(out.userInfo["k"])
        let text = "\(out.userInfo) \(out.title) \(out.subtitle) \(out.body)"
        for secret in [mine.keys.senderToken, mine.keys.aeadKey.hex, mine.keys.aeadKey.base64EncodedString()] {
            XCTAssertFalse(text.contains(secret))
        }
        XCTAssertEqual(Set(o.content.info.keys), ["pairing", "card", "kind", "computer", "yes", "yesLabel", "no",
                                                  "noLabel", "session"])
    }

    // MARK: The buttons

    func card(_ kind: String, yes: [String: Any]? = ["label": "Sure, just this once", "op": "yes"],
              no: [String: Any]? = ["label": "No thanks…", "op": "no", "note_required": true],
              extra: [String: Any] = [:]) -> CardNote {
        var c: [String: Any] = ["id": "c", "headline": "h"]
        c["yes"] = yes
        c["no"] = no
        c.merge(extra) { _, n in n }
        return CardNote(message: ["kind": kind, "card": c])!
    }

    /// Yes on a permission, ship or push card (and one that spends money)
    /// asks for Face ID first; a stop card's Yes does not.
    func testYesNeedsFaceIDOnPermissionShipAndPushCards() {
        XCTAssertTrue(CardActions(card: card("k-permission"), canType: true).yesNeedsUnlock)
        XCTAssertTrue(CardActions(card: card("k-ship"), canType: true).yesNeedsUnlock)
        XCTAssertTrue(CardActions(card: card("k-review", yes: ["label": "Ship it", "op": "yes", "outward": true]),
                                  canType: true).yesNeedsUnlock)
        XCTAssertTrue(CardActions(card: card("k-review", extra: ["outward": true]), canType: true).yesNeedsUnlock)
        XCTAssertTrue(CardActions(card: card("k-paused", extra: ["careful": true]), canType: true).yesNeedsUnlock)
        XCTAssertFalse(CardActions(card: card("k-stop"), canType: true).yesNeedsUnlock)
        XCTAssertFalse(CardActions(card: card("k-review"), canType: true).yesNeedsUnlock)
        let cat = NoteCategories.category(id: "x", actions: CardActions(card: card("k-permission"), canType: true))
        XCTAssertEqual(cat.actions.first?.identifier, CardActions.yesID)
        XCTAssertTrue(cat.actions.first!.options.contains(.authenticationRequired))
        let stop = NoteCategories.category(id: "y", actions: CardActions(card: card("k-stop"), canType: true))
        XCTAssertFalse(stop.actions.first!.options.contains(.authenticationRequired))
    }

    /// Yes is a button; No is a reply field with the card's own No words; an
    /// answer-only phone and a No without a note get plain buttons; a choice
    /// card gets none.
    func testTheButtonsAreTheCardsOwnWords() throws {
        let a = CardActions(card: card("k-stop", yes: ["label": "All good"], no: ["label": "Not quite…"]), canType: true)
        let cat = NoteCategories.category(id: "k", actions: a)
        XCTAssertEqual(cat.actions.map(\.title), ["All good", "Not quite…"])
        let reply = try XCTUnwrap(cat.actions.last as? UNTextInputNotificationAction)
        XCTAssertEqual(reply.textInputButtonTitle, "Send")
        XCTAssertTrue(reply.options.isEmpty, "a reply needs no unlock and opens no app")
        XCTAssertFalse(CardActions(card: card("k-stop"), canType: false).noIsReply, "answer-only: no typing")
        let own = CardActions(card: card("k-account", yes: ["label": "Switch now"], no: ["label": "Not now", "note_required": false]),
                              canType: true)
        XCTAssertFalse(own.noIsReply)
        XCTAssertTrue(NoteCategories.category(id: "o", actions: own).actions.allSatisfy { !($0 is UNTextInputNotificationAction) })
        let choice = CardActions(card: card("k-question", extra: ["choice": ["options": [1, 2, 3]]]), canType: true)
        XCTAssertTrue(choice.isEmpty)
        XCTAssertEqual(choice.category(kind: "k-question"), "k-question")
    }

    /// One category per kind (§4.3), with no answer on it; each word set gets
    /// its own id.
    func testCategories() {
        let all = NoteCategories.all(folder: folder)
        for k in CardNote.alertKinds {
            XCTAssertEqual(all.first { $0.identifier == k }?.actions.count, 0, k)
        }
        let friendly = CardActions(yes: "All good", no: "Not quite…", noIsReply: true)
        let casual = CardActions(yes: "Nice", no: "Nah, redo it…", noIsReply: true)
        XCTAssertNotEqual(friendly.category(kind: "k-stop"), casual.category(kind: "k-stop"))
        XCTAssertEqual(friendly.category(kind: "k-stop"), friendly.category(kind: "k-stop"))
    }
}
