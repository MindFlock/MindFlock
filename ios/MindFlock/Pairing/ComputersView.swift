import SwiftUI

/// Computers: every paired computer, the one showing ticked; tap one to switch,
/// *Add a computer* to scan another, and *Sign this iPhone out* per computer.
/// Opened from the page (`mfshell.openComputers()`), the Home Screen quick
/// action, a `mindflock://computers` link, and the can't-reach screens.
struct ComputersView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss
    @State private var signingOut: Computer?
    @State private var result: String?

    var body: some View {
        NavigationStack {
            List {
                Section {
                    ForEach(model.computers) { c in
                        Button { model.switchTo(c.id) } label: { row(c) }
                            .swipeActions {
                                Button("Sign out", role: .destructive) { signingOut = c }
                            }
                            .contextMenu {
                                Button("Sign this iPhone out", role: .destructive) { signingOut = c }
                            }
                            .listRowBackground(Brand.panel)
                    }
                } footer: {
                    if let result {
                        Text(result).foregroundStyle(Brand.muted)
                    }
                }
                Section {
                    Button { model.addComputer() } label: {
                        Label("Add a computer", systemImage: "plus")
                            .foregroundStyle(Brand.text)
                    }
                    .listRowBackground(Brand.panel)
                }
                Section {
                    NavigationLink {
                        LockSettingsView(lock: model.lock)
                    } label: {
                        Label(model.lock.methodName, systemImage: "lock")
                            .foregroundStyle(Brand.text)
                    }
                    .listRowBackground(Brand.panel)
                    NavigationLink {
                        LockScreenSettingsView()
                    } label: {
                        Label("Lock Screen and Siri", systemImage: "rectangle.on.rectangle")
                            .foregroundStyle(Brand.text)
                    }
                    .listRowBackground(Brand.panel)
                }
                Section {
                    NavigationLink {
                        AboutView()
                    } label: {
                        Label("About", systemImage: "info.circle")
                            .foregroundStyle(Brand.text)
                    }
                    .listRowBackground(Brand.panel)
                }
            }
            .scrollContentBackground(.hidden)
            .background(Brand.background.ignoresSafeArea())
            .navigationTitle("Computers")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .confirmationAction) {
                    Button("Done") { dismiss() }.foregroundStyle(Brand.text)
                }
            }
            .confirmationDialog(
                signingOut.map { "Sign this iPhone out of \($0.name)?" } ?? "",
                isPresented: Binding(get: { signingOut != nil }, set: { if !$0 { signingOut = nil } }),
                titleVisibility: .visible,
                presenting: signingOut
            ) { c in
                Button("Sign out", role: .destructive) {
                    Task { result = await model.signOut(c) }
                }
            } message: { c in
                Text("\(c.name) forgets this iPhone. To connect again, scan its code.")
            }
        }
    }

    private func row(_ c: Computer) -> some View {
        HStack(spacing: Brand.s3) {
            VStack(alignment: .leading, spacing: 2) {
                Text(c.name).font(.body.weight(.semibold)).foregroundStyle(Brand.text)
                Text(c.displayHost).font(.footnote).foregroundStyle(Brand.muted)
                Text(details(c)).font(.footnote).foregroundStyle(Brand.muted)
            }
            Spacer()
            if c.id == model.currentID {
                Image(systemName: "checkmark").foregroundStyle(Brand.text)
                    .accessibilityLabel("Showing")
            }
        }
        .contentShape(Rectangle())
        .padding(.vertical, Brand.s1)
    }

    private func details(_ c: Computer) -> String {
        let typing = c.canType ? "Answers and types" : "Answers only"
        switch c.push {
        case .ready: return typing + " · Notifications set up"
        case .off: return typing + " · No notifications"
        }
    }
}
