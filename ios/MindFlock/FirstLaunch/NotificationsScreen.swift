import SwiftUI
import UserNotifications

/// First launch: three screens, no tour (SPEC §11.1; research/round-5-iphone.md
/// §4.5). (1) Scan the code (`PairScreen`, with *Paste a link instead* and
/// *Try a demo flock*) → (2) this screen → (3) Needs you, the computer's own
/// page. Face ID is not a first-launch screen: it is on by default and the
/// first return to the app asks for it. The cannot-reach variants of the scan
/// are `PairFailure` (Tailscale not on, the code spent or old).
enum FirstLaunch {
    /// Screen 2 shows only while iOS hasn't asked about notifications yet.
    static func asksForNotifications() async -> Bool {
        await UNUserNotificationCenter.current().notificationSettings().authorizationStatus == .notDetermined
    }

    static func requestNotifications() async {
        _ = try? await UNUserNotificationCenter.current().requestAuthorization(options: [.alert, .sound, .badge])
    }
}

/// What the preview notification says: the person's own top waiting card,
/// or a sample (marked so) when nothing waits.
struct NotificationPreview: Equatable {
    let session: String
    let headline: String
    /// The card's own two answers, as its buttons say them.
    var yes = "Yes"
    var no = "No…"
    let sample: Bool

    static let example = NotificationPreview(session: "docs-refresh", headline: "Wants to run git push",
                                             yes: "Yes, push", no: "No…", sample: true)

    /// From `GET /api/decisions`: its first card.
    static func from(decisions: [String: Any]?) -> NotificationPreview? {
        guard let card = (decisions?["cards"] as? [[String: Any]])?.first else { return nil }
        let session = FlockSnapshot.cardSession(card) ?? ""
        let headline = (card["headline"] as? String) ?? (card["short"] as? String) ?? ""
        guard !session.isEmpty || !headline.isEmpty else { return nil }
        let yes = ((card["yes"] as? [String: Any])?["label"] as? String).map { String($0.prefix(30)) } ?? "Yes"
        let no = ((card["no"] as? [String: Any])?["label"] as? String).map { String($0.prefix(30)) } ?? "No…"
        return NotificationPreview(session: FlockSnapshot.clip(session.isEmpty ? "A session" : session),
                                   headline: FlockSnapshot.clip(headline.isEmpty ? "Needs you" : headline),
                                   yes: yes, no: no, sample: false)
    }
}

extension AppModel {
    /// The top waiting card of the computer just paired, read with its new
    /// sign-in over a proven address; the sample when there is none.
    func notificationPreview() async -> NotificationPreview {
        guard let c = current, let secrets = store.secrets(for: c.id),
              let origin = try? await verifiedOrigin(c), let url = origin.url(path: "/api/decisions"),
              let a = try? await client.call("GET", url, bearer: secrets.credential, timeout: 5), a.status == 200
        else { return .example }
        return NotificationPreview.from(decisions: a.json) ?? .example
    }

    /// Screen 2's buttons: then on to Needs you.
    func finishNotifications(turnOn: Bool) {
        Task {
            if turnOn {
                await FirstLaunch.requestNotifications()
                // Allowed: ask Apple for the push address; the relay
                // registers every pairing when it comes (T-157).
                await NotificationHub.shared.registerIfAllowed()
            }
            if let c = current { await open(c) }
        }
    }
}

/// Screen 2: "Connected to studio-laptop", a real notification as it will
/// look, with its two buttons; **Turn on notifications** · *Not now*.
struct NotificationsScreen: View {
    @EnvironmentObject private var model: AppModel
    let name: String
    @State private var preview: NotificationPreview?

    var body: some View {
        VStack(alignment: .leading, spacing: Brand.s4) {
            Spacer()
            Brand.logo.resizable().scaledToFit().frame(width: 44, height: 44)
                .foregroundStyle(Brand.text)
                .accessibilityHidden(true)
            Text("Connected to \(name)")
                .font(.title2.weight(.semibold))
                .foregroundStyle(Brand.text)
                .fixedSize(horizontal: false, vertical: true)
            NotificationCard(preview: preview ?? .example)
                .redacted(reason: preview == nil ? .placeholder : [])
            Text("Answer from your Lock Screen. A notification only when an agent is waiting for you.")
                .font(.body)
                .foregroundStyle(Brand.muted)
                .fixedSize(horizontal: false, vertical: true)
            Spacer()
            VStack(spacing: Brand.s3) {
                Button("Turn on notifications") { model.finishNotifications(turnOn: true) }
                    .buttonStyle(PrimaryButton())
                Button("Not now") { model.finishNotifications(turnOn: false) }
                    .buttonStyle(QuietButton())
            }
        }
        .padding(.horizontal, Brand.s5)
        .padding(.bottom, Brand.s5)
        .frame(maxWidth: .infinity, maxHeight: .infinity, alignment: .leading)
        .background(Brand.background.ignoresSafeArea())
        .task { preview = await model.notificationPreview() }
    }
}

/// A notification as iOS draws it on the Lock Screen, with the card's two
/// answers under it. A picture only: its buttons do nothing.
struct NotificationCard: View {
    let preview: NotificationPreview

    var body: some View {
        VStack(alignment: .leading, spacing: Brand.s2) {
            HStack(spacing: Brand.s2) {
                Brand.logo.resizable().scaledToFit().frame(width: 20, height: 20)
                    .foregroundStyle(Brand.text)
                Text("MINDFLOCK").font(.caption.weight(.semibold)).foregroundStyle(Brand.muted)
                Spacer()
                Text(preview.sample ? "Example" : "now").font(.caption).foregroundStyle(Brand.muted)
            }
            Text(preview.session).font(.subheadline.weight(.semibold)).foregroundStyle(Brand.text)
            Text(preview.headline).font(.subheadline).foregroundStyle(Brand.text)
                .lineLimit(2)
            HStack(spacing: Brand.s2) {
                Text(preview.no).frame(maxWidth: .infinity, minHeight: 36)
                    .background(Brand.background, in: RoundedRectangle(cornerRadius: Brand.radius))
                Text(preview.yes).frame(maxWidth: .infinity, minHeight: 36)
                    .background(Brand.background, in: RoundedRectangle(cornerRadius: Brand.radius))
            }
            .font(.subheadline.weight(.semibold))
            .foregroundStyle(Brand.text)
            .padding(.top, Brand.s1)
        }
        .padding(Brand.s3)
        .background(Brand.panel, in: RoundedRectangle(cornerRadius: 14))
        .overlay(RoundedRectangle(cornerRadius: 14).stroke(Brand.border))
        .accessibilityElement(children: .combine)
        .accessibilityLabel("Example of a notification: \(preview.session), \(preview.headline), with \(preview.no) and \(preview.yes)")
    }
}
