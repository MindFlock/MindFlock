import Network
import WebKit
import XCTest
@testable import MindFlock

/// A tiny HTTP server on 127.0.0.1 that logs every request it gets.
final class TinyServer: @unchecked Sendable {
    struct Response {
        var status = 200
        var headers: [String: String] = [:]
        var body = ""
    }

    private let queue = DispatchQueue(label: "tiny-server")
    private let listener: NWListener
    private let lock = NSLock()
    private var log: [(path: String, head: String)] = []
    let respond: @Sendable (String) -> Response

    init(respond: @escaping @Sendable (String) -> Response) throws {
        let params = NWParameters.tcp
        params.requiredLocalEndpoint = .hostPort(host: "127.0.0.1", port: .any)
        listener = try NWListener(using: params)
        self.respond = respond
    }

    func start() async throws -> UInt16 {
        try await withCheckedThrowingContinuation { (cont: CheckedContinuation<UInt16, Error>) in
            let once = Once()
            let finish: @Sendable (Result<UInt16, Error>) -> Void = { r in
                if once.first() { cont.resume(with: r) }
            }
            listener.stateUpdateHandler = { [listener] state in
                switch state {
                case .ready: finish(.success(listener.port?.rawValue ?? 0))
                case .failed(let e): finish(.failure(e))
                default: break
                }
            }
            listener.newConnectionHandler = { [weak self] c in self?.serve(c) }
            listener.start(queue: queue)
        }
    }

    func stop() { listener.cancel() }

    var requests: [(path: String, head: String)] {
        lock.lock(); defer { lock.unlock() }
        return log
    }

    private func serve(_ c: NWConnection) {
        c.start(queue: queue)
        receive(c, Data())
    }

    private func receive(_ c: NWConnection, _ buffer: Data) {
        c.receive(minimumIncompleteLength: 1, maximumLength: 65536) { [weak self] data, _, done, error in
            guard let self else { return }
            var buf = buffer
            if let data { buf.append(data) }
            if let end = buf.range(of: Data("\r\n\r\n".utf8)) {
                let head = String(decoding: buf[..<end.lowerBound], as: UTF8.self)
                let path = head.split(separator: " ").dropFirst().first.map(String.init) ?? "/"
                self.lock.lock(); self.log.append((path, head)); self.lock.unlock()
                let r = self.respond(path)
                var out = "HTTP/1.1 \(r.status) OK\r\nContent-Length: \(r.body.utf8.count)\r\nConnection: close\r\nCache-Control: no-store\r\n"
                if r.headers["Content-Type"] == nil { out += "Content-Type: text/html; charset=utf-8\r\n" }
                for (k, v) in r.headers { out += "\(k): \(v)\r\n" }
                out += "\r\n" + r.body
                c.send(content: Data(out.utf8), completion: .contentProcessed { _ in c.cancel() })
            } else if done || error != nil {
                c.cancel()
            } else {
                self.receive(c, buf)
            }
        }
    }
}

/// True the first time only.
final class Once: @unchecked Sendable {
    private let lock = NSLock()
    private var done = false
    func first() -> Bool {
        lock.lock(); defer { lock.unlock() }
        if done { return false }
        done = true
        return true
    }
}

@MainActor final class FakeHost: WebShellHost {
    var loads = 0
    var switched: [Origin] = []
    var failures: [Error] = []
    var openedComputers = 0
    func webShell(switchTo origin: Origin) { switched.append(origin) }
    func webShellOpenComputers() { openedComputers += 1 }
    func webShellScan() async -> String? { "plain text from a QR" }
    func webShellScanned(pairCode: String) {}
    func webShellFinishedLoading() { loads += 1 }
    func webShellFailed(_ error: Error) { failures.append(error) }
    func webShellUnauthorized() {}
    var shared: [String] = []
    func webShellFollow(_ session: String) async -> [String: Any] { ["ok": true] }
    func webShellUnfollow() async -> [String: Any] { ["ok": true] }
    func webShellTakeShared() -> [String: Any] { defer { shared = [] }; return ["ok": true, "items": shared] }
    func webShellSpeechStart(lang: String?) async -> [String: Any] { ["ok": false, "error": "unsupported"] }
    func webShellSpeechStop() -> [String: Any] { ["ok": true] }
}

/// The web view itself, against two local servers: the paired computer (A)
/// and an origin that is not paired (B). Every way a page can reach B is
/// tried; B must never see a single request. (T-155 acceptance line 2.)
@MainActor final class WebShellTests: XCTestCase {
    var a: TinyServer!
    var b: TinyServer!
    var portA: UInt16 = 0
    var portB: UInt16 = 0
    var window: UIWindow?

    override func setUp() async throws {
        b = try TinyServer { path in
            TinyServer.Response(body: "<p id=b>outsider \(path)</p>")
        }
        portB = try await b.start()
        let pb = portB
        a = try TinyServer { path in
            switch path {
            case "/m": return .init(body: WebShellTests.page(portB: pb))
            case "/frame": return .init(body: WebShellTests.frame)
            case "/redirect": return .init(status: 302, headers: ["Location": "http://127.0.0.1:\(pb)/redirected"])
            case "/meta": return .init(body: "<meta http-equiv=refresh content=\"0;url=http://127.0.0.1:\(pb)/meta-refresh\">")
            default: return .init(status: 404, body: "no")
            }
        }
        portA = try await a.start()
    }

    override func tearDown() async throws {
        a.stop(); b.stop()
        window?.isHidden = true
        window = nil
    }

    nonisolated static func page(portB: UInt16) -> String {
        let outside = "http://127.0.0.1:\(portB)"
        return """
        <!doctype html><html><head><meta name=viewport content="width=device-width,viewport-fit=cover">
        <script src="\(outside)/script.js"></script>
        <link rel=stylesheet href="\(outside)/style.css">
        </head><body>
        <img src="\(outside)/img.png">
        <iframe id=same src="/frame"></iframe>
        <iframe id=other src="\(outside)/frame"></iframe>
        <script>
        window.results = {};
        window.addEventListener("message", function (e) { if (e.data && e.data.frame) results.frame = e.data.frame; });
        results.hasShell = !!window.mfshell;
        results.kind = window.mfshell && window.mfshell.kind;
        results.cookieVisible = document.cookie.indexOf("mf_auth") >= 0;
        fetch("\(outside)/fetch").then(function () { results.fetch = "reached"; }, function () { results.fetch = "blocked"; });
        try { var ws = new WebSocket("ws://127.0.0.1:\(portB)/ws"); ws.onerror = function () { results.ws = "blocked"; }; } catch (e) { results.ws = "threw"; }
        var x = new XMLHttpRequest(); x.open("GET", "\(outside)/xhr"); x.onerror = function () { results.xhr = "blocked"; }; x.send();
        navigator.sendBeacon && navigator.sendBeacon("\(outside)/beacon", "x");
        </script></body></html>
        """
    }

    /// A same-origin frame inside the page reaching for the bridge directly.
    nonisolated static let frame = """
    <!doctype html><script>
    window.webkit.messageHandlers.mfshell.postMessage({v: 1, call: "haptic", args: {kind: "tap"}})
      .then(function () { parent.postMessage({frame: "answered"}, "*"); },
            function (e) { parent.postMessage({frame: "refused: " + e.message}, "*"); });
    </script>
    """

    func makeShell() -> (WebShell, FakeHost) {
        let shell = WebShell()
        let host = FakeHost()
        shell.host = host
        let w = UIWindow(frame: CGRect(x: 0, y: 0, width: 393, height: 852))
        if let scene = UIApplication.shared.connectedScenes.first as? UIWindowScene { w.windowScene = scene }
        let vc = UIViewController()
        shell.webView.frame = w.bounds
        vc.view.addSubview(shell.webView)
        w.rootViewController = vc
        w.isHidden = false
        window = w
        return (shell, host)
    }

    func wait(_ what: String, timeout: TimeInterval = 10, _ cond: () async -> Bool) async throws {
        let end = Date().addingTimeInterval(timeout)
        while Date() < end {
            if await cond() { return }
            try await Task.sleep(nanoseconds: 100_000_000)
        }
        XCTFail("timed out waiting for \(what)")
    }

    func js(_ shell: WebShell, _ source: String) async -> Any? {
        try? await shell.webView.evaluateJavaScript(source)
    }

    func testThePageLoadsSignedInAndNothingReachesAnUnpairedOrigin() async throws {
        let (shell, host) = makeShell()
        let origin = try XCTUnwrap(Origin("http://127.0.0.1:\(portA)"))
        try await shell.show(.init(origin: origin, cookieName: "mf_auth_0123456789ab", credential: "test-credential",
                                   allowed: [origin], computer: ["name": "test", "computers": 1]))
        try await wait("the page") { host.loads >= 1 }
        try await wait("the frame's bridge attempt") { await self.js(shell, "results.frame") as? String != nil }

        // Signed in by the native cookie, which page script can't read.
        let page = try XCTUnwrap(a.requests.first { $0.path == "/m" })
        XCTAssertTrue(page.head.contains("mf_auth_0123456789ab=test-credential"), page.head)
        let v1 = await js(shell, "results.cookieVisible") as? Bool
        XCTAssertEqual(v1, false)
        XCTAssertFalse(page.head.lowercased().contains("authorization"))
        XCTAssertTrue(page.head.contains("MindFlockApp/"), "the app names itself in the User-Agent")

        // The bridge is there for the page, and refuses a frame inside it.
        let v2 = await js(shell, "results.hasShell") as? Bool
        XCTAssertEqual(v2, true)
        let v3 = await js(shell, "results.kind") as? String
        XCTAssertEqual(v3, "ios")
        let v4 = await js(shell, "results.frame") as? String
        XCTAssertEqual(v4, "refused: refused")
        let caps = await js(shell, "JSON.stringify(window.mfshell.caps)") as? String
        XCTAssertEqual(caps, #"{"computers":true,"follow":false,"haptics":true,"scan":true,"shareIn":false,"speech":false}"#)

        // Main-frame calls answer.
        let haptic = try await shell.webView.callAsyncJavaScript("return await window.mfshell.haptic('success')",
                                                                 contentWorld: .page) as? [String: Any]
        XCTAssertEqual(haptic?["ok"] as? Bool, true)
        let follow = try await shell.webView.callAsyncJavaScript("return await window.mfshell.follow('x')",
                                                                 contentWorld: .page) as? [String: Any]
        XCTAssertEqual(follow?["error"] as? String, "unsupported")
        let scan = try await shell.webView.callAsyncJavaScript("return await window.mfshell.scan()",
                                                               contentWorld: .page) as? [String: Any]
        XCTAssertEqual(scan?["text"] as? String, "plain text from a QR")
        _ = try await shell.webView.callAsyncJavaScript("return await window.mfshell.openComputers()", contentWorld: .page)
        XCTAssertEqual(host.openedComputers, 1)

        // Every other way out: a navigation, a redirect, a meta refresh, a new
        // window, a form, a custom scheme.
        let pb = portB
        for attempt in ["location.href = 'http://127.0.0.1:\(pb)/nav'",
                        "location.href = '/redirect'",
                        "location.href = '/meta'",
                        "window.open('http://127.0.0.1:\(pb)/window')",
                        "var f = document.createElement('form'); f.method = 'POST'; f.action = 'http://127.0.0.1:\(pb)/form'; document.body.appendChild(f); f.submit()",
                        "location.href = 'mindflock://pair?origin=x#y'",
                        "location.href = 'data:text/html,<p>hi</p>'"] {
            _ = await js(shell, attempt + "; 1")
            try await Task.sleep(nanoseconds: 700_000_000)
        }
        try await Task.sleep(nanoseconds: 1_500_000_000)

        XCTAssertEqual(b.requests.map(\.path), [], "the unpaired origin got requests")
        XCTAssertNotEqual(Origin(url: shell.webView.url ?? URL(string: "about:blank")!), Origin("http://127.0.0.1:\(pb)"))
        XCTAssertTrue(host.switched.isEmpty)
        XCTAssertTrue(host.failures.isEmpty || host.failures.allSatisfy { ($0 as NSError).domain != NSURLErrorDomain || ($0 as NSError).code != NSURLErrorCannotConnectToHost })
    }

    func testAnotherPairedComputerIsSwitchedToNatively() async throws {
        let (shell, host) = makeShell()
        let origin = try XCTUnwrap(Origin("http://127.0.0.1:\(portA)"))
        let other = try XCTUnwrap(Origin("http://127.0.0.1:\(portB)"))
        try await shell.show(.init(origin: origin, cookieName: "mf_auth_0123456789ab", credential: "c",
                                   allowed: [origin, other], computer: [:]))
        try await wait("the page") { host.loads >= 1 }
        let before = b.requests.filter { $0.path == "/nav" }.count
        _ = await js(shell, "location.href = 'http://127.0.0.1:\(portB)/nav'; 1")
        try await wait("the switch") { host.switched == [other] }
        XCTAssertEqual(b.requests.filter { $0.path == "/nav" }.count, before, "the page never loads it itself")
    }

    /// The back swipe (w156) is on, and going back never lands on another
    /// computer's page: after showing A then B, back stays on B.
    func testGoingBackNeverLeavesTheComputerShowing() async throws {
        let (shell, host) = makeShell()
        XCTAssertTrue(shell.webView.allowsBackForwardNavigationGestures)
        let first = try XCTUnwrap(Origin("http://127.0.0.1:\(portA)"))
        let second = try XCTUnwrap(Origin("http://127.0.0.1:\(portB)"))
        try await shell.show(.init(origin: first, cookieName: "mf_auth_0123456789ab", credential: "c",
                                   allowed: [first, second], computer: [:]))
        try await wait("the first page") { host.loads >= 1 }
        try await shell.show(.init(origin: second, cookieName: "mf_auth_0123456789ab", credential: "c",
                                   allowed: [first, second], computer: [:]))
        try await wait("the second page") { host.loads >= 2 }
        XCTAssertTrue(shell.webView.canGoBack)
        shell.webView.goBack()
        try await Task.sleep(nanoseconds: 800_000_000)
        XCTAssertEqual(host.switched, [], "a swipe never switches computers")
        XCTAssertEqual(shell.webView.url.flatMap { Origin(url: $0) }, second)
        XCTAssertEqual(shell.current, second)
    }

    func testClearForgetsEverySignInCookie() async throws {
        let (shell, host) = makeShell()
        let origin = try XCTUnwrap(Origin("http://127.0.0.1:\(portA)"))
        try await shell.show(.init(origin: origin, cookieName: "mf_auth_0123456789ab", credential: "c",
                                   allowed: [origin], computer: [:]))
        try await wait("the page") { host.loads >= 1 }
        let store = shell.webView.configuration.websiteDataStore.httpCookieStore
        let mine = await store.allCookies().filter { $0.name.hasPrefix("mf_auth") }
        XCTAssertEqual(mine.count, 1)
        XCTAssertTrue(mine[0].isHTTPOnly)
        XCTAssertTrue(mine[0].isSessionOnly, "never written to disk")
        await shell.clear()
        let after = await store.allCookies().filter { $0.name.hasPrefix("mf_auth") }
        XCTAssertEqual(after.count, 0)
        XCTAssertNil(shell.current)
    }
}
