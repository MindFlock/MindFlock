import SwiftUI

/// First launch, screen 1 (SPEC §11.1; research/round-5-iphone.md §4.5):
/// "Scan the code on your computer", the camera, where to find the code, and
/// *Paste a link instead* and *Try a demo flock* (T-156: no computer needed).
struct PairScreen: View {
    @EnvironmentObject private var model: AppModel
    let adding: Bool
    @State private var showingAbout = false

    var body: some View {
        VStack(alignment: .leading, spacing: Brand.s4) {
            HStack {
                Brand.logo.resizable().scaledToFit().frame(width: 32, height: 32)
                    .foregroundStyle(Brand.text)
                    .accessibilityHidden(true)
                Spacer()
                if adding {
                    Button("Cancel") { model.cancelAdding() }
                        .foregroundStyle(Brand.text)
                }
            }
            Text("Scan the code on your computer")
                .font(.title2.weight(.semibold))
                .foregroundStyle(Brand.text)
                .fixedSize(horizontal: false, vertical: true)
            CameraArea { code in model.scanned(code) }
            (Text("In MindFlock on your computer, open ") + Text("Your phone").bold()
                + Text(". The code is there."))
                .font(.body)
                .foregroundStyle(Brand.muted)
                .fixedSize(horizontal: false, vertical: true)
            Spacer(minLength: 0)
            Button("Paste a link instead") { model.showingPaste = true }
                .buttonStyle(QuietButton())
            Button("Try a demo flock") { model.openDemo() }
                .buttonStyle(QuietButton())
            // The privacy policy and the relay's paragraph, before any pairing.
            Button("About MindFlock") { showingAbout = true }
                .font(.footnote)
                .foregroundStyle(Brand.muted)
                .frame(maxWidth: .infinity)
        }
        .padding(.horizontal, Brand.s5)
        .padding(.vertical, Brand.s4)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .topLeading)
        .background(Brand.background.ignoresSafeArea())
        .sheet(isPresented: $showingAbout) {
            NavigationStack {
                AboutView()
                    .toolbar {
                        ToolbarItem(placement: .confirmationAction) {
                            Button("Done") { showingAbout = false }.foregroundStyle(Brand.text)
                        }
                    }
            }
        }
    }
}

/// *Paste a link instead*: the link under the code on Settings › Your phone.
/// A pasted link pairs without notifications (relay/CONTRACT.md §2.6.6).
struct PasteLinkView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss
    @State private var text = ""
    @FocusState private var focused: Bool

    var body: some View {
        NavigationStack {
            VStack(alignment: .leading, spacing: Brand.s4) {
                Text("Paste the link shown under the code on Settings, Your phone.")
                    .font(.body).foregroundStyle(Brand.muted)
                    .fixedSize(horizontal: false, vertical: true)
                TextField("https://…/pair#…", text: $text, axis: .vertical)
                    .lineLimit(3...6)
                    .textInputAutocapitalization(.never)
                    .autocorrectionDisabled()
                    .keyboardType(.URL)
                    .focused($focused)
                    .padding(Brand.s3)
                    .background(Brand.panel, in: RoundedRectangle(cornerRadius: Brand.radius))
                    .overlay(RoundedRectangle(cornerRadius: Brand.radius).stroke(Brand.border))
                    .foregroundStyle(Brand.text)
                Text("A pasted link connects without notifications. Scan the code to get them.")
                    .font(.footnote).foregroundStyle(Brand.muted)
                    .fixedSize(horizontal: false, vertical: true)
                Button("Connect") { model.pasted(text) }
                    .buttonStyle(PrimaryButton())
                    .disabled(text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty)
                    .opacity(text.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty ? 0.5 : 1)
                Spacer()
            }
            .padding(Brand.s5)
            .background(Brand.background.ignoresSafeArea())
            .navigationTitle("Paste a link")
            .navigationBarTitleDisplayMode(.inline)
            .toolbar {
                ToolbarItem(placement: .cancellationAction) { Button("Cancel") { dismiss() } }
            }
            .onAppear { focused = true }
        }
    }
}

/// A `mindflock://pair` link opened from elsewhere always asks first.
struct ConfirmLinkView: View {
    @EnvironmentObject private var model: AppModel
    @Environment(\.dismiss) private var dismiss
    let link: PairLink

    var body: some View {
        VStack(alignment: .leading, spacing: Brand.s4) {
            Text("Connect to \(link.origin.host)?")
                .font(.title2.weight(.semibold)).foregroundStyle(Brand.text)
            Text("Only connect if you opened this from MindFlock on your own computer. A link connects without notifications; scan the code to get them.")
                .font(.body).foregroundStyle(Brand.muted)
                .fixedSize(horizontal: false, vertical: true)
            Spacer()
            Button("Connect") { Task { await model.run(link) } }.buttonStyle(PrimaryButton())
            Button("Cancel") { dismiss() }.buttonStyle(QuietButton())
        }
        .padding(Brand.s5)
        .background(Brand.background.ignoresSafeArea())
        .presentationDetents([.medium])
    }
}

/// The scanner the page asks for through the bridge (`mfshell.scan()`).
struct ScanSheet: View {
    @EnvironmentObject private var model: AppModel

    var body: some View {
        VStack(alignment: .leading, spacing: Brand.s4) {
            HStack {
                Text("Scan a code").font(.title3.weight(.semibold)).foregroundStyle(Brand.text)
                Spacer()
                Button("Cancel") { model.finishScan(nil) }.foregroundStyle(Brand.text)
            }
            CameraArea { code in model.finishScan(code) }
            Spacer()
        }
        .padding(Brand.s5)
        .background(Brand.background.ignoresSafeArea())
    }
}
