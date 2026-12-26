import SwiftUI
#if MF_TESTS
// The unit tests compile this folder too, to draw the sheet and read items.
@testable import MindFlock
#endif

/// The sheet: where it goes, what goes, a line of your own, and one button.
struct ShareView: View {
    @ObservedObject var model: ShareModel

    var body: some View {
        NavigationStack {
            Form {
                Section {
                    if model.computers.isEmpty {
                        Text("Connect a computer in MindFlock first: open the app and scan the code on your computer.")
                    } else if model.computers.count == 1, let c = model.targetComputer {
                        LabeledContent("To", value: "Dispatch on \(c.name)")
                    } else {
                        Picker("To Dispatch on", selection: Binding(
                            get: { model.target ?? "" }, set: { model.choose($0) })) {
                            ForEach(model.computers) { c in Text(c.name).tag(c.id) }
                        }
                    }
                } footer: {
                    Text("Dispatch sends it to the right session, or starts one. You can take it back on the computer.")
                }
                Section("What goes") {
                    Text(model.shared.text.isEmpty ? "Nothing to send yet" : model.shared.text)
                        .font(.body)
                        .foregroundStyle(model.shared.text.isEmpty ? Color("Muted") : Color("Text"))
                        .lineLimit(8)
                        .accessibilityLabel("Shared text: \(model.shared.text)")
                    if model.shared.skipped > 0 {
                        Text(model.shared.skipped == 1
                             ? "1 shared item is not text or a link and was left out."
                             : "\(model.shared.skipped) shared items are not text or a link and were left out.")
                            .font(.footnote).foregroundStyle(Color("Muted"))
                    }
                    TextField("Add a line (optional)", text: $model.line, axis: .vertical)
                        .lineLimit(1...4)
                }
                if let r = model.result {
                    Section {
                        switch r {
                        case .sent(let line):
                            Label(line, systemImage: "checkmark.circle.fill")
                        case .notSent(let line), .unknown(let line):
                            Label(line, systemImage: "exclamationmark.triangle.fill")
                        }
                    }
                }
            }
            .navigationTitle("MindFlock")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) {
                    Button(isDone ? "Done" : "Cancel") { model.close() }
                }
                ToolbarItem(placement: .confirmationAction) {
                    if !isDone {
                        Button(model.sending ? "Sending…" : sendWord) { Task { await model.send() } }
                            .disabled(!model.canSend)
                            .fontWeight(.semibold)
                    }
                }
            }
        }
        .tint(Color("AccentColor"))
        // The outcome is felt and, with VoiceOver, said.
        .sensoryFeedback(trigger: model.result) { _, now in
            switch now {
            case .sent: return .success
            case .notSent, .unknown: return .warning
            case nil: return nil
            }
        }
        .onChange(of: model.result) { _, now in
            guard let now else { return }
            UIAccessibility.post(notification: .announcement, argument: now.words)
        }
    }

    private var isDone: Bool {
        switch model.result {
        case .sent, .unknown: return true
        default: return false
        }
    }
    private var sendWord: String { model.result == nil ? "Send to Dispatch" : "Send again" }
}
