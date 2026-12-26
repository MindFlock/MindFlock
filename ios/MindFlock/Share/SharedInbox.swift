import Foundation

/// Text a link or Siri put in the Dispatch box, waiting for the page to take
/// it (`mfshell.shareIn.take()`, then the `share` event says there is more).
/// It is only ever put in the box: the person sends it.
@MainActor final class SharedInbox {
    struct Item: Equatable {
        let text: String
        let computer: String
    }

    private(set) var items: [Item] = []

    func add(_ text: String, for computer: String) {
        items.append(Item(text: text, computer: computer))
        if items.count > 10 { items.removeFirst(items.count - 10) }
    }

    /// Takes what waits for `computer`, once.
    func take(for computer: String) -> [String] {
        let mine = items.filter { $0.computer == computer }.map(\.text)
        items.removeAll { $0.computer == computer }
        return mine
    }

    func count(for computer: String) -> Int { items.filter { $0.computer == computer }.count }
}
