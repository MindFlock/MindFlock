import ImageIO
import UniformTypeIdentifiers
import XCTest

/// What App Review does with no computer (T-159): a fresh install, the first
/// screen, About (the privacy policy and the relay's paragraph), then the demo
/// flock all the way through: the home, the stack (Yes, a No with its note,
/// Yes), a session page, the Dispatch bar, and back out.
///
/// It drives the app with real taps from its first launch: no launch argument,
/// so it works the same in a Release build. A simulator that already has a
/// computer paired is not a first launch, and the test skips there.
///
/// With `TEST_RUNNER_MF_SHOTS=<folder>` it also writes the App Store
/// screenshots, opaque PNGs at the simulator's own pixel size
/// (`ios/scripts/app_store_shots.sh` runs it on the sizes Apple asks for).
/// Shots named `review/…` (the first screen, About) are for people checking
/// the app, not for the store.
final class ReviewerPathUITests: XCTestCase {
    private var app: XCUIApplication!
    private var shots: URL?

    override func setUpWithError() throws {
        continueAfterFailure = false
        if let folder = ProcessInfo.processInfo.environment["MF_SHOTS"], !folder.isEmpty {
            shots = URL(fileURLWithPath: folder, isDirectory: true)
            try FileManager.default.createDirectory(at: shots!, withIntermediateDirectories: true)
        }
        app = XCUIApplication()
        app.launch()
    }

    func testAReviewerCanTryEverythingWithNoComputer() throws {
        // 1. The first screen.
        let demo = app.buttons["Try a demo flock"]
        guard demo.waitForExistence(timeout: 15) else {
            throw XCTSkip("Not a first launch: a computer is paired on this simulator. "
                + "ios/scripts/app_store_shots.sh starts from an erased one.")
        }
        XCTAssertTrue(app.staticTexts["Scan the code on your computer"].exists)
        XCTAssertTrue(app.buttons["Paste a link instead"].exists)
        shot("review/first-screen")

        // 2. About: the relay's paragraph and the privacy policy row, before any pairing.
        app.buttons["About MindFlock"].tap()
        XCTAssertTrue(app.staticTexts["What the push relay sees"].waitForExistence(timeout: 5)
            || app.staticTexts["WHAT THE PUSH RELAY SEES"].exists)
        XCTAssertTrue(element("Privacy policy").exists, "the policy row is there before any pairing")
        shot("review/about")
        app.buttons["Done"].tap()

        // 3. The demo's home: marked, three cards waiting.
        XCTAssertTrue(demo.waitForExistence(timeout: 5))
        demo.tap()
        XCTAssertTrue(app.staticTexts["3 need you"].waitForExistence(timeout: 5))
        XCTAssertTrue(element("Demo flock · nothing here is real").exists, "the band marks the demo")
        shot("01-home")

        // 4. The stack: the first card, Yes.
        app.buttons["Go through them"].tap()
        XCTAssertTrue(app.staticTexts["Wants to run git push"].waitForExistence(timeout: 5))
        XCTAssertTrue(app.buttons["No…"].exists)
        shot("02-card")
        app.buttons["Yes"].tap()

        // 5. A No always carries a note: Send waits for words.
        XCTAssertTrue(app.staticTexts["Ready to check: amounts keep two decimals"].waitForExistence(timeout: 5))
        app.buttons["No…"].tap()
        let note = app.textFields["Tell it why…"]
        XCTAssertTrue(note.waitForExistence(timeout: 5))
        XCTAssertFalse(onTop("Send").isEnabled, "no Send before there are words")
        note.tap()
        note.typeText("Keep three decimals for unit prices")
        XCTAssertTrue(onTop("Send").isEnabled)
        shot("03-no-with-a-note")
        onTop("Send").tap()

        // 6. The last card, Yes, and the stack is empty.
        XCTAssertTrue(app.staticTexts["Which test should it fix first?"].waitForExistence(timeout: 5))
        app.buttons["Yes"].tap()
        XCTAssertTrue(app.staticTexts["Nothing needs you."].waitForExistence(timeout: 5))
        app.buttons["Back to the home"].tap()

        // 7. A session page: its route line and what it did.
        let row = app.buttons.containing(NSPredicate(format: "label CONTAINS %@", "search-index")).firstMatch
        XCTAssertTrue(row.waitForExistence(timeout: 5))
        row.tap()
        XCTAssertTrue(app.staticTexts["Build · stop 1 of 3: Write"].waitForExistence(timeout: 5))
        shot("04-session")
        app.buttons["Done"].tap()

        // 8. The Dispatch bar: kept in the demo, sent nowhere.
        let box = app.textFields["Tell your agents anything…"]
        XCTAssertTrue(box.waitForExistence(timeout: 5))
        box.tap()
        box.typeText("Tidy the README and open a PR")
        // A drag on the list puts the keyboard away (the words stay in the
        // box), so the whole list shows above the bar, no row cut.
        app.scrollViews.firstMatch.swipeDown()
        XCTAssertTrue(app.keyboards.firstMatch.waitForNonExistence(timeout: 5))
        shot("05-dispatch")
        onTop("Send").tap()
        XCTAssertTrue(app.staticTexts["Kept in the demo. With your computer, Dispatch sends it to an agent."]
            .waitForExistence(timeout: 5))

        // 9. Out of the demo, back to the first screen.
        leaveDemo()
        XCTAssertTrue(demo.waitForExistence(timeout: 5))
    }

    // MARK: Helpers

    /// The button with this label that is on top: a sheet leaves the screen
    /// under it in the tree (the Dispatch bar's Send under the No sheet's).
    private func onTop(_ label: String) -> XCUIElement {
        let all = app.buttons.matching(NSPredicate(format: "label == %@", label)).allElementsBoundByIndex
        return all.first { $0.isHittable } ?? app.buttons[label].firstMatch
    }

    /// A text, whether it is its own element or part of a combined one.
    private func element(_ words: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", words)).firstMatch
    }

    /// The band combines its parts for VoiceOver, so its button may be the band itself.
    private func leaveDemo() {
        if app.keyboards.count > 0 { app.swipeDown() }
        let button = app.buttons["Leave the demo"]
        if button.exists { button.tap(); return }
        element("Leave the demo").tap()
    }

    /// Writes the screen as a PNG with no alpha channel (App Store Connect
    /// refuses alpha), at the screen's own pixel size and colour space.
    private func shot(_ name: String) {
        guard let shots else { return }
        // Let the keyboard and any sheet finish moving.
        Thread.sleep(forTimeInterval: 1.0)
        guard let cg = XCUIScreen.main.screenshot().image.cgImage else { return XCTFail("no screenshot for \(name)") }
        func context(_ space: CGColorSpace?) -> CGContext? {
            guard let space else { return nil }
            return CGContext(data: nil, width: cg.width, height: cg.height, bitsPerComponent: 8, bytesPerRow: 0,
                             space: space, bitmapInfo: CGImageAlphaInfo.noneSkipLast.rawValue)
        }
        guard let ctx = context(cg.colorSpace) ?? context(CGColorSpace(name: CGColorSpace.sRGB))
        else { return XCTFail("no drawing context for \(name)") }
        ctx.draw(cg, in: CGRect(x: 0, y: 0, width: cg.width, height: cg.height))
        let data = NSMutableData()
        guard let flat = ctx.makeImage(),
              let dest = CGImageDestinationCreateWithData(data, UTType.png.identifier as CFString, 1, nil)
        else { return XCTFail("could not encode \(name)") }
        CGImageDestinationAddImage(dest, flat, nil)
        XCTAssertTrue(CGImageDestinationFinalize(dest))
        let url = shots.appendingPathComponent(name + ".png")
        try? FileManager.default.createDirectory(at: url.deletingLastPathComponent(), withIntermediateDirectories: true)
        XCTAssertNoThrow(try (data as Data).write(to: url), url.path)
    }
}
