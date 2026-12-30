import XCTest
@testable import MindFlock

/// After a stall the page the app holds goes back on screen, or is loaded
/// afresh (w156): the person's card and typed words survive a short one.
final class StallPolicyTests: XCTestCase {
    private let laptop = Origin("https://studio-laptop.tail1234.ts.net")!
    private let other = Origin("https://studio-laptop.local:8443")!

    func testAShortStallPutsTheLivePageBack() {
        for s in [0.0, 10, 30, 120] {
            XCTAssertTrue(StallPolicy.resumes(held: laptop, answering: laptop, stalledFor: s, pageAlive: true), "\(s) s")
        }
    }

    func testADeadPageIsLoadedAgain() {
        XCTAssertFalse(StallPolicy.resumes(held: laptop, answering: laptop, stalledFor: 15, pageAlive: false))
    }

    func testAnotherAddressIsLoadedAgain() {
        XCTAssertFalse(StallPolicy.resumes(held: laptop, answering: other, stalledFor: 15, pageAlive: true))
        XCTAssertFalse(StallPolicy.resumes(held: nil, answering: laptop, stalledFor: 15, pageAlive: true))
    }

    func testAStallPastTwoMinutesIsLoadedAgain() {
        XCTAssertFalse(StallPolicy.resumes(held: laptop, answering: laptop, stalledFor: 121, pageAlive: true))
    }

    func testNoStallMeansNothingHeld() {
        // Can't reach from a page that never loaded (no takeover): load it.
        XCTAssertFalse(StallPolicy.resumes(held: laptop, answering: laptop, stalledFor: nil, pageAlive: true))
        XCTAssertFalse(StallPolicy.resumes(held: laptop, answering: laptop, stalledFor: -1, pageAlive: true))
    }

    func testThePageIsAliveWhenItHasItsObject() {
        XCTAssertTrue(StallPolicy.alive("object"))
        XCTAssertTrue(StallPolicy.alive("function"))
        XCTAssertFalse(StallPolicy.alive("undefined"))
        XCTAssertFalse(StallPolicy.alive(nil))
        XCTAssertFalse(StallPolicy.alive(1))
    }
}
