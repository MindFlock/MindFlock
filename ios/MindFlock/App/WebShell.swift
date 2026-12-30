import SwiftUI
import UIKit
import WebKit

/// What the web view asks of the app around it.
@MainActor protocol WebShellHost: AnyObject {
    /// The page went to another paired computer: switch to it natively.
    func webShell(switchTo origin: Origin)
    func webShellOpenComputers()
    /// Present the native scanner; nil when the person cancelled.
    func webShellScan() async -> String?
    /// The page's scan read a MindFlock pairing code: pair natively.
    func webShellScanned(pairCode: String)
    func webShellFinishedLoading()
    func webShellFailed(_ error: Error)
    /// A main-frame answer of 401 from the computer showing.
    func webShellUnauthorized()
    /// `mfshell.follow(session)` / `unfollow()` (T-158): replies for the page.
    func webShellFollow(_ session: String) async -> [String: Any]
    func webShellUnfollow() async -> [String: Any]
    /// `mfshell.shareIn.take()`: what waits for the Dispatch box, once.
    func webShellTakeShared() -> [String: Any]
    /// `mfshell.speech.start` / `stop`: on-device dictation, words as events.
    func webShellSpeechStart(lang: String?) async -> [String: Any]
    func webShellSpeechStop() -> [String: Any]
}

/// The one web view: the computer's own `/m` page, edge to edge.
///
/// Three locks keep it on paired computers (docs/iphone.md, "What the web
/// view loads"):
/// 1. every navigation, redirect and new window passes `NavigationPolicy`;
/// 2. a content rule list blocks every request (scripts, images, fetch,
///    WebSockets, frames) to an origin that is not a paired computer's;
/// 3. a main-frame response from anywhere but the computer showing is cancelled.
///
/// The sign-in reaches the page as an `HttpOnly` session cookie, set natively
/// for the computer's host from the Keychain before the first load and never
/// written to disk (no expiry; swept at every switch and sign-out).
@MainActor final class WebShell: NSObject {
    let webView: WKWebView
    weak var host: WebShellHost?
    private(set) var current: Origin?
    private(set) var allow = AllowList([])
    var caps = Bridge.Caps()
    private let scriptHandler = WeakScriptHandler()
    private var pressTrace: PressTrace.Handler?  // live UI test only

    static var appVersion: String {
        let v = Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "1.0"
        let b = Bundle.main.object(forInfoDictionaryKey: "CFBundleVersion") as? String ?? "1"
        return "\(v) (\(b))"
    }

    override init() {
        let conf = WKWebViewConfiguration()
        conf.websiteDataStore = .default()
        conf.allowsInlineMediaPlayback = true
        conf.preferences.javaScriptCanOpenWindowsAutomatically = false
        // Keeps WebKit's own "Mobile/…" token (pages read it) and names the app.
        conf.applicationNameForUserAgent = "Mobile/15E148 MindFlockApp/" +
            (Bundle.main.object(forInfoDictionaryKey: "CFBundleShortVersionString") as? String ?? "1.0")
        webView = WKWebView(frame: .zero, configuration: conf)
        super.init()
        scriptHandler.target = self
        conf.userContentController.addScriptMessageHandler(scriptHandler, contentWorld: .page, name: Bridge.handlerName)
        webView.navigationDelegate = self
        webView.uiDelegate = self
        webView.isOpaque = false
        webView.backgroundColor = UIColor(named: "Background")
        webView.scrollView.backgroundColor = UIColor(named: "Background")
        // Edge to edge: /m declares viewport-fit=cover and pads itself with
        // env(safe-area-inset-*) (spike 1: the head clears the Dynamic Island,
        // the Dispatch bar sits above the home bar).
        webView.scrollView.contentInsetAdjustmentBehavior = .never
        // The back swipe goes back through the page's own history (/m pushes
        // an entry for a session, a card, a sheet); never to another computer
        // (`NavigationPolicy.decide(backForward:)`).
        webView.allowsBackForwardNavigationGestures = true
        #if DEBUG
        webView.isInspectable = true
        #endif
    }

    // MARK: Showing a computer

    struct Shown {
        let origin: Origin
        let cookieName: String
        let credential: String
        /// Every paired computer's usable origins (the allow-list).
        let allowed: [Origin]
        let computer: [String: Any]
        var path = "/m"
    }

    enum ShowError: Error { case rules, cookie }

    /// Locks the web view to `allowed`, hands it the sign-in for `origin` and
    /// loads the computer's phone page.
    func show(_ s: Shown) async throws {
        webView.stopLoading()
        let list = AllowList(s.allowed + [s.origin])
        try await install(list)
        await sweepSignInCookies()
        guard let cookie = Self.cookie(name: s.cookieName, value: s.credential, origin: s.origin) else {
            throw ShowError.cookie
        }
        await webView.configuration.websiteDataStore.httpCookieStore.setCookie(cookie)
        let ucc = webView.configuration.userContentController
        ucc.removeAllUserScripts()
        let app: [String: Any] = ["version": Self.appVersion]
        ucc.addUserScript(WKUserScript(source: Bridge.script(caps: caps, computer: s.computer, app: app),
                                       injectionTime: .atDocumentStart, forMainFrameOnly: true,
                                       in: .page))
        PressTrace.install(ucc, handler: &pressTrace)
        current = s.origin
        guard let url = s.origin.url(path: s.path) else { return }
        Log.web.info("load \(s.origin.host, privacy: .private)")
        webView.load(URLRequest(url: url))
    }

    /// The fragment to set on the page already showing instead of loading
    /// `path` again: `path` is the phone page with a fragment (`/m#card=…`,
    /// `/m#projects/…`) and the web view shows that computer's `/m`. nil:
    /// load it. A page loaded with the fragment opens the card before Home
    /// has read its list, and Home then covers it (w156); set in place, the
    /// page's own `hashchange` opens it over Home.
    nonisolated static func inPlaceFragment(showing url: URL?, current: Origin?, path: String) -> String? {
        guard let url, let current, Origin(url: url) == current, url.path == "/m" || url.path == "/m/",
              path.hasPrefix("/m#"), path.count > 3 else { return nil }
        return String(path.dropFirst(2))
    }

    /// Moves the page already showing to `path`'s fragment, in place. False:
    /// it has to be loaded.
    func moveInPlace(to path: String) -> Bool {
        guard !webView.isLoading,
              let frag = Self.inPlaceFragment(showing: webView.url, current: current, path: path),
              let lit = try? JSONSerialization.data(withJSONObject: frag, options: .fragmentsAllowed)
        else { return false }
        let js = "location.hash = " + String(decoding: lit, as: UTF8.self) + "; true"
        webView.evaluateJavaScript(js, in: nil, in: .page) { _ in }
        return true
    }

    /// Whether the page this web view still holds is alive: it answers
    /// `StallPolicy.probe` within `within` seconds.
    func pageAnswers(within: TimeInterval = StallPolicy.pageAnswersWithin) async -> Bool {
        guard current != nil, !webView.isLoading else { return false }
        final class Once { var done = false }
        let once = Once()
        return await withCheckedContinuation { (cont: CheckedContinuation<Bool, Never>) in
            func finish(_ v: Bool) {
                guard !once.done else { return }
                once.done = true
                cont.resume(returning: v)
            }
            webView.evaluateJavaScript(StallPolicy.probe, in: nil, in: .page) { result in
                if case .success(let v) = result { finish(StallPolicy.alive(v)) } else { finish(false) }
            }
            DispatchQueue.main.asyncAfter(deadline: .now() + within) { finish(false) }
        }
    }

    /// Forgets the page and every sign-in cookie (sign-out, last computer gone).
    func clear() async {
        webView.stopLoading()
        current = nil
        allow = AllowList([])
        webView.configuration.userContentController.removeAllUserScripts()
        await sweepSignInCookies()
    }

    /// Delivers an event to the page (`mfshell.on(type, …)`), main frame only.
    func emit(type: String, payload: [String: Any] = [:]) {
        guard current != nil, let js = Bridge.eventScript(type: type, payload: payload) else { return }
        webView.evaluateJavaScript(js, in: nil, in: .page) { _ in }
    }

    private func install(_ list: AllowList) async throws {
        allow = list
        let json = ContentRules.json(for: list)
        let store = WKContentRuleListStore.default()!
        let compiled: WKContentRuleList?
        do {
            compiled = try await store.compileContentRuleList(forIdentifier: ContentRules.identifier,
                                                              encodedContentRuleList: json)
        } catch {
            compiled = nil
        }
        guard let compiled else { throw ShowError.rules }  // fail closed: nothing loads
        let ucc = webView.configuration.userContentController
        ucc.removeAllContentRuleLists()
        ucc.add(compiled)
    }

    static func cookie(name: String, value: String, origin: Origin) -> HTTPCookie? {
        var props: [HTTPCookiePropertyKey: Any] = [
            .name: name,
            .value: value,
            .domain: origin.host,
            .path: "/",
            HTTPCookiePropertyKey("HttpOnly"): "TRUE",
            .sameSitePolicy: HTTPCookieStringPolicy.sameSiteLax.rawValue,
        ]
        if origin.isHTTPS { props[.secure] = "TRUE" }
        // No .expires and no .maximumAge: a session cookie, kept in memory only.
        return HTTPCookie(properties: props)
    }

    /// Deletes every `mf_auth*` cookie the web view holds, for any host.
    func sweepSignInCookies() async {
        let store = webView.configuration.websiteDataStore.httpCookieStore
        for c in await store.allCookies() where c.name.hasPrefix("mf_auth") {
            await store.deleteCookie(c)
        }
    }

    func accepts(_ message: WKScriptMessage) -> Bool {
        message.webView === webView
            && allow.contains(current)
            && Bridge.accepts(isMainFrame: message.frameInfo.isMainFrame,
                              frameOrigin: Bridge.origin(of: message.frameInfo), current: current)
    }

    private func perform(_ call: Bridge.Call) async -> [String: Any] {
        guard caps[keyPath: call.cap] else { return ["ok": false, "error": Bridge.Refusal.unsupported.rawValue] }
        switch call {
        case .haptic(let kind):
            Haptics.play(kind)
            return ["ok": true]
        case .scan:
            guard let text = await host?.webShellScan() else { return ["ok": false, "error": "cancelled"] }
            // A MindFlock pairing code is the app's own business: it pairs
            // natively and the page never sees the code.
            if case .success = PairLink.parse(text, source: .scan) {
                host?.webShellScanned(pairCode: text)
                return ["ok": true, "kind": "pair"]
            }
            return ["ok": true, "kind": "text", "text": text]
        case .openComputers:
            host?.webShellOpenComputers()
            return ["ok": true]
        case .follow(let session):
            return await host?.webShellFollow(session) ?? ["ok": false, "error": Bridge.Refusal.unsupported.rawValue]
        case .unfollow:
            return await host?.webShellUnfollow() ?? ["ok": false, "error": Bridge.Refusal.unsupported.rawValue]
        case .shareInTake:
            return host?.webShellTakeShared() ?? ["ok": true, "items": []]
        case .speechStart(let lang):
            return await host?.webShellSpeechStart(lang: lang) ?? ["ok": false, "error": Bridge.Refusal.unsupported.rawValue]
        case .speechStop:
            return host?.webShellSpeechStop() ?? ["ok": true]
        }
    }

    private func topController() -> UIViewController? {
        var vc = webView.window?.rootViewController
        while let next = vc?.presentedViewController { vc = next }
        return vc
    }
}

// MARK: - The bridge

extension WebShell: WKScriptMessageHandlerWithReply {
    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        guard accepts(message) else {
            Log.web.notice("bridge refused a message from outside the page's main frame")
            replyHandler(nil, Bridge.Refusal.refused.rawValue)
            return
        }
        switch Bridge.parse(message.body) {
        case .failure(let r):
            replyHandler(["ok": false, "error": r.rawValue], nil)
        case .success(let call):
            Task { @MainActor in replyHandler(await self.perform(call), nil) }
        }
    }
}

/// WKUserContentController keeps its handlers strongly; this breaks the loop.
final class WeakScriptHandler: NSObject, WKScriptMessageHandlerWithReply {
    weak var target: WKScriptMessageHandlerWithReply?

    func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage,
                               replyHandler: @escaping (Any?, String?) -> Void) {
        guard let target else { replyHandler(nil, Bridge.Refusal.refused.rawValue); return }
        target.userContentController(controller, didReceive: message, replyHandler: replyHandler)
    }
}

// MARK: - Navigation

extension WebShell: WKNavigationDelegate {
    func webView(_ webView: WKWebView, decidePolicyFor action: WKNavigationAction,
                 decisionHandler: @escaping (WKNavigationActionPolicy) -> Void) {
        let decision = NavigationPolicy.decide(
            url: action.request.url,
            isMainFrame: action.targetFrame?.isMainFrame ?? true,
            userTapped: action.navigationType == .linkActivated,
            current: current, allow: allow, backForward: action.navigationType == .backForward)
        if action.targetFrame?.isMainFrame ?? true {
            let word: String
            switch decision {
            case .allow: word = "allow"
            case .openInSafari: word = "Safari"
            case .switchComputer: word = "another computer"
            case .refuse: word = "refuse"
            }
            Log.web.info("navigation: \(action.request.url?.path ?? "?", privacy: .public) (type \(action.navigationType.rawValue, privacy: .public)): \(word, privacy: .public)")
        }
        carryOut(decision, decisionHandler)
    }

    private func carryOut(_ decision: NavigationDecision, _ handler: (WKNavigationActionPolicy) -> Void) {
        switch decision {
        case .allow:
            handler(.allow)
        case .openInSafari(let url):
            handler(.cancel)
            UIApplication.shared.open(url)
        case .switchComputer(let origin):
            handler(.cancel)
            host?.webShell(switchTo: origin)
        case .refuse:
            Log.web.notice("refused a navigation off the paired computers")
            handler(.cancel)
        }
    }

    func webView(_ webView: WKWebView, decidePolicyFor response: WKNavigationResponse,
                 decisionHandler: @escaping (WKNavigationResponsePolicy) -> Void) {
        guard NavigationPolicy.acceptsResponse(url: response.response.url, isMainFrame: response.isForMainFrame,
                                               current: current) else {
            Log.web.notice("refused a response from off the paired computers")
            decisionHandler(.cancel)
            return
        }
        if response.isForMainFrame {
            Log.web.info("navigation: answered \((response.response as? HTTPURLResponse)?.statusCode ?? 0, privacy: .public), shows: \(response.canShowMIMEType, privacy: .public)")
        }
        guard response.canShowMIMEType else { decisionHandler(.cancel); return }
        if response.isForMainFrame, (response.response as? HTTPURLResponse)?.statusCode == 401 {
            host?.webShellUnauthorized()
        }
        decisionHandler(.allow)
    }

    func webView(_ webView: WKWebView, didCommit navigation: WKNavigation!) {
        Log.web.info("navigation: committed")
    }

    func webView(_ webView: WKWebView, didFinish navigation: WKNavigation!) {
        Log.web.info("navigation: finished")
        host?.webShellFinishedLoading()
    }

    func webView(_ webView: WKWebView, didFailProvisionalNavigation navigation: WKNavigation!, withError error: Error) {
        failed(error)
    }

    func webView(_ webView: WKWebView, didFail navigation: WKNavigation!, withError error: Error) {
        failed(error)
    }

    private func failed(_ error: Error) {
        let e = error as NSError
        Log.web.info("navigation: ended \(e.domain, privacy: .public) \(e.code, privacy: .public) (loading: \(self.webView.isLoading, privacy: .public))")
        // Our own cancels (policy, a new load) are not failures.
        if e.domain == NSURLErrorDomain && e.code == NSURLErrorCancelled { return }
        if e.domain == "WebKitErrorDomain" && (e.code == 102 || e.code == 204) { return }
        host?.webShellFailed(error)
    }

    func webViewWebContentProcessDidTerminate(_ webView: WKWebView) {
        webView.reload()
    }
}

// MARK: - Windows, dialogs, camera and microphone

extension WebShell: WKUIDelegate {
    func webView(_ webView: WKWebView, createWebViewWith configuration: WKWebViewConfiguration,
                 for action: WKNavigationAction, windowFeatures: WKWindowFeatures) -> WKWebView? {
        // No second web view ever: a new window to the computer showing opens
        // in place; anything else follows the navigation rules.
        let decision = NavigationPolicy.decide(url: action.request.url, isMainFrame: true,
                                               userTapped: action.navigationType == .linkActivated
                                                   || action.navigationType == .other,
                                               current: current, allow: allow)
        switch decision {
        case .allow: webView.load(action.request)
        case .openInSafari(let url) where action.navigationType == .linkActivated: UIApplication.shared.open(url)
        case .switchComputer(let origin): host?.webShell(switchTo: origin)
        default: Log.web.notice("refused a new window off the paired computers")
        }
        return nil
    }

    private func fromPage(_ frame: WKFrameInfo) -> Bool {
        frame.isMainFrame && Bridge.origin(of: frame) == current
    }

    func webView(_ webView: WKWebView, runJavaScriptAlertPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping () -> Void) {
        guard fromPage(frame), let top = topController() else { completionHandler(); return }
        let a = UIAlertController(title: nil, message: message, preferredStyle: .alert)
        a.addAction(UIAlertAction(title: "OK", style: .default) { _ in completionHandler() })
        top.present(a, animated: true)
    }

    func webView(_ webView: WKWebView, runJavaScriptConfirmPanelWithMessage message: String,
                 initiatedByFrame frame: WKFrameInfo, completionHandler: @escaping (Bool) -> Void) {
        guard fromPage(frame), let top = topController() else { completionHandler(false); return }
        let a = UIAlertController(title: nil, message: message, preferredStyle: .alert)
        a.addAction(UIAlertAction(title: "Cancel", style: .cancel) { _ in completionHandler(false) })
        a.addAction(UIAlertAction(title: "OK", style: .default) { _ in completionHandler(true) })
        top.present(a, animated: true)
    }

    func webView(_ webView: WKWebView, runJavaScriptTextInputPanelWithPrompt prompt: String,
                 defaultText: String?, initiatedByFrame frame: WKFrameInfo,
                 completionHandler: @escaping (String?) -> Void) {
        guard fromPage(frame), let top = topController() else { completionHandler(nil); return }
        let a = UIAlertController(title: nil, message: prompt, preferredStyle: .alert)
        a.addTextField { $0.text = defaultText }
        a.addAction(UIAlertAction(title: "Cancel", style: .cancel) { _ in completionHandler(nil) })
        a.addAction(UIAlertAction(title: "OK", style: .default) { _ in completionHandler(a.textFields?.first?.text) })
        top.present(a, animated: true)
    }

    func webView(_ webView: WKWebView, requestMediaCapturePermissionFor origin: WKSecurityOrigin,
                 initiatedByFrame frame: WKFrameInfo, type: WKMediaCaptureType,
                 decisionHandler: @escaping (WKPermissionDecision) -> Void) {
        decisionHandler(fromPage(frame) ? .prompt : .deny)
    }
}

// MARK: - SwiftUI

struct WebShellView: UIViewRepresentable {
    let shell: WebShell
    func makeUIView(context: Context) -> WKWebView { shell.webView }
    func updateUIView(_ uiView: WKWebView, context: Context) {}
}
