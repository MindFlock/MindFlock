import SwiftUI
#if MF_TESTS
// The unit tests compile this folder too, to draw the sheet and read items.
@testable import MindFlock
#endif
import UIKit
import UniformTypeIdentifiers

/// The share sheet (SPEC §11.1 item 6): text and links shared from any app go
/// to Dispatch on the computer the app shows, after the person sees where and
/// presses **Send to Dispatch**. Nothing goes anywhere else, and nothing goes
/// without the press.
final class ShareViewController: UIViewController {
    private let model = ShareModel(sender: ShareSender())

    override func viewDidLoad() {
        super.viewDidLoad()
        model.close = { [weak self] in self?.extensionContext?.completeRequest(returningItems: nil) }
        let host = UIHostingController(rootView: ShareView(model: model))
        addChild(host)
        host.view.frame = view.bounds
        host.view.autoresizingMask = [.flexibleWidth, .flexibleHeight]
        view.addSubview(host.view)
        host.didMove(toParent: self)
        Task { await model.load(SharedItems.read(extensionContext?.inputItems as? [NSExtensionItem] ?? [])) }
    }
}

/// What was shared, as one text: the strings and links, each once.
enum SharedItems {
    static func read(_ items: [NSExtensionItem]) async -> SharedText {
        var parts: [String] = []
        var skipped = 0
        for item in items {
            if let t = item.attributedContentText?.string { parts.append(t) }
            for p in item.attachments ?? [] {
                if p.hasItemConformingToTypeIdentifier(UTType.url.identifier),
                   let url = try? await p.loadItem(forTypeIdentifier: UTType.url.identifier) as? URL {
                    parts.append(url.absoluteString)
                } else if p.hasItemConformingToTypeIdentifier(UTType.plainText.identifier),
                          let s = try? await p.loadItem(forTypeIdentifier: UTType.plainText.identifier) as? String {
                    parts.append(s)
                } else {
                    skipped += 1
                }
            }
        }
        return SharedText.join(parts, skipped: skipped)
    }
}
