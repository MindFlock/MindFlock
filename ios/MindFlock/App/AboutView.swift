import SwiftUI

/// Settings › About (SPEC §11.1, OD-69): the version, the paragraph on what
/// the push relay sees, word for word, and the privacy policy. Reached from
/// Computers and from the first screen, so it is there before any pairing
/// (App Review Guideline 5.1.1(i) asks for the policy inside the app).
struct AboutView: View {
    var body: some View {
        List {
            Section {
                row("Version", Self.version)
            }
            .listRowBackground(Brand.panel)
            Section {
                if let url = Self.privacyPolicy {
                    Link(destination: url) {
                        Label("Privacy policy", systemImage: "hand.raised")
                            .foregroundStyle(Brand.text)
                    }
                } else {
                    row("Privacy policy", "Not set in this build")
                }
            }
            .listRowBackground(Brand.panel)
            Section {
                Text(RelayDisclosure.paragraph)
                    .font(.footnote)
                    .foregroundStyle(Brand.text)
                    .fixedSize(horizontal: false, vertical: true)
                    .padding(.vertical, Brand.s1)
            } header: {
                Text(RelayDisclosure.title)
            }
            .listRowBackground(Brand.panel)
        }
        .scrollContentBackground(.hidden)
        .background(Brand.background.ignoresSafeArea())
        .navigationTitle("About")
        .navigationBarTitleDisplayMode(.inline)
    }

    private func row(_ name: String, _ value: String) -> some View {
        HStack {
            Text(name).foregroundStyle(Brand.text)
            Spacer()
            Text(value).foregroundStyle(Brand.muted)
        }
    }

    /// "1.0 (1)": the version and the build, from Info.plist.
    static var version: String {
        let info = Bundle.main.infoDictionary ?? [:]
        let v = info["CFBundleShortVersionString"] as? String ?? "?"
        let b = info["CFBundleVersion"] as? String ?? "?"
        return "\(v) (\(b))"
    }

    /// The policy's address (`MF_PRIVACY_POLICY_URL` in Config/MindFlock.xcconfig),
    /// https only; nil while the owner has not set it.
    static var privacyPolicy: URL? {
        guard let s = Bundle.main.object(forInfoDictionaryKey: "MFPrivacyPolicyURL") as? String,
              let url = URL(string: s.trimmingCharacters(in: .whitespaces)),
              url.scheme == "https", url.host != nil else { return nil }
        return url
    }
}

/// The relay's paragraph as `relay/mindflock_relay/disclosure.py` has it.
/// `tests/unit/test_ios_app_store.py` fails if this copy differs by one
/// character, as `test_disclosure.py` does for the docs' copies.
enum RelayDisclosure {
    static let title = "What the push relay sees"

    static let paragraph = #"Apple delivers notifications to an iPhone app only from a server that holds the app maker's key, and your computer cannot hold it. So MindFlock runs one small push relay between your computer and Apple. When you pair your phone, your computer and your phone make a key that only the two of them have. Your computer locks each notification with that key; the relay hands the locked note to Apple, and only your phone and your computer can open it. The relay never sees a session name, a headline, code, or anything else you or your agents wrote. It keeps your phone's push addresses from Apple (with a random label for each Live Activity), whether the app is a test build, a check value that lets it recognise calls from your computer (your key cannot be worked out from it), and when these were registered and last used. For each notification it sees the kind of card (such as "asks you" or "ready to review"), the time, and the locked note's size, rounded up to one of four sizes; for a Live Activity, whether it starts, updates or ends, and the size of each locked part, rounded up to one of three sizes. Its log has one line for each call: which call it was, the kind of card, the result, how long it took and the time, with no internet address, push address, label or check value, so no line points to your phone; the relay deletes its log files after 14 days. Like any server, it sees the internet address your computer and phone call from: it uses it only to limit how often one address can call and how many of its calls run at once, and to notice a proxy that is set up wrong; it never writes it down, and forgets it about an hour after its last call, or about a day after a phone last registered from it. Apple sees what the relay sends it. Your answers go straight from your phone to your computer, never through the relay. A push address is deleted when Apple says it no longer works, and at the latest after 30 days without use. The relay's code is published, so you can read it or run your own."#
}
