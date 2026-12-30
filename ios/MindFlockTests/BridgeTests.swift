import XCTest
@testable import MindFlock

final class BridgeTests: XCTestCase {
    func testParsesEveryCallOfVersion1() {
        XCTAssertEqual(Bridge.parse(["v": 1, "call": "haptic", "args": ["kind": "success"]]), .success(.haptic(.success)))
        XCTAssertEqual(Bridge.parse(["v": 1, "call": "scan"]), .success(.scan))
        XCTAssertEqual(Bridge.parse(["v": 1, "call": "speech.start", "args": ["lang": "en-US"]]), .success(.speechStart(lang: "en-US")))
        XCTAssertEqual(Bridge.parse(["v": 1, "call": "speech.stop"]), .success(.speechStop))
        XCTAssertEqual(Bridge.parse(["v": 1, "call": "shareIn.take"]), .success(.shareInTake))
        XCTAssertEqual(Bridge.parse(["v": 1, "call": "follow", "args": ["session": "docs-refresh"]]), .success(.follow(session: "docs-refresh")))
        XCTAssertEqual(Bridge.parse(["v": 1, "call": "unfollow"]), .success(.unfollow))
        XCTAssertEqual(Bridge.parse(["v": 1, "call": "openComputers"]), .success(.openComputers))
        // What WebKit actually delivers: JS numbers as doubles.
        XCTAssertEqual(Bridge.parse(["v": NSNumber(value: 1.0), "call": "scan"]), .success(.scan))
    }

    func testRefusesWhatIsNotVersion1() {
        XCTAssertEqual(Bridge.parse(["v": 2, "call": "scan"]), .failure(.badRequest))
        XCTAssertEqual(Bridge.parse(["call": "scan"]), .failure(.badRequest))
        XCTAssertEqual(Bridge.parse(["v": true, "call": "scan"]), .failure(.badRequest))
        XCTAssertEqual(Bridge.parse(["v": 1.5, "call": "scan"]), .failure(.badRequest))
        XCTAssertEqual(Bridge.parse("scan"), .failure(.badRequest))
        XCTAssertEqual(Bridge.parse(["v": 1, "call": "eval"]), .failure(.unknown))
        XCTAssertEqual(Bridge.parse(["v": 1, "call": "haptic", "args": ["kind": "buzz"]]), .failure(.badRequest))
        XCTAssertEqual(Bridge.parse(["v": 1, "call": "follow", "args": [:]]), .failure(.badRequest))
    }

    func testCapsSayWhatThisBuildDoes() {
        let caps = Bridge.Caps()
        XCTAssertEqual(caps.json, ["haptics": true, "scan": true, "speech": false, "shareIn": false,
                                   "follow": false, "computers": true])
        XCTAssertTrue(caps[keyPath: Bridge.Call.haptic(.tap).cap])
        XCTAssertFalse(caps[keyPath: Bridge.Call.follow(session: "x").cap])
        XCTAssertFalse(caps[keyPath: Bridge.Call.speechStart(lang: nil).cap])
        // A shown page gets speech and follow only where they work (T-158).
        XCTAssertEqual(Bridge.Caps.forShowing(speech: false, follow: false).json,
                       ["haptics": true, "scan": true, "speech": false, "shareIn": true, "follow": false, "computers": true])
        XCTAssertEqual(Bridge.Caps.forShowing(speech: true, follow: true).json,
                       ["haptics": true, "scan": true, "speech": true, "shareIn": true, "follow": true, "computers": true])
    }

    func testOnlyTheMainFrameOfTheComputerShowing() {
        let laptop = Origin("https://studio-laptop.tail1234.ts.net")
        XCTAssertTrue(Bridge.accepts(isMainFrame: true, frameOrigin: laptop, current: laptop))
        XCTAssertFalse(Bridge.accepts(isMainFrame: false, frameOrigin: laptop, current: laptop))
        XCTAssertFalse(Bridge.accepts(isMainFrame: true, frameOrigin: Origin("https://mac-mini.tail1234.ts.net"), current: laptop))
        XCTAssertFalse(Bridge.accepts(isMainFrame: true, frameOrigin: nil, current: laptop))
        XCTAssertFalse(Bridge.accepts(isMainFrame: true, frameOrigin: laptop, current: nil))
    }

    func testTheScriptDefinesTheContract() {
        let js = Bridge.script(caps: Bridge.Caps(), computer: ["name": "ethan\u{2028}laptop", "computers": 2],
                               app: ["version": "1.0 (1)"])
        for needle in ["window.top !== window", "path === \"/m\"", "window.mfshell = Object.freeze",
                       "kind: \"ios\"", "v: 1", "haptic:", "scan:", "speech:", "shareIn:", "follow:",
                       "unfollow:", "openComputers:", "on: function", "\"unsupported\""] {
            XCTAssertTrue(js.contains(needle), needle)
        }
        XCTAssertFalse(js.contains("\u{2028}"), "line separators are escaped for JavaScript")
        XCTAssertEqual(Bridge.eventScript(type: "share", payload: ["n": 1]),
                       "window.dispatchEvent(new CustomEvent('mfshell', {detail: {\"n\":1,\"type\":\"share\"}}));")
    }
}
