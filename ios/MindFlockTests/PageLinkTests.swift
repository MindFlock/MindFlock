import XCTest
@testable import MindFlock

/// The `mindflock://` links into v1's phone page (w156): Home, one card in
/// Needs you, one project. Each opens a page path on the computer's `/m`.
final class PageLinkTests: XCTestCase {
    func path(_ s: String) -> String? { URL(string: s).flatMap(AppLink.parse)?.pagePath }

    func testHomeIsThePageWithNothingAfterIt() {
        // The page opens on Home only when the address names no other place.
        XCTAssertEqual(path("mindflock://home"), "/m")
        XCTAssertEqual(URL(string: "mindflock://home?computer=p1").flatMap(AppLink.parse), .home(computer: "p1"))
        XCTAssertNil(URL(string: "mindflock://home/extra").flatMap(AppLink.parse))
    }

    func testACardOpensByItsCardID() {
        XCTAssertEqual(path("mindflock://needs-you/c_fl.0a1b2c3d"), "/m#card=c_fl")
        XCTAssertEqual(path("mindflock://needs-you/c_1"), "/m#card=c_1")
        XCTAssertEqual(path("mindflock://needs-you"), "/m")
    }

    func testAProjectOpensItsPage() {
        XCTAssertEqual(path("mindflock://projects/pr_7"), "/m#projects/pr_7")
        XCTAssertEqual(path("mindflock://projects/pr%207?computer=p1"), "/m#projects/pr%207")
        XCTAssertEqual(URL(string: "mindflock://projects/pr_7?computer=p1").flatMap(AppLink.parse),
                       .project("pr_7", computer: "p1"))
        XCTAssertNil(URL(string: "mindflock://projects").flatMap(AppLink.parse))
        XCTAssertNil(URL(string: "mindflock://projects/a/b").flatMap(AppLink.parse))
    }

    /// A card link while the page shows: set in place, not loaded again.
    func testALinkMovesThePageShowingInPlace() {
        let laptop = Origin("https://studio-laptop.tail1234.ts.net")!
        let mini = Origin("https://mac-mini.tail1234.ts.net")!
        let page = URL(string: "https://studio-laptop.tail1234.ts.net/m?s=docs")
        XCTAssertEqual(WebShell.inPlaceFragment(showing: page, current: laptop, path: "/m#card=c_fl"), "#card=c_fl")
        XCTAssertEqual(WebShell.inPlaceFragment(showing: page, current: laptop, path: "/m#projects/pr_7"), "#projects/pr_7")
        XCTAssertNil(WebShell.inPlaceFragment(showing: page, current: laptop, path: "/m"), "Home: loaded")
        XCTAssertNil(WebShell.inPlaceFragment(showing: page, current: laptop, path: "/m?s=docs"), "a session: loaded")
        XCTAssertNil(WebShell.inPlaceFragment(showing: page, current: mini, path: "/m#card=c_fl"), "another computer")
        XCTAssertNil(WebShell.inPlaceFragment(showing: URL(string: "https://studio-laptop.tail1234.ts.net/pair"),
                                              current: laptop, path: "/m#card=c_fl"))
        XCTAssertNil(WebShell.inPlaceFragment(showing: nil, current: laptop, path: "/m#card=c_fl"))
    }
}
