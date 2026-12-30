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
        let link = try parse("https://studio-laptop.tail1234.ts.net/pair#\(ticket).\(fp)").get()
        XCTAssertEqual(link.origin, Origin("https://studio-laptop.tail1234.ts.net"))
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

    /// relay/CONTRACT.md §2.6.1 and §2.6.6: only a code read from the QR
    /// sets up push. A pasted or opened https link drops the secret.
    func testThePushSecretIsKeptOnlyFromTheQR() throws {
        let text = "https://studio-laptop.tail1234.ts.net/pair#\(ticket).\(fp).\(secret)"
        XCTAssertEqual(try parse(text, .scan).get().pushSecret?.data, Data(hex: secret))
        XCTAssertNil(try parse(text, .paste).get().pushSecret)
        XCTAssertNil(try parse(text, .link).get().pushSecret)
    }

    /// No third part: pair without push (the link is still a pairing code).
    func testNoThirdPartIsAPairingWithoutPush() throws {
        let link = try parse("https://studio-laptop.tail1234.ts.net/pair#\(ticket).\(fp)", .scan).get()
        XCTAssertNil(link.pushSecret)
        XCTAssertEqual(link.fingerprint, fp)
        XCTAssertNil(try parse("https://studio-laptop.tail1234.ts.net/pair#\(ticket)", .scan).get().pushSecret)
    }

    /// A malformed third part, or one without a fingerprint before it, is not
    /// a pairing code: nothing is paired.
    func testAMalformedThirdPartIsAnInvalidCode() {
        for third in [secret.uppercased(), String(secret.dropLast()), secret + "0", "", String(repeating: "g", count: 64)] {
            XCTAssertEqual(parse("https://h.ts.net/pair#\(ticket).\(fp).\(third)", .scan), .failure(.badCode), third)
        }
        XCTAssertEqual(parse("https://h.ts.net/pair#\(ticket)..\(secret)", .scan), .failure(.badCode))
    }

    /// The computer's /pair page hands the Camera's scan to the app; over
    /// https (TLS that ends on the computer, D52) it carries the secret.
    func testTheAppLinkFromThePairPage() throws {
        let origin = "https://studio-laptop.tail1234.ts.net".addingPercentEncoding(withAllowedCharacters: .alphanumerics)!
        let link = try parse("mindflock://pair?origin=\(origin)#\(ticket).\(fp)", .link).get()
        XCTAssertEqual(link.origin, Origin("https://studio-laptop.tail1234.ts.net"))
        XCTAssertEqual(link.fingerprint, fp)
        XCTAssertEqual(link.source, .link)
        XCTAssertNil(link.pushSecret)
        let withPush = try parse("mindflock://pair?origin=\(origin)#\(ticket).\(fp).\(secret)", .link).get()
        XCTAssertEqual(withPush.pushSecret?.data, Data(hex: secret))
        let plain = "http://100.101.102.103:8765".addingPercentEncoding(withAllowedCharacters: .alphanumerics)!
        XCTAssertNil(try parse("mindflock://pair?origin=\(plain)#\(ticket).\(fp).\(secret)", .link).get().pushSecret,
                     "never from a plain-http page")
    }

    func testOldSharedTokenLinksAreRefused() {
        XCTAssertEqual(parse("http://100.101.102.103:8765/m?token=abc"), .failure(.sharedToken))
        XCTAssertEqual(parse("https://studio-laptop.tail1234.ts.net/m#token=abc"), .failure(.sharedToken))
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
        let link = try parse("https://studio-laptop.tail1234.ts.net/pair#\(ticket).\(fp).\(secret)").get()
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
