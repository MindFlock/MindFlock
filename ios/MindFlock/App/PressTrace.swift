import WebKit

/// For the live UI test only (a debug build in the simulator, launched with
/// `-MFPressTrace YES`): records what the page does between a finger going
/// down and coming up on it — the "N need you" count, the card under the
/// finger and the top card, whether the button pressed was replaced, whether
/// a click came — and each POST the page sends, with its answer. Each record
/// goes to the app's log ("press trace: …"). The page itself is not changed.
enum PressTrace {
    static let handlerName = "mfPressTrace"

    static var on: Bool {
        #if DEBUG && targetEnvironment(simulator)
        return UserDefaults.standard.bool(forKey: "MFPressTrace")
        #else
        return false
        #endif
    }

    /// Adds the trace to `ucc` when it is on; the handler is added once.
    @MainActor static func install(_ ucc: WKUserContentController, handler: inout Handler?) {
        guard on else { return }
        if handler == nil {
            let h = Handler()
            ucc.add(h, contentWorld: .page, name: handlerName)
            handler = h
        }
        ucc.addUserScript(WKUserScript(source: source, injectionTime: .atDocumentStart,
                                       forMainFrameOnly: true, in: .page))
    }

    final class Handler: NSObject, WKScriptMessageHandler {
        func userContentController(_ controller: WKUserContentController, didReceive message: WKScriptMessage) {
            let body = (message.body as? String) ?? "?"
            Log.web.info("press trace: \(String(body.prefix(900)), privacy: .public)")
        }
    }

    static let source = #"""
    (function () {
      if (window.__mfPressTrace) return; window.__mfPressTrace = 1;
      var seq = 0, down = null, muts = [];
      function post(o) { try { window.webkit.messageHandlers.mfPressTrace.postMessage(JSON.stringify(o)); } catch (e) {} }
      function now() { return Math.round(performance.now()); }
      function count() { var m = /(\d+) need you/.exec(document.body ? document.body.innerText : ""); return m ? +m[1] : null; }
      function topCard() { var c = document.querySelector("[data-card]"); return c ? c.getAttribute("data-card") : null; }
      function btnOf(t) { return t && t.closest ? t.closest("button,[role=button],a") : null; }
      function cardOf(t) { var c = t && t.closest ? t.closest("[data-card]") : null; return c ? c.getAttribute("data-card") : null; }
      function label(b) { return b ? (b.innerText || b.getAttribute("aria-label") || "").trim().slice(0, 40) : null; }
      var mo = new MutationObserver(function (list) {
        if (!down) return;
        list.forEach(function (m) {
          if (muts.length > 20) return;
          var t = m.target, cls = t && t.className && typeof t.className === "string" ? t.className.split(" ")[0] : "";
          muts.push({ at: now() - down.t, type: m.type, on: (t.tagName || "#text").toLowerCase() + (cls ? "." + cls : ""),
                      removed: m.removedNodes ? m.removedNodes.length : 0, added: m.addedNodes ? m.addedNodes.length : 0,
                      hadButton: !!(down.btn && Array.prototype.some.call(m.removedNodes || [], function (n) { return n === down.btn || (n.contains && n.contains(down.btn)); })) });
        });
      });
      function watch() { if (document.body) mo.observe(document.body, { childList: true, subtree: true }); else setTimeout(watch, 50); }
      watch();
      window.addEventListener("pointerdown", function (e) {
        var b = btnOf(e.target); muts = [];
        down = { n: ++seq, t: now(), btn: b, card: cardOf(e.target), count: count(), top: topCard(), clicked: false };
        post({ ev: "down", n: down.n, label: label(b), card: down.card, top: down.top, count: down.count });
      }, true);
      window.addEventListener("pointerup", function (e) {
        if (!down) return;
        var d = down, b = btnOf(e.target);
        post({ ev: "up", n: d.n, ms: now() - d.t, sameButton: b === d.btn, buttonConnected: !!(d.btn && d.btn.isConnected),
               label: label(b), card: cardOf(e.target), top: topCard(), count: count(), mutations: muts.slice(0, 12) });
        setTimeout(function () { if (!d.clicked) post({ ev: "no-click", n: d.n, ms: now() - d.t, buttonConnected: !!(d.btn && d.btn.isConnected) }); }, 500);
      }, true);
      window.addEventListener("click", function (e) {
        var b = btnOf(e.target), d = down;
        if (d) d.clicked = true;
        post({ ev: "click", n: d ? d.n : 0, ms: d ? now() - d.t : null, sameButton: !!d && b === d.btn,
               label: label(b), card: cardOf(e.target), defaultPrevented: e.defaultPrevented });
      }, true);
      var f = window.fetch;
      if (f) window.fetch = function (input, init) {
        var m = ((init && init.method) || (input && input.method) || "GET").toUpperCase();
        var u = typeof input === "string" ? input : (input && input.url) || "";
        if (m === "GET") return f.apply(this, arguments);
        var p = u.replace(/^https?:\/\/[^/]+/, "").split("?")[0], t = now(), n = down ? down.n : 0;
        post({ ev: "post", n: n, path: p });
        return f.apply(this, arguments).then(function (r) { post({ ev: "answer", n: n, path: p, status: r.status, ms: now() - t }); return r; },
                                              function (err) { post({ ev: "failed", n: n, path: p, ms: now() - t }); throw err; });
      };
    })();
    """#
}
