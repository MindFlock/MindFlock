import SwiftUI
import WidgetKit

/// Computers › Lock Screen and Siri: how much the widgets, the Live Activity
/// and notifications show on the Lock Screen, and the three Siri phrases.
struct LockScreenSettingsView: View {
    @State private var choice = LockScreenStore().policy.choice

    var body: some View {
        List {
            Section {
                Picker("Lock Screen shows", selection: $choice) {
                    ForEach(LockScreenPolicy.Choice.allCases, id: \.self) { c in
                        Text(c.title).tag(c)
                    }
                }
                .pickerStyle(.inline)
                .labelsHidden()
                .listRowBackground(Brand.panel)
            } header: {
                Text("Lock Screen shows")
            } footer: {
                Text("For notifications, the Live Activity and widgets. Choose Only “A session needs you” and no session name or question shows: only that something needs you, and how many. iOS’s Show Previews for MindFlock can hide more.")
            }
            Section {
                ForEach(SiriPhrases.all, id: \.self) { p in
                    Text(p).foregroundStyle(Brand.text).listRowBackground(Brand.panel)
                }
            } header: {
                Text("Ask Siri")
            } footer: {
                Text("They also appear in the Shortcuts app. Telling your agents asks before it sends.")
            }
        }
        .scrollContentBackground(.hidden)
        .background(Brand.background.ignoresSafeArea())
        .navigationTitle("Lock Screen and Siri")
        .onChange(of: choice) { _, now in
            LockScreenStore().set(choice: now)
            WidgetCenter.shared.reloadAllTimelines()
        }
    }
}

/// The phrases, as the app's shortcuts register them (`MindFlockShortcuts`).
enum SiriPhrases {
    static let all = [
        "“Tell my agents with MindFlock”",
        "“What needs me in MindFlock?”",
        "“Open a session in MindFlock”",
    ]
}
