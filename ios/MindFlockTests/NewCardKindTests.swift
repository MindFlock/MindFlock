import UserNotifications
import XCTest
@testable import MindFlock

/// A card kind or field this build doesn't know never breaks a native screen
/// (w156): an unknown kind shows its headline and "Open in MindFlock", never
/// an answer; v1's new card fields (`project`, `if_no_answer`,
/// `project_offer`, `after`, a question's `steps`) are read past. Tested with
/// `finish_line`, the kind v1 is adding.
final class NewCardKindTests: XCTestCase {
    var folder: URL!

    override func setUp() {
        folder = FileManager.default.temporaryDirectory.appendingPathComponent("kinds-" + UUID().uuidString)
    }

    override func tearDown() { try? FileManager.default.removeItem(at: folder) }

    func inbox() -> NoteInbox {
        NoteInbox(folder: folder, clock: { Date(timeIntervalSince1970: SealedNoteTests.iat + 60) })
    }

    func record(_ id: String = "p-laptop", _ name: String = "studio-laptop") -> PushPairingRecord {
        PushPairingRecord(id: id, name: name, canType: true,
                          keys: PushKeys(phonePrivate: Data(count: 32), computerPublic: Data(count: 32),
                                         aeadKey: SealedNoteTests.aeadKey, senderToken: String(repeating: "a", count: 64)))
    }

    func open(_ card: [String: Any], kind: String) throws -> NoteOpener.Opened {
        let m = SealedNoteTests.message(kind: kind, card: card)
        let push: [AnyHashable: Any] = ["k": kind, "c": try SealedNoteTests.seal(m, kind: kind)]
        return NoteOpener.open(push, pairings: [record()], inbox: inbox())
    }

    /// v1's new fields, all of them on one card.
    static let newFields: [String: Any] = [
        "project": ["id": "pr_7", "name": "Checkout v2"],
        "if_no_answer": ["after_s": 3600, "then": "keep_waiting"],
        "project_offer": ["name": "Checkout v2", "start": "What will be true"],
        "after": ["card": "c_0"],
        "steps": [["id": "q1", "question": "Which one?", "options": ["A", "B"]]],
    ]

    static func finishLine() -> [String: Any] {
        var c: [String: Any] = ["id": "c_fl.0a1b2c3d", "kind": "finish_line",
                                "session": ["title": "checkout-v2"],
                                "headline": "What will be true when Checkout v2 is done?",
                                "yes": ["label": "Say it", "op": "yes"], "no": ["label": "Later", "op": "no"]]
        c.merge(newFields) { a, _ in a }
        return c
    }

    func testAFinishLineNoteShowsItsHeadlineAndOnlyOpens() throws {
        for kind in ["k-finish", "k-finish_line"] {
            let o = try open(Self.finishLine(), kind: kind)
            XCTAssertEqual(o.pairing, "p-laptop", kind)
            XCTAssertEqual(o.content.title, "checkout-v2")
            XCTAssertEqual(o.content.body, "What will be true when Checkout v2 is done?")
            XCTAssertNil(o.content.actions.yes, "an unknown kind is never answered from the notification")
            XCTAssertNil(o.content.actions.no)
            XCTAssertTrue(o.content.actions.opens)
            XCTAssertEqual(o.content.category, CardActions.openCategory)
            XCTAssertEqual(o.content.info["card"], "c_fl.0a1b2c3d", "a tap opens the card")
            XCTAssertNil(o.content.info["yes"])
            XCTAssertNil(NotificationAnswer(info: o.content.info, yes: true, reply: nil), "no answer can be made from it")
            XCTAssertNil(NotificationAnswer(info: o.content.info, yes: false, reply: "x"))
            let link = try XCTUnwrap(NotificationHub.cardLink(card: try XCTUnwrap(o.content.info["card"]), pairing: "p-laptop"))
            XCTAssertEqual(AppLink.parse(link)?.pagePath, "/m#card=c_fl")
        }
    }

    func testTheOpenCategoryHasOneButtonThatOpensTheApp() throws {
        let all = NoteCategories.all(folder: folder)
        let cat = try XCTUnwrap(all.first { $0.identifier == CardActions.openCategory })
        XCTAssertEqual(cat.actions.map(\.title), ["Open in MindFlock"])
        XCTAssertEqual(cat.actions.first?.identifier, CardActions.openID)
        XCTAssertTrue(cat.actions.first?.options.contains(.foreground) == true)
        XCTAssertFalse(cat.actions.first?.options.contains(.authenticationRequired) == true)
    }

    func testAnUnknownKindWithNoHeadlineSaysAnAgentNeedsYou() throws {
        let o = try open(["id": "c_x", "kind": "finish_line"], kind: "k-finish")
        XCTAssertEqual(o.content.title, "MindFlock")
        XCTAssertEqual(o.content.body, "An agent needs you")
        XCTAssertTrue(o.content.actions.opens)
    }

    func testOnlyAKindInTheCardSpellingIsOpened() throws {
        for bad in ["finish_line", "k-", "k-Finish", "k-finish line", "k-" + String(repeating: "a", count: 40), "x-stop"] {
            XCTAssertFalse(CardNote.isCardKind(bad), bad)
            let o = try open(Self.finishLine(), kind: bad)
            XCTAssertEqual(o.content, .fallback, bad)
        }
        for k in CardNote.alertKinds { XCTAssertTrue(CardNote.isCardKind(k), k) }
    }

    /// A known kind carrying v1's new fields reads as before: the fields
    /// are passed over, the buttons stay.
    func testAKnownCardWithTheNewFieldsKeepsItsButtons() throws {
        var card: [String: Any] = ["id": "c_1", "session": ["title": "docs-refresh"], "headline": "Step 3 of 5 is done",
                                   "yes": ["label": "All good", "op": "yes"],
                                   "no": ["label": "Not quite…", "op": "no", "note_required": true]]
        card.merge(Self.newFields) { a, _ in a }
        let o = try open(card, kind: "k-stop")
        XCTAssertEqual(o.content.body, "Step 3 of 5 is done")
        XCTAssertEqual(o.content.actions, CardActions(yes: "All good", no: "Not quite…", noIsReply: true))
        XCTAssertFalse(o.content.actions.opens)
        // A question in steps (one id for the whole question) is a choice:
        // no buttons, a tap opens it.
        let q = try open(["id": "c_q", "headline": "Two questions", "choice": ["steps": card["steps"]!],
                          "yes": ["label": "Yes"], "no": ["label": "No"]], kind: "k-question")
        XCTAssertTrue(q.content.actions.isEmpty)
        XCTAssertFalse(q.content.actions.opens)
        XCTAssertEqual(q.content.info["card"], "c_q")
    }

    /// The last-seen view and the widgets' summary take a finish_line card.
    func testTheLastSeenViewAndTheSummaryTakeAFinishLineCard() throws {
        var card = Self.finishLine()
        card["id"] = "c_fl"
        let snap = try XCTUnwrap(FlockSnapshot.from(
            instances: [["title": "checkout-v2", "activity": "idle"]],
            decisions: ["count": 1, "parts": "1 to answer", "cards": [card]],
            computerID: "p-laptop", computerName: "studio-laptop", at: Date()))
        XCTAssertEqual(snap.first, "checkout-v2: What will be true when Checkout v2 is done?")
        XCTAssertEqual(snap.needYou, 1)
        XCTAssertTrue(snap.rows.first?.asks == true)
        let s = try XCTUnwrap(FlockSummary.parse(
            ["v": 1, "count": 1, "counts": ["needs": 1],
             "top": ["id": "c_fl", "kind": "finish_line", "headline": "What will be true?", "project": "pr_7"],
             "computer": ["name": "studio-laptop"], "computers": [["name": "mac-mini", "state": "asleep"]]],
            computerID: "p-laptop", fallbackName: "laptop"))
        XCTAssertEqual(s.top?.kind, "finish_line")
        XCTAssertEqual(s.top?.headline, "What will be true?")
        XCTAssertEqual(s.computers.first?.name, "mac-mini")
        XCTAssertNil(s.computers.first?.state, "a state this build doesn't know is no state")
    }
}
