import XCTest
@testable import MindFlock

final class PairLinkTests: XCTestCase {
    let ticket = "AbCdEfGhIjKlMnOpQrStUvWxYz012345"
    let fp = "95a3ffd6e12dad10837598786e552c15"
    let secret = "8475fdc5150d575c54d3f971533bb73d682a0b85e43c3caff3aa6a2f4f79fa09"

    func parse(_ s: String, _ source: PairSource = .scan) -> Result<PairLink, PairLink.Failure> {
        PairLink.parse(s, source: source)
    }

    func testTheQRForm() throws {
        let link = try parse("https://ethan-laptop.tail1234.ts.net/pair#\(ticket).\(fp)").get()
        XCTAssertEqual(link.origin, Origin("https://ethan-laptop.tail1234.ts.net"))
        XCTAssertEqual(link.ticket, ticket)
        XCTAssertEqual(link.fingerprint, fp)
        XCTAssertNil(link.pushSecret)
    }

    func testPlainHTTPWithPortAndNoFingerprint() throws {
        let link = try parse("http://127.0.0.1:8765/pair#\(ticket)").get()
        XCTAssertEqual(link.origin.string, "http://127.0.0.1:8765")
        XCTAssertNil(link.fingerprint)
    }

    func testAPathPrefixAndSurroundingWhitespace() throws {
        let link = try parse("  https://host.example/mf/pair/#\(ticket).\(fp)\n").get()
        XCTAssertEqual(link.origin.string, "https://host.example")
    }

    func testThePushSecretIsKeptOnlyFromTheScanner() throws {
        let text = "https://ethan-laptop.tail1234.ts.net/pair#\(ticket).\(fp).\(secret)"
        XCTAssertEqual(try parse(text, .scan).get().pushSecret, Data(hex: secret))
        XCTAssertNil(try parse(text, .paste).get().pushSecret)
        XCTAssertNil(try parse(text, .link).get().pushSecret)
    }

    func testTheAppLinkFromThePairPage() throws {
        let origin = "https://ethan-laptop.tail1234.ts.net".addingPercentEncoding(withAllowedCharacters: .alphanumerics)!
        let link = try parse("mindflock://pair?origin=\(origin)#\(ticket).\(fp)", .link).get()
        XCTAssertEqual(link.origin, Origin("https://ethan-laptop.tail1234.ts.net"))
        XCTAssertEqual(link.fingerprint, fp)
        XCTAssertEqual(link.source, .link)
    }

    func testOldSharedTokenLinksAreRefused() {
        XCTAssertEqual(parse("http://100.101.102.103:8765/m?token=abc"), .failure(.sharedToken))
        XCTAssertEqual(parse("https://ethan-laptop.tail1234.ts.net/m#token=abc"), .failure(.sharedToken))
    }

    func testWhatIsNotAPairingCode() {
        for s in ["", "hello", "https://example.com/", "https://example.com/m", "ftp://x/pair#\(ticket)",
                  "mindflock://session/abc", "mindflock://pair#\(ticket)", "mindflock://pair?origin=nope#\(ticket)",
                  "https://a b/pair#\(ticket)"] {
            XCTAssertEqual(parse(s), .failure(.notALink), s)
        }
    }

    func testMalformedCodes() {
        for frag in ["", "short", "\(ticket).nothex", "\(ticket).\(fp.uppercased())", "\(ticket).\(fp).abc",
                     "\(ticket).\(fp).\(secret).extra", "bad!ticket!0123456789", ".\(fp)",
                     String(repeating: "a", count: 129)] {
            XCTAssertEqual(parse("https://h.ts.net/pair#\(frag)"), .failure(.badCode), frag)
        }
        XCTAssertEqual(parse("https://h.ts.net/pair"), .failure(.badCode))
    }

    func testNothingSecretInItsDescription() throws {
        let link = try parse("https://ethan-laptop.tail1234.ts.net/pair#\(ticket).\(fp).\(secret)").get()
        for text in [link.description, link.debugDescription, "\(link)", String(reflecting: link)] {
            XCTAssertFalse(text.contains(ticket), text)
            XCTAssertFalse(text.contains(secret), text)
        }
    }

    func testHex() {
        XCTAssertEqual(Data(hex: "00ff10"), Data([0, 255, 16]))
        XCTAssertNil(Data(hex: "0"))
        XCTAssertNil(Data(hex: "zz"))
        XCTAssertEqual(Data([1, 171]).hex, "01ab")
    }
}
