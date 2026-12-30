import XCTest

/// The app against a real (scratch) v1 MindFlock (w156), with real taps:
/// pair, Home (say something, see where it went, the keyboard over its
/// field), the sessions of two computers, a session's page and the back
/// swipe, answering cards in the app, a notification's link to one card, and
/// coming back from the background.
///
/// Runs only when given a server: `ios/scripts/sim_server.py` starts one and
/// mints a pairing code; `ios/scripts/live_ui.sh` passes it in as
/// `TEST_RUNNER_MF_LIVE_LINK` (the code, on 127.0.0.1), `TEST_RUNNER_MF_LIVE_URL`
/// and `TEST_RUNNER_MF_LIVE_TOKEN` (the scratch computer's own token, to read
/// back from its API what the app did). Skipped everywhere else.
final class LiveServerUITests: XCTestCase {
    private var app: XCUIApplication!
    private var base = ""
    private var token = ""
    private let springboard = XCUIApplication(bundleIdentifier: "com.apple.springboard")

    override func setUpWithError() throws {
        let env = ProcessInfo.processInfo.environment
        guard let link = env["MF_LIVE_LINK"], !link.isEmpty,
              let url = env["MF_LIVE_URL"], let tok = env["MF_LIVE_TOKEN"] else {
            throw XCTSkip("No live server: ios/scripts/live_ui.sh runs this against a scratch MindFlock.")
        }
        base = url
        token = tok
        continueAfterFailure = true
        app = XCUIApplication()
        app.launchArguments = ["-MFSimulatedScan", link, "-MindFlock.lock.timing", "never",
                               "-MFPressTrace", "YES"]  // the page's presses in the app log
        app.launch()
    }

    // MARK: Helpers

    /// GET on the scratch computer with its own token.
    private func api(_ path: String) -> Any? {
        var req = URLRequest(url: URL(string: base + path)!)
        req.setValue("Bearer " + token, forHTTPHeaderField: "Authorization")
        let done = expectation(description: path)
        var out: Any?
        URLSession.shared.dataTask(with: req) { data, _, _ in
            out = data.flatMap { try? JSONSerialization.jsonObject(with: $0) }
            done.fulfill()
        }.resume()
        wait(for: [done], timeout: 15)
        return out
    }

    private func cards() -> [[String: Any]] {
        (api("/api/decisions") as? [String: Any])?["cards"] as? [[String: Any]] ?? []
    }

    private func cardIDs() -> [String] { cards().compactMap { $0["id"] as? String } }

    /// The first waiting card of `kind`, as the computer lists it.
    private func card(of kind: String) -> String? {
        cards().first { $0["kind"] as? String == kind }?["id"] as? String
    }

    /// Anything on screen whose label contains `text`.
    private func any(_ text: String) -> XCUIElement {
        app.descendants(matching: .any).matching(NSPredicate(format: "label CONTAINS %@", text)).firstMatch
    }

    private func dump(_ step: String) {
        if ProcessInfo.processInfo.environment["MF_LIVE_TREE"] != nil {
            print("=== MF-LIVE \(step) ===\n\(app.debugDescription)\n=== END \(step) ===")
        }
        let shot = XCTAttachment(screenshot: XCUIScreen.main.screenshot())
        shot.name = step
        shot.lifetime = .keepAlways
        add(shot)
    }

    /// Opens a `mindflock://` link the way a notification or widget does,
    /// pressing iOS's own "Open" when it asks.
    private func open(_ link: String) {
        // Through the system, as a notification or widget opens it: the app
        // stays the process it was (XCUIApplication.open may launch it anew).
        let pid = Self.pid(app)
        XCUIDevice.shared.system.open(URL(string: link)!)
        let ok = springboard.buttons["Open"]
        if ok.waitForExistence(timeout: 4) { ok.tap() }
        _ = app.wait(for: .runningForeground, timeout: 5)
        print("MF-LIVE open \(link): pid \(pid) -> \(Self.pid(app))")
    }

    private static func pid(_ app: XCUIApplication) -> String {
        let d = app.debugDescription
        guard let r = d.range(of: #"pid: \d+"#, options: .regularExpression) else { return "?" }
        return String(d[r])
    }

    /// Opens card `id` by its notification's address, presses the first
    /// button that says one of `press`, waits until the computer no longer
    /// lists it, and fails if the app's own loading screen shows meanwhile
    /// (the page reloaded under the person's answer).
    private func answer(_ id: String, _ kind: String, _ name: String, _ press: [String], step: String) {
        open("mindflock://needs-you/\(id)")
        let says = NSCompoundPredicate(orPredicateWithSubpredicates: press.map {
            NSPredicate(format: "label BEGINSWITH %@", $0)
        })
        let button = app.buttons.matching(says).firstMatch
        let shown = button.waitForExistence(timeout: 10)
        dump("07-card-\(step)")
        XCTAssertTrue(shown && button.isHittable, "\(name): its card opened, with \(press[0]) (\(step))")
        guard shown, button.isHittable else { return }
        print("MF-LIVE \(name): pressing \(button.label) (\(step))")
        button.tap()
        let waiting = app.activityIndicators["mf.waiting"]
        var gone = false
        var reloaded = false
        for _ in 0..<20 where !gone {
            sleep(1)
            if waiting.exists, !reloaded {
                reloaded = true
                dump("08-reloading-\(step)")
            }
            gone = !cardIDs().contains(id)
        }
        if waiting.exists { reloaded = true }
        dump("08-answered-\(step)")
        XCTAssertTrue(gone, "\(name): answered from the app (\(id) no longer waits)")
        XCTAssertFalse(reloaded, "\(name): the app showed its loading screen after the answer (\(step))")
    }

    /// The scratch server goes quiet for `seconds` (sim_server's control
    /// port: SIGSTOP on its own process, SIGCONT after).
    private func stall(_ seconds: Int) -> Bool {
        guard let control = ProcessInfo.processInfo.environment["MF_LIVE_CONTROL"], !control.isEmpty,
              let url = URL(string: control + "/stall?seconds=\(seconds)") else { return false }
        let done = expectation(description: "stall")
        var ok = false
        URLSession.shared.dataTask(with: url) { _, resp, _ in
            ok = (resp as? HTTPURLResponse)?.statusCode == 200
            done.fulfill()
        }.resume()
        wait(for: [done], timeout: 10)
        print("MF-LIVE stall \(seconds) s: \(ok)")
        return ok
    }

    /// Waits up to `timeout` for `until`, noting whether the app's own
    /// loading screen showed meanwhile.
    private func waitThroughStall(_ timeout: Int, until: () -> Bool) -> (came: Bool, reloaded: Bool) {
        let waiting = app.activityIndicators["mf.waiting"]
        var reloaded = false
        for _ in 0..<timeout {
            if waiting.exists { reloaded = true }
            if until() { return (true, reloaded) }
            sleep(1)
        }
        return (until(), reloaded)
    }

    // MARK: The walk

    func testTheAppAgainstALiveComputer() throws {
        // 1. Paired: v1's Home is the first screen.
        XCTAssertTrue(any("Say what you want done").waitForExistence(timeout: 40), "the page opened on Home")
        dump("01-home")

        // 2. Home: say something; the keyboard stays below the field.
        // Home's heading can show before its box does (the page is still
        // booting): wait for the box itself, whichever kind it is.
        var field = app.textViews.firstMatch
        for _ in 0..<30 where !field.exists {
            if app.textFields.firstMatch.exists { field = app.textFields.firstMatch; break }
            sleep(1)
        }
        XCTAssertTrue(field.exists, "Home's box showed")
        // The page may still be settling (Home reads its list): a person
        // whose first tap missed taps again.
        let kb = app.keyboards.firstMatch
        for _ in 0..<3 where !kb.exists {
            field.tap()
            _ = kb.waitForExistence(timeout: 4)
        }
        XCTAssertTrue(kb.exists, "the keyboard came up")
        if kb.exists {
            XCTAssertLessThanOrEqual(field.frame.maxY, kb.frame.minY + 1, "the keyboard covers Home's field")
        }
        dump("02-home-keyboard")
        let words = "Rename the export button to Download \(Int(Date().timeIntervalSince1970) % 10000)"
        field.typeText(words)
        let send = app.buttons["Send"].firstMatch
        if send.exists { send.tap() }
        XCTAssertTrue(any("Rename the export button").waitForExistence(timeout: 15), "what was said stays on Home")
        sleep(3)
        dump("03-home-sent")
        let home = String(describing: api("/api/home") ?? "")
        XCTAssertTrue(home.contains("Rename the export button"), "the computer got it")

        // 3. The sessions of both computers.
        let sessions = app.buttons["Sessions"].firstMatch
        if sessions.exists { sessions.tap() } else { any("Sessions").tap() }
        sleep(3)
        dump("04-sessions")
        XCTAssertTrue(any("billing-export").waitForExistence(timeout: 10), "this computer's sessions")
        XCTAssertTrue(any("docs-search").exists, "mac-mini's session")

        // 4. A session's page: type to it; then the back swipe.
        any("usage-report").tap()
        sleep(3)
        dump("05-session")
        let box = app.textViews.firstMatch.exists ? app.textViews.firstMatch : app.textFields.firstMatch
        if box.waitForExistence(timeout: 5) {
            box.tap()
            let said = "Use the March numbers too"
            box.typeText(said)
            if app.keyboards.firstMatch.exists {
                XCTAssertLessThanOrEqual(box.frame.maxY, app.keyboards.firstMatch.frame.minY + 1,
                                         "the keyboard covers the session's box")
            }
            dump("05b-session-typed")
            let go = app.buttons.matching(NSPredicate(format: "label IN %@", ["Send", "Send to agent", "Tell it"])).firstMatch
            if go.exists { go.tap() } else { box.typeText("\n") }
            sleep(3)
            dump("05c-session-sent")
        } else {
            XCTFail("no box to type to on the session's page")
        }
        let edge = app.coordinate(withNormalizedOffset: CGVector(dx: 0.01, dy: 0.5))
        edge.press(forDuration: 0.05, thenDragTo: app.coordinate(withNormalizedOffset: CGVector(dx: 0.8, dy: 0.5)))
        sleep(2)
        dump("06-after-back-swipe")

        // 5. Each kind of card, opened by its notification's link (the page
        // showing: moved in place) and answered in the app. The computer
        // must say the card no longer waits.
        // The page shows an ask's own numbered options ("1. Yes"); other
        // cards show their yes label. Either answers it.
        let kinds: [(kind: String, name: String, press: [String])] = [
            ("permission", "permission", ["1. Yes", "Sure, just this once"]),
            ("choice", "choice in steps", ["1. Postgres", "Postgres"]),
            ("plan", "plan", ["1. Yes", "Start, and ask before each edit", "Start"]),
            ("review", "finished work", ["Looks great"]),
            ("failed_stop", "failed check", ["Please fix it"]),
            ("stop", "stop", ["All good"]),
        ]
        for k in kinds {
            guard let id = card(of: k.kind) else { XCTFail("\(k.name): no card waiting before the test"); continue }
            answer(id, k.kind, k.name, k.press, step: k.kind)
        }
        // More rounds of the cards the stub agents ask again after an answer
        // (MF_LIVE_ROUNDS, default none): a fault that shows one walk in five
        // shows here.
        let rounds = Int(ProcessInfo.processInfo.environment["MF_LIVE_ROUNDS"] ?? "") ?? 0
        if rounds > 0 {
            for r in 1...rounds {
                for k in kinds.prefix(3) {
                    var id: String?
                    for _ in 0..<30 where id == nil {
                        id = card(of: k.kind)
                        if id == nil { sleep(1) }
                    }
                    guard let id else { XCTFail("\(k.name): asked again within 30 s (round \(r))"); continue }
                    answer(id, k.kind, k.name, k.press, step: "\(k.kind)-r\(r)")
                }
            }
        }
        print("MF-LIVE cards left \(cardIDs())")

        // 5b. A short stall (w156): the computer goes quiet 15 s with a card
        // open and words typed. The native screen takes over, then the page
        // the app still holds comes back as it was: the card, the words, no
        // reload. Then a stall during which a notification's address comes:
        // it is applied in place once the page is back.
        if let control = ProcessInfo.processInfo.environment["MF_LIVE_CONTROL"], !control.isEmpty {
            // After the rounds the stub agent asks again within ~30 s.
            var perm: String?, next: String?
            for _ in 0..<45 where perm == nil || next == nil {
                perm = card(of: "permission")
                next = card(of: "choice")
                if perm == nil || next == nil { sleep(1) }
            }
            if let perm, let next {
                open("mindflock://needs-you/\(perm)")
                let tell = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "3. No")).firstMatch
                XCTAssertTrue(tell.waitForExistence(timeout: 10), "the permission card opened")
                tell.tap()
                let box = app.textViews.firstMatch.exists ? app.textViews.firstMatch : app.textFields.firstMatch
                XCTAssertTrue(box.waitForExistence(timeout: 5), "its box to say what to do instead")
                let words = "Use the staging database instead"
                if box.exists {
                    box.tap()
                    box.typeText(words)
                }
                dump("09-stall-typed")
                let typed = NSPredicate(format: "value CONTAINS %@", words)
                func wordsShown() -> Bool {
                    app.textViews.matching(typed).firstMatch.exists || app.textFields.matching(typed).firstMatch.exists
                }
                XCTAssertTrue(wordsShown(), "the words are in the box before the stall")
                XCTAssertTrue(stall(15), "the scratch server went quiet")
                let quiet = waitThroughStall(25) { any("Can't reach").exists }
                dump("09-stall-cant-reach")
                XCTAssertTrue(quiet.came, "the native screen took over during the stall")
                let back = waitThroughStall(45) { wordsShown() && !any("Can't reach").exists }
                dump("09-stall-back")
                XCTAssertTrue(back.came, "the card and the typed words came back after the stall")
                XCTAssertFalse(back.reloaded, "the page was put back, not loaded again")
                XCTAssertTrue(cardIDs().contains(perm), "nothing was sent: the card still waits")

                // A notification's address during the stall.
                XCTAssertTrue(stall(15), "the scratch server went quiet again")
                let quiet2 = waitThroughStall(25) { any("Can't reach").exists }
                XCTAssertTrue(quiet2.came, "the native screen took over again")
                open("mindflock://needs-you/\(next)")
                let pick = app.buttons.matching(NSPredicate(format: "label BEGINSWITH %@", "1. Postgres")).firstMatch
                let applied = waitThroughStall(45) { pick.exists && pick.isHittable }
                dump("09-stall-address-applied")
                XCTAssertTrue(applied.came, "the address that came during the stall opened its card after it")
                XCTAssertFalse(applied.reloaded, "applied in place, not by loading the page again")
            } else {
                XCTFail("no permission or choice card for the stall step")
            }
        }

        // 6. Back from the background: the page is live again, not stale.
        XCUIDevice.shared.press(.home)
        sleep(20)
        app.activate()
        sleep(6)
        dump("09-back-from-background")
        XCTAssertFalse(any("Can't reach").exists)
    }
}
