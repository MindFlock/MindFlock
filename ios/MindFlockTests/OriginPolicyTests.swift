import XCTest
@testable import MindFlock

/// The origin allow-list: the web view loads paired computers' origins and
/// nothing else (T-155 acceptance line 2).
final class OriginPolicyTests: XCTestCase {
    let laptop = Origin("https://studio-laptop.tail1234.ts.net")!
    let mini = Origin("https://mac-mini.tail1234.ts.net")!
    lazy var allow = AllowList([laptop, mini])

    func decide(_ url: String, main: Bool = true, tapped: Bool = false) -> NavigationDecision {
        NavigationPolicy.decide(url: URL(string: url), isMainFrame: main, userTapped: tapped,
                                current: laptop, allow: allow)
    }

    /// The back swipe (w156): back through the computer's own pages, never
    /// to another computer or anywhere else.
    func testTheBackSwipeStaysOnTheComputerShowing() {
        func back(_ url: String) -> NavigationDecision {
            NavigationPolicy.decide(url: URL(string: url), isMainFrame: true, userTapped: false,
                                    current: laptop, allow: allow, backForward: true)
        }
        XCTAssertEqual(back("https://studio-laptop.tail1234.ts.net/m?s=docs"), .allow)
        XCTAssertEqual(back("https://mac-mini.tail1234.ts.net/m"), .refuse, "no switch by a swipe")
        XCTAssertEqual(back("https://example.com/"), .refuse)
        XCTAssertEqual(decide("https://mac-mini.tail1234.ts.net/m"), .switchComputer(mini), "a load still switches")
    }

    // MARK: Origin

    func testOriginNormalisesCaseAndDefaultPort() {
        XCTAssertEqual(Origin("HTTPS://Studio-Laptop.tail1234.TS.net:443"), laptop)
        XCTAssertEqual(Origin("http://127.0.0.1:80")?.string, "http://127.0.0.1")
        XCTAssertEqual(Origin("http://127.0.0.1:8765")?.string, "http://127.0.0.1:8765")
        XCTAssertEqual(Origin("http://[::1]:9000")?.string, "http://[::1]:9000")
        XCTAssertEqual(Origin("http://[::1]:9000")?.hostHeader, "[::1]:9000")
        XCTAssertEqual(laptop.hostHeader, "studio-laptop.tail1234.ts.net")
    }

    func testOriginRefusesWhatIsNotAnOrigin() {
        XCTAssertNil(Origin("ftp://example.com"))
        XCTAssertNil(Origin("mindflock://pair"))
        XCTAssertNil(Origin("https://user:pw@example.com"))
        XCTAssertNil(Origin("https://example.com/m"))
        XCTAssertNil(Origin("https://example.com/?a=1"))
        XCTAssertNil(Origin("https://example.com/#x"))
        XCTAssertNil(Origin("https://"))
        XCTAssertNil(Origin("javascript:alert(1)"))
    }

    func testOriginOfAURLIgnoresPathButNotUserInfo() {
        XCTAssertEqual(Origin(url: URL(string: "https://studio-laptop.tail1234.ts.net/m?x=1#y")!), laptop)
        XCTAssertNil(Origin(url: URL(string: "https://evil@studio-laptop.tail1234.ts.net/m")!))
    }

    func testLoopbackAndTailnet() {
        XCTAssertTrue(Origin("http://127.0.0.1:1")!.isLoopback)
        XCTAssertTrue(Origin("http://127.9.9.9")!.isLoopback)
        XCTAssertTrue(Origin("http://localhost:3")!.isLoopback)
        XCTAssertTrue(Origin("http://[::1]")!.isLoopback)
        XCTAssertFalse(Origin("http://127.0.0.1.evil.com")!.isLoopback)
        XCTAssertFalse(Origin("http://128.0.0.1")!.isLoopback)
        XCTAssertTrue(laptop.isTailnet)
        XCTAssertTrue(Origin("http://100.64.0.1:8765")!.isTailnet)
        XCTAssertTrue(Origin("http://100.127.255.255")!.isTailnet)
        XCTAssertFalse(Origin("http://100.128.0.1")!.isTailnet)
        XCTAssertFalse(Origin("https://ts.net.evil.com")!.isTailnet)
    }

    // MARK: Navigation

    func testTheComputerShowingLoads() {
        XCTAssertEqual(decide("https://studio-laptop.tail1234.ts.net/m"), .allow)
        XCTAssertEqual(decide("https://STUDIO-LAPTOP.tail1234.ts.net:443/m?layout=classic"), .allow)
        XCTAssertEqual(decide("https://studio-laptop.tail1234.ts.net/api/x", main: false), .allow)
    }

    func testAnotherPairedComputerSwitchesNatively() {
        XCTAssertEqual(decide("https://mac-mini.tail1234.ts.net/m"), .switchComputer(mini))
        // …but never inside a frame of the page.
        XCTAssertEqual(decide("https://mac-mini.tail1234.ts.net/m", main: false), .refuse)
    }

    func testAnyOtherOriginNeverLoads() {
        for url in ["https://example.com/", "http://studio-laptop.tail1234.ts.net/m",
                    "https://studio-laptop.tail1234.ts.net:8443/m", "https://evil.ts.net/m",
                    "http://127.0.0.1:8765/m", "https://studio-laptop.tail1234.ts.net.evil.com/m"] {
            XCTAssertEqual(decide(url), .refuse, url)
            XCTAssertEqual(decide(url, main: false), .refuse, url)
            XCTAssertEqual(decide(url, main: false, tapped: true), .refuse, url)
        }
    }

    func testATappedLinkElsewhereGoesToSafari() {
        let u = URL(string: "https://docs.example.com/page")!
        XCTAssertEqual(decide(u.absoluteString, tapped: true), .openInSafari(u))
    }

    func testCustomSchemesAndLocalDocumentsNeverLoad() {
        for url in ["mindflock://pair?origin=x#y", "tel:123", "mailto:a@b.c", "javascript:alert(1)",
                    "data:text/html,hi", "blob:https://studio-laptop.tail1234.ts.net/abc",
                    "file:///etc/passwd", "about:blank", "itms-apps://x"] {
            XCTAssertEqual(decide(url), .refuse, url)
            XCTAssertEqual(decide(url, tapped: true), .refuse, url)
        }
        XCTAssertEqual(NavigationPolicy.decide(url: nil, isMainFrame: true, userTapped: false,
                                               current: laptop, allow: allow), .refuse)
    }

    func testAnEmptyFrameIsAllowedButNotAnEmptyPage() {
        XCTAssertEqual(decide("about:blank", main: false), .allow)
        XCTAssertEqual(decide("about:srcdoc", main: false), .allow)
        XCTAssertEqual(decide("about:blank", main: true), .refuse)
    }

    func testNothingLoadsBeforeAComputerShows() {
        XCTAssertEqual(NavigationPolicy.decide(url: URL(string: "https://studio-laptop.tail1234.ts.net/m"),
                                               isMainFrame: true, userTapped: false,
                                               current: nil, allow: AllowList([])), .refuse)
    }

    func testResponsesMustComeFromTheComputerShowing() {
        XCTAssertTrue(NavigationPolicy.acceptsResponse(url: URL(string: "https://studio-laptop.tail1234.ts.net/m"),
                                                      isMainFrame: true, current: laptop))
        XCTAssertFalse(NavigationPolicy.acceptsResponse(url: URL(string: "https://example.com/"),
                                                       isMainFrame: true, current: laptop))
        XCTAssertFalse(NavigationPolicy.acceptsResponse(url: URL(string: "https://mac-mini.tail1234.ts.net/m"),
                                                       isMainFrame: false, current: laptop))
        XCTAssertFalse(NavigationPolicy.acceptsResponse(url: nil, isMainFrame: true, current: laptop))
    }

    // MARK: Content rules

    func testContentRulesBlockEverythingThenAllowEachOrigin() throws {
        let json = ContentRules.json(for: AllowList([laptop, Origin("http://127.0.0.1:8765")!]))
        let rules = try XCTUnwrap(try JSONSerialization.jsonObject(with: Data(json.utf8)) as? [[String: Any]])
        let first = try XCTUnwrap(rules.first)
        XCTAssertEqual((first["trigger"] as? [String: String])?["url-filter"], ".*")
        XCTAssertEqual((first["action"] as? [String: String])?["type"], "block")
        let allowed = rules.dropFirst().compactMap { ($0["trigger"] as? [String: String])?["url-filter"] }
        XCTAssertTrue(allowed.contains("^https://studio-laptop\\.tail1234\\.ts\\.net/"))
        XCTAssertTrue(allowed.contains("^https://studio-laptop\\.tail1234\\.ts\\.net:443/"))
        XCTAssertTrue(allowed.contains("^wss://studio-laptop\\.tail1234\\.ts\\.net/"))
        XCTAssertTrue(allowed.contains("^http://127\\.0\\.0\\.1:8765/"))
        XCTAssertTrue(allowed.contains("^ws://127\\.0\\.0\\.1:8765/"))
        XCTAssertFalse(allowed.contains("^http://127\\.0\\.0\\.1/"))
        for rule in rules.dropFirst() {
            XCTAssertEqual((rule["action"] as? [String: String])?["type"], "ignore-previous-rules")
        }
        // Every allow filter is anchored and ends at the host's slash, so
        // "studio-laptop.tail1234.ts.net.evil.com" matches none of them.
        for f in allowed where f.hasPrefix("^http") || f.hasPrefix("^ws") { XCTAssertTrue(f.hasSuffix("/"), f) }
    }

    func testContentRuleEscaping() {
        XCTAssertEqual(ContentRules.escape("a.b*c+d?e[f]"), "a\\.b\\*c\\+d\\?e\\[f\\]")
        XCTAssertEqual(ContentRules.filters(for: Origin("http://[::1]:9")!), ["^http://\\[::1\\]:9/", "^ws://\\[::1\\]:9/"])
    }
}
