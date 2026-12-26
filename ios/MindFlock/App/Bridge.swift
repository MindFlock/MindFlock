import Foundation
import UIKit
import WebKit

/// The bridge between the phone page and the app: `window.mfshell` (version 1).
/// The contract the page is built from is docs/ios-bridge.md; this file and
/// that one change together.
///
/// The bridge answers only the main frame of the computer showing. A frame
/// inside the page, another origin, or a page outside `/m` gets nothing.
enum Bridge {
    static let version = 1
    static let handlerName = "mfshell"

    /// What this build can do. A call whose capability is false answers
    /// `{ok: false, error: "unsupported"}` without reaching native code.
    /// `speech`, `shareIn` and `follow` (T-158) are set for each page shown,
    /// true only where they work (`Caps.forShowing`).
    struct Caps: Equatable {
        var haptics = true
        var scan = true
        var speech = false
        var shareIn = false
        var follow = false
        var computers = true

        /// The caps for one page: speech where this iPhone recognises its
        /// language on the device, shareIn always (links and Siri fill the
        /// box), follow where the computer can start a Live Activity by push.
        static func forShowing(speech: Bool, follow: Bool) -> Caps {
            Caps(speech: speech, shareIn: true, follow: follow)
        }

        var json: [String: Bool] {
            ["haptics": haptics, "scan": scan, "speech": speech,
             "shareIn": shareIn, "follow": follow, "computers": computers]
        }
    }

    enum HapticKind: String, CaseIterable { case tap, success, warning }

    enum Call: Equatable {
        case haptic(HapticKind)
        case scan
        case speechStart(lang: String?)
        case speechStop
        case shareInTake
        case follow(session: String)
        case unfollow
        case openComputers

        /// The capability a call needs.
        var cap: KeyPath<Caps, Bool> {
            switch self {
            case .haptic: return \.haptics
            case .scan: return \.scan
            case .speechStart, .speechStop: return \.speech
            case .shareInTake: return \.shareIn
            case .follow, .unfollow: return \.follow
            case .openComputers: return \.computers
            }
        }
    }

    enum Refusal: String, Error {
        /// The message is not `{v, call, args}` of a version this build reads.
        case badRequest = "bad_request"
        /// No such call in this version.
        case unknown
        /// The call exists, but not in this build (see `caps`).
        case unsupported
        /// Not the main frame of the computer showing.
        case refused
    }

    /// Reads one message body: `{v: 1, call: "<name>", args: {...}}`.
    static func parse(_ body: Any) -> Result<Call, Refusal> {
        guard let msg = body as? [String: Any], jsInt(msg["v"]) == version,
              let name = msg["call"] as? String
        else { return .failure(.badRequest) }
        let args = msg["args"] as? [String: Any] ?? [:]
        switch name {
        case "haptic":
            guard let k = (args["kind"] as? String).flatMap(HapticKind.init) else { return .failure(.badRequest) }
            return .success(.haptic(k))
        case "scan": return .success(.scan)
        case "speech.start": return .success(.speechStart(lang: args["lang"] as? String))
        case "speech.stop": return .success(.speechStop)
        case "shareIn.take": return .success(.shareInTake)
        case "follow":
            guard let s = args["session"] as? String, !s.isEmpty, s.count <= 200 else { return .failure(.badRequest) }
            return .success(.follow(session: s))
        case "unfollow": return .success(.unfollow)
        case "openComputers": return .success(.openComputers)
        default: return .failure(.unknown)
        }
    }

    /// A JavaScript number that is a whole number. WebKit hands every JS
    /// number over as a double, so 1 arrives as 1.0; a boolean never counts.
    static func jsInt(_ value: Any?) -> Int? {
        guard let n = value as? NSNumber, CFGetTypeID(n) != CFBooleanGetTypeID() else { return nil }
        let d = n.doubleValue
        guard d.rounded() == d, abs(d) < 1e9 else { return nil }
        return Int(d)
    }

    /// The gate every message passes first.
    static func accepts(isMainFrame: Bool, frameOrigin: Origin?, current: Origin?) -> Bool {
        guard isMainFrame, let frameOrigin, let current else { return false }
        return frameOrigin == current
    }

    static func origin(of frame: WKFrameInfo) -> Origin? {
        let so = frame.securityOrigin
        return Origin(scheme: so.protocol, host: so.host, port: so.port == 0 ? nil : so.port)
    }

    /// The script that defines `window.mfshell`, injected at document start
    /// into the main frame only.
    static func script(caps: Caps, computer: [String: Any], app: [String: Any]) -> String {
        func js(_ obj: Any) -> String {
            let data = (try? JSONSerialization.data(withJSONObject: obj, options: [.sortedKeys])) ?? Data("{}".utf8)
            return String(decoding: data, as: UTF8.self)
                .replacingOccurrences(of: "\u{2028}", with: "\\u2028")
                .replacingOccurrences(of: "\u{2029}", with: "\\u2029")
        }
        return """
        (function () {
          "use strict";
          if (window.top !== window) return;
          var path = location.pathname;
          if (!(path === "/m" || path.indexOf("/m/") === 0)) return;
          var handlers = window.webkit && window.webkit.messageHandlers;
          var h = handlers && handlers.\(handlerName);
          if (!h) return;
          var caps = Object.freeze(\(js(caps.json)));
          function call(cap, name, args) {
            if (!caps[cap]) return Promise.resolve({ ok: false, error: "unsupported" });
            return h.postMessage({ v: \(version), call: name, args: args || {} });
          }
          window.mfshell = Object.freeze({
            kind: "ios",
            platform: "ios",
            v: \(version),
            app: Object.freeze(\(js(app))),
            computer: Object.freeze(\(js(computer))),
            caps: caps,
            haptic: function (kind) { return call("haptics", "haptic", { kind: kind }); },
            scan: function () { return call("scan", "scan"); },
            speech: Object.freeze({
              start: function (opts) { return call("speech", "speech.start", { lang: opts && opts.lang }); },
              stop: function () { return call("speech", "speech.stop"); }
            }),
            shareIn: Object.freeze({
              take: function () { return call("shareIn", "shareIn.take"); }
            }),
            follow: function (session) { return call("follow", "follow", { session: session }); },
            unfollow: function () { return call("follow", "unfollow"); },
            openComputers: function () { return call("computers", "openComputers"); },
            on: function (type, fn) {
              var f = function (e) { if (e.detail && e.detail.type === type) fn(e.detail); };
              window.addEventListener("mfshell", f);
              return function () { window.removeEventListener("mfshell", f); };
            }
          });
        })();
        """
    }

    /// The JavaScript that delivers one event to the page (`mfshell.on`).
    static func eventScript(type: String, payload: [String: Any]) -> String? {
        var detail = payload
        detail["type"] = type
        guard let data = try? JSONSerialization.data(withJSONObject: detail, options: [.sortedKeys]) else { return nil }
        let json = String(decoding: data, as: UTF8.self)
        return "window.dispatchEvent(new CustomEvent('mfshell', {detail: \(json)}));"
    }
}

/// Plays the three haptics (research/round-5-iphone.md §3 item 10).
enum Haptics {
    @MainActor static func play(_ kind: Bridge.HapticKind) {
        switch kind {
        case .tap: UIImpactFeedbackGenerator(style: .light).impactOccurred()
        case .success: UINotificationFeedbackGenerator().notificationOccurred(.success)
        case .warning: UINotificationFeedbackGenerator().notificationOccurred(.warning)
        }
    }
}
