import SwiftUI
import UIKit

/// The honest Can't reach screen (SPEC §11.1 item 4; research/round-5-iphone.md
/// §4.6): why, when the computer last answered, Try again, another paired
/// computer that answers, and what still works: the last-seen view
/// (read-only), a Dispatch box whose text is held on this iPhone, and how to
/// wake it. A Yes is never queued: there is no Yes or No on this screen.
struct CantReachView: View {
    @EnvironmentObject private var model: AppModel
    @ObservedObject var reach: ReachModel
    let computer: Computer
    @State private var draft = ""
    @FocusState private var writing: Bool

    private var words: ReachWords { ReachWords.of(reach.state, name: computer.name) }
    private var snapshot: FlockSnapshot? { reach.snapshots.snapshot(for: computer.id) }

    /// The states in which the computer may come back by itself, so the
    /// last-seen view and held text make sense.
    private var stillWorks: Bool {
        switch reach.state {
        case .cantReach, .tailscaleOff, .offline, .unsure: return true
        default: return false
        }
    }

    var body: some View {
        ScrollView {
            VStack(alignment: .leading, spacing: Brand.s4) {
                Brand.logo.resizable().scaledToFit().frame(width: 44, height: 44)
                    .foregroundStyle(Brand.text)
                    .accessibilityHidden(true)
                    .padding(.top, Brand.s6)
                Text(words.title)
                    .font(.title2.weight(.semibold))
                    .foregroundStyle(Brand.text)
                    .fixedSize(horizontal: false, vertical: true)
                if !words.body.isEmpty {
                    Text(words.body).font(.body).foregroundStyle(Brand.muted)
                        .fixedSize(horizontal: false, vertical: true)
                }
                Text(reach.lastReachedLine(computer.id) ?? "It hasn't answered this iPhone yet.")
                    .font(.footnote).foregroundStyle(Brand.muted)
                buttons
                if stillWorks { whatStillWorks }
            }
            .padding(.horizontal, Brand.s5)
            .padding(.bottom, Brand.s6)
            .frame(maxWidth: .infinity, alignment: .leading)
        }
        .scrollDismissesKeyboard(.interactively)
        .background(Brand.background.ignoresSafeArea())
        .sheet(isPresented: $reach.showingLastSeen) {
            if let snapshot { LastSeenView(snapshot: snapshot) }
        }
    }

    private var buttons: some View {
        VStack(spacing: Brand.s3) {
            Button {
                Task { await model.tryAgain(computer) }
            } label: {
                if reach.trying { ProgressView().tint(Brand.accentInk) } else { Text("Try again") }
            }
            .buttonStyle(PrimaryButton())
            .disabled(reach.trying)
            if let other = reach.alternative {
                Button("Use \(other.name)") { model.useAlternative() }.buttonStyle(QuietButton())
            }
            if reach.state == .tailscaleOff || (reach.state == .unsure && computer.usableOrigins.contains(where: \.isTailnet)) {
                Button("Open Tailscale") { Self.openTailscale() }.buttonStyle(QuietButton())
            }
            if model.computers.count > 1 || !stillWorks {
                Button("Computers") { model.showingComputers = true }.buttonStyle(QuietButton())
            }
        }
        .padding(.top, Brand.s2)
    }

    private var whatStillWorks: some View {
        VStack(alignment: .leading, spacing: Brand.s4) {
            Text("What you can still do")
                .font(.footnote.weight(.semibold)).foregroundStyle(Brand.muted)
                .padding(.top, Brand.s4)
            if let snapshot {
                Button {
                    reach.showingLastSeen = true
                } label: {
                    HStack {
                        Text("Look at how things were at \(LastReached.words(snapshot.takenAt))")
                            .foregroundStyle(Brand.text)
                        Spacer()
                        Image(systemName: "chevron.right").foregroundStyle(Brand.muted)
                            .accessibilityHidden(true)
                    }
                    .padding(Brand.s3)
                    .background(Brand.panel, in: RoundedRectangle(cornerRadius: Brand.radius))
                    .overlay(RoundedRectangle(cornerRadius: Brand.radius).stroke(Brand.border))
                }
                .buttonStyle(.plain)
            }
            if computer.canType { dispatchBox }
            if reach.state == .cantReach || reach.state == .unsure {
                VStack(alignment: .leading, spacing: Brand.s1) {
                    Text("Wake it up").font(.body.weight(.semibold)).foregroundStyle(Brand.text)
                    Text("Open the lid, or ask someone near it to. This iPhone can't wake a computer from outside its network.")
                        .font(.subheadline).foregroundStyle(Brand.muted)
                        .fixedSize(horizontal: false, vertical: true)
                }
            }
        }
    }

    private var dispatchBox: some View {
        VStack(alignment: .leading, spacing: Brand.s2) {
            Text("Write something for your agents").font(.body.weight(.semibold)).foregroundStyle(Brand.text)
            TextField("Tell your agents anything…", text: $draft, axis: .vertical)
                .lineLimit(2...6)
                .focused($writing)
                .padding(Brand.s3)
                .background(Brand.panel, in: RoundedRectangle(cornerRadius: Brand.radius))
                .overlay(RoundedRectangle(cornerRadius: Brand.radius).stroke(Brand.border))
                .foregroundStyle(Brand.text)
            let empty = draft.trimmingCharacters(in: .whitespacesAndNewlines).isEmpty
            Button("Send when \(computer.name) is back") {
                model.hold(draft, for: computer)
                draft = ""
                writing = false
            }
            .buttonStyle(QuietButton())
            .disabled(empty)
            .opacity(empty ? 0.5 : 1)
            ForEach(reach.heldItems(for: computer.id)) { item in
                HeldRow(item: item, computerName: computer.name) { model.discardHeld(item.id) }
            }
        }
    }

    /// Tailscale's app when it is installed, else its download page.
    static func openTailscale() {
        guard let app = URL(string: "tailscale://"), let web = URL(string: "https://tailscale.com/download/ios") else { return }
        UIApplication.shared.open(app) { ok in if !ok { UIApplication.shared.open(web) } }
    }
}

/// One held text: its words and where it stands.
struct HeldRow: View {
    let item: HeldText
    let computerName: String
    let discard: () -> Void

    var body: some View {
        HStack(alignment: .top, spacing: Brand.s3) {
            VStack(alignment: .leading, spacing: 2) {
                Text(item.text).font(.subheadline).foregroundStyle(Brand.text).lineLimit(3)
                Text(Self.status(item, computerName)).font(.footnote).foregroundStyle(Brand.muted)
                    .fixedSize(horizontal: false, vertical: true)
            }
            Spacer(minLength: 0)
            Button(action: discard) {
                Image(systemName: "xmark").foregroundStyle(Brand.muted)
            }
            .buttonStyle(.plain)
            .accessibilityLabel("Discard")
        }
        .padding(Brand.s3)
        .background(Brand.panel, in: RoundedRectangle(cornerRadius: Brand.radius))
        .overlay(RoundedRectangle(cornerRadius: Brand.radius).stroke(Brand.border))
    }

    static func status(_ item: HeldText, _ name: String) -> String {
        switch item.phase {
        case .held: return "Held · goes when \(name) is back"
        case .sending, .sendingWithID:
            return "Held · was being sent when the connection dropped; checked before anything is sent again"
        case .unsure: return "Held · may already have been sent; you decide when \(name) is back"
        case .refused(let words): return "Not sent · \(words)"
        }
    }
}

/// The one line over the page (a switch to another computer, a held text
/// sent), the 5-second Undo on a held text about to go, and the question on a
/// held text only the person can move on.
struct HeldBanner: View {
    @EnvironmentObject private var model: AppModel
    @ObservedObject var reach: ReachModel

    var body: some View {
        VStack(spacing: Brand.s2) {
            if let cd = reach.countdown {
                TimelineView(.periodic(from: .now, by: 1)) { ctx in
                    let left = max(0, Int(cd.until.timeIntervalSince(ctx.date).rounded(.up)))
                    bar {
                        Text("Sending your held message to \(cd.computerName) in \(left) s")
                            .font(.subheadline).foregroundStyle(Brand.text)
                        Spacer()
                        Button("Undo") { model.undoCountdown() }.font(.subheadline.weight(.semibold))
                            .foregroundStyle(Brand.text)
                    }
                }
            } else if let item = reach.asking {
                bar {
                    VStack(alignment: .leading, spacing: Brand.s2) {
                        Text(Self.question(item)).font(.subheadline.weight(.semibold)).foregroundStyle(Brand.text)
                        Text(item.text).font(.footnote).foregroundStyle(Brand.muted).lineLimit(2)
                        HStack(spacing: Brand.s2) {
                            Button("Discard") { model.discardHeld(item.id) }.buttonStyle(QuietButton())
                            Button(Self.sendWord(item)) { model.sendHeldNow(item) }.buttonStyle(QuietButton())
                        }
                    }
                }
            } else if let line = reach.notice {
                bar { Text(line).font(.subheadline).foregroundStyle(Brand.text); Spacer(minLength: 0) }
            }
        }
        .padding(.horizontal, Brand.s3)
        .animation(.default, value: reach.notice)
    }

    private func bar<Content: View>(@ViewBuilder _ content: () -> Content) -> some View {
        HStack(spacing: Brand.s3, content: content)
            .padding(Brand.s3)
            .background(Brand.panel, in: RoundedRectangle(cornerRadius: Brand.radius))
            .overlay(RoundedRectangle(cornerRadius: Brand.radius).stroke(Brand.border))
            .shadow(color: .black.opacity(0.12), radius: 8, y: 2)
    }

    static func question(_ item: HeldText) -> String {
        switch item.phase {
        case .unsure: return "This may already have been sent. Send it again?"
        case .refused(let words): return "Not sent: \(words)"
        default: return item.isStale(now: Date()) ? "Still send this?" : "Not sent. Send it now?"
        }
    }

    static func sendWord(_ item: HeldText) -> String {
        if case .unsure = item.phase { return "Send again" }
        return "Send"
    }
}
